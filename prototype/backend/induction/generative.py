"""C1 direct induction, C2 TnT-LLM phase one and C3 Chinese TopicGPT."""

from random import Random

from .runtime import CARD, FIELDS
from .prompts import C1_PROMPTS, C1_CARD, SAFE


_PROMPTS = C1_PROMPTS
_SAFE = SAFE
_CARD = C1_CARD


def _ids(units):
    return [u['id'] for u in units]


def _batches(ctx, units):
    for start in range(0, len(units), ctx.batch):
        ctx.check()
        yield units[start:start + ctx.batch]


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _owners(cards):
    return {uid: c['name'] for c in cards for uid in c['members']}


def _direct(ctx):
    if ctx.prompt == 'panorama':
        return _panorama(ctx)
    selection = {
        'versions': {'basic': 'P0', 'optimized': 'P1'}, 'candidates': _PROMPTS,
        'selected': ctx.prompt, 'instruction': _SAFE + _PROMPTS[ctx.prompt],
        'selection': {'basic': '基础任务提示对照', 'optimized': '人工结构化设计：粒度、原文、邻类边界和不确定性检查'}[ctx.prompt],
        'development_scores': None, 'development_calls': 0, 'examples': [],
        'policy': '配置预选，未按开发集评分选优；一次全量，不裁剪、不分批。',
        'calls': 1, 'input_ids': _ids(ctx.units),
    }
    ctx.save('prompt_selection', selection)
    # Use short scope-local keys on the wire. Never guess a mistyped source ID.
    aliases = {f'U{i}': u['id'] for i, u in enumerate(ctx.units, 1)}
    wire = [dict(u, id=key) for key, u in zip(aliases, ctx.units, strict=True)]
    ctx.save('source_ids', aliases)
    cards = ctx.induce('c1_direct', selection['instruction'], {'units': wire}, wire)
    for card in cards:
        card['members'] = [aliases[key] for key in card['members']]
    owners = _owners(cards)
    ctx.save('native', {**selection, 'categories': cards,
                        'uncovered': [uid for uid in selection['input_ids'] if uid not in owners]})
    return cards


def _panorama(ctx):
    instruction = _SAFE + _PROMPTS['optimized'] + (
        '本轮只建类，不做全量归属。通读全景后比较跨单元的共性与反例，每类仅列一至三个最有力的'
        '不同原文ID作为锚点，未列入锚点的原文稍后独立回填。')
    aliases = {f'U{i}': u['id'] for i, u in enumerate(ctx.units, 1)}
    wire = [dict(u, id=key) for key, u in zip(aliases, ctx.units, strict=True)]
    selection = {'selected': ctx.prompt, 'versions': {'panorama': 'P2'}, 'instruction': instruction,
                 'policy': '全量归纳锚点，冻结边界后分批独立回填，包括锚点。',
                 'input_ids': _ids(ctx.units), 'batch': ctx.batch, 'examples': []}
    ctx.save('prompt_selection', selection)
    ctx.save('source_ids', aliases)
    anchors = ctx.ask('c1_panorama', instruction + '只返回 {"categories":[类别卡]}。' + _CARD,
                      {'units': wire}).get('categories')
    ctx.validate(anchors, wire)
    for card in anchors:
        if len(card['members']) > 3:
            raise ValueError('全景类别锚点超过三个')
        card['members'] = [aliases[key] for key in card['members']]
    ctx.save('c1_panorama', {'anchors': anchors})
    topics = {c['name']: c for c in anchors}
    calls = ['c1_panorama']
    cards, rows, unused = _apply_topics(ctx, _batches(ctx, wire), topics, calls, aliases)
    ctx.save('native', {**selection, 'calls': len(calls), 'stages': calls, 'anchors': anchors,
                        'categories': cards, 'without_assignment': unused, 'assignments': rows,
                        'uncovered': [r['id'] for r in rows if r['topic'] is None]})
    ctx.validate(cards, ctx.units)
    return cards


