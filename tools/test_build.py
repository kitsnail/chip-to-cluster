#!/usr/bin/env python3
"""tools/build.py 的自包含守卫测试。只用标准库。

用法:
    python3 -I tools/test_build.py          # 或 npm test

守卫是「零 <script>、零外链」承诺的执行者，所以这里的每个反例都是一种
「看起来没写外链、实际会让浏览器去取外部资源」的写法。反例漏拦即测试失败。
"""
import importlib.util
import pathlib
import tempfile
import unittest

TOOLS = pathlib.Path(__file__).resolve().parent
REPO = TOOLS.parent

# python3 -I 不把脚本目录放进 sys.path，所以按路径加载 build.py。
_spec = importlib.util.spec_from_file_location('c2c_build', TOOLS / 'build.py')
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

# 一律拿已登记的 404 页做载体，不污染真实页面表。
PAGE = '404'


class GuardCase(unittest.TestCase):
    """把 build.SRC / build.SHARED 指向临时目录，对真实的 render() 路径做测试。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        (root / 'shared').mkdir()
        self._patch(build, 'SRC', root)
        self._patch(build, 'SHARED', root / 'shared')
        self.root = root

    def _patch(self, obj, name, value):
        old = getattr(obj, name)
        setattr(obj, name, value)
        self.addCleanup(setattr, obj, name, old)

    def render(self, body='<p>ok</p>', base_css='p{margin:0}', extra_css=None):
        (self.root / f'{PAGE}.body.html').write_text(body, encoding='utf-8')
        (self.root / 'shared' / 'base.css').write_text(base_css, encoding='utf-8')
        extra = self.root / f'{PAGE}.extra.css'
        if extra_css is None:
            extra.unlink(missing_ok=True)
        else:
            extra.write_text(extra_css, encoding='utf-8')
        return build.render(PAGE)

    def assertBlocked(self, **kw):
        with self.assertRaises(SystemExit) as cm:
            self.render(**kw)
        self.assertIn(PAGE, str(cm.exception))  # 报错须指出是哪一页


class BodyBlocked(GuardCase):
    """正文里的外部引用与脚本必须被拦下。"""

    CASES = {
        # 原守卫已覆盖，防回退
        'script 标签': '<script>1</script>',
        'script 大写': '<SCRIPT src="a.js"></SCRIPT>',
        '带引号的 http href': '<a href="http://x.example/">x</a>',
        '带引号的 https src': '<img src="https://x.example/a.png">',
        # 原守卫的漏洞：只认 href=" / src=" 紧跟 http 的字面写法
        '无引号 href': '<a href=http://x.example/>x</a>',
        '无引号 https src': '<img src=https://x.example/a.png>',
        '等号两侧有空格': '<a href = "http://x.example/">x</a>',
        '单引号后加空格': "<a href=\t'https://x.example/'>x</a>",
        '协议相对 src': '<img src="//x.example/a.png">',
        '协议相对 href': '<a href="//x.example/">x</a>',
        '大写协议': '<a href="HTTPS://x.example/">x</a>',
        '属性值里的字符引用': '<a href="&#104;ttp://x.example/">x</a>',
        '字符引用拆开协议里的空白': '<a href="ht&#9;tp://x.example/">x</a>',
        '反斜杠被浏览器当作斜杠': '<a href="\\\\x.example/">x</a>',
        'srcset': '<img src="a.png" srcset="b.png 1x, http://x.example/c.png 2x">',
        'srcset 协议相对': '<img srcset="//x.example/c.png 2x">',
        'poster': '<video poster="https://x.example/p.png"></video>',
        'form action': '<form action="https://x.example/post"></form>',
        'object data': '<object data="https://x.example/a.svg"></object>',
        'iframe': '<iframe src="https://x.example/"></iframe>',
        'link 样式表': '<link rel="stylesheet" href="https://x.example/a.css">',
        'meta refresh 外跳': '<meta http-equiv="refresh" content="0; url=https://x.example/">',
        'ftp 链接': '<a href="ftp://x.example/f">f</a>',
        # 行内 style
        '行内 style 的 url': '<div style="background:url(http://x.example/a.png)">x</div>',
        '行内 style 带引号 url': "<div style=\"background:url('//x.example/a.png')\">x</div>",
        '行内 style 的 @import': '<div style="@import url(a.css)">x</div>',
        # 正文里夹的 <style>
        '<style> 里的 url': '<style>p{background:url("https://x.example/a.png")}</style>',
        '<style> 里的 @import': '<style>@import "a.css";</style>',
        # 脚本的另一种入口
        'javascript: 链接': '<a href="javascript:alert(1)">x</a>',
        '事件处理属性': '<a href="a.html" onclick="alert(1)">x</a>',
        '事件处理属性大写': '<body ONLOAD="alert(1)"></body>',
    }

    def test_each_case_is_blocked(self):
        for label, body in self.CASES.items():
            with self.subTest(label):
                self.assertBlocked(body=body)


class CssBlocked(GuardCase):
    """base.css 与 <页名>.extra.css 是内联进产物的，同样要拦。"""

    CASES = {
        'url 带引号': 'p{background:url("https://x.example/a.png")}',
        'url 无引号': 'p{background:url(https://x.example/a.png)}',
        'url 协议相对': 'p{background:url(//x.example/a.png)}',
        'url 内有空白': 'p{background:url(  "http://x.example/a.png"  )}',
        'url 大写': 'p{background:URL(HTTP://x.example/a.png)}',
        'url 里的 CSS 转义': 'p{background:url(\\68ttp://x.example/a.png)}',
        '@import 字符串': '@import "https://x.example/a.css";',
        '@import url': '@import url(a.css);',
        'image-set 字符串': 'p{background:image-set("https://x.example/a.png" 1x)}',
        'font-face src': '@font-face{font-family:f;src:url(https://x.example/f.woff2)}',
    }

    def test_base_css(self):
        for label, css in self.CASES.items():
            with self.subTest(label):
                self.assertBlocked(base_css=css)

    def test_extra_css(self):
        for label, css in self.CASES.items():
            with self.subTest(label):
                self.assertBlocked(extra_css=css)


class Allowed(GuardCase):
    """守卫不能误杀：自包含的写法必须照常通过。"""

    CASES = {
        '站内相对链接': '<a href="30-glossary.html">术语</a>',
        '根路径链接': '<a href="/">首页</a>',
        '页内锚点': '<a href="#top">top</a>',
        '空 href': '<a href="">x</a>',
        '正文提到 URL 的文字': '<p>官方文档地址是 https://example.org/doc ，见出处页</p>',
        '<code> 里的 URL': '<code>curl http://127.0.0.1:8000/</code>',
        '非 URL 属性里的 URL 文字': '<p title="参考 https://example.org/">x</p>',
        'data: 内联图片': '<img src="data:image/png;base64,AAAA" alt="">',
        '内联 SVG 引用片段': '<svg><use href="#icon"></use></svg>',
        '行内 style 无外链': '<div style="margin:0;color:#333">x</div>',
        '正文 <style> 无外链': '<style>p{background:url(#grad)}</style>',
        'mailto 链接': '<a href="mailto:a@example.org">m</a>',
        '名字里带 on 的普通属性': '<a href="a.html" data-one="1" content="x">x</a>',
    }

    def test_each_case_passes(self):
        for label, body in self.CASES.items():
            with self.subTest(label):
                out = self.render(body=body)
                self.assertIn(body, out)

    def test_css_without_external_refs_passes(self):
        out = self.render(
            base_css='p{background:url(#g)} a{color:red}',
            extra_css='.x{background:url(data:image/png;base64,AAAA)}',
        )
        self.assertIn('url(#g)', out)
        self.assertIn('.x{background', out)


class RealSources(unittest.TestCase):
    """仓库里真实的页面必须全部通过守卫，且构建输出可复现。"""

    def test_every_registered_page_renders(self):
        for name in build.PAGES:
            with self.subTest(name):
                self.assertTrue(build.render(name).startswith('<!DOCTYPE html>'))

    def test_render_is_deterministic(self):
        for name in build.PAGES:
            with self.subTest(name):
                self.assertEqual(build.render(name), build.render(name))


if __name__ == '__main__':
    unittest.main(verbosity=2)
