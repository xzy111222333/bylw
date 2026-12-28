"""Post-discovery permissions. Only structural revision may change ownership."""
from collections import Counter
from itertools import combinations
from math import sqrt

from .local_cards import describe, surface
from .partition import normalized
from .runtime import Context, FIELDS


from .prompts import MANUAL as _MANUAL, FIELDS_JSON as _FIELDS


def _tokens(text):
    text = normalized(text)
    return sorted({text[i:i+2] for i in range(len(text)-1)}) or [text]


def _samples(ctx, cards, hints, index):
    first = ctx.config['sampling'] == 'first'
    packs = []
    if not first:
        tokens = {uid: _tokens(surface(index[uid]['text'], ctx.axis)) for c in cards for uid in c['members']}
        centers = []
        for c in cards:
            weights = Counter(t for uid in c['members'] for t in tokens[uid])
            norm = sqrt(sum(v*v for v in weights.values()))
            centers.append({k:v/norm for k,v in weights.items()})

        def score(i, uid):
            return sum(centers[i].get(t, 0) for t in tokens[uid]) / sqrt(len(tokens[uid]))

    for i, (card, hint) in enumerate(zip(cards, hints, strict=True)):
        ids = card['members']
        pack = dict(group=i, size=len(ids), hint=hint, **{k:card[k] for k in FIELDS})
        if first:
            chosen = dict.fromkeys(ids[:8], 'first')
        else:
            ranked = sorted(ids, key=lambda uid: score(i, uid), reverse=True)
            chosen = {ranked[0]:'center'}
            chosen.setdefault(max(ids, key=lambda uid: index[uid].get('frequency', 1)), 'frequent')
            chosen.setdefault(ranked[-1], 'edge')
            if len(cards) > 1:
                def overlap(j):
                    return sum(v * centers[j].get(k, 0) for k,v in centers[i].items())
                j = max((j for j in range(len(cards)) if i != j), key=overlap)
                near = max(cards[j]['members'], key=lambda uid: score(i, uid))
                pack['neighbor'] = dict(group=j, name=cards[j]['name'], evidence=index[near])
                chosen.setdefault(max(ids, key=lambda uid: score(j, uid)), 'boundary')
            seen = {index[uid]['text'] for uid in chosen}
            for uid in ranked:
                if len(chosen) >= 8:
                    break
                if index[uid]['text'] not in seen:
                    chosen[uid] = 'representative'
                    seen.add(index[uid]['text'])
        pack['examples'] = [dict(index[uid], role=role) for uid, role in chosen.items()]
        packs.append(pack)
    return packs


def _response(ctx, stage, instruction, data, key):
    answer = ctx.ask(stage, instruction, data)
    if set(answer) != {key} or not isinstance(answer[key], list):
        raise ValueError(f'{stage}: 返回结构越权或缺少 {key}')
    return answer[key]


def _indexed(rows, batch, fields):
    by_id = {}
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {'group', *fields} or type(row['group']) is not int
                or row['group'] in by_id or any(not _text(row[k]) for k in fields)):
            raise ValueError('越权字段、重复组号或内容为空')
        by_id[row['group']] = {k:row[k].strip() for k in fields}
    if by_id.keys() != {item['group'] for item in batch}:
        raise ValueError('不得新增或遗漏组号')
    return by_id


def _text(x):
    return isinstance(x, str) and bool(x.strip())