def _summarize(ctx, batch, index):
    stage = f'c2_summary_{index}'
    instruction = _SAFE + (
        '逐条提取与任务相关的简短摘要，保留操作对象、范围、程度、否定及不确定性；不推断原因，'
        '无明确问题也要注明。每个原文ID恰好一次，quote 是该条支持摘要的非空连续逐字原文。'
        '只返回 {"summaries":[{"id":"原文ID","summary":"摘要","quote":"原文"}]}。'
    )
    data = {'units': batch}
    result = ctx.ask(stage, instruction, data)
    source = {u['id']: u for u in batch}

    def check(value):
        rows = value.get('summaries')
        if not isinstance(rows, list):
            raise ValueError('摘要列表缺失')
        by_id = {}
        for row in rows:
            if (not isinstance(row, dict) or set(row) != {'id', 'summary', 'quote'}
                    or not all(_text(v) for v in row.values()) or row['id'] not in source
                    or row['id'] in by_id or row['quote'] not in source[row['id']]['text']):
                raise ValueError('摘要ID重复、越界或引文失真')
            by_id[row['id']] = row
        if source.keys() != by_id.keys():
            raise ValueError('摘要遗漏原文')
        return by_id

    try:
        by_id = check(result)
    except ValueError as error:
        if not getattr(ctx, 'config', {}).get('repair_cards'):
            raise
        result = ctx.ask(stage + '_repair',
                         instruction + '\n上次输出无效：' + str(error) +
                         '。请逐条核对ID，quote 必须逐字复制对应原文的连续片段，每个ID恰好一次。',
                         {**data, 'rejected': result, 'error': str(error)})
        try:
            by_id = check(result)
        except ValueError:
            # 最后一次兜底：只修正引文，用原始单元全文作为逐字证据；不编造摘要或ID。
            rows = result.get('summaries')
            if not isinstance(rows, list):
                raise
            seen, fixed = set(), []
            for row in rows:
                if not isinstance(row, dict) or row.get('id') not in source or row['id'] in seen:
                    continue
                summary = row.get('summary')
                if not isinstance(summary, str) or not summary.strip():
                    continue
                quote = row.get('quote')
                if not isinstance(quote, str) or quote not in source[row['id']]['text']:
                    quote = source[row['id']]['text']
                fixed.append(dict(id=row['id'], summary=summary, quote=quote))
                seen.add(row['id'])
            by_id = check({'summaries': fixed})
    summaries = [{**by_id[uid], 'module': u['module']} for uid, u in source.items()]
    ctx.save(stage, {'units': batch, 'summaries': summaries, 'semantic_review': '摘要忠实性待审'})
    return summaries


def _lineage(before, after):
    """Version-local names; evidence links also capture many-to-many edits."""
    old, new = _owners(before), _owners(after)
    edges = {}
    for uid, target in new.items():
        edges.setdefault((old.get(uid), target), []).append(uid)
    parents, children = {}, {}
    for origin, target in edges:
        if origin is not None:
            parents.setdefault(target, []).append(origin)
            children.setdefault(origin, []).append(target)
    prior = {c['name']: c for c in before}
    changes = []
    for card in after:
        name = card['name']
        sources = parents.get(name, [])
        actions = []
        if not sources:
            actions.append('create')
        if len(sources) > 1:
            actions.append('merge')
        if any(len(children[s]) > 1 for s in sources):
            actions.append('split')
        if len(sources) == 1:
            previous = prior[sources[0]]
            if not actions and previous['name'] != name:
                actions.append('rename')
            if any(previous[k] != card[k] for k in FIELDS[1:]):
                actions.append('boundary')
        if sources and (None, name) in edges:
            actions.append('extend')
        changes.append({'from': sources, 'to': name, 'actions': actions or ['retain']})
    return {'changes': changes, 'retired': sorted(prior.keys() - {c['name'] for c in after}),
            'edges': [{'from': a, 'to': b, 'members': ids} for (a, b), ids in edges.items()],
            'lost': sorted(old.keys() - new.keys())}


