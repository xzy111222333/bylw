"""Deterministic, label-free partition before module selection or route execution."""
import re
import unicodedata
from collections import Counter, defaultdict

from .corpus import digest


def normalized(value):
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', value).casefold())


def restrict(snapshot, units):
    ids = {u['record_id'] for u in units}
    snapshot['units'] = units
    for key in ('records', 'meta'):
        snapshot[key] = {rid: v for rid, v in snapshot[key].items() if rid in ids}
    linked = {u['deduction_group'] for u in units}
    snapshot['deductions'] = {k: v for k, v in snapshot['deductions'].items() if k in linked}
    snapshot['counts'].update(records=len(ids), files=len({u['file_id'] for u in units}),
                              units=len(units), deductions=len(snapshot['deductions']),
                              duplicates=len(ids)-len(set(snapshot['records'].values())))


def partition(snapshot, module):
    records, meta = snapshot['records'], snapshot['meta']
    parents = {rid:rid for rid in records}
    first = {}

    def root(rid):
        while parents[rid] != rid:
            parents[rid] = parents[parents[rid]]
            rid = parents[rid]
        return rid

    def link(rid, key):
        if key:
            other = first.setdefault(key, rid)
            parents[root(rid)] = root(other)

    for rid, text in records.items():
        link(rid, normalized(text))
    unique_records = len(set(records.values()))
    candidates = []
    for u in snapshot['units']:
        if u['status'] == 'candidate':
            key = normalized(u['text'])
            link(u['record_id'], key)
            candidates.append((u, key))

    # A shared clause can connect records transitively across batches and modules.
    # Assign whole components, never break them to meet an exact quota.
    groups = defaultdict(list)
    for rid in records:
        groups[root(rid)].append(rid)
    weights = defaultdict(Counter)
    seen = set()
    for u, key in candidates:
        rid = u['record_id']
        stratum = (u['module'], meta[rid]['batch'])
        if (stratum, rid) not in seen:
            weights[root(rid)][stratum] += 1
            seen.add((stratum, rid))
    totals = Counter()
    by_module = Counter()
    for weight in weights.values():
        totals.update(weight)
        by_module.update({m for m, _ in weight})
    targets = {s: max(1, round(n / 5)) if n > 1 else 0 for s, n in totals.items()}
    held, held_counts, held_modules = set(), Counter(), Counter()
    order = sorted(weights, key=lambda g: digest(sorted(records[rid] for rid in groups[g])))

    def reserve(g):
        modules = {m for m, _ in weights[g]}
        if any(held_modules[m] + 1 >= by_module[m] for m in modules):
            return
        held.add(g)
        held_modules.update(modules)
        held_counts.update(weights[g])

    for g in order:
        if all(held_counts[s] + n <= targets[s] for s, n in weights[g].items()):
            reserve(g)
    # Sparse batches may have one record each. Prefer a small intact component.
    for g in sorted(order, key=lambda k: sum(weights[k].values())):
        if any(not held_modules[m] for m, _ in weights[g]):
            reserve(g)

    selected = [u for u in snapshot['units'] if module == 'all' or u['module'] == module]
    selected_ids = {u['record_id'] for u in selected}
    hold_ids = {rid for rid in selected_ids if root(rid) in held}
    retained = [u for u in selected if u['record_id'] not in hold_ids]
    holdout, owners, duplicates = [], {}, {}
    strata = {s:dict(module=s[0], batch=s[1], records=totals[s], held_records=held_counts[s], build=0, holdout=0)
              for s in sorted(totals) if module == 'all' or s[0] == module}
    for u, key in candidates:
        if module != 'all' and u['module'] != module:
            continue
        rid = u['record_id']
        owner = owners.setdefault((u['module'], key), u['id'])
        if owner != u['id']:
            duplicates[u['id']] = owner
            u.update(status='excluded', reason='重复问题 · ' + owner)
            continue
        is_held = rid in hold_ids
        strata[u['module'], meta[rid]['batch']]['holdout' if is_held else 'build'] += 1
        if is_held:
            holdout.append({k:u[k] for k in ('id', 'record_id', 'module', 'text', 'start', 'end')})
    if not holdout or len(holdout) == len(owners):
        raise ValueError('无法隔离建类与留出问题，请增加不同评语或改用快速开发')
    allocation = [dict(group=g, split='holdout' if g in held else 'build', records=ids)
                  for g, members in groups.items() if (ids := [r for r in members if r in selected_ids])]
    build_records = {u['record_id'] for u in retained}
    build_keys = {key for u, key in candidates if u['record_id'] in build_records}
    held_keys = {key for u, key in candidates if u['record_id'] in hold_ids}
    overlap = dict(records=len(build_records & hold_ids), normalized_units=len(build_keys & held_keys),
                   components=len({root(rid) for rid in build_records} & held))
    if any(overlap.values()):
        raise ValueError('建类与留出集存在重叠')
    manifest = dict(protocol='record-clause-v1', target_percent=20, module=module,
                    source_hash=digest([records, meta]), source_records=len(records), unique_records=unique_records,
                    build=len(owners)-len(holdout), holdout=len(holdout), duplicates=len(duplicates),
                    strata=list(strata.values()), holdout_hash=digest(holdout), groups=allocation, overlap=overlap,
                    holdout_sources={rid:{k:meta[rid][k] for k in ('sheet','batch','row')} for rid in hold_ids},
                    duplicate_units=duplicates, build_ids=[u['id'] for u in retained if u['status']=='candidate'],
                    holdout_ids=[q['id'] for q in holdout])
    manifest['fingerprint'] = digest(manifest)
    restrict(snapshot, retained)
    snapshot['counts'].update(holdout=len(holdout), duplicate_units=len(duplicates))
    return manifest, holdout
