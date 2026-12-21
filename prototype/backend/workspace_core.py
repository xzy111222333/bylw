from __future__ import annotations

import csv
import io
import json
import re
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from auth import DEMO_USER_ID
from teaching import MANIFEST, MODELS, OBSERVATIONS, load_source
from workspace_exec import (
    extract_deduction_tag,
    source_label,
)
from workspace_store import (
    DEMO_SHARED_KEYS,
    hash_source_student_id,
    init_workspace_schema,
    mask_student_sid,
)

ROOT = Path(__file__).resolve().parents[2]
DRAFT_TAXONOMY = ROOT / '研究过程记录' / '07_统一分类标准' / '分类标准草案.json'

NAME_COL_HINTS = ('姓名', '学生姓名', 'name')
SID_COL_HINTS = ('学号', '学生编号', '匿名编号', '学生id', 'student', 'id')
TEXT_COL_HINTS = ('评语', '批改', '反馈', '意见', 'comment', 'feedback')
SCORE_COL_HINTS = ('分数', '成绩', '得分', 'score', 'grade')
DEDUCT_COL_HINTS = ('扣分', '减分', 'deduction')


def infer_demo_class_id(source_file: str) -> str:
    if '作业(1)' in (source_file or '') or '实验0' in (source_file or ''):
        return 'CLS-EXP'
    return 'CLS-THU'


def parse_uploaded_table(filename: str, raw_bytes: bytes, sheet_name: str | None = None):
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


def guess_mapping(headers: list[str]) -> dict[str, str]:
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


def anonymize_text(text: str, raw_name: str, raw_sid: str, anon_id: str) -> str:
    out = (text or '').strip()
    if raw_name and len(raw_name) >= 2:
        out = out.replace(raw_name, '[姓名已脱敏]')
    if raw_sid and len(raw_sid) >= 4:
        out = out.replace(raw_sid, f'[{anon_id}]')
    out = re.sub(r'\b\d{8,14}\b', f'[{anon_id}]', out)
    return out


def is_valid_score(score_str: str) -> bool:
    s = (score_str or '').strip()
    if not s:
        return True
    try:
        val = float(s)
        return 0.0 <= val <= 150.0
    except ValueError:
        return s in ('优秀', '良好', '中等', '及格', '不及格', 'A', 'B', 'C', 'D', 'F', '通过', '未通过')


def resolve_or_create_student(
    db,
    teacher_id: str,
    raw_sid: str,
    display_alias: str = '',
    class_id: str = '',
    explicit_anon: str = '',
) -> tuple[str, str, bool]:
    """Return (internal_student_id, anon_code, identity_stable). Never fuzzy-merges by name."""
    now = datetime.now(timezone.utc).isoformat()
    sid_clean = (raw_sid or '').strip()
    if sid_clean:
        sid_hash = hash_source_student_id(teacher_id, sid_clean)
        row = db.execute(
            'SELECT id, anon_code FROM ws_students WHERE teacher_id=? AND source_sid_hash=?',
            (teacher_id, sid_hash),
        ).fetchone()
        if row:
            internal_id, anon_code = row['id'], row['anon_code']
        else:
            count = db.execute('SELECT COUNT(*) FROM ws_students WHERE teacher_id=?', (teacher_id,)).fetchone()[0]
            internal_id = 'STU-' + uuid.uuid4().hex[:8].upper()
            anon_code = explicit_anon or f'T{count + 1:03d}'
            db.execute(
                '''INSERT INTO ws_students
                   (id, teacher_id, anon_code, source_sid_hash, masked_sid, display_alias, created_at)
                   VALUES (?,?,?,?,?,?,?)''',
                (internal_id, teacher_id, anon_code, sid_hash, mask_student_sid(sid_clean), display_alias.strip(), now),
            )
        if class_id:
            db.execute(
                '''INSERT OR IGNORE INTO ws_class_members
                   (class_id, student_id, teacher_id, status, joined_at)
                   VALUES (?,?,?,?,?)''',
                (class_id, internal_id, teacher_id, 'active', now),
            )
        return internal_id, anon_code, True

    anon_code = explicit_anon or f'U{uuid.uuid4().hex[:4].upper()}'
    return anon_code, anon_code, False


