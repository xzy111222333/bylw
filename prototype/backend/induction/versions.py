"""Validation shared by candidate handbook import and append-only editing."""
from flask import abort
from .runtime import FIELDS, ROUTES


def _require(value, message='手册结构不完整'):
    if not value:
        abort(400, message)


def _validate_cards(version, original):
    owners, parents = {}, {}
    for card in version['categories']:
        cid = card['id']
        _require(isinstance(cid, str) and cid and cid not in parents, '类别编号缺失或重复')
        _require(all(isinstance(card[k], str) and card[k].strip() for k in FIELDS), '类别名称、定义和边界不能为空')
        parents[cid] = card.get('parent_id') or ''
        _require(isinstance(card['members'], list))
        for uid in card['members']:
            _require(uid not in owners, '同一单元不能归入多个类别')
            owners[uid] = cid
    for cid in parents:
        seen = set()
        while cid:
            _require(cid in parents and cid not in seen, '层级包含孤立节点或循环')
            seen.add(cid)
            cid = parents[cid]
    source = {m['unit_id']:m for m in original}
    for member in version['memberships']:
        uid = member['unit_id']
        ref = source.pop(uid, None)
        _require(ref and all(ref[k] == member[k] for k in ('status','evidence')), '归属记录重复或证据改变')
        cid = owners.pop(uid, None)
        _require(cid == member['category_id'] and bool(cid) == (member['status'] == 'assigned'), '归属与类别成员不一致')
    _require(not owners and not source, '修订遗漏单元或增加了无来源单元')


def validate_revision(run, version):
    try:
        previous = ['v1', *(v['id'] for v in run['revisions'])]
        if version['id'] != f'v{len(previous)+1}' or version['base_version_id'] not in previous:
            abort(409, '版本已变化，请刷新后重新修订')
        _require(version['label'] and version['note'], '请填写修订记录')
        _validate_cards(version, run['memberships'])
    except (KeyError, AttributeError, TypeError):
        abort(400, '修订数据不完整')


def validate_import(data):
    try:
        snap, runs = data['snapshot'], data['runs']
        _require(isinstance(runs, list) and runs and isinstance(snap['units'], list))
        units = {u['id']:u for u in snap['units']}
        _require(len(units) == len(snap['units']), '单元编号重复')
        for u in units.values():
            text = snap['records'][u['record_id']]
            _require(0 <= u['start'] < u['end'] <= len(text) and text[u['start']:u['end']] == u['text'], '原文证据不匹配')
        seen = set()
        for run in runs:
            key = run['axis'], run['module'], run['route']
            _require(key not in seen and key[0] in ('knowledge','behavior') and key[2] in ROUTES, '路线范围无效或重复')
            seen.add(key)
            _require(run['state'] in ('succeeded','partial','failed','cancelled'))
            if run['state'] == 'succeeded':
                expected = {uid for uid,u in units.items() if u['status']=='candidate' and (key[1]=='all' or u['module']==key[1])}
                _require(expected and expected == {m['unit_id'] for m in run['memberships']}, '候选范围与归属表不一致')
            for m in run['memberships']:
                _require(m['evidence'] == units[m['unit_id']]['text'], '归属证据不一致')
            _validate_cards(run, run['memberships'])
            versions = run.pop('versions', [])
            revisions = run.pop('revisions', []) or versions[1:]
            run['revisions'] = []
            for version in revisions:
                validate_revision(run, version)
                run['revisions'].append(version)
            for k in ('method','error','calls','seconds'):
                _require(k in run)
        return snap, runs
    except (KeyError, AttributeError, TypeError, IndexError):
        abort(400, '请导入完整的候选分类手册 JSON')
