"""Extract grammatical phrases from feedback without a syllabus or label dictionary."""
import re
from collections import Counter

from .ingest import _SIGNAL
from .partition import normalized


_CLAUSE = re.compile(r'[，,；;。！？\n]')
_LOCATION = re.compile(r'第[零一二三四五六七八九十百两\d]+(?:[至到-][零一二三四五六七八九十百两\d]+)?[节页段行列题章项张个处](?:中|的)?')
_NEGATIVE = re.compile(r'^(?:还|仍然|仍|并)?(?:没有|没能|未能|未按要求|未正确|未|没|漏掉|漏|缺少|缺失|缺)')
_VERB = re.compile(r'设置|设为|使用|添加|插入|删除|移除|建立|创建|绘制|输入|填写|选择|应用|调整|修改|更改|指定|完成|进行|保留|取消|链接|连接|引用|计算|生成|对齐|居中|排序|筛选|合并|拆分|保存|导出|提交|显示|执行|写入|复制|粘贴|移动|替换|匹配|转换|更新|选中|启用|关闭|打开|包含')
_RESULT = re.compile(r'不正确|不符合.*|不对|有误|错误|错了?|未完成|缺失|遗漏|不一致|不完整|不规范|失败|异常|偏[大小左右]|过[大小宽窄]')


def surface(text, axis):
    if axis == 'behavior':
        predicates = [part[m.start():] for part in _CLAUSE.split(text) if (m := _SIGNAL.search(part))]
        if predicates:
            return ' '.join(predicates)
    return text


def _parts(clause):
    # Keep the object on either side of a negated verb, e.g. 未插入X / X未插入.
    clause = _LOCATION.sub('', clause).strip(' ：:的')
    signal = _SIGNAL.search(clause)
    subject = clause[:signal.start()] if signal else clause
    predicate = clause[len(subject):]
    if subject.endswith('有') and predicate.startswith('误'):
        subject, predicate = subject[:-1], '有' + predicate
    missing = _NEGATIVE.match(predicate)
    rest = _NEGATIVE.sub('', predicate)
    rest = re.sub(r'^仍然?|^按照?要求', '', rest)
    verb = _VERB.match(rest) or _VERB.search(subject)
    action = verb.group() if verb else ''
    if not subject:
        subject = rest.removeprefix(action)
    elif action and subject.startswith(action) and len(subject) > len(action):
        subject = subject[len(action):]
    elif action and subject.endswith(action):
        subject = subject[:-len(action)]
    elif action in subject:
        action = ''
    subject = _RESULT.sub('', subject).strip(' 的把将了在：:')
    subject = re.sub(r'(?:为|成|到)?\d+(?:\.\d+)?(?:磅|厘米|毫米|行|倍|%)?$', '', subject)
    if predicate.startswith(('未正确', '未按要求')):
        state = '未按要求' + (action or '完成')
    elif missing:
        state = '未' + (action or '完成')
    elif predicate.startswith('仍') and action:
        state = '仍' + action
    elif outcome := _RESULT.search(predicate):
        state = action + outcome.group()
    else:
        state = predicate or action
    return subject, action, state


def _focus(text, axis):
    """A second, local view only; never replace the quoted feedback."""
    parts = []
    for clause in _CLAUSE.split(text):
        if not clause.strip():
            continue
        subject, action, state = _parts(clause)
        cue = state if axis == 'behavior' else subject + action
        parts.append(cue or surface(clause, axis))
    return ' '.join(parts) or text


def _dominant(values):
    # Lexical tie-breaks keep the label independent of which member came first.
    return max(values, key=lambda s: (values[s], -len(s), s), default='')


