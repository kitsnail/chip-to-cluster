#!/usr/bin/env python3
"""S1 抓取：把一个 URL 存成落盘原文（ADR-0010），格式见 tools/verify_sources.py。

用法: python3 -I tools/mksource.py <url> <out_file> [--raw]
  默认：HTML 转纯文本（仅标准库，确定性：同一输入得同一输出）。
  --raw：原样保存（markdown/rst/txt 等源文件，必须是 UTF-8）。
输出文件：URL / 抓取日期 / sha256 三行头 + 单独一行 --- + 正文；sha256 只覆盖正文字节。
HTTP 非 200 则不写文件，退出码 3。走 curl --noproxy '*'（本机代理会静默返回空正文）。
落盘位置：scratch/topics/<slug>/sources/（本地，不入库）。
行为由 tools/test_mksource.py 钉住（npm test），改规则先改测试。
"""
import datetime
import hashlib
import html.parser
import pathlib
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
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        path = tmp.name
    r = subprocess.run(['curl', '--noproxy', '*', '-sL', '-m', '90', '-o', path,
                        '-w', '%{http_code}', url], capture_output=True, text=True)
    code = r.stdout.strip()
    data = pathlib.Path(path).read_bytes()
    pathlib.Path(path).unlink()
    return code, data


def render_source(url, text, raw, date):
    """返回落盘原文的字节：头部（URL、抓取日期、sha256）+ '---' + 正文。不联网，便于测试。"""
    if not raw:
        p = Text()
        p.feed(text)
        lines = [ln.strip() for ln in ''.join(p.out).splitlines()]
        text = '\n'.join(ln for ln in lines if ln) + '\n'
    body = text.encode('utf-8')
    digest = hashlib.sha256(body).hexdigest()
    head = f'URL: {url}\n抓取日期: {date}\nsha256: {digest}\n---\n'.encode('utf-8')
    return head + body


def main(argv):
    raw = '--raw' in argv
    args = [a for a in argv if a != '--raw']
    if len(args) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    url, out = args
    code, data = fetch(url)
    if code != '200':
        print(f'HTTP {code}，未写文件：{url}', file=sys.stderr)
        return 3
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        print('响应不是 UTF-8，未写文件', file=sys.stderr)
        return 4
    blob = render_source(url, text, raw, datetime.date.today().isoformat())
    pathlib.Path(out).write_bytes(blob)
    head, body = blob.split(SEP, 1)
    digest = head.decode('utf-8').rsplit('sha256: ', 1)[1].strip()
    print(f'OK {out} 正文 {len(body)} 字节 sha256={digest[:12]}…')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