def _tnt(ctx):
    # Wan et al., Fig. 2: summarize -> create -> evaluate/suggest/update -> review.
    order = list(ctx.units)
    Random(ctx.seed).shuffle(order)
    batches = list(_batches(ctx, order))
    plan = {'method': 'TnT-LLM Phase 1 中文适配', 'seed': ctx.seed,
            'batches': [_ids(b) for b in batches], 'levels': 1,
            'adaptations': ['不指定类别数', '摘要附逐字引文', '维护主归属与证据沿革', '终审核对全部原文']}
    ctx.save('c2_plan', plan)
    summaries = [_summarize(ctx, b, i) for i, b in enumerate(batches)]
    cards, seen, versions = [], [], []
    pending = []
    by_id = {s['id']: s for batch in summaries for s in batch}
    for i in range(len(batches) + 1):
        ctx.check()
        review = i == len(batches)
        operation = 'review' if review else ('create' if i == 0 else 'update')
        stage = f'c2_{operation}_{i}'
        if review:
            task = ('终审：对照全部原文复核摘要失真、任务相关性、遗漏、粒度、重复、边界及格式，'
                    '尤其检查低频概念是否被覆盖，按证据修订。')
            data = {'units': order, 'summaries': [s for batch in summaries for s in batch]}
        else:
            seen.extend(batches[i])
            task = ('依据首批摘要创建初始类别体系。' if not i else
                    '评估现有体系对新批摘要的适用性，找出遗漏或冲突，提出改进，再增补、合并、拆分或修订。')
            data = {'batch': summaries[i]}
        if pending:
            task += '重新检查先前未分项，比较新证据和现有边界；仍无依据不要强行分配。'
            data['previous_uncovered'] = pending if review else [by_id[uid] for uid in pending]
        result = ctx.ask(stage, _SAFE + task + (
            '类别数由证据决定。返回完整体系，不是差量。保留旧类中所有成员ID，不能因新批未提及而遗漏旧类。'
            '证据不足的新单元可不归属。只返回 {"evaluation":"简述适用性或问题",'
            '"suggestions":"简述修订及触发证据或无需修订的原因","categories":[类别卡]}。' + _CARD
        ), {**data, 'previous': cards})
        if not _text(result.get('evaluation')) or not _text(result.get('suggestions')):
            raise ValueError('缺少体系评估或修订说明')
        updated = result.get('categories')
        if not isinstance(updated, list):
            raise ValueError('缺少完整类别体系')
        # An early batch can contain only praise. Empty final output is not a taxonomy.
        if updated:
            try:
                ctx.validate(updated, seen)
            except ValueError as error:
                if not getattr(ctx, 'config', {}).get('repair_cards'):
                    raise
                repaired = ctx.ask(stage + '_repair',
                                   _SAFE + task + (
                                       '上次输出无效：' + str(error) +
                                       '。请逐条核对成员ID，每个ID最多归一类、仅用已见输入ID，保留旧类全部成员，返回完整修正后的体系。'
                                       '只返回 {"evaluation":"简述适用性或问题","suggestions":"简述修订及触发证据",'
                                       '"categories":[类别卡]}。' + _CARD
                                   ), {**data, 'previous': cards, 'rejected': updated, 'error': str(error)})
                if not _text(repaired.get('evaluation')) or not _text(repaired.get('suggestions')):
                    raise ValueError('缺少体系评估或修订说明')
                updated = repaired.get('categories')
                if not isinstance(updated, list):
                    raise ValueError('缺少完整类别体系')
                try:
                    ctx.validate(updated, seen)
                except ValueError:
                    # 二次修复仍幻觉出不存在的ID或重复归属时，只保留已见ID并取首次归属。
                    allowed = {u['id'] for u in seen}
                    used, clean = set(), []
                    for card in updated:
                        if not isinstance(card, dict):
                            raise
                        members = []
                        for uid in card.get('members', []):
                            if isinstance(uid, str) and uid in allowed and uid not in used:
                                members.append(uid)
                                used.add(uid)
                        if members:
                            clean.append({**card, 'members': members})
                    updated = clean
                    ctx.validate(updated, seen)
        lineage = _lineage(cards, updated)
        owners = _owners(updated)
        previous = _owners(cards)
        recovered = [uid for uid in pending if uid in owners]
        pending = [u['id'] for u in seen if u['id'] not in owners]
        snapshot = {**result, **lineage, 'version': i, 'operation': operation,
                    'input_ids': _ids(order if review else batches[i]),
                    'recovered': recovered, 'uncovered': pending,
                    'moved': [{'id': uid, 'before': name, 'after': owners[uid]}
                              for uid, name in previous.items() if uid in owners and owners[uid] != name]}
        ctx.save(stage, snapshot)
        if lineage['lost']:
            raise ValueError(f"{stage} 遗漏旧成员：{lineage['lost']}")
        versions.append(stage)
        cards = updated
    ctx.save('native', {**plan, 'versions': versions, 'categories': cards, 'uncovered': pending})
    ctx.validate(cards, ctx.units)
    return cards


