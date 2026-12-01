#!/usr/bin/env python3
"""tools/verify_sources.py 的测试。只用标准库；全部用临时目录造数据，不联网，不读 scratch/。

用法:
    python3 -I tools/test_verify_sources.py   # 或 npm test
"""
import hashlib
import importlib.util
import pathlib
import subprocess
import sys
import tempfile
import unittest

TOOLS = pathlib.Path(__file__).resolve().parent

# python3 -I 不把脚本目录放进 sys.path，所以按路径加载。
_spec = importlib.util.spec_from_file_location('c2c_verify_sources', TOOLS / 'verify_sources.py')
vs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vs)

COLS = ['论断', '类型', '出处', '取用日期', '版本或配置', '原文文件', '原文摘录', '位置']
SRC_URL = 'https://example.com/spec.html'
SRC_BODY = ('RoCEv2 封装在 UDP/IP 中，目的端口 4791。\n'
            '无损模式依赖 PFC，且无损不等于永不丢包。\n')


def row(claim='论断甲', kind='官方文档', src='官方规格 第 3 节', date='2026-11-29',
        cfg='v1.0', file='spec.txt', quote='目的端口 4791', pos='§3'):
    return dict(zip(COLS, [claim, kind, src, date, cfg, file, quote, pos]))


def table(rows, cols=COLS):
    lines = ['| ' + ' | '.join(cols) + ' |', '|' + '---|' * len(cols)]
    for r in rows:
        lines.append('| ' + ' | '.join(r[c] for c in cols) + ' |')
    return '\n'.join(lines) + '\n'


def source(body=SRC_BODY, url=SRC_URL, date='2026-11-29', sha='auto'):
    """造一份落盘原文：头部三行 + '---' + 正文字节。sha='auto' 取正文真实哈希；None 则不写该行。"""
    data = body.encode('utf-8')
    head = ''
    if url is not None:
        head += f'URL: {url}\n'
    if date is not None:
        head += f'抓取日期: {date}\n'
    if sha is not None:
        digest = hashlib.sha256(data).hexdigest() if sha == 'auto' else sha
        head += f'sha256: {digest}\n'
    return head.encode('utf-8') + b'---\n' + data


class TopicCase(unittest.TestCase):
    def topic(self, notes=None, sources=None, with_sources_dir=True):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        t = pathlib.Path(tmp.name)
        if notes is not None:
            (t / 'notes.md').write_text(notes, encoding='utf-8')
        if with_sources_dir:
            (t / 'sources').mkdir()
        for name, data in (sources or {}).items():
            (t / 'sources' / name).write_bytes(data)
        return t

    def problems(self, **kw):
        problems, _claims, _sources = vs.verify_topic(self.topic(**kw))
        return problems

    def assertPass(self, problems):
        self.assertEqual(problems, [])

    def assertFailsWith(self, problems, *fragments):
        self.assertTrue(problems, 'expected FAIL, got PASS')
        for frag in fragments:
            self.assertTrue(any(frag in p for p in problems),
                            f'no problem mentions {frag!r}: {problems}')


class NormalizeTest(unittest.TestCase):
    def test_collapses_whitespace_and_trims(self):
        self.assertEqual(vs.normalize('  a \n\t b  c '), 'a b c')

    def test_does_not_fold_fullwidth_punctuation(self):
        # 全半角不归一：规则只折叠空白，避免把不同的字符当成同一个。
        self.assertEqual(vs.normalize('a，b'), 'a，b')
        self.assertNotEqual(vs.normalize('a，b'), vs.normalize('a,b'))


