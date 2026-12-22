"""Teacher review workbook and lossless machine-readable candidate results."""
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, NamedStyle, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation


_AXIS = {'knowledge': '知识点', 'behavior': '错误表现'}
_STATE = {'succeeded': '完成', 'partial': '部分完成', 'failed': '失败', 'cancelled': '已取消'}
_REASON = {'noise': '聚类噪声', 'uncovered': '未覆盖', 'excluded': '已排除', 'review': '待复核'}
_SCOPE = [('路线', 10), ('维度', 13), ('建类范围', 15)]
_SOURCE = [('单元编号', 26), ('问题原文', 42), ('扣分组', 20), ('单元模块', 15), ('文件编号', 21),
           ('记录编号', 18), ('工作表', 18), ('来源行', 10), ('来源模块', 15), ('批次', 16), ('班级', 16),
           ('起点', 9), ('终点', 9), ('脱敏完整评语', 64)]
_INVALID_XML = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]')


def _display(text):
    text = _INVALID_XML.sub('�', text)
    # Excel counts UTF-16 code units. Keep the original in the JSON companion.
    if len(text) > 16383:
        raw = text.encode('utf-16-le')
        if len(raw) > 65534:
            return raw[:65480].decode('utf-16-le', errors='ignore') + '…（完整内容见 JSON）'
    return text


def _styles(book):
    for name, bg, fg, bold in [('head', '173452', 'FFFFFF', True), ('plain', 'FFFFFF', '173452', False),
                               ('band', 'EFF6FA', '173452', False), ('flag', 'FFF1D6', '884408', True),
                               ('accent', 'DDF4ED', '09594B', True)]:
        book.add_named_style(NamedStyle(name=name, font=Font(name='微软雅黑', size=10, bold=bold, color=fg),
                                       fill=PatternFill('solid', fgColor=bg),
                                       alignment=Alignment(vertical='center', wrap_text=True)))


class _Table:
    """Stream rows; repeated source text across routes need not stay in memory."""
    def __init__(self, book, title, columns, freeze, color='107C70'):
        self.sheet = book.create_sheet(title)
        self.sheet.sheet_properties.tabColor = color
        self.sheet.sheet_view.showGridLines = False
        self.sheet.freeze_panes = freeze
        self.columns = columns
        self.count = 0
        for n, (_, width) in enumerate(columns, 1):
            self.sheet.column_dimensions[get_column_letter(n)].width = width
        self.add([label for label, _ in columns])

    def add(self, values):
        cells = []
        lines = 1
        for (label, width), value in zip(self.columns, values, strict=True):
            cell = WriteOnlyCell(self.sheet)
            style = 'band' if self.count % 2 == 0 else 'plain'
            if isinstance(value, str):
                value = _display(value)
                # Force inline text even for formulas and Excel error literals.
                cell.value = value
                cell.data_type = 's'
                lines = max(lines, sum(max(1, math.ceil(2 * len(part) / (width - 2))) for part in value.split('\n')))
                if label in ('复核提示', '异常信息', '处理原因') and value:
                    style = 'flag'
                elif label in ('候选类别', '项目', '审核状态'):
                    style = 'accent'
            else:
                cell.value = value
            cell.style = style if self.count else 'head'
            if label.endswith('率') or label.endswith('占比'):
                cell.number_format = '0.0%'
            cells.append(cell)
        self.count += 1
        self.sheet.row_dimensions[self.count].height = min(400, max(31, lines * 17 + 9))
        self.sheet.append(cells)

    def finish(self):
        self.sheet.auto_filter.ref = f'A1:{get_column_letter(len(self.columns))}{self.count}'


def _source(snapshot, unit):
    rid = unit['record_id']
    meta = snapshot['meta'][rid]
    return [unit['id'], unit['text'], unit['deduction_group'], unit['module'], unit['file_id'], rid,
            meta['sheet'], meta['row'], meta['module'], meta['batch'], meta['school_class'],
            unit['start'], unit['end'], snapshot['records'][rid]]