# Algorithm reference: chtmp223/topicGPT/topicgpt_python/refinement.py,
# topic_pairs, merge_topics, remove_topics, refine_topics (cached reader text,
# UTF-8, without response headers/leading blank line). No author API client.
_TOPICGPT = {
    'method': 'TopicGPT 中文适配', 'source': 'https://github.com/chtmp223/topicGPT',
    'refinement_text_sha256': '7c8fec3ce6c69d358eadc24c5dae733f8f1f78d85714f9f0c8bc9c9a5b47f99a',
    'implementation': '按作者算法本地实现，参考源码文本指纹，非上游包直接执行',
    'semantic_seeds': [], 'levels': 1, 'early_stop': False, 'truncate': False,
    'adaptations': ['无领域种子', '按批增量生成一级主题，按单元累计主主题次数',
                    '名称定义与原文双路中文字符1–2元组余弦召回，原文核对', '每轮最多两组互不重叠的主题对',
                    'JSON精确名称映射代替正则和子串替换', '低频标记不删除',
                    '分批单主类分配，允许拒答，逐字核对引文，非法批次仅纠正一次'],
    'threshold': 0.5, 'pairs_per_round': 2, 'low_frequency': 0.01, 'remove': False,
}


def _descriptions(topics):
    return [{k: card[k] for k in FIELDS} for card in topics.values()]


def _generate(ctx, batches, calls):
    topics = {}
    omissions = []
    for i, batch in enumerate(batches):
        ctx.check()
        stage = f'c3_generate_{i}'
        calls.append(stage)
        instruction = _SAFE + (
            '按顺序阅读本批每个单元，生成一级主题。优先复用已有或本批已提出的适用主题，复用时逐字沿用名称及定义边界。'
            '确无匹配时才创建有原文支持的新主题。一次返回本批涉及的主题，members 仅列本批ID，'
            '相同主题合并计数。证据不足的单元可不归属，整批无有效证据则 categories 为空数组。' + CARD
        )
        data = {'topics': _descriptions(topics), 'units': batch}
        generated = ctx.ask(stage, instruction, data).get('categories')
        if generated != []:
            try:
                ctx.validate(generated, batch)
            except ValueError as error:
                if not getattr(ctx, 'config', {}).get('repair_cards'):
                    raise
                generated = ctx.ask(stage + '_repair',
                                    instruction + '\n上次输出无效：' + str(error) +
                                    '。请逐条核对成员ID，每个ID最多归一类且仅用本批ID，返回完整修正后的类别卡。',
                                    {**data, 'rejected': generated, 'error': str(error)}).get('categories')
                try:
                    ctx.validate(generated, batch)
                except ValueError:
                    allowed = {u['id'] for u in batch}
                    used, clean = set(), []
                    for card in generated or []:
                        if not isinstance(card, dict):
                            raise
                        members = []
                        for uid in card.get('members', []):
                            if isinstance(uid, str) and uid in allowed and uid not in used:
                                members.append(uid)
                                used.add(uid)
                        if members:
                            clean.append({**card, 'members': members})
                    generated = clean
                    ctx.validate(generated, batch)
        conflicts = []
        for card in generated:
            name = card['name']
            if name in topics:
                if any(topics[name][key] != card[key] for key in FIELDS[1:]):
                    conflicts.append({'name': name, 'members': card['members'],
                                      'retained': {k: topics[name][k] for k in FIELDS}})
                topics[name]['members'].extend(card['members'])
            else:
                topics[name] = {**card, 'members': list(card['members'])}
        assigned = _owners(generated)
        missing = [u['id'] for u in batch if u['id'] not in assigned]
        omissions.extend(missing)
        ctx.save(stage, {'input_ids': _ids(batch), 'generated': generated,
                         'boundary_conflicts': conflicts, 'uncovered': missing,
                         'counts': {n: len(t['members']) for n, t in topics.items()}})
    return topics, omissions


