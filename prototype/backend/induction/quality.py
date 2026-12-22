"""Read-only, label-free diagnostics. Scores are screening signals, not accuracy."""
import re
from collections import Counter, defaultdict
from itertools import combinations


_STATUS = re.compile(r'暂不评分|暂未评分|不予评分|无法评分|未提交|没有提交|未上传|未交作业|缺交|未上交|文件损坏|无法打开|打不开|^未交$|^满分$|^无问题$')
_MIXED = re.compile(r'混杂|混合了|包含.{0,4}类操作|多类操作|待辨析|缺乏占多数的共同特征')
_LABEL = dict(state='状态污染', evidence_gap='证据异常', mixed='疑似混杂', overlap='疑似重复',
              broad='疑似过宽', singleton='单例', fine='疑似过细', uncovered='未覆盖')


def _grams(text):
    clean = re.sub(r'[\W_]+', '', text.lower())
    return {clean[i:i+2] for i in range(len(clean)-1)}


def _dice(a, b):
    return 2 * len(a & b) / (len(a) + len(b)) if a and b else 0


def _pairs(cards):
    names = [c['name'].strip().lower() for c in cards]
    grams = [_grams(n) for n in names]
    rules = [_grams(c.get('definition', '') + c.get('include', '')) for c in cards]
    freq = Counter(g for group in rules for g in group)
    for group in rules:
        group.difference_update([g for g in group if freq[g] > max(2, len(cards)/2)])
    for i, j in combinations(range(len(cards)), 2):
        name = _dice(grams[i], grams[j])
        rule = _dice(rules[i], rules[j])
        if names[i] and names[i] == names[j]:
            yield cards[i], cards[j], '同名', 1
        elif name >= .65 or rule >= .55:
            yield cards[i], cards[j], '名称' if name >= rule else '定义与纳入条件', max(name, rule)


def _mix(card, examples):
    # Count each distinct text once; repeated templates must not hide unrelated members.
    terms = {uid: grams for text, uid in examples.items() if (grams := _grams(text))}
    if _MIXED.search(card['name'] + card.get('definition', '')):
        return '名称或定义提示多类操作', next(iter(terms), None)
    if len(terms) < 3:
        return None
    name = _grams(card['name'])
    freq = Counter(g for gs in terms.values() for g in gs)
    support = max(freq.values())
    outside = [uid for uid, gs in terms.items() if not name.intersection(gs)]
    if support * 3 <= len(terms) or (name and len(outside) >= .7*len(terms) and support < .6*len(terms)):
        return (f'{len(terms)} 条去重原文中，最高频双字仅覆盖 {support} 条，'
                f'{len(outside)} 条与类名无共同双字', next(iter(outside), next(iter(terms))))
    return None


def _percent(n, d):
    return round(100*n/d, 1) if d else None