def _summary(group, index, axis):
    concepts, states, objects, pairs = Counter(), Counter(), Counter(), Counter()
    distinct = {}
    for uid in group:
        unit = index[uid]
        for clause in _CLAUSE.split(unit['text']):
            if not clause.strip():
                continue
            subject, action, state = _parts(clause)
            concept = subject + action if subject else action
            weight = unit.get('frequency', 1)
            if concept:
                concepts[concept] += weight
            if subject:
                objects[subject] += weight
            if state:
                states[state] += weight
            pairs[subject, concept, state] += weight
            distinct.setdefault(normalized(clause), (subject, concept, state))
    behavior = axis == 'behavior'
    use_object = not behavior and max(objects.values(), default=0) > max(concepts.values(), default=0)
    focus = states if behavior else objects if use_object else concepts
    key = _dominant(focus)
    related = Counter()
    for (subject, concept, state), count in pairs.items():
        primary, secondary = (state, concept) if behavior else (subject if use_object else concept, state)
        if primary == key and secondary:
            related[secondary] += count
    detail = _dominant(related)
    # Frequency can pick a representative, but copies cannot establish consensus.
    field = 2 if behavior else 0 if use_object else 1
    support = sum(parts[field] == key for parts in distinct.values())
    mixed = not key or focus[key] * 2 <= sum(pairs.values()) or support * 2 <= len(distinct)
    if behavior:
        name = key or '表现未明'
        if name.startswith('未') and not name.startswith('未按要求'):
            definition = f'要求的「{name[1:]}」步骤没有执行或缺少对应结果。'
            include = '明确指出该步骤缺失、漏做或没有产生所需内容'
            exclude = '已执行该步骤，仅参数或结果不符合要求'
        elif name.startswith('仍'):
            definition = f'原本需要改变的状态在操作后仍然保留，具体表现为「{name}」。'
            include = '原文同时指出已有状态及其延续'
            exclude = '仅描述缺少新内容，无法确定原有状态是否保留'
        else:
            definition = f'在实际操作结果与要求之间可观察到「{name}」的偏差。'
            include = f'原文明示「{name}」或给出可直接核对的结果差异'
            exclude = '只提及操作对象、未说明结果的评语'
        if detail:
            include += f'，包括涉及「{detail}」的同类表现'
    else:
        name = key or '操作对象未明'
        definition = f'核对「{name}」的完成情况' + (f'，重点检查是否出现「{detail}」' if detail else '') + '。'
        include = f'原文明确指向「{name}」的操作要求或实际结果'
        exclude = '仅出现相同结果，但针对其他操作的评语'
        if not use_object:
            objects_for_key = Counter()
            for (subject, concept, _), count in pairs.items():
                if concept == key and subject and subject != key:
                    objects_for_key[subject] += count
            target = _dominant(objects_for_key)
            if target:
                action = key[len(target):]
                definition = f'检查「{target}」的「{action}」状态是否符合要求。'
                if detail:
                    definition += f'已观察到的偏差为「{detail}」。'
                include = f'明确指出「{target}」的「{action}」状态或执行结果有偏差'
                exclude = f'仅涉及「{target}」的其他操作，或仅要求对其他对象执行「{action}」'
    if mixed:
        name += '（待辨析）'
        definition = f'去重后 {len(distinct)} 个片段中，{support} 个支持「{key}」，其余片段需核对。'
    if not key:
        definition = '原文不足以确定共同的判定依据。'
        include = '仅保留原分组的待核实成员，不据此扩展新样本'
        exclude = '已有明确操作及结果、可独立判定的评语'
    return dict(name=name, definition=definition, include=include, exclude=exclude, members=group), focus, detail


def describe(units, groups, axis):
    index = {u['id']: u for u in units}
    summaries = [_summary(group, index, axis) for group in groups]
    names = set()
    for i, (card, _, detail) in enumerate(summaries):
        if card['name'] in names and detail:
            card['name'] += ' · ' + detail
        if card['name'] in names:
            card['name'] += f'（组 {i + 1}）'
        names.add(card['name'])
    for card, focus, _ in summaries:
        neighbors = [(sum((focus & other).values()), peer['name'])
                     for peer, other, _ in summaries if peer is not card]
        if neighbors:
            score, name = max(neighbors)
            if score:
                card['exclude'] += f'；与「{name}」共享线索时，需核对具体对象和动作'
    return [card for card, _, _ in summaries]
