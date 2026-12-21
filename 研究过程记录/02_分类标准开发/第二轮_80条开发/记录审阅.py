from pathlib import Path
import csv
import json

OUTPUT = Path(__file__).resolve().parent


def save_batch(batch_number, entries):
    with (OUTPUT / "01_开发样本80条.csv").open(encoding="utf-8-sig", newline="") as stream:
        records = {row["记录编号"]: row for row in csv.DictReader(stream)}
    expected = {key for key, row in records.items() if int(row["审阅批次"]) == batch_number}
    assert {entry["记录编号"] for entry in entries} == expected
    assert len(entries) == 20
    for entry in entries:
        text = records[entry["记录编号"]]["规范评语"]
        for example in entry["事项示例"]:
            evidence = example["证据"]
            assert evidence in text, (entry["记录编号"], evidence)
            start = text.index(evidence)
            example["起点"] = start
            example["终点"] = start + len(evidence)
            example["定位口径"] = "Python Unicode码点，零起点、右端不包含；重复证据默认首处，文件对象另记"
            assert example.get("对象"), entry["记录编号"]
        entry["审阅状态"] = "完整评语已作研究者规则预检；结构化事项为选取的示例，非穷尽标注"
        entry["角色"] = "本会话AI研究辅助，尚无人类独立标注"
        entry["审阅前规则版本"] = f"v0.{batch_number}"
    path = OUTPUT / f"第{batch_number}批_审阅记录.json"
    assert not path.exists(), "已有审阅版本，须另存修订版"
    path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"第{batch_number}批20条审阅记录已保存")


def entry(record_id, conclusion, examples):
    return {"记录编号": record_id, "规则检查结论与未知项": conclusion,
        "事项示例": [{"证据": evidence, "对象": obj, "知识点候选": knowledge,
            "表现候选": behavior, "说明": note} for evidence, obj, knowledge, behavior, note in examples]}
