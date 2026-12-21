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

ROOT = Path(__file__).resolve().parents[2]
DRAFT_TAXONOMY = ROOT / '研究过程记录' / '07_统一分类标准' / '分类标准草案.json'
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

    @api.get('/home')
    def home_summary():
        data = dataset(request.args.get('course_id', '').strip())
        records = data['records']
        selected_course = next((c for c in data['courses'] if c['id'] == data['active_course_id']), None)
        nature = Counter()
        module_comments = Counter()
        module_batches = defaultdict(set)
        kp_students = defaultdict(set)
        kp_items = Counter()
        kp_group = {}
        task_queue = {'pending': [], 'failed': []}
        total_items = verified_items = 0
        analyzed_records = 0
        stable_analyzed_students = set()
        verified_records = 0
        batches = defaultdict(lambda: {'module':'','class_id':'','comments':0,'students':set(),'items':0,'verified':0})
        for rec in records:
            module_comments[rec['module']] += 1
            module_batches[rec['module']].add(rec['assignment'])
            items, included = effective_items(rec, 'predicted')
            if included and rec['analysis_status'] == 'analyzed':
                analyzed_records += 1
                if rec.get('identity_stable'):
                    stable_analyzed_students.add(rec['student_internal_id'])
            if rec['analysis_status'] in ('unanalyzed', 'stale'):
                task_queue['pending'].append({'id':rec['id'],'assignment':rec['assignment'],'status':rec['analysis_status']})
            if rec['analysis_status'] == 'failed':
                task_queue['failed'].append({'id':rec['id'],'assignment':rec['assignment'],'status':'failed'})
            if record_review_state(rec) == 'verified':
                verified_records += 1
            confirmed, _ = effective_items(rec, 'verified_only')
            verified_items += len(confirmed)
            total_items += len(items)
            bs = batches[rec['assignment']]
            bs['module'] = rec['module']; bs['class_id'] = rec['class_id']
            bs['comments'] += 1; bs['students'].add(rec['student']); bs['items'] += len(items)
            bs['verified'] += 1 if record_review_state(rec) == 'verified' else 0
            for item in items:
                nature[item['behavior'].split('：',1)[0]] += 1
                key = (rec['module'], item['knowledge'])
                kp_students[key].add(rec['student'])
                kp_items[key] += 1
                kp_group[key] = item['group']
        def rankings(module=''):
            students = {r['student'] for r in records if not module or r['module'] == module}
            rows = []
            for (mod, knowledge), people in kp_students.items():
                if module and mod != module:
                    continue
                rows.append({'module':mod,'knowledge':knowledge,'group':kp_group[(mod,knowledge)],
                             'students':len(people),'items':kp_items[(mod,knowledge)],
                             'rate':round(len(people)*100/max(1,len(students)),1)})
            return sorted(rows,key=lambda x:(-x['students'],-x['items'],x['knowledge']))[:10]
        module_cards = []
        for module in ('Word','Excel','PPT'):
            top = rankings(module)[:1]
            module_cards.append({'module':module,'comments':module_comments[module],
                'batches':len(module_batches[module]),'top_knowledge':top[0]['knowledge'] if top else '暂无可用预测',
                'top_students':top[0]['students'] if top else 0})
        batch_density = []
        for name, item in sorted(batches.items(), key=lambda x:-x[1]['items']):
            batch_density.append({'assignment':name,'module':item['module'],'class_id':item['class_id'],
                'comments':item['comments'],'students':len(item['students']),'items':item['items'],
                'avg_items':round(item['items']/max(1,item['comments']),2),'verified_records':item['verified']})
        comments = len(records)
        return jsonify({
            'version':data['version'], 'course_id':data['active_course_id'],
            'course_name':selected_course['name'] if selected_course else '尚未建立课程',
            'semester':selected_course['semester'] if selected_course else '',
            'empty': comments == 0,
            'class_count':len(data['classes']), 'assignment_count':len(data['assignments']),
            'kpis': {'students':len({r['student'] for r in records}), 'comments':comments,
                'issues':total_items,'verified_items':verified_items,
                'verified_records':verified_records,'verified_rate':round(verified_items*100/max(1,total_items),1),
                'analyzed_records':analyzed_records,'analysis_rate':round(analyzed_records*100/max(1,comments),1),
                'stable_analyzed_students':len(stable_analyzed_students)},
            'coverage': {'record_total':comments,'analyzed_records':analyzed_records,
                'stable_analyzed_students':len(stable_analyzed_students),
                'note':'比例仅以已成功分析且身份稳定的记录或学生为分母，未导入名册时不推断缺交。'},
            'task_queue':task_queue, 'module_cards':module_cards,
            'nature_donut':[{'id':k,'name':k,'value':v} for k,v in nature.most_common()],
            'batch_density':batch_density,'rankings':{'ALL':rankings(),'Word':rankings('Word'),
                'Excel':rankings('Excel'),'PPT':rankings('PPT')},
            'classes':data['classes'],'assignments':data['assignments'],
        })

    @api.get('/diagnostics')
    def diagnostics():
        data = dataset(request.args.get('course_id', '').strip())
        class_id = request.args.get('class_id', '').strip(); module = request.args.get('module','').strip()
        assignment = request.args.get('assignment','').strip(); caliber = request.args.get('caliber','predicted').strip()
        selected = [r for r in data['records'] if (not class_id or r['class_id']==class_id)
                    and (not module or r['module']==module) and (not assignment or r['assignment']==assignment)]
        unique_students = {r['student'] for r in selected}
        kp_students=defaultdict(set); kp_items=Counter(); kp_meta={}; kp_beh=defaultdict(lambda:defaultdict(set)); samples=defaultdict(list)
        total_issues=verified=0; analyzed=0; excluded=0
        included_students = set()
        record_items = {}
        confirmed_total = 0
        for rec in selected:
            items, included = effective_items(rec, caliber)
            record_items[rec['id']] = items
            if included:
                analyzed += 1
                if rec.get('identity_stable'):
                    included_students.add(rec['student'])
            else: excluded += 1
            total_issues += len(items)
            confirmed_total += len(effective_items(rec, 'verified_only')[0])
            verified = confirmed_total
            for it in items:
                k=it['knowledge']; kp_students[k].add(rec['student']); kp_items[k]+=1; kp_meta[k]={'module':rec['module'],'group':it['group']}
                kp_beh[k][it['behavior']].add(rec['student'])
                if len(samples[k])<8: samples[k].append({'record_id':rec['id'],'student':rec['student'],'assignment':rec['assignment'],'module':rec['module'],'evidence':it['evidence'],'behavior':it['behavior'],'text':rec['text']})
        weak=[]
        for k, people in kp_students.items():
            denom = len(included_students) or 1
            weak.append({'knowledge':k,'module':kp_meta[k]['module'],'group':kp_meta[k]['group'],'students':len(people),'total_students':denom,'rate':round(len(people)*100/denom,1),'items':kp_items[k]})
        weak.sort(key=lambda x:(-x['students'],-x['items'],x['knowledge']))
        active = request.args.get('knowledge','').strip() or (weak[0]['knowledge'] if weak else '')
        drill = None
        if active in kp_students:
            denom=len(kp_students[active]) or 1
            drill={'knowledge':active,'module':kp_meta[active]['module'],'group':kp_meta[active]['group'],'students':len(kp_students[active]),'items':kp_items[active],
                   'rate':round(len(kp_students[active])*100/max(1,len(included_students)),1),
                   'behaviors':[{'behavior':b,'students':len(s),'rate':round(len(s)*100/denom,1)} for b,s in sorted(kp_beh[active].items(),key=lambda x:-len(x[1]))[:8]],
                   'samples':samples[active][:5]}
        repeat=defaultdict(lambda:{'assignments':set(),'items':0,'kps':Counter()})
        for rec in selected:
            items,_=effective_items(rec,caliber)
            for it in items:
                repeat[rec['student']]['assignments'].add(rec['assignment']); repeat[rec['student']]['items']+=1; repeat[rec['student']]['kps'][it['knowledge']]+=1
        repeat_rows=[]
        student_modules = defaultdict(set)
        for rec in selected:
            if rec.get('student'):
                student_modules[rec['student']].add(rec['module'])
        for student,v in repeat.items():
            if len(v['assignments'])>=2:
                k,c=v['kps'].most_common(1)[0]
                repeat_rows.append({'student':student,'assignments':len(v['assignments']),'total_items':v['items'],'top_knowledge':k,'top_count':c,'modules':sorted(student_modules[student])})
        cross=[]
        pairs=defaultdict(list)
        for a in data['assignments']:
            if a.get('shared_key'): pairs[a['shared_key']].append(a)
        for key, pair in pairs.items():
            if len(pair)<2: continue
            left,right=pair[:2]
            lr=[r for r in selected if r['assignment']==left['name']]; rr=[r for r in selected if r['assignment']==right['name']]
            if not lr or not rr: continue
            lk=defaultdict(set); rk=defaultdict(set)
            for r in lr:
                for it,_ in [effective_items(r,caliber)]:
                    for item in it: lk[item['knowledge']].add(r['student'])
            for r in rr:
                for it,_ in [effective_items(r,caliber)]:
                    for item in it: rk[item['knowledge']].add(r['student'])
            allk=sorted(set(lk)|set(rk),key=lambda x:-(len(lk[x])+len(rk[x])))[:7]
            cross.append({'id':key,'title':key,'shared_key':key,'left_assignment':left['name'],'right_assignment':right['name'],
                'items':[{'knowledge':k,'left_count':len(lk[k]),'right_count':len(rk[k]),'left_rate':round(len(lk[k])*100/max(1,len({r['student'] for r in lr})),1),'right_rate':round(len(rk[k])*100/max(1,len({r['student'] for r in rr})),1)} for k in allk]})
        batch_names = list(dict.fromkeys(r['assignment'] for r in selected))
        batch_people = defaultdict(set)
        batch_errors = defaultdict(set)
        behavior_counts = defaultdict(Counter)
        cases = []
        for rec in selected:
            items = record_items[rec['id']]
            _, included = effective_items(rec, caliber)
            if included and rec.get('identity_stable'):
                batch_people[rec['assignment']].add(rec['student'])
                if items:
                    batch_errors[rec['assignment']].add(rec['student'])
            for item in items:
                behavior_counts[item['behavior']][rec['assignment']] += 1
            if included:
                cases.append({'id':rec['id'],'knowledge':'、'.join(dict.fromkeys(i['knowledge'] for i in items)),
                    'excerpt':rec['text'],'deduction':rec['deduction'],'bookmarked':rec['bookmarked'],
                    'issue_count':len(items)})
        frequent_behaviors = sorted(behavior_counts, key=lambda b:-sum(behavior_counts[b].values()))[:6]
        batch_trend = {'batches':batch_names,
            'error_rates':[round(len(batch_errors[n])*100/len(batch_people[n]),1) if batch_people[n] else None for n in batch_names],
            'series':[{'name':b,'data':[behavior_counts[b][n] for n in batch_names]} for b in frequent_behaviors]}
        cases.sort(key=lambda c:-c['issue_count'])
        typical_cases = {'top_freq':cases[:8],
            'shared_deduction':[c for c in cases if has_shared_deduction(c['excerpt'])][:8],
            'bookmarked':[c for c in cases if c['bookmarked']]}
        return jsonify({'version':data['version'],'filters':{'class_id':class_id,'module':module,'assignment':assignment,'caliber':caliber},
            'caliber':caliber,'coverage':{'records_in_scope':len(selected),'included_records':analyzed,'excluded_records':excluded,'denominator_note':'未分析、失败、过期或无稳定身份记录不进入相应比例分母。'},
            'options':{'classes':data['classes'],'assignments':data['assignments'],'calibers':['predicted','verified_only']},
            'summary':{'comments':len(selected),'students':len(unique_students),'issues':total_issues,'avg_issues':round(total_issues/max(1,len(selected)),2),'top_knowledge':weak[0]['knowledge'] if weak else '暂无','top_rate':weak[0]['rate'] if weak else 0,'verified_issues':verified,'verified_rate':round(verified*100/max(1,total_issues),1)},
            'weak_points':weak[:12],'coverage_bars':weak[:6],'drilldown':drill,'cross_class':cross,'batch_trend':batch_trend,'repeat_students':sorted(repeat_rows,key=lambda x:(-x['assignments'],-x['total_items']))[:12],
            'typical_cases':typical_cases})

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
        return jsonify(id=rid,student=anon,identity_stable=stable,issue_count=0),201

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
                extracted_items, _, _ = execute_single_record({'id': rid, 'text': clean, 'module': module}, 'keyword-rules')
                extracted += len(extracted_items)
                db.execute('''INSERT INTO ws_custom_comments(id,student_id,class_id,assignment,module,score,deduction,comment,status,source_file,models_json,created_at,teacher_id,text_version,adopted_source,is_empty,identity_stable,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(rid,internal,cid,assignment,module,score,cell(mapping['deduction_col']) or extract_deduction_tag(clean),clean,'待整理',f.filename or '表格导入',json.dumps({'keyword-rules': extracted_items}, ensure_ascii=False),now,teacher_id(),1,'keyword-rules',0 if clean else 1,1 if stable else 0,now)); imported+=1
            if not imported: return jsonify(error='所选评语列没有可导入的非空评语。',invalid_rows=invalid),400
        return jsonify(imported=imported,skipped=skipped,invalid=invalid,extracted_issues=extracted,assignment=assignment,class_id=cid),201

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
                    oid = 'OUT-' + uuid.uuid4().hex[:8].upper()
                    now = _now()
                    state = record_state(db, rid)
                    version = int(state['text_version']) if state else int(rec.get('text_version') or 1)
                    db.execute(
                        '''INSERT INTO ws_analysis_outputs
                           (id,teacher_id,record_id,job_id,method,taxonomy_version,text_version,is_stale,
                            items_json,groups_json,raw_meta_json,created_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                        (oid, teacher_id(), rid, job_id, method, taxonomy, version, 0,
                         json.dumps(items, ensure_ascii=False), json.dumps(groups, ensure_ascii=False),
                         json.dumps(meta, ensure_ascii=False), now),
                    )
                    if not state or not state['adopted_source']:
                        save_state(db, rid, adopted_source=method)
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
        data=request.get_json(silent=True) or {}; method=str(data.get('method') or 'keyword-rules').strip(); taxonomy=str(data.get('taxonomy_version') or '').strip(); consent=bool(data.get('consented'))
        if method not in {x['id'] for x in ANALYSIS_METHODS}: return jsonify(error='分析方法无效。'),400
        remote=next(x for x in ANALYSIS_METHODS if x['id']==method)['remote']
        if remote and not consent: return jsonify(error='付费远程模型必须先明确提交调用同意。',code='CONSENT_REQUIRED'),400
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
            rows=db.execute('SELECT * FROM ws_analysis_jobs WHERE teacher_id=? ORDER BY created_at DESC',(teacher_id(),)).fetchall()
            out=[]
            for r in rows: out.append(job_payload(db,r['id']))
        return jsonify(items=out)

    @api.get('/analysis/jobs/<job_id>')
    def get_job(job_id):
        with db_session() as db: payload=job_payload(db,job_id)
        return jsonify(job=payload) if payload else (jsonify(error='任务不存在或无权访问。'),404)

    @api.post('/analysis/jobs/<job_id>/retry')
    def retry_job(job_id):
        with db_session() as db:
            row=db.execute('SELECT * FROM ws_analysis_jobs WHERE id=? AND teacher_id=?',(job_id,teacher_id())).fetchone()
            if not row: return jsonify(error='任务不存在或无权访问。'),404
            db.execute('UPDATE ws_analysis_job_items SET status=\'queued\',error_message=\'\' WHERE job_id=? AND status=\'failed\'',(job_id,))
        result=execute_job(job_id); return jsonify(job=result)

    @api.post('/analysis/jobs/<job_id>/cancel')
    def cancel_job(job_id):
        with db_session() as db:
            cur=db.execute('UPDATE ws_analysis_jobs SET status=\'cancelled\',finished_at=? WHERE id=? AND teacher_id=? AND status IN (\'queued\',\'running\')',(_now(),job_id,teacher_id()))
            if not cur.rowcount: return jsonify(error='任务不存在或已结束。'),409
            db.execute('UPDATE ws_analysis_job_items SET status=\'cancelled\',updated_at=? WHERE job_id=? AND status IN (\'queued\',\'running\')',(_now(),job_id))
        return jsonify(cancelled=job_id)

    @api.post('/records/<record_id>/adopt')
    def adopt_source(record_id):
        data=request.get_json(silent=True) or {}; source=str(data.get('source') or data.get('method') or '').strip(); _,rec=find_record(record_id)
        if not rec or source not in rec['models']: return jsonify(error='结果来源不存在或无权访问。'),404
        if rec['sources_meta'].get(source,{}).get('is_stale'): return jsonify(error='该结果已过期，重新分析后才能采用。'),409
        with db_session() as db: save_state(db,record_id,adopted_source=source)
        return jsonify(record_id=record_id,adopted_source=source,adopted_source_label=source_label(source))

    @api.get('/review/queue')
    def review_queue():
        data=dataset(request.args.get('course_id','').strip()); items=[]
        for r in data['records']:
            state=record_review_state(r); module=request.args.get('module','').strip(); q=request.args.get('q','').strip().casefold()
            if module and r['module']!=module: continue
            if request.args.get('state','').strip() and state!=request.args['state'].strip(): continue
            if q and not any(q in str(v or '').casefold() for v in (r['id'],r['student'],r['assignment'],r['text'])): continue
            counts={k:len(v) for k,v in r['models'].items()}; items.append({'id':r['id'],'student':r['student'],'module':r['module'],'assignment':r['assignment'],'review_state':state,'analysis_status':r['analysis_status'],'adopted_source':r['adopted_source'],'adopted_source_label':r['adopted_source_label'],'disagreement':sum(counts.values())-min(counts.values()) if counts else 0,'bookmarked':r['bookmarked'],'counts':counts,'manual_count':len(r['manual_issues']),'excerpt':r['text'][:52]})
        items.sort(key=lambda x:(-x['disagreement'],x['review_state']=='verified',x['id'])); page=max(1,int(request.args.get('page',1))); size=min(80,max(1,int(request.args.get('page_size',30)))); total=len(items); start=(page-1)*size
        verified=sum(record_review_state(r)=='verified' for r in data['records']); return jsonify(items=items[start:start+size],total=total,page=page,page_size=size,pages=(total+size-1)//size,progress={'verified':verified,'total':len(data['records']),'rate':round(verified*100/max(1,len(data['records'])),1)})

    @api.get('/review/<record_id>')
    def review_detail(record_id):
        data,rec=find_record(record_id)
        if not rec: return jsonify(error='未找到该评语记录。'),404
        with db_session() as db:
            hist=[dict(r) for r in db.execute('SELECT * FROM ws_item_decisions WHERE teacher_id=? AND record_id=? ORDER BY id DESC',(teacher_id(),record_id)).fetchall()]
            revisions=[dict(r) for r in db.execute('SELECT * FROM ws_comment_revisions WHERE teacher_id=? AND record_id=? ORDER BY created_at DESC',(teacher_id(),record_id)).fetchall()]
        return jsonify(dict(rec,review_state=record_review_state(rec),history=hist,revisions=revisions,shared_deduction=has_shared_deduction(rec['text'])))

    @api.post('/records/<record_id>/decisions')
    def save_decision(record_id):
        _,rec=find_record(record_id)
        if not rec: return jsonify(error='未找到该评语记录。'),404
        data=request.get_json(silent=True) or {}; source=str(data.get('model') or data.get('source') or rec['adopted_source']).strip(); item_id=str(data.get('item_id') or '').strip(); status=str(data.get('status') or '').strip(); reason=str(data.get('reason') or '').strip()
        if source not in rec['models'] or status not in ('confirmed','excluded','pending'): return jsonify(error='结果来源或判断状态无效。'),400
        item=next((x for x in rec['models'][source] if x['id']==item_id),None)
        if not item: return jsonify(error='未找到候选问题项。'),404
        if not reason: return jsonify(error='请填写判断依据。'),400
        if status=='confirmed' and not all(str(data.get(k) or '').strip() for k in ('knowledge','group','behavior')): return jsonify(error='确认问题时请填写知识点、分组和错误表现。'),400
        now=_now()
        with db_session() as db:
            db.execute('''INSERT INTO ws_item_decisions(teacher_id,version,record_id,source_key,item_id,status,knowledge,group_name,behavior,deduction_group,prev_json,reason,operator_name,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(teacher_id(),data.get('version') or 'workspace-v2',record_id,source,item_id,status,str(data.get('knowledge') or item['knowledge']),str(data.get('group') or item['group']),str(data.get('behavior') or item['behavior']),str(data.get('deduction_group') or item.get('deduction_group_id') or ''),'{}',reason,g.teacher['display_name'],now))
        return jsonify(status=status,source=source,item_id=item_id,created_at=now),201

    @api.post('/records/<record_id>/complete')
    def complete_review(record_id):
        _,rec=find_record(record_id)
        if not rec: return jsonify(error='未找到该评语记录。'),404
        expected=request.get_json(silent=True) or {}; expected_at=expected.get('updated_at')
        if expected_at and expected_at!=rec.get('updated_at'): return jsonify(error='记录已被其他窗口更新，请刷新。',code='VERSION_CONFLICT'),409
        if record_review_state(rec) not in ('verified','clean'): return jsonify(error='仍有候选事项未处理，不能完成整条核验。'),409
        with db_session() as db:
            now=_now(); save_state(db,record_id,review_completed=1,review_completed_by=g.teacher['display_name'],review_completed_at=now)
        return jsonify(record_id=record_id,review_completed=True,completed_at=now)

    @api.get('/records/<record_id>/history')
    def record_history(record_id):
        with db_session() as db:
            rows=db.execute('SELECT * FROM ws_item_decisions WHERE teacher_id=? AND record_id=? ORDER BY id DESC',(teacher_id(),record_id)).fetchall(); revisions=db.execute('SELECT * FROM ws_comment_revisions WHERE teacher_id=? AND record_id=? ORDER BY created_at DESC',(teacher_id(),record_id)).fetchall()
        return jsonify(decisions=[dict(r) for r in rows],revisions=[dict(r) for r in revisions])

    @api.post('/records/<record_id>/manual-issues')
    def add_manual_issue(record_id):
        _,rec=find_record(record_id)
        if not rec: return jsonify(error='未找到该评语记录。'),404
        data=request.get_json(silent=True) or {}; evidence=str(data.get('evidence') or '').strip(); knowledge=str(data.get('knowledge') or '').strip(); behavior=str(data.get('behavior') or '').strip()
        if not evidence or evidence not in rec['text']: return jsonify(error='补充的原文证据必须逐字连续出现在当前评语中。'),400
        if not knowledge or not behavior: return jsonify(error='请填写知识点和错误表现描述。'),400
        mid='MAN-'+uuid.uuid4().hex[:8].upper(); now=_now()
        with db_session() as db: db.execute('''INSERT INTO ws_manual_issues(id,record_id,knowledge,group_name,behavior,evidence,deduction,reason,created_at,teacher_id) VALUES(?,?,?,?,?,?,?,?,?,?)''',(mid,record_id,knowledge,str(data.get('group_name') or '人工补充'),behavior,evidence,str(data.get('deduction') or ''),str(data.get('reason') or '教师划词补充漏抽事项'),now,teacher_id()))
        return jsonify(id=mid,record_id=record_id,created_at=now),201

    @api.delete('/records/<record_id>/manual-issues/<issue_id>')
    def delete_manual_issue(record_id,issue_id):
        with db_session() as db: db.execute('DELETE FROM ws_manual_issues WHERE id=? AND record_id=? AND teacher_id=?',(issue_id,record_id,teacher_id()))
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

    def taxonomy_objects():
        draft=json.loads(DRAFT_TAXONOMY.read_text(encoding='utf-8-sig')); versions=[{'version':draft['version'],'label':f"{draft['version']}（AI统一草案 · {len(draft['categories'])}项）",'approved':False,'category_count':len(draft['categories'])}]; loaded={}; directory=taxonomy_dir_fn(); directory.mkdir(parents=True,exist_ok=True)
        for p in sorted(directory.glob('*.json')):
            try:
                obj=json.loads(p.read_text(encoding='utf-8-sig'))
                if obj.get('version') and isinstance(obj.get('categories'),list): loaded[obj['version']]=obj; versions.append({'version':obj['version'],'label':f"{obj['version']} · {len(obj['categories'])}项",'approved':bool(obj.get('approved')),'category_count':len(obj['categories'])})
            except (OSError,ValueError,json.JSONDecodeError): continue
        return draft,loaded,versions

    @api.get('/taxonomy')
    def get_taxonomy():
        draft,loaded,versions=taxonomy_objects()
        with db_session() as db:
            row=db.execute('SELECT value FROM ws_meta WHERE key=?',(f'active_taxonomy_version:{teacher_id()}',)).fetchone(); active=request.args.get('version') or (row['value'] if row else draft['version']); src=loaded.get(active,draft)
            ovs={r['category_id']:dict(r) for r in db.execute('SELECT * FROM ws_taxonomy_overrides WHERE teacher_id=? AND version=?',(teacher_id(),active)).fetchall()}
        cats=[]
        for c in src['categories']:
            ov=ovs.get(c['id']); cats.append({'id':c['id'],'module':c.get('module','Word'),'group':c.get('group','未分组'),'name':ov['name'] if ov else c.get('name',c['id']),'definition':ov['definition'] if ov else c.get('definition',''),'include':ov['include_text'] if ov else c.get('include',''),'exclude':ov['exclude_text'] if ov else c.get('exclude',''),'status':ov['status'] if ov else c.get('status','待人工独立验证'),'enabled':bool(ov['enabled']) if ov else True,'scope':c.get('scope',''),'researcher_note':c.get('researcher_note',''),'source_cards':c.get('source_cards',[]),'examples':c.get('examples',[])})
        return jsonify(active_version=active,approved=bool(src.get('approved')),status_text=src.get('status','AI协调草案，待人工冻结'),versions=versions,categories=cats,behaviors=src.get('behaviors',draft.get('behaviors',[])))

    @api.put('/taxonomy/active')
    def set_active_taxonomy():
        version=str((request.get_json(silent=True) or {}).get('version') or '').strip()
        if not version: return jsonify(error='请提供版本号。'),400
        with db_session() as db: db.execute('INSERT OR REPLACE INTO ws_meta(key,value) VALUES(?,?)',(f'active_taxonomy_version:{teacher_id()}',version))
        return jsonify(active_version=version)

    @api.put('/taxonomy/category/<cat_id>')
    def update_taxonomy_category(cat_id):
        data=request.get_json(silent=True) or {}; version=str(data.get('version') or 'unified-0.1-ai-coordinated').strip(); name=str(data.get('name') or '').strip(); definition=str(data.get('definition') or '').strip()
        if not name or not definition: return jsonify(error='知识点名称和定义不能为空。'),400
        with db_session() as db: db.execute('''INSERT OR REPLACE INTO ws_taxonomy_overrides(teacher_id,version,category_id,name,definition,include_text,exclude_text,status,enabled,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)''',(teacher_id(),version,cat_id,name,definition,str(data.get('include') or ''),str(data.get('exclude') or ''),str(data.get('status') or '教师已修订'),1 if data.get('enabled',True) else 0,_now()))
        return jsonify(version=version,category_id=cat_id)

    @api.post('/lesson-preps')
    def save_lesson_prep():
        data=request.get_json(silent=True) or {}; scope=str(data.get('scope_label') or '').strip() or '当前教学范围'; title=str(data.get('title') or '').strip() or '讲评备课单'; snapshot=data.get('snapshot') if isinstance(data.get('snapshot'),dict) else {}; course=str(data.get('course_id') or '').strip()
        pid='PREP-'+uuid.uuid4().hex[:8].upper(); now=_now(); contains=bool(data.get('contains_unverified',True))
        with db_session() as db: db.execute('''INSERT INTO ws_lesson_preps(id,teacher_id,course_id,scope_label,caliber_label,verified_coverage_text,title,teacher_note,practice_note,contains_unverified,snapshot_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',(pid,teacher_id(),course,scope,str(data.get('caliber_label') or '模型预测'),str(data.get('verified_coverage_text') or ''),title,str(data.get('teacher_note') or ''),str(data.get('practice_note') or ''),1 if contains else 0,json.dumps(snapshot,ensure_ascii=False),now))
        return jsonify(id=pid,created_at=now,title=title,contains_unverified=contains),201

    @api.get('/lesson-preps')
    def list_lesson_preps():
        course = request.args.get('course_id', '').strip()
        with db_session() as db:
            rows=db.execute('SELECT * FROM ws_lesson_preps WHERE teacher_id=? AND (? = \'\' OR course_id=?) ORDER BY created_at DESC',(teacher_id(),course,course)).fetchall()
        return jsonify(items=[dict(r, snapshot=_json(r['snapshot_json'],{})) for r in rows])

    @api.get('/eval-summary')
    def evaluation_summary():
        data = dataset(request.args.get('course_id', '').strip())
        ref = get_reference_status_fn()
        with db_session() as db:
            try:
                lab_runs = db.execute('SELECT COUNT(*) FROM lab_runs').fetchone()[0]
            except Exception:
                lab_runs = 0
        return jsonify(
            reference_set=ref,
            formal_metrics_available=bool(ref.get('available')),
            base_record_count=sum(not r['is_custom'] for r in data['records']),
            lab_run_count=lab_runs,
            teacher_decisions={},
        )

    return api
