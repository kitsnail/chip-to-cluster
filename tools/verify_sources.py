#!/usr/bin/env python3
"""S2 机械校验（ADR-0010）：检查论断登记表的「原文摘录」逐字出现在落盘原文中。

用法:
    python3 -I tools/verify_sources.py scratch/topics/<slug>
    退出码：0 = PASS；1 = FAIL（逐条输出原因）；2 = 用法错误。

目录约定（scratch/topics/<slug>/）:
    notes.md        登记表：一张 Markdown 表，表头含下列列（「位置」可有可无，不检查）：
                    论断 | 类型 | 出处 | 取用日期 | 版本或配置 | 原文文件 | 原文摘录 | 位置
                    - 类型 只能是：官方文档 / 实测 / 二手
                    - 取用日期 形如 2026-11-29
                    - 原文文件 是 sources/ 下的文件名（不含路径）
                    - 原文摘录 中的竖线写作 \\|
    sources/<文件>  落盘原文。文件头是若干行「键: 值」，以单独一行 --- 结束：
                        URL: https://...
                        抓取日期: 2026-11-29
                        sha256: <64 位十六进制>
                        ---
                        <正文字节>
                    sha256 是 --- 之后正文字节的哈希（不含头部，避免自引用）。
                    sources/ 下的普通文件（不以 . 开头）全部检查头部与哈希。
                    格式 2（ADR-0019）多四个头字段：格式: 2 / HTTP状态: 200 / 原始sha256 / 去噪；
                    缺「格式」按 v1 处理，不查新字段。旁边的 <文件>.raw / .head / .ver 是附属文件，
                    不当原文检查；有 .raw 时核对其字节哈希等于 原始sha256。

归一化（只做这一条）：首尾空白去掉，连续空白（含换行）折成一个空格；
全半角标点不归一，大小写不归一。摘录在归一化后的正文中做子串匹配。
代价：中文在源文件里被换行切开时会被判 FAIL（偏严，不会误判 PASS）；
落盘时把正文换成不断行的文本即可避免。

摘录归一化后须不少于 MIN_QUOTE_CHARS 个字符，否则判过短 FAIL（防止用一两个字蒙混命中）。

本脚本不读研究总结（docs/research/），「核对」列由 S3 写入，这里不判。
行为由 tools/test_verify_sources.py 钉住（npm test），改规则先改测试。
"""
import datetime
import hashlib
import pathlib
import re
import sys

REQUIRED_COLS = ['论断', '类型', '出处', '取用日期', '版本或配置', '原文文件', '原文摘录']
TYPES = {'官方文档', '实测', '二手'}
# 摘录归一化后的最小字符数。太短的片段几乎必然命中原文，等于没核对。取值待 kitsnail 确认。
MIN_QUOTE_CHARS = 8
# 原文旁的附属文件（原始字节、响应头、版本证据），不当作落盘原文检查。
SIDECARS = ('.raw', '.head', '.ver')
HEX64 = re.compile(r'^[0-9a-fA-F]{64}$')
ESC_PIPE = '\x00'


def normalize(text):
    """首尾空白去掉，连续空白折成单个空格。"""
    return ' '.join(text.split())


def split_source(data):
    """拆出头部字段与正文字节。返回 (fields, body, errors)。"""
    lines = data.splitlines(keepends=True)
    for i, raw in enumerate(lines):
        if raw.rstrip(b'\r\n') == b'---':
            head_bytes, body = b''.join(lines[:i]), b''.join(lines[i + 1:])
            break
    else:
        return {}, None, ['缺少头部结束行 "---"']
    try:
        head = head_bytes.decode('utf-8')
    except UnicodeDecodeError:
        return {}, None, ['头部不是 UTF-8']
    fields, errors = {}, []
    for line in head.splitlines():
        if not line.strip():
            continue
        key, sep, val = line.partition(':')
        if not sep:
            errors.append(f'头部行缺少「键: 值」：{line!r}')
            continue
        fields[key.strip()] = val.strip()
    return fields, body, errors


def check_source(data):
    """检查一份原文的头部与哈希。返回 (errors, 正文文本或 None)。"""
    fields, body, errors = split_source(data)
    if body is None:
        return errors, None
    url = fields.get('URL', '')
    if not url:
        errors.append('头部缺少 URL')
    elif not url.startswith(('http://', 'https://')):
        errors.append(f'URL 不是 http(s) 地址：{url!r}')
    date = fields.get('抓取日期', '')
    if not date:
        errors.append('头部缺少 抓取日期')
    elif not valid_date(date):
        errors.append(f'抓取日期不合法（应为 YYYY-MM-DD）：{date!r}')
    digest = fields.get('sha256', '')
    if not digest:
        errors.append('头部缺少 sha256')
    elif not HEX64.match(digest):
        errors.append(f'sha256 不是 64 位十六进制：{digest!r}')
    elif hashlib.sha256(body).hexdigest() != digest.lower():
        errors.append('sha256 与正文字节不一致')
    errors += check_v2_fields(fields)
    try:
        text = body.decode('utf-8')
    except UnicodeDecodeError:
        errors.append('正文不是 UTF-8')
        text = None
    return errors, text