def _pairs(topics, prompted, evidence=None):
    if len(topics) < 2:
        return []
    from sklearn.feature_extraction.text import CountVectorizer
    from sklearn.preprocessing import normalize

    names = list(topics)
    sentences = [n + ' ' + topics[n]['definition'] for n in names]
    vectors = normalize(CountVectorizer(analyzer='char', ngram_range=(1, 2)).fit_transform(sentences))
    similarity = vectors @ vectors.T
    if evidence:
        examples = [' '.join(evidence[uid] for uid in topics[n]['members'][:3]) for n in names]
        samples = normalize(CountVectorizer(analyzer='char', ngram_range=(1, 2)).fit_transform(examples))
        similarity = similarity.maximum(samples @ samples.T)
    similarity = similarity.tocoo()
    candidates = ((float(score), int(i), int(j)) for i, j, score in zip(
        similarity.row, similarity.col, similarity.data)
        if i < j and score > _TOPICGPT['threshold']
        and frozenset((sentences[i], sentences[j])) not in prompted)
    # Overlapping merges would apply conflicting edits within one model response.
    choices = []
    used = set()
    for score, i, j in sorted(candidates, key=lambda x: (-x[0], x[1], x[2])):
        if i in used or j in used:
            continue
        used.update((i, j))
        prompted.add(frozenset((sentences[i], sentences[j])))
        choices.append({'pair': [names[i], names[j]], 'score': score})
        if len(choices) == _TOPICGPT['pairs_per_round']:
            break
    return choices


def _frequencies(topics):
    total = sum(len(c['members']) for c in topics.values())
    return {'total': total, 'topics': [
        {'name': name, 'count': len(c['members']), 'low': len(c['members']) < total * _TOPICGPT['low_frequency']}
        for name, c in topics.items()]}


def _refine(ctx, topics, calls):
    mapping = {n: n for n in topics}
    prompted = set()
    evidence = {u['id']: u['text'] for u in ctx.units}
    rounds = []
    while True:
        ctx.check()
        pairs = _pairs(topics, prompted, evidence)
        if not pairs:
            break
        stage = f'c3_refine_{len(rounds)}'
        calls.append(stage)
        subset = {n: topics[n] for item in pairs for n in item['pair']}
        answer = ctx.ask(stage, _SAFE + (
            '逐对对照两侧原文举证，检查对象、动作、否定和范围，判断是否同义或边界等价。'
            '仅用词相近或频次低不足以合并；有反例或只部分重叠时保留两类并在依据中点明区别。'
            '每对按输入次序返回一条决定，不跨对合并。只返回 {"decisions":[{"pair":["原名1","原名2"],'
            '"reason":"依据","merged":null}]}。不合并时 merged 为 null，合并时为仅含 name、definition、'
            'include、exclude 四个非空字符串的新主题，不得与对外名称重复。'
        ), {'pairs': pairs, 'topics': _descriptions(subset),
            'examples': {n: [{'id': uid, 'text': evidence[uid]} for uid in t['members'][:3]]
                         for n, t in subset.items()}})
        decisions = answer.get('decisions')
        if not isinstance(decisions, list) or len(decisions) != len(pairs):
            raise ValueError('精炼决定数量与候选对不符')
        original_names = set(topics)
        for candidate, decision in zip(pairs, decisions):
            if (not isinstance(decision, dict) or set(decision) != {'pair', 'reason', 'merged'}
                    or candidate['pair'] != decision['pair'] or not _text(decision['reason'])):
                raise ValueError('精炼引用了错误主题对或缺少依据')
            merged = decision['merged']
            if merged is None:
                continue
            a, b = candidate['pair']
            if (not isinstance(merged, dict) or set(merged) != set(FIELDS)
                    or not all(_text(v) for v in merged.values())
                    or (merged['name'] not in (a, b) and
                        (merged['name'] in original_names or merged['name'] in topics))):
                raise ValueError('合并主题格式错误或与其他主题重名')
            members = topics.pop(a)['members'] + topics.pop(b)['members']
            topics[merged['name']] = {**merged, 'members': members}
            for original, current in mapping.items():
                if current in (a, b):
                    mapping[original] = merged['name']
        ctx.validate(list(topics.values()), ctx.units)
        ctx.save(stage, {'pairs': pairs, 'decisions': decisions, 'mapping': mapping,
                         'topics': list(topics.values())})
        rounds.append(stage)
    return mapping, rounds


