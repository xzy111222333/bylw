from pathlib import Path
from collections import Counter, defaultdict
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

OUTPUT = Path(__file__).resolve().parent
ROOT = OUTPUT.parents[2]
EXPECTED_SOURCE_HASH = "9af730d86a67c8d6a1bc219265858c796273692edfa7236ac6393e2171e94658"


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    results = []

    def check(name, condition):
        results.append({"检查": name, "通过": bool(condition)})

    source_path = ROOT / "清洗后数据/02_非空评语_脱敏.csv"
    source = read_csv(source_path)
    source_by_id = {row["记录编号"]: row for row in source}
    samples = read_csv(OUTPUT / "01_开发样本80条.csv")
    records = {row["记录编号"]: row for row in samples}
    reviews = read_csv(OUTPUT / "06_80条逐条预检结论.csv")
    examples = read_csv(OUTPUT / "07_事项示例与证据.csv")
    candidates = read_csv(OUTPUT / "08_候选知识点与来源.csv")
    behavior = read_csv(OUTPUT / "09_错误表现候选.csv")
    candidate_ids = {row["候选编号"] for row in candidates}
    behavior_ids = {row["编号"] for row in behavior}
    selection = json.loads((OUTPUT / "05_数据用途与选择记录.json").read_text(encoding="utf-8"))
    summary = json.loads((OUTPUT / "10_本轮统计.json").read_text(encoding="utf-8"))
    check("来源哈希保持原清洗版本", digest(source_path) == EXPECTED_SOURCE_HASH == selection["源SHA256"])
    check("650条来源编号唯一", len(source) == len(source_by_id) == 650)
    check("80条开发编号唯一", len(samples) == len(records) == 80)
    check("每来源恰好10条", len(Counter(row["来源文件"] for row in samples)) == 8 and
          set(Counter(row["来源文件"] for row in samples).values()) == {10})
    check("模块与学生数量", Counter(row["课程模块"] for row in samples) == {"Word": 50, "Excel": 20, "PPT": 10}
          and len({row["学生匿名编号"] for row in samples}) == 65)
    check("开发评语与来源原文一致", all(row["规范评语"] == source_by_id[row["记录编号"]]["规范评语"] for row in samples))
    check("选择登记顺序一致", selection["选中记录"] == [row["记录编号"] for row in samples])
    check("四批各20条完整覆盖", Counter(row["审阅批次"] for row in reviews) == {str(i): 20 for i in range(1, 5)}
          and len(reviews) == 80 and {row["记录编号"] for row in reviews} == set(records))
    raw_examples = 0
    for batch in range(1, 5):
        entries = json.loads((OUTPUT / f"第{batch}批_审阅记录.json").read_text(encoding="utf-8"))
        expected = {row["记录编号"] for row in samples if row["审阅批次"] == str(batch)}
        check(f"第{batch}批原始记录与规则版本", len(entries) == 20 and {row["记录编号"] for row in entries} == expected
              and all(row["审阅前规则版本"] == f"v0.{batch}" for row in entries))
        for row in entries:
            raw_examples += len(row["事项示例"])
            for item in row["事项示例"]:
                text = records[row["记录编号"]]["规范评语"]
                if text[item["起点"]:item["终点"]] != item["证据"]:
                    raise ValueError(f"原始批次证据位置错误 {row['记录编号']}")
    check("117个原始选例加6个汇总选例", raw_examples == 117 and len(examples) == 123)
    check("示例编号唯一", len({row["示例编号"] for row in examples}) == 123)
    check("123处证据码点定位正确", all(
        0 <= int(row["起点"]) < int(row["终点"]) <= len(records[row["记录编号"]]["规范评语"])
        and records[row["记录编号"]]["规范评语"][int(row["起点"]):int(row["终点"])] == row["证据"] for row in examples))
    check("知识与表现外键有效", all(row["知识点候选"] in candidate_ids and row["表现候选编号"] in behavior_ids | {"不适用"}
          for row in examples))
    check("67个候选编号及节点角色", len(candidates) == len(candidate_ids) == 67 and
          Counter(row["节点角色"] for row in candidates) == {"知识点候选": 64, "状态": 2, "上层信息不足范围": 1})
    check("候选来源及选例数量一致", all(
        int(row["示例数量"]) == sum(item["知识点候选"] == row["候选编号"] for item in examples)
        and row["示例编号"].split("|") == [item["示例编号"] for item in examples if item["知识点候选"] == row["候选编号"]]
        and row["来源记录"].split("|") == list(dict.fromkeys(item["记录编号"] for item in examples if item["知识点候选"] == row["候选编号"]))
        for row in candidates))
    check("状态示例未赋错误表现编号", all(row["表现候选编号"] == "不适用" for row in examples if row["知识点候选"] in {"STATE", "FEEDBACK"}))
    corrected = [row for row in examples if row["记录编号"] == "R0562" and row["原知识点候选"] == "W.INDENT"]
    check("样式语境修订保留原判断", len(corrected) == 1 and corrected[0]["知识点候选"] == "W.STYLEDEF"
          and bool(corrected[0]["汇总调整理由"]))
    package = OUTPUT / "人工任务包"
    trial = read_csv(package / "01_独立试标16条.csv")
    recheck = read_csv(package / "02_复验预留16条.csv")
    trial_ids = {row["记录编号"] for row in trial}
    recheck_ids = {row["记录编号"] for row in recheck}
    check("试标16条属于已开发样本", len(trial) == len(trial_ids) == 16 and trial_ids <= set(records))
    check("复验16条编号与开发不重合", len(recheck) == len(recheck_ids) == 16 and not recheck_ids & set(records))
    check("复验全文与开发及复验彼此不重合", len({row["规范评语"] for row in recheck}) == 16 and
          not {row["规范评语"] for row in recheck} & {row["规范评语"] for row in samples})
    check("两轮均每来源2条", all(Counter(source_by_id[row["记录编号"]]["来源文件"] for row in batch) ==
          {name: 2 for name in {row["来源文件"] for row in source}} for batch in [trial, recheck]))
    check("两轮任务文本与来源相同", all(row["规范评语"] == source_by_id[row["记录编号"]]["规范评语"] for row in trial + recheck))
    reserved = json.loads((package / "复验预留说明.json").read_text(encoding="utf-8"))
    check("预留用途登记一致", reserved["记录编号"] == [row["记录编号"] for row in recheck])
    completion = read_csv(package / "05_整条完成检查.csv")
    check("空模板及16行完成检查", len(completion) == 16 and {row["记录编号"] for row in completion} == trial_ids
          and not read_csv(package / "03_事项填写表.csv") and not read_csv(package / "04_扣分填写表.csv"))
    shared = package / "类别发放副本"
    shared_knowledge = read_csv(shared / "知识点候选_v0.5.csv")
    shared_behavior = read_csv(shared / "错误表现_v0.5.csv")
    check("发放类别表列范围正确", len(shared_knowledge) == 67 and len(shared_behavior) == 10 and
          set(shared_knowledge[0]) == {"候选编号", "名称", "包含条件", "相邻类与未知处理", "可选教学动作"} and
          set(shared_behavior[0]) == {"编号", "名称", "包含条件", "边界"})
    bins = Counter("短" if len(row["规范评语"]) <= 100 else "中" if len(row["规范评语"]) <= 300 else "长" for row in trial + recheck)
    check("工时估计输入计数一致", dict(bins) == summary["试标和复验共32条长度组"] == {"短": 4, "中": 22, "长": 6}
          and summary["每人独立填写分钟假设区间"] == [106, 216])
    duplicates = read_csv(OUTPUT / "02_同全文关联.csv")
    grouped = defaultdict(list)
    for row in source:
        grouped[row["规范评语"]].append(row["记录编号"])
    check("27个同全文关联组完整", len(duplicates) == 27 and
          {frozenset(row["记录编号"].split("|")) for row in duplicates} ==
          {frozenset(ids) for ids in grouped.values() if len(ids) > 1})
    check("统计汇总与交付一致", summary["选取事项示例"] == len(examples) and summary["候选条目"] == len(candidates)
          and summary["全量预检记录"] == len(reviews))
    check("Python文件可编译", all(compile(path.read_text(encoding="utf-8"), str(path), "exec")
          for path in OUTPUT.glob("*.py")))
    # 在临时工作目录重建，避免修改交付与提交文件。
    generated = [path.relative_to(OUTPUT) for path in OUTPUT.glob("*.csv") if path.name[:2].isdigit()]
    generated += [Path("05_数据用途与选择记录.json"), Path("10_本轮统计.json")]
    generated += [path.relative_to(OUTPUT) for path in package.rglob("*.csv")]
    generated += [Path("人工任务包/复验预留说明.json")]
    with tempfile.TemporaryDirectory(prefix="taxonomy-verify-") as temporary:
        temporary_root = Path(temporary)
        temporary_output = temporary_root / OUTPUT.relative_to(ROOT)
        temporary_output.mkdir(parents=True)
        temporary_source = temporary_root / source_path.relative_to(ROOT)
        temporary_source.parent.mkdir(parents=True)
        shutil.copy2(source_path, temporary_source)
        inputs = ["准备开发样本.py", "汇总开发产物.py", "知识点候选定义源.csv", "汇总补充示例源.json"]
        inputs += [f"第{batch}批_审阅记录.json" for batch in range(1, 5)]
        for name in inputs:
            shutil.copy2(OUTPUT / name, temporary_output / name)
        environment = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        for name in ["准备开发样本.py", "汇总开发产物.py"]:
            subprocess.run([sys.executable, str(temporary_output / name)], cwd=temporary_root,
                           env=environment, capture_output=True, text=True, check=True, encoding="utf-8")
        mismatches = [str(name) for name in generated if digest(OUTPUT / name) != digest(temporary_output / name)]
        check("重建生成文件逐字节一致", not mismatches)
    failures = [row["检查"] for row in results if not row["通过"]]
    report = {"日期": "2026-12-12", "通过": len(results) - len(failures), "失败": len(failures),
              "重建比较文件数": len(generated), "不一致文件": mismatches, "逐项结果": results,
              "限制": "核验覆盖机械一致性与重建，语义判断及人工一致性仍待人工验证"}
    (OUTPUT / "15_交付核验结果.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if failures:
        raise RuntimeError("交付核验失败 " + "、".join(failures))
    manifest_path = OUTPUT / "16_文件校验清单.json"
    files = [path for path in sorted(OUTPUT.rglob("*")) if path.is_file() and path != manifest_path
             and "__pycache__" not in path.parts]
    manifest = {"日期": "2026-12-12", "用途": "本轮交付快照，重新运行核验时刷新；首次人工提交须另行封存哈希",
                "文件数": len(files), "文件": [{"路径": path.relative_to(OUTPUT).as_posix(), "字节数": path.stat().st_size,
                                              "SHA256": digest(path)} for path in files]}
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"通过{len(results)}项，失败0项")


if __name__ == "__main__":
    main()
