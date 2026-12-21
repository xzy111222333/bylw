"""Unlabelled induction inputs. Offsets are Unicode code points in 规范评语."""
import csv
import hashlib
import json
import re
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / '清洗后数据/02_非空评语_脱敏.csv'
SPLITTER = ROOT / '研究过程记录/07_统一分类标准/build_annotator_page.py'
MODULES = ('Word', 'Excel', 'PPT')
EXAMPLES = (
    '正文页码没有从1开始', '第一个正文页的页码起始值设成了3', '正文页码起始编号设置错误',
    '没有插入自动目录', '缺少自动生成的目录', '未生成自动目录',
    '正文行距未设为固定值20磅', '正文段落行距设置错误', '正文行距错误地设置成单倍行距',
    '页眉缺少课程名称', '未在页眉插入课程名称', '页眉没有显示课程名称',
)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()).hexdigest()


def synthetic():
    return [dict(id=f'S{i:02}', text=text, module='Word') for i, text in enumerate(EXAMPLES, 1)]


def prepare(source=SOURCE):
    loader = spec_from_file_location('file_split', SPLITTER)
    splitter = module_from_spec(loader)
    loader.loader.exec_module(splitter)
    records, segments, units, missing = {}, [], [], []
    parents, first = {}, {}

    def root(key):
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    with source.open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            rid, text = row['记录编号'], row['规范评语']
            if rid in records:
                raise ValueError(f'重复记录 {rid}')
            records[rid] = text
            parents[rid] = rid
            cursor = 0
            for part in splitter.split_file_segments(row):
                filename, body, fid = part['file'], part['comment'], part['task_id']
                unknown = filename == '（整条评语未标出具体文件）'
                if unknown:
                    missing.append(rid)
                else:
                    cursor = text.index(filename + '：', cursor) + len(filename) + 1
                start = text.index(body, cursor)
                cursor = start + len(body)
                key = (part['module'], filename, body)
                if body:
                    other = first.setdefault(key, rid)
                    parents[root(rid)] = root(other)
                segments.append(dict(id=fid, record_id=rid, file=filename, start=start, end=cursor,
                                     duplicate_key=digest(key), missing_filename=unknown))
                for n, match in enumerate(re.finditer(r'[^；;]+', body), 1):
                    literal = match.group().strip()
                    if not literal:
                        continue
                    pos = start + match.start() + match.group().index(literal)
                    units.append(dict(id=f'{fid}-U{n}', record_id=rid, file_id=fid, module=part['module'],
                                      text=literal, start=pos, end=pos+len(literal), status='candidate'))
    for unit in units:
        unit['group'] = root(unit['record_id'])
    return dict(records=records, segments=segments, units=units, source_hash=digest(records),
                counts=dict(records=len(records), segments=len(segments), unique=len(first),
                            missing_files=len(missing), candidates=len(units)))


def select(snapshot, module, candidates=False):
    records = snapshot['records']
    if digest(records) != snapshot['source_hash']:
        raise ValueError('来源快照已改变')
    selected, seen, splits = [], set(), {}
    segments = {s['id']: s for s in snapshot['segments']}
    for u in snapshot['units']:
        uid, rid, text = u['id'], u['record_id'], u['text']
        start, end = u['start'], u['end']
        file = segments[u['file_id']]
        if (not isinstance(uid, str) or not uid or uid in seen or file['record_id'] != rid
                or not file['start'] <= start < end <= file['end'] or not text.strip()
                or records[rid][start:end] != text or u['module'] not in MODULES):
            raise ValueError(f'重复编号或证据错误: {uid}')
        seen.add(uid)
        split = u.get('split', 'development')
        if split not in ('development', 'build', 'evaluation'):
            raise ValueError('未知分区')
        for key in [('record', rid), ('group', u['group']), ('file', file['duplicate_key'])]:
            if splits.setdefault(key, split) != split:
                raise ValueError(f'分区泄漏: {uid}')
        if module != 'all' and u['module'] != module:
            continue
        if (candidates and split == 'development' and u['status'] in ('candidate', 'confirmed')) or (
                not candidates and split == 'build' and u['status'] == 'confirmed'):
            selected.append({k: u[k] for k in ('id', 'module', 'text')})
    if not selected:
        raise ValueError('无可用单元：正式输入需 confirmed + build；开发候选需显式 --candidates')
    return selected
