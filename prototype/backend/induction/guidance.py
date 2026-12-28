"""Evidence-only P1 phrases and P2 selection among locally fitted partitions."""
from __future__ import annotations

import numpy as np
from sklearn.cluster import HDBSCAN
from sklearn.metrics import silhouette_score
from sklearn.metrics.pairwise import cosine_distances

from .local_cards import surface
from .prompts import P1_INSTRUCTION, P2_CRITERIA


def phrases(ctx, units):
    behavior = ctx.axis == 'behavior'
    task = ('提炼偏差谓词和错误表现，弱化软件对象。' if behavior else
            '提炼操作对象、属性和操作意图，弱化题号、具体数值与错误措辞。')
    instruction = task + P1_INSTRUCTION
    rows = []
    ctx.metrics.update(p1_count=0, p1_valid=0)
    size = min(64, ctx.config.get('batch', 15))
    for start in range(0, len(units), size):
        ctx.check()
        batch = units[start:start + size]
        items = [dict(id=u['id'], text=u['text']) for u in batch]
        if behavior:
            for item in items:
                item['predicate'] = surface(item['text'], ctx.axis)
        stage = f'p1_{start}'
        result = ctx.ask(stage, instruction, {'units': items}).get('phrases')

        def check(value):
            if not isinstance(value, list) or len(value) != len(batch):
                raise ValueError('P1 短语数量与原文不符')
            # 按原文编号对齐，模型偶发乱序不影响结果；编号必须与输入集合完全一致。
            by_id = {}
            for row in value:
                if (not isinstance(row, dict) or set(row) != {'id', 'phrase'}
                        or not isinstance(row['phrase'], str) or len(row['phrase']) > 100
                        or row['id'] in by_id):
                    raise ValueError('P1 短语或原文编号不合法')
                by_id[row['id']] = row['phrase'].strip()
            if by_id.keys() != {u['id'] for u in batch}:
                raise ValueError('P1 短语或原文编号不合法')
            return by_id

        try:
            by_id = check(result)
        except ValueError as error:
            if not getattr(ctx, 'config', {}).get('repair_cards'):
                raise
            result = ctx.ask(stage + '_repair',
                             instruction + '\n上次输出无效：' + str(error) +
                             '。请逐条核对输入ID，每个ID恰好一次，不得改写或替换编号。',
                             {'units': items, 'rejected': result, 'error': str(error)}).get('phrases')
            try:
                by_id = check(result)
            except ValueError:
                # 二次修复仍有缺失：缺项按“无可用短语”处理，绝不借用其他 ID 的短语。
                if not isinstance(result, list):
                    raise
                by_id = {row['id']: row['phrase'].strip() for row in result
                         if isinstance(row, dict) and set(row) == {'id', 'phrase'}
                         and isinstance(row['phrase'], str) and len(row['phrase']) <= 100}
                by_id = {u['id']: by_id.get(u['id'], '') for u in batch}
        for unit in batch:
            rows.append(dict(id=unit['id'], phrase=by_id[unit['id']]))
            ctx.metrics['p1_valid'] += bool(rows[-1]['phrase'])
        ctx.metrics['p1_count'] = len(rows)
    return rows


