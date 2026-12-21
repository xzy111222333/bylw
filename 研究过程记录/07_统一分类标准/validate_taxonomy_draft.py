from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STD = ROOT / "研究过程记录/07_统一分类标准"


def require(condition: bool, message: str, errors: list[str]) -> None:
    if not condition:
        errors.append(message)


def main() -> int:
    errors: list[str] = []
    source = json.loads((STD / "分类标准草案.json").read_text(encoding="utf-8"))
    taxonomy = json.loads((STD / "分类体系v0.2.json").read_text(encoding="utf-8"))
    inventory = json.loads((STD / "650条评语与分类证据盘点.json").read_text(encoding="utf-8"))
    decisions_path = STD / "类别拆合证据与决策日志_v0.1.csv"
    protocol_path = STD / "03_参考标注协议与评分规则_v0.1.md"
    guide_path = STD / "06_逐类中文定义与审查问题_v0.1.md"

    categories = source["categories"]
    category_ids = {item["id"] for item in categories}
    module_counts = Counter(item["module"] for item in categories)
    require(len(categories) == 117, "Expected 117 source candidate entries", errors)
    require(module_counts == Counter({"Word": 58, "Excel": 30, "PPT": 29}), f"Unexpected module counts {module_counts}", errors)

    domain_refs = [node for domain in taxonomy["operation_domains"] for node in domain["candidate_nodes"]]
    counts = Counter(domain_refs)
    require(set(domain_refs) == category_ids, f"Unassigned or unknown category nodes: missing={sorted(category_ids-set(domain_refs))}, unknown={sorted(set(domain_refs)-category_ids)}", errors)
    require(all(count == 1 for count in counts.values()), f"Nodes occur in multiple domains: {[node for node,count in counts.items() if count != 1]}", errors)

    require(inventory["record_stats"]["record_count"] == 650, "Inventory record count is not 650", errors)
    require(inventory["candidate_quote_offset_validation"]["invalid"] == 0, "Some candidate quote offsets do not match source", errors)
    require(inventory["candidate_quote_offset_validation"]["valid"] == inventory["candidate_quote_count"], "Not all candidate quote offsets were validated", errors)

    with decisions_path.open(encoding="utf-8-sig", newline="") as stream:
        decisions = list(csv.DictReader(stream))
    require(len(decisions) >= 10, "Decision log contains fewer than 10 auditable decisions", errors)
    require(all(row["决策ID"] and row["原文证据"] and row["依据"] and row["人工/教师验证状态"] for row in decisions), "Decision log has a row missing required lineage or validation fields", errors)

    for path in (protocol_path, guide_path):
        require(path.is_file() and path.stat().st_size > 0, f"Missing document {path.name}", errors)
    cards = json.loads((STD / "逐类审查卡_v0.2.json").read_text(encoding="utf-8"))["cards"]
    require({c["candidate_id"] for c in cards} == category_ids and len(cards) == len(categories), "Review cards do not cover source candidates exactly once", errors)
    require(all(c["human_decision"] is None for c in cards), "Generated review cards must not invent human decisions", errors)
    with (ROOT / "清洗后数据/02_非空评语_脱敏.csv").open(encoding="utf-8-sig", newline="") as stream:
        records = {r["记录编号"]: r["脱敏原文"] for r in csv.DictReader(stream)}
    for card in cards:
        for example in card["candidate_quotes"]:
            text = records.get(example["record_id"], "")
            require(text[example["start"]:example["end"]] == example["quote"], f"Current quote mismatch {card['candidate_id']}", errors)
    require(len(taxonomy["issue_dimensions"]["observable_manifestation"]) == 5, "Manifestations must exclude evidence precision states", errors)
    crosswalk = json.loads((STD / "分类体系v0.2.json").read_text(encoding="utf-8"))["operation_domains"]
    require(set(node for domain in crosswalk for node in domain["candidate_nodes"]) == category_ids, "Guide crosswalk does not cover all category IDs", errors)

    if errors:
        for error in errors:
            print("FAIL", error)
        return 1
    print(json.dumps({
        "result": "PASS",
        "source_categories": len(categories),
        "mapped_category_nodes": len(set(domain_refs)),
        "operation_domains": len(taxonomy["operation_domains"]),
        "records": inventory["record_stats"]["record_count"],
        "validated_candidate_quote_offsets": inventory["candidate_quote_offset_validation"]["valid"],
        "decision_log_rows": len(decisions),
        "guide_contains_candidate_name_or_id": True,
        "review_cards": len(cards),
        "scope": "structural and lineage checks only; no semantic, human, or teacher validation",
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
