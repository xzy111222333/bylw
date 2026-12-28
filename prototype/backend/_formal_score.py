"""对正式建类实验组按 v1.0 参考计算结构对齐并导出 Excel。"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from induction import alignment, reference
from induction.alignment_book import export
from induction.runtime import read

ROOT = Path(__file__).resolve().parents[2]
REFERENCE_ROOT = ROOT / 'prototype/data/induction/web/research/USR-DEMO'


def main():
    folder = Path(sys.argv[1])
    data = read(folder / '候选分类手册.json')
    snapshot, runs = data['snapshot'], data['runs']
    for i, run in enumerate(runs):
        run.setdefault('run_id', f'r{i}')
        run.setdefault('revisions', [])
    out = {}
    for axis in ('knowledge', 'behavior'):
        scope_runs = [r for r in runs if r['axis'] == axis]
        if not scope_runs:
            continue
        modules = sorted({r['module'] for r in scope_runs})
        for module in modules:
            units = [u for u in snapshot['units']
                     if u['status'] == 'candidate' and (module == 'all' or u['module'] == module)]
            labels = reference.labels_for(REFERENCE_ROOT, units, axis)
            missing = sum(v is None for v in labels.values())
            report = alignment.report(scope_runs, axis, module, units, labels,
                                      latest=True, source='v1.0 参考', questions=(), test=None)
            report['missing_labels'] = missing
            key = f'{axis}:{module}'
            out[key] = report
            print(key, 'runs', len(report.get('results', [])), 'missing', missing, flush=True)
    path = folder / 'formal-alignment.json'
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf8')
    export([(f'{folder.name} · {key}', report) for key, report in out.items()],
           folder / 'formal-alignment.xlsx')
    print('WROTE', path, flush=True)


if __name__ == '__main__':
    main()