def _attach_decisions(items: list[dict], decs: dict, source_key: str) -> list[dict]:
    out = []
    for it in items:
        d = decs.get((source_key, it['id']))
        out.append(dict(it, decision=d) if d else dict(it, decision=None))
    return out


def load_teacher_dataset(
    db_session,
    load_comments,
    comments_path,
    teacher_id: str,
    course_id: str = '',
    include_archived: bool = False,
):
    """Load strictly teacher-scoped courses, classes, assignments, roster, and records."""
    with db_session() as db:
        init_workspace_schema(db)
        courses = [
            dict(r)
            for r in db.execute(
                'SELECT * FROM ws_courses WHERE teacher_id=? ORDER BY is_demo DESC, created_at ASC',
                (teacher_id,),
            ).fetchall()
        ]
        course_ids = {c['id'] for c in courses}
        active_course_id = course_id if course_id in course_ids else (courses[0]['id'] if courses else '')

        cls_query = 'SELECT * FROM ws_classes WHERE teacher_id=?'
        cls_params: list = [teacher_id]
        if active_course_id and course_id:
            cls_query += ' AND course_id=?'
            cls_params.append(active_course_id)
        if not include_archived:
            cls_query += ' AND archived=0'
        cls_query += ' ORDER BY created_at ASC'
        classes = [dict(r) for r in db.execute(cls_query, cls_params).fetchall()]
        class_id_set = {c['id'] for c in classes}

        all_teacher_classes = [
            dict(r)
            for r in db.execute('SELECT * FROM ws_classes WHERE teacher_id=? ORDER BY created_at ASC', (teacher_id,)).fetchall()
        ]

        custom_assignments = [
            dict(r)
            for r in db.execute(
                'SELECT * FROM ws_assignments WHERE teacher_id=? ORDER BY created_at ASC',
                (teacher_id,),
            ).fetchall()
        ]

        roster_rows = db.execute(
            '''SELECT m.class_id, m.student_id, m.status, s.anon_code, s.masked_sid, s.display_alias, s.source_sid_hash
               FROM ws_class_members m
               JOIN ws_students s ON s.id = m.student_id
               WHERE m.teacher_id=?''',
            (teacher_id,),
        ).fetchall()
        roster_by_class = defaultdict(list)
        student_info = {}
        for r in roster_rows:
            rd = dict(r)
            student_info[rd['student_id']] = rd
            if rd['status'] == 'active':
                roster_by_class[rd['class_id']].append(rd)

        for s in db.execute('SELECT * FROM ws_students WHERE teacher_id=?', (teacher_id,)).fetchall():
            sd = dict(s)
            student_info.setdefault(sd['id'], sd)

        rec_states = {
            r['record_id']: dict(r)
            for r in db.execute('SELECT * FROM ws_record_state WHERE teacher_id=?', (teacher_id,)).fetchall()
        }

        outputs_by_rec = defaultdict(list)
        for r in db.execute(
            'SELECT * FROM ws_analysis_outputs WHERE teacher_id=? ORDER BY created_at DESC',
            (teacher_id,),
        ).fetchall():
            outputs_by_rec[r['record_id']].append(dict(r))

        latest_dec = defaultdict(dict)
        if teacher_id == DEMO_USER_ID:
            try:
                legacy_rows = db.execute(
                    '''SELECT * FROM teaching_decisions WHERE id IN (
                        SELECT MAX(id) FROM teaching_decisions
                        GROUP BY record_id, model, item_id)'''
                ).fetchall()
                for r in legacy_rows:
                    latest_dec[r['record_id']][(r['model'], r['item_id'])] = {
                        'status': r['status'],
                        'knowledge': r['knowledge'],
                        'group': r['group'],
                        'behavior': r['behavior'],
                        'deduction_group': '',
                        'reason': r['reason'],
                        'operator_name': '教研示范教师',
                        'created_at': r['created_at'],
                    }
            except Exception:
                pass

        dec_rows = db.execute(
            '''SELECT * FROM ws_item_decisions WHERE id IN (
                SELECT MAX(id) FROM ws_item_decisions WHERE teacher_id=?
                GROUP BY record_id, source_key, item_id)''',
            (teacher_id,),
        ).fetchall()
        for r in dec_rows:
            latest_dec[r['record_id']][(r['source_key'], r['item_id'])] = {
                'status': r['status'],
                'knowledge': r['knowledge'],
                'group': r['group_name'],
                'behavior': r['behavior'],
                'deduction_group': r['deduction_group'],
                'reason': r['reason'],
                'operator_name': r['operator_name'],
                'created_at': r['created_at'],
            }

        bookmarks = {
            r['record_id']: r['note']
            for r in db.execute('SELECT record_id, note FROM ws_bookmarks WHERE teacher_id=?', (teacher_id,)).fetchall()
        }
        manual_by_rec = defaultdict(list)
        for r in db.execute(
            'SELECT * FROM ws_manual_issues WHERE teacher_id=? ORDER BY created_at DESC',
            (teacher_id,),
        ).fetchall():
            manual_by_rec[r['record_id']].append(dict(r))

        custom_rows = db.execute(
            'SELECT * FROM ws_custom_comments WHERE teacher_id=? ORDER BY created_at DESC',
            (teacher_id,),
        ).fetchall()

        failed_rec_ids = {
            r['record_id']
            for r in db.execute(
                '''SELECT ji.record_id FROM ws_analysis_job_items ji
                   JOIN ws_analysis_jobs j ON j.id = ji.job_id
                   WHERE j.teacher_id=? AND ji.status='failed'
                   AND ji.id IN (
                     SELECT MAX(ji2.id) FROM ws_analysis_job_items ji2
                     JOIN ws_analysis_jobs j2 ON j2.id = ji2.job_id
                     WHERE j2.teacher_id=? GROUP BY ji2.record_id
                   )''',
                (teacher_id, teacher_id),
            ).fetchall()
        }

    records = []
    version = 'workspace-v2'

    if teacher_id == DEMO_USER_ID:
        revision = tuple((path, path.stat().st_mtime_ns) for path in (comments_path(), OBSERVATIONS, MANIFEST))
        version, base_records = load_source(load_comments, revision)
        raw_csv_map = {r['记录编号']: r for r in load_comments()}
        for rid, rec in base_records.items():
            raw = raw_csv_map.get(rid, {})
            src_file = raw.get('来源文件', '')
            cid = infer_demo_class_id(src_file)
            if cid not in class_id_set:
                continue
            st = rec_states.get(rid)
            decs = latest_dec.get(rid, {})
            text_val = st['edited_text'] if (st and st.get('edited_text') is not None) else rec['text']
            text_ver = int(st['text_version']) if st else 1
            is_empty = not bool((text_val or '').strip())

            models_map: dict[str, list[dict]] = {}
            sources_meta: dict[str, dict] = {}
            for m in MODELS:
                base_stale = text_ver > 1
                models_map[m] = _attach_decisions(rec['models'][m], decs, m)
                sources_meta[m] = {
                    'key': m,
                    'label': source_label(m),
                    'method': m,
                    'is_stale': base_stale,
                    'groups': [],
                    'created_at': '',
                }

            for out_row in outputs_by_rec.get(rid, []):
                mkey = out_row['method']
                if mkey in sources_meta and sources_meta[mkey].get('output_id'):
                    continue
                parsed_items = json.loads(out_row['items_json'] or '[]')
                parsed_groups = json.loads(out_row['groups_json'] or '[]')
                models_map[mkey] = _attach_decisions(parsed_items, decs, mkey)
                sources_meta[mkey] = {
                    'key': mkey,
                    'label': source_label(mkey),
                    'method': mkey,
                    'output_id': out_row['id'],
                    'is_stale': bool(out_row['is_stale']) or int(out_row['text_version']) != text_ver,
                    'groups': parsed_groups,
                    'created_at': out_row['created_at'],
                    'taxonomy_version': out_row['taxonomy_version'],
                }

            adopted = (st['adopted_source'] if st and st.get('adopted_source') else 'GPT')
            if adopted not in models_map:
                adopted = 'GPT'
            adopted_meta = sources_meta.get(adopted, {})
            adopted_stale = bool(adopted_meta.get('is_stale', False))
            if is_empty:
                analysis_status = 'empty'
            elif adopted_stale:
                analysis_status = 'stale'
            elif rid in failed_rec_ids and adopted not in sources_meta:
                analysis_status = 'failed'
            else:
                analysis_status = 'analyzed'

            records.append({
                'id': rid,
                'student': rec['student'],
                'student_internal_id': rec['student'],
                'identity_stable': True,
                'class_id': cid,
                'module': rec['module'],
                'assignment': rec['assignment'],
                'source_file': src_file,
                'score': raw.get('原始分数', ''),
                'deduction': raw.get('原始扣分', '') or extract_deduction_tag(text_val),
                'row_status': raw.get('记录状态', '待整理'),
                'text': text_val,
                'text_version': text_ver,
                'is_empty': is_empty,
                'models': models_map,
                'sources_meta': sources_meta,
                'adopted_source': adopted,
                'adopted_source_label': source_label(adopted),
                'analysis_status': analysis_status,
                'review_completed': bool(st['review_completed']) if st else False,
                'review_completed_by': st['review_completed_by'] if st else '',
                'review_completed_at': st['review_completed_at'] if st else '',
                'updated_at': st['updated_at'] if st else '',
                'manual_issues': manual_by_rec.get(rid, []),
                'bookmarked': rid in bookmarks,
                'bookmark_note': bookmarks.get(rid, ''),
                'is_custom': False,
                'is_demo_record': True,
            })

    for cr in custom_rows:
        cid = cr['class_id']
        if cid not in class_id_set:
            continue
        rid = cr['id']
        st = rec_states.get(rid)
        decs = latest_dec.get(rid, {})
        text_val = st['edited_text'] if (st and st.get('edited_text') is not None) else cr['comment']
        text_ver = int(st['text_version']) if st else int(cr['text_version'] or 1)
        is_empty = bool(cr['is_empty']) or not bool((text_val or '').strip())

        models_map = {}
        sources_meta = {}
        for out_row in outputs_by_rec.get(rid, []):
            mkey = out_row['method']
            if mkey in sources_meta:
                continue
            parsed_items = json.loads(out_row['items_json'] or '[]')
            parsed_groups = json.loads(out_row['groups_json'] or '[]')
            models_map[mkey] = _attach_decisions(parsed_items, decs, mkey)
            sources_meta[mkey] = {
                'key': mkey,
                'label': source_label(mkey),
                'method': mkey,
                'output_id': out_row['id'],
                'is_stale': bool(out_row['is_stale']) or int(out_row['text_version']) != text_ver,
                'groups': parsed_groups,
                'created_at': out_row['created_at'],
                'taxonomy_version': out_row['taxonomy_version'],
            }

        # Honest migration: legacy custom comments stored rule output under GPT key; re-attribute to keyword-rules.
        if not sources_meta and cr['models_json']:
            legacy_models = json.loads(cr['models_json'] or '{}')
            for mkey, raw_items in legacy_models.items():
                if not raw_items:
                    continue
                actual_key = (
                    'keyword-rules'
                    if (mkey == 'GPT' and all(str(x.get('id', '')).startswith('L') for x in raw_items))
                    else mkey
                )
                models_map[actual_key] = _attach_decisions(raw_items, decs, actual_key)
                sources_meta[actual_key] = {
                    'key': actual_key,
                    'label': source_label(actual_key),
                    'method': actual_key,
                    'is_stale': text_ver > 1,
                    'groups': [],
                    'created_at': cr['created_at'],
                }

        adopted = ''
        if st and st.get('adopted_source'):
            adopted = st['adopted_source']
        elif cr['adopted_source']:
            adopted = cr['adopted_source']
        elif sources_meta:
            adopted = next(iter(sources_meta.keys()))

        if adopted and adopted not in models_map:
            adopted = next(iter(sources_meta.keys()), '')

        adopted_stale = bool(sources_meta.get(adopted, {}).get('is_stale', False)) if adopted else False
        if is_empty:
            analysis_status = 'empty'
        elif rid in failed_rec_ids and (not adopted or adopted_stale):
            analysis_status = 'failed'
        elif not adopted:
            analysis_status = 'unanalyzed'
        elif adopted_stale:
            analysis_status = 'stale'
        else:
            analysis_status = 'analyzed'

        stu_internal = cr['student_id']
        stu_meta = student_info.get(stu_internal)
        anon_display = stu_meta['anon_code'] if stu_meta else stu_internal

        records.append({
            'id': rid,
            'student': anon_display,
            'student_internal_id': stu_internal,
            'identity_stable': bool(cr['identity_stable']) if cr['identity_stable'] is not None else True,
            'class_id': cid,
            'module': cr['module'],
            'assignment': cr['assignment'],
            'source_file': cr['source_file'],
            'score': cr['score'],
            'deduction': cr['deduction'] or extract_deduction_tag(text_val),
            'row_status': cr['status'],
            'text': text_val,
            'text_version': text_ver,
            'is_empty': is_empty,
            'models': models_map,
            'sources_meta': sources_meta,
            'adopted_source': adopted,
            'adopted_source_label': source_label(adopted) if adopted else '尚未分析',
            'analysis_status': analysis_status,
            'review_completed': bool(st['review_completed']) if st else False,
            'review_completed_by': st['review_completed_by'] if st else '',
            'review_completed_at': st['review_completed_at'] if st else '',
            'updated_at': (st['updated_at'] if st else '') or cr['updated_at'] or cr['created_at'],
            'manual_issues': manual_by_rec.get(rid, []),
            'bookmarked': rid in bookmarks,
            'bookmark_note': bookmarks.get(rid, ''),
            'is_custom': True,
            'is_demo_record': False,
        })

    seen_assign = {}
    assignments = []
    for ca in custom_assignments:
        if ca['class_id'] not in class_id_set:
            continue
        key = (ca['class_id'], ca['name'])
        seen_assign[key] = ca
        assignments.append(ca)
    for r in records:
        key = (r['class_id'], r['assignment'])
        if key not in seen_assign:
            item = {
                'id': f"{r['class_id']}::{r['assignment']}",
                'class_id': r['class_id'],
                'teacher_id': teacher_id,
                'name': r['assignment'],
                'module': r['module'],
                'source_file': r['source_file'],
                'shared_key': DEMO_SHARED_KEYS.get(r['assignment'], '') if teacher_id == DEMO_USER_ID else '',
                'due_date': '',
                'created_at': '',
            }
            seen_assign[key] = item
            assignments.append(item)

    return {
        'version': version,
        'courses': courses,
        'active_course_id': active_course_id,
        'classes': classes,
        'all_teacher_classes': all_teacher_classes,
        'assignments': assignments,
        'records': records,
        'bookmarks': bookmarks,
        'roster_by_class': roster_by_class,
        'student_info': student_info,
    }