class SourceHeaderTest(unittest.TestCase):
    def test_valid_header_has_no_errors(self):
        fields, body, errs = vs.split_source(source())
        self.assertEqual(errs, [])
        self.assertEqual(body.decode('utf-8'), SRC_BODY)
        check_errs, text = vs.check_source(source())
        self.assertEqual(check_errs, [])
        self.assertEqual(text, SRC_BODY)

    def test_sha_mismatch_is_reported(self):
        wrong = hashlib.sha256(b'other').hexdigest()
        check_errs, _ = vs.check_source(source(sha=wrong))
        self.assertTrue(any('sha256' in e for e in check_errs), check_errs)

    def test_missing_url_is_reported(self):
        check_errs, _ = vs.check_source(source(url=None))
        self.assertTrue(any('URL' in e for e in check_errs), check_errs)

    def test_missing_fetch_date_is_reported(self):
        check_errs, _ = vs.check_source(source(date=None))
        self.assertTrue(any('抓取日期' in e for e in check_errs), check_errs)

    def test_invalid_fetch_date_is_reported(self):
        check_errs, _ = vs.check_source(source(date='2026-13-45'))
        self.assertTrue(any('抓取日期' in e for e in check_errs), check_errs)

    def test_missing_sha_is_reported(self):
        check_errs, _ = vs.check_source(source(sha=None))
        self.assertTrue(any('sha256' in e for e in check_errs), check_errs)

    def test_missing_terminator_is_reported(self):
        data = source().replace(b'---\n', b'', 1)
        check_errs, _ = vs.check_source(data)
        self.assertTrue(check_errs)


class RegisterTest(unittest.TestCase):
    def test_rows_carry_line_numbers(self):
        text = '# 标题\n\n' + table([row(), row(claim='论断乙')])
        rows, errs = vs.parse_register(text)
        self.assertEqual(errs, [])
        self.assertEqual([lineno for lineno, _ in rows], [5, 6])
        self.assertEqual(rows[1][1]['论断'], '论断乙')

    def test_escaped_pipe_stays_inside_cell(self):
        text = table([row(quote='甲 \\| 乙')])
        rows, errs = vs.parse_register(text)
        self.assertEqual(errs, [])
        self.assertEqual(rows[0][1]['原文摘录'], '甲 | 乙')

    def test_no_register_table_gives_no_rows(self):
        rows, errs = vs.parse_register('| a | b |\n|---|---|\n| 1 | 2 |\n')
        self.assertEqual(rows, [])

    def test_column_count_mismatch_is_reported(self):
        text = table([row()]).replace('| 论断甲 |', '| 论断甲 | 多出的一格 |', 1)
        rows, errs = vs.parse_register(text)
        self.assertTrue(any('列数' in e for e in errs), errs)