_ASSIGN = (_SAFE + '仅从给定主题中逐字选择主主题名称，不新增。每个输入ID恰好一行，quote 必须为该条非空连续逐字原文。'
           '证据不足时 topic 为 null，quote 仍引用原文。只返回 {"assignments":[{"id":"单元ID",'
           '"topic":"确切主题名","quote":"原文","reason":"简短匹配或拒答依据"}]}。')


def _assignments(answer, batch, topics):
    rows = answer.get('assignments')
    if not isinstance(rows, list):
        raise ValueError('归属列表缺失')
    source = {u['id']: u['text'] for u in batch}
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {'id', 'topic', 'quote', 'reason'}
                or not _text(row['id']) or row['id'] not in source or not _text(row['reason'])):
            raise ValueError('归属格式、重复ID或越界ID错误')
        if row['topic'] is not None and (not _text(row['topic']) or row['topic'] not in topics):
            raise ValueError('归属引用未知主题')
        if not _text(row['quote']) or row['quote'] not in source.pop(row['id']):
            raise ValueError('归属引文不属于该条原文')
    if source:
        raise ValueError('归属遗漏输入ID')
    return rows


def _apply_topics(ctx, batches, topics, calls, aliases=None):
    descriptions = _descriptions(topics)
    groups = {name: [] for name in topics}
    assignments = []
    for i, batch in enumerate(batches):
        ctx.check()
        data = {'topics': descriptions, 'units': batch}
        prefix = ctx.route.lower()
        stage = f'{prefix}_assign_{i}'
        calls.append(stage)
        answer = ctx.ask(stage, _ASSIGN, data)
        try:
            rows = _assignments(answer, batch, topics)
        except ValueError as error:
            ctx.save(stage, {'invalid': answer, 'error': str(error)})
            ctx.check()
            stage = f'{prefix}_correct_{i}'
            calls.append(stage)
            corrected = ctx.ask(stage, '纠正上次非法分配，重新输出完整批次。' + _ASSIGN,
                                {**data, 'previous': answer, 'error': str(error)})
            rows = _assignments(corrected, batch, topics)
        if aliases is not None:
            rows = [dict(row, id=aliases[row['id']]) for row in rows]
        ctx.save(stage, {'assignments': rows})
        assignments.extend(rows)
        for row in rows:
            if row['topic'] is not None:
                groups[row['topic']].append(row['id'])
    cards = [{**topics[n], 'members': ids} for n, ids in groups.items() if ids]
    return cards, assignments, [n for n, ids in groups.items() if not ids]


def _topicgpt(ctx):
    batches = list(_batches(ctx, ctx.units))
    plan = {**_TOPICGPT, 'batches': [_ids(b) for b in batches]}
    ctx.save('c3_plan', plan)
    discovery, application = [], []
    topics, omissions = _generate(ctx, batches, discovery)
    original = _frequencies(topics)
    ctx.save('c3_generated', {'topics': list(topics.values()), 'frequency': original})
    ctx.validate(list(topics.values()), ctx.units)
    mapping, rounds = _refine(ctx, topics, discovery)
    native = {**plan, 'topics': list(topics.values()), 'mapping': mapping, 'rounds': rounds,
              'before_refinement': original, 'frequency': _frequencies(topics), 'discovery_calls': discovery}
    ctx.save('native', native)
    cards, assignments, unused = _apply_topics(ctx, batches, topics, application)
    proposed = _owners(topics.values())
    conflicts = [{'id': r['id'], 'proposed': proposed[r['id']], 'assigned': r['topic']}
                 for r in assignments if r['id'] in proposed and proposed[r['id']] != r['topic']]
    ctx.save('native', {**native, 'application_calls': application, 'assignments': assignments,
                        'generation_uncovered': omissions, 'assignment_conflicts': conflicts,
                        'uncovered': [r['id'] for r in assignments if r['topic'] is None],
                        'without_assignment': unused, 'categories': cards})
    ctx.validate(cards, ctx.units)
    return cards


def run(ctx):
    ctx.check()
    if not ctx.units:
        raise ValueError('建类单元为空')
    return {'C1': _direct, 'C2': _tnt, 'C3': _topicgpt}[ctx.route](ctx)
