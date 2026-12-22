"""Experimental controls. One immutable job per variant; seeds are paired within a series."""
from itertools import product

from .runtime import ROUTES

POST = {'native':'原生', 'name':'规范名称', 'manual':'分类手册', 'revise':'证据修订'}
LEVEL = dict(zip(POST, ('L0', 'L1', 'L2', 'L3')))
PRESETS = {'custom':None, 'quick':['B1'], 'permissions':['B1'], 'stages':['B1'],
           'contribution':['B1'], 'ablation':['D1'], 'routes':list(ROUTES), 'uniform':list(ROUTES)}


def options(body):
    preset = body.get('preset', 'custom')
    if not isinstance(preset, str) or preset not in PRESETS:
        raise ValueError('未知实验方案')
    routes = PRESETS[preset] or body['routes']
    values = dict(preset=preset, routes=routes)
    for key in ('p1', 'p2'):
        value = body.get(key, False)
        if type(value) is not bool:
            raise ValueError(f'{key} 需要布尔值')
        values[key] = value if preset == 'custom' else False
    for key, choices in [('post', tuple(POST)), ('granularity', ('fixed','auto')),
                         ('duplicates', ('unique','raw')), ('sampling', ('diverse','first'))]:
        value = body.get(key, choices[0])
        if value not in choices:
            raise ValueError(f'{key} 选项无效')
        values[key] = value
    if preset != 'custom':
        values['post'] = 'manual' if preset == 'quick' else 'native'
    if preset == 'quick':
        values['granularity'] = 'auto'
    intervention = values['p1'] or values['p2'] or values['post'] != 'native'
    if intervention and not any(r[0] in 'AB' for r in routes):
        raise ValueError('自选介入仅适用于 A、B 路线')
    remote = preset != 'custom' or intervention or any(r[0] in 'CD' for r in routes)
    return values, remote


def variants(config):
    preset = config.get('preset')
    if preset == 'uniform':
        yield dict(config, variant='原生发现')
        yield dict(config, post='manual', reuse=True, blind_manual=True, variant='统一手册')
        return
    if preset == 'permissions':
        for post in POST:
            yield dict(config, post=post, variant=LEVEL[post]+' '+POST[post],
                       reuse=post != 'native')
    elif preset == 'stages':
        for a,b,c in product((False,True), repeat=3):
            code = ''.join(str(int(stage)) for stage in (a,b,c))
            yield dict(config, p1=a, p2=b, post='revise' if c else 'native', reuse=c,
                       variant='B1-'+code)
    elif preset == 'contribution':
        yield dict(config, post='manual', variant='语义分组')
        yield dict(config, post='manual', random_groups=True, reuse=True, variant='等规模随机分组')
        yield dict(config, routes=['C1'], variant='独立归纳')
    else:
        yield config


def effective(config, route):
    cfg = config.copy()
    if 'parent' not in cfg and not cfg.get('blind_manual'):
        if route.startswith('C'):
            cfg.update(p1=False, p2=False, post='autonomous')
        elif route == 'D1':
            mode = cfg['ablation']
            cfg.update(p1=mode != 'no_abstract', p2=mode != 'no_cluster',
                       post='manual' if mode == 'no_revision' else 'revise')
    return cfg


def intervention_record(cfg, metrics):
    post = cfg['post']
    stages = [p for p in ('P1','P2') if cfg[p.lower()]]
    if post == 'autonomous':
        stages.append('P4')
    elif post != 'native':
        stages.append('P3')
    level = 'L4' if post == 'autonomous' else LEVEL[post] if post != 'native' or not stages else '—'
    return dict(stages=stages or ['P0'], level=level, metrics=metrics, post=post,
                variant=cfg.get('variant',''), unique=metrics['unique'], seed=cfg['seed'])