def check_v2_fields(fields):
    """头部有「格式」字段时按 v2 检查新字段；没有则是 v1，不查（旧文件不回改，ADR-0019）。"""
    if '格式' not in fields:
        return []
    if fields['格式'] != '2':
        return [f'格式 只认 2（缺省为 v1）：{fields["格式"]!r}']
    errors = []
    if fields.get('HTTP状态') != '200':
        errors.append(f'HTTP状态 必须是 200：{fields.get("HTTP状态")!r}')
    raw_digest = fields.get('原始sha256', '')
    if not HEX64.match(raw_digest):
        errors.append(f'原始sha256 缺失或不是 64 位十六进制：{raw_digest!r}')
    if not fields.get('去噪'):
        errors.append('头部缺少 去噪')
    return errors


def valid_date(s):
    try:
        datetime.date.fromisoformat(s)
        return True
    except ValueError:
        return False


def split_cells(line):
    inner = line.strip()[1:]
    if inner.endswith('|'):
        inner = inner[:-1]
    inner = inner.replace('\\|', ESC_PIPE)
    return [c.strip().replace(ESC_PIPE, '|') for c in inner.split('|')]


def is_separator(cells):
    return bool(cells) and all(re.fullmatch(r':?-{3,}:?', c) for c in cells)


def parse_register(text):
    """返回 ([(行号, {列名: 值})], errors)。只取表头含「原文摘录」的表。"""
    rows, errors = [], []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        if not lines[i].lstrip().startswith('|'):
            i += 1
            continue
        start = i
        while i < len(lines) and lines[i].lstrip().startswith('|'):
            i += 1
        block = lines[start:i]
        if len(block) < 2 or not is_separator(split_cells(block[1])):
            continue
        header = split_cells(block[0])
        if '原文摘录' not in header:
            continue
        for offset, line in enumerate(block[2:], start=start + 3):
            cells = split_cells(line)
            if len(cells) != len(header):
                errors.append(f'notes.md:{offset} 列数 {len(cells)} 与表头 {len(header)} 不符')
                continue
            rows.append((offset, dict(zip(header, cells))))
    return rows, errors


def plain_name(name):
    return bool(name) and name not in ('.', '..') and pathlib.PurePath(name).name == name \
        and '\\' not in name


def verify_topic(topic):
    """返回 (problems, 论断条数, 原文文件数)。problems 为空即 PASS。"""
    topic = pathlib.Path(topic)
    problems = []
    notes = topic / 'notes.md'
    if not notes.is_file():
        return ['缺少登记表 notes.md'], 0, 0

    rows, parse_errors = parse_register(notes.read_text(encoding='utf-8'))
    problems += parse_errors
    header_missing = not rows and not parse_errors
    if header_missing:
        problems.append('notes.md 中未找到含「原文摘录」列的登记表，或表中无论断行（0 条论断）')

    sources_dir = topic / 'sources'
    texts, bad_sources = {}, set()
    if sources_dir.is_dir():
        for path in sorted(sources_dir.iterdir()):
            if not path.is_file() or path.name.startswith('.') or path.name.endswith(SIDECARS):
                continue
            data = path.read_bytes()
            errors, text = check_source(data)
            raw_path = path.with_name(path.name + '.raw')
            if raw_path.is_file():
                want = split_source(data)[0].get('原始sha256', '').lower()
                if want and hashlib.sha256(raw_path.read_bytes()).hexdigest() != want:
                    errors.append(f'{raw_path.name} 的字节哈希与头部 原始sha256 不一致')
            for e in errors:
                problems.append(f'sources/{path.name}: {e}')
            if errors or text is None:
                bad_sources.add(path.name)
            else:
                texts[path.name] = text

    for lineno, cells in rows:
        where = f'notes.md:{lineno}'
        claim = cells.get('论断', '')
        for col in REQUIRED_COLS:
            if not cells.get(col, ''):
                problems.append(f'{where} 字段「{col}」为空')
        if cells.get('类型') and cells['类型'] not in TYPES:
            problems.append(f'{where} 类型「{cells["类型"]}」不是 官方文档 / 实测 / 二手')
        if cells.get('取用日期') and not valid_date(cells['取用日期']):
            problems.append(f'{where} 取用日期「{cells["取用日期"]}」不合法（应为 YYYY-MM-DD）')

        name = cells.get('原文文件', '')
        quote = normalize(cells.get('原文摘录', ''))
        if name and not plain_name(name):
            problems.append(f'{where} 原文文件「{name}」不是 sources/ 下的文件名')
            continue
        if not name or not quote:
            continue
        if len(quote) < MIN_QUOTE_CHARS:
            problems.append(f'{where} 摘录过短（{len(quote)} 个字符，至少 {MIN_QUOTE_CHARS}）：{quote!r}')
            continue
        if name not in texts and name not in bad_sources:
            problems.append(f'{where} 原文文件 {name} 不存在于 sources/')
            continue
        if name in bad_sources:
            problems.append(f'{where} 原文文件 {name} 未通过头部或哈希检查，摘录无法核对（论断：{claim}）')
            continue
        if quote not in normalize(texts[name]):
            problems.append(f'{where} 摘录不在原文 {name} 中（论断：{claim}）')

    claims = len(rows)
    sources = len(texts) + len(bad_sources)
    return problems, claims, sources


def main(argv):
    if len(argv) != 1:
        print('用法: python3 -I tools/verify_sources.py <scratch/topics/slug>', file=sys.stderr)
        return 2
    problems, claims, sources = verify_topic(argv[0])
    for p in problems:
        print(f'FAIL {p}')
    if problems:
        print(f'FAIL：{len(problems)} 处问题（论断 {claims} 条，原文 {sources} 个）')
        return 1
    print(f'PASS：论断 {claims} 条，原文 {sources} 个')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