def settings(ctx, n, limit):
    """Fixed K stays fixed under P2; search initializations instead of changing K."""
    auto = ctx.config['granularity'] == 'auto'
    guide = ctx.config['p2']
    if ctx.route == 'B2':
        base = max(2, min(10, n // 8))
        sizes = [base, max(2, base // 2), min(n // 2, base * 2)] if auto else [base]
        options = [dict(min_cluster_size=k, cluster_selection_method='eom') for k in dict.fromkeys(sizes) if k >= 2]
        if auto or guide:
            options.append(dict(min_cluster_size=base, cluster_selection_method='leaf'))
            if n >= 6:
                options.append(dict(min_cluster_size=base, cluster_selection_method='eom', min_samples=2))
        return options
    if not auto:
        ks = [min(ctx.k, limit)]
    else:
        # Sample a geometric neighbourhood, bounded independently of the fixed K control.
        center = min(32, max(2, round(n ** .5)))
        cap = min(limit, max(2, n // 2), 48)
        ks = sorted({min(cap, max(2, round(center * factor))) for factor in (.5, 1, 1.5, 2)})
        if n <= 5 and limit >= 2:
            ks.insert(0, 1)
    seeds = [ctx.seed]
    if guide and len(ks) == 1 and 1 < ks[0] < n:
        seeds.extend([ctx.seed + 1, ctx.seed + 2])
    return [dict(k=k, seed=seed) for k in ks for seed in seeds]


def _statistics(labels, sample, distances):
    covered = labels[labels >= 0]
    sizes = np.bincount(covered)
    count = len(covered)
    coverage = count / len(labels)
    dominant = int(sizes.max()) / count if count else 0
    singletons = int(np.sum(sizes == 1)) / count if count else 0
    subset = labels[sample]
    keep = subset >= 0
    subset = subset[keep]
    silhouette = None
    if 1 < len(np.unique(subset)) < len(subset):
        matrix = distances if keep.all() else distances[np.ix_(keep, keep)]
        silhouette = float(silhouette_score(matrix, subset, metric='precomputed'))
    quality = coverage * (1 + (silhouette or 0) - .5 * max(0, dominant - .4) - .4 * singletons)
    return dict(effective_k=int(np.count_nonzero(sizes)), coverage=coverage, dominant=dominant,
                singletons=singletons, silhouette=silhouette, statistical_score=quality)


def _consensus(ctx, candidates, sample, distances, native):
    """Each view gets one vote. Noise abstains, and unlike pairs cannot swamp like pairs."""
    views = native['consensus_views']
    size = max(2, min(10, len(sample) // 8))
    density = HDBSCAN(min_cluster_size=size, min_samples=2, metric='precomputed', copy=False)
    labels = (density.fit_predict(distances.astype(float, copy=True)) if len(sample) >= 4
              else np.full(len(sample), -1))
    views['density'] = labels.tolist()
    native['density_parameters'] = dict(min_cluster_size=size, min_samples=2, metric='cosine',
                                        algorithm='sklearn.HDBSCAN', scope='sample')
    left, right = np.triu_indices(len(sample), 1)
    together = np.zeros(len(left), dtype=np.int8)
    votes = np.zeros_like(together)
    for values in views.values():
        values = np.asarray(values)
        valid = (values[left] >= 0) & (values[right] >= 0)
        votes += valid
        together += valid & (values[left] == values[right])
    same = (votes >= 2) & (together == votes)
    apart = (votes >= 2) & (together == 0)
    disputed = (together > 0) & (together < votes)
    ctx.metrics.update(consensus_same=int(same.sum()), consensus_different=int(apart.sum()),
                       view_disputes=int(disputed.sum()), density_noise=int(np.sum(labels < 0)))
    for candidate in candidates:
        values = candidate['labels'][sample]
        match = values[left] == values[right]
        agreement = []
        if same.any():
            agreement.append(match[same].mean())
        if apart.any():
            agreement.append(1 - match[apart].mean())
        candidate['consensus'] = float(np.mean(agreement)) if agreement else None
    return disputed


def _disputed(candidates, sample, distances, priority=None):
    # A noise label is neither a shared class nor evidence of separation.
    left, right = np.triu_indices(len(sample), 1)
    together = np.zeros(len(left), dtype=int)
    votes = np.zeros_like(together)
    for candidate in candidates:
        labels = candidate['labels'][sample]
        valid = (labels[left] >= 0) & (labels[right] >= 0)
        votes += valid
        together += valid & (labels[left] == labels[right])
    disputed = np.flatnonzero((together > 0) & (together < votes))
    split = np.abs(together[disputed] / votes[disputed] - .5)
    keys = [distances[left[disputed], right[disputed]], split]
    if priority is not None:
        keys.append(~priority[disputed])
    order = np.lexsort(keys)
    seen, chosen = set(), []
    for i in disputed[order]:
        a, b = int(sample[left[i]]), int(sample[right[i]])
        if a in seen and b in seen:
            continue
        seen.update((a, b))
        chosen.append((a, b))
        if len(chosen) == 24:
            break
    return chosen


def _judge(ctx, units, pairs):
    criteria = ('两条评语是否描述同一种偏差表现，不因软件对象不同而拆分。' if ctx.axis == 'behavior' else
                '两条评语能否用同一项操作演示和纠正策略教学，不因参数值或题号不同而拆分。')
    instruction = criteria + P2_CRITERIA
    judgments = []
    for start in range(0, len(pairs), 12):
        ctx.check()
        batch = [dict(pair=i, left=units[a]['text'], right=units[b]['text'])
                 for i, (a, b) in enumerate(pairs[start:start + 12], start)]
        rows = ctx.ask(f'p2_{start}', instruction, {'pairs': batch}).get('relations')
        if not isinstance(rows, list) or len(rows) != len(batch):
            raise ValueError('P2 关系数量与问题对不符')
        for item, row in zip(batch, rows):
            if (not isinstance(row, dict) or set(row) != {'pair', 'relation', 'reason'}
                    or type(row['pair']) is not int or row['pair'] != item['pair']
                    or row['relation'] not in ('same', 'different', 'unsure')
                    or not isinstance(row['reason'], str) or not row['reason'].strip()):
                raise ValueError('P2 问题对编号、关系或依据不合法')
            a, b = pairs[item['pair']]
            judgments.append(dict(row, left=units[a]['id'], right=units[b]['id']))
        ctx.metrics['pairs'] = len(judgments)
    return judgments


def select(ctx, units, x, candidates, native):
    ctx.check()
    n = len(units)
    sample = np.arange(n) if n <= 512 else np.random.default_rng(ctx.seed).choice(n, 512, replace=False)
    distances = cosine_distances(x[sample])
    views = native.get('consensus_views')
    priority = None
    if views:
        for name, labels in views.items():
            views[name] = labels[sample].tolist()
        priority = _consensus(ctx, candidates, sample, distances, native)
    pairs = _disputed(candidates, sample, distances, priority) if ctx.config['p2'] and len(candidates) > 1 else []
    judgments = _judge(ctx, units, pairs)
    if views:
        positions = {int(index): i for i, index in enumerate(sample)}
        for row, (a, b) in zip(judgments, pairs):
            votes = {}
            for name, values in views.items():
                left, right = values[positions[a]], values[positions[b]]
                votes[name] = 'abstain' if min(left, right) < 0 else 'same' if left == right else 'different'
            row['votes'] = votes
        ctx.metrics['view_pairs'] = sum({'same', 'different'} <= set(row['votes'].values()) for row in judgments)
    valid = [row['pair'] for row in judgments if row['relation'] != 'unsure']
    for candidate in candidates:
        ctx.check()
        labels = candidate['labels']
        candidate.update(_statistics(labels, sample, distances))
        conflicts = []
        for i in valid:
            a, b = pairs[i]
            if min(labels[a], labels[b]) < 0 or (labels[a] == labels[b]) != (judgments[i]['relation'] == 'same'):
                conflicts.append(i)
        satisfaction = 1 - len(conflicts) / len(valid) if valid else None
        local = candidate['statistical_score'] + (candidate.get('consensus') or 0)
        candidate.update(conflicts=conflicts, satisfaction=satisfaction, local_score=local,
                         score=local + (satisfaction or 0))
    # Preserve all-noise runs in the trace but never prefer one to a usable partition.
    usable = [i for i, candidate in enumerate(candidates) if candidate['effective_k']] or [0]
    baseline = max(usable, key=lambda i: candidates[i]['statistical_score'])
    local_choice = max(usable, key=lambda i: candidates[i]['local_score'])
    chosen = max(usable, key=lambda i: (candidates[i]['score'], candidates[i]['local_score']))
    winner = candidates[chosen]
    native.update(candidates=[dict(c, labels=c['labels'].tolist()) for c in candidates],
                  sample=[units[i]['id'] for i in sample], relations=judgments,
                  statistical_choice=baseline, chosen=chosen,
                  selection_rule='coverage*(1+cosine silhouette (undefined=0)-0.5*max(0,dominant-0.4)-0.4*singleton share) + satisfaction if judged; noise fails constraints')
    if views:
        native['selection_rule'] += ' + mean agreement on unanimous same/different pairs with >=2 votes; noise abstains'
        native['consensus_choice'] = local_choice
        ctx.metrics.update(consensus=winner['consensus'], consensus_changed=local_choice != baseline)
    ctx.metrics.update(chosen_k=winner['effective_k'], constraints=len(valid), conflicts=len(winner['conflicts']),
                       conflict_rate=len(winner['conflicts']) / len(valid) if valid else None,
                       satisfaction=winner['satisfaction'], candidates=len(candidates), p2_changed=chosen != local_choice)
    return chosen
