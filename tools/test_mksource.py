#!/usr/bin/env python3
"""tools/mksource.py 的测试。只用标准库；不联网（只测 render_source，抓取走 curl 不在此测）。

用法:
    python3 -I tools/test_mksource.py   # 或 npm test
"""
import importlib.util
import pathlib
import subprocess
import sys
import tempfile
import unittest

TOOLS = pathlib.Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location('c2c_' + name, TOOLS / (name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ms = load('mksource')
vs = load('verify_sources')

URL = 'https://example.com/doc.html'
HTML = ('<html><head><style>p{color:red}</style><script>var x = 1;</script></head><body>'
        '<h1>标题</h1><p>第一段，含 <b>加粗</b>。</p><ul><li>甲</li><li>乙</li></ul>'
        '<noscript>请启用脚本</noscript><table><tr><td>格一</td><td>格二</td></tr></table>'
        '</body></html>')


class RenderSource(unittest.TestCase):
    def test_output_passes_verify_sources_checks(self):
        blob = ms.render_source(URL, HTML, False, '2026-11-30')
        errors, text = vs.check_source(blob)
        self.assertEqual(errors, [])
        self.assertIn('第一段，含 加粗。', text)

    def test_header_has_url_date_and_body_hash(self):
        blob = ms.render_source(URL, HTML, False, '2026-11-30')
        fields, body, errors = vs.split_source(blob)
        self.assertEqual(errors, [])
        self.assertEqual(fields['URL'], URL)
        self.assertEqual(fields['抓取日期'], '2026-11-30')
        import hashlib
        self.assertEqual(fields['sha256'], hashlib.sha256(body).hexdigest())

    def test_html_mode_drops_script_style_noscript_and_tags(self):
        text = vs.check_source(ms.render_source(URL, HTML, False, '2026-11-30'))[1]
        for gone in ('var x', 'color:red', '请启用脚本', '<b>', '<p>'):
            self.assertNotIn(gone, text)

    def test_html_mode_puts_each_table_cell_and_list_item_on_its_own_line(self):
        text = vs.check_source(ms.render_source(URL, HTML, False, '2026-11-30'))[1]
        lines = text.splitlines()
        for item in ('甲', '乙', '格一', '格二'):
            self.assertIn(item, lines)

    def test_html_mode_is_deterministic(self):
        a = ms.render_source(URL, HTML, False, '2026-11-30')
        b = ms.render_source(URL, HTML, False, '2026-11-30')
        self.assertEqual(a, b)

    def test_raw_mode_keeps_body_unchanged(self):
        raw = '# 标题\n\n  缩进行\n| a | b |\n'
        blob = ms.render_source(URL, raw, True, '2026-11-30')
        errors, text = vs.check_source(blob)
        self.assertEqual(errors, [])
        self.assertEqual(text, raw)


class PdfMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import shutil
        if not shutil.which('gs'):
            raise unittest.SkipTest('没有 gs')
        cls.ps = ('%!PS\n/Helvetica findfont 12 scalefont setfont\n72 720 moveto '
                  '(RoCEv2 is encapsulated in UDP/IP.) show\nshowpage\n')

    def make_pdf(self):
        with tempfile.NamedTemporaryFile(suffix='.ps', delete=False) as src:
            src.write(self.ps.encode())
            ps_path = src.name
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as dst:
            pdf_path = dst.name
        try:
            subprocess.run(['gs', '-q', '-dNOPAUSE', '-dBATCH', '-sDEVICE=pdfwrite',
                            '-o', pdf_path, ps_path], check=True)
            return pathlib.Path(pdf_path).read_bytes()
        finally:
            pathlib.Path(ps_path).unlink(missing_ok=True)
            pathlib.Path(pdf_path).unlink(missing_ok=True)

    def test_pdf_text_is_extractable_and_passes_checks(self):
        text = ms.pdf_to_text(self.make_pdf())
        self.assertIn('encapsulated in UDP/IP', text)
        errors, body = vs.check_source(ms.render_source(URL, text, True, '2026-11-30'))
        self.assertEqual(errors, [])

    def test_form_feed_becomes_newline(self):
        self.assertNotIn('\f', ms.pdf_to_text(self.make_pdf()))


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-I', str(TOOLS / 'mksource.py'), *args],
                              capture_output=True, text=True)

    def test_wrong_argument_count_exits_2_with_usage(self):
        r = self.run_cli('only-one-arg')
        self.assertEqual(r.returncode, 2)
        self.assertIn('用法', r.stderr)

    def test_raw_and_pdf_together_exit_2(self):
        r = self.run_cli('https://example.com/x', 'out.txt', '--raw', '--pdf')
        self.assertEqual(r.returncode, 2)
        self.assertIn('只能选一个', r.stderr)


if __name__ == '__main__':
    unittest.main()
