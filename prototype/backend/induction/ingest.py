"""Local, unlabelled comment import. Offsets index the masked record, not the workbook."""
import csv
import io
import re
from pathlib import Path

from openpyxl import load_workbook


_COMMENTS = ('规范评语', '脱敏原文', '作业批语', '作业评语', '教师评语', '老师评语', '评语', '批语',
             '批改评语', '批改意见', '评阅意见', '教师批语', '评语内容', '评价内容', '教师反馈', '反馈意见',
             '反馈', '反馈内容', '原始评语', '评语原文', '评论',
             'comment', 'comments', 'feedback', 'teachercomment', 'teacherfeedback')
_PRIVATE = {'姓名', '学生姓名', '真实姓名', '学生', '姓名/名称', '学号', '学号/工号', '学生编号', '学生匿名编号',
            '学生学号', '学生id', '账号', '手机号', '身份证号', '邮箱', 'name', 'studentname', 'studentid', 'email'}
_META = {'module': ('课程模块', '模块', 'module'), 'batch': ('作业批次', '批次', '作业名称', 'batch'),
         'school_class': ('教学班级', '教学班', '班级', '班级名称', '行政班', 'class', 'schoolclass')}


def _string(value):
    return '' if value is None else str(value).strip()


def _header(value):
    return re.sub(r'[\s_\ufeff]+', '', _string(value)).casefold().rstrip('：:')


def _csv_rows(path):
    data = path.read_bytes()
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = data.decode('gb18030')
    return csv.reader(io.StringIO(text, newline=''), strict=True)


def _read_rows(rows, sheet, column, counts, identities, entries):
    # Row numbers in CSV count logical records (quoted line breaks belong to one row).
    rows = enumerate(rows, 1)
    aliases = (_header(column),) if column else _COMMENTS
    for number, row in rows:
        headers = [_header(v) for v in row]
        chosen = next((key for key in aliases if key in headers), None)
        if chosen:
            if headers.count(chosen) != 1 or chosen in _PRIVATE:
                raise ValueError('评语列重名或为身份字段，请指定唯一的评语列')
            break
    else:
        return False
    index = headers.index(chosen)
    private = [i for i, key in enumerate(headers) if key in _PRIVATE]
    fields = {key: next((headers.index(h) for h in names if h in headers), None)
              for key, names in _META.items()}
    for number, row in rows:
        comment = _string(row[index]) if index < len(row) else ''
        if _header(comment) == chosen and [_header(v) for v in row] == headers:
            counts['repeated_headers'] += 1
            continue
        counts['rows'] += 1
        for i in private:
            if i < len(row) and (value := _string(row[i])):
                identities.add(value)
        if not comment:
            counts['empty'] += 1
            continue
        meta = {k: _string(row[i]) if i is not None and i < len(row) else '' for k, i in fields.items()}
        entries.append((comment, dict(meta, sheet=sheet, row=number)))
    return True


_EXTENSION = r'(?:docx?|pptx?|xlsx?|docm|xlsm|pptm|wps|et|dps|pdf|zip|rar)'
# Mask the whole file stem even if the student's name isn't listed in this sheet.
_FILE_ACTIONS = ('未提交', '未交', '没交', '未找到', '缺少', '无法打开', '未上传', '缺交')
_FILENAME = re.compile(rf'(?P<action>{"|".join(_FILE_ACTIONS)})?'
                       rf'[^\n，,；;。！？!?：:]{{1,255}}?\.(?P<ext>{_EXTENSION})(?![a-z0-9.])', re.I)
_PERSONAL = re.compile(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|(?:\+?86[- ]?)?1[3-9]\d[- ]?\d{4}[- ]?\d{4}'
                       r'|[a-zA-Z]*\d{6,}[xX]?|\[S\d+\]|(?:学号|工号|电话|账号)\s*[:：]?\s*[a-zA-Z\d_.-]+'
                       r'|(?:学生姓名|姓名)\s*[:：]\s*[\u4e00-\u9fff]{2,4}', re.I)


