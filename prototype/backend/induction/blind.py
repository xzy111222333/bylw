"""Coordinator-only endpoints. Reviewers get a portable, independently coded form."""
import json
import re
import secrets
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from statistics import median

from flask import jsonify, request

from .corpus import digest
from .partition import normalized
from .runtime import FIELDS, read


class InvalidReview(ValueError):
    pass


def check(condition, message):
    if not condition:
        raise InvalidReview(message)


def text(value, limit, label):
    check(isinstance(value, str) and 0 < len(value.strip()) <= limit, f'{label}须为 1–{limit} 个字符')
    return value.strip()


def code():
    return secrets.token_hex(12)


@contextmanager
def store(folder):
    with closing(sqlite3.connect(folder / 'blind.sqlite3')) as db, db:
        db.row_factory = sqlite3.Row
        db.executescript('''
            CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, frozen TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS packages(id TEXT PRIMARY KEY, session TEXT NOT NULL,
                mapping TEXT NOT NULL, reviewer TEXT, answer TEXT, UNIQUE(session, reviewer));
        ''')
        yield db


def questions(snapshot, module, options):
    units = snapshot['units']
    if options.get('mode') == 'holdout':
        pool = [u for u in snapshot['holdout'] if module == 'all' or u['module'] == module]
        check(pool, '当前模块没有留出问题')
        if 'sample' in options:
            size = options['sample']
            check(type(size) is int and 1 <= size <= len(pool), '抽查数超出留出范围')
            pool = sorted(pool, key=lambda u:digest([snapshot['partition']['fingerprint'], u['id']]))[:size]
        return [dict(text=u['text'], module=u['module']) for u in pool]
    if options.get('mode') == 'internal':
        pool = [u for u in units if u['status'] in ('candidate', 'confirmed')
                and (module == 'all' or u['module'] == module)]
        size = options.get('size')
        check(type(size) is int and 1 <= size <= min(len(pool), 500), '抽题数超出候选范围（最多 500 题）')
        return [dict(text=u['text'], module=u['module']) for u in secrets.SystemRandom().sample(pool, size)]

    check(options.get('mode') == 'external', '请选择题源')
    supplied = options.get('questions')
    check(isinstance(supplied, list) and 1 <= len(supplied) <= 500, '请提供 1–500 道脱敏新题')
    seen = {normalized(u['text']) for u in units}
    seen.update(normalized(u['text']) for u in snapshot.get('holdout', []))
    records = [normalized(r) for r in snapshot.get('records', {}).values()]
    result = []
    for i, item in enumerate(supplied, 1):
        value = text(item, 1000, f'第 {i} 题')
        key = normalized(value)
        check(key and key not in seen and not any(key in r for r in records),
              f'第 {i} 题无有效内容、重复或已在分区中')
        seen.add(key)
        result.append(dict(text=value, module=module))
    return result


def freeze(group, options):
    axis, module = options.get('axis'), options.get('module')
    version = options.get('version', 1)
    check(axis in ('knowledge', 'behavior') and isinstance(module, str) and module, '请选择评价维度与模块')
    check(type(version) is int and version > 0, '版本无效')
    scope = [r for r in group['runs'] if r['axis'] == axis and r['module'] == module]
    manuals = []
    for run in scope:
        if run.get('state', 'succeeded') not in ('succeeded', 'completed'):
            continue
        editions = [run, *run.get('revisions', [])]
        if len(editions) < version or not editions[version - 1]['categories']:
            continue
        cards = editions[version - 1]['categories']
        names = {c['id']: c['name'] for c in cards}
        manuals.append(dict(route=run['route'], run_id=run['run_id'], calls=run.get('calls'),
                            seconds=run.get('seconds'), cards=[dict(parent=names.get(c.get('parent_id'), ''),
                            **{k:c.get(k, '') for k in FIELDS}) for c in cards]))
    check(manuals, '当前维度、模块与版本没有完整手册')
    # Only the permitted prose goes to reviewers. Also strip identifiers echoed in generated prose.
    identifiers = {r['route'] for r in scope} | {r['run_id'] for r in scope}
    identifiers.update(r.get('method') for r in scope if r.get('method'))
    for run in scope:
        for edition in [run, *run.get('revisions', [])]:
            identifiers.update(c['id'] for c in edition.get('categories', []) if c.get('id'))
    pattern = re.compile(r'https?://\S+|(?<![a-z0-9])(?:' + '|'.join(map(re.escape, sorted(identifiers, key=len, reverse=True)))
                         + r'|[URF]\d+|TF[- ]?IDF|K[- ]?means|NMF|BERTopic|BGE|TopicGPT|TnT[- ]?LLM|GPT[\w.-]*|LLM)(?![a-z0-9])', re.I)
    items = questions(group['snapshot'], module, options)
    for manual in manuals:
        for card in manual['cards']:
            for field, value in card.items():
                check(isinstance(value, str), '手册含非文本字段')
                card[field] = pattern.sub('〔隐去〕', value)
    # A1, B2 etc. in source text may be spreadsheet references, not method codes.
    for item in items:
        item['text'] = re.sub(r'https?://\S+|\b[URF]\d{3,}\b', '〔隐去〕', item['text'])
    secrets.SystemRandom().shuffle(manuals)
    return dict(session_id=code(), created_at=datetime.now(timezone.utc).isoformat(), axis=axis, module=module,
                version=version, mode=options['mode'], snapshot=digest(group['snapshot']), planned=len(scope),
                partition_id=group.get('partition_id'), question_hash=digest(items),
                manuals=manuals, questions=items)


