"""Build the standalone independent annotator pilot page."""
from __future__ import annotations
import csv, hashlib, html, json, re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
DATA = ROOT / "清洗后数据" / "02_非空评语_脱敏.csv"
TAXONOMY = HERE / "分类体系v0.2.json"
OUT = HERE / "04_独立人工标注页面_v0.2.html"
AUDIT = HERE / "文件级任务拆分盘点_v0.1.json"


def split_file_segments(row):
    text = row.get("规范评语", "").strip()
    pattern = re.compile(r"(?m)^(?P<file>[^\n：]+?\.(?:docx?|xlsx?|pptx?|pdf))：", re.I)
    matches = list(pattern.finditer(text))
    if not matches:
        return [{"task_id": f"{row['记录编号']}-F1", "record_id": row["记录编号"], "module": row["课程模块"], "batch": row["作业批次"], "file": "（整条评语未标出具体文件）", "comment": text, "issues": [text]}]
    out = []
    for i, match in enumerate(matches):
        body_start = match.end()
        body_end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[body_start:body_end].strip()
        clauses = [x.strip() for x in re.split(r"[；;]", body) if x.strip()]
        if not clauses:
            clauses = [body]
        out.append({"task_id": f"{row['记录编号']}-F{i+1}", "record_id": row["记录编号"], "module": row["课程模块"], "batch": row["作业批次"], "file": match.group("file"), "comment": body, "issues": clauses})
    return out


def read_records():
    with DATA.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    segments = []
    seen = set()
    for row in rows:
        for segment in split_file_segments(row):
            key = (segment["module"], segment["file"], segment["comment"])
            if not segment["comment"] or key in seen:
                continue
            seen.add(key)
            segments.append(segment)
    return segments


def pick_pilot(rows):
    # Balanced by software and spread across file-level segments.
    wanted = {"Word": 12, "Excel": 6, "PPT": 6}
    selected = []
    for module, count in wanted.items():
        pool = [r for r in rows if r["module"] == module]
        chosen = []
        # Keep all file segments from the first multi-file record together so
        # the annotator sees the boundary that motivated this page redesign.
        first_record = next((r["record_id"] for r in pool if r["record_id"] == "R0001"), None)
        if first_record:
            chosen.extend(r for r in pool if r["record_id"] == first_record)
        remaining = count - len(chosen)
        candidates = [r for r in pool if r not in chosen]
        if remaining > 0:
            step = max(1, len(candidates) // remaining)
            used = set()
            for i in range(remaining):
                idx = min(i * step, len(candidates) - 1)
                while idx in used and idx + 1 < len(candidates):
                    idx += 1
                used.add(idx)
                chosen.append(candidates[idx])
        selected.extend(chosen[:count])
    return selected


def main():
    rows = pick_pilot(read_records())
    hierarchy = json.loads(TAXONOMY.read_text(encoding="utf-8"))
    draft = json.loads((HERE / "分类标准草案.json").read_text(encoding="utf-8"))
    domains = hierarchy["operation_domains"]
    categories = draft["categories"]
    payload = {
        "version": "annotator-pilot-0.2",
        "purpose": "按作业文件拆开的人工试标页面。分号分隔的原文只作为预分段，标注者必须核对，不是正式测试集或最终金标准。",
        "records": rows,
        "domains": domains,
        "categories": categories,
        "manifestations": [
            {"id": "IM01", "name": "少了或没有完成"},
            {"id": "IM02", "name": "多了或重复"},
            {"id": "IM03", "name": "内容、数值或参数不符"},
            {"id": "IM04", "name": "位置或顺序不符"},
            {"id": "IM05", "name": "实现方法不符"},
            {"id": "NONE", "name": "信息不足，暂不确定"},
        ],
        "statuses": [
            {"id": "error", "name": "明确指出的问题"},
            {"id": "suggestion", "name": "建议或提醒，不确定是错误"},
            {"id": "positive", "name": "表扬或没有指出错误"},
            {"id": "task", "name": "文件或任务状态"},
            {"id": "uncertain", "name": "证据不足或相互矛盾"},
        ],
    }
    blob = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    fingerprint = hashlib.sha256(blob.encode()).hexdigest()[:16]
    template = (HERE / "annotator_page_template.html").read_text(encoding="utf-8")
    page = template.replace("__FINGERPRINT__", fingerprint).replace("__PAYLOAD__", blob)
    OUT.write_text(page, encoding="utf-8")
    all_segments = read_records()
    from collections import Counter
    raw_rows = list(csv.DictReader(DATA.open(encoding="utf-8-sig", newline="")))
    raw_segment_count = sum(len(split_file_segments(row)) for row in raw_rows)
    AUDIT.write_text(json.dumps({
        "source_records": len(raw_rows),
        "file_level_segments_before_dedup": raw_segment_count,
        "file_level_segments_after_exact_duplicate_dedup": len(all_segments),
        "pilot_tasks": len(rows),
        "record_file_count_distribution": dict(Counter(sum(1 for s in split_file_segments(row)) for row in raw_rows)),
        "unidentified_file_records": sum(1 for row in raw_rows if not re.search(r"(?m)^(?P<file>[^\n：]+?\.(?:docx?|xlsx?|pptx?|pdf))：", row.get("规范评语", ""), re.I)),
        "task_id_rule": "{record_id}-F{file_order}",
        "note": "File-level split is preprocessing for annotation. Semicolon clauses remain presegmented candidates and require annotator confirmation."
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"generated {OUT.name}: {len(rows)} records, {len(categories)} hidden taxonomy nodes")


if __name__ == "__main__":
    main()
