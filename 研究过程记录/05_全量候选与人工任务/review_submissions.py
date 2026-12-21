"""机械核查两名标注者提交，并生成不替人工裁决的分歧清单。"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

import human_tasks as ht

HERE = ht.HERE


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evidence_spans(evidence: Any, text: str) -> tuple[tuple[int, int], ...]:
    """把证据转换成字符区间。无效证据返回空元组，由上游验证报告问题。"""
    spans: list[tuple[int, int]] = []
    if not isinstance(evidence, list):
        return ()
    for entry in evidence:
        if not isinstance(entry, dict):
            continue
        quote = entry.get("quote")
        occurrence = entry.get("occurrence")
        if not isinstance(quote, str) or not quote or type(occurrence) is not int or occurrence < 1:
            continue
        start = -1
        for _ in range(occurrence):
            start = text.find(quote, start + 1)
            if start < 0:
                break
        if start >= 0:
            spans.append((start, start + len(quote)))
    return tuple(sorted(set(spans)))


def record_lookup(release: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r["presentation_id"]: r for r in release.get("records", [])}


def mapping_lookup(mapping: dict[str, Any], release: dict[str, Any]) -> dict[str, str]:
    if mapping.get("release_hash") != release.get("release_hash"):
        raise ValueError("协调映射与发布材料的release_hash不一致")
    result = mapping.get("presentation_to_record")
    if not isinstance(result, dict):
        raise ValueError("协调映射缺少presentation_to_record")
    expected = {r["presentation_id"] for r in release.get("records", [])}
    if set(result) != expected or len(set(result.values())) != len(result):
        raise ValueError("协调映射未完整覆盖或记录编号重复")
    return {str(k): str(v) for k, v in result.items()}


def validate_submission_file(submission_path: Path, release_path: Path) -> dict[str, Any]:
    release = read_json(release_path)
    submission = read_json(submission_path)
    errors = ht.validate_submission(submission, release)
    return {
        "path": str(submission_path),
        "sha256": sha256_file(submission_path),
        "annotator": submission.get("annotator") if isinstance(submission, dict) else None,
        "release_hash": submission.get("release_hash") if isinstance(submission, dict) else None,
        "errors": errors,
        "mechanically_valid": not errors,
    }


def item_signature(item: dict[str, Any], text: str) -> dict[str, Any]:
    return {
        "id": item.get("id"),
        "object": item.get("object"),
        "status": item.get("status"),
        "knowledge_id": item.get("knowledge_id"),
        "manifestation_id": item.get("manifestation_id"),
        "actual": item.get("actual"),
        "expected": item.get("expected"),
        "quantity": item.get("quantity"),
        "uncertainty": item.get("uncertainty"),
        "new_category": item.get("new_category"),
        "evidence_spans": [list(x) for x in evidence_spans(item.get("evidence"), text)],
        "evidence": item.get("evidence"),
    }


def state_signature(item: dict[str, Any], text: str) -> dict[str, Any]:
    return {
        "id": item.get("id"),
        "object": item.get("object"),
        "state": item.get("state"),
        "note": item.get("note"),
        "evidence_spans": [list(x) for x in evidence_spans(item.get("evidence"), text)],
        "evidence": item.get("evidence"),
    }


def deduction_signature(item: dict[str, Any], text: str) -> dict[str, Any]:
    return {
        "id": item.get("id"),
        "status": item.get("status"),
        "amount": item.get("amount"),
        "scope": item.get("scope"),
        "scope_known": item.get("scope_known"),
        "entry_ids": list(item.get("entry_ids", [])),
        "evidence_spans": [list(x) for x in evidence_spans(item.get("evidence"), text)],
        "evidence": item.get("evidence"),
    }


def exact_key(signature: dict[str, Any]) -> tuple[tuple[int, int], ...]:
    return tuple(tuple(x) for x in signature.get("evidence_spans", []))


def span_overlap(a: tuple[tuple[int, int], ...], b: tuple[tuple[int, int], ...]) -> int:
    total = 0
    for a_start, a_end in a:
        for b_start, b_end in b:
            total += max(0, min(a_end, b_end) - max(a_start, b_start))
    return total


def pair_entries(left: list[dict[str, Any]], right: list[dict[str, Any]], kind: str) -> dict[str, Any]:
    """先精确匹配证据，剩余项目只报告重叠候选，不强行配对。"""
    left_by_key: dict[tuple[tuple[int, int], ...], list[int]] = {}
    right_by_key: dict[tuple[tuple[int, int], ...], list[int]] = {}
    for i, item in enumerate(left):
        left_by_key.setdefault(exact_key(item), []).append(i)
    for i, item in enumerate(right):
        right_by_key.setdefault(exact_key(item), []).append(i)

    pairs: list[dict[str, Any]] = []
    used_left: set[int] = set()
    used_right: set[int] = set()
    for key in sorted(set(left_by_key) & set(right_by_key), key=repr):
        li = left_by_key[key]
        ri = right_by_key[key]
        if not key or len(li) != 1 or len(ri) != 1:
            continue
        l, r = li[0], ri[0]
        used_left.add(l)
        used_right.add(r)
        pairs.append({"kind": kind, "match": "exact_evidence", "left_index": l, "right_index": r, "evidence_spans": [list(x) for x in key]})

    unresolved: list[dict[str, Any]] = []
    for side, entries, used, other_entries, other_used in [
        ("left", left, used_left, right, used_right),
        ("right", right, used_right, left, used_left),
    ]:
        for i, item in enumerate(entries):
            if i in used:
                continue
            spans = exact_key(item)
            candidates = []
            for j, other in enumerate(other_entries):
                if j in other_used:
                    continue
                overlap = span_overlap(spans, exact_key(other))
                if overlap:
                    candidates.append({"index": j, "overlap_chars": overlap})
            unresolved.append({"kind": kind, "side": side, "index": i, "match": "overlap_candidate" if candidates else "unmatched", "candidates": candidates})

    return {"pairs": pairs, "unresolved": unresolved}


def differing_fields(left: dict[str, Any], right: dict[str, Any], fields: list[str]) -> list[str]:
    return [field for field in fields if left.get(field) != right.get(field)]


def compare_record(left: dict[str, Any], right: dict[str, Any], text: str, record_id: str) -> dict[str, Any]:
    left_items = [item_signature(x, text) for x in left.get("items", [])]
    right_items = [item_signature(x, text) for x in right.get("items", [])]
    left_states = [state_signature(x, text) for x in left.get("states", [])]
    right_states = [state_signature(x, text) for x in right.get("states", [])]
    left_deductions = [deduction_signature(x, text) for x in left.get("deductions", [])]
    right_deductions = [deduction_signature(x, text) for x in right.get("deductions", [])]
    item_pairs = pair_entries(left_items, right_items, "item")
    state_pairs = pair_entries(left_states, right_states, "state")
    deduction_pairs = pair_entries(left_deductions, right_deductions, "deduction")

    fields = ["object", "status", "knowledge_id", "manifestation_id", "actual", "expected", "quantity", "uncertainty", "new_category"]
    item_disagreements = []
    for pair in item_pairs["pairs"]:
        l = left_items[pair["left_index"]]
        r = right_items[pair["right_index"]]
        diff = differing_fields(l, r, fields)
        if diff:
            item_disagreements.append({"match": pair, "fields": diff, "left": l, "right": r})
    state_disagreements = []
    for pair in state_pairs["pairs"]:
        l = left_states[pair["left_index"]]
        r = right_states[pair["right_index"]]
        diff = differing_fields(l, r, ["object", "state", "note"])
        if diff:
            state_disagreements.append({"match": pair, "fields": diff, "left": l, "right": r})
    deduction_disagreements = []
    for pair in deduction_pairs["pairs"]:
        l = left_deductions[pair["left_index"]]
        r = right_deductions[pair["right_index"]]
        diff = differing_fields(l, r, ["status", "amount", "scope", "scope_known"])
        left_ref = set(l.get("entry_ids", []))
        right_ref = set(r.get("entry_ids", []))
        if left_ref != right_ref:
            diff.append("entry_ids")
        if diff:
            deduction_disagreements.append({"match": pair, "fields": sorted(set(diff)), "left": l, "right": r})

    return {
        "record_id": record_id,
        "record_status": {"left": {"complete": left.get("complete"), "no_entries_reason": left.get("no_entries_reason"), "unresolved": left.get("unresolved")}, "right": {"complete": right.get("complete"), "no_entries_reason": right.get("no_entries_reason"), "unresolved": right.get("unresolved")}},
        "counts": {"left": {"items": len(left_items), "states": len(left_states), "deductions": len(left_deductions)}, "right": {"items": len(right_items), "states": len(right_states), "deductions": len(right_deductions)}},
        "item_pairs": item_pairs["pairs"],
        "item_unresolved": item_pairs["unresolved"],
        "item_disagreements": item_disagreements,
        "state_pairs": state_pairs["pairs"],
        "state_unresolved": state_pairs["unresolved"],
        "state_disagreements": state_disagreements,
        "deduction_pairs": deduction_pairs["pairs"],
        "deduction_unresolved": deduction_pairs["unresolved"],
        "deduction_disagreements": deduction_disagreements,
    }


def compare(args: argparse.Namespace) -> dict[str, Any]:
    release_left = read_json(args.release_left)
    release_right = read_json(args.release_right)
    mapping_left = mapping_lookup(read_json(args.mapping_left), release_left)
    mapping_right = mapping_lookup(read_json(args.mapping_right), release_right)
    submission_left = read_json(args.submission_left)
    submission_right = read_json(args.submission_right)
    left_errors = ht.validate_submission(submission_left, release_left)
    right_errors = ht.validate_submission(submission_right, release_right)
    left_records = {r.get("presentation_id"): r for r in submission_left.get("records", [])} if isinstance(submission_left, dict) else {}
    right_records = {r.get("presentation_id"): r for r in submission_right.get("records", [])} if isinstance(submission_right, dict) else {}
    left_release_records = record_lookup(release_left)
    right_release_records = record_lookup(release_right)
    left_by_record = {mapping_left[pid]: rec for pid, rec in left_records.items() if pid in mapping_left}
    right_by_record = {mapping_right[pid]: rec for pid, rec in right_records.items() if pid in mapping_right}
    texts = {mapping_left[pid]: rec["text"] for pid, rec in left_release_records.items() if pid in mapping_left}
    record_ids = sorted(set(left_by_record) | set(right_by_record))
    records = []
    for rid in record_ids:
        if rid not in left_by_record or rid not in right_by_record:
            records.append({"record_id": rid, "status": "missing_submission_side", "left_present": rid in left_by_record, "right_present": rid in right_by_record})
            continue
        records.append(compare_record(left_by_record[rid], right_by_record[rid], texts[rid], rid))

    exact_item_pairs = sum(len(r.get("item_pairs", [])) for r in records)
    exact_state_pairs = sum(len(r.get("state_pairs", [])) for r in records)
    exact_deduction_pairs = sum(len(r.get("deduction_pairs", [])) for r in records)
    result = {
        "schema": "human-review-0.1",
        "inputs": {
            "release_left": {"path": str(args.release_left), "sha256": sha256_file(args.release_left), "release_hash": release_left.get("release_hash")},
            "release_right": {"path": str(args.release_right), "sha256": sha256_file(args.release_right), "release_hash": release_right.get("release_hash")},
            "submission_left": {"path": str(args.submission_left), "sha256": sha256_file(args.submission_left), "annotator": submission_left.get("annotator")},
            "submission_right": {"path": str(args.submission_right), "sha256": sha256_file(args.submission_right), "annotator": submission_right.get("annotator")},
        },
        "validation": {"left_errors": left_errors, "right_errors": right_errors, "both_mechanically_valid": not left_errors and not right_errors},
        "boundary": "只做版本、结构、证据和可机械对应的分歧整理，不决定哪位标注者正确，不将未匹配事项强行配对",
        "summary": {"records": len(record_ids), "exact_item_pairs": exact_item_pairs, "exact_state_pairs": exact_state_pairs, "exact_deduction_pairs": exact_deduction_pairs, "records_with_item_disagreements": sum(bool(r.get("item_disagreements")) for r in records), "records_with_unresolved_item_matching": sum(bool(r.get("item_unresolved")) for r in records)},
        "records": records,
    }
    return result


def write_dispute_csv(result: dict[str, Any], path: Path) -> None:
    rows = []
    for record in result.get("records", []):
        rid = record.get("record_id")
        for kind, key in [("item", "item_disagreements"), ("state", "state_disagreements"), ("deduction", "deduction_disagreements")]:
            for d in record.get(key, []):
                rows.append({"record_id": rid, "kind": kind, "fields": ",".join(d.get("fields", [])), "left": json.dumps(d.get("left"), ensure_ascii=False, separators=(",", ":")), "right": json.dumps(d.get("right"), ensure_ascii=False, separators=(",", ":")), "resolution": "待人工依据原文和手册裁决"})
        for unresolved_key in ["item_unresolved", "state_unresolved", "deduction_unresolved"]:
            for u in record.get(unresolved_key, []):
                rows.append({"record_id": rid, "kind": unresolved_key.removesuffix("_unresolved"), "fields": u.get("match"), "left": json.dumps(u, ensure_ascii=False, separators=(",", ":")), "right": "", "resolution": "待人工检查事项是否应配对"})
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["record_id", "kind", "fields", "left", "right", "resolution"])
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="人工双标提交的机械核查与分歧整理")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="只核查单份提交")
    check.add_argument("submission", type=Path)
    check.add_argument("--release", type=Path, required=True)
    compare_parser = sub.add_parser("compare", help="比较两份提交")
    for prefix in ["left", "right"]:
        compare_parser.add_argument(f"--release-{prefix}", type=Path, required=True)
        compare_parser.add_argument(f"--mapping-{prefix}", type=Path, required=True)
        compare_parser.add_argument(f"--submission-{prefix}", type=Path, required=True)
    compare_parser.add_argument("--output", type=Path, required=True)
    compare_parser.add_argument("--disputes-csv", type=Path)
    args = parser.parse_args()
    if args.command == "check":
        release = read_json(args.release)
        submission = read_json(args.submission)
        errors = ht.validate_submission(submission, release)
        print(json.dumps({"errors": errors, "mechanically_valid": not errors, "boundary": "只检查填写结构和证据匹配，不证明语义正确"}, ensure_ascii=False, indent=2))
        raise SystemExit(1 if errors else 0)
    result = compare(args)
    write_json(args.output, result)
    if args.disputes_csv:
        write_dispute_csv(result, args.disputes_csv)
    print(json.dumps({"output": str(args.output), "summary": result["summary"], "both_mechanically_valid": result["validation"]["both_mechanically_valid"]}, ensure_ascii=False, indent=2))
    raise SystemExit(1 if not result["validation"]["both_mechanically_valid"] else 0)


if __name__ == "__main__":
    main()