def issue(session, sequence):
    # A random starting order, then rotate across reviewers to balance position effects.
    rng = secrets.SystemRandom()
    manuals, mapping = [], {}
    for offset in range(len(session['manuals'])):
        index = (sequence + offset) % len(session['manuals'])
        cards = session['manuals'][index]['cards']
        blind = code()
        categories = {code(): i for i in rng.sample(range(len(cards)), len(cards))}
        units = {code(): i for i in rng.sample(range(len(session['questions'])), len(session['questions']))}
        mapping[blind] = dict(index=index, categories=categories, units=units)
        manuals.append(dict(blind_code=blind, categories=[dict(code=k, **cards[i]) for k, i in categories.items()],
                            units=[dict(code=k, **session['questions'][i]) for k, i in units.items()]))
    return dict(package_id=code(), axis=session['axis'], module=session['module'], manuals=manuals), mapping


def validate(answer, mapping):
    check('draft' not in answer, '草稿不能交卷，请导出完整答卷')
    check(set(answer) == {'reviewer_id', 'exposed', 'package_id', 'judgments'}, '答卷字段不正确')
    reviewer = text(answer.get('reviewer_id'), 40, '评审代号')
    check(type(answer.get('exposed')) is bool, '请登记是否看过已有草案')
    rows = answer.get('judgments')
    required = sum(len(m['units']) for m in mapping.values())
    check(isinstance(rows, list) and len(rows) == required, f'须交齐 {required} 条判断，缺答请明确标为跳过')
    seen = set()
    for i, row in enumerate(rows, 1):
        label = f'第 {i} 条：'
        check(isinstance(row, dict) and set(row) == {'blind_code', 'unit_code', 'assigned_code', 'status',
                                                     'granularity', 'teaching', 'seconds', 'note'}, label + '字段错误')
        blind, unit, category = (row.get(k) for k in ('blind_code', 'unit_code', 'assigned_code'))
        check(isinstance(blind, str) and blind in mapping, label + '手册不属于本包')
        manual = mapping[blind]
        check(isinstance(unit, str) and unit in manual['units'], label + '题号不属于本手册')
        check(unit not in seen, label + '重复作答')
        seen.add(unit)
        status = row.get('status')
        check(status in ('fit', 'ambiguous', 'unfit', 'skip'), label + '判断无效')
        assigned = status in ('fit', 'ambiguous')
        check(isinstance(category, str) and (category in manual['categories'] if assigned else category == ''),
              label + '类别与手册或判断不匹配')
        check(row.get('granularity') in (('ok', 'too_broad', 'too_narrow') if assigned else ('',)), label + '粒度无效')
        check(row.get('teaching') in (('yes', 'no') if status != 'skip' else ('',)), label + '教学评价无效')
        check(type(row.get('seconds')) is int and 0 <= row['seconds'] <= 86400, label + '耗时无效')
        text(row.get('note'), 500, label + '理由')
    return unicodedata.normalize('NFKC', reviewer).casefold()


def rate(n, d):
    return round(100 * n / d, 1) if d else None


