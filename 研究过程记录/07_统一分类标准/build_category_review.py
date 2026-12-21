"""生成逐类审查材料。所有语义结论待独立人工判断。"""
import csv
import json
import re
from pathlib import Path

STD = Path(__file__).resolve().parent
ROOT = STD.parents[1]

def main():
    source = json.loads((STD / "分类标准草案.json").read_text(encoding="utf-8"))
    taxonomy = json.loads((STD / "分类体系v0.2.json").read_text(encoding="utf-8"))
    with (ROOT / "清洗后数据/02_非空评语_脱敏.csv").open(encoding="utf-8-sig", newline="") as f:
        records = {r["记录编号"]: r for r in csv.DictReader(f)}
    domains = {cid: d for d in taxonomy["operation_domains"] for cid in d["candidate_nodes"]}
    categories = {c["id"]: c for c in source["categories"]}
    cards = []
    for c in source["categories"]:
        examples = []
        for e in c["examples"]:
            assert records[e["record_id"]]["脱敏原文"][e["start"]:e["end"]] == e["quote"], (c["id"], e["record_id"])
            example = {k: e[k] for k in ("record_id", "quote", "start", "end")}
            example["full_comment"] = records[e["record_id"]]["脱敏原文"]
            examples.append(example)
        adjacent_ids = list(dict.fromkeys(re.findall(r"\b[WEP]\d{3}\b", c["exclude"])))
        # Add known high-risk boundaries that are absent from legacy exclusion prose.
        known_pairs = {
            "W003": ["W040"], "W007": ["W008", "W040"], "W008": ["W007", "W040"],
            "W016": ["W049"], "W020": ["W021", "W022"], "W021": ["W020", "W022"],
            "W022": ["W020", "W021"], "W031": ["W032", "W033", "W034"],
            "W039": ["W040", "W041"], "W040": ["W039", "W041"], "W043": ["W044", "W045", "W054"],
            "W044": ["W043", "W045"], "W045": ["W043", "W044"], "W049": ["W016"],
            "E007": ["E009", "E012", "E026"], "E009": ["E007", "E011"],
            "E010": ["E023"], "E011": ["E012", "E027"], "E012": ["E007", "E011", "E026"],
            "E023": ["E010"], "E026": ["E007", "E012"], "E027": ["E008", "E011"],
            "P005": ["P006", "P018", "P031"], "P006": ["P005", "P009", "P022"],
            "P012": ["P026", "P027", "P029"], "P014": ["P026"],
            "P015": ["P028"], "P018": ["P005", "P019"], "P020": ["P029"],
            "P021": ["P029", "P030"], "P026": ["P012", "P014"],
            "P027": ["P030"], "P029": ["P012", "P020"], "P030": ["P027"]
        }
        adjacent_ids.extend(x for x in known_pairs.get(c["id"], []) if x not in adjacent_ids)
        comparisons = []
        for adjacent_id in adjacent_ids:
            adjacent = categories.get(adjacent_id)
            if adjacent and adjacent_id != c["id"] and adjacent["examples"]:
                e = adjacent["examples"][0]
                assert records[e["record_id"]]["脱敏原文"][e["start"]:e["end"]] == e["quote"]
                comparisons.append({
                    "adjacent_id": adjacent_id, "adjacent_name": adjacent["name"],
                    "record_id": e["record_id"], "quote": e["quote"],
                    "start": e["start"], "end": e["end"],
                    "full_comment": records[e["record_id"]]["脱敏原文"],
                    "status": "来自排除规则/高风险边界所指类别的真实引文，是否构成反例待判断"
                })
        cards.append({
            "candidate_id": c["id"], "source_cards": c["source_cards"], "software": c["module"],
            "domain": domains[c["id"]]["name"], "name": c["name"],
            "definition": c["definition"], "include": c["include"], "exclude": c["exclude"],
            "source_cards": c["source_cards"], "source_status": c["status"],
            "candidate_quotes": examples,
            "boundary_comparisons": comparisons,
            "researcher_note": c["researcher_note"],
            "human_decision": None, "human_reason": None,
            "boundary_example_status": "待独立审查，排除规则不能冒充真实反例",
            "course_source_status": "本卡未补齐具体课程文件位置，待课程材料或教师核对"
        })
    (STD / "逐类审查卡_v0.2.json").write_text(json.dumps({
        "status": "待独立审查，非参考答案", "cards": cards
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# 逐类审查材料", "", "以下均为待审候选。引文来自已有草案，未预填人工答案。原文只证明被提及，需判断是否构成错误及是否支持此类。",
             "", "每次只审一类。判断名称能否理解、引文是否支持、是否需要合并或拆分、与相邻类的边界能否说明。不要求从零归纳650条。课程专业问题可留给任课教师。",
             "", "来源编号用于研究追溯，可跳过。全量上下文按记录编号在脱敏CSV查看。"]
    for c in cards:
        lines += ["", "## " + c["software"] + " / " + c["domain"] + " / " + c["name"],
                  "", "定义为" + c["definition"], "", "选择规则为" + c["include"],
                  "", "排除规则为" + c["exclude"],
                  "", "候选证据状态为" + c.get("scope", "范围待确认"),
                  "", "当前来源状态为" + c["source_status"]]
        if c["candidate_quotes"]:
            for e in c["candidate_quotes"]:
                lines += ["", "原文候选 " + e["record_id"], "", "> " + e["quote"],
                          "", "完整评语", "", e["full_comment"]]
        else:
            lines += ["", "当前草案没有独立原文例句，不能当作已观察错误。"]
        for comparison in c["boundary_comparisons"]:
            lines += ["", "边界比较材料，尚未确认是反例", "",
                      comparison["adjacent_name"] + " / " + comparison["record_id"],
                      "", "> " + comparison["quote"], "", "完整评语", "", comparison["full_comment"],
                      "", "请判断这句与本类的区别是否清楚，排除规则是否正确。"]
        if not c["boundary_comparisons"]:
            lines += ["", "本类排除规则尚未链接到带例句的相邻编号，真实边界比较材料仍待补充。"]
        if not c["candidate_quotes"] and c["boundary_comparisons"]:
            lines += ["", "注意：以下只有邻类引文，没有本类正例。本类是否在语料中观察到仍未确认。"]
        lines += ["", "研究者提示为" + c["researcher_note"],
                  "", "请记录“保留 / 合并 / 拆分 / 无证据 / 看不懂 / 需教师核对”，并写一句理由。人工回答尚未收集。"]
    (STD / "07_逐类审查材料_v0.2.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"cards": len(cards), "quotes": sum(len(c["candidate_quotes"]) for c in cards),
                      "boundary_comparisons": sum(len(c["boundary_comparisons"]) for c in cards),
                      "cards_with_boundary_comparison": sum(bool(c["boundary_comparisons"]) for c in cards),
                      "cards_without_own_quote": sum(not c["candidate_quotes"] for c in cards),
                      "human_decisions": 0}, ensure_ascii=False))

if __name__ == "__main__":
    main()
