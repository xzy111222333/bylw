"""Versioned workspace judgments and per-output deduction groups."""
from collections import Counter
import json
import math
import uuid

from functools import lru_cache

from local_pipelines import rule
from standard import VERSION, normalize_item, release


@lru_cache(maxsize=16384)
def _evidence_fields(module, text):
    prediction = rule({'text': text, 'module': module}, release()['categories'])
    prediction.pop('candidates')
    return prediction


def project_observation(raw, module, origin, comment):
    # Only the original three-model corpus has free-text labels and no issue attributes.
    evidence = raw['evidence']
    row = dict(raw, source_group=raw['group'], source_knowledge=raw['knowledge'],
               source_behavior=raw['behavior'], projection='evidence-rule')
    if evidence and evidence in comment:
        row.update(_evidence_fields(module, evidence))
    else:
        row.update(knowledge_id=None, group='', manifestation_id=None, issue_status='IS05')
    return normalize_item(row, module, origin)


def review_fields(data, module, evidence):
    standard = release()
    if data.get('taxonomy_version', VERSION) != VERSION:
        raise ValueError('分类版本已变更，请刷新。')
    reason = data.get('reason')
    reason = reason.strip() if isinstance(reason, str) else ''
    if not reason:
        raise ValueError('请填写判断依据；表现不明时请说明原因。')
    if any(data.get(k) is not None for k in ('deduction_group_id', 'deduction', 'deduction_amount', 'deduction_group')):
        raise ValueError('请在扣分组中单独设置扣分。')
    dimensions = standard['issue_dimensions']
    status = data.get('issue_status')
    manifestation = data.get('manifestation_id') or None
    precision = data.get('evidence_precision') or None
    for value, key, required in ((status, 'issue_status', True),
                                 (manifestation, 'observable_manifestation', False),
                                 (precision, 'evidence_precision', status == 'IS01')):
        if (value or required) and not any(value == x['id'] for x in dimensions[key]):
            raise ValueError('请选择有效的事项性质、表现和证据精度。')
    if status != 'IS01' and (manifestation or precision):
        raise ValueError('非明确问题请将表现和证据精度留空。')
    if precision in ('EP02', 'EP03') and manifestation:
        raise ValueError('整体不符或具体表现不明时请将表现留空。')
    categories = [c for c in standard['categories'] if c['module'] == module]
    kid = data.get('knowledge_id') or None
    category = next((c for c in categories if c['id'] == kid), None)
    group = data.get('group') or data.get('group_name') or (category['group'] if category else '')
    if kid and (not category or group != category['group']):
        raise ValueError('知识点与当前模块或领域不匹配。')
    if not isinstance(group, str) or (group and not any(c['group'] == group for c in categories)):
        raise ValueError('请选择当前模块的领域。')
    if data.get('knowledge') and (not category or data['knowledge'] != category['name']):
        raise ValueError('请从分类表选择知识点。')
    detail = data.get('optional_detail') or ''
    if detail and (not category or detail not in category['optional_details']):
        raise ValueError('细节不属于所选知识点。')
    fields = dict(knowledge_id=kid, group=group, optional_detail=detail,
                  issue_status=status, manifestation_id=manifestation, evidence_precision=precision,
                  evidence=evidence, reason=reason, taxonomy_version=VERSION,
                  scope=str(data.get('scope') or '').strip())
    result = normalize_item(fields, module, VERSION)
    if data.get('behavior') and data['behavior'] != result['behavior']:
        raise ValueError('请从分类表选择表现。')
    return result


def project_items(rec, decisions, snapshots):
    """Keep source data immutable; decisions belong to one run, not to a local item number."""
    module = rec['module']
    rec['deduction_groups'] = {}
    manuals = []
    for row in rec['manual_issues']:
        if row['text_version'] != rec['text_version'] or row['evidence'] not in rec['text']:
            continue
        raw = dict(row, group=row['group_name'])
        raw.update(json.loads(raw.pop('fields_json')))
        raw['source_version'] = row['version'] or 'workspace-v2'
        manuals.append(normalize_item(raw, module, raw['source_version']))
    rec['manual_issues'] = manuals
    for source, items in rec['models'].items():
        meta = rec['sources_meta'][source]
        output_id = meta.get('output_id', '')
        version = meta.get('taxonomy_version') or 'workspace-v2'
        projected = []
        members = {}
        for raw in items:
            origin = raw.get('source_version') or raw.get('taxonomy_version') or version
            if meta.get('projection') == 'evidence-rule':
                item = project_observation(raw, module, origin, rec['text'])
            else:
                item = normalize_item(raw, raw.get('module') or module, origin)
            item['decision'] = None
            decision = decisions.get((source, item['id']))
            if decision and matches_run(decision, meta, rec['text_version']):
                fields = json.loads(decision.get('fields_json', '{}'))
                if not fields:
                    fields = dict(knowledge=decision['knowledge'], group=decision['group_name'], behavior=decision['behavior'])
                fields.update(evidence=item['evidence'], source_version=decision['version'],
                              status=decision['status'], reason=decision['reason'],
                              operator_name=decision['operator_name'], created_at=decision['created_at'],
                              deduction_group=decision.get('deduction_group', ''))
                item['decision'] = normalize_item(fields, module, decision['version'])
            projected.append(item)
            gid = (item['decision'] or {}).get('deduction_group') or item.get('deduction_group_id') or item.get('deduction_group')
            if gid:
                members.setdefault(gid, []).append(item['id'])
        rec['models'][source] = projected
        snapshot = snapshots.get((source, output_id, rec['text_version']))
        if snapshot is None:
            original = {g['id']: g for g in meta['groups']}
            groups = [dict(id=gid, amount=original.get(gid, {}).get('amount'),
                           evidence=original.get(gid, {}).get('evidence', ''), item_ids=ids,
                           kind='shared' if len(ids) > 1 else 'single') for gid, ids in members.items()]
            for manual in manuals:
                if manual.get('deduction') not in (None, ''):
                    value = str(manual['deduction'])
                    groups.append(dict(id=manual['id'], item_ids=[manual['id']], kind='single',
                                       amount=float(value) if value.replace('.', '', 1).isdigit() else None,
                                       evidence=value))
        else:
            groups = json.loads(snapshot)
        rec['deduction_groups'][source] = groups