def assess(run, snapshot):
    cards = run.get('categories', [])
    members = run.get('memberships', [])
    items = []
    if run.get('state', 'succeeded') not in ('succeeded', 'completed', 'partial') or not (cards or members):
        return dict(score=None, parts={}, items=items)
    units = {u['id']: u for u in snapshot['units']}
    scope = {uid for uid, u in units.items() if u.get('status') in ('candidate', 'confirmed')
             and run.get('module') in (None, 'all', 'ALL', u.get('module'))}
    records = snapshot.get('records', {})
    by_id = {c['id']: c for c in cards}
    owners = defaultdict(list)
    for card in cards:
        for uid in card['members']:
            owners[uid].append(card['id'])
    by_unit = defaultdict(list)
    for m in members:
        by_unit[m['unit_id']].append(m)

    def add(kind, priority, detail, card=None, uid=None, **extra):
        items.append(dict(id=f'{kind}-{len(items)}', type=kind, label=_LABEL[kind], priority=priority,
                          detail=detail, categoryId=card['id'] if card else None,
                          categoryName=card['name'] if card else '', unitId=uid, **extra))

    assigned, invalid, pollution = set(), set(), defaultdict(list)
    placed = 0
    referenced = set(by_unit) | set(owners)
    checked = scope | referenced
    for uid in sorted(checked, key=str):
        u = units.get(uid, {})
        rows = by_unit.get(uid, [])
        m = rows[0] if rows else {}
        ids = owners.get(uid, [])
        card = by_id.get(m.get('category_id'))
        ok = m.get('status') == 'assigned' and card and ids == [card['id']] and len(rows) == 1
        if ok and uid in scope:
            assigned.add(uid)
        elif uid in scope:
            noise = m.get('status') == 'noise'
            add('uncovered', 'low', '聚类标记为噪声' if noise else '未分配到有效类别', uid=uid,
                status='noise' if noise else 'uncovered')
        if not card and ids:
            card = by_id[ids[0]]
        if ids or m.get('status') == 'assigned':
            placed += 1
            if uid not in scope or _STATUS.search(u.get('text', '').strip()):
                pollution[card['id'] if card else None].append(uid)
        full = records.get(u.get('record_id'))
        start, end = u.get('start'), u.get('end')
        if len(rows) > 1 or (not ok and (ids or m.get('category_id') or m.get('status') == 'assigned')):
            error = '归属表重复或与成员清单不一致'
        elif not (isinstance(full, str) and type(start) is int and type(end) is int and
                  0 <= start < end <= len(full) and full[start:end] == u.get('text')):
            error = '完整评语缺失或码点区间与原文不符'
        elif rows and m.get('evidence') != u.get('text'):
            error = '归属证据缺失或与快照不符'
        else:
            continue
        invalid.add(uid)
        add('evidence_gap', 'high', error, card, uid)
    for cid, ids in pollution.items():
        add('state', 'high', f'{len(ids)} 条含提交、评分、文件状态或不属于建类范围', by_id.get(cid), ids[0], count=len(ids))

    mixed, granular, duplicate = set(), set(), set()
    parents = {c.get('parent_id') for c in cards}
    leaves = [c for c in cards if c['members'] or c['id'] not in parents]
    for c in leaves:
        ids = c['members']
        n = len(ids)
        if not n:
            add('evidence_gap', 'high', '没有关联原文问题', c)
            granular.add(c['id'])
            continue
        examples = {units[uid]['text']: uid for uid in ids if units.get(uid, {}).get('text')}
        reason = _mix(c, examples)
        if reason:
            detail, example = reason
            add('mixed', 'high', detail, c, example, count=n, unique=len(examples))
            mixed.add(c['id'])
        if n >= 4 and assigned and n*2 >= len(assigned):
            add('broad', 'high' if reason else 'medium', f'{n} / {len(assigned)} 条已归类问题集中于此', c, ids[0])
            granular.add(c['id'])
        elif n == 1:
            add('singleton', 'low', '仅 1 条问题支持', c, ids[0])
            granular.add(c['id'])
        elif len(examples) == 1 or (n == 2 and len({units.get(i, {}).get('record_id') for i in ids}) == 1):
            add('fine', 'medium', f'{n} 条问题仅有一种文本或来自同一评语', c, ids[0])
            granular.add(c['id'])
    for c, peer, field, similarity in _pairs(leaves):
        duplicate.update((c['id'], peer['id']))
        add('overlap', 'high' if similarity >= .85 else 'medium',
            f'与「{peer["name"]}」{field}重合度 {similarity:.0%}', c,
            peerCategoryId=peer['id'], peerCategoryName=peer['name'], similarity=round(similarity*100))

    parts = dict(coverage=_percent(len(assigned), len(scope)),
                 evidence=_percent(len(checked)-len(invalid), len(checked)),
                 purity=_percent(sum(uid in assigned for c in leaves if c['id'] not in mixed for uid in c['members']), len(assigned)),
                 state=_percent(placed-sum(map(len, pollution.values())), placed),
                 granularity=_percent(len(leaves)-len(granular), len(leaves)),
                 distinct=_percent(len(leaves)-len(duplicate), len(leaves)))
    score = round(sum(parts.values()) / len(parts), 1) if None not in parts.values() else None
    # Rank actionable findings before secondary symptoms, with at most one prompt per category.
    items.sort(key=lambda x: (('high', 'medium', 'low').index(x['priority']),
                              x['type'] == 'broad', -x.get('count', 1)))
    chosen = {}
    for item in items:
        key = item['categoryId'] or item['unitId']
        item['review'] = item['priority'] == 'high' and len(chosen) < 5 and key not in chosen
        if item['review']:
            chosen[key] = item
        elif key in chosen and chosen[key]['type'] == 'mixed' and item['type'] == 'state':
            chosen[key]['detail'] += '；' + item['detail']
            chosen[key]['unitId'] = item['unitId']
    return dict(score=score, parts=parts, items=items)
