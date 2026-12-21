from pathlib import Path
import csv
import hashlib
import json
from collections import defaultdict
from difflib import SequenceMatcher

ROOT = Path(__file__).resolve().parents[3]
OUTPUT = Path(__file__).resolve().parent
SOURCE = ROOT / "清洗后数据/02_非空评语_脱敏.csv"
SEED = "taxonomy-pilot-20261212"


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main():
    with SOURCE.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    groups = defaultdict(list)
    for row in rows:
        groups[row["来源文件"]].append(row)
    ranked = []
    for group in groups.values():
        ranked.append(sorted(group, key=lambda row: hashlib.sha256(
            (SEED + "|" + row["记录编号"]).encode("utf-8")
        ).hexdigest())[:10])
    selected = []
    for rank in range(10):
        for group in ranked:
            row = dict(group[rank])
            row["审阅批次"] = len(selected) // 20 + 1
            row["选择序号"] = len(selected) + 1
            selected.append(row)
    fields = ["选择序号", "审阅批次", "记录编号", "学生匿名编号", "课程模块", "作业批次", "来源文件", "规范评语"]
    write_csv(OUTPUT / "01_开发样本80条.csv", fields, selected)
    texts = defaultdict(list)
    for row in rows:
        texts[row["规范评语"]].append(row["记录编号"])
    duplicate_rows = []
    for text, ids in texts.items():
        if len(ids) > 1:
            duplicate_rows.append({"组编号": f"E{len(duplicate_rows)+1:03d}", "记录编号": "|".join(ids),
                "开发记录": "|".join(row["记录编号"] for row in selected if row["规范评语"] == text),
                "文本SHA256": hashlib.sha256(text.encode("utf-8")).hexdigest()})
    write_csv(OUTPUT / "02_同全文关联.csv", ["组编号", "记录编号", "开发记录", "文本SHA256"], duplicate_rows)
    # 仅在已选开发材料内查近似表达，语义确认另由审阅表记录。
    similar = []
    for i, left in enumerate(selected):
        for right in selected[i+1:]:
            a, b = left["规范评语"], right["规范评语"]
            if a == b or min(len(a), len(b)) / max(len(a), len(b)) < 0.8:
                continue
            ratio = SequenceMatcher(None, a, b, autojunk=False).ratio()
            if ratio >= 0.85:
                similar.append({"记录一": left["记录编号"], "记录二": right["记录编号"],
                    "字符相似度": f"{ratio:.6f}", "状态": "近似候选，待语义确认；均已用于开发"})
    write_csv(OUTPUT / "03_开发内近似候选.csv", ["记录一", "记录二", "字符相似度", "状态"], similar)
    selected_students = {row["学生匿名编号"] for row in selected}
    related = [{"学生匿名编号": student, "全部关联记录": "|".join(row["记录编号"] for row in rows if row["学生匿名编号"] == student),
        "开发记录": "|".join(row["记录编号"] for row in selected if row["学生匿名编号"] == student)}
        for student in sorted(selected_students)]
    write_csv(OUTPUT / "04_学生关联.csv", ["学生匿名编号", "全部关联记录", "开发记录"], related)
    manifest = {"日期": "2026-12-12", "源SHA256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "固定种子": SEED, "选择方法": "每来源按种子与编号哈希取前10；按来源内名次轮转八来源；顺序每20条一批",
        "记录数": len(selected), "来源数": len(groups), "模块数量": dict(__import__('collections').Counter(row["课程模块"] for row in selected)),
        "选中记录": [row["记录编号"] for row in selected], "额外开发记录": ["R0001"] if all(row["记录编号"] != "R0001" for row in selected) else [],
        "历史暴露": "已有预检、预研和旧会话；无法重建的语义暴露保持不明，未选记录尚未定义为独立测试集",
        "测试目标": "用户选择同课程新评语；学生与批次可重合，近似文本泄漏仍须检查",
        "分组说明": "同全文与学生关联对650条做程序检查；近似筛查只在80条开发材料内进行，阈值0.85为筛查工具，非语义等价标准",
        "首批限制": "前八条已用于首次预检；第一批具有既有案例，后续批次也可能与旧预研重合，均属研究者开发预检"}
    (OUTPUT / "05_数据用途与选择记录.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"生成{len(selected)}条开发样本、{len(duplicate_rows)}个同全文组、{len(similar)}对开发内近似候选")


if __name__ == "__main__":
    main()