class VerifyTopicTest(TopicCase):
    def test_all_hits_pass(self):
        notes = table([row(), row(claim='论断乙', quote='无损不等于永不丢包')])
        self.assertPass(self.problems(notes=notes, sources={'spec.txt': source()}))

    def test_excerpt_not_in_source_fails_with_line(self):
        notes = table([row(quote='目的端口 9999')])
        problems = self.problems(notes=notes, sources={'spec.txt': source()})
        self.assertFailsWith(problems, 'notes.md:3', '摘录')

    def test_too_short_excerpt_fails_even_if_it_is_a_substring(self):
        # 单个字符几乎必然命中原文，等于没核对：摘录须有最小长度。
        rows = table([row(quote='R')])
        problems = self.problems(notes=rows, sources={'spec.txt': source()})
        self.assertFailsWith(problems, 'notes.md:3', '过短')

    def test_excerpt_of_minimum_length_passes(self):
        quote = '目的端口 4791'  # 归一化后 9 个字符
        self.assertGreaterEqual(len(quote), vs.MIN_QUOTE_CHARS)
        rows = table([row(quote=quote)])
        self.assertPass(self.problems(notes=rows, sources={'spec.txt': source()}))

    def test_whitespace_and_newline_differences_pass(self):
        body = 'RoCEv2 封装在 UDP/IP 中，目的端口\n    4791。\n'
        notes = table([row(quote='目的端口 4791')])
        self.assertPass(self.problems(notes=notes, sources={'spec.txt': source(body)}))

    def test_fullwidth_vs_halfwidth_is_a_mismatch(self):
        notes = table([row(quote='UDP/IP 中,目的端口 4791')])
        problems = self.problems(notes=notes, sources={'spec.txt': source()})
        self.assertFailsWith(problems, '摘录')

    def test_empty_excerpt_fails(self):
        notes = table([row(quote='')])
        self.assertFailsWith(self.problems(notes=notes, sources={'spec.txt': source()}), '摘录')

    def test_empty_source_field_fails(self):
        notes = table([row(src='')])
        self.assertFailsWith(self.problems(notes=notes, sources={'spec.txt': source()}), '出处')

    def test_invalid_type_fails(self):
        notes = table([row(kind='博客')])
        self.assertFailsWith(self.problems(notes=notes, sources={'spec.txt': source()}), '类型')

    def test_invalid_claim_date_fails(self):
        notes = table([row(date='昨天')])
        self.assertFailsWith(self.problems(notes=notes, sources={'spec.txt': source()}), '取用日期')

    def test_empty_version_or_config_fails(self):
        notes = table([row(cfg='')])
        self.assertFailsWith(self.problems(notes=notes, sources={'spec.txt': source()}), '版本或配置')

    def test_missing_column_fails(self):
        cols = [c for c in COLS if c != '版本或配置']
        notes = table([row()], cols=cols)
        self.assertFailsWith(self.problems(notes=notes, sources={'spec.txt': source()}), '版本或配置')

    def test_empty_register_fails(self):
        notes = table([])
        self.assertFailsWith(self.problems(notes=notes, sources={'spec.txt': source()}), '论断')

    def test_no_notes_file_fails(self):
        self.assertFailsWith(self.problems(notes=None, sources={'spec.txt': source()}), 'notes.md')

    def test_missing_source_file_fails(self):
        notes = table([row()])
        self.assertFailsWith(self.problems(notes=notes, sources={}), 'spec.txt')

    def test_path_traversal_name_is_rejected(self):
        notes = table([row(file='../spec.txt')])
        self.assertFailsWith(self.problems(notes=notes, sources={'spec.txt': source()}), '原文文件')

    def test_bad_source_header_fails_the_file(self):
        notes = table([row()])
        bad = source(sha=hashlib.sha256(b'x').hexdigest())
        problems = self.problems(notes=notes, sources={'spec.txt': bad})
        self.assertFailsWith(problems, 'spec.txt', 'sha256')

    def test_only_the_bad_row_fails(self):
        notes = table([row(), row(claim='论断乙', quote='编造的转述')])
        problems = self.problems(notes=notes, sources={'spec.txt': source()})
        row_problems = [p for p in problems if 'notes.md' in p]
        self.assertEqual(len(row_problems), 1, problems)
        self.assertIn('notes.md:4', row_problems[0])

    def test_regression_roce_style_paraphrase_fails(self):
        # note-roce 的情形：摘录是搜索摘要式的转述，原文里并没有这句话。
        body = ('RoCEv2 encapsulates RDMA in UDP/IP, destination port 4791.\n'
                'Lossless operation relies on PFC.\n')
        notes = table([row(quote='RoCE 无损需要 PFC，且无损并不意味着永不丢包')])
        problems = self.problems(notes=notes, sources={'spec.txt': source(body)})
        self.assertFailsWith(problems, '摘录')

    def test_regression_gdr_style_two_of_sixteen_fail(self):
        # note-gdr 的情形：16 条里 2 条无原文。
        body = ''.join(f'句子 {i}：某规格为 {i} 号。\n' for i in range(1, 15))
        rows = [row(claim=f'论断 {i}', quote=f'句子 {i}：某规格为 {i} 号。') for i in range(1, 15)]
        rows += [row(claim=f'论断 {i}', quote=f'搜索摘要转述 {i}') for i in (15, 16)]
        problems = self.problems(notes=table(rows), sources={'spec.txt': source(body)})
        row_problems = [p for p in problems if 'notes.md' in p]
        self.assertEqual(len(row_problems), 2, problems)


