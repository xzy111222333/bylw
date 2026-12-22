"""Scope-local discovery, immutable derivative editions and full evidence expansion."""
import random
from collections import defaultdict

from .corpus import digest
from .protocol import intervention_record
from .runtime import FIELDS, read


def _compact(units, mode):
    buckets = defaultdict(list)
    for u in units:
        buckets[u['module'], u['text']].append(u['id'])
    if mode == 'raw':
        return units, {}, len(buckets)
    lookup = {u['id']:u for u in units}
    expansion = {ids[0]:ids for ids in buckets.values()}
    return [dict(lookup[key], frequency=len(ids)) for key,ids in expansion.items()], expansion, len(buckets)


def _expand(ctx, full, expansion):
    if not expansion or len(full) == len(ctx.units):
        return
    cards = read(ctx.folder/'categories.json')
    lookup = {}
    for c in cards:
        c['members'] = [member for uid in c['members'] for member in expansion[uid]]
    for m in read(ctx.folder/'memberships.json'):
        for uid in expansion[m['unit_id']]:
            lookup[uid] = dict(m, unit_id=uid)
    ctx.save('categories', cards)
    ctx.save('memberships', [lookup[u['id']] for u in full])


def _reuse(ctx, research):
    cfg = ctx.config
    if 'parent' in cfg:
        source = read(ctx.root/'source.json')
        research['parent'] = cfg['parent']
    else:
        root = ctx.root.parent/cfg['reuse_id']
        source = read(root/ctx.route/ctx.scope/'result.json')
        if source['state'] != 'succeeded':
            raise ValueError('父实验未生成可用划分')
        scope = int(ctx.scope.split('-')[0])
        parent_routes = ctx.config['routes']
        research['parent'] = dict(group_id=root.name, run_id=f'r{scope*len(parent_routes)+parent_routes.index(ctx.route)}', version=0)
        research['parent_calls'] = source['calls']
        if cfg.get('blind_manual'):
            research['discovery'] = {k:source['research'][k] for k in ('stages','level','partition_hash')}
        for key in ('pairs','constraints','conflicts','satisfaction','p1_count','p1_valid','chosen_k'):
            if key in source['research']['metrics']:
                ctx.metrics[key] = source['research']['metrics'][key]
    return source


def _derive(ctx, source):
    from .intervention import render_from
    original = source['categories']
    selected = {u['id'] for u in ctx.units}
    cards = [{**{k:c[k] for k in FIELDS}, 'members':[uid for uid in c['members'] if uid in selected]}
             for c in original]
    ctx.save('native', dict(route=ctx.route, parent=ctx.research['parent'], categories=original,
                            noise=[m['unit_id'] for m in source['memberships'] if m['status']=='noise']))
    if ctx.config.get('random_groups'):
        pool = [uid for c in cards for uid in c['members']]
        random.Random(ctx.seed).shuffle(pool)
        offset = 0
        for card in cards:
            size = len(card['members'])
            card['members'] = pool[offset:offset+size]
            offset += size
        # Never pass the semantic group's name or definition into the random arm.
        from .intervention import render
        result = render(ctx, [c['members'] for c in cards], [None]*len(cards))
    else:
        result = render_from(ctx, cards)
    ctx.publish(result)


def _preserve(ctx, source):
    original = source['categories']
    published = read(ctx.folder/'categories.json')
    if len(original) != len(published):
        raise ValueError('表达版本改变了类别数量')
    for old, new in zip(original, published):
        if set(old['members']) != set(new['members']):
            raise ValueError('表达版本改变了成员归属')
        if ctx.config['post']=='name' and any(old[k]!=new[k] for k in FIELDS if k!='name'):
            raise ValueError('命名版本改写了定义或边界')
        new['id'] = old['id']
        if 'parent_id' in old:
            new['parent_id'] = old['parent_id']
    domains = {} if ctx.config.get('blind_manual') else (source.get('research') or {}).get('metrics', {}).get('domains', {})
    if domains:
        ctx.metrics['domains'] = {new['name']:domains[old['name']] for old,new in zip(original,published)
                                  if old['name'] in domains}
    ctx.save('categories', published)
    ctx.save('memberships', source['memberships'])
    ctx.metrics['structure_locked'] = True


def execute_study(ctx, window, generate):
    from .discovery import discover, abstract_units
    from .intervention import render, render_from
    cfg = ctx.config
    full = ctx.units
    ctx.units, expansion, distinct = _compact(full, cfg['duplicates'])
    ctx.metrics = dict(unique=distinct, input_count=len(full), processed=len(ctx.units))
    ctx.research = intervention_record(cfg, ctx.metrics)
    ctx.check()
    source = None
    if 'parent' in cfg or cfg.get('reuse'):
        source = _reuse(ctx, ctx.research)
        _derive(ctx, source)
    elif ctx.route.startswith('C'):
        ctx.metrics['windows'] = 1 if ctx.route=='C1' and ctx.prompt=='panorama' else (len(ctx.units)+window-1)//window
        generate(ctx, window)
    elif ctx.route == 'D1' and ctx.ablation == 'no_cluster':
        # Retain D1 ledger keys even for the direct induction ablation.
        child = type(ctx)(ctx.root, ctx.route, cfg, abstract_units(ctx), ctx.db, ctx.provider, ctx.scope+'/direct')
        generate(child, window, direct=True)
        initial = read(child.folder/'categories.json')
        ctx.save('native', dict(route=ctx.route, ablation=ctx.ablation, categories=initial))
        ctx.publish(render_from(ctx, initial))
    else:
        groups, hints = discover(ctx)
        if not groups:
            raise ValueError('没有形成有效类别，请查看原始聚类记录')
        if cfg['preset']=='contribution':
            hints = [None]*len(groups)
        ctx.publish(render(ctx, groups, hints))
    _expand(ctx, full, expansion)
    if source and cfg['post'] != 'revise' and not cfg.get('random_groups'):
        _preserve(ctx, source)
    ctx.units = full
    output = read(ctx.folder/'categories.json')
    ctx.research['partition_hash'] = digest(sorted(sorted(c['members']) for c in output))
    path = ctx.folder/'intervention.json'
    if path.exists():
        trace = read(path)
        ctx.research['changes'] = trace.get('changes', [])
        ctx.metrics['described'] = len(trace['before']) if cfg['post'] != 'native' else 0