def record_review_state(rec: dict) -> str:
    if rec.get('is_empty'):
        return 'empty'
    if rec.get('analysis_status') in ('unanalyzed', 'failed'):
        return 'unanalyzed'
    if rec.get('analysis_status') == 'stale':
        return 'stale'
    src = rec.get('adopted_source', '')
    items = rec['models'].get(src, []) if src else []
    manuals = rec.get('manual_issues', [])
    if not items and not manuals:
        return 'verified' if rec.get('review_completed') else 'clean'
    statuses = [it['decision']['status'] if it.get('decision') else 'pending' for it in items]
    if any(s == 'uncertain' for s in statuses):
        return 'uncertain'
    decided = sum(1 for s in statuses if s in ('confirmed', 'excluded'))
    if rec.get('review_completed') and decided == len(items):
        return 'verified'
    if decided == len(items) and items:
        return 'verified'
    if decided > 0 or manuals or any(s == 'deferred' for s in statuses):
        return 'partial'
    return 'pending'


def effective_items(rec: dict, caliber: str = 'predicted') -> tuple[list[dict], bool]:
    """Return (items, included_in_denominator) under strict statistical calibers."""
    if rec.get('is_empty'):
        return [], False
    if rec.get('analysis_status') in ('unanalyzed', 'failed', 'stale'):
        return [], False

    if caliber in ('verified_only', 'confirmed'):
        if record_review_state(rec) != 'verified':
            return [], False
        src = rec.get('adopted_source', '')
        out = []
        for it in (rec['models'].get(src, []) if src else []):
            dec = it.get('decision')
            if dec and dec['status'] == 'confirmed':
                out.append({
                    'id': it['id'],
                    'knowledge': dec['knowledge'],
                    'group': dec['group'],
                    'behavior': dec['behavior'],
                    'evidence': it['evidence'],
                    'deduction_group': dec.get('deduction_group') or it.get('deduction_group_id') or '',
                    'status': 'confirmed',
                    'source': src,
                })
        for mi in rec.get('manual_issues', []):
            out.append({
                'id': mi['id'],
                'knowledge': mi['knowledge'],
                'group': mi['group_name'],
                'behavior': mi['behavior'],
                'evidence': mi['evidence'],
                'deduction_group': mi.get('deduction') or '',
                'status': 'confirmed',
                'source': 'manual',
            })
        return out, True

    src = rec.get('adopted_source', '')
    if caliber.startswith('model:'):
        req = caliber.split(':', 1)[1]
        if req not in rec['models'] or rec['sources_meta'].get(req, {}).get('is_stale'):
            return [], False
        src = req
    elif caliber in rec['models']:
        if rec['sources_meta'].get(caliber, {}).get('is_stale'):
            return [], False
        src = caliber

    if not src or src not in rec['models']:
        return [], False

    out = []
    for it in rec['models'].get(src, []):
        dec = it.get('decision')
        if dec and dec['status'] == 'excluded':
            continue
        out.append({
            'id': it['id'],
            'knowledge': dec['knowledge'] if dec else it['knowledge'],
            'group': dec['group'] if dec else it['group'],
            'behavior': dec['behavior'] if dec else it['behavior'],
            'evidence': it['evidence'],
            'deduction_group': (dec.get('deduction_group') if dec else '') or it.get('deduction_group_id') or '',
            'status': dec['status'] if dec else 'pending',
            'source': src,
        })
    for mi in rec.get('manual_issues', []):
        out.append({
            'id': mi['id'],
            'knowledge': mi['knowledge'],
            'group': mi['group_name'],
            'behavior': mi['behavior'],
            'evidence': mi['evidence'],
            'deduction_group': mi.get('deduction') or '',
            'status': 'confirmed',
            'source': 'manual',
        })
    return out, True


def disagreement_score(rec: dict) -> int:
    avail = [m for m in MODELS if m in rec['models']]
    if len(avail) < 2:
        avail = list(rec['models'].keys())
    if len(avail) < 2:
        return 0
    counts = [len(rec['models'][m]) for m in avail]
    spread = max(counts) - min(counts)
    ksets = [set(it['knowledge'] for it in rec['models'][m]) for m in avail]
    union = set().union(*ksets)
    inter = set.intersection(*ksets) if ksets else set()
    return spread * 3 + len(union - inter)
