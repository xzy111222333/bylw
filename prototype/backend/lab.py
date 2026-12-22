from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from threading import Lock
from time import perf_counter
from uuid import uuid4

from flask import Blueprint, jsonify, request

from lab_data import EXAMPLES, specification
from lab_remote import REMOTE, get_key, run_remote
from local_pipelines import ENGINE_ERRORS, SUPPORTED_METHODS, run_local
from standard import VERSION

NAMES = {
    'keyword-rules': ('规则', '关键词与正则'),
    'tfidf-linear-svc': ('传统监督', 'TF-IDF · 线性 SVM'),
    'tfidf-logistic-regression': ('传统监督', 'TF-IDF · 逻辑回归'),
    'tfidf-complement-nb': ('传统监督', 'TF-IDF · ComplementNB'),
    'nearest': ('语义向量', '中文向量 · 样本近邻'),
    'prototype': ('语义向量', '中文向量 · 定义检索'),
    'setfit': ('少样本', 'SetFit · 对比微调'),
    'llm-direct': ('大语言模型', 'GPT · 直接抽取'),
    'llm-module': ('大语言模型', 'GPT · 课程约束'),
    'llm-retrieval': ('大语言模型', 'GPT · 向量检索增强'),
}
METHODS = [dict(id=k, family=f, name=n, remote=k in REMOTE) for k, (f,n) in NAMES.items()]
RUN_LOCK = Lock()


def records(load_comments):
    return [dict(id=r['记录编号'], text=r['规范评语'], module=r['课程模块']) for r in load_comments()]


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def init_store(db):
    db.execute('''CREATE TABLE IF NOT EXISTS lab_runs (
        id TEXT PRIMARY KEY, created_at TEXT NOT NULL, task TEXT NOT NULL,
        methods TEXT NOT NULL, count INTEGER NOT NULL, result TEXT NOT NULL)''')


def execute(rows, task, methods, source, key, *, consent=False):
    spec = specification()
    started = perf_counter()
    created = datetime.now(timezone.utc).isoformat()
    local = [m for m in methods if m in SUPPORTED_METHODS]
    outcomes = run_local(rows, task, spec, local) if local else []
    for method in methods:
        if method not in REMOTE:
            continue
        retrieval = None
        if method == 'llm-retrieval':
            try:
                from semantic import classify
                retrieval = classify(rows, spec, ['prototype'])['prototype']
            except ENGINE_ERRORS as exc:
                retrieval = {'error': str(exc)}
        outcomes.append(run_remote(rows, task, spec, method, key, retrieval, source=source, consent=consent))
    engines = ('lab','lab_data','local_pipelines','method_runner','lab_remote','semantic','standard')
    files = [Path(__file__).with_name(n+'.py') for n in engines]
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in files if p.exists()}
    return dict(id=uuid4().hex, created_at=created, task=task, methods=methods, source=source,
                inputs=rows, spec=spec, score=None, status='development-only',
                taxonomy_version=spec['version'], taxonomy_fingerprint=spec['fingerprint'],
                results=sorted(outcomes, key=lambda x: methods.index(x['method'])),
                code_sha256=hashes, spec_sha256=digest(spec), input_sha256=digest(rows),
                wall_ms=round((perf_counter()-started)*1000, 2))


def lab_api(load_comments, db_session):
    api = Blueprint('lab', __name__, url_prefix='/api/lab')

    @api.get('')
    def catalog():
        with db_session() as db:
            init_store(db)
            history = [dict(r) | {'methods': json.loads(r['methods'])} for r in db.execute(
                'SELECT id,created_at,task,methods,count FROM lab_runs ORDER BY created_at DESC')]
        spec = specification()
        return jsonify(methods=METHODS, examples=EXAMPLES, records=records(load_comments),
                       categories=spec['categories'], behaviors=spec['behaviors'], version=spec['version'],
                       issue_dimensions=spec['issue_dimensions'], fingerprint=spec['fingerprint'],
                       training_coverage=spec['training_coverage'], status=spec['status'],
                       history=history, remote_ready=bool(get_key()))

    @api.get('/runs/<rid>')
    def read_run(rid):
        with db_session() as db:
            init_store(db)
            row = db.execute('SELECT result FROM lab_runs WHERE id=?', (rid,)).fetchone()
        if not row:
            return jsonify(error='找不到实验记录'), 404
        return row['result'], 200, {'Content-Type':'application/json'}

    @api.post('/runs')
    def create_run():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error='需要 JSON 实验配置'), 400
        task, source, methods, ids = (data.get(k) for k in ('task','source','methods','ids'))
        if data.get('taxonomy_version', VERSION) not in (VERSION, 'current'):
            return jsonify(error='仅支持当前冻结分类'), 400
        if task not in ('single','full') or source not in ('synthetic','local','custom') or (source=='local' and task!='full'):
            return jsonify(error='请输入有效任务与数据来源'), 400
        if not isinstance(methods,list) or not methods or not all(isinstance(x,str) for x in methods) or len(methods)!=len(set(methods)):
            return jsonify(error='方法不得为空或重复'), 400
        if not set(methods) <= NAMES.keys():
            return jsonify(error='包含不受支持的方法'), 400
        if source == 'custom':
            custom_rows = data.get('custom_rows')
            if not isinstance(custom_rows, list) or not custom_rows or len(custom_rows) > 5:
                return jsonify(error='自由输入评语须为1至5条'), 400
            rows_to_run = []
            for idx_row, cr in enumerate(custom_rows, 1):
                if not isinstance(cr, dict) or not isinstance(cr.get('text'), str) or not cr['text'].strip():
                    return jsonify(error='每条自由输入评语不能为空'), 400
                mod = cr.get('module')
                if mod not in ('Word','Excel','PPT'):
                    return jsonify(error='请选择课程模块'), 400
                rows_to_run.append({'id': str(cr.get('id') or f'U{idx_row}'), 'module': mod, 'text': cr['text'].strip()})
            if len({r['id'] for r in rows_to_run}) != len(rows_to_run):
                return jsonify(error='样本编号不得重复'), 400
        else:
            if not isinstance(ids,list) or not ids or not all(isinstance(x,str) for x in ids) or len(ids)!=len(set(ids)) or len(ids)>5:
                return jsonify(error='样本不得为空、重复或超过单批5条上限'), 400
            pool = records(load_comments) if source=='local' else EXAMPLES[task]
            selected = {r['id']:r for r in pool}
            if not set(ids) <= selected.keys():
                return jsonify(error='样本编号与来源不匹配'), 400
            rows_to_run = [selected[k] for k in ids]
        key = None
        if set(methods).intersection(REMOTE):
            if source not in ('synthetic', 'custom') or data.get('consent') is not True:
                return jsonify(error='云端抽取仅支持合成样例或手动输入，请检查来源与开关。'), 403
            key = get_key()
            if not key:
                return jsonify(error='未配置研究用 GPT 凭据'), 409
        if not RUN_LOCK.acquire(blocking=False):
            return jsonify(error='已有方法正在运行，请稍后查看历史'), 409
        try:
            result = execute(rows_to_run, task, methods, source, key, consent=data.get('consent') is True)
            body = json.dumps(result, ensure_ascii=False, allow_nan=False)
            with db_session() as db:
                init_store(db)
                db.execute('INSERT INTO lab_runs VALUES(?,?,?,?,?,?)',
                           (result['id'],result['created_at'],task,json.dumps(methods),len(rows_to_run),body))
            return body, 201, {'Content-Type':'application/json'}
        finally:
            RUN_LOCK.release()
    return api
