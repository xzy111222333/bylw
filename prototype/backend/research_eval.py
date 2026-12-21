from __future__ import annotations

from typing import Any

SCHEMA_VERSION = '1.0'
BOUNDARY_IOU_THRESHOLD = 0.5


def validate_output(comment_id: str, source_text: str, output: dict[str, Any], allowed_category_ids: set[str]) -> dict[str, Any]:
    """Validate a common method-output structure and exact source offsets."""
    issues: list[dict[str, Any]] = []
    if output.get('schema_version') != SCHEMA_VERSION:
        issues.append({'index': -1, 'code': 'schema_version', 'message': f'必须使用schema_version={SCHEMA_VERSION}。'})
    if output.get('comment_id') != comment_id:
        issues.append({'index': -1, 'code': 'comment_id', 'message': '结果中的评语编号与输入不一致。'})
    raw_items = output.get('items')
    if not isinstance(raw_items, list):
        issues.append({'index': -1, 'code': 'items_type', 'message': 'items必须是数组。'})
        return {'valid': False, 'items': [], 'issues': issues}

    valid_items: list[dict[str, Any]] = []
    seen: set[tuple[int, int, str | None, str | None]] = set()
    for index, item in enumerate(raw_items):
        if not isinstance(item, dict):
            issues.append({'index': index, 'code': 'item_type', 'message': '事项必须是对象。'})
            continue
        start, end = item.get('start'), item.get('end')
        evidence = item.get('evidence')
        if (not isinstance(start, int) or isinstance(start, bool)
                or not isinstance(end, int) or isinstance(end, bool)
                or start < 0 or end <= start or end > len(source_text)):
            issues.append({'index': index, 'code': 'span_bounds', 'message': '事项区间超出原文或区间无效。'})
            continue
        if not isinstance(evidence, str) or source_text[start:end] != evidence:
            issues.append({'index': index, 'code': 'span_evidence_mismatch', 'message': '证据文本必须与原文区间逐字一致。'})
            continue
        knowledge_id = item.get('knowledge_id')
        if knowledge_id is not None and knowledge_id not in allowed_category_ids:
            issues.append({'index': index, 'code': 'unknown_knowledge_id', 'message': '知识点编号不在导入的分类标准中。'})
            continue
        manifestation_id = item.get('manifestation_id')
        key = (start, end, knowledge_id, manifestation_id)
        if key in seen:
            issues.append({'index': index, 'code': 'duplicate_item', 'message': '存在完全重复的事项。'})
            continue
        seen.add(key)
        valid_items.append({
            'start': start,
            'end': end,
            'evidence': evidence,
            'knowledge_id': knowledge_id,
            'manifestation_id': manifestation_id,
            'deduction_group_id': item.get('deduction_group_id'),
            'attributes': item.get('attributes', {}),
        })
    return {'valid': not issues, 'items': valid_items, 'issues': issues}


def _iou(left: dict[str, Any], right: dict[str, Any]) -> float:
    intersection = max(0, min(left['end'], right['end']) - max(left['start'], right['start']))
    union = max(left['end'], right['end']) - min(left['start'], right['start'])
    return intersection / union if union else 0.0


def _maximum_boundary_pairs(reference: list[dict[str, Any]], predicted: list[dict[str, Any]], threshold: float) -> list[tuple[int, int, float]]:
    """Maximum-cardinality one-to-one interval matching with deterministic tie order."""
    adjacency: dict[int, list[tuple[int, float]]] = {}
    for pred_i, pred in enumerate(predicted):
        edges = [(ref_i, _iou(pred, ref)) for ref_i, ref in enumerate(reference)]
        adjacency[pred_i] = sorted(((ri, score) for ri, score in edges if score >= threshold), key=lambda pair: (-pair[1], pair[0]))
    matched_ref: dict[int, int] = {}

    def augment(pred_i: int, seen_refs: set[int]) -> bool:
        for ref_i, _score in adjacency[pred_i]:
            if ref_i in seen_refs:
                continue
            seen_refs.add(ref_i)
            if ref_i not in matched_ref or augment(matched_ref[ref_i], seen_refs):
                matched_ref[ref_i] = pred_i
                return True
        return False

    for pred_i in range(len(predicted)):
        augment(pred_i, set())
    return [(ri, pi, _iou(reference[ri], predicted[pi])) for ri, pi in sorted(matched_ref.items())]


def _collect_label_values(reference: list[dict[str, Any]], predicted: list[dict[str, Any]], pairs: list[tuple[int, int, float]], field: str) -> dict[str, list[str]]:
    values = {'gold': [], 'guess': [], 'matched_gold': [], 'matched_guess': []}
    matched_ref = {ri for ri, _pi, _score in pairs}
    matched_pred = {pi for _ri, pi, _score in pairs}
    for ri, pi, _score in pairs:
        ref_value, pred_value = reference[ri].get(field), predicted[pi].get(field)
        if ref_value is None:
            continue
        gold_value = str(ref_value)
        pred_label = str(pred_value) if pred_value is not None else '__MISSING__'
        values['gold'].append(gold_value)
        values['guess'].append(pred_label)
        values['matched_gold'].append(gold_value)
        values['matched_guess'].append(pred_label)
    for ri, item in enumerate(reference):
        if ri not in matched_ref and item.get(field) is not None:
            values['gold'].append(str(item[field]))
            values['guess'].append('__MISSED_ITEM__')
    for pi, item in enumerate(predicted):
        if pi not in matched_pred and item.get(field) is not None:
            values['gold'].append('__SPURIOUS_ITEM__')
            values['guess'].append(str(item[field]))
    return values


