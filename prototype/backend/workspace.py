from __future__ import annotations

import csv
import io
import json
import re
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from flask import Blueprint, jsonify, request

from local_pipelines import DEDUCTION, PRAISE, segment
from teaching import MODELS, OBSERVATIONS, MANIFEST, load_source

ROOT = Path(__file__).resolve().parents[2]
DRAFT_TAXONOMY = ROOT / '研究过程记录' / '07_统一分类标准' / '分类标准草案.json'

DEFAULT_CLASSES = [
    ('CLS-THU', '周四班（2026秋）', '2026秋', '周四实验课教学班（Word/Excel 5个批次）'),
    ('CLS-EXP', '实验班（2026秋）', '2026秋', '实验课对照班（Word/PPT 3个批次）'),
]

BEHAVIOR_PATTERNS = [
    ('B01', '缺少或未完成', re.compile(r'缺[少失]|未[插设添填提启用给做加分]|没有[插设添填提启用做加分]|漏|无页码|无目录')),
    ('B02', '多余或重复', re.compile(r'多[余出写]|重复|保留默认')),
    ('B03', '内容、数值或参数不符', re.compile(r'应为|要求为|字号|磅|厘米|颜色|双线|格式|日期|公式|函数|写反|错误|不对|不符|保留\d+位|排序|名称|文字为')),
    ('B04', '位置或范围不符', re.compile(r'居中|对齐|位置|范围|区域|只[有用应在]|仅|未全部|顶端|底端|奇数页|偶数页|首页|分节|链接到前一节|取消链接|跨页')),
    ('B05', '实现方法不符', re.compile(r'手[工打动]|代替|空格|回车|自定义序列|自动|样式')),
    ('B06', '整体或复合不符合', re.compile(r'整体|全部未|较多|多处')),
]

NAME_COL_HINTS = ('姓名', '学生姓名', 'name')
SID_COL_HINTS = ('学号', '学生编号', '匿名编号', '学生id', 'student', 'id')
TEXT_COL_HINTS = ('评语', '批改', '反馈', '意见', 'comment', 'feedback')
SCORE_COL_HINTS = ('分数', '成绩', '得分', 'score', 'grade')
DEDUCT_COL_HINTS = ('扣分', '减分', 'deduction')


def _infer_class_id(source_file: str) -> str:
    if '作业(1)' in (source_file or '') or '实验0' in (source_file or ''):
        return 'CLS-EXP'
    return 'CLS-THU'


def _classify_nature(text: str) -> tuple[str, str]:
    for bid, bname, pat in BEHAVIOR_PATTERNS:
        if pat.search(text or ''):
            return bid, bname
    return 'B07', '其他或笼统表述'


def _has_shared_deduction(text: str) -> bool:
    return bool(re.search(r'(?:合计|共计?|总计|错误较多).*?(?:扣|减)\s*\d+(?:\.\d+)?\s*分', text or ''))


def _extract_deduction_tag(text: str) -> str:
    m = DEDUCTION.search(text or '')
    return m.group(0).strip() if m else ''


def _is_praise_only(row_status: str, text: str, item_count: int) -> bool:
    if row_status == '仅表扬':
        return True
    if item_count == 0 and PRAISE.search(text or '') and len((text or '').strip()) <= 36:
        return True
    return False


def init_workspace(db) -> None:
    db.execute('''CREATE TABLE IF NOT EXISTS ws_classes (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, semester TEXT NOT NULL,
        note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS ws_assignments (
        id TEXT PRIMARY KEY, class_id TEXT NOT NULL, name TEXT NOT NULL,
        module TEXT NOT NULL, source_file TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS ws_custom_comments (
        id TEXT PRIMARY KEY, student_id TEXT NOT NULL, class_id TEXT NOT NULL,
        assignment TEXT NOT NULL, module TEXT NOT NULL, score TEXT NOT NULL DEFAULT '',
        deduction TEXT NOT NULL DEFAULT '', comment TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT '待整理', source_file TEXT NOT NULL DEFAULT '',
        models_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS ws_bookmarks (
        record_id TEXT PRIMARY KEY, note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS ws_manual_issues (
        id TEXT PRIMARY KEY, record_id TEXT NOT NULL, knowledge TEXT NOT NULL,
        group_name TEXT NOT NULL DEFAULT '人工补充', behavior TEXT NOT NULL,
        evidence TEXT NOT NULL, deduction TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS ws_taxonomy_overrides (
        version TEXT NOT NULL, category_id TEXT NOT NULL,
        name TEXT NOT NULL, definition TEXT NOT NULL,
        include_text TEXT NOT NULL DEFAULT '', exclude_text TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT '待人工独立验证', enabled INTEGER NOT NULL DEFAULT 1,
        updated_at TEXT NOT NULL, PRIMARY KEY (version, category_id))''')
    db.execute('''CREATE TABLE IF NOT EXISTS ws_meta (
        key TEXT PRIMARY KEY, value TEXT NOT NULL)''')
    now = datetime.now(timezone.utc).isoformat()
    for cid, name, sem, note in DEFAULT_CLASSES:
        db.execute(
            'INSERT OR IGNORE INTO ws_classes (id, name, semester, note, created_at) VALUES (?,?,?,?,?)',
            (cid, name, sem, note, now),
        )


def _parse_uploaded_table(filename: str, raw_bytes: bytes, sheet_name: str | None = None):
    ext = Path(filename or '').suffix.lower()
    sheets: list[str] = []
    headers: list[str] = []
    rows: list[list[str]] = []
    if ext == '.csv':
        text = None
        for enc in ('utf-8-sig', 'gb18030', 'utf-8'):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError('CSV 编码无法识别，请另存为 UTF-8 或 GBK 格式。')
        parsed = list(csv.reader(io.StringIO(text)))
        sheets = ['CSV默认表']
        if parsed:
            headers = [str(c or '').strip() for c in parsed[0]]
            rows = [[str(c or '').strip() for c in r] for r in parsed[1:] if any(str(c or '').strip() for c in r)]
    elif ext == '.xlsx':
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        sheets = list(wb.sheetnames)
        target = sheet_name if sheet_name in sheets else sheets[0]
        ws = wb[target]
        all_rows = [[('' if v is None else str(v).strip()) for v in row] for row in ws.iter_rows(values_only=True)]
        wb.close()
        non_empty = [r for r in all_rows if any(r)]
        if non_empty:
            headers = non_empty[0]
            rows = non_empty[1:]
    elif ext == '.xls':
        import xlrd
        wb = xlrd.open_workbook(file_contents=raw_bytes)
        sheets = wb.sheet_names()
        target = sheet_name if sheet_name in sheets else sheets[0]
        ws = wb.sheet_by_name(target)
        all_rows = [[str(ws.cell_value(r, c)).strip() for c in range(ws.ncols)] for r in range(ws.nrows)]
        non_empty = [r for r in all_rows if any(r)]
        if non_empty:
            headers = non_empty[0]
            rows = non_empty[1:]
    else:
        raise ValueError('仅支持 .xlsx、.xls、.csv 格式文件。')
    if not headers:
        raise ValueError('表格为空或缺少表头行。')
    return sheets, headers, rows


