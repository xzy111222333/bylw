"""Extractive labels and contrasting examples. Never change the discovered partition."""
import re
from collections import Counter
from math import log

from .ingest import _SIGNAL


def surface(text, axis):
    if axis == 'behavior':
        # Emphasise the predicate rather than grouping by software object alone.
        predicates = [part[m.start():] for part in re.split(r'[，,；;。]', text) if (m := _SIGNAL.search(part))]
        if predicates:
            return ' '.join(predicates)
    return text


def _phrases(text):
    for clause in re.split(r'[，,；;。！？\n]', text):
        clause = clause.strip()
        if len(clause) >= 2:
            yield clause
        match = _SIGNAL.search(clause)
        if match:
            subject = clause[:match.start()].strip()
            if len(subject) >= 2:
                yield subject
            predicate = clause[match.start():].strip()
            if len(predicate) >= 2:
                yield predicate


def describe(units, groups, axis):
    evidence = {u['id']: u['text'] for u in units}
    counts, total = [], Counter()
    for group in groups:
        freq = Counter()
        for uid in group:
            freq.update(set(_phrases(surface(evidence[uid], axis))))
        total.update(freq)
        counts.append(freq)
    names, terms, used = [], [], set()
    for group, freq in zip(groups, counts):
        def score(term):
            return (freq[term] * log(1 + len(units)/total[term]) * len(term)**0.35, term)
        selected = []
        for term in sorted(freq, key=score, reverse=True):
            if freq[term] < min(2, len(group)) or any(term in t or t in term for t in selected):
                continue
            selected.append(term)
            if len(selected) == 3:
                break
        terms.append(selected)
        name = selected[0] if selected else evidence[group[0]]
        while name in used:
            name += f'（组 {len(names)+1}）'
        used.add(name)
        names.append(name)
    cards = []
    dimension = '错误表现' if axis == 'behavior' else '操作问题'
    for i, group in enumerate(groups):
        example = evidence[group[0]]
        common = '、'.join(f'{t}（{counts[i][t]}/{len(group)}）' for t in terms[i])
        include = f'与「{example}」所指{dimension}一致'
        if common:
            include += f'；组内线索：{common}'
        exclude = '仅措辞相似、实际所指不同的评语'
        others = [j for j in range(len(groups)) if j != i]
        if others:
            def overlap(j):
                return sum(counts[j][t] / len(groups[j]) for t in counts[i] if t in counts[j])
            j = max(others, key=overlap)
            if overlap(j):
                exclude += f'；相近组「{names[j]}」代表句：{evidence[groups[j][0]]}'
        cards.append(dict(name=names[i], definition=f'以「{example}」为代表的{dimension}。',
                          include=include, exclude=exclude, members=group))
    return cards
