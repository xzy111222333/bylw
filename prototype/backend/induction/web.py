"""Authenticated web adapter for the file runner. Never enqueue a browser-supplied snapshot."""
import csv
import json
import logging
import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from uuid import uuid4
from zipfile import BadZipFile, ZipFile
from xml.etree.ElementTree import ParseError

from flask import Blueprint, abort, g, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

from auth import require_teacher
from lab_remote import HOST, MODEL, get_key, send
from . import blind, study
from .protocol import options as intervention_options, POST
from .quality import assess
from .partition import partition, restrict
from .file import METHOD, process, scopes
from .handbook import export
from .ingest import load
from .prompts import registry as prompt_registry
from .runtime import ROUTES, configure_cache, read, write
from .versions import validate_import, validate_revision

_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix='induction')
_LOCK = Lock()
_ACTIVE = set()


def _now():
    return datetime.now(timezone.utc).isoformat()


def _integer(value, low, high, key):
    if type(value) is not int or not low <= value <= high:
        abort(400, f'{key} 需为 {low} 至 {high} 的整数')
    return value


def _config(body, axis):
    routes = body.get('routes')
    if not isinstance(routes, list) or not routes or any(r not in ROUTES for r in routes) or len(set(routes)) != len(routes):
        abort(400, '请选择有效且不重复的路线')
    try:
        settings, remote = intervention_options(body)
    except ValueError as error:
        abort(400, str(error))
    if remote and body.get('consent') is not True:
        abort(400, '请启用云端建类')
    params = body.get('params', {})
    if not isinstance(params, dict):
        abort(400, '参数格式不正确')
    config = dict(**settings, axis=axis, max_calls=None if remote else 0, local_cards=settings['post']=='native', predicate_view=True, repair_edits=True,
                  model=MODEL if remote else 'offline', input_bytes=120000, output_tokens=12000)
    for key, default, high in [('window', 48, 200), ('k', 8, 200), ('steps', 24, 100), ('batch', 15, 200), ('seed', 42, 2147483647)]:
        config[key] = _integer(params.get(key, default), int(key != 'seed'), high, key)
    for key, options in [('lexical_features', ('char', 'word')), ('prompt', ('optimized', 'basic', 'panorama')),
                         ('ablation', ('none', 'no_abstract', 'no_cluster', 'no_revision'))]:
        config[key] = params.get(key, options[0])
        if config[key] not in options:
            abort(400, f'{key} 参数不正确')
    if settings['preset'] != 'custom':
        config['ablation'] = 'none'
    config['features'] = config['lexical_features']
    return config


def _snapshot(source):
    module = request.form.get('module', 'all')
    axis = request.form.get('axis', 'both')
    if module not in ('all', 'Word', 'Excel', 'PPT') or axis not in ('both', 'knowledge', 'behavior'):
        abort(400, '未知模块或维度')
    split = request.form.get('split', 'all')
    if split not in ('all', 'fixed'):
        abort(400, '未知分区')
    manifest, holdout = None, []
    try:
        limit = _integer(int(request.form.get('limit') or 0), 0, 20000, '抽样上限')
        upload = request.files.get('file')
        if upload is None:
            snap = load(source)
        else:
            suffix = Path(upload.filename or '').suffix.lower()
            if suffix not in ('.xlsx', '.csv'):
                abort(400, '仅支持 CSV 或 XLSX')
            with TemporaryDirectory() as tmp:
                path = Path(tmp) / ('input' + suffix)
                upload.save(path)
                if suffix == '.xlsx':
                    with ZipFile(path) as archive:
                        if sum(item.file_size for item in archive.infolist()) > 100_000_000:
                            abort(413, '工作簿解压后过大')
                sheet = request.form.get('sheet', '').strip()
                snap = load(path, sheets=[sheet] if sheet else None, column=request.form.get('column') or None,
                            module=None if module == 'all' else module)
    except (ValueError, csv.Error, BadZipFile, KeyError, ParseError, OSError) as exc:
        abort(400, f'无法读取评语：{exc}')
    if split == 'fixed':
        if limit:
            abort(400, '固定分区不支持截取前 N 项')
        try:
            manifest, holdout = partition(snap, module)
        except ValueError as exc:
            abort(400, str(exc))
    elif module != 'all':
        restrict(snap, [u for u in snap['units'] if u['module'] == module])
    candidates = [u for u in snap['units'] if u['status'] == 'candidate']
    if limit and len(candidates) > limit:
        for unit in candidates[limit:]:
            unit.update(status='review', reason='超出本次样本范围，未外发')
        snap['warnings'].append(f'仅使用前 {limit} 个候选问题')
        snap['counts']['unsampled'] = len(candidates)-limit
    for status, key in [('candidate', 'candidates'), ('review', 'review'), ('excluded', 'excluded')]:
        snap['counts'][key] = sum(u['status'] == status for u in snap['units'])
    info = dict(axis=axis, module=module, limit=limit, split=split, source='upload' if upload is not None else 'library',
                partition_id=manifest['fingerprint'] if manifest else None)
    return snap, info, manifest, holdout


