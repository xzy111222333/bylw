from pathlib import Path
import csv
import hashlib
import json
from collections import Counter, defaultdict

OUTPUT = Path(__file__).resolve().parent
ROOT = OUTPUT.parents[2]


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main():
    samples = read_csv(OUTPUT / "01_开发样本80条.csv")
    records = {row["记录编号"]: row for row in samples}
    definitions = read_csv(OUTPUT / "知识点候选定义源.csv")
    definitions_by_id = {row["候选编号"]: row for row in definitions}
    examples = []
    reviews = []
    for batch in range(1, 5):
        entries = json.loads((OUTPUT / f"第{batch}批_审阅记录.json").read_text(encoding="utf-8"))
        for entry in entries:
            row = records[entry["记录编号"]]
            reviews.append({"记录编号": entry["记录编号"], "审阅批次": batch,
                "审阅前规则版本": entry["审阅前规则版本"], "规则检查结论与未知项": entry["规则检查结论与未知项"],
                "审阅状态": entry["审阅状态"], "角色": entry["角色"]})
            for example in entry["事项示例"]:
                value = {"示例编号": f"D{len(examples)+1:03d}", "记录编号": entry["记录编号"],
                    "审阅批次": batch, "课程模块": row["课程模块"], **example}
                behavior_map = {
                    "明确缺失": "E01", "明确未完成": "E01", "参数不符": "E02",
                    "设置不符": "E02", "引用不符": "E02", "操作不符": "E02", "数量不符": "E02",
                    "位置不符": "E03", "内容不符": "E04", "内容缺失": "E04", "结果缺失": "E04",
                    "内容多余": "E05", "内容重复": "E05", "结果多余": "E05", "结果不符": "E06",
                    "操作方法不符": "E07", "显示异常": "E08", "复合不符": "E09", "缺失或错误未明": "E09",
                    "要求说明待确认": "E10", "建议改进": "E10"}
                value["表现候选编号"] = "不适用" if value["知识点候选"] in ["STATE", "FEEDBACK"] else behavior_map[value["表现候选"]]
                assert row["规范评语"][value["起点"]:value["终点"]] == value["证据"]
                assert value["知识点候选"] in definitions_by_id
                examples.append(value)
    # 汇总阶段补充已审阅材料中的漏列知识点，原始逐批审阅保留。
    supplements = json.loads((OUTPUT / "汇总补充示例源.json").read_text(encoding="utf-8"))
    for example in supplements:
        value = {"示例编号": f"D{len(examples)+1:03d}", **example}
        value["表现候选编号"] = behavior_map[value["表现候选"]]
        assert records[value["记录编号"]]["规范评语"][value["起点"]:value["终点"]] == value["证据"]
        assert value["知识点候选"] in definitions_by_id
        examples.append(value)
    # 根据整条语境复核样式参数的主知识点，保存原候选与调整原因。
    for value in examples:
        if value["记录编号"] == "R0562" and value["知识点候选"] == "W.INDENT":
            value["原知识点候选"] = value["知识点候选"]
            value["知识点候选"] = "W.STYLEDEF"
            value["汇总调整理由"] = "整句明确为正文样式定义；左缩进作为属性，原始JSON保留"
    for value in examples:
        value.setdefault("原知识点候选", value["知识点候选"])
        value.setdefault("汇总调整理由", "无")
    write_csv(OUTPUT / "06_80条逐条预检结论.csv", list(reviews[0]), reviews)
    write_csv(OUTPUT / "07_事项示例与证据.csv", list(examples[0]), examples)
    candidate_rows = []
    for definition in definitions:
        related = [row for row in examples if row["知识点候选"] == definition["候选编号"]]
        candidate_rows.append({**definition,
            "节点角色": "状态" if definition["候选编号"] in ["STATE", "FEEDBACK"] else (
                "上层信息不足范围" if definition["候选编号"] == "W.COMPOSITE" else "知识点候选"),
            "来源记录": "|".join(dict.fromkeys(row["记录编号"] for row in related)),
            "示例编号": "|".join(row["示例编号"] for row in related),
            "首个正例证据": related[0]["证据"], "示例数量": len(related),
            "证据范围": "仅计算本轮选取示例，不代表80条全部事项的出现频次",
            "验证状态": "研究者开发草案，待独立试标与课程审查"})
    write_csv(OUTPUT / "08_候选知识点与来源.csv", list(candidate_rows[0]), candidate_rows)
    behavior_groups = [
        ("E01", "明确缺失或未完成", "明确缺失", "原文明示非文字对象或操作缺失", "文字或数据内容缺失进入E04；缺失或错误析取进入E09", "未生成自动图目录"),
        ("E02", "明确参数或设置不符", "参数不符", "明确属性或设置与要求不符", "复合要求偏差属性未明进入E09", "正文首页页码为4，未从1开始"),
        ("E03", "位置不符", "位置不符", "实际位置与目标位置的偏差", "同一偏差实际与期望共同记录", "Sheet2字段标题在第2行，应在第1行"),
        ("E04", "内容缺失或不符", "内容不符", "文字内容、字段或结果内容偏差", "明确结果数值或判定错误进入E06；对象本体缺失进入E01", "艺术字文字为“唐诗宋词欣赏”，要求为“唐宋诗词欣赏”"),
        ("E05", "多余或重复", "内容多余", "明确多余或重复的内容与对象", "同一问题反复描述只记录一项", "Sheet2不及格清单多保留15条"),
        ("E06", "明确结果不符", "结果不符", "结果数值、判定或编号等与期望不符", "原因与公式机制未知保持未知", "库存判断公式引用错行"),
        ("E07", "指定方法未使用", "操作方法不符", "明确未使用域、母版、自动对象或指定函数", "只有应使用的要求说明进入E10", "员工人数未用COUNT统计"),
        ("E08", "显示异常", "显示异常", "明确重叠或词内断行等呈现问题", "原因不明不推定字号或框宽错误", "目录编号与条目文字重叠"),
        ("E09", "已确认问题但具体表现未明", "复合不符", "复合要求未全部满足，或缺失与错误二选一", "保存要求集合、析取与未知，不按集合展开", "通过判定公式缺失或错误"),
        ("E10", "建议或要求说明待确认", "要求说明待确认", "有要求或建议但偏差或强制性不明", "独立保存，确定错误计数需更充分证据", "C2员工人数应使用COUNT统计，结果应为10")]
    # E06正例应体现结果证据，引用偏差属于方法或设置层面。
    behavior_groups[5] = (*behavior_groups[5][:-1], "工资层次有2处错误，如J5填了高，应为中")
    write_csv(OUTPUT / "09_错误表现候选.csv", ["编号", "名称", "代表原始表现", "包含条件", "边界", "开发正例"],
        [dict(zip(["编号", "名称", "代表原始表现", "包含条件", "边界", "开发正例"], row)) for row in behavior_groups])
    # 试标使用每来源哈希前两条，复验从第11条起取两个符合全文排除条件的记录。
    source_rows = read_csv(ROOT / "清洗后数据/02_非空评语_脱敏.csv")
    grouped = defaultdict(list)
    for row in source_rows:
        grouped[row["来源文件"]].append(row)
    ranked = [sorted(group, key=lambda row: hashlib.sha256(
        ("taxonomy-pilot-20261212|" + row["记录编号"]).encode("utf-8")).hexdigest()) for group in grouped.values()]
    trial = [group[index] for index in [0, 1] for group in ranked]
    trial_texts = {row["规范评语"] for row in trial}
    # 复验挑未进入80条且全文不与试标/开发重复者；不声称语义独立。
    dev_texts = {row["规范评语"] for row in samples}
    recheck = []
    used_texts = set(dev_texts) | trial_texts
    for group in ranked:
        eligible = [row for row in group[10:] if row["规范评语"] not in used_texts]
        chosen = []
        for row in eligible:
            if row["规范评语"] not in used_texts:
                chosen.append(row)
                used_texts.add(row["规范评语"])
            if len(chosen) == 2:
                break
        assert len(chosen) == 2
        recheck.extend(chosen)
    package = OUTPUT / "人工任务包"
    package.mkdir(exist_ok=True)
    distribution = package / "类别发放副本"
    distribution.mkdir(exist_ok=True)
    write_csv(distribution / "知识点候选_v0.5.csv",
        ["候选编号", "名称", "包含条件", "相邻类与未知处理", "可选教学动作"], definitions)
    write_csv(distribution / "错误表现_v0.5.csv",
        ["编号", "名称", "包含条件", "边界"], read_csv(OUTPUT / "09_错误表现候选.csv"))
    fields = ["记录编号", "课程模块", "作业批次", "规范评语"]
    write_csv(package / "01_独立试标16条.csv", fields, trial)
    write_csv(package / "02_复验预留16条.csv", fields, recheck)
    template_fields = ["标注者编号", "规范版本", "记录编号", "事项编号", "事项状态", "对象", "证据原文", "起点", "终点", "知识点候选", "错误表现编号", "原文实际值", "原文要求值", "明确数量与单位", "不确定信息", "扣分组编号", "补充说明"]
    write_csv(package / "03_事项填写表.csv", template_fields, [])
    write_csv(package / "04_扣分填写表.csv", ["标注者编号", "规范版本", "记录编号", "扣分组编号", "扣分原文", "扣分状态", "分值", "关联事项编号", "作用范围", "范围是否明确", "说明"], [])
    write_csv(package / "05_整条完成检查.csv", ["标注者编号", "规范版本", "记录编号", "完整阅读", "反馈状态", "任务状态", "事项数量", "信息不足", "存在矛盾", "待裁决问题", "开始时间", "结束时间", "有效操作分钟"],
        [{"记录编号": row["记录编号"]} for row in trial])
    write_csv(package / "06_分歧与裁决表.csv", ["记录编号", "分歧编号", "分歧环节", "标注者A原判断", "标注者B原判断", "裁决依据", "裁决者", "处理结果", "是否修订规范", "新版编号", "受影响记录", "未解决原因"], [])
    write_csv(package / "07_教师可用性审查.csv", ["审查者编号", "课程经验", "候选编号或汇总编号", "能否看懂", "能否定位具体问题", "可采取的讲解练习或检查动作", "与相邻类别分开的价值", "不适用或反例", "建议修改"], [])
    reservation = {"选择规则": "每来源固定排序第11条起，排除开发与试标同全文，依序取两个不同全文；仅程序选择尚未语义审阅",
        "记录编号": [row["记录编号"] for row in recheck], "用途": "人工手册修订后的新开发复验，非最终测试",
        "限制": "程序同全文检查通过，近似表达与历史语义暴露尚待复核；不得提供给标注者作前期讨论或练习",
        "范围": "试标16条、复验16条均由两人独立处理；外发由用户组织，当前仅准备文件"}
    (package / "复验预留说明.json").write_text(json.dumps(reservation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    bins = Counter("短" if len(row["规范评语"]) <= 100 else "中" if len(row["规范评语"]) <= 300 else "长" for row in trial + recheck)
    low = sum(bins[key] * value for key, value in {"短": 1, "中": 3, "长": 6}.items())
    high = sum(bins[key] * value for key, value in {"短": 3, "中": 6, "长": 12}.items())
    summary = {"开发记录数": len(samples), "模块": dict(Counter(row["课程模块"] for row in samples)),
        "来源数": len(grouped), "开发学生数": len({row["学生匿名编号"] for row in samples}),
        "全量预检记录": len(reviews), "选取事项示例": len(examples), "候选条目": len(definitions),
        "条目角色": dict(Counter(row["节点角色"] for row in candidate_rows)),
        "人工独立标注": "尚未开展", "已知历史额外开发记录": ["R0001"],
        "试标和复验共32条长度组": dict(bins),
        "每人独立填写分钟假设区间": [low, high],
        "费用估算限制": "时间为计划假设，尚无人类计时；培训、讨论、返工、裁决及正式答案制作另计",
        "关键覆盖检查": {term: sum(term in row["规范评语"] for row in source_rows) for term in ["排序", "筛选条件", "动画", "数据透视"]},
        "覆盖解释": "仅查规范评语原文词面，不包含文件名元数据推断；零命中不能证明学生没有相关错误或知识缺口"}
    (OUTPUT / "10_本轮统计.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"汇总{len(reviews)}条预检、{len(examples)}个选取示例，人工试标16条及复验预留16条")


if __name__ == "__main__":
    main()
