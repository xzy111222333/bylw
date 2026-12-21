from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request


DELIVERABLES = Path(__file__).resolve().parents[2] / '研究过程记录' / '06_三模型分类归纳' / 'v1_1' / 'deliverables'
OBSERVATIONS = DELIVERABLES / '全量问题观察_未合并.csv'
MANIFEST = DELIVERABLES / '覆盖与数量.json'
MODELS = ('GPT', 'Gemini', 'DeepSeek')
LABELS = ('knowledge', 'group', 'behavior')
ITEM_FIELDS = (*LABELS, 'object', 'evidence')
DECISION_FIELDS = ('status', *LABELS, 'reason', 'created_at')


def init_teaching(db):
    db.execute('''CREATE TABLE IF NOT EXISTS teaching_decisions (
        id INTEGER PRIMARY KEY, version TEXT NOT NULL, record_id TEXT NOT NULL,
        model TEXT NOT NULL, item_id TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('confirmed', 'excluded', 'pending')),
        knowledge TEXT NOT NULL, "group" TEXT NOT NULL, behavior TEXT NOT NULL,
        reason TEXT NOT NULL, created_at TEXT NOT NULL)''')
    db.execute('''CREATE INDEX IF NOT EXISTS teaching_history
                  ON teaching_decisions(version, record_id, id DESC)''')


@lru_cache(maxsize=1)
def load_source(load_comments, revision):
    # Cache only the immutable source, never a teacher's decision.
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8-sig'))
    records = {}
    for row in load_comments():
        key = row['记录编号']
        if not key or key in records or not row.get('学生匿名编号'):
            raise ValueError('评语编号缺失、重复或缺少学生匿名编号。')
        records[key] = {
            'id': key, 'student': row['学生匿名编号'], 'module': row['课程模块'],
            'assignment': row['作业批次'], 'text': row['规范评语'],
            'models': {model: [] for model in MODELS},
        }

    seen = set()
    counts = Counter()
    with OBSERVATIONS.open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            key, model, item_id = row['record_id'], row['model'], row['local_id']
            identity = (key, model, item_id)
            if key not in records or records[key]['module'] != row['module'] or model not in MODELS:
                raise ValueError('模型观察与评语数据不匹配。')
            if not item_id or identity in seen or not all(row[field] for field in ITEM_FIELDS):
                raise ValueError('模型观察编号重复或内容不完整。')
            seen.add(identity)
            counts[model] += 1
            item = {'id': item_id, 'decision': None}
            item.update((field, row[field]) for field in ITEM_FIELDS)
            records[key]['models'][model].append(item)

    if len(records) != manifest['input_records'] or any(
        counts[model] != manifest['models'][model]['items'] or
        len(records) != manifest['models'][model]['records'] for model in MODELS
    ):
        raise ValueError('评语或模型观察数量与来源清单不符。')
    return manifest['version'], records


def with_decisions(record, decisions):
    if not decisions:
        return record
    models = {}
    for model, items in record['models'].items():
        models[model] = [
            dict(item, decision=decision) if (decision := decisions.get((model, item['id']))) else item
            for item in items
        ]
    return dict(record, models=models)


def teaching_api(load_comments, comments_path, db_session):
    api = Blueprint('teaching', __name__, url_prefix='/api/teaching')

    def source():
        revision = tuple((path, path.stat().st_mtime_ns) for path in (comments_path(), OBSERVATIONS, MANIFEST))
        return load_source(load_comments, revision)

    @api.errorhandler(OSError)
    @api.errorhandler(KeyError)
    @api.errorhandler(ValueError)
    @api.errorhandler(csv.Error)
    def source_error(error):
        current_app.logger.exception('读取教学数据失败')
        return jsonify(error='教学数据缺失或与来源清单不符，请检查脱敏评语和三模型观察文件。'), 503

    @api.get('')
    def teaching():
        version, records = source()
        latest = {}
        with db_session() as db:
            rows = db.execute('''SELECT * FROM teaching_decisions WHERE id IN (
                SELECT MAX(id) FROM teaching_decisions WHERE version=?
                GROUP BY record_id, model, item_id)''', (version,))
            for row in rows:
                decisions = latest.setdefault(row['record_id'], {})
                decisions[row['model'], row['item_id']] = {k: row[k] for k in DECISION_FIELDS}
        return jsonify(version=version, records=[
            with_decisions(record, latest.get(key)) for key, record in records.items()
        ])

    @api.get('/<record_id>/history')
    def history(record_id):
        version, records = source()
        if record_id not in records:
            return jsonify(error='未找到该评语记录。'), 404
        with db_session() as db:
            rows = db.execute('''SELECT model, item_id, status, knowledge, "group", behavior, reason, created_at
                                 FROM teaching_decisions WHERE version=? AND record_id=? ORDER BY id DESC''',
                              (version, record_id))
            return jsonify(items=[dict(row) for row in rows])

    @api.post('/<record_id>/decisions')
    def save_decision(record_id):
        version, records = source()
        if record_id not in records:
            return jsonify(error='未找到该评语记录。'), 404
        data = request.get_json(silent=True)
        fields = ('model', 'item_id', 'status', *LABELS, 'reason')
        if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in fields):
            return jsonify(error='请提交完整的教师判断，所有字段均须为文本。'), 400
        values = {k: data[k].strip() for k in fields}
        model, item_id = values.pop('model'), values.pop('item_id')
        if model not in MODELS or values['status'] not in ('confirmed', 'excluded', 'pending'):
            return jsonify(error='模型或判断状态无效。'), 400
        if not any(item['id'] == item_id for item in records[record_id]['models'][model]):
            return jsonify(error='未找到该模型在此评语下的候选问题。'), 404
        if not values['reason']:
            return jsonify(error='请填写教师判断依据。'), 400
        if values['status'] == 'confirmed' and not all(values[k] for k in LABELS):
            return jsonify(error='确认问题时请填写分类、知识点和错误表现。'), 400
        values['created_at'] = datetime.now(timezone.utc).isoformat()
        with db_session() as db:
            db.execute('''INSERT INTO teaching_decisions
                (version, record_id, model, item_id, status, knowledge, "group", behavior, reason, created_at)
                VALUES (:version, :record_id, :model, :item_id, :status, :knowledge, :group, :behavior, :reason, :created_at)''',
                dict(values, version=version, record_id=record_id, model=model, item_id=item_id))
        return jsonify(values), 201

    return api
