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


PAGE = ('<html><head><title>Pods | Kubernetes</title><meta name="docsearch:version" content="v1.37">'
        '</head><body><nav><a href="/docs/v1.36/">v1.36</a><a href="#2.1">2.1</a>'
        '<select><option value="/v1.35/">v1.35</option></select></nav>'
        '<main><p>This feature is stable since Kubernetes v1.20.</p></main></body></html>')


class RenderSourceV2(unittest.TestCase):
    META = {'http_status': '200', 'raw_sha256': 'a' * 64, 'denoise': 'full/1'}

    def test_v2_header_fields_and_body_hash_unchanged(self):
        v1 = ms.render_source(URL, HTML, False, '2026-11-30')
        v2 = ms.render_source(URL, HTML, False, '2026-11-30', self.META)
        f1, b1, _ = vs.split_source(v1)
        f2, b2, _ = vs.split_source(v2)
        self.assertEqual(b1, b2)
        self.assertEqual(f1['sha256'], f2['sha256'])
        self.assertEqual((f2['格式'], f2['HTTP状态'], f2['原始sha256'], f2['去噪']),
                         ('2', '200', 'a' * 64, 'full/1'))

    def test_v2_output_passes_checks(self):
        blob = ms.render_source(URL, HTML, False, '2026-11-30', self.META)
        self.assertEqual(vs.check_source(blob)[0], [])


class ExtractVersions(unittest.TestCase):
    def test_collects_title_meta_selector_and_self_claim(self):
        text = ms.extract_versions(PAGE, 'This feature is stable since Kubernetes v1.20.\n')
        self.assertIn('title: Pods | Kubernetes', text)
        self.assertIn('meta[docsearch:version]: v1.37', text)
        self.assertIn('v1.36', text)
        self.assertIn('v1.35', text)
        self.assertIn('正文自称: This feature is stable since Kubernetes v1.20.', text)

    def test_fragment_anchors_are_not_versions(self):
        self.assertNotIn('2.1', ms.extract_versions(PAGE, '').split('版本选择器')[1])

    def test_self_claims_capped_at_six(self):
        body = ''.join(f'Supported for Kubernetes v1.{i}\n' for i in range(20))
        self.assertEqual(ms.extract_versions('<html></html>', body).count('正文自称:'), 6)

    def test_is_deterministic(self):
        self.assertEqual(ms.extract_versions(PAGE, 'x'), ms.extract_versions(PAGE, 'x'))


class MainOffline(unittest.TestCase):
    def run_main(self, argv, data=HTML.encode(), code='200', head='HTTP/2 200\r\netag: "x"\r\n'):
        old = ms.fetch
        ms.fetch = lambda url: (code, data, head)
        try:
            return ms.main(argv)
        finally:
            ms.fetch = old

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)
        self.out = self.dir / 'a.txt'

    def test_writes_txt_raw_head_ver(self):
        self.assertEqual(self.run_main([URL, str(self.out)]), 0)
        raw = pathlib.Path(str(self.out) + '.raw').read_bytes()
        self.assertEqual(raw, HTML.encode())
        self.assertIn('etag', pathlib.Path(str(self.out) + '.head').read_text())
        self.assertTrue(pathlib.Path(str(self.out) + '.ver').exists())
        fields, body, _ = vs.split_source(self.out.read_bytes())
        import hashlib
        self.assertEqual(fields['原始sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(fields['格式'], '2')
        self.assertEqual(fields['去噪'], 'full/1')

    def test_raw_mode_has_no_ver_and_other_denoise_tag(self):
        self.assertEqual(self.run_main([URL, str(self.out), '--raw'], data=b'# t\n'), 0)
        self.assertFalse(pathlib.Path(str(self.out) + '.ver').exists())
        self.assertEqual(vs.split_source(self.out.read_bytes())[0]['去噪'], 'verbatim/1')

    def test_non_200_writes_nothing(self):
        self.assertEqual(self.run_main([URL, str(self.out)], code='404'), 3)
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_sidecar_only_leaves_txt_untouched(self):
        self.out.write_bytes(b'OLD')
        self.assertEqual(self.run_main([URL, str(self.out), '--sidecar-only']), 0)
        self.assertEqual(self.out.read_bytes(), b'OLD')
        self.assertTrue(pathlib.Path(str(self.out) + '.raw').exists())
        self.assertTrue(pathlib.Path(str(self.out) + '.head').exists())
        self.assertTrue(pathlib.Path(str(self.out) + '.ver').exists())

    def test_sidecar_only_without_existing_txt_is_error(self):
        self.assertEqual(self.run_main([URL, str(self.out), '--sidecar-only']), 2)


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
