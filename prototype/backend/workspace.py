from __future__ import annotations

import json
import re
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from flask import Blueprint, g, jsonify, request

from auth import DEMO_USER_ID, resolve_user
from teaching import MANIFEST, MODELS, OBSERVATIONS
from workspace_core import (
    anonymize_text, effective_items, guess_mapping, infer_demo_class_id,
    is_valid_score, load_teacher_dataset, record_review_state,
    resolve_or_create_student,
)
from workspace_exec import (
    ANALYSIS_METHODS, execute_single_record, extract_deduction_tag,
    has_shared_deduction, is_praise_only, source_label,
)
from workspace_store import init_workspace_schema

from standard import VERSION, draft, release
from review_attention import attention
ALLOWED_MODULES = {'Word', 'Excel', 'PPT'}


def init_workspace(db) -> None:
    init_workspace_schema(db)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value, default):
    try:
        return json.loads(value) if value else default
    except (TypeError, ValueError, json.JSONDecodeError):
        return default


def _require_user(db_session):
    def guard():
        with db_session() as db:
            user = resolve_user(db)
        if not user:
            return jsonify(error='请先登录教师账户。', code='AUTH_REQUIRED'), 401
        g.teacher = user
        return None
    return guard


def workspace_api(load_comments, comments_path, db_session, taxonomy_dir_fn, get_reference_status_fn):
    api = Blueprint('workspace', __name__, url_prefix='/api/workspace')

    @api.before_request
    def authenticate_workspace():
        # CORS preflight has no application credentials and must reach Flask-CORS.
        if request.method == 'OPTIONS':
            return None
        return _require_user(db_session)()

    def teacher_id() -> str:
        return g.teacher['id']

    def dataset(course_id=''):
        return load_teacher_dataset(db_session, load_comments, comments_path, teacher_id(), course_id=course_id)

    def find_record(record_id, course_id=''):
        data = dataset(course_id)
        return data, next((r for r in data['records'] if r['id'] == record_id), None)

    def owned_course(db, course_id):
        return db.execute(
            'SELECT * FROM ws_courses WHERE id=? AND teacher_id=?', (course_id, teacher_id())
        ).fetchone()

    def owned_class(db, class_id):
        return db.execute(
            'SELECT * FROM ws_classes WHERE id=? AND teacher_id=?', (class_id, teacher_id())
        ).fetchone()

    def assignment_row(db, assignment_id):
        return db.execute(
            '''SELECT a.*, c.course_id FROM ws_assignments a
               JOIN ws_classes c ON c.id=a.class_id
               WHERE a.id=? AND a.teacher_id=? AND c.teacher_id=?''',
            (assignment_id, teacher_id(), teacher_id()),
        ).fetchone()

    def ensure_assignment(db, class_id, name, module, source_file=''):
        row = db.execute(
            'SELECT * FROM ws_assignments WHERE class_id=? AND name=? AND teacher_id=?',
            (class_id, name, teacher_id()),
        ).fetchone()
        if row:
            return row
        aid = 'ASG-' + uuid.uuid4().hex[:8].upper()
        now = _now()
        db.execute(
            '''INSERT INTO ws_assignments
               (id,class_id,name,module,source_file,created_at,teacher_id,shared_key,due_date)
               VALUES (?,?,?,?,?,?,?,?,?)''',
            (aid, class_id, name, module, source_file, now, teacher_id(), '', ''),
        )
        return db.execute('SELECT * FROM ws_assignments WHERE id=?', (aid,)).fetchone()

    def record_state(db, record_id):
        return db.execute(
            'SELECT * FROM ws_record_state WHERE teacher_id=? AND record_id=?',
            (teacher_id(), record_id),
        ).fetchone()

    def save_state(db, record_id, **values):
        old = record_state(db, record_id)
        now = _now()
        fields = {
            'edited_text': old['edited_text'] if old else None,
            'text_version': int(old['text_version']) if old else 1,
            'adopted_source': old['adopted_source'] if old else '',
            'review_completed': int(old['review_completed']) if old else 0,
            'review_completed_by': old['review_completed_by'] if old else '',
            'review_completed_at': old['review_completed_at'] if old else '',
        }
        fields.update(values)
        db.execute(
            '''INSERT INTO ws_record_state
               (teacher_id,record_id,edited_text,text_version,adopted_source,review_completed,
                review_completed_by,review_completed_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)
               ON CONFLICT(teacher_id,record_id) DO UPDATE SET
                 edited_text=excluded.edited_text,text_version=excluded.text_version,
                 adopted_source=excluded.adopted_source,review_completed=excluded.review_completed,
                 review_completed_by=excluded.review_completed_by,review_completed_at=excluded.review_completed_at,
                 updated_at=excluded.updated_at''',
            (teacher_id(), record_id, fields['edited_text'], fields['text_version'],
             fields['adopted_source'], fields['review_completed'], fields['review_completed_by'],
             fields['review_completed_at'], now),
        )
        return now

    def record_url_data(rec):
        items, included = effective_items(rec, request.args.get('caliber', 'predicted'))
        return items, included

    @api.get('/courses')
    def list_courses():
        with db_session() as db:
            init_workspace_schema(db)
            rows = db.execute(
                'SELECT * FROM ws_courses WHERE teacher_id=? ORDER BY is_demo DESC,created_at ASC',
                (teacher_id(),),
            ).fetchall()
        return jsonify(courses=[dict(r) for r in rows])

    @api.post('/courses')
    def create_course():
        data = request.get_json(silent=True) or {}
        name = str(data.get('name') or '').strip()
        semester = str(data.get('semester') or '').strip()
        if not name or not semester:
            return jsonify(error='课程名称和学期不能为空。'), 400
        cid = 'CRS-' + uuid.uuid4().hex[:8].upper()
        now = _now()
        with db_session() as db:
            init_workspace_schema(db)
            db.execute(
                '''INSERT INTO ws_courses(id,teacher_id,name,semester,description,is_demo,created_at)
                   VALUES (?,?,?,?,?,?,?)''',
                (cid, teacher_id(), name, semester, str(data.get('description') or '').strip(), 0, now),
            )
        return jsonify(id=cid, name=name, semester=semester, description=data.get('description') or '', created_at=now), 201

    @api.put('/courses/<course_id>')
    def update_course(course_id):
        data = request.get_json(silent=True) or {}
        name = str(data.get('name') or '').strip()
        semester = str(data.get('semester') or '').strip()
        if not name or not semester:
            return jsonify(error='课程名称和学期不能为空。'), 400
        with db_session() as db:
            row = owned_course(db, course_id)
            if not row:
                return jsonify(error='课程不存在或无权访问。'), 404
            db.execute(
                'UPDATE ws_courses SET name=?,semester=?,description=? WHERE id=? AND teacher_id=?',
                (name, semester, str(data.get('description') or '').strip(), course_id, teacher_id()),
            )
        return jsonify(id=course_id, name=name, semester=semester)

    def percentage(count, total):
        return round(count * 100 / total, 1) if total else None

    def bucket():
        return {'people': set(), 'items': 0}

    def count_item(row, student):
        row['items'] += 1
        if student:
            row['people'].add(student)

    def counts(row, total):
        n = len(row['people'])
        return {'students': n, 'total_students': total, 'items': row['items'], 'rate': percentage(n, total)}

    def aggregate(records, caliber, *, detail=False):
        standard = release()
        dimensions = standard['issue_dimensions']
        labels = {d['id']: d['name'] for axis in dimensions.values() for d in axis}
        labels.update({'unknown': '表现不明', 'unspecified': '精度未标'})
        people, module_people = set(), defaultdict(set)
        points, nature = defaultdict(bucket), Counter()
        batches = defaultdict(lambda: dict(bucket(), comments=0, verified=0, analyzed=0,
                                           errors=set(), points=defaultdict(bucket), nature=Counter()))
        axes = {name: defaultdict(bucket) for name in ('issue_status', 'manifestation_id', 'evidence_precision')}
        matrix, domains, details = defaultdict(bucket), defaultdict(bucket), defaultdict(bucket)
        detail_people = defaultdict(set)
        recurring = defaultdict(lambda: dict(assignments=set(), items=0, points=defaultdict(set)))
        observations, cases = [], []
        analyzed = verified = issues = verified_items = operations = 0
        deduction_total = None
        shared_groups = unpriced_groups = 0
        for rec in records:
            mod = rec['module']
            key = (mod, rec['class_id'], rec['assignment'])
            batch = batches[key]
            batch['comments'] += 1
            if rec['analysis_status'] != 'analyzed':
                continue
            items, included = effective_items(rec, caliber, include_nonissues=detail)
            if not included:
                continue
            analyzed += 1
            batch['analyzed'] += 1
            reviewed = record_review_state(rec) == 'verified'
            verified += reviewed
            batch['verified'] += reviewed
            student = rec['student_internal_id'] if rec.get('identity_stable') else None
            if student:
                people.add(student)
                module_people[mod].add(student)
                batch['people'].add(student)
            groups, shared, names = {}, set(), {}
            problem_count = 0
            for index, item in enumerate(items):
                status = item['issue_status']
                if detail:
                    count_item(axes['issue_status'][status], student)
                    observations.append((rec, item))
                if status != 'IS01':
                    continue
                issues += 1
                problem_count += 1
                verified_items += reviewed
                batch['items'] += 1
                if student:
                    batch['errors'].add(student)
                im = item['manifestation_id'] or 'unknown'
                nature[im] += 1
                group_id = item.get('deduction_group_id') or ('item', index)
                amount = item.get('deduction_amount')
                if group_id in groups or item.get('deduction_kind') == 'shared':
                    shared.add(group_id)
                if amount is not None or group_id not in groups:
                    groups[group_id] = amount
                if detail:
                    count_item(axes['manifestation_id'][im], student)
                    count_item(axes['evidence_precision'][item['evidence_precision'] or 'unspecified'], student)
                    batch['nature'][im] += 1
                    if item['group']:
                        count_item(domains[mod, item['group']], student)
                kid = item['knowledge_id']
                if not kid:
                    continue
                operations += 1
                point = points[mod, kid]
                point.update(knowledge=item['knowledge'], group=item['group'])
                count_item(point, student)
                if not detail:
                    continue
                names[item['knowledge']] = None
                count_item(batch['points'][kid], student)
                count_item(matrix[mod, kid, im], student)
                if item.get('optional_detail'):
                    count_item(details[mod, kid, item['optional_detail']], student)
                    if student:
                        detail_people[mod, kid].add(student)
                if student:
                    row = recurring[mod, student]
                    row['student'] = rec['student']
                    row['assignments'].add(key)
                    row['items'] += 1
                    row['points'][kid].add(key)
            known = [v for v in groups.values() if v is not None]
            if known:
                deduction_total = (deduction_total or 0) + sum(known)
            shared_groups += len(shared)
            unpriced_groups += len(groups) - len(known)
            if detail and (problem_count or rec['bookmarked']):
                cases.append({'id': rec['id'], 'module': mod, 'knowledge': '、'.join(names),
                              'excerpt': rec['text'], 'bookmarked': rec['bookmarked'], 'issue_count': problem_count,
                              'shared_groups': len(shared), 'unpriced_groups': len(groups) - len(known),
                              'deduction': round(sum(known), 6) if known else None})

        weak = [{'module': mod, 'knowledge_id': kid, 'knowledge': row['knowledge'], 'group': row['group'],
                 **counts(row, len(module_people[mod]))} for (mod, kid), row in points.items()]
        weak.sort(key=lambda x: (-x['students'], -x['items'], x['knowledge_id']))
        stats = {'comments': len(records), 'students': len(people), 'issues': issues, 'operation_items': operations,
                 'unassigned_items': issues - operations, 'verified_items': verified_items, 'verified_records': verified,
                 'verified_rate': percentage(verified_items, issues), 'analyzed_records': analyzed,
                 'analysis_rate': percentage(analyzed, len(records)), 'stable_analyzed_students': len(people),
                 'deduction_total': round(deduction_total, 6) if deduction_total is not None else None,
                 'shared_groups': shared_groups,
                 'unpriced_groups': unpriced_groups}
        return dict(stats=stats, weak=weak, batches=batches, nature=nature, labels=labels, axes=axes,
                    matrix=matrix, domains=domains, details=details, detail_people=detail_people, recurring=recurring,
                    observations=observations, cases=cases, points=points, module_people=module_people)

    @api.get('/home')
    def home_summary():
        data = dataset(request.args.get('course_id', '').strip())
        records = data['records']
        course = next((c for c in data['courses'] if c['id'] == data['active_course_id']), None)
        result = aggregate(records, 'predicted')
        stats = result['stats']
        stats['attention_records'] = sum(bool(attention(rec)) for rec in records)
        queue = {'pending': [], 'failed': []}
        for rec in records:
            status = rec['analysis_status']
            if status in ('unanalyzed', 'stale', 'failed'):
                queue['failed' if status == 'failed' else 'pending'].append(
                    {'id': rec['id'], 'assignment': rec['assignment'], 'status': status})
        density = [{'module': mod, 'class_id': cid, 'assignment': name, 'comments': row['comments'],
                    'students': len(row['people']), 'items': row['items'], 'verified_records': row['verified'],
                    'avg_items': round(row['items'] / row['analyzed'], 2) if row['analyzed'] else None}
                   for (mod, cid, name), row in result['batches'].items()]
        density.sort(key=lambda row: -row['items'])
        rankings = {'ALL': result['weak'][:10]}
        cards = []
        for mod in ('Word', 'Excel', 'PPT'):
            rankings[mod] = [row for row in result['weak'] if row['module'] == mod][:10]
            top = rankings[mod][0] if rankings[mod] else None
            batches = [row for row in density if row['module'] == mod]
            cards.append({'module': mod, 'comments': sum(b['comments'] for b in batches), 'batches': len(batches),
                          'top_knowledge': top['knowledge'] if top else '暂无知识点', 'top_students': top['students'] if top else 0})
        return jsonify(version=data['version'], taxonomy_version=release()['version'], course_id=data['active_course_id'],
                       course_name=course['name'] if course else '尚未建立课程', semester=course['semester'] if course else '',
                       empty=not records, class_count=len(data['classes']), assignment_count=len(data['assignments']),
                       kpis=stats, coverage={'record_total': len(records), 'analyzed_records': stats['analyzed_records'],
                                            'stable_analyzed_students': stats['students'],
                                            'note': '人数按已分析且身份稳定的学生去重；知识点比例按所属模块计算。'},
                       task_queue=queue, module_cards=cards, batch_density=density, rankings=rankings,
                       nature_donut=[{'id': k, 'name': result['labels'][k], 'value': v} for k, v in result['nature'].most_common()],
                       classes=data['classes'], assignments=data['assignments'])

    def comparisons(data, result):
        from itertools import combinations
        pairs = defaultdict(list)
        classes = {c['id']: c['name'] for c in data['classes']}
        for a in data['assignments']:
            key = (a['module'], a['class_id'], a['name'])
            if a.get('shared_key') and key in result['batches']:
                pairs[a['module'], a['shared_key']].append(key)
        cross = []
        for (mod, shared), keys in pairs.items():
            for left, right in combinations(keys, 2):
                if left[1] == right[1]:
                    continue
                a, b = (result['batches'][key] for key in (left, right))
                rows = []
                for kid in a['points'].keys() | b['points'].keys():
                    x, y = (len(batch['points'][kid]['people']) if kid in batch['points'] else 0 for batch in (a, b))
                    rows.append({'knowledge_id': kid, 'knowledge': result['points'][mod, kid]['knowledge'],
                                 'left_count': x, 'right_count': y, 'left_rate': percentage(x, len(a['people'])),
                                 'right_rate': percentage(y, len(b['people']))})
                if rows:
                    rows.sort(key=lambda row: (-row['left_count'] - row['right_count'], row['knowledge_id']))
                    cross.append({'id': f'{mod}:{shared}:{len(cross)}', 'title': shared, 'shared_key': shared, 'module': mod,
                                  'left_assignment': left[2], 'right_assignment': right[2],
                                  'left_class': classes[left[1]], 'right_class': classes[right[1]],
                                  'left_students': len(a['people']), 'right_students': len(b['people']), 'items': rows[:7]})
        return cross

    @api.get('/diagnostics')
    def diagnostics():
        data = dataset(request.args.get('course_id', '').strip())
        filters = {k: request.args.get(k, '').strip() for k in ('class_id', 'module', 'assignment')}
        caliber = request.args.get('caliber', 'predicted').strip()
        selected = [r for r in data['records'] if all(not v or r[k] == v for k, v in filters.items())]
        result = aggregate(selected, caliber, detail=True)
        stats, weak, labels = result['stats'], result['weak'], result['labels']
        top = weak[0] if weak else None
        analyzed = stats['analyzed_records']
        stats.update(avg_issues=round(stats['issues'] / analyzed, 2) if analyzed else None,
                     top_knowledge=top['knowledge'] if top else '暂无', top_rate=top['rate'] if top else None,
                     max_rate=max((row['rate'] for row in weak if row['rate'] is not None), default=None),
                     verified_issues=stats['verified_items'])
        axes = {key: [{'id': code, 'name': labels[code], **counts(row, stats['students'])}
                      for code, row in sorted(rows.items())] for key, rows in result['axes'].items()}
        axes['domain'] = [{'id': f'{mod}:{group}', 'name': f'{mod} · {group}', **counts(row, len(result['module_people'][mod]))}
                          for (mod, group), row in sorted(result['domains'].items())]
        columns = axes['manifestation_id']
        matrix = result['matrix']
        for point in weak:
            mod, kid = point['module'], point['knowledge_id']
            point['behaviors'] = [{'id': col['id'], 'behavior': col['name'],
                                   **counts(matrix[mod, kid, col['id']], point['students'])}
                                  for col in columns if (mod, kid, col['id']) in matrix]
        selected_id = request.args.get('knowledge_id') or request.args.get('knowledge')
        active = next((w for w in weak if selected_id in (w['knowledge_id'], w['knowledge'])), top)
        drill = None
        if active:
            mod, kid = active['module'], active['knowledge_id']
            drill = dict(active, details=[{'name': name, **counts(row, len(result['detail_people'][mod, kid]))}
                                         for (m, k, name), row in result['details'].items() if (m, k) == (mod, kid)])
        axis, value = request.args.get('dimension'), request.args.get('value')
        matches = []
        for rec, item in result['observations']:
            problem = item['issue_status'] == 'IS01'
            match = problem and active and item['knowledge_id'] == active['knowledge_id'] and rec['module'] == active['module']
            if axis == 'issue_status':
                match = item['issue_status'] == value
            elif axis == 'domain':
                match = problem and f"{rec['module']}:{item['group']}" == value
            elif axis == 'evidence_precision':
                match = problem and (item['evidence_precision'] or 'unspecified') == value
            elif axis in ('manifestation_id', 'cell'):
                match = (match if axis == 'cell' else problem) and (item['manifestation_id'] or 'unknown') == value
            elif axis == 'detail':
                match = match and item['optional_detail'] == value
            if match:
                matches.append((rec, item))
        page = min(max(1, request.args.get('page', 1, type=int)), max(1, (len(matches) + 5) // 6))
        samples = []
        for rec, item in matches[(page-1)*6:page*6]:
            samples.append({'record_id': rec['id'], 'student': rec['student'], 'assignment': rec['assignment'],
                            'module': rec['module'], 'bookmarked': rec['bookmarked'], 'text': rec['text'],
                            'status_name': labels[item['issue_status']], 'precision_name': labels.get(item['evidence_precision']),
                            **{k: item.get(k) for k in ('id', 'knowledge', 'group', 'optional_detail', 'scope', 'evidence',
                                  'behavior', 'issue_status', 'manifestation_id', 'evidence_precision', 'deduction_group_id',
                                  'deduction_amount', 'deduction_kind')}})
        evidence = {'page': page, 'total': len(matches), 'items': samples}
        if drill:
            drill['samples'] = evidence['items'] if axis not in axes else []
        repeat = []
        for (mod, student), row in result['recurring'].items():
            kid, keys = max(row['points'].items(), key=lambda pair: len(pair[1]))
            if len(keys) > 1:
                repeat.append({'student': row['student'], 'modules': [mod], 'assignments': len(row['assignments']),
                               'total_items': row['items'], 'top_knowledge': result['points'][mod, kid]['knowledge'],
                               'top_count': len(keys)})
        repeat.sort(key=lambda row: (-row['top_count'], -row['total_items']))
        batches = result['batches']
        classes = {c['id']: c['name'] for c in data['classes']}
        trend = {'batches': [f'{mod} · {classes[cid]} · {name}' for mod, cid, name in batches],
                 'error_rates': [percentage(len(b['errors']), len(b['people'])) for b in batches.values()],
                 'series': [{'name': labels[k], 'data': [b['nature'][k] for b in batches.values()]} for k in result['nature']]}
        cases = sorted(result['cases'], key=lambda row: -row['issue_count'])
        return jsonify(version=data['version'], taxonomy_version=release()['version'], filters=dict(filters, caliber=caliber),
                       caliber=caliber, coverage={'records_in_scope': len(selected), 'included_records': analyzed,
                           'excluded_records': len(selected)-analyzed, 'stable_analyzed_students': stats['students'],
                           'denominator_note': '人数按当前口径下已分析且身份稳定的学生去重。知识点比例按所属模块计算，事项按次计。'},
                       options={'classes': data['classes'], 'assignments': data['assignments'], 'calibers': ['predicted','verified_only']},
                       summary=stats, weak_points=weak, coverage_bars=weak[:6], drilldown=drill, dimensions=axes,
                       evidence=evidence, cross_class=comparisons(data, result), batch_trend=trend, repeat_students=repeat[:12],
                       typical_cases={'top_freq': [c for c in cases if c['issue_count']][:8],
                                      'shared_deduction': [c for c in cases if c['shared_groups']][:8],
                                      'bookmarked': [c for c in cases if c['bookmarked']]})

    @api.get('/students/<student_id>')
    def student_trajectory(student_id):
        data=dataset(request.args.get('course_id','').strip())
        rows=[r for r in data['records'] if r['student']==student_id or r['student_internal_id']==student_id]
        if not rows: return jsonify(error='未找到该匿名学生的作业记录。'),404
        timeline=[]; counter=Counter()
        for r in rows:
            items,_=effective_items(r,'predicted')
            for it in items: counter[it['knowledge']]+=1
            timeline.append({'record_id':r['id'],'class_id':r['class_id'],'module':r['module'],'assignment':r['assignment'],'score':r['score'],'deduction':r['deduction'],'issue_count':len(items),'items':items,'text':r['text'],'review_state':record_review_state(r)})
        return jsonify(student=student_id,record_count=len(rows),total_issues=sum(x['issue_count'] for x in timeline),recurring_kps=[{'knowledge':k,'count':v} for k,v in counter.most_common(8)],timeline=timeline)

    @api.get('/classes')
    def list_classes():
        data=dataset(request.args.get('course_id','').strip()); stats=defaultdict(lambda:{'comments':0,'students':set()}); astats=defaultdict(lambda:{'comments':0,'students':set(),'verified':0,'analyzed':0})
        for r in data['records']:
            stats[r['class_id']]['comments']+=1; stats[r['class_id']]['students'].add(r['student']); a=astats[(r['class_id'],r['assignment'])]; a['comments']+=1; a['students'].add(r['student']); a['analyzed']+=r['analysis_status']=='analyzed'; a['verified']+=record_review_state(r)=='verified'
        out=[]
        for c in data['classes']:
            item=dict(c); item.update(comments=stats[c['id']]['comments'],students=len(stats[c['id']]['students']))
            item['assignments']=[]
            for a in data['assignments']:
                if a['class_id']==c['id']:
                    s=astats[(c['id'],a['name'])]; item['assignments'].append(dict(a,comments=s['comments'],students=len(s['students']),verified=s['verified'],analyzed=s['analyzed']))
            out.append(item)
        return jsonify(classes=out)

    @api.post('/classes')
    def create_class():
        data=request.get_json(silent=True) or {}; name=str(data.get('name') or '').strip(); semester=str(data.get('semester') or '').strip()
        course_id=str(data.get('course_id') or '').strip()
        if not name or not semester: return jsonify(error='请填写教学班名称和学期。'),400
        with db_session() as db:
            init_workspace_schema(db)
            if not course_id:
                row=db.execute('SELECT id FROM ws_courses WHERE teacher_id=? ORDER BY created_at LIMIT 1',(teacher_id(),)).fetchone(); course_id=row['id'] if row else ''
            if not course_id or not owned_course(db,course_id): return jsonify(error='课程不存在或无权访问。'),403
            cid='CLS-'+uuid.uuid4().hex[:8].upper(); now=_now()
            db.execute('''INSERT INTO ws_classes(id,name,semester,note,created_at,teacher_id,course_id,archived,provenance_note) VALUES(?,?,?,?,?,?,?,?,?)''',(cid,name,semester,str(data.get('note') or '').strip(),now,teacher_id(),course_id,0,''))
        return jsonify(id=cid,name=name,semester=semester,course_id=course_id,created_at=now),201

    @api.put('/classes/<class_id>')
    def update_class(class_id):
        data=request.get_json(silent=True) or {}
        with db_session() as db:
            if not owned_class(db,class_id): return jsonify(error='班级不存在或无权访问。'),404
            fields=[]; vals=[]
            for key in ('name','semester','note','course_id','archived'):
                if key in data:
                    if key=='course_id' and not owned_course(db,str(data[key])): return jsonify(error='目标课程无权访问。'),403
                    fields.append(f'{key}=?'); vals.append(data[key] if key=='archived' else str(data[key]).strip())
            if fields: vals += [class_id,teacher_id()]; db.execute(f'UPDATE ws_classes SET {",".join(fields)} WHERE id=? AND teacher_id=?',vals)
        return jsonify(id=class_id)

    @api.get('/classes/<class_id>/roster')
    def get_roster(class_id):
        with db_session() as db:
            if not owned_class(db,class_id): return jsonify(error='班级不存在或无权访问。'),404
            rows=db.execute('''SELECT s.id,s.anon_code,s.masked_sid,s.display_alias,m.status,m.joined_at FROM ws_class_members m JOIN ws_students s ON s.id=m.student_id WHERE m.class_id=? AND m.teacher_id=? ORDER BY s.anon_code''',(class_id,teacher_id())).fetchall()
        return jsonify(items=[dict(r) for r in rows])

    @api.post('/classes/<class_id>/roster')
    def import_roster(class_id):
        data=request.get_json(silent=True) or {}; rows=data.get('students')
        if not isinstance(rows,list): return jsonify(error='students必须为数组。'),400
        with db_session() as db:
            if not owned_class(db,class_id): return jsonify(error='班级不存在或无权访问。'),404
            imported=0; unstable=0
            for row in rows:
                row=row if isinstance(row,dict) else {'student_id':str(row)}
                sid=str(row.get('student_id') or '').strip(); alias=str(row.get('display_alias') or row.get('name') or '').strip()
                if not sid: unstable+=1
                resolve_or_create_student(db,teacher_id(),sid,alias,class_id,str(row.get('anon_code') or ''))
                imported+=1
        return jsonify(imported=imported,unstable=unstable),201

    @api.get('/assignments')
    def list_assignments():
        data=dataset(request.args.get('course_id','').strip()); return jsonify(assignments=data['assignments'])

    @api.post('/assignments')
    def create_assignment():
        data=request.get_json(silent=True) or {}; cid=str(data.get('class_id') or '').strip(); name=str(data.get('name') or '').strip(); module=str(data.get('module') or '').strip()
        if not cid or not name or module not in ALLOWED_MODULES: return jsonify(error='请填写有效的班级、作业名称与课程模块。'),400
        with db_session() as db:
            if not owned_class(db,cid): return jsonify(error='班级不存在或无权访问。'),403
            row=ensure_assignment(db,cid,name,module); return jsonify(dict(row)),201

    @api.put('/assignments/<assignment_id>')
    def update_assignment(assignment_id):
        data=request.get_json(silent=True) or {}
        with db_session() as db:
            row=assignment_row(db,assignment_id)
            if not row: return jsonify(error='作业不存在或无权访问。'),404
            fields=[]; vals=[]
            for key in ('name','module','due_date','shared_key'):
                if key in data:
                    if key=='module' and data[key] not in ALLOWED_MODULES: return jsonify(error='课程模块无效。'),400
                    fields.append(f'{key}=?'); vals.append(str(data[key]).strip())
            if fields: vals += [assignment_id,teacher_id()]; db.execute(f'UPDATE ws_assignments SET {",".join(fields)} WHERE id=? AND teacher_id=?',vals)
        return jsonify(id=assignment_id)

    def list_comment_rows():
        data=dataset(request.args.get('course_id','').strip()); cls={c['id']:c['name'] for c in data['classes']}; rows=[]
        for r in data['records']:
            if request.args.get('class_id','').strip() and r['class_id']!=request.args['class_id'].strip(): continue
            if request.args.get('assignment','').strip() and r['assignment']!=request.args['assignment'].strip(): continue
            if request.args.get('module','').strip() and r['module']!=request.args['module'].strip(): continue
            q=request.args.get('q','').strip().casefold()
            if q and not any(q in str(v or '').casefold() for v in (r['id'],r['student'],r['assignment'],r['text'])): continue
            items,_=effective_items(r,'predicted'); state=record_review_state(r)
            rows.append({'id':r['id'],'student':r['student'],'class_id':r['class_id'],'class_name':cls.get(r['class_id'],r['class_id']),'module':r['module'],'assignment':r['assignment'],'score':r['score'],'deduction':r['deduction'],'text':r['text'],'issue_count':len(items),'review_state':state,'analysis_status':r['analysis_status'],'adopted_source':r['adopted_source'],'adopted_source_label':r['adopted_source_label'],'bookmarked':r['bookmarked'],'is_custom':r['is_custom'],'source_file':r['source_file']})
        page=max(1,int(request.args.get('page',1))); size=min(100,max(1,int(request.args.get('page_size',20)))); total=len(rows); start=(page-1)*size
        return rows[start:start+size],total,page,size

    @api.get('/comments')
    def list_comments():
        rows,total,page,size=list_comment_rows(); return jsonify(items=rows,total=total,page=page,page_size=size,pages=(total+size-1)//size)

    @api.post('/comments')
    def add_comment():
        data=request.get_json(silent=True) or {}; cid=str(data.get('class_id') or '').strip(); assignment=str(data.get('assignment') or '').strip(); module=str(data.get('module') or 'Word').strip(); text=str(data.get('comment') or '').strip()
        if not cid or not assignment or not text or module not in ALLOWED_MODULES: return jsonify(error='请填写班级、作业批次、课程模块与评语内容。'),400
        if not is_valid_score(str(data.get('score') or '')): return jsonify(error='分数格式或范围无效。'),400
        with db_session() as db:
            if not owned_class(db,cid): return jsonify(error='班级不存在或无权访问。'),403
            row=ensure_assignment(db,cid,assignment,module,'手动录入')
            raw_sid=str(data.get('raw_sid') or data.get('student_id') or '').strip(); raw_name=str(data.get('raw_name') or '').strip()
            sid,anon,stable=resolve_or_create_student(db,teacher_id(),raw_sid,raw_name,cid,str(data.get('anon_code') or ''))
            rid='C-'+uuid.uuid4().hex[:8].upper(); clean=anonymize_text(text,raw_name,raw_sid,anon); now=_now()
            db.execute('''INSERT INTO ws_custom_comments(id,student_id,class_id,assignment,module,score,deduction,comment,status,source_file,models_json,created_at,teacher_id,text_version,adopted_source,is_empty,identity_stable,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(rid,sid,cid,assignment,module,str(data.get('score') or '').strip(),str(data.get('deduction') or '').strip() or extract_deduction_tag(clean),clean,'待整理','手动录入','{}',now,teacher_id(),1,'',0 if clean else 1,1 if stable else 0,now))
            items = []
            if data.get('auto_extract') is True:
                items, groups, meta = execute_single_record({'id': rid, 'text': clean, 'module': module}, 'keyword-rules', VERSION)
                save_output(db, rid, '', 'keyword-rules', 1, items, groups, meta, now)
        return jsonify(id=rid,student=anon,identity_stable=stable,issue_count=len(items)),201

    @api.put('/comments/<record_id>')
    def edit_comment(record_id):
        data=request.get_json(silent=True) or {}; text=str(data.get('comment') or '').strip()
        if not text: return jsonify(error='评语内容不能为空。'),400
        current_data, rec=find_record(record_id)
        if not rec: return jsonify(error='未找到该评语记录。'),404
        if not rec['is_custom']: return jsonify(error='示范课程基线评语为只读数据。'),403
        with db_session() as db:
            row=db.execute('SELECT * FROM ws_custom_comments WHERE id=? AND teacher_id=?',(record_id,teacher_id())).fetchone()
            if not row: return jsonify(error='评语不存在或无权访问。'),404
            expected=data.get('text_version')
            if expected is not None and int(expected)!=int(row['text_version']): return jsonify(error='评语已在其他窗口修改，请刷新后重试。',code='VERSION_CONFLICT'),409
            newver=int(row['text_version'])+1; now=_now()
            db.execute('INSERT INTO ws_comment_revisions(id,teacher_id,record_id,old_text,new_text,reason,created_at) VALUES(?,?,?,?,?,?,?)',('REV-'+uuid.uuid4().hex[:8].upper(),teacher_id(),record_id,row['comment'],text,str(data.get('reason') or ''),now))
            db.execute('UPDATE ws_custom_comments SET comment=?,text_version=?,updated_at=? WHERE id=? AND teacher_id=?',(text,newver,now,record_id,teacher_id()))
            db.execute('UPDATE ws_analysis_outputs SET is_stale=1 WHERE teacher_id=? AND record_id=? AND text_version<?',(teacher_id(),record_id,newver))
            save_state(db,record_id,edited_text=text,text_version=newver,review_completed=0,review_completed_by='',review_completed_at='')
        return jsonify(id=record_id,text_version=newver,analysis_status='stale')

    @api.delete('/comments/<record_id>')
    def delete_comment(record_id):
        with db_session() as db:
            row=db.execute('SELECT id FROM ws_custom_comments WHERE id=? AND teacher_id=?',(record_id,teacher_id())).fetchone()
            if not row: return jsonify(error='仅允许删除当前教师的自定义评语，示范基线只读保护。'),403
            db.execute('DELETE FROM ws_custom_comments WHERE id=? AND teacher_id=?',(record_id,teacher_id()))
            db.execute('DELETE FROM ws_record_state WHERE teacher_id=? AND record_id=?',(teacher_id(),record_id))
        return jsonify(deleted=record_id)

    def read_import(f, sheet=None):
        from workspace_core import parse_uploaded_table
        return parse_uploaded_table(f.filename or '', f.read(), sheet)

    @api.post('/import/preview')
    def import_preview():
        f=request.files.get('file')
        if not f: return jsonify(error='请上传 .xlsx、.xls 或 .csv 文件。'),400
        try: sheets,headers,rows=read_import(f,request.form.get('sheet') or None)
        except ValueError as exc: return jsonify(error=str(exc)),400
        mapping=guess_mapping(headers); mapping.update({k:request.form[k] for k in mapping if request.form.get(k) in headers})
        idx={h:i for i,h in enumerate(headers)}; preview=[]
        for no,row in enumerate(rows[:10],1):
            def cell(col): return row[idx[col]] if col in idx and idx[col]<len(row) else ''
            name=cell(mapping['name_col']); sid=cell(mapping['student_id_col']); text=cell(mapping['comment_col']); anon=f'U{no:04d}'
            preview.append({'row_no':no,'raw_student':' / '.join(x for x in (sid,name) if x) or f'第{no}行','anon_student':anon,'raw_comment':text,'anon_comment':anonymize_text(text,name,sid,anon),'score':cell(mapping['score_col']),'deduction':cell(mapping['deduction_col']) or extract_deduction_tag(text)})
        return jsonify(filename=f.filename,sheets=sheets,active_sheet=request.form.get('sheet') or sheets[0],headers=headers,mapping=mapping,total_rows=len(rows),preview=preview)

    @api.post('/import/commit')
    def import_commit():
        f=request.files.get('file')
        if not f: return jsonify(error='请上传评语表格文件。'),400
        cid=str(request.form.get('class_id') or '').strip(); assignment=str(request.form.get('assignment') or Path(f.filename or '新导入作业').stem).strip(); module=str(request.form.get('module') or 'Word').strip()
        if module not in ALLOWED_MODULES: return jsonify(error='课程模块必须为 Word、Excel 或 PPT。'),400
        try: _,headers,rows=read_import(f,request.form.get('sheet') or None)
        except ValueError as exc: return jsonify(error=str(exc)),400
        mapping=guess_mapping(headers); mapping.update({k:request.form.get(k) or '' for k in mapping if request.form.get(k) is not None}); idx={h:i for i,h in enumerate(headers)}
        with db_session() as db:
            if not owned_class(db,cid): return jsonify(error='班级不存在或无权访问。'),403
            ensure_assignment(db,cid,assignment,module,f.filename or '')
            imported=skipped=invalid=0; extracted=0; seen=set(); now=_now()
            for no,row in enumerate(rows,1):
                def cell(col): return row[idx[col]].strip() if col in idx and idx[col]<len(row) else ''
                text=cell(mapping['comment_col']); sid=cell(mapping['student_id_col']); name=cell(mapping['name_col']); score=cell(mapping['score_col'])
                if not text: continue
                if not is_valid_score(score): invalid+=1; continue
                key=(sid or name or f'row-{no}',assignment,cid)
                if key in seen: skipped+=1; continue
                seen.add(key); internal,anon,stable=resolve_or_create_student(db,teacher_id(),sid,name,cid)
                clean=anonymize_text(text,name,sid,anon); rid='IMP-'+uuid.uuid4().hex[:8].upper()
                extract = request.form.get('auto_extract', 'true') == 'true'
                db.execute('''INSERT INTO ws_custom_comments(id,student_id,class_id,assignment,module,score,deduction,
                              comment,status,source_file,models_json,created_at,teacher_id,text_version,adopted_source,
                              is_empty,identity_stable,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                           (rid,internal,cid,assignment,module,score,cell(mapping['deduction_col']) or extract_deduction_tag(clean),
                            clean,'待整理',f.filename or '表格导入','{}',now,teacher_id(),1,'keyword-rules' if extract else '',0,int(stable),now))
                if extract:
                    items, groups, meta = execute_single_record({'id': rid, 'text': clean, 'module': module}, 'keyword-rules', VERSION)
                    extracted += len(items)
                    save_output(db, rid, '', 'keyword-rules', 1, items, groups, meta, now)
                imported += 1
            if not imported: return jsonify(error='所选评语列没有可导入的非空评语。',invalid_rows=invalid),400
        return jsonify(imported=imported,skipped=skipped,invalid=invalid,extracted_issues=extracted,assignment=assignment,class_id=cid),201

    def save_output(db, rid, job_id, method, version, items, groups, meta, now):
        oid = 'OUT-' + uuid.uuid4().hex[:12].upper()
        db.execute('''INSERT INTO ws_analysis_outputs
                      (id,teacher_id,record_id,job_id,method,taxonomy_version,text_version,
                       items_json,groups_json,raw_meta_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
                   (oid, teacher_id(), rid, job_id, method, VERSION, version, json.dumps(items, ensure_ascii=False),
                    json.dumps(groups, ensure_ascii=False), json.dumps(meta, ensure_ascii=False), now))
        return oid

    def job_payload(db, job_id):
        row=db.execute('SELECT * FROM ws_analysis_jobs WHERE id=? AND teacher_id=?',(job_id,teacher_id())).fetchone()
        if not row: return None
        items=[dict(x) for x in db.execute('SELECT * FROM ws_analysis_job_items WHERE job_id=? ORDER BY created_at',(job_id,)).fetchall()]
        return dict(row,items=items)

    def execute_job(job_id, only_ids=None):
        with db_session() as db:
            job = db.execute(
                '''SELECT j.*, c.course_id FROM ws_analysis_jobs j
                   JOIN ws_classes c ON c.id=j.class_id AND c.teacher_id=j.teacher_id
                   WHERE j.id=? AND j.teacher_id=?''',
                (job_id, teacher_id()),
            ).fetchone()
            if not job:
                return None
            method = job['method']
            taxonomy = job['taxonomy_version']
            course_id = job['course_id']
            ids = only_ids or [r['record_id'] for r in db.execute(
                "SELECT record_id FROM ws_analysis_job_items WHERE job_id=? AND status IN ('queued','failed')",
                (job_id,),
            ).fetchall()]
        records_by_id = {r['id']: r for r in dataset(course_id)['records']}
        with db_session() as db:
            job = db.execute(
                '''SELECT j.*, c.course_id FROM ws_analysis_jobs j
                   JOIN ws_classes c ON c.id=j.class_id AND c.teacher_id=j.teacher_id
                   WHERE j.id=? AND j.teacher_id=?''',
                (job_id, teacher_id()),
            ).fetchone()
            if not job:
                return None
            db.execute('UPDATE ws_analysis_jobs SET status=? WHERE id=?', ('running', job_id))
            for rid in ids:
                ji = db.execute(
                    'SELECT * FROM ws_analysis_job_items WHERE job_id=? AND record_id=?',
                    (job_id, rid),
                ).fetchone()
                if not ji:
                    continue
                db.execute('UPDATE ws_analysis_job_items SET status=?,updated_at=? WHERE id=?', ('running', _now(), ji['id']))
                rec = records_by_id.get(rid)
                try:
                    if not rec:
                        raise ValueError('评语不在当前教师工作区。')
                    items, groups, meta = execute_single_record(rec, method, taxonomy)
                    now = _now()
                    state = record_state(db, rid)
                    version = int(rec.get('text_version') or 1)
                    if state and int(state['text_version']) != version:
                        raise ValueError('评语已修改，请重新分析。')
                    oid = save_output(db, rid, job_id, method, version, items, groups, meta, now)
                    has_manual_work = bool(rec.get('manual_issues') or rec.get('review_completed') or any(
                        item.get('decision') for source_items in rec['models'].values() for item in source_items))
                    if (not state or not state['adopted_source'] or state['adopted_source'] == method
                            or method == 'llm-review' and not has_manual_work):
                        save_state(db, rid, adopted_source=method, review_completed=0,
                                   review_completed_by='', review_completed_at='')
                    db.execute(
                        'UPDATE ws_analysis_job_items SET status=?,output_id=?,latency_ms=?,updated_at=? WHERE id=?',
                        ('succeeded', oid, float(meta.get('ms') or 0), now, ji['id']),
                    )
                except Exception as exc:
                    db.execute(
                        'UPDATE ws_analysis_job_items SET status=?,error_message=?,updated_at=? WHERE id=?',
                        ('failed', str(exc), _now(), ji['id']),
                    )
            counts = db.execute(
                'SELECT status,COUNT(*) n FROM ws_analysis_job_items WHERE job_id=? GROUP BY status',
                (job_id,),
            ).fetchall()
            stats = {r['status']: r['n'] for r in counts}
            total = sum(stats.values())
            failed = stats.get('failed', 0)
            done = stats.get('succeeded', 0)
            status = 'failed' if failed and not done else ('partial' if failed else ('completed' if done == total else 'running'))
            db.execute(
                'UPDATE ws_analysis_jobs SET status=?,success_count=?,failed_count=?,finished_at=? WHERE id=?',
                (status, done, failed, _now(), job_id),
            )
            return job_payload(db, job_id)

    @api.post('/assignments/<assignment_id>/analysis')
    def create_analysis_job(assignment_id):
        data = request.get_json(silent=True) or {}
        method = str(data.get('method') or 'keyword-rules').strip()
        taxonomy = data.get('taxonomy_version', VERSION)
        if taxonomy != VERSION:
            return jsonify(error='请使用 v1.0 正式冻结稿。'), 409
        consent = data.get('consented') is True
        if method not in {x['id'] for x in ANALYSIS_METHODS}: return jsonify(error='分析方法无效。'),400
        remote=next(x for x in ANALYSIS_METHODS if x['id']==method)['remote']
        if remote and not consent: return jsonify(error='请启用云端分析。',code='CONSENT_REQUIRED'),400
        with db_session() as db:
            a=assignment_row(db,assignment_id)
            if not a: return jsonify(error='作业不存在或无权访问。'),404
            course_id, class_id, assignment_name = a['course_id'], a['class_id'], a['name']
        recs=[r for r in dataset(course_id)['records'] if r['assignment']==assignment_name and r['class_id']==class_id]
        scope=str(data.get('scope') or 'unanalyzed')
        selected=[]
        for r in recs:
            if scope=='all' or (scope=='failed' and r['analysis_status']=='failed') or (scope=='unanalyzed' and r['analysis_status'] in ('unanalyzed','stale','failed')):
                selected.append(r)
        with db_session() as db:
            a=assignment_row(db,assignment_id)
            if not a: return jsonify(error='作业不存在或无权访问。'),404
            jid='JOB-'+uuid.uuid4().hex[:8].upper(); now=_now()
            db.execute('''INSERT INTO ws_analysis_jobs
               (id,teacher_id,class_id,assignment,module,method,taxonomy_version,status,total_count,consented,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
               (jid,teacher_id(),a['class_id'],a['name'],a['module'],method,taxonomy,'queued',len(selected),1 if consent else 0,now))
            for r in selected:
                db.execute(
                    'INSERT INTO ws_analysis_job_items(id,job_id,record_id,status,created_at,updated_at) VALUES(?,?,?,?,?,?)',
                    ('JI-'+uuid.uuid4().hex[:8].upper(),jid,r['id'],'queued',now,now),
                )
        result=execute_job(jid)
        return jsonify(job=result),201

    @api.get('/tasks')
    def list_tasks():
        with db_session() as db:
            rows = db.execute(
                'SELECT * FROM ws_analysis_jobs WHERE teacher_id=? ORDER BY created_at DESC',
                (teacher_id(),),
            ).fetchall()
        return jsonify(items=[dict(r) for r in rows])

    @api.get('/analysis/jobs')
    def list_jobs():
        with db_session() as db:
            sql = 'SELECT * FROM ws_analysis_jobs WHERE teacher_id=?'
            params = [teacher_id()]
            if request.args.get('assignment_id'):
                assignment = assignment_row(db, request.args['assignment_id'])
                if not assignment:
                    return jsonify(error='作业不存在或无权访问。'), 404
                sql += ' AND class_id=? AND assignment=? AND module=?'
                params.extend([assignment['class_id'], assignment['name'], assignment['module']])
            rows = db.execute(sql + ' ORDER BY created_at DESC', params).fetchall()
        return jsonify(items=[dict(row) for row in rows])

    @api.get('/analysis/jobs/<job_id>')
    def get_job(job_id):
        with db_session() as db: payload=job_payload(db,job_id)
        return jsonify(job=payload) if payload else (jsonify(error='任务不存在或无权访问。'),404)

    @api.post('/analysis/jobs/<job_id>/retry')
    def retry_job(job_id):
        with db_session() as db:
            row=db.execute('SELECT * FROM ws_analysis_jobs WHERE id=? AND teacher_id=?',(job_id,teacher_id())).fetchone()
            if not row: return jsonify(error='任务不存在或无权访问。'),404
            if row['taxonomy_version'] != VERSION:
                return jsonify(error='历史任务只读，请新建分析。'), 409
            db.execute('UPDATE ws_analysis_job_items SET status=\'queued\',error_message=\'\' WHERE job_id=? AND status=\'failed\'',(job_id,))
        result=execute_job(job_id); return jsonify(job=result)

    @api.post('/analysis/jobs/<job_id>/cancel')
    def cancel_job(job_id):
        with db_session() as db:
            cur=db.execute('UPDATE ws_analysis_jobs SET status=\'cancelled\',finished_at=? WHERE id=? AND teacher_id=? AND status IN (\'queued\',\'running\')',(_now(),job_id,teacher_id()))
            if not cur.rowcount: return jsonify(error='任务不存在或已结束。'),409
            db.execute('UPDATE ws_analysis_job_items SET status=\'cancelled\',updated_at=? WHERE job_id=? AND status IN (\'queued\',\'running\')',(_now(),job_id))
        return jsonify(cancelled=job_id)

    import workspace_review as review

    def review_conflict(rec, data, source=None):
        if 'updated_at' in data and data['updated_at'] != rec['updated_at']:
            return jsonify(error='记录已更新，请刷新。', code='VERSION_CONFLICT'), 409
        if source is not None:
            meta = rec['sources_meta'][source]
            if meta['is_stale'] or data.get('output_id', '') != meta.get('output_id', ''):
                return jsonify(error='分析结果已更新，请刷新。', code='VERSION_CONFLICT'), 409

    def reopen_review(db, record_id):
        save_state(db, record_id, review_completed=0, review_completed_by='', review_completed_at='')

    @api.post('/records/<record_id>/adopt')
    def adopt_source(record_id):
        data=request.get_json(silent=True) or {}; source=str(data.get('source') or data.get('method') or '').strip(); _,rec=find_record(record_id)
        if not rec or source not in rec['models']: return jsonify(error='结果来源不存在或无权访问。'),404
        if rec['sources_meta'].get(source,{}).get('is_stale'): return jsonify(error='该结果已过期，重新分析后才能采用。'),409
        with db_session() as db:
            if rec['adopted_source'] != source:
                save_state(db,record_id,adopted_source=source,review_completed=0,review_completed_by='',review_completed_at='')
        return jsonify(record_id=record_id,adopted_source=source,adopted_source_label=source_label(source))

    @api.get('/review/queue')
    def review_queue():
        data=dataset(request.args.get('course_id','').strip()); items=[]
        for r in data['records']:
            state=record_review_state(r); module=request.args.get('module','').strip(); q=request.args.get('q','').strip().casefold()
            if module and r['module']!=module: continue
            if request.args.get('state','').strip() and state!=request.args['state'].strip(): continue
            if q and not any(q in str(v or '').casefold() for v in (r['id'],r['student'],r['assignment'],r['text'])): continue
            flags = attention(r)
            if request.args.get('scope', 'attention') == 'attention' and not flags:
                continue
            counts={k:len(v) for k,v in r['models'].items()}; items.append({'id':r['id'],'student':r['student'],'module':r['module'],'assignment':r['assignment'],'review_state':state,'analysis_status':r['analysis_status'],'adopted_source':r['adopted_source'],'adopted_source_label':r['adopted_source_label'],'count_gap':max(counts.values())-min(counts.values()) if counts else 0,'bookmarked':r['bookmarked'],'counts':counts,'manual_count':len(r['manual_issues']),'excerpt':r['text'][:52]})
            items[-1]['shared_deduction'] = any(group['kind']=='shared' for group in r['deduction_groups'].get(r['adopted_source'], [])) or has_shared_deduction(r['text'])
            items[-1]['attention'] = flags
        sort = request.args.get('sort')
        if sort == 'id':
            items.sort(key=lambda x:x['id'])
        elif sort == 'deduction':
            items.sort(key=lambda x:(not x['shared_deduction'],x['id']))
        else:
            items.sort(key=lambda x:(-len(x['attention']),x['id']))
        page=max(1,int(request.args.get('page',1))); size=min(80,max(1,int(request.args.get('page_size',30)))); total=len(items); start=(page-1)*size
        verified=sum(record_review_state(r)=='verified' for r in data['records']); return jsonify(items=items[start:start+size],total=total,page=page,page_size=size,pages=(total+size-1)//size,progress={'verified':verified,'total':len(data['records']),'rate':round(verified*100/max(1,len(data['records'])),1)})

    @api.get('/review/<record_id>')
    def review_detail(record_id):
        data,rec=find_record(record_id)
        if not rec: return jsonify(error='未找到该评语记录。'),404
        with db_session() as db:
            hist=review.history(db, teacher_id(), record_id)
            revisions=[dict(r) for r in db.execute('SELECT * FROM ws_comment_revisions WHERE teacher_id=? AND record_id=? ORDER BY created_at DESC',(teacher_id(),record_id)).fetchall()]
        shared = any(group['kind']=='shared' for group in rec['deduction_groups'].get(rec['adopted_source'], []))
        return jsonify(dict(rec,attention=attention(rec),review_state=record_review_state(rec),history=hist,revisions=revisions,shared_deduction=shared or has_shared_deduction(rec['text'])))

    @api.post('/records/<record_id>/decisions')
    def save_decision(record_id):
        _,rec=find_record(record_id)
        if not rec: return jsonify(error='未找到该评语记录。'),404
        data=request.get_json(silent=True) or {}; source=str(data.get('model') or data.get('source') or rec['adopted_source']).strip(); item_id=str(data.get('item_id') or '').strip(); status=str(data.get('status') or '').strip(); reason=str(data.get('reason') or '').strip()
        if source not in rec['models'] or status not in ('confirmed','excluded','pending'): return jsonify(error='结果来源或判断状态无效。'),400
        item=next((x for x in rec['models'][source] if x['id']==item_id),None)
        if not item: return jsonify(error='未找到候选问题项。'),404
        conflict = review_conflict(rec, data, source)
        if conflict: return conflict
        if not reason: return jsonify(error='请填写判断依据。'),400
        previous = item['decision'] or item
        if status == 'confirmed':
            try:
                fields = review.review_fields(data, rec['module'], item['evidence'])
            except ValueError as exc:
                return jsonify(error=str(exc)),400
        else:
            fields = dict(previous, reason=reason)
        now = _now()
        with db_session() as db:
            review.audit(db, g.teacher, rec, source, item_id, status, previous, fields, now)
            reopen_review(db, record_id)
        return jsonify(status=status,source=source,item_id=item_id,created_at=now),201

    @api.put('/records/<record_id>/deduction-groups')
    def update_deduction_groups(record_id):
        _, rec = find_record(record_id)
        if not rec: return jsonify(error='未找到该评语记录。'),404
        data = request.get_json(silent=True) or {}
        source = data.get('source') or rec['adopted_source']
        if source not in rec['models']: return jsonify(error='结果来源无效。'),400
        conflict = review_conflict(rec, data, source)
        if conflict: return conflict
        try:
            groups = review.checked_groups(data, rec, source)
        except ValueError as exc:
            return jsonify(error=str(exc)),400
        with db_session() as db:
            review.save_groups(db, g.teacher, rec, source, groups, data.get('reason') or '调整扣分组', _now())
            reopen_review(db, record_id)
        return jsonify(groups=groups)

    @api.post('/records/<record_id>/complete')
    def complete_review(record_id):
        _,rec=find_record(record_id)
        if not rec: return jsonify(error='未找到该评语记录。'),404
        expected=request.get_json(silent=True) or {}; expected_at=expected.get('updated_at')
        if expected_at is not None and expected_at!=rec.get('updated_at'): return jsonify(error='记录已被其他窗口更新，请刷新。',code='VERSION_CONFLICT'),409
        if record_review_state(rec) not in ('verified','clean'): return jsonify(error='仍有候选事项未处理，不能完成整条核验。'),409
        with db_session() as db:
            now=_now(); save_state(db,record_id,review_completed=1,review_completed_by=g.teacher['display_name'],review_completed_at=now)
        return jsonify(record_id=record_id,review_completed=True,completed_at=now)

    @api.get('/records/<record_id>/history')
    def record_history(record_id):
        with db_session() as db:
            rows=review.history(db, teacher_id(), record_id)
            revisions=db.execute('SELECT * FROM ws_comment_revisions WHERE teacher_id=? AND record_id=? ORDER BY created_at DESC',(teacher_id(),record_id)).fetchall()
        return jsonify(decisions=rows,revisions=[dict(r) for r in revisions])

    @api.post('/records/<record_id>/manual-issues')
    @api.put('/records/<record_id>/manual-issues/<issue_id>')
    def save_manual_issue(record_id, issue_id=None):
        _,rec=find_record(record_id)
        if not rec: return jsonify(error='未找到该评语记录。'),404
        data = request.get_json(silent=True) or {}
        conflict = review_conflict(rec, data)
        if conflict: return conflict
        evidence = str(data.get('evidence') or '').strip()
        if not evidence or evidence not in rec['text']: return jsonify(error='补充的原文证据必须逐字连续出现在当前评语中。'),400
        try:
            fields = review.review_fields(data, rec['module'], evidence)
        except ValueError as exc:
            return jsonify(error=str(exc)),400
        previous = next((it for it in rec['manual_issues'] if it['id']==issue_id), None)
        if issue_id and not previous: return jsonify(error='未找到补录事项。'),404
        mid = issue_id or 'MAN-'+uuid.uuid4().hex[:8].upper()
        now = _now()
        values = (fields['knowledge'], fields['group'], fields['behavior'], evidence, fields['reason'],
                  review.VERSION, rec['text_version'], json.dumps(fields,ensure_ascii=False), mid, record_id, teacher_id())
        with db_session() as db:
            if issue_id:
                db.execute('''UPDATE ws_manual_issues SET knowledge=?,group_name=?,behavior=?,evidence=?,reason=?,
                            version=?,text_version=?,fields_json=? WHERE id=? AND record_id=? AND teacher_id=?''', values)
            else:
                db.execute('''INSERT INTO ws_manual_issues
                    (knowledge,group_name,behavior,evidence,reason,version,text_version,fields_json,id,record_id,teacher_id,created_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''', (*values,now))
            review.audit(db, g.teacher, rec, 'manual', mid, 'revised' if previous else 'added', previous or {}, fields, now)
            reopen_review(db, record_id)
        return jsonify(id=mid,record_id=record_id,created_at=previous['created_at'] if previous else now), 200 if previous else 201

    @api.delete('/records/<record_id>/manual-issues/<issue_id>')
    def delete_manual_issue(record_id,issue_id):
        _, rec = find_record(record_id)
        item = next((it for it in rec['manual_issues'] if it['id']==issue_id), None) if rec else None
        if not item: return jsonify(error='未找到补录事项。'),404
        conflict = review_conflict(rec, request.get_json(silent=True) or {})
        if conflict: return conflict
        now = _now()
        with db_session() as db:
            for source, groups in rec['deduction_groups'].items():
                if not any(issue_id in group['item_ids'] for group in groups):
                    continue
                revised = []
                for group in groups:
                    ids = [i for i in group['item_ids'] if i != issue_id]
                    if ids:
                        revised.append(dict(group, item_ids=ids, kind='shared' if len(ids)>1 else 'single'))
                review.save_groups(db, g.teacher, rec, source, revised, '移除补录事项', now)
            review.audit(db, g.teacher, rec, 'manual', issue_id, 'deleted', item, dict(item, reason='移除补录事项'), now)
            db.execute('DELETE FROM ws_manual_issues WHERE id=? AND record_id=? AND teacher_id=?',(issue_id,record_id,teacher_id()))
            reopen_review(db, record_id)
        return jsonify(deleted=issue_id)

    @api.post('/bookmarks/<record_id>')
    def toggle_bookmark(record_id):
        _,rec=find_record(record_id)
        if not rec: return jsonify(error='未找到该评语记录。'),404
        data=request.get_json(silent=True) or {}; now=_now()
        with db_session() as db:
            old=db.execute('SELECT * FROM ws_bookmarks WHERE record_id=? AND teacher_id=?',(record_id,teacher_id())).fetchone()
            if old and data.get('force') is not True:
                db.execute('DELETE FROM ws_bookmarks WHERE record_id=? AND teacher_id=?',(record_id,teacher_id())); return jsonify(record_id=record_id,bookmarked=False)
            db.execute('INSERT OR REPLACE INTO ws_bookmarks(record_id,note,created_at,teacher_id) VALUES(?,?,?,?)',(record_id,str(data.get('note') or ''),now,teacher_id()))
        return jsonify(record_id=record_id,bookmarked=True,note=str(data.get('note') or ''))

    @api.get('/bookmarks')
    def list_bookmarks():
        data=dataset(request.args.get('course_id','').strip()); return jsonify(items=[{'record_id':r['id'],'student':r['student'],'module':r['module'],'assignment':r['assignment'],'note':r['bookmark_note'],'text':r['text'],'knowledges':[x['knowledge'] for x in effective_items(r,'predicted')[0]][:4]} for r in data['records'] if r['bookmarked']])

    @api.get('/taxonomy')
    def get_taxonomy():
        spec = release()
        selected = request.args.get('version') or VERSION
        history = {draft()['version']: draft()}
        for path in sorted(taxonomy_dir_fn().glob('*.json')):
            try:
                obj = json.loads(path.read_text(encoding='utf-8-sig'))
            except (OSError, ValueError):
                continue
            if (isinstance(obj, dict) and isinstance(obj.get('version'), str)
                    and obj['version'] != VERSION and isinstance(obj.get('categories'), list)):
                history.setdefault(obj['version'], obj)
        versions = [dict(version=VERSION, label=f'v{VERSION}', category_count=len(spec['categories']))]
        versions.extend(dict(version=v, label=f'{v} · 历史', category_count=len(s['categories'])) for v, s in history.items())
        result = dict(version=selected, active_version=VERSION, selected_version=selected, versions=versions, read_only=True)
        if selected != VERSION:
            if selected not in history:
                return jsonify(error='找不到该分类版本。'), 404
            src = history[selected]
            with db_session() as db:
                overrides = {r['category_id']: r for r in db.execute(
                    'SELECT * FROM ws_taxonomy_overrides WHERE teacher_id=? AND version=?', (teacher_id(), selected))}
            cats = []
            for c in src['categories']:
                if not isinstance(c, dict) or not c.get('id'):
                    continue
                cat = dict({'name': c['id'], 'module': '未分组', 'group': '未分组', 'enabled': True}, **c)
                ov = overrides.get(c['id'])
                if ov:
                    cat.update(name=ov['name'], definition=ov['definition'], include=ov['include_text'],
                               exclude=ov['exclude_text'], enabled=bool(ov['enabled']))
                cats.append(cat)
            return jsonify(**result, status_text='历史版本', categories=cats, behaviors=src.get('behaviors', []))
        students = defaultdict(set)
        counts = Counter()
        for rec in dataset(request.args.get('course_id', ''))['records']:
            for item in effective_items(rec)[0]:
                kid = item.get('knowledge_id')
                if kid:
                    counts[kid] += 1
                    if rec.get('identity_stable'):
                        students[kid].add(rec['student_internal_id'])
        cats = [dict(c, hit_students=len(students[c['id']]), hit_count=counts[c['id']]) for c in spec['categories']]
        return jsonify(**result, status_text=spec['status'], fingerprint=spec['fingerprint'],
                       categories=cats, behaviors=spec['behaviors'], issue_dimensions=spec['issue_dimensions'],
                       boundaries=spec['boundaries'], mappings=spec['mappings'], can_review=teacher_id() == DEMO_USER_ID)

    @api.put('/taxonomy/active')
    @api.put('/taxonomy/category/<cat_id>')
    def locked_taxonomy(cat_id=None):
        return jsonify(error='正式冻结稿与历史版本只读。'), 409

    @api.post('/lesson-preps')
    def save_lesson_prep():
        data=request.get_json(silent=True) or {}; scope=str(data.get('scope_label') or '').strip() or '当前教学范围'; title=str(data.get('title') or '').strip() or '讲评备课单'; snapshot=data.get('snapshot') if isinstance(data.get('snapshot'),dict) else {}; course=str(data.get('course_id') or '').strip()
        standard = release()
        if snapshot.get('taxonomy_version', standard['version']) != standard['version'] or snapshot.get('taxonomy_fingerprint', standard['fingerprint']) != standard['fingerprint']:
            return jsonify(error='分类标准已更新，请刷新看板后重新生成。'), 409
        snapshot.update(taxonomy_version=standard['version'], taxonomy_fingerprint=standard['fingerprint'],
                        taxonomy_status=standard['status'])
        pid='PREP-'+uuid.uuid4().hex[:8].upper(); now=_now(); contains=bool(data.get('contains_unverified',True) or snapshot.get('cases'))
        with db_session() as db: db.execute('''INSERT INTO ws_lesson_preps(id,teacher_id,course_id,scope_label,caliber_label,verified_coverage_text,title,teacher_note,practice_note,contains_unverified,snapshot_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',(pid,teacher_id(),course,scope,str(data.get('caliber_label') or '模型预测'),str(data.get('verified_coverage_text') or ''),title,str(data.get('teacher_note') or ''),str(data.get('practice_note') or ''),1 if contains else 0,json.dumps(snapshot,ensure_ascii=False),now))
        return jsonify(id=pid,created_at=now,title=title,contains_unverified=contains),201

    @api.get('/lesson-preps')
    def list_lesson_preps():
        course = request.args.get('course_id', '').strip()
        with db_session() as db:
            rows=db.execute('SELECT * FROM ws_lesson_preps WHERE teacher_id=? AND (? = \'\' OR course_id=?) ORDER BY created_at DESC',(teacher_id(),course,course)).fetchall()
        standard = release()
        return jsonify(items=[dict(r, snapshot=_json(r['snapshot_json'],{})) for r in rows],
                       taxonomy_version=standard['version'], taxonomy_status=standard['status'],
                       taxonomy_fingerprint=standard['fingerprint'])

    @api.get('/eval-summary')
    def evaluation_summary():
        from fixed_eval import fixed_history
        from lab import init_store
        with db_session() as db:
            init_store(db)
            lab_runs = db.execute('SELECT COUNT(*) FROM lab_runs').fetchone()[0]
            runs = fixed_history(db, teacher_id())
        return jsonify(
            reference_set=get_reference_status_fn(), formal_metrics_available=False,
            base_record_count=len(load_comments()), lab_run_count=lab_runs, fixed_runs=runs,
        )

    return api
