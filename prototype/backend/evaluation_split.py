from collections import Counter, defaultdict
from hashlib import sha256
import re
import unicodedata


def _groups(rows):
    parent = {}
    aliases = {}
    postings = defaultdict(list)
    sizes = {}

    def root(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    def join(a, b):
        a, b = root(a), root(b)
        parent[max(a, b)] = min(a, b)

    for row in rows:
        key = row['id']
        if key in parent or not key.strip():
            raise ValueError('样本编号为空或重复。')
        parent[key] = key
        text = unicodedata.normalize('NFKC', row['text']).casefold()
        text = re.sub(r'\d+', '#', re.sub(r'[\W_]+', '', text)) or text.strip()
        for field in ('duplicate_group', 'near_duplicate_group', 'comment_id'):
            value = row.get(field)
            if value is not None:
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f'{field} 必须是非空字符串。')
                namespace = 'comment' if field == 'comment_id' else 'group'
                join(key, aliases.setdefault((namespace, value.strip()), key))
        representative = aliases.setdefault(('text', text), key)
        if representative != key:
            join(key, representative)
            continue
        grams = {text[i:i+2] for i in range(len(text)-1)}
        sizes[key] = len(grams)
        overlaps = Counter()
        for gram in grams:
            overlaps.update(postings[gram])
            postings[gram].append(key)
        for other, overlap in overlaps.items():
            if 5 * overlap >= 4 * (len(grams) + sizes[other] - overlap):
                join(key, other)
    return {key: root(key) for key in parent}


def partition_rows(rows, seed, *, synthetic=False):
    groups = _groups(rows)
    unique = set(groups.values())
    if synthetic:
        selected = unique
        strategy = 'synthetic-only'
    elif any('split' in row for row in rows):
        if any(row.get('split') not in ('development', 'holdout') for row in rows):
            raise ValueError('每行 split 必须为 development 或 holdout。')
        selected = {groups[r['id']] for r in rows if r['split'] == 'holdout'}
        if any(groups[r['id']] in selected and r['split'] != 'holdout' for r in rows):
            raise ValueError('存在跨区重复、近重复或同源样本。')
        strategy = 'provided-fixed-split'
    else:
        if len(unique) < 2:
            raise ValueError('自动留出至少需要两个不同样本组。')
        ordered = sorted(unique, key=lambda k: sha256(f'{seed}:{k}'.encode()).digest())
        selected = set(ordered[:max(1, round(len(ordered) / 5))])
        strategy = 'group-holdout-20pct'
    if not selected:
        raise ValueError('留出区没有样本。')
    holdout = [r for r in rows if groups[r['id']] in selected]
    manifest = dict(strategy=strategy, seed=seed, group_by_id=groups,
                    similarity='NFKC-casefold-alnum-number-mask/bigram-Jaccard>=0.80',
                    development_groups=len(unique) - len(selected), holdout_groups=len(selected),
                    development_count=len(rows)-len(holdout), holdout_ids=[r['id'] for r in holdout])
    return holdout, manifest


def check_partitions(train, predict):
    rows = [dict(r, split='development') for r in train]
    rows.extend(dict(r, split='holdout') for r in predict)
    return partition_rows(rows, None)[1]
