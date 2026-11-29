#!/usr/bin/env python3
"""S3 输入生成（ADR-0010）：由脚本从登记表 notes.md 生成带序号的核对输入，核对者按印出的 #N 作答。

背景：让核对者自己数登记表的行，序号会错位（#49 的 S3 里，第 61 行以后整体错了 2，
「范围与口径」列整列对不上）。序号必须由脚本印出，核对结论用 #N 对回登记表。

用法: python3 -I tools/gen_s3_tables.py <topic_dir> <start>:<end> <out_file>
  <topic_dir>  scratch/topics/<slug>，读其中的 notes.md；序号 = 登记表数据行的顺序，从 1 起
  <start>:<end>  闭区间，如 1:60；一次给一个核对者的量不宜超过 60 条
输出每条：
  #N
  论断：…
  原文文件：…  位置：…
  摘录：…
行为由 tools/test_gen_s3_tables.py 钉住（npm test），改规则先改测试。
"""
import importlib.util
import pathlib
import sys

TOOLS = pathlib.Path(__file__).resolve().parent

# python3 -I 不把脚本目录放进 sys.path，所以按路径加载。
_spec = importlib.util.spec_from_file_location('c2c_verify_sources', TOOLS / 'verify_sources.py')
vs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vs)


def numbered_rows(notes_text):
    """返回登记表的数据行列表（每行 {列名: 值}），顺序即序号 1..N。表格式有误则抛 ValueError。"""
    rows, errors = vs.parse_register(notes_text)
    if errors:
        raise ValueError('；'.join(errors))
    return [cells for _, cells in rows]


def render(rows, start, end):
    """渲染序号 start..end（含）的核对输入。越界抛 ValueError。"""
    if not 1 <= start <= end <= len(rows):
        raise ValueError(f'区间 {start}:{end} 越界，登记表共 {len(rows)} 条')
    out = []
    for n in range(start, end + 1):
        c = rows[n - 1]
        out.append(f'#{n}\n论断：{c.get("论断", "")}\n'
                   f'原文文件：{c.get("原文文件", "")}  位置：{c.get("位置", "")}\n'
                   f'摘录：{c.get("原文摘录", "")}\n')
    return '\n'.join(out)


def main(argv):
    if len(argv) != 3 or ':' not in argv[1]:
        print(__doc__, file=sys.stderr)
        return 2
    topic, span, out = argv
    try:
        a, b = (int(x) for x in span.split(':'))
        rows = numbered_rows((pathlib.Path(topic) / 'notes.md').read_text(encoding='utf-8'))
        text = render(rows, a, b)
    except (ValueError, OSError) as e:
        print(f'失败：{e}', file=sys.stderr)
        return 1
    pathlib.Path(out).write_text(text, encoding='utf-8')
    print(f'OK 登记表共 {len(rows)} 条，写出 #{a}–#{b} 到 {out}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