def _masker(identities):
    patterns = [rf'(?<!\d){v}(?!\d)' if v.isdecimal() else re.escape(v)
                for v in sorted(identities, key=len, reverse=True)]
    names = re.compile('|'.join(patterns), re.I) if patterns else None

    def mask(text):
        text = _FILENAME.sub(r'\g<action>[文件].\g<ext>', text)
        if names:
            text = names.sub('[已脱敏]', text)
        text = re.sub(r'(\d+条[，,]\s*如)[\u4e00-\u9fff]{2,4}(?=[，,。；;\s]|$)', r'\1[已脱敏]', text)
        text = re.sub(r'(Sheet\d+中)[\u4e00-\u9fff]{2,4}(?=的成绩)', r'\1[已脱敏]', text, flags=re.I)
        text = re.sub(r'在[\u4e00-\u9fff]{2,4}(下一行插入)[\u4e00-\u9fff]{2,4}(?=[，,]成绩)',
                      r'在[已脱敏]\1[已脱敏]', text)
        return _PERSONAL.sub('[已脱敏]', text)
    return mask


_MODULES = {'Word': r'word|文字处理|\.doc[xm]?|\.wps', 'Excel': r'excel|电子表格|\.xls[xm]?|\.et',
            'PPT': r'ppt|powerpoint|演示文稿|\.dps'}


def _infer(text):
    hits = [name for name, pattern in _MODULES.items() if re.search(pattern, text, re.I)]
    return hits[0] if len(hits) == 1 else ''


_FILE = re.compile(rf'\[文件\]\.({_EXTENSION})[ \t]*(?:[：:]|(?=\n|$))'
                   r'|^[ \t]*(?:\d+-\d+|(?:文件|作业|任务)[一二三四五六七八九十\dA-Za-z]+)(?:[：:]|[ \t]+)'
                   r'|^[ \t]*(word|excel|ppt|powerpoint)\d*[：:]', re.I | re.M)


def _files(text, module):
    start, current = 0, module
    for marker in _FILE.finditer(text):
        if marker[1] and text[start:marker.start()].rstrip().endswith(_FILE_ACTIONS):
            continue
        if text[start:marker.start()].strip(' \r\n\t，,；;。！？!?'):
            yield start, marker.start(), current
        current = _infer(marker[0]) or module
        start = marker.end()
    if start < len(text):
        yield start, len(text), current


# Structural language only: no knowledge-point inventory, labelled examples or score columns.
_PRAISE = re.compile(r'(?:做得|完成得|表现|作业完成得|整体完成得|完成情况)?(?:非常|很|真|太|特别|十分)?(?:棒|好|不错|优秀|完美|赞|出色|好极了|良好)[了的啊呀]*'
                     r'|继续(?:努力|加油|保持)|加油|满分|无|无评语|无问题|没(?:有)?问题|无误|全部正确|符合要求'
                     r'|(?:未发现|没有|无)(?:需要扣分的|明显|任何)?(?:错误|问题)|[^，,；;。]*?(?:均已提交|已提交|已完成|内容齐全)'
                     r'|已(?:交|完成|提交)第[\d～~—至、-]+页|good|great|excellent|ok', re.I)