def _summary(run, i):
    details = run.get('research', {})
    compact = {k:v for k,v in details.items() if k!='changes'}
    if details:
        compact['metrics'] = {k:v for k,v in details['metrics'].items() if k!='domains'}
    return dict(run_id=f'r{i}', categoryCount=len(run['categories']), totalUnits=len(run['memberships']),
                research=compact or None,
                assignedUnits=sum(m['status'] == 'assigned' for m in run['memberships']),
                **{k: run[k] for k in ('route','axis','module','method','state','error','calls','seconds')})


def _execute(folder, meta, snapshot, key):
    def progress(i, result):
        if result['state'] == 'running':
            meta['runs'][i].update(result)
        else:
            meta['runs'][i] = _summary(result, i)
        meta['status'] = 'running'
        write(folder/'index.json', meta)
    try:
        configure_cache(folder.parent/'response-cache.db')
        provider = (lambda body: send(body, key)) if key else None
        _, runs = process(folder, snapshot, meta['config'], provider, progress)
        states = {r['state'] for r in runs}
        meta['status'] = next(iter(states)) if len(states) == 1 else 'partial'
    except Exception as exc:
        logging.exception('Induction job failed: %s', folder.name)
        meta.update(status='failed', error=f'实验未完成：{exc}')
        for run in meta['runs']:
            if run['state'] in ('queued','running'):
                run.update(state='failed', error=meta['error'])
    finally:
        with _LOCK:
            _ACTIVE.discard(folder)
            write(folder/'index.json', meta)


def _index(folder):
    meta = read(folder/'index.json')
    if meta['status'] in ('running','queued') and folder not in _ACTIVE:
        meta.update(status='failed', error='服务中断，未自动重发请求')
        for run in meta['runs']:
            if run['state'] in ('queued','running'):
                run.update(state='failed', error=meta['error'])
    return meta