def _summarize_label_values(values: dict[str, list[str]]) -> dict[str, Any]:
    gold, guess = values['gold'], values['guess']
    labels = sorted({label for label in gold + guess if not label.startswith('__')})
    per_class: dict[str, dict[str, float | int]] = {}
    for label in labels:
        tp = sum(g == label and p == label for g, p in zip(gold, guess))
        fp = sum(g != label and p == label for g, p in zip(gold, guess))
        fn = sum(g == label and p != label for g, p in zip(gold, guess))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[label] = {'support': sum(g == label for g in gold), 'precision': precision, 'recall': recall, 'f1': f1}
    confusion_labels = sorted(set(gold + guess))
    confusion = {label: {other: 0 for other in confusion_labels} for label in confusion_labels}
    for g, p in zip(gold, guess):
        confusion[g][p] += 1
    matched_gold, matched_guess = values['matched_gold'], values['matched_guess']
    correct = sum(g == p for g, p in zip(matched_gold, matched_guess))
    return {
        'evaluated_items': len(gold),
        'matched_with_reference_label': len(matched_gold),
        'correct_on_boundary_matched': correct,
        'accuracy_on_boundary_matched': correct / len(matched_gold) if matched_gold else None,
        'macro_f1_end_to_end': sum(row['f1'] for row in per_class.values()) / len(per_class) if per_class else None,
        'per_class': per_class,
        'confusion_matrix': confusion,
    }


def _empty_values() -> dict[str, list[str]]:
    return {'gold': [], 'guess': [], 'matched_gold': [], 'matched_guess': []}


def evaluate_comment(reference_items: list[dict[str, Any]], predicted_items: list[dict[str, Any]], *, threshold: float = BOUNDARY_IOU_THRESHOLD) -> dict[str, Any]:
    """Evaluate one comment. Reference items must be human-adjudicated."""
    if not 0 < threshold <= 1:
        raise ValueError('边界IoU阈值必须在(0, 1]范围内。')
    pairs = _maximum_boundary_pairs(reference_items, predicted_items, threshold)
    tp, fp, fn = len(pairs), len(predicted_items) - len(pairs), len(reference_items) - len(pairs)
    precision = tp / (tp + fp) if tp + fp else (1.0 if not fn else 0.0)
    recall = tp / (tp + fn) if tp + fn else (1.0 if not fp else 0.0)
    exact = sum(reference_items[ri]['start'] == predicted_items[pi]['start'] and reference_items[ri]['end'] == predicted_items[pi]['end'] for ri, pi, _ in pairs)
    labels = {field: _summarize_label_values(_collect_label_values(reference_items, predicted_items, pairs, field)) for field in ('knowledge_id', 'manifestation_id')}
    comparable = agreements = 0
    for ri, pi, _score in pairs:
        reference_group = reference_items[ri].get('deduction_group_id')
        predicted_group = predicted_items[pi].get('deduction_group_id')
        if reference_group is not None or predicted_group is not None:
            comparable += 1
            agreements += int(reference_group == predicted_group)
    return {
        'boundary_iou_threshold': threshold,
        'issue_detection': {'tp': tp, 'fp': fp, 'fn': fn, 'precision': precision, 'recall': recall, 'f1': 2 * precision * recall / (precision + recall) if precision + recall else 0.0},
        'boundary': {'matched_items': tp, 'exact_span_matches': exact, 'exact_span_rate_on_matched': exact / tp if tp else None},
        'labels': labels,
        'deduction_linkage': {'comparable': comparable, 'agreements': agreements, 'agreement_rate': agreements / comparable if comparable else None},
        'matched_pairs': [{'reference_index': ri, 'prediction_index': pi, 'boundary_iou': score} for ri, pi, score in pairs],
    }


def evaluate_dataset(reference_by_comment: dict[str, list[dict[str, Any]]], prediction_by_comment: dict[str, list[dict[str, Any]]], *, threshold: float = BOUNDARY_IOU_THRESHOLD) -> dict[str, Any]:
    comment_ids = sorted(set(reference_by_comment) | set(prediction_by_comment))
    per_comment: dict[str, Any] = {}
    aggregate_label_values = {field: _empty_values() for field in ('knowledge_id', 'manifestation_id')}
    for comment_id in comment_ids:
        refs = reference_by_comment.get(comment_id, [])
        preds = prediction_by_comment.get(comment_id, [])
        pairs = _maximum_boundary_pairs(refs, preds, threshold)
        per_comment[comment_id] = evaluate_comment(refs, preds, threshold=threshold)
        for field in aggregate_label_values:
            values = _collect_label_values(refs, preds, pairs, field)
            for key in aggregate_label_values[field]:
                aggregate_label_values[field][key].extend(values[key])
    tp = sum(item['issue_detection']['tp'] for item in per_comment.values())
    fp = sum(item['issue_detection']['fp'] for item in per_comment.values())
    fn = sum(item['issue_detection']['fn'] for item in per_comment.values())
    precision = tp / (tp + fp) if tp + fp else (1.0 if not fn else 0.0)
    recall = tp / (tp + fn) if tp + fn else (1.0 if not fp else 0.0)
    return {
        'protocol_version': '1.0-draft',
        'boundary_iou_threshold': threshold,
        'comment_count': len(comment_ids),
        'issue_detection': {'tp': tp, 'fp': fp, 'fn': fn, 'precision': precision, 'recall': recall, 'micro_f1': 2 * precision * recall / (precision + recall) if precision + recall else 0.0},
        'labels': {field: _summarize_label_values(values) for field, values in aggregate_label_values.items()},
        'per_comment': per_comment,
        'status': 'technical-validation-only' if not reference_by_comment else 'requires-protocol-freeze-and-human-reference-audit',
    }

