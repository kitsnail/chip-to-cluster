#!/usr/bin/env python3
"""tools/gen_s3_tables.py 的测试。只用标准库；全部用临时目录造数据，不联网，不读 scratch/。

用法:
    python3 -I tools/test_gen_s3_tables.py   # 或 npm test
"""
import importlib.util
import pathlib
import subprocess
import sys
import tempfile
import unittest

TOOLS = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('c2c_gen_s3_tables', TOOLS / 'gen_s3_tables.py')
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)

HEAD = '| 论断 | 类型 | 出处 | 取用日期 | 版本或配置 | 原文文件 | 原文摘录 | 位置 |\n' \
       '| --- | --- | --- | --- | --- | --- | --- | --- |\n'


def row(n, quote=None, pos=None):
    q = quote if quote is not None else f'摘录{n}摘录{n}'
    return (f'| 论断{n} | 官方文档 | https://example.com/{n} | 2026-11-30 | v1 | f{n}.txt '
            f'| {q} | {pos if pos is not None else f"L{n}"} |\n')


def notes(count, prelude=''):
    return prelude + HEAD + ''.join(row(i) for i in range(1, count + 1))


class NumberedRows(unittest.TestCase):
    def test_numbers_follow_register_order_from_one(self):
        rows = g.numbered_rows(notes(3))
        self.assertEqual([r['论断'] for r in rows], ['论断1', '论断2', '论断3'])

    def test_other_tables_before_the_register_do_not_shift_numbers(self):
        prelude = '# 登记表\n\n| 说明 | 值 |\n| --- | --- |\n| 甲 | 乙 |\n\n'
        rows = g.numbered_rows(notes(2, prelude))
        self.assertEqual(rows[0]['论断'], '论断1')

    def test_escaped_pipe_in_quote_is_restored_not_nul(self):
        rows = g.numbered_rows(HEAD + row(1, quote='A \\| B 的摘录'))
        self.assertEqual(rows[0]['原文摘录'], 'A | B 的摘录')

    def test_malformed_row_raises(self):
        bad = HEAD + '| 只有三列 | 官方文档 | x |\n'
        with self.assertRaises(ValueError):
            g.numbered_rows(bad)


class Render(unittest.TestCase):
    def test_each_entry_is_keyed_by_printed_number(self):
        rows = g.numbered_rows(notes(5))
        text = g.render(rows, 2, 4)
        self.assertEqual([ln for ln in text.splitlines() if ln.startswith('#')], ['#2', '#3', '#4'])
        self.assertIn('论断3', text)
        self.assertNotIn('论断1', text)
        self.assertNotIn('论断5', text)

    def test_entry_carries_file_position_and_quote(self):
        rows = g.numbered_rows(notes(2))
        text = g.render(rows, 2, 2)
        self.assertIn('原文文件：f2.txt  位置：L2', text)
        self.assertIn('摘录：摘录2摘录2', text)

    def test_numbering_stays_aligned_past_sixty_rows(self):
        # 回归：#49 的 S3 里，第 61 行以后序号相对登记表错位了 2。
        rows = g.numbered_rows(notes(70))
        text = g.render(rows, 61, 70)
        blocks = text.split('\n\n')
        for block in blocks:
            n = int(block.splitlines()[0][1:])
            self.assertIn(f'论断{n}\n', block)

    def test_out_of_range_raises(self):
        rows = g.numbered_rows(notes(3))
        for a, b in ((0, 2), (2, 4), (3, 2)):
            with self.assertRaises(ValueError):
                g.render(rows, a, b)


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-I', str(TOOLS / 'gen_s3_tables.py'), *args],
                              capture_output=True, text=True)

    def test_writes_output_file(self):
        with tempfile.TemporaryDirectory() as d:
            topic = pathlib.Path(d) / 'topic'
            topic.mkdir()
            (topic / 'notes.md').write_text(notes(3), encoding='utf-8')
            out = pathlib.Path(d) / 's3in.md'
            r = self.run_cli(str(topic), '1:2', str(out))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('#1', out.read_text(encoding='utf-8'))
            self.assertIn('登记表共 3 条', r.stdout)

    def test_out_of_range_exits_1_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            topic = pathlib.Path(d) / 'topic'
            topic.mkdir()
            (topic / 'notes.md').write_text(notes(3), encoding='utf-8')
            out = pathlib.Path(d) / 's3in.md'
            r = self.run_cli(str(topic), '1:9', str(out))
            self.assertEqual(r.returncode, 1)
            self.assertFalse(out.exists())

    def test_missing_notes_exits_1(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.run_cli(d, '1:2', str(pathlib.Path(d) / 'o.md'))
            self.assertEqual(r.returncode, 1)

    def test_wrong_usage_exits_2(self):
        self.assertEqual(self.run_cli('x').returncode, 2)


if __name__ == '__main__':
    unittest.main()
