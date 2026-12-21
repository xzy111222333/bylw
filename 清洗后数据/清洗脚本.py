"""读取八份批改表，生成脱敏副本与待核验的文件级片段。"""
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import openpyxl
import xlrd


OUTPUT = Path(__file__).resolve().parent
ROOT = OUTPUT.parent
SOURCES = [
    ('周四-word2-图文混排-邮件合并_全班批改.xlsx', 'Word', 'Word2图文混排与邮件合并'),
    ('周四-word3_全班批改.xlsx', 'Word', 'Word3'),
    ('周四_长文档排版_全班批改.xlsx', 'Word', 'Word长文档排版'),
    ('excel1-基本输入-公式-周四.xlsx', 'Excel', 'Excel1基本输入与公式'),
    ('excel3-查找-排序-筛选-周四.xlsx', 'Excel', 'Excel3查找排序筛选'),
    ('作业(1)/实验04 文字3-样式和目录.xls', 'Word', '实验04文字3样式和目录'),
    ('作业(1)/实验05 文字4-长文档排版.xls', 'Word', '实验05文字4长文档排版'),
    ('作业(1)/实验07_ ppt-全班批改.xls', 'PPT', '实验07演示1母版和基础操作'),
]


def write_csv(name, rows, fields):
    with (OUTPUT / name).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def text(value):
    return '' if value is None else str(value)


def normalize(value):
    return text(value).replace('\r\n', '\n').replace('\r', '\n').replace('\u00a0', ' ').replace('\u3000', ' ').strip()


def read_sheets(source):
    if source.suffix.lower() == '.xls':
        workbook = xlrd.open_workbook(str(source))
        try:
            for sheet in workbook.sheets():
                rows = [
                    [None if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK) else cell.value for cell in sheet.row(i)]
                    for i in range(sheet.nrows)
                ]
                yield sheet.name, rows
        finally:
            workbook.release_resources()
    else:
        workbook = openpyxl.load_workbook(source, read_only=True, data_only=True)
        try:
            for sheet in workbook:
                yield sheet.title, list(sheet.iter_rows(values_only=True))
        finally:
            workbook.close()


