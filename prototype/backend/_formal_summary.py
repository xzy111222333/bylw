"""汇总正式实验组：v1.0 对齐评分（去重主口径、原频次辅口径）与调用成本。"""
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parent))

from openpyxl import Workbook
from induction import alignment, reference
from induction.corpus import digest
from induction.ingest import load
from induction.partition import restrict
from induction.runtime import read

ROOT = Path(__file__).resolve().parents[2]
REFERENCE_ROOT = ROOT / 'prototype/data/induction/web/research/USR-DEMO'
SNAPSHOT = ROOT / '清洗后数据/02_非空评语_脱敏.csv'


def sample_snapshot(module='Word', sample=120):
    snap = load(SNAPSHOT)
    units = snap['units']
    if module != 'all':
        units = [u for u in units if u['module'] == module]
    if sample:
        texts = sorted({u['text'] for u in units if u['status'] == 'candidate'}, key=digest)
        chosen = set(texts[:sample])
        units = [u for u in units if u['text'] in chosen]
    restrict(snap, units)
    return snap


def token_totals(folder, route):
    db = folder / 'calls.db'
    if not db.exists():
        return 0, 0
    ins = outs = 0
    with sqlite3.connect(db) as con:
        for raw, in con.execute('SELECT raw FROM calls WHERE route=? AND raw IS NOT NULL', (route,)):
            try:
                usage = json.loads(raw).get('usage') or {}
            except ValueError:
                continue
            ins += usage.get('input_tokens') or 0
            outs += usage.get('output_tokens') or 0
    return ins, outs


def score_folder(folder, snap, labels, axis='knowledge', module='Word'):
    path = folder / '候选分类手册.json'
    if not path.exists():
        return []
    data = read(path)
    runs = data['runs']
    for i, run in enumerate(runs):
        run.setdefault('run_id', f'r{i}')
        run.setdefault('revisions', [])
    units = [u for u in snap['units'] if u['status'] == 'candidate' and u['module'] == module]
    report = alignment.report(runs, axis, module, units, labels, latest=True,
                              source='v1.0 参考', questions=(), test=None)
    rows = []
    for r in report['results']:
        m, d = r['metrics'], r['distinct'] or {}
        research = next((run.get('research') or {} for run in runs if run['route'] == r['route']), {})
        ins, outs = token_totals(folder, r['route'])
        rows.append(dict(
            group=folder.name, route=r['route'], method=r['method'],
            seed=research.get('seed'), variant=research.get('variant') or '',
            stages='+'.join(research.get('stages') or []), level=research.get('level') or '',
            post=research.get('post') or '', state='succeeded',
            categories=m['categories'], supported=m['supported'], touched=m['touched'],
            split=m['split'], merged=m['merged'], coverage=m['coverage'],
            dedup_n=d.get('n'), dedup_assigned=d.get('assigned'),
            dedup_b3=d.get('b3_f1'), dedup_pair_f1=d.get('pair_f1'),
            dedup_pair_p=d.get('pair_precision'), dedup_pair_r=d.get('pair_recall'),
            dedup_ari=d.get('ari'), dedup_ami=d.get('ami'),
            freq_b3=m.get('b3_f1'), freq_pair_f1=m.get('pair_f1'),
            freq_pair_p=m.get('pair_precision'), freq_pair_r=m.get('pair_recall'),
            freq_ari=m.get('ari'), freq_ami=m.get('ami'),
            calls=r['calls'], seconds=round(r['seconds'], 2),
            input_tokens=ins, output_tokens=outs,
            partition_hash=research.get('partition_hash', ''),
            changes=len(research.get('changes') or []),
        ))
    return rows


def export(rows, path):
    book = Workbook()
    sheet = book.active
    sheet.title = '汇总'
    headers = ['实验组', '路线', '种子', '变体', '阶段', '权限', '后处理', '类别数', '参考类数',
               '去重B3', '去重成对F1', '去重成对P', '去重成对R', '去重ARI', '去重AMI', '去重n',
               '原频次B3', '原频次成对F1', '原频次ARI', '覆盖率%', '拆分', '合并',
               '调用', '耗时s', '输入Token', '输出Token', '分区指纹', '修订条数']
    sheet.append(headers)
    for row in rows:
        sheet.append([row.get(k) for k in (
            'group', 'route', 'seed', 'variant', 'stages', 'level', 'post', 'categories', 'supported',
            'dedup_b3', 'dedup_pair_f1', 'dedup_pair_p', 'dedup_pair_r', 'dedup_ari', 'dedup_ami', 'dedup_n',
            'freq_b3', 'freq_pair_f1', 'freq_ari', 'coverage', 'split', 'merged',
            'calls', 'seconds', 'input_tokens', 'output_tokens', 'partition_hash', 'changes')])

    # 按变体聚合多种子（均值±标准差），便于直接写论文表。
    agg = book.create_sheet('多种子汇总')
    agg.append(['变体', '种子数', '去重B3均值', '去重B3标准差', '去重成对F1均值', '去重ARI均值',
                '类别数均值', '调用均值', '耗时均值s', '输入Token均值'])
    buckets = defaultdict(list)
    for row in rows:
        key = (row['variant'], row['stages'], row['level'], row['post'], row['route'])
        buckets[key].append(row)
    for key, items in sorted(buckets.items()):
        def vals(field):
            return [x[field] for x in items if isinstance(x.get(field), (int, float))]
        b3 = vals('dedup_b3')
        agg.append([key[0] or key[4], len(items),
                    round(mean(b3), 2) if b3 else None,
                    round(pstdev(b3), 2) if len(b3) > 1 else 0.0,
                    round(mean(vals('dedup_pair_f1')), 2) if vals('dedup_pair_f1') else None,
                    round(mean(vals('dedup_ari')), 4) if vals('dedup_ari') else None,
                    round(mean(vals('categories')), 1) if vals('categories') else None,
                    round(mean(vals('calls')), 1) if vals('calls') else None,
                    round(mean(vals('seconds')), 1) if vals('seconds') else None,
                    round(mean(vals('input_tokens')), 0) if vals('input_tokens') else None])
    for ws in (sheet, agg):
        widths = {'A': 28, 'B': 12, 'C': 12, 'D': 22, 'E': 18, 'F': 16}
        for col, width in widths.items():
            ws.column_dimensions[col].width = width
    book.save(path)


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'prototype/data/induction/formal/groups'
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else root.parent / 'formal-groups-summary.xlsx'
    snap = sample_snapshot('Word', 120)
    units = [u for u in snap['units'] if u['status'] == 'candidate' and u['module'] == 'Word']
    labels = reference.labels_for(REFERENCE_ROOT, units, 'knowledge')
    rows = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        try:
            rows.extend(score_folder(folder, snap, labels))
        except Exception as exc:
            print('SKIP', folder.name, type(exc).__name__, exc)
    export(rows, out)
    print('WROTE', out, 'rows', len(rows))
    for row in sorted(rows, key=lambda x: (str(x['seed']), x['group'])):
        print(row['group'], row['route'], 'seed', row['seed'], 'dedupB3', row['dedup_b3'],
              'cats', row['categories'], 'calls', row['calls'])


if __name__ == '__main__':
    main()
