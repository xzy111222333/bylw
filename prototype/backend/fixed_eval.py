"""Full-comment experiments. Only holdout text reaches the shared lab engines."""
import json
from hashlib import sha256
from pathlib import Path

from flask import Blueprint, g, jsonify, request

from auth import require_teacher
from evaluation_split import partition_rows
from lab import RUN_LOCK, digest, execute, records
from lab_data import EXAMPLES
from lab_remote import get_key
from research_eval import SCHEMA_VERSION, evaluate_dataset, validate_output
from standard import VERSION, release

MAIN_METHODS = ('keyword-rules', 'llm-direct', 'llm-module')


def _store(db):
    db.execute('''CREATE TABLE IF NOT EXISTS fixed_eval_runs (
        id TEXT PRIMARY KEY, owner TEXT NOT NULL, created_at TEXT NOT NULL,
        summary TEXT NOT NULL, result TEXT NOT NULL)''')


def fixed_history(db, owner):
    _store(db)
    return [json.loads(r['summary']) for r in db.execute(
        'SELECT summary FROM fixed_eval_runs WHERE owner=? ORDER BY created_at DESC', (owner,))]


def _references(rows, standard):
    nodes = {c['id']: c for c in standard['categories']}
    axes = {field: {v['id'] for v in standard[key]} for field, key in (
        ('issue_status', 'issue_status'), ('manifestation_id', 'behaviors'), ('evidence_precision', 'evidence_precision'))}
    refs = {}
    for row in rows:
        if 'items' not in row:
            continue
        rid = row['id']
        if not isinstance(row['items'], list) or len(row['items']) > 100:
            raise ValueError(f'{rid}：参考事项须为不超过 100 项的数组。')
        allowed = {k for k, c in nodes.items() if c['module'] == row['module']}
        output = dict(schema_version=SCHEMA_VERSION, comment_id=rid, items=row['items'])
        checked = validate_output(rid, row['text'], output, allowed)
        if not checked['valid']:
            raise ValueError(f"{rid}：{checked['issues'][0]['message']}")
        for item in checked['items']:
            for field, values in axes.items():
                if item[field] is not None and item[field] not in values:
                    raise ValueError(f'{rid}：{field} 不属于当前标准。')
            if item['knowledge_id']:
                group = nodes[item['knowledge_id']]['group']
                if item['group'] not in (None, group):
                    raise ValueError(f'{rid}：领域和节点不匹配。')
                item['group'] = group
            elif item['group'] and not any(nodes[k]['group'] == item['group'] for k in allowed):
                raise ValueError(f'{rid}：领域不属于当前模块。')
        refs[rid] = checked['items']
    if refs and len(refs) != len(rows):
        raise ValueError('留出区须逐条提供参考事项（无事项填 []），或全部省略 items。')
    return refs


def _prepare(data, load_comments):
    if not isinstance(data, dict) or data.get('taxonomy_version') != VERSION or data.get('task', 'full') != 'full':
        raise ValueError(f'主任务仅支持 {VERSION} 完整评语。')
    if not isinstance(data.get('name'), str) or not data['name'].strip():
        raise ValueError('请填写实验名称。')
    methods = data.get('methods')
    if not isinstance(methods, list) or not methods or any(m not in MAIN_METHODS for m in methods) or len(set(methods)) != len(methods):
        raise ValueError('请选择不重复的主任务方法。')
    seed = data.get('random_seed', 42)
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError('随机种子须为 32 位非负整数。')
    source = data.get('source')
    if source == 'local':
        rows = records(load_comments)
    elif source == 'synthetic':
        rows = EXAMPLES['full']
    elif source == 'custom':
        rows = data.get('rows')
    else:
        raise ValueError('请选择数据来源。')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10000:
        raise ValueError('批量输入须为 1 至 10000 条。')
    for row in rows:
        if (not isinstance(row, dict) or row.get('module') not in ('Word', 'Excel', 'PPT')
                or any(not isinstance(row.get(k), str) or not row[k].strip() for k in ('id', 'text'))
                or row.get('taxonomy_version', VERSION) != VERSION):
            raise ValueError('请检查 id、module、text 和标准版本。')
    holdout, partition = partition_rows(rows, seed, synthetic=source == 'synthetic')
    inputs = [{k: r[k] for k in ('id', 'module', 'text')} for r in holdout]
    refs = _references(holdout, release()) if source == 'custom' else {}
    partition['dataset_sha256'] = digest(rows)
    return inputs, partition, refs


def _assess(result, inputs, refs):
    outputs = result.get('outputs', [])
    predictions = {o['id']: o['items'] for o in outputs}
    complete = (result['status'] == 'ok' and len(outputs) == len(inputs) == len(predictions)
                and all(r['id'] in predictions for r in inputs))
    count = sum(len(items) for items in predictions.values())
    missing = sum(not i.get('knowledge_id') for items in predictions.values() for i in items)
    return dict(method=result['method'], complete=complete, ms=result.get('ms'),
                output_count=len(outputs), item_count=count, unassigned=missing,
                evaluation=evaluate_dataset(refs, predictions) if refs and complete else None)


def fixed_eval_api(load_comments, db_session):
    api = Blueprint('fixed_eval', __name__, url_prefix='/api/fixed-eval')

    @api.get('/runs/<rid>')
    @require_teacher(db_session)
    def get_run(rid):
        with db_session() as db:
            _store(db)
            row = db.execute('SELECT result FROM fixed_eval_runs WHERE id=? AND owner=?', (rid, g.teacher['id'])).fetchone()
        if not row:
            return jsonify(error='找不到运行记录。'), 404
        return row['result'], 200, {'Content-Type': 'application/json'}

    @api.post('/runs')
    @require_teacher(db_session)
    def run():
        data = request.get_json(silent=True)
        try:
            inputs, partition, refs = _prepare(data, load_comments)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        source, methods = data['source'], data['methods']
        remote = any(m != 'keyword-rules' for m in methods)
        key = None
        if remote:
            if source == 'local' or data.get('consent') is not True:
                return jsonify(error='请检查数据来源与云端抽取开关。'), 403
            if len(inputs) > 5:
                return jsonify(error='外发留出区每批最多 5 条。'), 400
            key = get_key()
            if not key:
                return jsonify(error='未配置研究用 GPT 凭据。'), 409
        if not RUN_LOCK.acquire(blocking=False):
            return jsonify(error='已有方法正在运行。'), 409
        try:
            result = execute(inputs, 'full', methods, source, key, consent=remote)
        finally:
            RUN_LOCK.release()
        for name in ('fixed_eval.py', 'research_eval.py', 'evaluation_split.py'):
            result['code_sha256'][name] = sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        measures = [_assess(r, inputs, refs) for r in result['results']]
        summary = dict(id=result['id'], name=data['name'].strip(), created_at=result['created_at'],
                       source=source, methods=methods, count=len(inputs), reference_count=len(refs),
                       complete_count=sum(m['complete'] for m in measures), taxonomy_version=VERSION)
        result.update(summary, partition=partition, references=refs, reference_sha256=digest(refs) if refs else None,
                      measures=measures, formal_metrics_available=False, remote_consent=remote)
        body = json.dumps(result, ensure_ascii=False, allow_nan=False)
        with db_session() as db:
            _store(db)
            db.execute('INSERT INTO fixed_eval_runs VALUES(?,?,?,?,?)',
                       (result['id'], g.teacher['id'], result['created_at'], json.dumps(summary), body))
        return body, 201, {'Content-Type': 'application/json'}

    return api