def matches_run(row, meta, text_version):
    if meta.get('is_stale') or row.get('text_version', 1) != text_version:
        return False
    output_id = meta.get('output_id', '')
    if row.get('fields_json', '{}') != '{}':
        return row['output_id'] == output_id
    # Old judgments have no run key. Only use an unambiguous original run.
    if output_id:
        return not row.get('legacy_demo') and not meta.get('rerun') and row['created_at'] >= meta['created_at']
    return not row.get('legacy_demo') or row['version'] == meta.get('taxonomy_version')


def checked_groups(data, rec, source):
    rows = data.get('groups')
    if not isinstance(rows, list):
        raise ValueError('请提交扣分组列表。')
    valid = {it['id'] for it in rec['models'][source] + rec['manual_issues']}
    groups = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('扣分组格式无效。')
        ids = row.get('item_ids')
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i in valid for i in ids):
            raise ValueError('请关联当前结果中的事项。')
        kind = 'single' if len(ids) == 1 else 'shared'
        if row.get('kind', kind) != kind:
            raise ValueError('单项组须选一项，共享组须选多项。')
        amount = row.get('amount')
        if amount is not None and (type(amount) not in (int, float) or amount < 0 or (isinstance(amount, float) and not math.isfinite(amount))):
            raise ValueError('扣分须为非负数，未提时留空。')
        evidence = str(row.get('evidence') or '').strip()
        if evidence and evidence not in rec['text']:
            raise ValueError('扣分证据须为连续原文。')
        gid = row.get('id') or 'DG-' + uuid.uuid4().hex[:12]
        if not isinstance(gid, str) or gid in seen:
            raise ValueError('扣分组编号无效或重复。')
        seen.add(gid)
        groups.append(dict(id=gid, amount=amount, kind=kind, evidence=evidence, item_ids=ids))
    if any(n > 1 for n in Counter(i for group in groups for i in group['item_ids']).values()):
        raise ValueError('同一事项不能重复关联扣分。')
    return groups


def save_groups(db, teacher, rec, source, groups, reason, now):
    db.execute('''INSERT INTO ws_deduction_revisions
        (teacher_id, record_id, source_key, output_id, text_version, version, prev_json, groups_json, reason, operator_name, created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
        (teacher['id'], rec['id'], source, rec['sources_meta'][source].get('output_id', ''), rec['text_version'],
         VERSION, json.dumps(rec['deduction_groups'][source], ensure_ascii=False), json.dumps(groups, ensure_ascii=False),
         reason, teacher['display_name'], now))


def audit(db, teacher, rec, source, item_id, status, previous, fields, now):
    db.execute('''INSERT INTO ws_item_decisions
        (teacher_id, version, record_id, source_key, output_id, text_version, item_id, status, knowledge, group_name,
         behavior, prev_json, fields_json, reason, operator_name, created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (teacher['id'], VERSION, rec['id'], source, rec['sources_meta'].get(source, {}).get('output_id', ''),
         rec['text_version'], item_id, status, fields['knowledge'], fields['group'], fields['behavior'],
         json.dumps(previous, ensure_ascii=False), json.dumps(fields, ensure_ascii=False), fields['reason'], teacher['display_name'], now))


def history(db, teacher_id, record_id):
    params = teacher_id, record_id
    events = [dict(row) for row in db.execute('''SELECT * FROM ws_item_decisions
              WHERE teacher_id=? AND record_id=? ORDER BY id DESC''', params)]
    for event in events:
        event['fields'] = json.loads(event['fields_json'])
        event['previous'] = json.loads(event['prev_json'])
    for row in db.execute('''SELECT * FROM ws_deduction_revisions WHERE teacher_id=? AND record_id=? ORDER BY id DESC''', params):
        events.append(dict(row, status='deductions', groups=json.loads(row['groups_json']), previous=json.loads(row['prev_json'])))
    events.sort(key=lambda event: event['created_at'], reverse=True)
    return events