_SUMMARY = re.compile(r'(?:该项|本项|按)?(?:错误较多|[多少]量.{0,6}(?:错误|问题|缺漏)|多项.{0,6}(?:问题|错误)|选做|课堂题)')
# Match entire administrative clauses, never a bare negative prefix such as “未”.
_ADMIN = re.compile(
    r'(?:(?:但|且|并且|所以|因此|故|本次|该生|尚|仍|已|作业|附件|文件|文档|压缩包|名单标记为|状态为|提交状态为|'
    r'第[一二三四五六七八九十\d]+[题项份]|任务\d+|(?:Word|Excel|PPT)\d*|\[文件\]\.\w+)\s*)*'
    r'(?:(?:暂时?|尚|先|暂缓|无法|未|不|无需|待|取消)?(?:不予|不)?(?:评分|给分|打分|计分|批改|评阅)|待批'
    r'|(?:未(?:按时|按要求)?|没有|没|缺|漏|迟|补|已|未能)(?:提交|交|上传|上交|交齐)(?:成功|完整)?'
    r'(?:[\w\- ]{0,24}(?:作业|文档|文件|附件|压缩包)|\[文件\]\.\w+|Word|Excel|PPT)?'
    r'|(?:未完成|未做|没做)(?:作业|课堂练习(?:的\w+文档)?|本题)?'
    r'|仅提交(?:作业要求|空白文件|原始素材)|提交内容为[^，,；;。]{1,20}'
    r'|提交包(?:内|中)(?:只有|仅有|未见)[^，,；;。]{1,40}|未交(?!叉|互|替)[^，,；;。]{1,24}'
    r'|(?:压缩包内|该文件是[^，,；;。]{1,20}[，,])?未找到[^，,；;。：:]{1,32}文件'
    r'|(?:该文件是|仅有|仅提交)?(?:Word|Excel|PPT)?临时锁定文件|未找到可打开的(?:长文档|正文|作业)*文件'
    r'|(?:中)?(?:未找到|找不到|缺少|没有)(?:可批改的|该学生的)?(?:提交|作业)?(?:文件|附件|压缩包|\[文件\]\.\w+)'
    r'|(?:无法打开|打不开|损坏|为空包|为空|空白|交错|抄袭|雷同|疑似抄袭|缺席|缺勤|旷课|请假)(?:文件|附件|\[文件\]\.\w+)?)'
    r'(?:了|的|[（(](?:课堂题|选做|缺交|未交|未提交|暂不评分)[）)])?', re.I)
_SIGNAL = re.compile(r'未|没|不|错|误|漏|缺|少了|多了|多出|多保留|仍|为空|只有|仅有|写成|用了|跨行|断行|重复'
                     r'|应(?:为|用|使用|该|当|改|设|紧|在|保留)|要求为|显示为|被(?:改|修改|删|收录)|另设了|叠加|单独占页|又为'
                     r'|变成|偏[大小左右]|过[大小宽窄]|失败|丢失|无效|异常|混乱|超出')
_UNCERTAIN = re.compile(r'可能|似乎|不确定|疑似|好像|待核|待确认|看不清|无法判断|[?？]|^(?:有点|有些|存在|有)?(?:问题|错误|不对|有误|不太对|不正确|错了)$')
_EFFECT = re.compile(r'^(?:因而|导致|因[此为]|所以|从而|造成|致使|结果应|影响|多出|少了|如|例如|应为|应在|要求为|即|仍有|但实际|未取消|未独立分节|未输出|未填入|未更新生成)')
_SCORE = re.compile(r'(?:合计|总共|一共|共计|累计|总计|共)?\s*(?:(?P<zero>不扣分)|扣(?:除|减)?\s*(?:分\s*[:：]?)?\s*[-－]?\s*(?P<points>\d+(?:\.\d+)?)\s*分?|扣分'
                    r'|(?<![\w.])[-－−]\s*(?P<negative>\d+(?:\.\d+)?)\s*分?)(?=[\s。；;，,！!）)]|$)')
_PAIRS = {'（': '）', '(': ')', '“': '”', '《': '》', '「': '」', '"': '"'}
_LINK = re.compile(r'并且|而且|同时|另外|但是|且|但|[ \t]+')
_TRANSITION = re.compile(r'[ \t]*(?:但是|但|而且|并且|另外)[ \t]*')


