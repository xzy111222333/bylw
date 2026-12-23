"""Deterministic checks on the adopted output, independent of review progress."""
from collections import defaultdict


def attention(rec):
    if rec.get('analysis_status') in ('unanalyzed', 'failed', 'stale') or rec.get('is_empty'):
        return []
    source = rec.get('adopted_source')
    if not source:
        return []
    findings = []
    def add(code, label, ids):
        findings.append(dict(code=code, label=label, item_ids=list(ids)))
    items = rec['models'].get(source, [])
    active = {}
    signatures = defaultdict(list)
    for item in items:
        decision = item.get('decision') or {}
        if decision.get('status') == 'excluded':
            continue
        row = decision or item
        uid = item['id']
        active[uid] = row
        if decision.get('status') == 'confirmed':
            continue
        evidence = row.get('evidence') or item.get('evidence') or ''
        if not evidence or evidence not in rec['text']:
            add('evidence', '原文证据缺失或无法定位', [uid])
        # Reviewed unknowns remain visible in unassigned statistics. Missing
        # detail alone is not a question a teacher can answer from this text.
        if row.get('issue_status') == 'IS05' and source != 'llm-review':
            add('uncertain', '事项证据不足', [uid])
        elif row.get('issue_status') == 'IS01':
            if not row.get('knowledge_id') and source != 'llm-review':
                add('knowledge', '明确问题尚未定位知识点', [uid])
            if not row.get('evidence_precision'):
                add('precision', '缺少证据明确度', [uid])
        if item.get('review_question'):
            add('semantic_review', item['review_question'], [uid])
        if evidence:
            signatures[item.get('file_id'), item.get('start'), item.get('end'), row.get('scope') or '', evidence,
                       row.get('knowledge_id'), row.get('manifestation_id')].append(uid)
    for ids in signatures.values():
        if len(ids) > 1:
            add('duplicate', '同一证据存在重复事项', ids)
    active.update((i['id'], i) for i in rec.get('manual_issues', []))
    grouped = defaultdict(list)
    for group in rec.get('deduction_groups', {}).get(source, []):
        ids = group.get('item_ids', [])
        if any(uid not in active for uid in ids):
            add('deduction_member', '扣分组引用无效或已排除事项', ids)
        for uid in ids:
            grouped[uid].append(group['id'])
        evidence = group.get('evidence') or ''
        if group.get('amount') is not None and (not evidence or evidence not in rec['text']):
            add('deduction_evidence', '扣分金额缺少可定位原文', ids)
    for uid, groups in grouped.items():
        if len(groups) > 1:
            add('deduction_duplicate', '同一事项被多个扣分组引用', [uid])
    return findings