def source_v2(body=SRC_BODY, raw=b'<html>raw</html>', **over):
    """格式 2 的原文：多四个头字段。over 可覆盖或用 None 删除某个字段。"""
    data = body.encode('utf-8')
    f = {'URL': SRC_URL, '抓取日期': '2026-11-29', 'sha256': hashlib.sha256(data).hexdigest(),
         '格式': '2', 'HTTP状态': '200', '原始sha256': hashlib.sha256(raw).hexdigest(),
         '去噪': 'full/1'}
    f.update(over)
    head = ''.join(f'{k}: {v}\n' for k, v in f.items() if v is not None)
    return head.encode('utf-8') + b'---\n' + data


class FormatV2Test(TopicCase):
    NOTES = table([row()])

    def test_v2_header_passes(self):
        self.assertPass(self.problems(notes=self.NOTES, sources={'spec.txt': source_v2()}))

    def test_v1_without_format_field_still_passes(self):
        self.assertPass(self.problems(notes=self.NOTES, sources={'spec.txt': source()}))

    def test_unknown_format_is_reported(self):
        p = self.problems(notes=self.NOTES, sources={'spec.txt': source_v2(格式='3')})
        self.assertFailsWith(p, '格式')

    def test_v2_requires_http_200(self):
        p = self.problems(notes=self.NOTES, sources={'spec.txt': source_v2(HTTP状态='404')})
        self.assertFailsWith(p, 'HTTP状态')
        p = self.problems(notes=self.NOTES, sources={'spec.txt': source_v2(HTTP状态=None)})
        self.assertFailsWith(p, 'HTTP状态')

    def test_v2_requires_raw_sha256_hex64(self):
        p = self.problems(notes=self.NOTES, sources={'spec.txt': source_v2(原始sha256='abc')})
        self.assertFailsWith(p, '原始sha256')
        p = self.problems(notes=self.NOTES, sources={'spec.txt': source_v2(原始sha256=None)})
        self.assertFailsWith(p, '原始sha256')

    def test_v2_requires_denoise_field(self):
        p = self.problems(notes=self.NOTES, sources={'spec.txt': source_v2(去噪=None)})
        self.assertFailsWith(p, '去噪')


class SidecarTest(TopicCase):
    NOTES = table([row()])

    def test_sidecars_are_not_checked_as_sources(self):
        raw = b'<html>raw</html>'
        srcs = {'spec.txt': source_v2(raw=raw), 'spec.txt.raw': raw,
                'spec.txt.head': b'HTTP/2 200\r\n', 'spec.txt.ver': b'title: x\n'}
        problems, _c, n = vs.verify_topic(self.topic(notes=self.NOTES, sources=srcs))
        self.assertEqual(problems, [])
        self.assertEqual(n, 1)

    def test_raw_sidecar_hash_must_match_header(self):
        srcs = {'spec.txt': source_v2(raw=b'<html>raw</html>'), 'spec.txt.raw': b'tampered'}
        self.assertFailsWith(self.problems(notes=self.NOTES, sources=srcs), '原始sha256', '.raw')

    def test_missing_raw_sidecar_is_allowed(self):
        self.assertPass(self.problems(notes=self.NOTES, sources={'spec.txt': source_v2()}))


class CliTest(TopicCase):
    script = TOOLS / 'verify_sources.py'

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-I', str(self.script), *args],
                              capture_output=True, text=True)

    def test_pass_exits_zero(self):
        t = self.topic(notes=table([row()]), sources={'spec.txt': source()})
        self.assertEqual(self.run_cli(str(t)).returncode, 0)

    def test_fail_exits_nonzero_and_prints_fail(self):
        t = self.topic(notes=table([row(quote='不存在的句子')]), sources={'spec.txt': source()})
        r = self.run_cli(str(t))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('FAIL', r.stdout)

    def test_no_args_is_usage_error(self):
        self.assertEqual(self.run_cli().returncode, 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