def _report(book, snapshot, runs):
    _styles(book)
    guide = _Table(book, '阅读指南', [('项目', 25), ('数量', 12), ('说明', 88)], 'B2')
    stats = _Table(book, '路线对比', _SCOPE + [('状态', 14), ('候选单元', 13), ('已归类', 12), ('未覆盖', 12),
                   ('覆盖率', 12), ('类别数', 11), ('单例类数', 12), ('最大类占比', 15), ('复核提示', 38),
                   ('调用次数', 12), ('耗时（秒）', 14), ('方法说明', 46), ('异常信息', 44)], 'D2')
    cards = _Table(book, '候选类别手册', _SCOPE + [('类别编号', 18), ('候选类别', 25), ('定义', 39), ('纳入条件', 36),
                   ('排除条件与边界', 36), ('单元数', 10), ('评语数', 10), ('支持原文示例', 42), ('示例单元', 26),
                   ('复核提示', 28), ('审核状态', 16), ('教师意见', 34), ('整理领域', 24)], 'F2')
    evidence = _Table(book, '归属与证据', _SCOPE + [('类别编号', 18), ('候选类别', 25), ('归属证据', 42)] + _SOURCE, 'F2')
    review = _Table(book, '排除与待复核', _SCOPE + [('处理状态', 16), ('处理原因', 36)] + _SOURCE, 'E2', 'D88A26')
    scores = _Table(book, '扣分组', [('扣分组', 20), ('记录编号', 18), ('扣分原文', 42), ('组总扣分', 14),
                    ('关系', 20), ('关联单元数', 16), ('关联单元编号', 58), ('脱敏完整评语', 64)], 'C2', 'D88A26')
    screening = _Table(book, '自动筛查', _SCOPE + [('介入',18),('权限',10),('不同问题',12),('自动分',10),
        ('覆盖',10),('证据',10),('混杂筛查',12),('状态',10),('粒度',10),('区分',10),('优先核对',12),('划分指纹',68)], 'D2')
    risks = _Table(book, '风险证据', _SCOPE + [('优先核对',12),('类别',18),('单元编号',24),('类型',17),('依据',68)], 'D2')
    candidates = {}
    grouped = defaultdict(list)
    for unit in snapshot['units']:
        if unit['deduction_group'] is not None:
            grouped[unit['deduction_group']].append(unit['id'])
        if unit['status'] == 'candidate':
            candidates[unit['id']] = unit
        else:
            review.add(['导入', None, unit['module'], _REASON[unit['status']], unit['reason'], *_source(snapshot, unit)])
    for gid, group in snapshot['deductions'].items():
        ids = grouped[gid]
        rid = group['record_id']
        relation = '共享，不拆分' if len(ids) > 1 else '单项' if ids else '待关联'
        scores.add([gid, rid, group['text'], group['amount'], relation, len(ids), '、'.join(ids), snapshot['records'][rid]])

    guide.add(['教师评语 · 候选分类', None, '自动归纳结果，待教师对照课程要求审核；不是金标准，不能直接用于评分。'])
    guide.add(['脱敏评语', len(snapshot['records']), '按记录编号统计。请妥善保管工作簿和同名 JSON，后者保留全部导入快照及路线输出。'])
    guide.add(['候选问题单元', len(candidates), '同一评语可有多个问题。排除项与待复核项不参与归纳。'])
    guide.add(['建类任务', len(runs), '先看路线对比。路线、维度和建类范围共同确定一套体系；类别编号仅在该体系内有效。'])
    for state, number in Counter(r['state'] for r in runs).items():
        guide.add([_STATE[state], number, '任务数'])
    guide.add(['覆盖率', None, '有归属的单元数 ÷ 范围内候选单元数。最大类占比以已归类单元为分母。失败、取消或分母为零时比率留空。结构统计不代表准确率。'])
    guide.add(['审核顺序', None, '在候选类别手册核对定义和边界，按类别编号筛选归属与证据，再填写审核状态和教师意见。单例、同名和混杂类是复核线索，并非判错。'])
    guide.add(['来源定位', None, '以单元编号跨维度查找同一问题。起点从 0 开始，终点不含，按脱敏完整评语的 Unicode 字符计。超长单元格见 JSON。'])
    guide.add(['扣分组', len(snapshot['deductions']), '每组仅列一次组总扣分。空白表示分值未确定；共享扣分不分摊，不按路线或成员重复累加。'])
    for key, value in snapshot['counts'].items():
        guide.add(['导入统计', value, key])
    for warning in snapshot['warnings']:
        guide.add(['导入提醒', None, warning])

    summaries = []
    processed = set()
    for run in runs:
        scope = [run['route'], _AXIS[run['axis']], run['module']]
        units = candidates if run['module'] == 'all' else {
            uid: u for uid, u in candidates.items() if u['module'] == run['module']}
        processed.update(units)
        categories = {c['id']: c for c in run['categories']}
        audit = run.get('quality') or {}
        info = run.get('research') or {}
        findings = audit.get('items', [])
        screening.add([*scope, '+'.join(info.get('stages', [])), info.get('level'), info.get('unique'), audit.get('score'),
                       *[audit.get('parts',{}).get(k) for k in ('coverage','evidence','purity','state','granularity','distinct')],
                       sum(bool(it.get('review')) for it in findings), info.get('partition_hash')])
        for it in findings:
            risks.add([*scope, '是' if it.get('review') else '', it.get('categoryId'), it.get('unitId'), it['label'], it['detail']])
        assigned = defaultdict(list)
        memberships = {m['unit_id']: m for m in run['memberships']}
        finished = run['state'] in ('succeeded', 'partial')
        for uid, unit in units.items():
            member = memberships.get(uid)
            cid = member['category_id'] if member else None
            if cid in categories:
                assigned[cid].append(unit)
                evidence.add([*scope, cid, categories[cid]['name'], member['evidence'], *_source(snapshot, unit)])
            else:
                reason = _REASON.get(member['status'], member['status']) if member else '未返回归属'
                if not finished:
                    reason = '任务' + _STATE[run['state']]
                review.add([*scope, '未覆盖' if finished else '未完成', reason, *_source(snapshot, unit)])

        names = Counter(c['name'].strip().casefold() for c in categories.values())
        issues = Counter()
        for cid, card in categories.items():
            support = assigned[cid]
            example = support[0] if support else None
            flags = []
            if not support:
                flags.append('无成员')
            elif len(support) == 1:
                flags.append('单例')
            if names[card['name'].strip().casefold()] > 1:
                flags.append('同名')
            if '混杂' in card['name']:
                flags.append('混杂')
            if not all(card[k].strip() for k in ('name', 'definition', 'include', 'exclude')):
                flags.append('说明不全')
            if set(card['members']) != {u['id'] for u in support}:
                flags.append('成员与归属不一致')
            issues.update(flags)
            cards.add([*scope, cid, card['name'], card['definition'], card['include'], card['exclude'], len(support),
                       len({u['record_id'] for u in support}), example and example['text'], example and example['id'],
                       '；'.join(flags), '待审核', None, info.get('metrics',{}).get('domains',{}).get(card['name'])])
        covered = sum(map(len, assigned.values()))
        coverage = covered / len(units) if finished and units else None
        largest = max(map(len, assigned.values())) / covered if finished and covered else None
        flags = [f'{key} {value} 类' for key, value in issues.items()]
        if run['state'] != 'succeeded':
            flags.insert(0, _STATE[run['state']])
        if finished and covered < len(units):
            flags.append('有未覆盖单元')
        missing = len(units) - covered if finished else None
        stats.add([*scope, _STATE[run['state']], len(units), covered, missing, coverage, len(categories),
                   issues['单例'], largest, '；'.join(flags), run['calls'], run['seconds'], run['method'], run['error']])
        summaries.append(dict(route=run['route'], axis=run['axis'], module=run['module'], state=run['state'],
                              candidates=len(units), assigned=covered, uncovered=missing, coverage=coverage,
                              categories=len(categories), largest_share=largest, flags=flags))
    for uid, unit in candidates.items():
        if uid not in processed:
            review.add([None, None, unit['module'], '未参与', '无对应建类任务', *_source(snapshot, unit)])
    if cards.count > 1:
        choices = DataValidation(type='list', formula1='"待审核,保留,修订,合并,拆分,删除"')
        choices.add(f'N2:N{cards.count}')
        cards.sheet.data_validations.append(choices)
    for table in (guide, stats, cards, evidence, review, scores, screening, risks):
        table.finish()
    return summaries


def export(folder: Path, snapshot: dict, runs: list[dict]) -> Path:
    """Publish each complete file by replacement; a locked workbook keeps its prior JSON."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / '候选分类手册.xlsx'
    companion = target.with_suffix('.json')
    with TemporaryDirectory(dir=folder) as staging:
        temp = Path(staging) / target.name
        data = temp.with_suffix('.json')
        book = Workbook(write_only=True)
        summaries = _report(book, snapshot, runs)
        book.save(temp)
        with data.open('w', encoding='utf-8') as stream:
            json.dump(dict(status='candidate', snapshot=snapshot, runs=runs, statistics=summaries),
                      stream, ensure_ascii=False, allow_nan=False)
        previous = Path(staging) / 'previous.json'
        if companion.exists():
            copyfile(companion, previous)
        data.replace(companion)
        try:
            temp.replace(target)
        except OSError:
            if previous.exists():
                previous.replace(companion)
            else:
                companion.unlink()
            raise
    return target
