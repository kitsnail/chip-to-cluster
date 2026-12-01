#!/usr/bin/env python3
"""S1 抓取：把一个 URL 存成落盘原文（ADR-0010），格式见 tools/verify_sources.py。

用法: python3 -I tools/mksource.py <url> <out_file> [--raw | --pdf] [--sidecar-only]
  默认：HTML 转纯文本（仅标准库，确定性：同一输入得同一输出）。
  --raw：原样保存（markdown/rst/txt 等源文件，必须是 UTF-8）。
  --pdf：用 Ghostscript（gs -sDEVICE=txtwrite）转纯文本后再落盘；论文与白皮书多为此种。
输出文件：头部 + 单独一行 --- + 正文；sha256 只覆盖正文字节。头部除 URL / 抓取日期 / sha256 外，
还有格式 2 的四个字段（ADR-0019）：格式: 2 / HTTP状态 / 原始sha256 / 去噪（转换规则与版本，
现为 full/1：全文转文本，不收窄；--raw 为 verbatim/1，--pdf 为 pdf-gs/1）。
同时在 <out_file> 旁落三个附属文件（<out_file>.raw 等，verify_sources.py 不当原文检查）：
  .raw   HTTP 响应原始字节，原样，不解码不改行；原始sha256 即它的哈希。
  .head  curl -D 的响应头（跟随重定向时含每一跳）。
  .ver   去噪之前对整份 HTML 扫出的版本证据（title、meta、版本选择器、正文自称）；仅 HTML 模式写。
--sidecar-only：不改 <out_file>（必须已存在），只重抓并写 .raw/.head/.ver；给旧原文补原始层用。
HTTP 非 200 则不写文件，退出码 3。走 curl --noproxy '*'（本机代理会静默返回空正文）。
落盘位置：scratch/topics/<slug>/sources/（本地，不入库）。
行为由 tools/test_mksource.py 钉住（npm test），改规则先改测试。
"""
import datetime
import hashlib
import html.parser
import pathlib
import re
import subprocess
import sys
import tempfile

SEP = b'\n---\n'