def _guess_mapping(headers: list[str]) -> dict[str, str]:
    def find(hints):
        for h in headers:
            low = h.lower()
            if any(k in low for k in hints):
                return h
        return ''
    return {
        'student_id_col': find(SID_COL_HINTS),
        'name_col': find(NAME_COL_HINTS),
        'comment_col': find(TEXT_COL_HINTS) or (headers[-1] if headers else ''),
        'score_col': find(SCORE_COL_HINTS),
        'deduction_col': find(DEDUCT_COL_HINTS),
    }


def _anonymize_text(text: str, raw_name: str, raw_sid: str, anon_id: str) -> str:
    out = (text or '').strip()
    if raw_name and len(raw_name) >= 2:
        out = out.replace(raw_name, '[姓名已脱敏]')
    if raw_sid and len(raw_sid) >= 4:
        out = out.replace(raw_sid, f'[{anon_id}]')
    out = re.sub(r'\b\d{8,14}\b', f'[{anon_id}]', out)
    return out


def _auto_rule_extract(text: str, module: str) -> list[dict]:
    items, _ = segment({'id': 'tmp', 'text': text, 'module': module}, 'full')
    out = []
    for idx, it in enumerate(items, 1):
        ev = it['evidence']
        bid, bname = _classify_nature(ev)
        know = '待归类操作点'
        grp = f'{module}综合操作'
        for kw, kname, gname in [
            ('目录', '正文自动目录', '目录与引用'),
            ('页码', '页码设置', '页眉页脚与页码'),
            ('页眉', '页眉设置', '页眉页脚与页码'),
            ('页脚', '页脚设置', '页眉页脚与页码'),
            ('分节', '分节与页面布局', '页面布局'),
            ('页边距', '页边距设置', '页面布局'),
            ('装订线', '装订线设置', '页面布局'),
            ('邮件合并', '邮件合并', '邮件合并'),
            ('艺术字', '艺术字设置', '图文混排'),
            ('文本框', '文本框设置', '图文混排'),
            ('边框', '表格边框设置', '表格排版'),
            ('样式', '样式与段落格式', '样式与段落'),
            ('居中', '段落对齐', '文字与段落'),
            ('字号', '字号设置', '文字与段落'),
            ('IF', 'IF函数条件判断', '公式与函数'),
            ('筛选', '数据筛选', '数据管理'),
            ('排序', '数据排序', '数据管理'),
            ('引用', '单元格引用', '公式与函数'),
            ('母版', '幻灯片母版', '母版与主题'),
            ('切换', '幻灯片切换效果', '动画与切换'),
            ('超链接', '超链接与动作', '交互链接'),
        ]:
            if kw.lower() in ev.lower():
                know, grp = kname, gname
                break
        out.append({
            'id': f'L{idx}',
            'knowledge': know,
            'group': grp,
            'behavior': f'{bname}：{ev}',
            'object': module,
            'evidence': ev,
            'decision': None,
        })
    return out


