"""正式建类实验运行入口（Word 核心对照，第一轮 routes seed=42）。"""
import copy
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from induction.file import process
from induction.corpus import digest
from induction.ingest import load
from induction.partition import restrict
from induction.protocol import options
from induction.runtime import configure_cache
from lab_remote import MODEL, get_key, send

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'prototype/data/induction/formal'
SNAPSHOT = ROOT / '清洗后数据/02_非空评语_脱敏.csv'


def build_snapshot(module, sample=0):
    snapshot = load(SNAPSHOT)
    units = snapshot['units']
    if module != 'all':
        units = [u for u in units if u['module'] == module]
    if sample:
        texts = sorted({u['text'] for u in units if u['status'] == 'candidate'},
                       key=lambda t: digest(t))
        chosen = set(texts[:sample])
        units = [u for u in units if u['text'] in chosen]
    restrict(snapshot, units)
    return copy.deepcopy(snapshot)


def config_for(preset, seed=42, module='Word', axis='knowledge', routes=None):
    settings, remote = options(dict(preset=preset, routes=routes or ['B1'], consent=True))
    config = dict(**settings, axis=axis, max_calls=None, local_cards=settings['post'] == 'native',
                  predicate_view=True, repair_edits=True, repair_cards=True,
                  model=MODEL if remote else 'offline', input_bytes=120000, output_tokens=12000,
                  window=600, k=8, steps=100, batch=30, seed=seed,
                  features='char', lexical_features='char', prompt='optimized', ablation='none',
                  blind_manual=False)
    config['granularity'] = 'auto'
    return config


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else 'word-routes-s42'
    preset = sys.argv[2] if len(sys.argv) > 2 else 'routes'
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 42
    module = sys.argv[4] if len(sys.argv) > 4 else 'Word'
    axis = sys.argv[5] if len(sys.argv) > 5 else 'knowledge'
    sample = int(sys.argv[6]) if len(sys.argv) > 6 else 0
    routes = sys.argv[7].split(',') if len(sys.argv) > 7 else None
    folder = OUT / name
    snapshot = build_snapshot(module, sample)
    config = config_for(preset, seed, module, axis, routes)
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

    print('START', name, 'preset', preset, 'seed', seed, 'module', module, 'axis', axis,
          'sample', sample, 'counts', snapshot['counts'], flush=True)
    path, runs = process(folder, snapshot, config, provider)
    print('DONE', path, flush=True)
    for run in runs:
        print('RUN', run['route'], run['axis'], run['module'], run['state'], len(run['categories']),
              run['calls'], run['seconds'], run.get('error', ''), flush=True)


if __name__ == '__main__':
    main()