class Text(html.parser.HTMLParser):
    BLOCK = {'p', 'div', 'br', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'pre',
             'table', 'section', 'article', 'ul', 'ol', 'dt', 'dd', 'blockquote', 'td', 'th'}
    SKIP = {'script', 'style', 'noscript'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append('\n')

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.out.append('\n')

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def fetch(url):
    """返回 (HTTP 状态码, 响应体字节, 响应头文本)。"""
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        path = tmp.name
    with tempfile.NamedTemporaryFile(delete=False) as hdr:
        hpath = hdr.name
    r = subprocess.run(['curl', '--noproxy', '*', '-sL', '-m', '90', '-o', path, '-D', hpath,
                        '-w', '%{http_code}', url], capture_output=True, text=True)
    code = r.stdout.strip()
    data = pathlib.Path(path).read_bytes()
    head = pathlib.Path(hpath).read_text(encoding='utf-8', errors='replace')
    pathlib.Path(path).unlink()
    pathlib.Path(hpath).unlink()
    return code, data, head


VER = re.compile(r'^\s*v?\d+\.\d+(?:\.\d+)?(?:-[\w.]+)?\s*$')
VER_IN_TEXT = re.compile(r'\bv?\d+\.\d+(?:\.\d+)?\b')
META_KEYS = ('version', 'generator', 'docsearch', 'revision', 'release', 'branch')
CLAIM = re.compile(r'[^\n]*\b(?:for|since|in|is|are)\s+[A-Z][\w .-]{0,24}\s+v?\d+\.\d+[^\n]*')
MAX_CLAIMS = 6


class Scan(html.parser.HTMLParser):
    """扫版本痕迹：<title>、含 version 等字样的 <meta>、文字形如 v1.37 的 <a>/<option>。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.metas, self.picks = None, [], []
        self._cur, self._buf, self._in_title = None, [], False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'title':
            self._in_title, self._buf = True, []
        elif tag == 'meta':
            key = (a.get('name') or a.get('property') or '').lower()
            if any(k in key for k in META_KEYS) and a.get('content'):
                self.metas.append((key, a['content']))
        elif tag in ('a', 'option'):
            self._cur = (tag, a.get('href') or a.get('value') or '')
            self._buf = []

    def handle_endtag(self, tag):
        if tag == 'title' and self._in_title:
            self.title = ' '.join(''.join(self._buf).split())
            self._in_title = False
        elif tag in ('a', 'option') and self._cur:
            text = ' '.join(''.join(self._buf).split())
            # href 以 # 开头的是页内锚点（RFC 章节号 1.1、2.2.4 之类），不是版本。
            if VER.match(text) and not self._cur[1].startswith('#'):
                self.picks.append((self._cur[0], text, self._cur[1]))
            self._cur, self._buf = None, []

    def handle_data(self, data):
        if self._in_title or self._cur:
            self._buf.append(data)


def extract_versions(html_text, body_text):
    """在去噪之前对整份 HTML 扫版本证据，返回 .ver 的文本。启发式：JS 渲染的版本切换扫不到。"""
    s = Scan()
    s.feed(html_text)
    lines = ['## 版本证据（取自原始 HTML，去噪前）']
    if s.title:
        lines.append(f'title: {s.title}')
    for k, v in s.metas[:10]:
        lines.append(f'meta[{k}]: {v}')
    if s.picks:
        lines.append(f'版本选择器候选（{len(s.picks)} 项，按出现顺序）:')
        seen = set()
        for tag, text, href in s.picks:
            if text not in seen:
                seen.add(text)
                lines.append(f'  - {text}  <- <{tag}> {href}')
    else:
        lines.append('版本选择器候选: 未找到')
    seen, n = set(), 0
    for line in body_text.splitlines():
        line = line.strip()
        if len(line) <= 200 and VER_IN_TEXT.search(line) and CLAIM.match(line) and line not in seen:
            seen.add(line)
            lines.append(f'正文自称: {line}')
            n += 1
            if n >= MAX_CLAIMS:
                break
    return '\n'.join(lines) + '\n'


def pdf_to_text(data):
    """用 Ghostscript 把 PDF 字节转成纯文本；页面分隔的换页符折成换行。"""
    with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as src:
        src.write(data)
        src_path = src.name
    with tempfile.NamedTemporaryFile(suffix='.txt', delete=False) as dst:
        dst_path = dst.name
    try:
        r = subprocess.run(['gs', '-q', '-dNOPAUSE', '-dBATCH', '-sDEVICE=txtwrite',
                            '-o', dst_path, src_path], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or 'gs 转换失败')
        text = pathlib.Path(dst_path).read_text(encoding='utf-8', errors='replace')
    finally:
        pathlib.Path(src_path).unlink(missing_ok=True)
        pathlib.Path(dst_path).unlink(missing_ok=True)
    return text.replace('\f', '\n')


def derive(text, raw):
    """HTML → 纯文本（raw 时原样）。去噪规则 full/1：全文，不收窄。"""
    if raw:
        return text
    p = Text()
    p.feed(text)
    lines = [ln.strip() for ln in ''.join(p.out).splitlines()]
    return '\n'.join(ln for ln in lines if ln) + '\n'


def render_source(url, text, raw, date, meta=None):
    """返回落盘原文的字节：头部 + '---' + 正文。不联网，便于测试。

    meta 为 None 时写 v1 头（URL、抓取日期、sha256）；给了 {http_status, raw_sha256, denoise}
    则追加格式 2 的四个字段。
    """
    body = derive(text, raw).encode('utf-8')
    digest = hashlib.sha256(body).hexdigest()
    head = f'URL: {url}\n抓取日期: {date}\nsha256: {digest}\n'
    if meta:
        head += (f'格式: 2\nHTTP状态: {meta["http_status"]}\n'
                 f'原始sha256: {meta["raw_sha256"]}\n去噪: {meta["denoise"]}\n')
    return (head + '---\n').encode('utf-8') + body


def header_sha(blob):
    """取头部 sha256 字段；没有则返回空串。"""
    for line in blob.split(SEP, 1)[0].decode('utf-8', errors='replace').splitlines():
        if line.startswith('sha256:'):
            return line.partition(':')[2].strip()
    return ''


def main(argv):
    raw = '--raw' in argv
    pdf = '--pdf' in argv
    sidecar_only = '--sidecar-only' in argv
    args = [a for a in argv if a not in ('--raw', '--pdf', '--sidecar-only')]
    if raw and pdf:
        print('--raw 与 --pdf 只能选一个', file=sys.stderr)
        return 2
    if len(args) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    url, out = args
    out_path = pathlib.Path(out)
    if sidecar_only and not out_path.is_file():
        print(f'--sidecar-only 需要已存在的落盘原文：{out}', file=sys.stderr)
        return 2
    code, data, head_text = fetch(url)
    if code != '200':
        print(f'HTTP {code}，未写文件：{url}', file=sys.stderr)
        return 3
    if pdf:
        try:
            text = pdf_to_text(data)
        except (RuntimeError, FileNotFoundError) as e:
            print(f'PDF 转换失败（需要 gs）: {e}', file=sys.stderr)
            return 4
        raw = True  # 转换结果已是纯文本，不再按 HTML 处理
        denoise = 'pdf-gs/1'
    else:
        try:
            text = data.decode('utf-8')
        except UnicodeDecodeError:
            print('响应不是 UTF-8，未写文件', file=sys.stderr)
            return 4
        denoise = 'verbatim/1' if raw else 'full/1'
    raw_digest = hashlib.sha256(data).hexdigest()
    meta = {'http_status': code, 'raw_sha256': raw_digest, 'denoise': denoise}
    blob = render_source(url, text, raw, datetime.date.today().isoformat(), meta)
    write_sidecar = lambda suffix, payload: pathlib.Path(out + suffix).write_bytes(payload)
    write_sidecar('.raw', data)
    write_sidecar('.head', head_text.encode('utf-8'))
    if not raw:
        write_sidecar('.ver', extract_versions(text, derive(text, False)).encode('utf-8'))
    new_sha, body = header_sha(blob), blob.split(SEP, 1)[1]
    if sidecar_only:
        note = '' if header_sha(out_path.read_bytes()) == new_sha else '；注意：现在抓到的正文与旧原文 sha256 不同，页面可能已改版'
        print(f'OK {out}.raw/.head/.ver 已写，原始sha256={raw_digest[:12]}…{note}')
        return 0
    out_path.write_bytes(blob)
    print(f'OK {out} 正文 {len(body)} 字节 sha256={new_sha[:12]}… 原始sha256={raw_digest[:12]}…')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
