from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STD = ROOT / "研究过程记录/07_统一分类标准"
DATA = ROOT / "清洗后数据/02_非空评语_脱敏.csv"
TAXONOMY = STD / "分类标准草案.json"
CANDIDATES = STD / "evidence_candidates.json"
OUT_JSON = STD / "650条评语与分类证据盘点.json"
OUT_CSV = STD / "117项候选证据盘点.csv"


def main() -> None:
    raw = DATA.read_bytes()
    with DATA.open(encoding="utf-8-sig", newline="") as stream:
        records = list(csv.DictReader(stream))
    taxonomy = json.loads(TAXONOMY.read_text(encoding="utf-8"))
    evidence = json.loads(CANDIDATES.read_text(encoding="utf-8"))
    evidence_by_id = {item["id"]: item.get("examples", []) for item in evidence}

    normalized_counts = Counter(row["规范评语"].strip() for row in records)
    record_stats = {
        "record_count": len(records),
        "student_count": len({row["学生匿名编号"] for row in records}),
        "module_counts": dict(Counter(row["课程模块"] for row in records)),
        "batch_counts": dict(Counter(row["作业批次"] for row in records)),
        "exact_normalized_text_groups": len(normalized_counts),
        "repeated_text_groups": sum(n > 1 for n in normalized_counts.values()),
        "records_in_repeated_text_groups": sum(n for n in normalized_counts.values() if n > 1),
        "records_with_multiple_document_markers": sum(
            len(re.findall(r"(?i)\.(?:docx?|xlsx?|pptx?)\s*[:：]", row["脱敏原文"])) > 1
            for row in records
        ),
        "records_with_no_document_marker": sum(
            not re.search(r"(?i)\.(?:docx?|xlsx?|pptx?)\s*[:：]", row["脱敏原文"])
            for row in records
        ),
        "records_with_explicit_numeric_deduction": sum(
            bool(re.search(r"扣\s*\d+(?:\.\d+)?\s*分", row["脱敏原文"])) for row in records
        ),
        "records_with_explicit_no_deduction": sum(
            bool(re.search(r"不扣分|扣0分|零分", row["脱敏原文"])) for row in records
        ),
        "records_with_shared_total_deduction_language": sum(
            bool(re.search(r"合计[^。\n]*扣|共扣|一共扣", row["脱敏原文"]))
            for row in records
        ),
        "records_with_submission_status": sum(
            bool(re.search(r"未提交|没有提交|未交作业", row["脱敏原文"])) for row in records
        ),
        "input_sha256": hashlib.sha256(raw).hexdigest(),
    }

    row_by_id = {row["记录编号"]: row for row in records}
    audits = []
    all_examples = 0
    invalid_quotes = []
    for category in taxonomy["categories"]:
        examples = evidence_by_id.get(category["id"], [])
        records_seen = set()
        quote_set = set()
        unique_record_quote_pairs = set()
        offsets_valid = 0
        for item in examples:
            rid = item.get("record_id", "")
            quote = item.get("quote", "")
            records_seen.add(rid)
            quote_set.add(quote)
            unique_record_quote_pairs.add((rid, quote))
            all_examples += 1
            row = row_by_id.get(rid)
            start, end = item.get("start"), item.get("end")
            valid = bool(
                row
                and isinstance(start, int)
                and isinstance(end, int)
                and row["脱敏原文"][start:end] == quote
            )
            offsets_valid += int(valid)
            if not valid:
                invalid_quotes.append({"category_id": category["id"], "record_id": rid, "quote": quote})

        # Keyword matches are retrieval leads only. They can overcount composite and repeated comments.
        patterns = [p.strip() for p in category.get("evidence_query", "").split("|") if p.strip()]
        keyword_record_ids = {
            row["记录编号"]
            for row in records
            if row["课程模块"] == category["module"]
            and any(re.search(pattern, row["脱敏原文"], re.I) for pattern in patterns)
        }
        audits.append({
            "category_id": category["id"],
            "module": category["module"],
            "current_group": category.get("group", ""),
            "current_name": category["name"],
            "current_status": category.get("status", ""),
            "model_candidate_quote_count": len(examples),
            "candidate_distinct_record_count": len(records_seen),
            "candidate_distinct_quote_count": len(quote_set),
            "candidate_distinct_record_quote_count": len(unique_record_quote_pairs),
            "candidate_offset_valid_count": offsets_valid,
            "keyword_match_records_for_recheck_only": len(keyword_record_ids),
            "keyword_queries": "|".join(patterns),
            "evidence_is_human_verified": False,
        })

    report = {
        "status": "reproducible inventory; no human-confirmed error labels",
        "record_stats": record_stats,
        "category_count": len(audits),
        "candidate_quote_count": all_examples,
        "candidate_quote_offset_validation": {
            "valid": all_examples - len(invalid_quotes),
            "invalid": len(invalid_quotes),
            "meaning": "offset validation proves only that quoted text exists at the saved position; it does not prove semantic support or classification correctness",
        },
        "interpretation_limits": [
            "Keyword-match counts are retrieval leads, not confirmed issue counts.",
            "Candidate quotes can repeat the same template across records or students.",
            "The 650 records can contain multiple document blocks and multiple issues.",
            "No category frequency, human agreement, accuracy, or F1 is computed.",
        ],
        "categories": audits,
        "invalid_quote_examples": invalid_quotes,
    }
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(audits[0]))
        writer.writeheader()
        writer.writerows(audits)
    print(json.dumps({
        "records": len(records),
        "categories": len(audits),
        "candidate_quotes": all_examples,
        "offset_valid": all_examples - len(invalid_quotes),
        "offset_invalid": len(invalid_quotes),
        "outputs": [str(OUT_JSON.relative_to(ROOT)), str(OUT_CSV.relative_to(ROOT))],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
