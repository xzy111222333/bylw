from __future__ import annotations
import csv, json, os, sqlite3, uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from flask import Flask, g, jsonify, request
from flask_cors import CORS
from auth import auth_api, init_auth, require_teacher, resolve_user
from standard import VERSION, release
from fixed_eval import fixed_eval_api
from induction.web import induction_api
from method_runner import run_experiment as execute_methods
from teaching import init_teaching, teaching_api
from lab import lab_api
from workspace import init_workspace, workspace_api

ROOT = Path(__file__).resolve().parents[2]
DATA_FILE = ROOT / '清洗后数据' / '02_非空评语_脱敏.csv'
DB_FILE = Path(os.environ.get('PROTOTYPE_DB_FILE', ROOT / 'prototype' / 'data' / 'research.db'))
TAXONOMY_DIR = Path(os.environ.get('PROTOTYPE_TAXONOMY_DIR', ROOT / 'prototype' / 'data' / 'taxonomies'))
METHODS = [
    {'id':'keyword-rules','name':'关键词规则','family':'规则方法','stage':'单错误分类','requirements':['批准分类标准','明确规则表'],'status':'本地执行器可用'},
    {'id':'tfidf-logistic-regression','name':'字符TF-IDF + Logistic Regression','family':'传统机器学习','stage':'单错误分类','requirements':['批准分类标准','带类别的训练样本'],'status':'本地执行器可用'},
    {'id':'tfidf-linear-svc','name':'字符TF-IDF + Linear SVC','family':'传统机器学习','stage':'单错误分类','requirements':['批准分类标准','带类别的训练样本'],'status':'本地执行器可用'},
    {'id':'tfidf-complement-nb','name':'字符TF-IDF + ComplementNB','family':'传统机器学习','stage':'单错误分类','requirements':['批准分类标准','带类别的训练样本'],'status':'本地执行器可用'},
    {'id':'majority-ensemble','name':'规则 + 三分类器多数投票','family':'组合方法','stage':'单错误分类','requirements':['批准分类标准','带类别的训练样本','明确规则表'],'status':'本地执行器可用'},
    {'id':'embedding-knn','name':'句向量近邻分类','family':'向量检索','stage':'候选类别查找 + 分类','requirements':['批准分类标准','已验证句向量模型'],'status':'待模型环境验证'},
    {'id':'setfit','name':'SetFit 少样本分类','family':'少样本学习','stage':'单错误分类','requirements':['批准分类标准','按类整理训练样本'],'status':'待模型环境验证'},
    {'id':'llm-zero-shot','name':'大模型零样本分类','family':'大语言模型','stage':'拆分 + 分类','requirements':['批准分类标准','固定模型与提示词'],'status':'待配置安全本地调用'},
    {'id':'llm-rag','name':'类别检索 + 大模型判断','family':'检索增强生成','stage':'定义检索 + 分类','requirements':['批准分类标准','类别定义索引','固定模型与提示词'],'status':'待配置安全本地调用'},
    {'id':'rules-llm','name':'规则拆分 + 大模型分类','family':'混合管线','stage':'拆分 + 分类 + 校验','requirements':['批准分类标准','规则版本','固定模型与提示词'],'status':'待配置安全本地调用'},
]

app = Flask(__name__)
web_port = int(os.environ.get('PROTOTYPE_WEB_PORT', '5173'))
_ports = {5173, 5187, 5190, web_port}
CORS(
    app,
    supports_credentials=True,
    resources={r'/api/*': {'origins': [f'http://{host}:{p}' for host in ('127.0.0.1', 'localhost') for p in sorted(_ports)]}},
)


@contextmanager
def db_session():
    db = connect()
    try:
        yield db
        db.commit()
    finally:
        db.close()


def connect():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_FILE)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('''CREATE TABLE IF NOT EXISTS experiments (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, dataset_id TEXT NOT NULL,
        taxonomy_version TEXT, methods_json TEXT NOT NULL, split_strategy TEXT NOT NULL,
        random_seed INTEGER NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
        preflight_json TEXT NOT NULL)''')
    if not any(row['name'] == 'teacher_id' for row in db.execute('PRAGMA table_info(experiments)')):
        db.execute("ALTER TABLE experiments ADD COLUMN teacher_id TEXT NOT NULL DEFAULT 'USR-DEMO'")
    db.execute('''CREATE TABLE IF NOT EXISTS method_runs (
        id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL, status TEXT NOT NULL,
        result_json TEXT NOT NULL, created_at TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS reviews (
        id TEXT PRIMARY KEY, comment_id TEXT NOT NULL, evidence TEXT NOT NULL,
        rationale TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL)''')
    init_auth(db)
    init_teaching(db)
    init_workspace(db)
    return db


