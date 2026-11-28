#!/usr/bin/env python3
"""chip-to-cluster 构建脚本：把 src/*.body.html + src/shared/base.css 合成自包含单文件 HTML。

用法:
    python3 -I tools/build.py                 # 全部页面，输出到 public/
    python3 -I tools/build.py 01-overview     # 指定页面（可多个）
    python3 -I tools/build.py --out /tmp/x    # 输出到别处（用于 cmp 校验可复现）

产物自包含：CSS 内联，零 <script>、零外链。页间用相对路径链接。
src/<页名>.extra.css 存在则内联在 base.css 之后。
路径全部相对本脚本解析；构建不写时间戳、不依赖遍历顺序，输出逐字节可复现。

Cloudflare Workers Builds（Git 集成）的构建命令填 `python3 -I tools/build.py`；
输出目录由 wrangler.jsonc 的 assets.directory 决定。详见 README「部署」。
"""
import sys
import html
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / 'src'
SHARED = SRC / 'shared'
DEFAULT_OUT = ROOT / 'public'

# 页面表：页名 -> 标题。顺序仅影响默认构建与报错提示的顺序。
PAGES = {
    '00-index':    'chip-to-cluster · 入口',
    '01-overview': '为什么是这样：缺口链全貌',
    '404':         '404 · 页面不存在',
}

# 入口页输出为 index.html。
# 若照原名输出成 00-index.html，Cloudflare 在 / 找不到 index.html，
# 且 / 与 /00-index 会变成两份重复内容。
OUT_NAME = {'00-index': 'index'}

# 根 404.html 存在的意义：Cloudflare 在找不到静态资源和 404.html 时，
# 会把请求回落到根 index.html 并返回 200 —— 坏链会静默「看起来正常」。
# 放了根 404.html 就会关闭这个回落，坏链一眼可见。

TPL = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
{css}
{extra}</style>
</head>
<body>
{body}
</body>
</html>
"""


def read(path):
    # 显式 utf-8、保持原换行，避免平台差异影响字节
    with open(path, encoding='utf-8', newline='') as f:
        return f.read()


def render(name):
    """合成单个页面的完整 HTML 字节串。"""
    title = PAGES[name]
    body = read(SRC / f'{name}.body.html').rstrip('\n')
    css = read(SHARED / 'base.css').rstrip('\n')
    extra_path = SRC / f'{name}.extra.css'
    extra = (read(extra_path).rstrip('\n') + '\n') if extra_path.exists() else ''
    out = TPL.format(title=html.escape(title), css=css, extra=extra, body=body)

    # 守卫：自包含约束在构建期就拦住
    low = out.lower()
    if '<script' in low:
        sys.exit(f'{name}: 产物含 <script>，违反自包含约束')
    for pat in ('href="http', 'src="http', "href='http", "src='http", 'url(http', '@import'):
        if pat in low:
            sys.exit(f'{name}: 产物含外部引用 ({pat})，违反自包含约束')
    return out


def main(argv):
    outdir = DEFAULT_OUT
    names, i = [], 0
    while i < len(argv):
        if argv[i] == '--out':
            if i + 1 >= len(argv):
                sys.exit('--out 需要一个目录参数')
            outdir = pathlib.Path(argv[i + 1]).resolve()
            i += 2
            continue
        names.append(argv[i])
        i += 1
    if not names:
        names = list(PAGES)
    for n in names:
        if n not in PAGES:
            sys.exit(f'未知页面: {n}（可选: {", ".join(PAGES)}）')
        if not (SRC / f'{n}.body.html').exists():
            sys.exit(f'缺少源文件: src/{n}.body.html')
    outdir.mkdir(parents=True, exist_ok=True)
    for n in names:
        out = render(n)
        dst = outdir / f'{OUT_NAME.get(n, n)}.html'
        with open(dst, 'w', encoding='utf-8', newline='') as f:
            f.write(out)
        rel = dst.relative_to(ROOT) if ROOT in dst.parents else dst
        print(f'{rel}  {len(out.encode("utf-8"))} B')


if __name__ == '__main__':
    main(sys.argv[1:])