def main():
    records = []
    rules = []
    identities = {}
    source_hashes = {}
    anonymous_ids = {}
    for filename, module, batch in SOURCES:
        source = ROOT / filename
        source_hashes[filename] = hashlib.sha256(source.read_bytes()).hexdigest()
        source_students = set()
        for sheet_name, rows in read_sheets(source):
            header_index = next(i for i, row in enumerate(rows) if any(text(v).strip() in ('学号', '学号/工号') for v in row))
            headers = [text(v).strip() for v in rows[header_index]]
            for number, row in enumerate(rows[:header_index], 1):
                content = ' '.join(text(v) for v in row if v is not None).strip()
                if content:
                    rules.append({'来源文件': filename, '工作表': sheet_name, '来源行号': number, '批次说明': content})
            for number, row in enumerate(rows[header_index + 1:], header_index + 2):
                values = dict(zip(headers, row))
                student_id = text(values.get('学号', values.get('学号/工号'))).strip()
                if not re.fullmatch(r'\d{8,12}', student_id):
                    if any(v is not None for v in row):
                        raise ValueError(f'{filename} 第{number}行无法识别学生编号')
                    continue
                name = text(values.get('姓名', values.get('学生姓名'))).strip()
                identities[student_id] = name
                source_students.add(student_id)
                comment = values.get('作业批语', values.get('评语', values.get('批语')))
                records.append({
                    '记录编号': f'R{len(records) + 1:04d}', '学生匿名编号': student_id,
                    '课程模块': module, '作业批次': batch, '来源文件': filename,
                    '工作表': sheet_name, '来源行号': number,
                    '原始分数': values.get('分数'), '原始扣分': values.get('扣分'),
                    '原始错误程度': text(values.get('错误程度')),
                    '平台原始状态': text(values.get('状态')),
                    '脱敏原文': text(comment),
                })
        # 来源按固定顺序追加，每个来源内按学号排序，保留旧五表的匿名编号。
        for student_id in sorted(source_students - anonymous_ids.keys()):
            anonymous_ids[student_id] = f'S{len(anonymous_ids) + 1:03d}'

    replacements = {key: f'[{anonymous_ids[key]}]' for key in identities}
    replacements.update({name: '[姓名已脱敏]' for name in identities.values() if name})
    identity_pattern = re.compile('|'.join(re.escape(v) for v in sorted(replacements, key=len, reverse=True)))

    def anonymize(value):
        return identity_pattern.sub(lambda match: replacements[match.group()], text(value))

    for row in records:
        row['学生匿名编号'] = anonymous_ids[row['学生匿名编号']]
        row['脱敏原文'] = anonymize(row['脱敏原文'])
        row['规范评语'] = normalize(row['脱敏原文'])
        row['记录状态'] = '空评语' if not row['规范评语'] else ('仅表扬' if row['规范评语'] == '棒' else '待整理')
    for rule in rules:
        rule['批次说明'] = anonymize(rule['批次说明'])

    # 文件前缀只建立候选片段，保留字符区间供人工核验，不推断错误类别。
    marker = re.compile(r'[^\n：:。；;！？!?]*?\.(?:docx?|xlsx?|pptx?)\s*[：:]|(?:^|\n)[^\n：:。；;]{1,80}[：:]', re.I)
    segments = []
    for row in records:
        content = row['规范评语']
        if not content:
            continue
        matches = list(marker.finditer(content))
        starts = [m.start() for m in matches]
        if not starts or starts[0] != 0:
            starts.insert(0, 0)
        starts.append(len(content))
        for index, (start, end) in enumerate(zip(starts, starts[1:]), 1):
            fragment = content[start:end]
            match = next((m for m in matches if m.start() == start), None)
            label = match.group().strip().rstrip('：:').strip() if match else ''
            body = content[match.end():end].strip() if match else fragment.strip()
            reasons = []
            if not label and body != '棒':
                reasons.append('无明确文件前缀，保留整段')
            if len(label) > 100:
                reasons.append('文件前缀较长，需核对分段')
            if not body:
                reasons.append('片段正文为空')
            if '未提交' in body or '未找到' in body:
                reasons.append('含提交或文件可用状态，需与操作错误区分')
            segments.append({
                '片段编号': f"{row['记录编号']}-P{index:02d}",
                '记录编号': row['记录编号'], '学生匿名编号': row['学生匿名编号'],
                '课程模块': row['课程模块'], '作业批次': row['作业批次'],
                '来源文件': row['来源文件'], '来源行号': row['来源行号'],
                '字符起点': start, '字符终点不含': end,
                '文件前缀原文_已脱敏': label, '片段原文_已脱敏': fragment,
                '片段正文': body, '仅表扬': '是' if body == '棒' else '否',
                '含未提交': '是' if '未提交' in body else '否',
                '含未找到': '是' if '未找到' in body else '否',
                '含明确不扣分': '是' if '不扣分' in body else '否',
                '含合计扣分措辞': '是' if re.search(r'(合计|共扣|总扣)', body) else '否',
                '边界审核状态': '待人工核验', '需优先核对原因': '；'.join(reasons),
            })

    counts = Counter(row['规范评语'] for row in records if row['规范评语'])
    for row in records:
        row['相同评语记录数'] = counts[row['规范评语']] if row['规范评语'] else 0
    by_record = {row['记录编号']: row for row in records}
    for row in records:
        fragments = [s for s in segments if s['记录编号'] == row['记录编号']]
        assert ''.join(s['片段原文_已脱敏'] for s in fragments) == row['规范评语']
    assert len(records) == 704
    assert sum(bool(r['规范评语']) for r in records) == 650
    assert len(anonymous_ids) == 177
    assert len({r['记录编号'] for r in records}) == len(records)
    assert all(s['记录编号'] in by_record for s in segments)
    for row in records:
        assert not identity_pattern.search(row['脱敏原文']), row['记录编号']
    for filename, original_hash in source_hashes.items():
        assert hashlib.sha256((ROOT / filename).read_bytes()).hexdigest() == original_hash

    write_csv('01_评语主表_脱敏.csv', records, list(records[0]))
    nonempty = [r for r in records if r['规范评语']]
    write_csv('02_非空评语_脱敏.csv', nonempty, list(records[0]))
    write_csv('03_文件级候选片段_待核验.csv', segments, list(segments[0]))
    priority = [s for s in segments if s['需优先核对原因']]
    write_csv('04_优先核对片段.csv', priority, list(segments[0]))
    (OUTPUT / '05_批次说明与来源校验.json').write_text(json.dumps({'批次说明': rules, '来源SHA256': source_hashes}, ensure_ascii=False, indent=2), encoding='utf-8')
    summary = {
        '原始学生作业记录': len(records), '不同学生匿名编号': len(anonymous_ids),
        '非空评语': len(nonempty), '空评语': len(records) - len(nonempty),
        '仅表扬整条记录': sum(r['记录状态'] == '仅表扬' for r in records),
        '文件级候选片段': len(segments), '优先核对片段': len(priority),
        '候选片段中仅表扬': sum(s['仅表扬'] == '是' for s in segments),
        '各来源': [{'文件': name, '总记录': sum(r['来源文件'] == name for r in records), '非空评语': sum(r['来源文件'] == name and bool(r['规范评语']) for r in records)} for name, _, _ in SOURCES],
    }
    explanation = '''清洗说明

本目录为教师原始批改表的派生副本。CSV使用UTF-8 BOM编码，可用Excel打开。
01主表保留全部记录。02提供非空评语。03按文件前缀生成候选片段。04列出需优先核对的片段。
原始工作簿的SHA256在生成前后核对一致。05保存表头前的批次规则和来源校验值。

处理内容
统一不同来源的列名，保留来源文件、工作表、Excel行号与批次。移除输出中的真实姓名、学号、院系、专业、班级、课程ID和时间字段。保留课程模块和作业批次。学生匿名编号在八表之间保持一致。
用全部学生名单替换评语和文件名中的姓名、学号。脱敏原文保留其他文字，规范评语仅统一换行、全角空格和首尾空白。未输出实名映射表。来源按清单顺序处理，每份来源内按学号排序为首次出现的学生追加编号。保持来源顺序并在清单末尾新增来源，可保留既有学生编号。原五表记录编号R0001至R0434及学生编号S001至S087沿用，新学生编号为S088至S177。
保留分数、源扣分、源错误程度、平台状态以供核验。状态不作为真值或操作错误标签。Word/Excel/PPT模块依据源任务名称确定。兼容.xlsx和.xls，原表空分数保留为空值。

使用边界
文件级片段为正则规则产生的候选边界，全部待人工核验。文件名别名尚未合并，错误事项尚未拆分，也未创建错误类别或人工金标准。
空评语和“棒”有独立标记。未提交、未找到、明确不扣分等标记仅反映原文措辞。没有扣分字段的来源保持空值，未从分数反推扣分，未把共享扣分分配到片段或错误。
相同评语的不同学生记录全部保留。相同文本数量供后续实验分组参考，不能直接当作误重复删除。
字符区间基于规范评语，起点从0计数，终点不包含该字符。片段原文顺序拼接可完整还原规范评语。原始身份信息可由有权访问原表的人通过来源行号定位。
当前脱敏只覆盖表中出现的学生姓名与学号。评语中的其他姓名可能是练习素材角色，未按学生身份替换，公开前仍需人工复核。
本次校验包含记录数对账、编号唯一、父子关联、片段无损拼接、名单身份替换和八份原表哈希一致性。

本次计数
'''
    (OUTPUT / '清洗说明.txt').write_text(explanation + json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
