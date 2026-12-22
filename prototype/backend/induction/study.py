"""Compare immutable automatic runs, never editions or imported results."""
from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean

from .corpus import digest
from .runtime import read
from .protocol import variants

VARIANTS = ('none', 'no_abstract', 'no_cluster', 'no_revision')


def trials(config, repeats, ablations):
    for i in range(repeats):
        current = dict(config, seed=(config['seed'] + i) % (2**31))
        for trial in variants(current):
            yield i + 1, trial
        if ablations:
            for variant in VARIANTS[1:]:
                yield i + 1, dict(current, routes=['D1'], ablation=variant)


def condition(config, route):
    keys = ['predicate_view', 'duplicates', 'preset', 'variant', 'parent']
    if route[0] in 'ABD':
        keys.extend(('sampling','granularity','post','p1','p2','random_groups'))
    if route[0] in 'AB':
        keys.append('local_cards')
    else:
        keys.append('window')
    if route[0] in 'CD' or not config['local_cards'] or config.get('p1') or config.get('p2'):
        keys.extend(('model', 'input_bytes', 'output_tokens'))
    if route in ('A1', 'A2', 'B1', 'D1'):
        keys.append('k')
    if route[0] == 'A':
        keys.append('features')
    if route in ('C2', 'C3', 'C4', 'D1'):
        keys.append('batch')
    if route == 'C4':
        keys.append('steps')
    if route == 'C1':
        keys.append('prompt')
    return {k:config[k] for k in keys if k in config}


def _pairs(values):
    return sum(n * (n - 1) // 2 for n in Counter(values).values())


def overlap(left, right):
    common = left.keys() & right.keys()
    both = _pairs((left[k], right[k]) for k in common)
    union = _pairs(left[k] for k in common) + _pairs(right[k] for k in common) - both
    return dict(common=len(common), shared=both, union=union, jaccard=both / union if union else None)


def compare(folder, meta, axis, module, indexes):
    reference = read(folder/'manifest.json')
    controls = {r['route']:condition(meta['config'], r['route']) for r in meta['runs']
                if r['axis'] == axis and r['module'] == module}
    rows = defaultdict(list)
    experiments = []
    for item in sorted(indexes, key=lambda i:i['created_at']):
        if (not item.get('config') or item.get('partition_id') != meta.get('partition_id') or
                item['status'] in ('queued', 'running') or item.get('error')):
            continue
        root = folder.parent / item['id']
        manifest = read(root/'manifest.json')
        if reference['snapshot'] != manifest['snapshot'] or reference['code'] != manifest['code']:
            continue
        config = manifest['config']
        if item.get('series') and item['series'] == meta.get('series'):
            for r in item['runs']:
                if (r['axis'], r['module']) == (axis, module):
                    experiments.append(dict(r, group_id=item['id'], name=item['name'], repeat=item.get('repeat'),
                                            seed=config['seed']))
        for index, run in enumerate(item['runs']):
            route = run['route']
            if run['axis'] != axis or run['module'] != module or route not in controls:
                continue
            if controls[route] != condition(config, route):
                continue
            variant = config['ablation'] if route == 'D1' else 'none'
            assigned = {}
            if run['state'] == 'succeeded':
                scope = index // len(config['routes'])
                result = read(root/route/f'{scope}-{axis}'/'result.json')
                assigned = {m['unit_id']:m['category_id'] for m in result['memberships'] if m['status']=='assigned'}
            rows[route, variant].append(dict(group_id=item['id'], series=item.get('series'), repeat=item.get('repeat'),
                name=item['name'], run_id=run['run_id'],
                seed=config['seed'], state=run['state'], error=run['error'], calls=run['calls'], seconds=run['seconds'],
                categories=run['categoryCount'], total=run['totalUnits'], assigned=len(assigned), labels=assigned))
    summaries = []
    for (route, variant), attempts in sorted(rows.items(), key=lambda x:(x[0][0], VARIANTS.index(x[0][1]))):
        successes = [a for a in attempts if a['state']=='succeeded']
        pairs = [dict(left=l['group_id'], right=r['group_id'], **overlap(l['labels'], r['labels']))
                 for l,r in combinations(successes, 2)]
        scores = [p['jaccard'] for p in pairs if p['jaccard'] is not None]
        for a in attempts:
            del a['labels']
        summaries.append(dict(route=route, ablation=variant, attempts=attempts, succeeded=len(successes),
            categories=mean(a['categories'] for a in successes) if successes else None,
            coverage=mean(a['assigned']/a['total'] for a in successes) if successes else None,
            calls=sum(a['calls'] for a in attempts), seconds=sum(a['seconds'] for a in attempts),
            stability=mean(scores) if scores else None, valid_pairs=len(scores), pairs=pairs))
    return dict(snapshot=reference['snapshot'], code=digest(reference['code']), config=reference['config'],
                controls=controls, axis=axis, module=module, rows=summaries, contrasts=contrasts(rows),
                experiments=experiments)


def contrasts(rows):
    # Match complete D1 and each ablation on seed. Average within a seed first,
    # so a frequently retried seed cannot dominate the comparison.
    def by_seed(variant):
        groups = defaultdict(list)
        for attempt in rows.get(('D1', variant), []):
            if attempt['state'] == 'succeeded':
                groups[attempt['seed']].append(attempt)
        return groups

    def average(attempts, field):
        return mean(a['assigned']/a['total'] if field=='coverage' else a[field] for a in attempts)

    full = by_seed('none')
    result = []
    for variant in VARIANTS[1:]:
        reduced = by_seed(variant)
        if not reduced and ('D1', variant) not in rows:
            continue
        seeds = sorted(full.keys() & reduced.keys())
        delta = {}
        for field in ('categories', 'coverage', 'calls', 'seconds'):
            delta[field] = mean(average(reduced[s], field)-average(full[s], field) for s in seeds) if seeds else None
        result.append(dict(ablation=variant, seeds=seeds, delta=delta))
    return result