def load_comments():
    if not DATA_FILE.exists():
        raise FileNotFoundError(f'项目脱敏评语文件不存在：{DATA_FILE}')
    with DATA_FILE.open('r', encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    required = {'记录编号','课程模块','作业批次','规范评语'}
    if not rows or not required.issubset(rows[0]):
        raise ValueError('脱敏评语CSV缺少必需字段或没有数据。')
    return rows


app.register_blueprint(auth_api(db_session))
app.register_blueprint(fixed_eval_api(load_comments, db_session))
app.register_blueprint(induction_api(db_session, lambda: DB_FILE.parent/'induction'/'web'/DB_FILE.stem, lambda: DATA_FILE))
app.register_blueprint(teaching_api(load_comments, lambda: DATA_FILE, db_session))
app.register_blueprint(lab_api(load_comments, db_session))
app.register_blueprint(workspace_api(load_comments, lambda: DATA_FILE, db_session, lambda: TAXONOMY_DIR, lambda: get_reference_status()))


def taxonomy_files():
    spec = release()
    return [dict(version=VERSION, category_count=len(spec['categories']), status=spec['status'], sha256=spec['fingerprint'])]


def get_reference_status():
    ref = ROOT / 'prototype' / 'data' / 'reference_set.csv'
    if not ref.exists(): return {'available':False,'rows':0,'message':'尚未导入经人工确认的参考判断，不能计算正式分类指标。'}
    with ref.open('r',encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
    return {'available':len(rows)>0,'rows':len(rows),'message':'人工参考判断已导入。正式计分仍需核验字段和冻结配对规则。' if rows else '参考判断文件为空。'}


@app.get('/api/health')
def health(): return jsonify({'status':'ok'})

@app.get('/api/overview')
def overview():
    rows=load_comments(); modules={}
    for r in rows: modules[r['课程模块']]=modules.get(r['课程模块'],0)+1
    with db_session() as db:
        user = resolve_user(db)
        runs = db.execute('SELECT COUNT(*) FROM experiments WHERE teacher_id=?', (user['id'],)).fetchone()[0] if user else 0
    tax=taxonomy_files(); refs=get_reference_status()
    return jsonify({'comment_count':len(rows),'module_counts':modules,'experiment_count':runs,'taxonomy_versions':tax,'reference_set':refs,'formal_metrics_available':False})

@app.get('/api/comments')
def comments():
    rows=load_comments(); q=request.args.get('q','').strip().casefold(); module=request.args.get('module',''); page=max(1,int(request.args.get('page',1))); size=min(100,max(1,int(request.args.get('page_size',20))))
    status=request.args.get('status','')
    if q: rows=[r for r in rows if q in (r.get('规范评语') or '').casefold() or q in (r.get('记录编号') or '').casefold()]
    if module: rows=[r for r in rows if r.get('课程模块')==module]
    if status: rows=[r for r in rows if r.get('记录状态')==status]
    total=len(rows); start=(page-1)*size; selected=rows[start:start+size]
    return jsonify({'items':[{'id':r['记录编号'],'module':r['课程模块'],'assignment':r['作业批次'],'comment':r['规范评语'],'status':r.get('记录状态',''),'source_batch':r.get('来源文件','')} for r in selected],'page':page,'page_size':size,'total':total,'pages':(total+size-1)//size})

@app.get('/api/comments/<comment_id>')
def comment_detail(comment_id):
    for r in load_comments():
        if r['记录编号']==comment_id:
            return jsonify({'id':r['记录编号'],'module':r['课程模块'],'assignment':r['作业批次'],'comment':r['规范评语'],'score':r.get('原始分数',''),'deduction':r.get('原始扣分',''),'status':r.get('记录状态',''),'source_batch':r.get('来源文件','')})
    return jsonify({'error':'未找到该评语记录。'}),404

@app.get('/api/methods')
def methods(): return jsonify({'items':METHODS,'taxonomy_versions':taxonomy_files(),'reference_set':get_reference_status()})

@app.get('/api/experiments')
@require_teacher(db_session)
def experiments():
    with db_session() as db:
        rows=db.execute('SELECT * FROM experiments WHERE teacher_id=? ORDER BY created_at DESC',(g.teacher['id'],)).fetchall()
        items=[]
        for row in rows:
            item=dict(row)|{'methods':json.loads(row['methods_json']),'preflight':json.loads(row['preflight_json'])}
            item['runs']=[dict(run)|{'result':json.loads(run['result_json'])} for run in db.execute('SELECT * FROM method_runs WHERE experiment_id=? ORDER BY created_at DESC',(row['id'],)).fetchall()]
            items.append(item)
    return jsonify({'items':items})

@app.post('/api/experiments')
@require_teacher(db_session)
def create_experiment():
    data=request.get_json(force=True); name=(data.get('name') or '').strip(); methods=data.get('methods') or []; split=data.get('split_strategy','near_duplicate_group'); seed=data.get('random_seed',42); tax_version=data.get('taxonomy_version')
    if not name: return jsonify({'error':'请填写实验名称。'}),400
    if split not in {'near_duplicate_group','fixed_test'}: return jsonify({'error':'数据划分方式无效。'}),400
    if not methods or any(m not in {x['id'] for x in METHODS} for m in methods): return jsonify({'error':'至少选择一个候选方法，且方法编号必须来自系统候选池。'}),400
    try: seed=int(seed)
    except (TypeError,ValueError): return jsonify({'error':'随机种子必须为整数。'}),400
    if seed < 0: return jsonify({'error':'随机种子不能小于0。'}),400
    taxes=taxonomy_files(); refs=get_reference_status(); blockers=[]; score_blockers=[]
    if not tax_version or tax_version not in {x['version'] for x in taxes}: blockers.append('没有选择已批准的分类标准版本。')
    if not refs['available']: score_blockers.append(refs['message'])
    preflight={'configuration_valid':not blockers,'can_execute':not blockers,'execution_state':'ready_for_local_input' if not blockers else 'blocked','execution_note':'本地执行器可运行规则与三种TF-IDF分类器。运行需提交带类别的训练样本和预测样本。没有独立人工参考集时只保存预测和重复运行一致性，不计算正式指标。','blockers':blockers,'score_blockers':score_blockers,'checked_at':datetime.now(timezone.utc).isoformat(),'method_prerequisites':{m:next(x for x in METHODS if x['id']==m)['requirements'] for m in methods}}
    eid='EXP-'+uuid.uuid4().hex[:10].upper(); status='configured' if preflight['configuration_valid'] and not score_blockers else ('ready_unscored' if preflight['configuration_valid'] else 'blocked')
    with db_session() as db:
        if not blockers:
            preflight['taxonomy_fingerprint'] = release()['fingerprint']
        db.execute('INSERT INTO experiments VALUES(?,?,?,?,?,?,?,?,?,?,?)',(eid,name,'provided-items',tax_version,json.dumps(methods,ensure_ascii=False),split,seed,status,datetime.now(timezone.utc).isoformat(),json.dumps(preflight,ensure_ascii=False),g.teacher['id']))
    return jsonify({'id':eid,'status':status,'preflight':preflight}),201


@app.post('/api/experiments/<experiment_id>/run')
@require_teacher(db_session)
def run_experiment(experiment_id):
    with db_session() as db:
        experiment=db.execute('SELECT * FROM experiments WHERE id=? AND teacher_id=?',(experiment_id,g.teacher['id'])).fetchone()
    if experiment is None:return jsonify({'error':'未找到该实验档案。'}),404
    methods=json.loads(experiment['methods_json'])
    supported={'keyword-rules','tfidf-logistic-regression','tfidf-linear-svc','tfidf-complement-nb','majority-ensemble'}
    unsupported=sorted(set(methods)-supported)
    if unsupported:return jsonify({'error':'所选路线尚未接入本地执行器：'+', '.join(unsupported)}),501
    if (experiment['taxonomy_version'] != VERSION or
            json.loads(experiment['preflight_json']).get('taxonomy_fingerprint') != release()['fingerprint']):
        return jsonify(error='请基于正式冻结稿新建实验。'),409
    category_ids = {c['id'] for c in release()['categories']}
    data=request.get_json(silent=True)
    if not isinstance(data,dict):return jsonify({'error':'请求必须是JSON对象。'}),400
    train=data.get('training_samples'); predict=data.get('prediction_samples'); rules=data.get('rules'); repeats=data.get('repeats',3)
    if not isinstance(train,list) or not isinstance(predict,list):return jsonify({'error':'training_samples和prediction_samples必须是数组。'}),400
    if len(train)>10000 or len(predict)>10000:return jsonify({'error':'单次训练或预测样本不能超过10000条。'}),413
    if any(not isinstance(row,dict) or not isinstance(row.get('label'),str) or row.get('label') not in category_ids for row in train):return jsonify({'error':'训练样本必须带有批准分类标准中的类别编号。'}),400
    try:
        result=execute_methods(train,predict,methods=methods,rules=rules,taxonomy_version=experiment['taxonomy_version'],repeats=repeats,random_seed=experiment['random_seed'],split_strategy=experiment['split_strategy'])
    except ValueError as error:return jsonify({'error':str(error)}),400
    run_id='RUN-'+uuid.uuid4().hex[:12].upper(); created=datetime.now(timezone.utc).isoformat()
    record={'id':run_id,'experiment_id':experiment_id,'status':result['status'],'result':result,'created_at':created}
    with db_session() as db:
        db.execute('INSERT INTO method_runs VALUES(?,?,?,?,?)',(run_id,experiment_id,result['status'],json.dumps(result,ensure_ascii=False),created))
        db.execute('UPDATE experiments SET status=? WHERE id=?',('predictions_generated_no_reference',experiment_id))
    return jsonify(record),201

@app.get('/api/experiments/<experiment_id>/runs')
@require_teacher(db_session)
def experiment_runs(experiment_id):
    with db_session() as db:
        exists=db.execute('SELECT 1 FROM experiments WHERE id=? AND teacher_id=?',(experiment_id,g.teacher['id'])).fetchone()
        if not exists:return jsonify({'error':'未找到该实验档案。'}),404
        rows=db.execute('SELECT * FROM method_runs WHERE experiment_id=? ORDER BY created_at DESC',(experiment_id,)).fetchall()
    return jsonify({'items':[dict(row)|{'result':json.loads(row['result_json'])} for row in rows]})

@app.post('/api/reviews/<comment_id>')
def save_review(comment_id):
    exists=any(x['记录编号']==comment_id for x in load_comments())
    if not exists:return jsonify({'error':'未找到该评语记录。'}),404
    data=request.get_json(force=True); evidence=(data.get('evidence') or '').strip(); rationale=(data.get('rationale') or '').strip(); status=data.get('status','needs_review')
    if not rationale:return jsonify({'error':'请填写人工判断依据，避免只保存结论。'}),400
    if status not in ('confirmed','needs_review','taxonomy_unclear'):return jsonify({'error':'人工判断状态无效。'}),400
    if evidence and evidence not in next(x['规范评语'] for x in load_comments() if x['记录编号']==comment_id):return jsonify({'error':'证据片段必须连续出现在原评语中。'}),400
    now=datetime.now(timezone.utc).isoformat(); rid='REV-'+uuid.uuid4().hex[:10].upper()
    with db_session() as db: db.execute('INSERT INTO reviews VALUES(?,?,?,?,?,?,?)',(rid,comment_id,evidence,rationale,status,now,now))
    return jsonify({'id':rid,'comment_id':comment_id,'status':status,'created_at':now}),201

@app.get('/api/reviews/<comment_id>')
def reviews(comment_id):
    with db_session() as db: rows=db.execute('SELECT * FROM reviews WHERE comment_id=? ORDER BY created_at DESC',(comment_id,)).fetchall()
    return jsonify({'items':[dict(x) for x in rows]})

@app.post('/api/taxonomies')
@require_teacher(db_session)
def import_taxonomy():
    if 'file' not in request.files:return jsonify({'error':'请选择分类标准JSON文件。'}),400
    f=request.files['file']
    try: data=json.loads(f.read().decode('utf-8-sig'))
    except (UnicodeDecodeError,json.JSONDecodeError):return jsonify({'error':'文件必须为有效UTF-8 JSON。'}),400
    if not isinstance(data,dict) or not isinstance(data.get('version'),str) or not isinstance(data.get('categories'),list) or not data['categories']:
        return jsonify({'error':'JSON须包含 version 字符串及非空 categories 数组。'}),400
    if data.get('approved') is not True:return jsonify({'error':'仅能导入人工审核并明确标记 approved: true 的版本。'}),400
    if data['version'] == VERSION: return jsonify(error='正式冻结稿不能覆盖。'),409
    TAXONOMY_DIR.mkdir(parents=True,exist_ok=True)
    safe=''.join(c for c in data['version'] if c.isalnum() or c in '._-')
    if not safe:return jsonify({'error':'版本号不包含可用字符。'}),400
    path=TAXONOMY_DIR/f'{safe}.json'
    if path.exists():return jsonify({'error':'该版本已存在，系统不会覆盖现有版本。'}),409
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    return jsonify({'version':data['version'],'category_count':len(data['categories'])}),201

if __name__=='__main__':
    app.run(host=os.environ.get('HOST','127.0.0.1'),port=int(os.environ.get('PORT','5000')),debug=False)





