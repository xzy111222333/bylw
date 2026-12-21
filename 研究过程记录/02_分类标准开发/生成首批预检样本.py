from pathlib import Path
import csv
import hashlib
import json
from collections import defaultdict

# 固定种子用于重现首次预检，正式数据用途另行确定。
ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "清洗后数据/02_非空评语_脱敏.csv"
OUTPUT = Path(__file__).resolve().parent
SEED = "taxonomy-pilot-20261212"


def main():
    with SOURCE.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    batches = defaultdict(list)
    for row in rows:
        batches[row["来源文件"]].append(row)
    selected = []
    for batch in batches.values():
        selected.append(min(batch, key=lambda row: hashlib.sha256(
            (SEED + "|" + row["记录编号"]).encode("utf-8")
        ).hexdigest()))
    fields = ["记录编号", "学生匿名编号", "课程模块", "作业批次", "来源文件", "规范评语"]
    with (OUTPUT / "01_首批预检样本.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(selected)
    selected_texts = {row["规范评语"] for row in selected}
    exact_related = [row["记录编号"] for row in rows if row["规范评语"] in selected_texts]
    manifest = {
        "日期": "2026-12-12",
        "种子": SEED,
        "源文件": str(SOURCE.relative_to(ROOT)),
        "源SHA256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "抽样方法": "每份来源内按固定种子与记录编号的SHA256升序取第一条，选择时不依赖语义或结果标签",
        "选中记录": [row["记录编号"] for row in selected],
        "同全文关联记录": exact_related,
        "用途": "分类规则开发预检；尚未确定正式训练、开发或测试划分",
        "适用范围": "八份来源各一例，用于发现规则问题；样本量与方法不支持代表性或覆盖充分的结论",
        "暴露记录": {
            "本轮程序处理": "读取650条非空评语字段用于分组、确定性选择及同全文关联检查",
            "本轮语义审阅": "选中八例用于归纳规则与候选类别",
            "额外已显示": ["R0001"],
            "历史状态": "已有清洗、预研与旧对话，完整语义暴露清单尚未重建；其余记录不能直接宣称从未见过",
            "相似文本": "本轮只登记同全文关联，近似表达及同一学生的分组影响待检查"
        }
    }
    (OUTPUT / "02_选择与暴露记录.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"已生成{len(selected)}条预检样本及选择记录")


if __name__ == "__main__":
    main()