def induction_api(db_session, storage, source):
    bp = Blueprint('induction', __name__, url_prefix='/api/induction')

    @bp.before_request
    def authenticate():
        if request.method != 'OPTIONS':
            return identify()

    @require_teacher(db_session)
    def identify():
        if (request.content_length or 0) > 64*1024*1024:
            abort(413, '文件或请求超过 64 MB')
        g.induction = storage().resolve() / g.teacher['id']
        g.induction.mkdir(exist_ok=True, parents=True)

    @bp.errorhandler(HTTPException)
    def error(exc):
        return jsonify(error=exc.description), exc.code

    def locate(gid):
        if not isinstance(gid, str) or not re.fullmatch('[0-9a-f]{32}', gid):
            abort(404, '实验不存在')
        folder = g.induction/gid
        if not (folder/'index.json').is_file():
            abort(404, '实验不存在')
        return folder

    def owned(gid):
        folder = locate(gid)
        meta = _index(folder)
        if not (folder/'候选分类手册.json').exists() or meta['status'] in ('queued', 'running'):
            abort(409, meta.get('error', '手册尚未生成'))
        data = read(folder/'候选分类手册.json')
        for i, run in enumerate(data['runs']):
            run['run_id'] = f'r{i}'
            revisions = folder / f'revisions-{i}.json'
            run['revisions'] = read(revisions) if revisions.exists() else []
            if run['state'] == 'succeeded':
                if 'quality' not in run:
                    run['quality'] = assess(run, data['snapshot'])
                for rev in run['revisions']:
                    if 'quality' not in rev:
                        rev['quality'] = assess({**run, **rev}, data['snapshot'])
        if meta.get('partition_id'):
            data['snapshot']['partition'] = read(folder/'partition.json')
        return folder, {**meta, 'group_id':gid, 'snapshot':data['snapshot'], 'runs':data['runs']}

    blind.register(bp, owned)
    from .alignment_web import register
    register(bp, owned)

    @bp.get('/model')
    def model():
        return jsonify(model=MODEL, remote_ready=bool(get_key()))

    @bp.get('/prompts')
    def prompts():
        return jsonify(prompts=prompt_registry())

    @bp.get('/groups/<gid>/calls')
    def calls(gid):
        folder = locate(gid)
        route = request.args.get('route')
        if not route:
            abort(400, '缺少路线')
        db_path = folder/'calls.db'
        if not db_path.exists():
            return jsonify(calls=[])
        with sqlite3.connect(db_path) as db:
            rows = db.execute('SELECT stage,state,seconds,request,raw FROM calls WHERE route=? ORDER BY rowid', (route,)).fetchall()
        items = []
        for stage, state, seconds, raw_request, raw_response in rows:
            request_body = {}
            try:
                request_body = json.loads(raw_request or '{}')
            except (TypeError, ValueError):
                pass
            content = ''
            try:
                input_items = request_body.get('input') or []
                content = input_items[0].get('content', '') if input_items else ''
            except (AttributeError, IndexError):
                content = ''
            usage = None
            try:
                usage = json.loads(raw_response or '{}').get('usage')
            except (TypeError, ValueError):
                pass
            items.append(dict(stage=stage, state=state, seconds=seconds, prompt=content, usage=usage))
        return jsonify(calls=items)

    @bp.post('/preview')
    def preview():
        snap, info, manifest, holdout = _snapshot(source())
        token = uuid4().hex
        for path in g.induction.glob('preview-*.json'):
            if path.exists() and time.time() - path.stat().st_mtime > 3600:
                path.unlink(missing_ok=True)
        write(g.induction/f'preview-{token}.json', dict(snapshot=snap, info=info, partition=manifest, holdout=holdout))
        report = {k:manifest[k] for k in ('fingerprint','strata','build','holdout','duplicates','overlap')} if manifest else None
        return jsonify(preview_id=token, counts=snap['counts'], warnings=snap['warnings'], partition=report,
                       units=[u for u in snap['units'] if u['status']=='candidate'][:100],
                       scopes=[dict(axis=a,module=m,count=len(u)) for a,m,u in scopes(snap, info['axis'])],
                       model=MODEL, host=HOST, remote_ready=bool(get_key()))

    @bp.post('/groups')
    def create():
        data = request.get_json()
        if not isinstance(data, dict) or not re.fullmatch('[0-9a-f]{32}', str(data.get('preview_id'))):
            abort(400, '请先预检')
        path = g.induction/f"preview-{data['preview_id']}.json"
        with _LOCK:
            if not path.is_file() or time.time()-path.stat().st_mtime > 3600:
                abort(409, '预检已使用或过期，请重新预检')
            preview = read(path)
            snap, info = preview['snapshot'], preview['info']
            config = _config(data, info['axis'])
            key = get_key() if config['model'] != 'offline' else None
            if config['model'] != 'offline' and not key:
                abort(409, '研究模型未配置')
            repeats = _integer(data.get('repeats', 1), 1, 5, '重复次数')
            ablations = config['preset'] == 'ablation' or data.get('compare_ablations', False)
            if type(ablations) is not bool or (ablations and ('D1' not in config['routes'] or config['ablation'] != 'none')):
                abort(400, '消融对照须选 D1 完整流程')
            sizes = [(a,m,len(u)) for a,m,u in scopes(snap, config['axis'])]
            if not sizes:
                abort(400, '当前范围没有候选问题')
            series = uuid4().hex
            name = str(data.get('name') or '建类实验')[:100]
            jobs = []
            for repeat, trial in study.trials(config, repeats, ablations):
                trial['local_cards'] = trial['post'] == 'native'
                if trial.get('reuse'):
                    trial['reuse_id'] = base_id
                if trial['post']=='native' and not (trial['p1'] or trial['p2']) and all(r[0] in 'AB' for r in trial['routes']):
                    trial.update(model='offline', max_calls=0)
                runs = []
                for axis, module, size in sizes:
                    for route in trial['routes']:
                        runs.append(dict(run_id=f'r{len(runs)}', route=route, axis=axis, module=module, method=METHOD[route],
                                         state='queued', error='', calls=0, seconds=0, totalUnits=size))
                gid = uuid4().hex
                if not trial.get('reuse'):
                    base_id = gid
                folder = g.induction/gid
                folder.mkdir()
                label = name + (f' · 第 {repeat} 次' if repeats > 1 else '')
                if trial.get('variant'):
                    label += ' · ' + trial['variant']
                if 'D1' in trial['routes']:
                    label += ' · ' + dict(none='D1 完整', no_abstract='去抽象', no_cluster='去聚类', no_revision='去修订')[trial['ablation']]
                meta = dict(id=gid, name=label, created_at=_now(), status='queued', series=series, repeat=repeat,
                            repeats=repeats, compare_ablations=ablations, counts=snap['counts'], config=trial, runs=runs, **info)
                if info.get('partition_id'):
                    write(folder/'partition.json', preview['partition'])
                    write(folder/'holdout.json', preview['holdout'])
                write(folder/'index.json', meta)
                jobs.append((folder, meta))
            path.unlink()
            for folder, meta in jobs:
                _ACTIVE.add(folder)
                _POOL.submit(_execute, folder, meta, snap, key)
        return jsonify(id=jobs[0][1]['id'], ids=[m['id'] for _,m in jobs]), 202

    @bp.post('/groups/<gid>/derive')
    def derive(gid):
        body = request.get_json()
        if not isinstance(body, dict) or body.get('post') not in ('name','manual','revise'):
            abort(400, '请选择派生方式')
        original, group = owned(gid)
        run = next((r for r in group['runs'] if r['run_id']==body.get('run_id')), None)
        if not run or run['state']!='succeeded':
            abort(409, '请选择已完成的手册')
        number = _integer(body.get('version'), 0, len(run['revisions']), '父版本')
        edition = run['revisions'][number-1] if number else run
        if not edition['categories'] or any(not c['members'] for c in edition['categories']):
            abort(409, '包含空目录节点，请选用有原文成员的版本')
        route, axis, module = run['route'], run['axis'], run['module']
        config = _config(dict(routes=[route], consent=body.get('consent'), sampling=body.get('sampling','diverse')),axis)
        if body.get('consent') is not True:
            abort(400, '请启用云端建类')
        key = get_key()
        if not key:
            abort(409, '研究模型未配置')
        config.update(post=body['post'], model=MODEL, local_cards=False, max_calls=None,
                      duplicates='raw', parent=dict(group_id=gid,run_id=run['run_id'],version=number),
                      variant=POST[body['post']])
        snap = group['snapshot']
        snap.pop('partition',None)
        if module!='all':
            restrict(snap, [u for u in snap['units'] if u['module']==module])
            for status, field in [('candidate','candidates'),('review','review'),('excluded','excluded')]:
                snap['counts'][field] = sum(u['status']==status for u in snap['units'])
        child_id = uuid4().hex
        folder = g.induction/child_id
        folder.mkdir()
        write(folder/'source.json', dict(categories=edition['categories'], memberships=edition['memberships'],
                                         research=run.get('research')))
        if group.get('partition_id'):
            for filename in ('partition.json','holdout.json'):
                write(folder/filename, read(original/filename))
        queued = dict(run_id='r0',route=route,axis=axis,module=module,method=POST[body['post']],
                      state='queued',error='',calls=0,seconds=0,totalUnits=len(edition['memberships']))
        meta = dict(id=child_id, name=group['name'][:80]+' · V'+str(number+1)+' '+POST[body['post']],
                    created_at=_now(), status='queued', source='derived', series=child_id, repeats=1, repeat=1,
                    axis=axis,module=module,counts=snap['counts'],config=config,runs=[queued],
                    partition_id=group.get('partition_id'),split=group.get('split','all'))
        with _LOCK:
            write(folder/'index.json', meta)
            _ACTIVE.add(folder)
            _POOL.submit(_execute, folder, meta, snap, key)
        return jsonify(id=child_id, ids=[child_id]), 202

    @bp.get('/groups')
    def history():
        with _LOCK:
            items = [_index(p.parent) for p in g.induction.glob('*/index.json')]
        return jsonify(items=sorted(items, key=lambda i:i['created_at'], reverse=True))

    @bp.get('/groups/<gid>')
    def detail(gid):
        return jsonify(owned(gid)[1])

    @bp.get('/groups/<gid>/study')
    def comparisons(gid):
        folder = locate(gid)
        meta = _index(folder)
        if not meta.get('config') or meta['status'] in ('queued', 'running') or meta.get('error'):
            abort(409, '请选择已结束的本机实验')
        with _LOCK:
            indexes = [_index(p.parent) for p in g.induction.glob('*/index.json')]
        return jsonify(study.compare(folder, meta, request.args.get('axis'), request.args.get('module'), indexes))

    @bp.post('/groups/<gid>/cancel')
    def cancel(gid):
        folder = locate(gid)
        if folder in _ACTIVE:
            (folder/'cancel').touch()
        return jsonify(id=gid)

    @bp.get('/groups/<gid>/excel')
    def excel(gid):
        path = locate(gid)/'候选分类手册.xlsx'
        if not path.exists():
            abort(409, '尚未导出手册')
        return send_file(path, as_attachment=True)

    @bp.get('/groups/<gid>/native/<rid>')
    def native(gid, rid):
        folder = locate(gid)
        meta = _index(folder)
        for i, r in enumerate(meta['runs']):
            if r['run_id'] == rid and meta.get('config'):
                scope = i // len(meta['config']['routes'])
                artifact = request.args.get('artifact','native')
                if artifact not in ('native','intervention','usage'):
                    abort(400, '未知记录类型')
                path = folder/r['route']/f"{scope}-{r['axis']}"/(artifact+'.json')
                if path.exists():
                    return send_file(path, mimetype='application/json')
        abort(404, '没有原始发现文件')

    @bp.post('/import')
    def import_group():
        payload = request.get_json()
        snap, runs = validate_import(payload)
        snap.pop('partition', None)
        snap.pop('holdout', None)
        for run in runs:
            run.pop('research', None)
            run.pop('quality', None)
            if run['state']=='succeeded':
                run['quality'] = assess(run, snap)
            for rev in run['revisions']:
                rev['quality'] = assess({**run, **rev}, snap)
        gid = uuid4().hex
        folder = g.induction/gid
        try:
            export(folder, snap, runs)
        except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
            abort(400, f'手册字段无效：{exc}')
        meta = dict(id=gid, name=str(payload.get('name') or '导入手册')[:100], source='local-import',
                    status='imported', created_at=_now(), counts=snap['counts'],
                    runs=[_summary(r, i) for i,r in enumerate(runs)])
        for i, run in enumerate(runs):
            if run['revisions']:
                write(folder/f'revisions-{i}.json', run['revisions'])
        write(folder/'index.json', meta)
        return jsonify(id=gid), 201

    @bp.post('/groups/<gid>/revisions/<rid>')
    def revise(gid, rid):
        data = request.get_json()
        with _LOCK:
            folder, group = owned(gid)
            run = next((r for r in group['runs'] if r['run_id'] == rid), None)
            if not run or run['state'] != 'succeeded':
                abort(409, '仅可修订已完成手册')
            validate_revision(run, data)
            data['created_at'] = _now()
            data['quality'] = assess({**run, **data}, group['snapshot'])
            write(folder/f'revisions-{rid[1:]}.json', [*run['revisions'], data])
        return jsonify(version=data), 201

    return bp
