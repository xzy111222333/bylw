"""按预设与多种子运行正式变量对照（默认 Word 120 样本、知识点轴）。"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _formal_run import OUT, build_snapshot, config_for
from induction.file import process
from induction.runtime import configure_cache
from induction.study import trials
from lab_remote import get_key, send

GROUPS = OUT / 'groups'


def slug(text):
    return ''.join(ch if ch.isalnum() or ch in '-_' else '-' for ch in text)[:80]


def main():
    preset = sys.argv[1]
    axis = sys.argv[2] if len(sys.argv) > 2 else 'knowledge'
    module = sys.argv[3] if len(sys.argv) > 3 else 'Word'
    sample = int(sys.argv[4]) if len(sys.argv) > 4 else 120
    seeds = [int(x) for x in sys.argv[5].split(',')] if len(sys.argv) > 5 else [42, 43, 44]
    snapshot = build_snapshot(module, sample)
    key = get_key()
    if not key:
        raise SystemExit('未配置研究 GPT')
    configure_cache(OUT / 'response-cache.db')

    def provider(body):
        last = None
        for attempt in range(3):
            try:
                return send(body, key)
            except Exception as exc:
                last = exc
                print('RETRY', attempt + 1, type(exc).__name__, str(exc)[:120], flush=True)
                time.sleep(3)
        raise last

    for seed in seeds:
        config = config_for(preset, seed, module, axis)
        base_id = None
        for _repeat, trial in trials(config, 1, preset == 'ablation'):
            trial['local_cards'] = trial['post'] == 'native'
            if trial.get('reuse'):
                if not base_id:
                    raise RuntimeError('reuse 缺少父组')
                trial['reuse_id'] = base_id
            label = trial.get('variant') or 'base'
            if 'D1' in trial['routes']:
                label += '-' + {'none': 'full', 'no_abstract': 'no_abstract',
                                'no_cluster': 'no_cluster', 'no_revision': 'no_revision'}[trial['ablation']]
            name = slug(f'{preset}-s{seed}-{label}')
            if not trial.get('reuse'):
                base_id = name
            folder = GROUPS / name
            if (folder / '候选分类手册.json').exists():
                from induction.runtime import read
                done = read(folder / '候选分类手册.json')
                if all(r['state'] == 'succeeded' for r in done['runs']):
                    print('SKIP', name, flush=True)
                    continue
                suffix = 2
                while (GROUPS / f'{name}-r{suffix}').exists():
                    suffix += 1
                name = f'{name}-r{suffix}'
                folder = GROUPS / name
                if not trial.get('reuse'):
                    base_id = name
            print('START', name, flush=True)
            path, runs = process(folder, snapshot, trial, provider)
            for run in runs:
                print('RUN', name, run['route'], run['state'], len(run['categories']),
                      run['calls'], round(run['seconds'], 1), run.get('error', ''), flush=True)
    print('DONE', preset, flush=True)


if __name__ == '__main__':
    main()
