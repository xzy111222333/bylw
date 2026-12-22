"""Apply a frozen handbook to unseen questions. No generator or reference manual access."""
import math
import re
import unicodedata
from collections import Counter, defaultdict


UNKNOWN = 'UNKNOWN'
RARE_MAX = 5


def _grams(text):
    # Never form a match across field or punctuation boundaries. A single shared
    # character (e.g. 页 in 页码 and 页眉) is not evidence of the same operation.
    words = re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', text or '').casefold())
    return {word[i:i + size] for word in words for size in (2, 3)
            for i in range(len(word) - size + 1)}


def _lock(card, train_labels):
    # One vote per distinct unit. UNKNOWN denotes no known reference category;
    # neither missing labels nor rejections may elect a category. Require > 1/2.
    votes = Counter(label for uid in set(card['members'])
                    if (label := train_labels.get(uid)) and label != UNKNOWN)
    winner = None
    if votes:
        label, count = votes.most_common(1)[0]
        if 2 * count > sum(votes.values()):
            winner = label
    return dict(card_id=card['id'], reference=winner, votes=dict(sorted(votes.items())))


def _index(cards):
    # Binary TF avoids rewarding verbose cards that repeat the same wording.
    # IDF is fitted on positive card fields only, never on the question batch.
    documents = []
    df = Counter()
    for card in cards:
        positive = set().union(*(_grams(card.get(k)) for k in ('name', 'definition', 'include')))
        # Exclusions often repeat the very object the card describes. Only
        # exclusion-specific terms count against it; they can never nominate it.
        documents.append((positive, _grams(card.get('exclude')) - positive))
        df.update(positive)
    weights = {g: 1 + math.log((1 + len(cards)) / (1 + n)) for g, n in df.items()}
    postings = defaultdict(list)
    for i, (positive, negative) in enumerate(documents):
        if not positive:
            continue
        norm = math.sqrt(math.fsum(weights[g] ** 2 for g in positive))
        for g in positive:
            postings[g].append((i, weights[g] / norm))
        for g in negative:
            postings[g].append((i, -weights.get(g, 1) / norm))
    return weights, postings


def _predict(text, index, mapping):
    weights, postings = index
    scores = Counter()
    # Cosine against positive fields minus the exclusion penalty. Keep novel
    # grams in the query norm so weak partial matches remain visible in scores.
    grams = sorted(_grams(text))
    norm = math.sqrt(sum(weights.get(g, 1) ** 2 for g in grams))
    for g in grams:
        for i, weight in postings.get(g, ()):
            scores[i] += weight * weights.get(g, 1) / norm
    best = max(scores.values(), default=0)
    if best <= 1e-12:
        return dict(predicted=UNKNOWN, reason='no_evidence', score=0, card_id=None)
    top = [mapping[i] for i, score in scores.items() if math.isclose(score, best, abs_tol=1e-12)]
    if len(top) > 1:
        return dict(predicted=UNKNOWN, reason='tie', score=round(best, 6), card_id=None,
                    tied_cards=sorted(c['card_id'] for c in top))
    # Never fall through to the next card if the winning card cannot be mapped.
    card = top[0]
    reason = 'matched' if card['reference'] else ('no_majority' if card['votes'] else 'unmapped')
    return dict(predicted=card['reference'] or UNKNOWN, reason=reason,
                score=round(best, 6), card_id=card['card_id'])


def _pct(num, den):
    return round(100 * num / den, 2) if den else None


def evaluate(cards, train_labels, questions, test_labels):
    """Single-label open-set evaluation. UNKNOWN is a real outcome, not missing.

    Macro averages the labels represented in the fixed test references (so all
    routes have the same denominator); micro equals accuracy including UNKNOWN.
    Coverage is the non-rejection rate among scored questions. Rare recall pools
    questions whose known reference has 1–5 training units, excluding unseen IDs.
    """
    ids = {q['id'] for q in questions}
    if len(ids) != len(questions):
        raise ValueError('留出问题 ID 重复')
    if not ids.isdisjoint(train_labels) or any(not ids.isdisjoint(c['members']) for c in cards):
        raise ValueError('留出问题与建类单元重叠')
    mapping = [_lock(c, train_labels) for c in cards]
    index = _index(cards)
    rows = [dict(id=q['id'], text=q['text'], **_predict(q['text'], index, mapping)) for q in questions]

    # Consult test references only after all predictions have been frozen.
    train = Counter(label for label in train_labels.values() if label and label != UNKNOWN)
    actual, predicted, hits = Counter(), Counter(), Counter()
    errors = []
    for row in rows:
        label = test_labels.get(row['id']) or None
        row.update(expected=label, correct=None)
        if label is None:
            continue
        actual[label] += 1
        predicted[row['predicted']] += 1
        row['correct'] = label == row['predicted']
        if row['correct']:
            hits[label] += 1
        else:
            errors.append(row)
    n = sum(actual.values())
    f1 = {k: 2 * hits[k] / (actual[k] + predicted[k]) for k in actual}
    rare = [k for k in actual if 0 < train[k] <= RARE_MAX]
    rare_n = sum(actual[k] for k in rare)
    return dict(n=n, missing=len(rows) - n, rows=rows, errors=errors, mapping=mapping,
                macro_f1=_pct(sum(f1.values()), len(f1)), micro_f1=_pct(sum(hits.values()), n),
                coverage=_pct(n - predicted[UNKNOWN], n), unknown_n=actual[UNKNOWN],
                unknown_recall=_pct(hits[UNKNOWN], actual[UNKNOWN]), rare_max=RARE_MAX,
                rare_n=rare_n, rare_recall=_pct(sum(hits[k] for k in rare), rare_n),
                per_label={k: dict(train_n=train[k], n=actual[k], predicted_n=predicted[k],
                                   recall=_pct(hits[k], actual[k]), f1=_pct(f1[k], 1))
                           for k in sorted(actual)})