def _separate(left, right, sep):
    if _ADMIN.fullmatch(left) or _ADMIN.fullmatch(right):
        return True
    if sep in '：:':
        return False
    if re.match(r'^(?:之后|随后|接着)第\d+页(?:又|再|却)?(?:为|标为|显示为)', right) and re.search(r'第\d+页', left):
        return False
    if sep == '同时' and left.endswith(('未', '没', '没有', '不')):
        return False
    if right.startswith(('被收录进', '未改为')) or (right in ('出现重复', '编号重复') and '编号' in left):
        return False
    if right.startswith('未从') and '页码' in left and right.endswith('开始'):
        return False
    if _PRAISE.fullmatch(left) or _PRAISE.fullmatch(right) or _SUMMARY.fullmatch(right):
        return True
    if right.startswith(('建议', '请', '希望')):
        return True
    return _SIGNAL.search(left) and _SIGNAL.search(right) and not _EFFECT.match(right)


def _clauses(text, start, end):
    # Inspect only adjacent spans outside paired punctuation. Keep the accumulated
    # left span for lists, examples and cause/effect chains that share a predicate.
    stack, breaks = [], []
    i = start
    while i < end:
        char = text[i]
        if char == '\n':
            stack.clear()
            breaks.append((i, i + 1))
        elif stack and char == stack[-1]:
            stack.pop()
        elif char in _PAIRS:
            stack.append(_PAIRS[char])
        elif not stack:
            if char in '。；;！!，,、：:':
                # 第3、4页 is a single scope. Look past it when testing the preceding comma.
                if char == '、' and i > start and text[i-1].isdigit() and re.match(r'\d+(?:、\d+)*[页章节行列题]', text[i+1:end]):
                    i += 1
                    continue
                transition = _TRANSITION.match(text, i + 1, end) if char in '，,、' else None
                breaks.append((i, transition.end() if transition else i + 1))
                if transition:
                    i = transition.end() - 1
            elif (link := _LINK.match(text, i, end)) and i > start and text[i-1] not in '，,；;。\n':
                breaks.append((i, link.end()))
                i = link.end() - 1
        i += 1
    breaks.append((end, end))
    for (a, b), (next_a, _) in zip(breaks, breaks[1:]):
        sep = text[a:b]
        if sep in '。；;！!\n' or _separate(text[start:a].strip(), text[b:next_a].strip(), sep):
            yield start, a
            start = b
    yield start, end


def _status(literal):
    if _ADMIN.fullmatch(literal):
        return 'excluded', '提交、批改状态或非操作事项'
    if _PRAISE.fullmatch(literal):
        return 'excluded', '表扬或无问题说明'
    if _SUMMARY.fullmatch(literal):
        return 'excluded', '概括或计分说明'
    if re.fullmatch(r'(?:\.\w+[：:])?\[文件\]\.\w+不一致|多项.{0,8}缺漏|课堂要求仍需对照.*', literal):
        return 'review', '缺少独立操作依据，需核对上下文'
    if _UNCERTAIN.search(literal) or not _SIGNAL.search(literal) or len(literal) < 2:
        return 'review', '表述不明确，需核对'
    if literal.startswith(('建议', '需要', '请', '希望')):
        return 'review', '建议或要求，需核对是否为问题'
    return 'candidate', '问题表述'


def _amount(score):
    if score['zero']:
        return 0.0
    value = score['points'] or score['negative']
    return float(value) if value else None