def _express(ctx, cards, packs, post):
    fields = ('name',) if post == 'name' else FIELDS
    task = ('仅将名称规范为简短、可迁移的教学概念，不要复制原文或堆砌关键词。' if post == 'name' else _MANUAL)
    schema = '"name":"名称"' if post == 'name' else _FIELDS
    if post == 'final' or ctx.config.get('blind_manual'):
        # After a split, the old name and boundaries may describe members now owned by a sibling.
        packs = [dict(group=p['group'], size=p['size'], examples=p['examples']) for p in packs]
        task += '仅依据本组现有原文重写，禁止用相邻类、历史类别或其他组的证据补全。'
    instruction = (task + '每组一个不同名，核对已有类别避免重名，不能拆合、移动成员或遗漏组。neighbor仅作对照。'
                   '只返回 {"cards":[{"group":0,' + schema + '}]}，group 沿用输入整数。')
    result = []
    for start in range(0, len(packs), 10):
        batch = packs[start:start+10]
        stage = f'p3_{post}_{start}'
        data = dict(groups=batch, used_names=[c['name'] for c in result])
        rows = _response(ctx, stage, instruction, data, 'cards')
        try:
            updates = _indexed(rows, batch, fields)
        except ValueError as error:
            if not ctx.config.get('repair_edits'):
                raise
            rows = _response(ctx, stage + '_repair',
                             instruction + '上次输出无效：' + str(error) + '。请按输入组号逐组返回，不增不减。',
                             dict(data, rejected=rows, error=str(error)), 'cards')
            updates = _indexed(rows, batch, fields)
        names = [c['name'] for c in result] + [updates[p['group']]['name'] for p in batch]
        if len(names) != len(set(names)):
            if not ctx.config.get('repair_edits'):
                raise ValueError('重名类别')
            rows = _response(ctx, stage + '_repair',
                             instruction + '上次命名与已有或其他组重名，必须改用互不相同的名称。',
                             dict(data, rejected=rows, error='重名类别'), 'cards')
            updates = _indexed(rows, batch, fields)
            names = [c['name'] for c in result] + [updates[p['group']]['name'] for p in batch]
            if len(names) != len(set(names)):
                raise ValueError('重名类别')
        result.extend(dict(cards[p['group']], **updates[p['group']]) for p in batch)
    Context.validate(result, ctx.units)
    return result


def _ids(ids, allowed):
    return (isinstance(ids, list) and ids and all(_text(uid) and uid in allowed for uid in ids)
            and len(ids) == len(set(ids)))


def _catalog(cards):
    return [dict(group=i, **{k:c[k] for k in FIELDS}) for i,c in enumerate(cards)]


def _adjust(ctx, cards, index, changes):
    # Read each original member once. Only that batch's members can be moved or
    # carved out; taking the last member of a class is reserved for whole merges.
    owners = {uid:i for i,c in enumerate(cards) for uid in c['members']}
    order = list(owners)
    instruction = (_MANUAL + '逐条核对本批原文与现有类别。只调整有直接证据的错分或混杂，保留有独立教学意义的少数项。'
                   '只返回 {"changes":[{"members":["本批原文ID"],"to":1,"reason":"原文依据"}]}。'
                   'to 为现有目标组号（调整归属），或新类别对象 {' + _FIELDS + '}（从一个现有组拆出）。'
                   '每项成员来自同一组，不能重复、清空来源或引用本批以外的原文。整组合并留到下一阶段。'
                   '拆分也必须在to外与members同级写reason。新类别名称不可与现有或本批其他新类重名，已有对应类时直接用目标组号。逐组检查：若一次操作演示不能共同纠正，'
                   '即使同一作业或对象也必须拆分；仅工具参数值不同而操作一致则不拆。无变化返回空数组。')
    size = min(ctx.batch, 80)
    for start in range(0, len(order), size):
        batch = order[start:start+size]
        categories = (_catalog(cards) if len(cards) <= 48 else
                      [dict(group=i, name=c['name'], definition=c['definition']) for i,c in enumerate(cards)])
        aliases = {f'U{i}': uid for i, uid in enumerate(batch, 1)}
        data = dict(categories=categories, units=[dict(index[uid], id=key, group=owners[uid])
                                                  for key, uid in aliases.items()])
        stage = f'p3_adjust_{start}'
        edits = _response(ctx, stage, instruction, data, 'changes')
        if edits:
            # Validate the entire batch before committing. A correction cannot inherit partial moves.
            try:
                planned = _plan_adjustments(cards, owners, aliases, edits)
                Context.validate(planned[0], ctx.units)
            except ValueError as error:
                if not ctx.config.get('repair_edits'):
                    raise
                edits = _response(ctx, stage + '_repair', instruction + '上次整批被拒绝。根据错误修正后返回完整操作列表。每组至少保留一条，不可凭空补证。',
                                  dict(data, rejected=edits, error=str(error)), 'changes')
                planned = _plan_adjustments(cards, owners, aliases, edits)
                Context.validate(planned[0], ctx.units)
            cards[:], applied = planned
            changes.extend(applied)


