"""把 formal 目录下的正式结果转成网页实验台可读的记录。"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORMAL = ROOT / 'data' / 'induction' / 'formal'
WEB = ROOT / 'data' / 'induction' / 'web' / 'research' / 'USR-DEMO'
METHOD = {
    'A1': 'TF-IDF + K-means', 'A2': 'NMF 主题分解',
    'B1': 'BGE 向量 + K-means', 'B2': 'BGE + BERTopic',
    'C1': '直接归纳', 'C2': 'TnT-LLM 迭代建类', 'C3': 'TopicGPT 适配', 'C4': '工具辅助建类智能体',
    'D1': '语义增强与证据修订',
}


def digest(text):
    return hashlib.md5(text.encode('utf8')).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf8'))


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf8')


def summary(run, i):
    details = run.get('research', {})
    compact = {k: v for k, v in details.items() if k != 'changes'}
    if details:
        compact['metrics'] = {k: v for k, v in details['metrics'].items() if k != 'domains'}
    return dict(
        run_id=f'r{i}', categoryCount=len(run['categories']), totalUnits=len(run['memberships']),
        research=compact or None,
        assignedUnits=sum(m['status'] == 'assigned' for m in run['memberships']),
        **{k: run[k] for k in ('route', 'axis', 'module', 'method', 'state', 'error', 'calls', 'seconds')},
    )


def import_folder(folder, name, series_key, created):
    data = read(folder / '候选分类手册.json')
    manifest = read(folder / 'manifest.json')
    runs = data['runs']
    if not runs or any(r['state'] != 'succeeded' for r in runs):
        return None
    config = manifest['config']
    axis = config.get('axis', runs[0]['axis'])
    gid = digest(f'formal:{folder.relative_to(FORMAL).as_posix()}')
    target = WEB / gid
    target.mkdir(parents=True, exist_ok=True)
    write(target / '候选分类手册.json', data)
    write(target / 'manifest.json', manifest)
    for i, run in enumerate(runs):
        result_dir = target / run['route'] / f'0-{axis}'
        result_dir.mkdir(parents=True, exist_ok=True)
        write(result_dir / 'result.json', run)
    counts = dict(data['snapshot'].get('counts', {}))
    units = data['snapshot'].get('units', [])
    counts.update(
        units=len(units),
        candidates=sum(u.get('status') == 'candidate' for u in units),
        review=sum(u.get('status') == 'review' for u in units),
        excluded=sum(u.get('status') == 'excluded' for u in units),
    )
    meta = dict(
        id=gid, name=name, created_at=created.isoformat(), status='succeeded',
        series=digest(f'formal-series:{series_key}'), repeat=1, repeats=1,
        compare_ablations=config.get('preset') == 'ablation',
        counts=counts, config=config,
        runs=[summary(r, i) for i, r in enumerate(runs)],
        axis=axis, module=runs[0]['module'], limit=120, split='all',
        source='library', partition_id=None,
    )
    write(target / 'index.json', meta)
    return gid, name, len(runs)


def main():
    now = datetime.now(timezone.utc)
    items = []
    items.append((FORMAL / 'word-routes-s120-k-auto2', '正式 Word120 · 九路线 · 知识点 · 自动粒度', 'routes-k'))
    items.append((FORMAL / 'word-routes-s120-b-v2', '正式 Word120 · 八路线 · 错误表现', 'routes-b'))
    items.append((FORMAL / 'word-routes-s120-b-c2-v5', '正式 Word120 · C2 · 错误表现', 'routes-b'))
    for folder in sorted((FORMAL / 'groups').iterdir()):
        if folder.is_dir() and (folder / '候选分类手册.json').exists():
            preset = folder.name.split('-s', 1)[0]
            label = folder.name.replace('base-', '')
            items.append((folder, f'正式 Word120 · {label}', preset))
    count = 0
    for offset, (folder, name, series) in enumerate(items):
        if not (folder / '候选分类手册.json').exists():
            continue
        result = import_folder(folder, name, series, now - timedelta(seconds=offset))
        if result:
            count += 1
            print('IMPORT', result)
    print('TOTAL', count)


if __name__ == '__main__':
    main()