def workspace_api(load_comments, comments_path, db_session, taxonomy_dir_fn, get_reference_status_fn):
    api = Blueprint('workspace', __name__, url_prefix='/api/workspace')

    def _load_merged_dataset():
        revision = tuple((path, path.stat().st_mtime_ns) for path in (comments_path(), OBSERVATIONS, MANIFEST))
        version, base_records = load_source(load_comments, revision)
        raw_csv_map = {r['记录编号']: r for r in load_comments()}

        with db_session() as db:
            init_workspace(db)
            # Latest teaching decisions keyed by (record_id, model, item_id)
            dec_rows = db.execute('''SELECT * FROM teaching_decisions WHERE id IN (
                SELECT MAX(id) FROM teaching_decisions WHERE version=?
                GROUP BY record_id, model, item_id)''', (version,)).fetchall()
            latest_dec = defaultdict(dict)
            for r in dec_rows:
                latest_dec[r['record_id']][(r['model'], r['item_id'])] = {
                    'status': r['status'], 'knowledge': r['knowledge'],
                    'group': r['group'], 'behavior': r['behavior'],
                    'reason': r['reason'], 'created_at': r['created_at'],
                }
            bookmarks = {r['record_id']: r['note'] for r in db.execute('SELECT record_id, note FROM ws_bookmarks').fetchall()}
            manual_by_rec = defaultdict(list)
            for r in db.execute('SELECT * FROM ws_manual_issues ORDER BY created_at DESC').fetchall():
                manual_by_rec[r['record_id']].append(dict(r))
            custom_rows = db.execute('SELECT * FROM ws_custom_comments ORDER BY created_at DESC').fetchall()
            classes = [dict(r) for r in db.execute('SELECT * FROM ws_classes ORDER BY created_at ASC').fetchall()]
            custom_assignments = [dict(r) for r in db.execute('SELECT * FROM ws_assignments ORDER BY created_at ASC').fetchall()]

        records = []
        for rid, rec in base_records.items():
            raw = raw_csv_map.get(rid, {})
            src_file = raw.get('来源文件', '')
            cid = _infer_class_id(src_file)
            decs = latest_dec.get(rid, {})
            models_copy = {}
            for m in MODELS:
                items = []
                for it in rec['models'][m]:
                    d = decs.get((m, it['id']))
                    items.append(dict(it, decision=d) if d else dict(it))
                models_copy[m] = items
            records.append({
                'id': rid,
                'student': rec['student'],
                'class_id': cid,
                'module': rec['module'],
                'assignment': rec['assignment'],
                'source_file': src_file,
                'score': raw.get('原始分数', ''),
                'deduction': raw.get('原始扣分', '') or _extract_deduction_tag(rec['text']),
                'row_status': raw.get('记录状态', '待整理'),
                'text': rec['text'],
                'models': models_copy,
                'manual_issues': manual_by_rec.get(rid, []),
                'bookmarked': rid in bookmarks,
                'bookmark_note': bookmarks.get(rid, ''),
                'is_custom': False,
            })

        for cr in custom_rows:
            rid = cr['id']
            decs = latest_dec.get(rid, {})
            parsed_models = json.loads(cr['models_json'] or '{}')
            models_copy = {}
            for m in MODELS:
                raw_items = parsed_models.get(m, [])
                models_copy[m] = [
                    dict(it, decision=decs.get((m, it['id']))) if decs.get((m, it['id'])) else dict(it)
                    for it in raw_items
                ]
            records.append({
                'id': rid,
                'student': cr['student_id'],
                'class_id': cr['class_id'],
                'module': cr['module'],
                'assignment': cr['assignment'],
                'source_file': cr['source_file'],
                'score': cr['score'],
                'deduction': cr['deduction'] or _extract_deduction_tag(cr['comment']),
                'row_status': cr['status'],
                'text': cr['comment'],
                'models': models_copy,
                'manual_issues': manual_by_rec.get(rid, []),
                'bookmarked': rid in bookmarks,
                'bookmark_note': bookmarks.get(rid, ''),
                'is_custom': True,
            })

        # Merge base assignments + custom assignments
        seen_assign = set()
        assignments = []
        for r in records:
            key = (r['class_id'], r['assignment'])
            if key not in seen_assign:
                seen_assign.add(key)
                assignments.append({
                    'id': f"{r['class_id']}::{r['assignment']}",
                    'class_id': r['class_id'],
                    'name': r['assignment'],
                    'module': r['module'],
                    'source_file': r['source_file'],
                })
        for ca in custom_assignments:
            key = (ca['class_id'], ca['name'])
            if key not in seen_assign:
                seen_assign.add(key)
                assignments.append(ca)

        return version, records, classes, assignments, bookmarks

    def _effective_items(rec: dict, model: str) -> list[dict]:
        if model == 'confirmed':
            out = []
            for it in rec['models']['GPT']:
                dec = it.get('decision')
                if dec and dec['status'] == 'confirmed':
                    out.append({
                        'id': it['id'],
                        'knowledge': dec['knowledge'],
                        'group': dec['group'],
                        'behavior': dec['behavior'],
                        'evidence': it['evidence'],
                        'status': 'confirmed',
                    })
            for mi in rec.get('manual_issues', []):
                out.append({
                    'id': mi['id'],
                    'knowledge': mi['knowledge'],
                    'group': mi['group_name'],
                    'behavior': mi['behavior'],
                    'evidence': mi['evidence'],
                    'status': 'confirmed',
                })
            return out

        m = model if model in MODELS else 'GPT'
        out = []
        for it in rec['models'].get(m, []):
            dec = it.get('decision')
            if dec and dec['status'] == 'excluded':
                continue
            out.append({
                'id': it['id'],
                'knowledge': dec['knowledge'] if dec else it['knowledge'],
                'group': dec['group'] if dec else it['group'],
                'behavior': dec['behavior'] if dec else it['behavior'],
                'evidence': it['evidence'],
                'status': dec['status'] if dec else 'pending',
            })
        for mi in rec.get('manual_issues', []):
            out.append({
                'id': mi['id'],
                'knowledge': mi['knowledge'],
                'group': mi['group_name'],
                'behavior': mi['behavior'],
                'evidence': mi['evidence'],
                'status': 'confirmed',
            })
        return out

    def _record_review_state(rec: dict) -> str:
        gpt_items = rec['models'].get('GPT', [])
        if not gpt_items and not rec.get('manual_issues'):
            return 'clean'
        decided = sum(1 for it in gpt_items if it.get('decision') and it['decision']['status'] in ('confirmed', 'excluded'))
        if decided == len(gpt_items) and (gpt_items or rec.get('manual_issues')):
            return 'verified'
        if decided > 0 or rec.get('manual_issues'):
            return 'partial'
        return 'pending'

    def _disagreement_score(rec: dict) -> int:
        counts = [len(rec['models'][m]) for m in MODELS]
        spread = max(counts) - min(counts)
        ksets = [set(it['knowledge'] for it in rec['models'][m]) for m in MODELS]
        union = set().union(*ksets)
        inter = set.intersection(*ksets) if ksets else set()
        jaccard_gap = len(union - inter)
        return spread * 3 + jaccard_gap

    @api.get('/home')
    def home_summary():
        version, records, classes, assignments, bookmarks = _load_merged_dataset()
        total_comments = len(records)
        students = {r['student'] for r in records}
        stu_assign = defaultdict(set)
        for r in records:
            stu_assign[r['student']].add(r['assignment'])
        multi_assign_students = sum(1 for v in stu_assign.values() if len(v) > 1)

        total_items = 0
        verified_items = 0
        praise_count = 0
        shared_deduction_count = 0
        high_disagree_count = 0
        nature_counts = Counter()
        by_module_comments = Counter()
        by_module_batches = defaultdict(set)
        kp_students = defaultdict(set)
        kp_items = Counter()
        kp_meta = {}
        batch_stats = defaultdict(lambda: {'comments': 0, 'items': 0, 'verified': 0, 'students': set(), 'module': '', 'class_id': ''})

        for r in records:
            mod = r['module']
            by_module_comments[mod] += 1
            by_module_batches[mod].add(r['assignment'])
            items = _effective_items(r, 'GPT')
            if _is_praise_only(r['row_status'], r['text'], len(items)):
                praise_count += 1
            if _has_shared_deduction(r['text']):
                shared_deduction_count += 1
            if _disagreement_score(r) >= 4:
                high_disagree_count += 1

            bs = batch_stats[r['assignment']]
            bs['comments'] += 1
            bs['students'].add(r['student'])
            bs['module'] = mod
            bs['class_id'] = r['class_id']
            bs['items'] += len(items)
            if _record_review_state(r) == 'verified':
                bs['verified'] += 1

            for it in items:
                total_items += 1
                if it['status'] == 'confirmed':
                    verified_items += 1
                bid, bname = _classify_nature(it['behavior'] + ' ' + it['evidence'])
                nature_counts[(bid, bname)] += 1
                kkey = (mod, it['knowledge'])
                kp_students[kkey].add(r['student'])
                kp_items[kkey] += 1
                kp_meta[kkey] = it['group']

        def top_list(mod_filter: str | None = None, limit: int = 10):
            rows = []
            mod_students = len({r['student'] for r in records if not mod_filter or r['module'] == mod_filter}) or 1
            for (mod, kname), stus in kp_students.items():
                if mod_filter and mod != mod_filter:
                    continue
                rows.append({
                    'module': mod,
                    'knowledge': kname,
                    'group': kp_meta[(mod, kname)],
                    'students': len(stus),
                    'rate': round(len(stus) * 100.0 / mod_students, 1),
                    'items': kp_items[(mod, kname)],
                })
            rows.sort(key=lambda x: (-x['students'], -x['items'], x['knowledge']))
            return rows[:limit]

        module_cards = []
        for mod in ('Word', 'Excel', 'PPT'):
            top1 = top_list(mod, 1)
            module_cards.append({
                'module': mod,
                'comments': by_module_comments[mod],
                'batches': len(by_module_batches[mod]),
                'top_knowledge': top1[0]['knowledge'] if top1 else '暂无高频错误',
                'top_students': top1[0]['students'] if top1 else 0,
            })

        donut = [
            {'id': bid, 'name': bname, 'value': cnt}
            for (bid, bname), cnt in nature_counts.most_common()
        ]
        batches = [
            {
                'assignment': name,
                'module': st['module'],
                'class_id': st['class_id'],
                'comments': st['comments'],
                'students': len(st['students']),
                'items': st['items'],
                'avg_items': round(st['items'] / max(1, st['comments']), 2),
                'verified_records': st['verified'],
            }
            for name, st in sorted(batch_stats.items(), key=lambda kv: -kv[1]['items'])
        ]

        verified_records = sum(1 for r in records if _record_review_state(r) == 'verified')
        return jsonify({
            'version': version,
            'course_name': '大学计算机基础',
            'class_count': len(classes),
            'assignment_count': len(assignments),
            'kpis': {
                'students': len(students),
                'comments': total_comments,
                'issues': total_items,
                'verified_items': verified_items,
                'verified_records': verified_records,
                'verified_rate': round(verified_items * 100.0 / max(1, total_items), 1),
                'word_batches': len(by_module_batches['Word']),
                'excel_batches': len(by_module_batches['Excel']),
                'ppt_batches': len(by_module_batches['PPT']),
                'praise_count': praise_count,
                'shared_deduction_count': shared_deduction_count,
                'multi_assign_students': multi_assign_students,
                'high_disagree_count': high_disagree_count,
                'bookmarked_count': len(bookmarks),
            },
            'module_cards': module_cards,
            'nature_donut': donut,
            'batch_density': batches,
            'rankings': {
                'ALL': top_list(None, 10),
                'Word': top_list('Word', 10),
                'Excel': top_list('Excel', 10),
                'PPT': top_list('PPT', 10),
            },
            'classes': classes,
            'assignments': assignments,
        })

    @api.get('/diagnostics')
    def diagnostics():
        version, records, classes, assignments, bookmarks = _load_merged_dataset()
        class_id = request.args.get('class_id', '').strip()
        module = request.args.get('module', '').strip()
        assignment = request.args.get('assignment', '').strip()
        model = request.args.get('model', 'GPT').strip()
        selected_kp = request.args.get('knowledge', '').strip()

        filtered = records
        if class_id:
            filtered = [r for r in filtered if r['class_id'] == class_id]
        if module:
            filtered = [r for r in filtered if r['module'] == module]
        if assignment:
            filtered = [r for r in filtered if r['assignment'] == assignment]

        total_comments = len(filtered)
        unique_students = {r['student'] for r in filtered}
        student_denom = len(unique_students) or 1

        kp_students = defaultdict(set)
        kp_items = Counter()
        kp_meta = {}
        kp_behaviors = defaultdict(lambda: defaultdict(set))
        kp_natures = defaultdict(Counter)
        kp_samples = defaultdict(list)

        total_issues = 0
        verified_issues = 0
        praise_records = 0
        batch_nature = defaultdict(Counter)
        batch_issue_students = defaultdict(set)
        batch_total_students = defaultdict(set)
        student_errors = defaultdict(lambda: {'assignments': set(), 'modules': set(), 'kps': Counter(), 'total_items': 0})

        typical_high = []
        typical_shared = []
        typical_bookmarked = []

        for r in filtered:
            items = _effective_items(r, model)
            batch_total_students[r['assignment']].add(r['student'])
            if items:
                batch_issue_students[r['assignment']].add(r['student'])
            if _is_praise_only(r['row_status'], r['text'], len(items)):
                praise_records += 1

            se = student_errors[r['student']]
            if items:
                se['assignments'].add(r['assignment'])
                se['modules'].add(r['module'])
                se['total_items'] += len(items)

            first_kp = items[0]['knowledge'] if items else '无错/表扬'
            case_row = {
                'id': r['id'],
                'student': r['student'],
                'module': r['module'],
                'assignment': r['assignment'],
                'knowledge': first_kp,
                'issue_count': len(items),
                'deduction': r['deduction'],
                'shared_deduction': _has_shared_deduction(r['text']),
                'bookmarked': r['bookmarked'],
                'excerpt': r['text'][:86] + ('…' if len(r['text']) > 86 else ''),
                'text': r['text'],
            }
            if r['bookmarked']:
                typical_bookmarked.append(case_row)
            if case_row['shared_deduction']:
                typical_shared.append(case_row)
            if len(items) >= 3:
                typical_high.append(case_row)

            for it in items:
                total_issues += 1
                if it['status'] == 'confirmed':
                    verified_issues += 1
                kname = it['knowledge']
                kp_students[kname].add(r['student'])
                kp_items[kname] += 1
                kp_meta[kname] = {'module': r['module'], 'group': it['group']}
                kp_behaviors[kname][it['behavior']].add(r['student'])
                bid, bname = _classify_nature(it['behavior'] + ' ' + it['evidence'])
                kp_natures[kname][(bid, bname)] += 1
                batch_nature[r['assignment']][bname] += 1
                se['kps'][kname] += 1
                if len(kp_samples[kname]) < 8:
                    kp_samples[kname].append({
                        'record_id': r['id'],
                        'student': r['student'],
                        'assignment': r['assignment'],
                        'module': r['module'],
                        'evidence': it['evidence'],
                        'behavior': it['behavior'],
                        'deduction': r['deduction'],
                        'bookmarked': r['bookmarked'],
                        'text': r['text'],
                    })

        weak_points = []
        for kname, stus in kp_students.items():
            weak_points.append({
                'knowledge': kname,
                'module': kp_meta[kname]['module'],
                'group': kp_meta[kname]['group'],
                'students': len(stus),
                'total_students': len(unique_students),
                'rate': round(len(stus) * 100.0 / student_denom, 1),
                'items': kp_items[kname],
            })
        weak_points.sort(key=lambda x: (-x['students'], -x['items'], x['knowledge']))

        active_kp = selected_kp if selected_kp in kp_students else (weak_points[0]['knowledge'] if weak_points else '')
        drilldown = None
        if active_kp:
            beh_rows = [
                {'behavior': beh, 'students': len(stus), 'rate': round(len(stus) * 100.0 / max(1, len(kp_students[active_kp])), 1)}
                for beh, stus in kp_behaviors[active_kp].items()
            ]
            beh_rows.sort(key=lambda x: (-x['students'], x['behavior']))
            nat_rows = [
                {'id': bid, 'name': bname, 'count': cnt}
                for (bid, bname), cnt in kp_natures[active_kp].most_common()
            ]
            drilldown = {
                'knowledge': active_kp,
                'module': kp_meta[active_kp]['module'],
                'group': kp_meta[active_kp]['group'],
                'students': len(kp_students[active_kp]),
                'rate': round(len(kp_students[active_kp]) * 100.0 / student_denom, 1),
                'items': kp_items[active_kp],
                'behaviors': beh_rows[:8],
                'natures': nat_rows,
                'samples': kp_samples[active_kp][:5],
            }

        # Cross-class comparison across paired assignments on full dataset
        pairs = [
            ('word3_pair', '样式与目录（Word3 vs 实验04）', 'Word3', '实验04文字3样式和目录'),
            ('longdoc_pair', '长文档排版（长文档 vs 实验05）', 'Word长文档排版', '实验05文字4长文档排版'),
        ]
        cross_class = []
        for pid, title, a_thu, a_exp in pairs:
            thu_recs = [r for r in records if r['assignment'] == a_thu]
            exp_recs = [r for r in records if r['assignment'] == a_exp]
            thu_total = len({r['student'] for r in thu_recs}) or 1
            exp_total = len({r['student'] for r in exp_recs}) or 1
            thu_kp = defaultdict(set)
            exp_kp = defaultdict(set)
            for r in thu_recs:
                for it in _effective_items(r, model):
                    thu_kp[it['knowledge']].add(r['student'])
            for r in exp_recs:
                for it in _effective_items(r, model):
                    exp_kp[it['knowledge']].add(r['student'])
            all_k = set(thu_kp) | set(exp_kp)
            ranked = sorted(all_k, key=lambda k: -(len(thu_kp[k]) + len(exp_kp[k])))[:7]
            cross_class.append({
                'id': pid,
                'title': title,
                'thu_label': f'周四班（{len(thu_recs)}人）',
                'exp_label': f'实验班（{len(exp_recs)}人）',
                'items': [
                    {
                        'knowledge': k,
                        'thu_count': len(thu_kp[k]),
                        'exp_count': len(exp_kp[k]),
                        'thu_rate': round(len(thu_kp[k]) * 100.0 / thu_total, 1),
                        'exp_rate': round(len(exp_kp[k]) * 100.0 / exp_total, 1),
                        'tag': '跨班共性难点' if (len(thu_kp[k]) >= 8 and len(exp_kp[k]) >= 8) else ('周四班偏高' if len(thu_kp[k]) > len(exp_kp[k]) else '实验班偏高'),
                    }
                    for k in ranked
                ],
            })

        # Multi-batch trend
        batch_names = [a['name'] for a in assignments if a['name'] in batch_total_students]
        trend_series_keys = ['缺少或未完成', '内容、数值或参数不符', '位置或范围不符', '实现方法不符']
        batch_trend = {
            'batches': batch_names,
            'error_rates': [
                round(len(batch_issue_students[b]) * 100.0 / max(1, len(batch_total_students[b])), 1)
                for b in batch_names
            ],
            'series': [
                {'name': k, 'data': [batch_nature[b][k] for b in batch_names]}
                for k in trend_series_keys
            ],
        }

        # Repeated-error students (across >=2 assignments)
        repeat_students = []
        for stu, st in student_errors.items():
            if len(st['assignments']) >= 2:
                top_k, top_cnt = st['kps'].most_common(1)[0] if st['kps'] else ('', 0)
                repeat_students.append({
                    'student': stu,
                    'assignments': len(st['assignments']),
                    'total_items': st['total_items'],
                    'top_knowledge': top_k,
                    'top_count': top_cnt,
                    'modules': sorted(st['modules']),
                })
        repeat_students.sort(key=lambda x: (-x['assignments'], -x['total_items'], x['student']))

        typical_high.sort(key=lambda x: -x['issue_count'])
        return jsonify({
            'version': version,
            'filters': {'class_id': class_id, 'module': module, 'assignment': assignment, 'model': model},
            'options': {'classes': classes, 'assignments': assignments, 'models': list(MODELS) + ['confirmed']},
            'summary': {
                'comments': total_comments,
                'students': len(unique_students),
                'issues': total_issues,
                'avg_issues': round(total_issues / max(1, total_comments), 2),
                'top_knowledge': weak_points[0]['knowledge'] if weak_points else '暂无',
                'top_rate': weak_points[0]['rate'] if weak_points else 0.0,
                'verified_issues': verified_issues,
                'verified_rate': round(verified_issues * 100.0 / max(1, total_issues), 1),
                'praise_records': praise_records,
                'clean_rate': round(praise_records * 100.0 / max(1, total_comments), 1),
                'bookmarked_count': len(bookmarks),
            },
            'weak_points': weak_points[:12],
            'coverage_bars': weak_points[:6],
            'drilldown': drilldown,
            'cross_class': cross_class,
            'batch_trend': batch_trend,
            'repeat_students': repeat_students[:12],
            'typical_cases': {
                'top_freq': typical_high[:10],
                'shared_deduction': typical_shared[:10],
                'bookmarked': typical_bookmarked[:10],
            },
        })

    @api.get('/students/<student_id>')
    def student_trajectory(student_id: str):
        _, records, classes, _, _ = _load_merged_dataset()
        class_map = {c['id']: c['name'] for c in classes}
        stu_recs = [r for r in records if r['student'] == student_id]
        if not stu_recs:
            return jsonify(error='未找到该匿名学生的作业记录。'), 404
        kp_counter = Counter()
        timeline = []
        for r in stu_recs:
            items = _effective_items(r, 'GPT')
            for it in items:
                kp_counter[it['knowledge']] += 1
            timeline.append({
                'record_id': r['id'],
                'class_name': class_map.get(r['class_id'], r['class_id']),
                'module': r['module'],
                'assignment': r['assignment'],
                'score': r['score'],
                'deduction': r['deduction'],
                'issue_count': len(items),
                'items': items,
                'text': r['text'],
            })
        return jsonify({
            'student': student_id,
            'record_count': len(stu_recs),
            'total_issues': sum(t['issue_count'] for t in timeline),
            'recurring_kps': [{'knowledge': k, 'count': c} for k, c in kp_counter.most_common(8)],
            'timeline': timeline,
        })

    @api.get('/classes')
    def list_classes():
        _, records, classes, assignments, _ = _load_merged_dataset()
        class_stats = defaultdict(lambda: {'comments': 0, 'students': set()})
        assign_stats = defaultdict(lambda: {'comments': 0, 'students': set(), 'verified': 0})
        for r in records:
            class_stats[r['class_id']]['comments'] += 1
            class_stats[r['class_id']]['students'].add(r['student'])
            ak = (r['class_id'], r['assignment'])
            assign_stats[ak]['comments'] += 1
            assign_stats[ak]['students'].add(r['student'])
            if _record_review_state(r) == 'verified':
                assign_stats[ak]['verified'] += 1
        enriched_classes = []
        for c in classes:
            cid = c['id']
            c_assigns = []
            for a in assignments:
                if a['class_id'] != cid:
                    continue
                st = assign_stats[(cid, a['name'])]
                c_assigns.append(dict(a, comments=st['comments'], students=len(st['students']), verified=st['verified']))
            enriched_classes.append(dict(
                c,
                comments=class_stats[cid]['comments'],
                students=len(class_stats[cid]['students']),
                assignments=c_assigns,
            ))
        return jsonify(classes=enriched_classes)

    @api.post('/classes')
    def create_class():
        data = request.get_json(silent=True) or {}
        name = (data.get('name') or '').strip()
        semester = (data.get('semester') or '2026秋').strip()
        note = (data.get('note') or '').strip()
        if not name:
            return jsonify(error='请填写教学班名称。'), 400
        cid = 'CLS-' + uuid.uuid4().hex[:6].upper()
        now = datetime.now(timezone.utc).isoformat()
        with db_session() as db:
            init_workspace(db)
            db.execute('INSERT INTO ws_classes VALUES (?,?,?,?,?)', (cid, name, semester, note, now))
        return jsonify(id=cid, name=name, semester=semester, note=note, created_at=now), 201

    @api.post('/assignments')
    def create_assignment():
        data = request.get_json(silent=True) or {}
        class_id = (data.get('class_id') or '').strip()
        name = (data.get('name') or '').strip()
        module = (data.get('module') or 'Word').strip()
        if not class_id or not name or module not in ('Word', 'Excel', 'PPT'):
            return jsonify(error='请填写有效的班级、作业名称与课程模块。'), 400
        aid = 'ASG-' + uuid.uuid4().hex[:6].upper()
        now = datetime.now(timezone.utc).isoformat()
        with db_session() as db:
            init_workspace(db)
            db.execute('INSERT INTO ws_assignments VALUES (?,?,?,?,?,?)', (aid, class_id, name, module, '手动新建', now))
        return jsonify(id=aid, class_id=class_id, name=name, module=module), 201

    @api.get('/comments')
    def list_comments():
        _, records, classes, _, _ = _load_merged_dataset()
        class_map = {c['id']: c['name'] for c in classes}
        class_id = request.args.get('class_id', '').strip()
        assignment = request.args.get('assignment', '').strip()
        module = request.args.get('module', '').strip()
        status = request.args.get('status', '').strip()
        review_state = request.args.get('review_state', '').strip()
        q = request.args.get('q', '').strip().casefold()
        page = max(1, int(request.args.get('page', 1)))
        size = min(100, max(1, int(request.args.get('page_size', 20))))

        rows = []
        for r in records:
            if class_id and r['class_id'] != class_id:
                continue
            if assignment and r['assignment'] != assignment:
                continue
            if module and r['module'] != module:
                continue
            items = _effective_items(r, 'GPT')
            is_praise = _is_praise_only(r['row_status'], r['text'], len(items))
            if status == 'praise' and not is_praise:
                continue
            if status == 'has_issue' and is_praise:
                continue
            rstate = _record_review_state(r)
            if review_state and rstate != review_state:
                continue
            if q and not any(q in (v or '').casefold() for v in (r['id'], r['student'], r['assignment'], r['text'])):
                continue
            rows.append({
                'id': r['id'],
                'student': r['student'],
                'class_id': r['class_id'],
                'class_name': class_map.get(r['class_id'], r['class_id']),
                'module': r['module'],
                'assignment': r['assignment'],
                'score': r['score'],
                'deduction': r['deduction'],
                'text': r['text'],
                'issue_count': len(items),
                'review_state': rstate,
                'is_praise': is_praise,
                'bookmarked': r['bookmarked'],
                'is_custom': r['is_custom'],
                'source_file': r['source_file'],
            })
        total = len(rows)
        start = (page - 1) * size
        return jsonify(items=rows[start:start + size], total=total, page=page, page_size=size, pages=(total + size - 1) // size)

    @api.post('/comments')
    def add_comment():
        data = request.get_json(silent=True) or {}
        class_id = (data.get('class_id') or 'CLS-THU').strip()
        assignment = (data.get('assignment') or '').strip()
        module = (data.get('module') or 'Word').strip()
        comment = (data.get('comment') or '').strip()
        student_id = (data.get('student_id') or '').strip()
        score = str(data.get('score') or '').strip()
        if not assignment or not comment or module not in ('Word', 'Excel', 'PPT'):
            return jsonify(error='请填写作业批次、课程模块与评语内容。'), 400
        rid = 'C' + uuid.uuid4().hex[:6].upper()
        if not student_id:
            student_id = 'S' + str(200 + int(uuid.uuid4().hex[:3], 16) % 799)
        anon_comment = _anonymize_text(comment, (data.get('raw_name') or '').strip(), (data.get('raw_sid') or '').strip(), student_id)
        extracted = _auto_rule_extract(anon_comment, module)
        models_json = json.dumps({'GPT': extracted, 'Gemini': [], 'DeepSeek': []}, ensure_ascii=False)
        now = datetime.now(timezone.utc).isoformat()
        with db_session() as db:
            init_workspace(db)
            db.execute(
                'INSERT INTO ws_custom_comments VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                (rid, student_id, class_id, assignment, module, score, _extract_deduction_tag(anon_comment),
                 anon_comment, '待整理', '手动录入', models_json, now),
            )
        return jsonify(id=rid, student=student_id, issue_count=len(extracted)), 201

    @api.delete('/comments/<record_id>')
    def delete_custom_comment(record_id: str):
        with db_session() as db:
            init_workspace(db)
            cur = db.execute('DELETE FROM ws_custom_comments WHERE id=?', (record_id,))
            if cur.rowcount == 0:
                return jsonify(error='仅允许删除自定义导入或手动录入的评语；原始650条研究基线只读保护。'), 403
        return jsonify(deleted=record_id)

    @api.post('/import/preview')
    def import_preview():
        if 'file' not in request.files:
            return jsonify(error='请上传 .xlsx、.xls 或 .csv 文件。'), 400
        f = request.files['file']
        sheet = request.form.get('sheet') or None
        try:
            sheets, headers, rows = _parse_uploaded_table(f.filename or '', f.read(), sheet)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        mapping = _guess_mapping(headers)
        for key in list(mapping):
            if request.form.get(key) in headers:
                mapping[key] = request.form[key]
        idx = {h: i for i, h in enumerate(headers)}
        preview = []
        for i, row in enumerate(rows[:10], 1):
            def cell(col):
                ci = idx.get(col)
                return row[ci] if ci is not None and ci < len(row) else ''
            raw_name = cell(mapping['name_col'])
            raw_sid = cell(mapping['student_id_col'])
            raw_comment = cell(mapping['comment_col'])
            anon_id = f'S{200 + i:03d}'
            preview.append({
                'row_no': i,
                'raw_student': ' / '.join(x for x in (raw_sid, raw_name) if x) or f'第{i}行',
                'anon_student': anon_id,
                'raw_comment': raw_comment,
                'anon_comment': _anonymize_text(raw_comment, raw_name, raw_sid, anon_id),
                'score': cell(mapping['score_col']),
                'deduction': cell(mapping['deduction_col']) or _extract_deduction_tag(raw_comment),
            })
        return jsonify(filename=f.filename, sheets=sheets, active_sheet=sheet or sheets[0], headers=headers,
                       mapping=mapping, total_rows=len(rows), preview=preview)

    @api.post('/import/commit')
    def import_commit():
        if 'file' not in request.files:
            return jsonify(error='请上传评语表格文件。'), 400
        f = request.files['file']
        class_id = (request.form.get('class_id') or 'CLS-THU').strip()
        assignment = (request.form.get('assignment') or Path(f.filename or '新导入作业').stem).strip()
        module = (request.form.get('module') or 'Word').strip()
        sheet = request.form.get('sheet') or None
        auto_extract = request.form.get('auto_extract', 'true').lower() != 'false'
        if module not in ('Word', 'Excel', 'PPT'):
            return jsonify(error='课程模块必须为 Word、Excel 或 PPT。'), 400
        try:
            _, headers, rows = _parse_uploaded_table(f.filename or '', f.read(), sheet)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        mapping = _guess_mapping(headers)
        for key in list(mapping):
            if request.form.get(key) is not None:
                mapping[key] = request.form.get(key) or ''
        idx = {h: i for i, h in enumerate(headers)}
        now = datetime.now(timezone.utc).isoformat()
        imported = 0
        extracted_total = 0
        sid_map = {}
        with db_session() as db:
            init_workspace(db)
            existing_custom = db.execute('SELECT COUNT(*) FROM ws_custom_comments').fetchone()[0]
            seq = existing_custom + 1
            for i, row in enumerate(rows, 1):
                def cell(col):
                    ci = idx.get(col)
                    return row[ci] if ci is not None and ci < len(row) else ''
                raw_comment = cell(mapping['comment_col']).strip()
                if not raw_comment:
                    continue
                raw_name = cell(mapping['name_col']).strip()
                raw_sid = cell(mapping['student_id_col']).strip()
                stu_key = raw_sid or raw_name or f'row-{i}'
                if stu_key not in sid_map:
                    sid_map[stu_key] = f'S{200 + existing_custom + len(sid_map) + 1:03d}'
                anon_id = sid_map[stu_key]
                anon_comment = _anonymize_text(raw_comment, raw_name, raw_sid, anon_id)
                extracted = _auto_rule_extract(anon_comment, module) if auto_extract else []
                extracted_total += len(extracted)
                rid = f'IMP{seq:04d}'
                seq += 1
                db.execute(
                    'INSERT INTO ws_custom_comments VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                    (rid, anon_id, class_id, assignment, module, cell(mapping['score_col']),
                     cell(mapping['deduction_col']) or _extract_deduction_tag(anon_comment),
                     anon_comment, '待整理', f.filename or '表格导入',
                     json.dumps({'GPT': extracted, 'Gemini': [], 'DeepSeek': []}, ensure_ascii=False), now),
                )
                imported += 1
        if imported == 0:
            return jsonify(error='所选评语列没有非空评语可导入。'), 400
        return jsonify(imported=imported, extracted_issues=extracted_total, assignment=assignment, class_id=class_id), 201

    @api.get('/review/queue')
    def review_queue():
        _, records, _, _, _ = _load_merged_dataset()
        sort_by = request.args.get('sort', 'disagreement').strip()
        module = request.args.get('module', '').strip()
        state = request.args.get('state', '').strip()
        q = request.args.get('q', '').strip().casefold()
        page = max(1, int(request.args.get('page', 1)))
        size = min(80, max(1, int(request.args.get('page_size', 30))))

        total_all = len(records)
        verified_all = sum(1 for r in records if _record_review_state(r) == 'verified')

        queue = []
        for r in records:
            if module and r['module'] != module:
                continue
            rstate = _record_review_state(r)
            if state and rstate != state:
                continue
            if q and not any(q in (v or '').casefold() for v in (r['id'], r['student'], r['assignment'], r['text'])):
                continue
            dscore = _disagreement_score(r)
            queue.append({
                'id': r['id'],
                'student': r['student'],
                'module': r['module'],
                'assignment': r['assignment'],
                'review_state': rstate,
                'disagreement': dscore,
                'shared_deduction': _has_shared_deduction(r['text']),
                'bookmarked': r['bookmarked'],
                'counts': {m: len(r['models'][m]) for m in MODELS},
                'manual_count': len(r['manual_issues']),
                'excerpt': r['text'][:52] + ('…' if len(r['text']) > 52 else ''),
            })
        if sort_by == 'disagreement':
            queue.sort(key=lambda x: (-x['disagreement'], x['review_state'] == 'verified', x['id']))
        elif sort_by == 'deduction':
            queue.sort(key=lambda x: (not x['shared_deduction'], -x['disagreement'], x['id']))
        else:
            queue.sort(key=lambda x: x['id'])

        total = len(queue)
        start = (page - 1) * size
        return jsonify(
            items=queue[start:start + size],
            total=total,
            page=page,
            page_size=size,
            pages=(total + size - 1) // size,
            progress={'verified': verified_all, 'total': total_all, 'rate': round(verified_all * 100.0 / max(1, total_all), 1)},
        )

    @api.get('/review/<record_id>')
    def review_detail(record_id: str):
        version, records, classes, _, _ = _load_merged_dataset()
        class_map = {c['id']: c['name'] for c in classes}
        rec = next((r for r in records if r['id'] == record_id), None)
        if not rec:
            return jsonify(error='未找到该评语记录。'), 404
        with db_session() as db:
            hist = [dict(r) for r in db.execute(
                '''SELECT model, item_id, status, knowledge, "group", behavior, reason, created_at
                   FROM teaching_decisions WHERE version=? AND record_id=? ORDER BY id DESC''',
                (version, record_id),
            ).fetchall()]
        return jsonify(dict(rec, class_name=class_map.get(rec['class_id'], rec['class_id']),
                            review_state=_record_review_state(rec),
                            shared_deduction=_has_shared_deduction(rec['text']),
                            history=hist))

    @api.post('/records/<record_id>/decisions')
    def save_record_decision(record_id: str):
        version, records, _, _, _ = _load_merged_dataset()
        rec = next((r for r in records if r['id'] == record_id), None)
        if not rec:
            return jsonify(error='未找到该评语记录。'), 404
        data = request.get_json(silent=True) or {}
        model = (data.get('model') or 'GPT').strip()
        item_id = (data.get('item_id') or '').strip()
        status = (data.get('status') or '').strip()
        knowledge = (data.get('knowledge') or '').strip()
        group_name = (data.get('group') or '').strip()
        behavior = (data.get('behavior') or '').strip()
        reason = (data.get('reason') or '').strip()
        if model not in MODELS or status not in ('confirmed', 'excluded', 'pending'):
            return jsonify(error='模型或判断状态无效。'), 400
        if not any(it['id'] == item_id for it in rec['models'].get(model, [])):
            return jsonify(error='未找到该候选问题项。'), 404
        if not reason:
            return jsonify(error='请填写判断依据。'), 400
        if status == 'confirmed' and not (knowledge and behavior):
            return jsonify(error='确认问题时请保留知识点和错误表现。'), 400
        now = datetime.now(timezone.utc).isoformat()
        with db_session() as db:
            db.execute('''INSERT INTO teaching_decisions
                (version, record_id, model, item_id, status, knowledge, "group", behavior, reason, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)''',
                (version, record_id, model, item_id, status, knowledge, group_name or '核验归类', behavior, reason, now))
        return jsonify(status=status, knowledge=knowledge, group=group_name or '核验归类', behavior=behavior, reason=reason, created_at=now), 201

    @api.post('/records/<record_id>/manual-issues')
    def add_manual_issue(record_id: str):
        _, records, _, _, _ = _load_merged_dataset()
        rec = next((r for r in records if r['id'] == record_id), None)
        if not rec:
            return jsonify(error='未找到该评语记录。'), 404
        data = request.get_json(silent=True) or {}
        evidence = (data.get('evidence') or '').strip()
        knowledge = (data.get('knowledge') or '').strip()
        behavior = (data.get('behavior') or '').strip()
        group_name = (data.get('group_name') or '人工补充').strip()
        deduction = (data.get('deduction') or '').strip()
        reason = (data.get('reason') or '教师划词补充漏抽事项').strip()
        if not evidence or evidence not in rec['text']:
            return jsonify(error='补充的原文证据必须逐字连续出现在当前评语中。'), 400
        if not knowledge or not behavior:
            return jsonify(error='请填写知识点和错误表现描述。'), 400
        mid = 'MAN-' + uuid.uuid4().hex[:8].upper()
        now = datetime.now(timezone.utc).isoformat()
        with db_session() as db:
            init_workspace(db)
            db.execute('INSERT INTO ws_manual_issues VALUES (?,?,?,?,?,?,?,?,?)',
                       (mid, record_id, knowledge, group_name, behavior, evidence, deduction, reason, now))
        return jsonify(id=mid, record_id=record_id, knowledge=knowledge, group_name=group_name,
                       behavior=behavior, evidence=evidence, deduction=deduction, reason=reason, created_at=now), 201

    @api.delete('/records/<record_id>/manual-issues/<issue_id>')
    def delete_manual_issue(record_id: str, issue_id: str):
        with db_session() as db:
            init_workspace(db)
            db.execute('DELETE FROM ws_manual_issues WHERE id=? AND record_id=?', (issue_id, record_id))
        return jsonify(deleted=issue_id)

    @api.post('/bookmarks/<record_id>')
    def toggle_bookmark(record_id: str):
        data = request.get_json(silent=True) or {}
        note = (data.get('note') or '').strip()
        now = datetime.now(timezone.utc).isoformat()
        with db_session() as db:
            init_workspace(db)
            exists = db.execute('SELECT 1 FROM ws_bookmarks WHERE record_id=?', (record_id,)).fetchone()
            if exists and data.get('force') is not True:
                db.execute('DELETE FROM ws_bookmarks WHERE record_id=?', (record_id,))
                return jsonify(record_id=record_id, bookmarked=False)
            db.execute('INSERT OR REPLACE INTO ws_bookmarks VALUES (?,?,?)', (record_id, note, now))
            return jsonify(record_id=record_id, bookmarked=True, note=note)

    @api.get('/bookmarks')
    def list_bookmarks():
        _, records, _, _, _ = _load_merged_dataset()
        items = []
        for r in records:
            if not r['bookmarked']:
                continue
            eff = _effective_items(r, 'GPT')
            items.append({
                'record_id': r['id'],
                'student': r['student'],
                'module': r['module'],
                'assignment': r['assignment'],
                'deduction': r['deduction'],
                'note': r['bookmark_note'],
                'text': r['text'],
                'knowledges': list(dict.fromkeys(it['knowledge'] for it in eff))[:4],
            })
        return jsonify(items=items)

    @api.get('/taxonomy')
    def get_taxonomy():
        _, records, _, _, _ = _load_merged_dataset()
        draft = json.loads(DRAFT_TAXONOMY.read_text(encoding='utf-8-sig'))
        versions = [{
            'version': draft['version'],
            'label': f"{draft['version']}（AI 统一草案 · {len(draft['categories'])} 项）",
            'approved': False,
            'category_count': len(draft['categories']),
        }]
        tax_dir = taxonomy_dir_fn()
        tax_dir.mkdir(parents=True, exist_ok=True)
        loaded_custom = {}
        for path in sorted(tax_dir.glob('*.json')):
            try:
                obj = json.loads(path.read_text(encoding='utf-8-sig'))
                if obj.get('version') and isinstance(obj.get('categories'), list):
                    loaded_custom[obj['version']] = obj
                    versions.append({
                        'version': obj['version'],
                        'label': f"{obj['version']}（已批准版本 · {len(obj['categories'])} 项）",
                        'approved': bool(obj.get('approved')),
                        'category_count': len(obj['categories']),
                    })
            except Exception:
                continue

        with db_session() as db:
            init_workspace(db)
            meta_row = db.execute('SELECT value FROM ws_meta WHERE key=?', ('active_taxonomy_version',)).fetchone()
            active_ver = request.args.get('version') or (meta_row['value'] if meta_row else draft['version'])
            if active_ver != draft['version'] and active_ver not in loaded_custom:
                active_ver = draft['version']
            overrides = {
                r['category_id']: dict(r)
                for r in db.execute('SELECT * FROM ws_taxonomy_overrides WHERE version=?', (active_ver,)).fetchall()
            }

        src = draft if active_ver == draft['version'] else loaded_custom[active_ver]
        # Compute live hit student counts by matching category name or evidence_query against observations
        obs_students_by_text = defaultdict(set)
        for r in records:
            for it in _effective_items(r, 'GPT'):
                obs_students_by_text[(r['module'], it['knowledge'])].add(r['student'])

        cats = []
        for c in src['categories']:
            cid = c['id']
            ov = overrides.get(cid)
            mod = c.get('module', 'Word')
            name = ov['name'] if ov else c.get('name', cid)
            hits = set()
            pat = c.get('evidence_query', '')
            for (omod, oknow), stus in obs_students_by_text.items():
                if omod != mod:
                    continue
                if name in oknow or oknow in name or (pat and re.search(pat, oknow, re.I)):
                    hits |= stus
            cats.append({
                'id': cid,
                'module': mod,
                'group': c.get('group', '未分组'),
                'name': name,
                'definition': ov['definition'] if ov else c.get('definition', ''),
                'include': ov['include_text'] if ov else c.get('include', ''),
                'exclude': ov['exclude_text'] if ov else c.get('exclude', ''),
                'status': ov['status'] if ov else c.get('status', '待人工独立验证'),
                'enabled': bool(ov['enabled']) if ov else True,
                'scope': c.get('scope', ''),
                'researcher_note': c.get('researcher_note', ''),
                'source_cards': c.get('source_cards', []),
                'examples': c.get('examples', []),
                'hit_students': len(hits),
            })

        return jsonify({
            'active_version': active_ver,
            'approved': bool(src.get('approved', False)),
            'status_text': src.get('status', '教师已审核版本' if src.get('approved') else 'AI 协调草案，待人工冻结'),
            'versions': versions,
            'categories': cats,
            'behaviors': src.get('behaviors', draft.get('behaviors', [])),
        })

    @api.put('/taxonomy/active')
    def set_active_taxonomy():
        data = request.get_json(silent=True) or {}
        ver = (data.get('version') or '').strip()
        if not ver:
            return jsonify(error='请提供版本号。'), 400
        with db_session() as db:
            init_workspace(db)
            db.execute('INSERT OR REPLACE INTO ws_meta VALUES (?,?)', ('active_taxonomy_version', ver))
        return jsonify(active_version=ver)

    @api.put('/taxonomy/category/<cat_id>')
    def update_taxonomy_category(cat_id: str):
        data = request.get_json(silent=True) or {}
        ver = (data.get('version') or 'unified-0.1-ai-coordinated').strip()
        name = (data.get('name') or '').strip()
        definition = (data.get('definition') or '').strip()
        if not name or not definition:
            return jsonify(error='知识点名称和定义不能为空。'), 400
        now = datetime.now(timezone.utc).isoformat()
        with db_session() as db:
            init_workspace(db)
            db.execute('''INSERT OR REPLACE INTO ws_taxonomy_overrides
                (version, category_id, name, definition, include_text, exclude_text, status, enabled, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?)''',
                (ver, cat_id, name, definition, (data.get('include') or '').strip(),
                 (data.get('exclude') or '').strip(), (data.get('status') or '教师已修订').strip(),
                 1 if data.get('enabled', True) else 0, now))
        return jsonify(version=ver, category_id=cat_id, updated_at=now)

    @api.get('/eval-summary')
    def evaluation_summary():
        _, records, _, _, _ = _load_merged_dataset()
        ref_status = get_reference_status_fn()
        base_recs = [r for r in records if not r['is_custom']]
        model_totals = {m: sum(len(r['models'][m]) for r in base_recs) for m in MODELS}
        model_by_module = {m: Counter() for m in MODELS}
        exact_count_agree = 0
        for r in base_recs:
            c = [len(r['models'][m]) for m in MODELS]
            if c[0] == c[1] == c[2]:
                exact_count_agree += 1
            for m in MODELS:
                model_by_module[m][r['module']] += len(r['models'][m])

        # Real lab_runs telemetry (latency & abstention)
        method_latencies = defaultdict(list)
        method_abstains = Counter()
        method_preds = Counter()
        run_count = 0
        with db_session() as db:
            try:
                run_rows = db.execute('SELECT result FROM lab_runs ORDER BY created_at DESC LIMIT 30').fetchall()
                run_count = len(run_rows)
                for row in run_rows:
                    res = json.loads(row['result'])
                    for m in res.get('results', []):
                        mid = m['method']
                        if m.get('ms') is not None:
                            method_latencies[mid].append(float(m['ms']))
                        for out in m.get('outputs', []):
                            for it in out.get('items', []):
                                method_preds[mid] += 1
                                if not it.get('knowledge_id'):
                                    method_abstains[mid] += 1
            except Exception:
                pass
            dec_rows = db.execute('SELECT status, COUNT(*) as cnt FROM teaching_decisions GROUP BY status').fetchall()
            decision_stats = {row['status']: row['cnt'] for row in dec_rows}

        latency_chart = [
            {
                'method': m,
                'avg_ms': round(sum(vals) / len(vals), 1),
                'runs': len(vals),
                'preds': method_preds[m],
                'abstain_rate': round(method_abstains[m] * 100.0 / max(1, method_preds[m]), 1) if method_preds[m] else 0.0,
            }
            for m, vals in sorted(method_latencies.items(), key=lambda kv: sum(kv[1]) / len(kv[1]))
        ]
        return jsonify({
            'reference_set': ref_status,
            'formal_metrics_available': bool(ref_status.get('available')),
            'base_record_count': len(base_recs),
            'three_model': {
                'totals': model_totals,
                'by_module': {m: dict(model_by_module[m]) for m in MODELS},
                'exact_count_agree': exact_count_agree,
                'exact_count_agree_rate': round(exact_count_agree * 100.0 / max(1, len(base_recs)), 1),
            },
            'lab_run_count': run_count,
            'method_telemetry': latency_chart,
            'teacher_decisions': decision_stats,
        })

    return api