def _plan_adjustments(cards, owners, aliases, edits):
    cards = cards.copy()
    changes = []
    available = set(aliases)
    for edit in edits:
        if (not isinstance(edit, dict) or set(edit) != {'members','to','reason'} or not _text(edit['reason'])
                or not _ids(edit['members'], available)):
            raise ValueError('调整必须引用本批未使用的原文并说明依据')
        ids, target = [aliases[key] for key in edit['members']], edit['to']
        sources = {owners[uid] for uid in ids}
        if len(sources) != 1:
            raise ValueError('一次调整只能来自一个组')
        source = sources.pop()
        if isinstance(target, dict) and set(target) == set(FIELDS):
            cards.append(dict(target, members=[]))
            dest, kind = len(cards)-1, 'split'
        elif type(target) is int and 0 <= target < len(cards):
            if target == source:
                # 模型把“已在目标组”重述为一次移动；按无操作处理，不打断整批修订。
                available.difference_update(edit['members'])
                continue
            dest, kind = target, 'move'
        else:
            raise ValueError('调整目标不合法')
        selected = set(ids)
        remaining = [uid for uid in cards[source]['members'] if uid not in selected]
        if not remaining:
            raise ValueError(f'不能清空来源类别 {source}，请保留至少一项供终审重命名')
        cards[source] = dict(cards[source], members=remaining)
        cards[dest] = dict(cards[dest], members=cards[dest]['members'] + ids)
        available.difference_update(edit['members'])
        changes.append(dict(edit, members=ids, kind=kind, source=cards[source]['name']))
    return cards, changes


def _merge(ctx, cards, index, changes):
    if len(cards) < 2:
        return cards
    packs = _samples(ctx, cards, [None]*len(cards), index)
    # Names/definitions still refer to pre-split groups. Compare current evidence, not stale summaries.
    catalog = [dict(group=p['group'], size=p['size'], examples=p['examples']) for p in packs]
    instruction = (_MANUAL + '跨批查重。仅在操作和边界确实等价时整组合并，不以词面相近代替判断。'
                   '逐组比较原文。任何组号在整个合并清单最多出现一次；同义的多组写成一个合并项。'
                   '只返回 {"merges":[{"groups":[0,1],"evidence":["各来源至少一个示例ID"],'
                   '"reason":"依据",' + _FIELDS + '}]}。组号不可重复，无合并则空数组。')
    # Compare blocks in pairs rather than leaving isolated seams between windows.
    blocks = [catalog[i:i+24] for i in range(0, len(catalog), 24)]
    windows = combinations(blocks, 2) if len(blocks) > 1 else [blocks]
    used, merged = set(), []
    for n, window in enumerate(windows):
        batch = {c['group']:c for block in window for c in block if c['group'] not in used}
        if len(batch) < 2:
            continue
        stage = f'p3_merge_{n}' if len(blocks) > 2 else 'p3_merge'
        data = dict(categories=list(batch.values()))
        edits = _response(ctx, stage, instruction, data, 'merges')
        try:
            additions, updates = _merge_edits(cards, batch, edits)
        except ValueError as error:
            if not ctx.config.get('repair_edits'):
                raise
            edits = _response(ctx, stage + '_repair', instruction + '整批被拒绝，请修正冲突后返回完整清单。',
                              dict(data, rejected=edits, error=str(error)), 'merges')
            additions, updates = _merge_edits(cards, batch, edits)
        merged.extend(additions)
        changes.extend(updates)
        used.update(i for edit in updates for i in edit['groups'])
    return [c for i,c in enumerate(cards) if i not in used] + merged