def _extract(snapshot, rid, text, module):
    units, deductions = snapshot['units'], snapshot['deductions']
    for n, (start, end, current) in enumerate(_files(text, module), 1):
        snapshot['counts']['files'] += 1
        fid = f'{rid}-F{n}'
        pending = []
        number = 0
        for score in [*_SCORE.finditer(text, start, end), None]:
            stop = score.start() if score else end
            for a, b in _clauses(text, start, stop):
                part = text[a:b]
                literal = part.strip(' \t\r\n，,。;；！!、')
                if score and b == stop:
                    literal = re.sub(r'[（(](?:课堂题|选做)?[，,]?$', '', literal).rstrip()
                if not literal or literal in ('）', ')'):
                    continue
                pos = a + part.index(literal)
                status, reason = _status(literal)
                number += 1
                unit = dict(id=f'{fid}-U{number}', record_id=rid, file_id=fid, module=current,
                            text=literal, start=pos, end=pos + len(literal), status=status,
                            reason=reason, deduction_group=None)
                units.append(unit)
                if status != 'excluded' or _ADMIN.fullmatch(literal):
                    pending.append(unit)
            if score:
                gid = f'D{len(deductions)+1:05}'
                literal = score[0].strip()
                pos = text.index(literal, score.start(), score.end())
                deductions[gid] = dict(record_id=rid, file_id=fid, text=literal, amount=_amount(score),
                                       start=pos, end=pos + len(literal))
                if not pending:
                    number += 1
                    units.append(dict(id=f'{fid}-U{number}', record_id=rid, file_id=fid, module=current,
                                      text=literal, start=pos, end=pos + len(literal), status='excluded',
                                      reason='仅计分说明', deduction_group=gid))
                for unit in pending:
                    unit['deduction_group'] = gid
                pending.clear()
                start = score.end()
                if start < end and text[start] in '）)':
                    start += 1


def load(path: Path, *, sheets=None, column=None, module=None):
    """Read selected sheets; preserve every nonempty origin, including duplicate comments."""
    counts = dict(sheets=0, skipped_sheets=0, rows=0, repeated_headers=0, empty=0, files=0, masked=0)
    entries, identities, warnings = [], set(), []
    if path.suffix.lower() == '.csv':
        if sheets:
            raise ValueError('CSV 不支持选择工作表')
        counts['sheets'] = int(_read_rows(_csv_rows(path), 'CSV', column, counts, identities, entries))
    elif path.suffix.lower() == '.xlsx':
        workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            selected = set(sheets or ())
            if selected.difference(sheet.title for sheet in workbook.worksheets):
                raise ValueError('指定的工作表不存在')
            for sheet in workbook.worksheets:
                if selected and sheet.title not in selected:
                    continue
                if _read_rows(sheet.values, sheet.title, column, counts, identities, entries):
                    counts['sheets'] += 1
                elif selected:
                    raise ValueError('指定工作表未找到评语列，请检查列名')
                else:
                    counts['skipped_sheets'] += 1
        finally:
            workbook.close()
    else:
        raise ValueError('仅支持 CSV 和 XLSX，请先将旧版工作簿另存为 XLSX')
    if not counts['sheets']:
        raise ValueError('未找到评语列，请指定列名')
    if counts['skipped_sheets']:
        warnings.append(f"跳过 {counts['skipped_sheets']} 张未识别评语列的工作表")
    warnings.append('自动脱敏不能保证识别全部身份信息，分享或外发前请人工复核。')
    snapshot = dict(records={}, meta={}, counts=counts, warnings=warnings, units=[], deductions={})
    mask = _masker(identities)
    fallback = mask(module or '')
    source_module = _infer(path.stem)
    for i, (raw, meta) in enumerate(entries, 1):
        rid = f'R{i:05}'
        text = mask(raw)
        counts['masked'] += text != raw
        for key in ('sheet', 'batch', 'school_class', 'module'):
            meta[key] = mask(meta[key])
        meta['module'] = (_infer(meta['module']) or meta['module'] or _infer(text) or fallback
                          or _infer(meta['batch'] + ' ' + meta['sheet']) or source_module or '未指定')
        snapshot['records'][rid] = text
        snapshot['meta'][rid] = meta
        _extract(snapshot, rid, text, meta['module'])
    counts.update(records=len(entries), duplicates=len(entries) - len(set(snapshot['records'].values())),
                  units=len(snapshot['units']), deductions=len(snapshot['deductions']))
    for status, key in [('candidate', 'candidates'), ('review', 'review'), ('excluded', 'excluded')]:
        counts[key] = sum(u['status'] == status for u in snapshot['units'])
    return snapshot