def summary(db, session):
    sid = session['session_id']
    issued = db.execute('SELECT count(*) FROM packages WHERE session=?', (sid,)).fetchone()[0]
    votes = defaultdict(list)
    reviewers = []
    for entry in db.execute('SELECT mapping, answer FROM packages WHERE session=? AND answer IS NOT NULL', (sid,)):
        mapping, answer = json.loads(entry['mapping']), json.loads(entry['answer'])
        reviewers.append(dict(reviewer_id=answer['reviewer_id'], exposed=answer['exposed']))
        for row in answer['judgments']:
            manual = mapping[row['blind_code']]
            votes[manual['index'], manual['units'][row['unit_code']]].append(dict(
                reviewer=len(reviewers), category=manual['categories'].get(row['assigned_code']),
                **{k:row[k] for k in ('status', 'granularity', 'teaching', 'seconds', 'note')}))
    rows, differences = [], []
    for index, manual in enumerate(session['manuals']):
        counts, times = Counter(), []
        pairs = agreed = 0
        for j, question in enumerate(session['questions']):
            answers = votes[index, j]
            choices = Counter()
            for a in answers:
                counts[a['status']] += 1
                if a['status'] != 'skip':
                    choices[a['status'], a['category']] += 1
                    counts[a['granularity']] += 1
                    counts[a['teaching']] += 1
                    times.append(a['seconds'])
            n = sum(choices.values())
            pairs += n * (n - 1) // 2
            agreed += sum(c * (c - 1) // 2 for c in choices.values())
            if len(choices) > 1:
                for a in answers:
                    if a['category'] is not None:
                        a['category'] = manual['cards'][a['category']]['name']
                differences.append(dict(run_id=manual['run_id'], route=manual['route'], text=question['text'], answers=answers))
        total = len(times)
        rows.append(dict(run_id=manual['run_id'], route=manual['route'], calls=manual['calls'], seconds=manual['seconds'],
                         judgments=total, skipped=counts['skip'], coverage=rate(counts['fit'], total),
                         ambiguity=rate(counts['ambiguous'], total), unfit=rate(counts['unfit'], total),
                         teaching=rate(counts['yes'], total), granularity=rate(counts['ok'], total-counts['unfit']),
                         pairs=pairs, agreement=rate(agreed, pairs), median_seconds=median(times) if times else None))
    return dict(**{k:v for k,v in session.items() if k not in ('manuals', 'questions')},
                size=len(session['questions']), issued=issued, reviewers=reviewers, rows=rows, differences=differences)


def register(bp, owned):
    root = '/groups/<gid>/blind'

    @bp.errorhandler(InvalidReview)
    def review_error(exc):
        return jsonify(error=str(exc)), 400

    @bp.route(root, methods=['GET', 'POST'])
    def blind_sessions(gid):
        folder, group = owned(gid)
        with store(folder) as db:
            if request.method == 'GET':
                return jsonify(sessions=[summary(db, json.loads(row[0])) for row in
                                         db.execute('SELECT frozen FROM sessions ORDER BY rowid DESC')])
            options = request.get_json(silent=True)
            check(isinstance(options, dict), '评价配置无效')
            if options.get('mode') == 'holdout':
                check(group.get('partition_id'), '本组没有固定留出集')
                check('questions' not in options and 'size' not in options, '留出题目由冻结分区确定')
            if group.get('partition_id'):
                manifest = group['snapshot']['partition']
                pool = read(folder/'holdout.json')
                check(group['partition_id'] == digest({k:v for k,v in manifest.items() if k != 'fingerprint'})
                      and digest(pool) == manifest['holdout_hash'], '留出分区指纹不匹配')
                group['snapshot']['holdout'] = pool
            session = freeze(group, options)
            db.execute('INSERT INTO sessions VALUES (?,?)', (session['session_id'], json.dumps(session, ensure_ascii=False)))
            return jsonify(summary(db, session)), 201

    def load(db, sid):
        record = db.execute('SELECT frozen FROM sessions WHERE id=?', (sid,)).fetchone()
        check(record, '本实验组没有这轮盲审')
        return json.loads(record[0])

    @bp.post(root + '/<sid>/packages')
    def blind_package(gid, sid):
        folder, _ = owned(gid)
        with store(folder) as db:
            db.execute('BEGIN IMMEDIATE')
            session = load(db, sid)
            sequence = db.execute('SELECT count(*) FROM packages WHERE session=?', (sid,)).fetchone()[0]
            package, mapping = issue(session, sequence)
            db.execute('INSERT INTO packages(id, session, mapping) VALUES (?,?,?)',
                       (package['package_id'], sid, json.dumps(mapping)))
            return jsonify(package), 201

    @bp.post(root + '/<sid>/answers')
    def blind_answer(gid, sid):
        folder, _ = owned(gid)
        answer = request.get_json(silent=True)
        check(isinstance(answer, dict) and isinstance(answer.get('package_id'), str), '缺少盲审包编号')
        with store(folder) as db:
            db.execute('BEGIN IMMEDIATE')
            session = load(db, sid)
            package = db.execute('SELECT mapping, answer FROM packages WHERE session=? AND id=?',
                                 (sid, answer['package_id'])).fetchone()
            check(package, '答卷不属于本轮盲审，请核对实验组、版本和轮次')
            check(package['answer'] is None, '此包已交卷，原答已锁定')
            reviewer = validate(answer, json.loads(package['mapping']))
            try:
                db.execute('UPDATE packages SET reviewer=?, answer=? WHERE id=?',
                           (reviewer, json.dumps(answer, allow_nan=False), answer['package_id']))
            except sqlite3.IntegrityError as exc:
                raise InvalidReview('该评审代号在本轮已交卷') from exc
            return jsonify(summary(db, session))