def _merge_edits(cards, batch, edits):
    used, merged, changes = set(), [], []
    for edit in edits:
        if (not isinstance(edit, dict) or set(edit) != {'groups','reason','evidence',*FIELDS}
                or not _text(edit['reason']) or not isinstance(edit['groups'], list) or len(edit['groups']) < 2):
            raise ValueError('合并字段或来源不合法')
        examples, members = {}, []
        for i in edit['groups']:
            if type(i) is not int or i not in batch or i in used:
                raise ValueError('合并组号重复或越界')
            used.add(i)
            examples.update({u['id']:i for u in batch[i]['examples']})
            members.extend(cards[i]['members'])
        if not _ids(edit['evidence'], examples) or {examples[uid] for uid in edit['evidence']} != set(edit['groups']):
            raise ValueError('合并必须引用每个来源组展示的原文')
        merged.append(dict(members=members, **{k:edit[k] for k in FIELDS}))
        changes.append(dict(kind='merge', **edit))
    return merged, changes


def _domains(ctx, cards):
    domains = {}
    catalog = _catalog(cards)
    for start in range(0, len(catalog), 32):
        batch = catalog[start:start+32]
        data = dict(categories=batch, previous=domains.copy())
        stage = f'p3_domains_{start}'
        instruction = ('仅整理上位领域，将同一教学领域的类别置于同一简短领域名下。'
                       '勿改变任何类别或成员。每组一次，只返回 {"domains":[{"group":0,"domain":"上位领域"}]}。')
        rows = _response(ctx, stage, instruction, data, 'domains')
        try:
            indexed = _indexed(rows, batch, ('domain',))
        except ValueError as error:
            if not ctx.config.get('repair_edits'):
                raise
            rows = _response(ctx, stage + '_repair',
                             instruction + '上次输出无效：' + str(error) + '。请按输入组号逐组返回，不增不减。',
                             dict(data, rejected=rows, error=str(error)), 'domains')
            indexed = _indexed(rows, batch, ('domain',))
        for i, row in indexed.items():
            domains[cards[i]['name']] = row['domain']
    return domains


def _render(ctx, cards, hints):
    Context.validate(cards, ctx.units)
    post = ctx.config['post']
    trace = dict(post=post, before=cards, changes=[])
    if post == 'native':
        ctx.save('intervention', trace)
        return cards
    if post not in ('name', 'manual', 'revise'):
        raise ValueError('未知后处理权限')
    index = {u['id']:{k:u[k] for k in ('id','text','frequency') if k in u} for u in ctx.units}
    packs = _samples(ctx, cards, hints, index)
    trace.update(sampling=ctx.config['sampling'], evidence=packs)
    try:
        result = _express(ctx, cards, packs, post)
        if post == 'revise':
            changes = trace['changes']
            trace['manual'] = result.copy()
            _adjust(ctx, result, index, changes)
            trace['adjusted'] = result
            result = _merge(ctx, result, index, changes)
            Context.validate(result, ctx.units)
            if changes:
                # Old boundaries may still describe members that have just left.
                trace['revised'] = result
                evidence = _samples(ctx, result, [None]*len(result), index)
                trace['revised_evidence'] = evidence
                result = _express(ctx, result, evidence, 'final')
            domains = _domains(ctx, result)
            trace['domains'] = domains
            ctx.metrics.update(domains=domains, splits=sum(c['kind']=='split' for c in changes),
                               merges=sum(len(c['groups'])-1 for c in changes if c['kind']=='merge'),
                               moved=sum(len(c['members']) for c in changes if c['kind']=='move'))
        if ctx.config.get('blind_manual') and ctx.axis == 'knowledge':
            ctx.metrics['domains'] = trace['domains'] = _domains(ctx, result)
        trace['after'] = result
        return result
    finally:
        ctx.save('intervention', trace)


def render(ctx, groups, hints):
    return _render(ctx, describe(ctx.units, groups, ctx.axis), hints)


def render_from(ctx, cards):
    base = [{k:v for k,v in card.items() if k != 'id'} for card in cards]
    return _render(ctx, base, [None]*len(base))
