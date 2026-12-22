"""Fit local partitions; optional cloud guidance never assigns individual members."""
from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
import unicodedata
import warnings

import numpy as np
from scipy import sparse
import sklearn
from sklearn.cluster import KMeans
from sklearn.decomposition import NMF
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from threadpoolctl import threadpool_limits

from .guidance import phrases, select, settings
from .local_cards import _focus, surface


_ROOT = Path(__file__).resolve().parents[2] / 'data' / 'semantic'


def _worker(ctx, operation, **payload):
    ctx.check()
    folder = '.venv' if operation == 'encode' else 'topics-env'
    python = _ROOT / folder / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not python.is_file():
        setup = 'semantic.py' if operation == 'encode' else 'induction/requirements-topics.txt'
        raise RuntimeError(f'Missing {python}; see {setup} for setup')
    env = {k: v for k, v in os.environ.items() if not k.upper().endswith(('_KEY', '_TOKEN', '_SECRET'))}
    env.update(PYTHONUTF8='1', HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
               TOKENIZERS_PARALLELISM='false', NUMBA_NUM_THREADS='1', OMP_NUM_THREADS='1')
    args = [str(python), str(Path(__file__).with_name('encoder.py')), operation]
    deadline = time.monotonic() + 900
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          encoding='utf-8', env=env) as proc:
        data = json.dumps(payload, ensure_ascii=False)
        try:
            while True:
                try:
                    stdout, stderr = proc.communicate(data, timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    data = None
                    ctx.check()
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f'{operation} exceeded 900s')
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()
    if proc.returncode:
        raise RuntimeError(f'{operation} exited {proc.returncode}: {stderr[-4000:]}')
    ctx.check()
    return json.loads(stdout)


def _features(ctx, units, native, *, normalize=False, mode=None):
    texts = [''.join(u['text'].split()) for u in units]
    if normalize:
        texts = [unicodedata.normalize('NFKC', text).casefold() for text in texts]
    mode = mode or getattr(ctx, 'config', {}).get('lexical_features', 'char')
    if mode == 'word':
        tokens = _worker(ctx, 'segment', texts=texts)
        texts = [' '.join(row) for row in tokens]
        vectorizer = TfidfVectorizer(tokenizer=str.split, token_pattern=None, lowercase=False)
    elif mode == 'char':
        vectorizer = TfidfVectorizer(analyzer='char', ngram_range=(1, 3), lowercase=False)
    else:
        raise ValueError('lexical_features must be char or word')
    if normalize:
        vectorizer.set_params(sublinear_tf=True)
    x = vectorizer.fit_transform(texts).tocsr()
    x.sort_indices()
    if native is None:
        return x
    native.update(vectorizer=dict(mode=mode, ngram_range=list(vectorizer.ngram_range), lowercase=False,
                                  strip_whitespace=True, norm='l2', smooth_idf=True),
                  vocabulary=vectorizer.get_feature_names_out().tolist(), idf=vectorizer.idf_.tolist())
    if normalize:
        native['vectorizer'].update(normalization='NFKC+casefold', sublinear_tf=True)
    return x


def _distinct(x):
    if sparse.issparse(x):
        return len({(x.indices[a:b].tobytes(), x.data[a:b].tobytes())
                    for a, b in zip(x.indptr, x.indptr[1:])})
    return len({row.tobytes() for row in x})


def _terms(rows, vocabulary):
    return {str(i): [[vocabulary[j], float(row[j])] for j in np.argsort(-row, kind='stable')[:12] if row[j] > 0]
            for i, row in enumerate(rows)}


def _matrix(rows):
    if rows.size <= 500_000:
        return rows.tolist()
    matrix = sparse.csr_matrix(rows)
    return dict(format='csr', shape=list(matrix.shape), data=matrix.data.tolist(),
                indices=matrix.indices.tolist(), indptr=matrix.indptr.tolist())


def _nmf(x, k, seed, native):
    params = dict(n_components=min(k, x.shape[1]), init='random', random_state=seed, solver='cd',
                  alpha_W=0.0, alpha_H=0.0, l1_ratio=0.0, max_iter=400, tol=1e-4)
    if x.shape[0] > 2000 or x.shape[1] * k > 500_000:
        params['max_iter'] = 120
    model = NMF(**params)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        weights = model.fit_transform(x)
    labels = weights.argmax(axis=1)
    scores = weights.max(axis=1)
    labels[scores == 0] = -1
    if native is None:
        return labels, scores
    native['warnings'].extend(str(item.message) for item in caught)
    secondary = [[int(j) for j in np.flatnonzero(row >= 0.8 * score) if j != label] if score else []
                 for row, label, score in zip(weights, labels, scores)]
    if 'metrics' in native:
        # Raw NMF weights are scale-dependent. Compare reconstructed component magnitudes
        # separately, leaving native weights, primary assignment and ties intact.
        mass = weights * np.linalg.norm(model.components_, axis=1)
        totals = mass.sum(axis=1, keepdims=True)
        np.divide(mass, totals, out=mass, where=totals > 0)
        margins, uncertain, switches = [], [], []
        for uid, label, row in zip(native['unit_ids'], labels, mass):
            if label < 0:
                margins.append(None)
                continue
            top = int(row.argmax())
            first = row[top]
            row[top] = 0
            second = row.max()
            margins.append(float(first - second))
            if top != label:
                switches.append(uid)
            if second >= .8 * first:
                uncertain.append(uid)
        native.update(topic_margin=margins, scale_ambiguous=uncertain, scale_switches=switches,
                      margin_rule='top two shares of W * row L2 norm of H; second >= 0.8 * first')
        native['metrics'].update(ambiguous_count=sum(bool(items) for items in secondary),
                                 scale_ambiguous_count=len(uncertain), scale_switch_count=len(switches))
    similarities = cosine_similarity(model.components_)
    native.update(parameters=params, iterations=model.n_iter_, document_topic=weights.tolist(),
                  topic_term=_matrix(model.components_), terms=_terms(model.components_, native['vocabulary']),
                  score_type='NMF weight (not probability)', primary='first positive maximum; all zero uncovered',
                  secondary_rule='other weights >= 0.8 * primary', secondary=secondary,
                  ambiguous=[uid for uid, items in zip(native['unit_ids'], secondary) if items],
                  near_duplicate_topics=np.argwhere(np.triu(similarities, 1) >= 0.95).tolist())
    return labels, scores


def _kmeans(x, k, seed, native):
    params = dict(n_clusters=k, n_init=10, init='k-means++', algorithm='lloyd',
                  random_state=seed, max_iter=300, tol=1e-4)
    if x.shape[0] > 2000 or x.shape[1] * k > 500_000:
        params.update(n_init=3, max_iter=150)
    model = KMeans(**params).fit(x)
    if native is None:
        return model.labels_, None
    centers = model.cluster_centers_
    scores = np.empty(x.shape[0])
    for label, center in enumerate(centers):
        selected = model.labels_ == label
        if selected.any():
            scores[selected] = cosine_similarity(x[selected], center[None, :]).ravel()
    native.update(parameters=params, iterations=model.n_iter_, inertia=model.inertia_,
                  score_type='centroid cosine (not probability)', centers=_matrix(centers))
    if 'vocabulary' in native:
        native['terms'] = _terms(centers, native['vocabulary'])
    return model.labels_, scores


def _fuse(x, task):
    # Separate L2-normalized feature spaces: shared vocabulary cannot erase original terms.
    if sparse.issparse(x):
        return sparse.hstack((x, task), format='csr') / np.sqrt(2)
    fused = np.concatenate((x, task), axis=1)
    fused *= 1 / np.sqrt(2)
    return fused


def _semantic(ctx, units, native, task=None, research=False, view=None):
    texts = [u['text'] for u in (view if view is not None else units)]
    inputs = texts if task is None else texts + [u['text'] for u in task]
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / 'vectors.npy')
        meta = _worker(ctx, 'encode', texts=inputs, matrix=path)
        truncated = [u['id'] for u, length in zip(units, meta['token_lengths'][:len(units)], strict=True)
                     if length > meta['config']['max_seq_length']]
        native.update(encoder=meta, truncated=truncated)
        if truncated:
            native['warnings'].append(f'BGE truncated {len(truncated)} texts')
        x = np.load(path, allow_pickle=False)
        nonzero = np.any(x[:len(units)], axis=1)
        if task is not None:
            meta['view_order'] = ['original', native['view'].split('+')[-1]]
            meta['unit_ids'] = native['unit_ids']
            x = _fuse(x[:len(units)], x[len(units):])
        if not nonzero.all():
            meta['unit_ids'] = native['unit_ids']
            native['uncovered'].extend(u['id'] for u, ok in zip(units, nonzero) if not ok)
            units = [u for u, ok in zip(units, nonzero) if ok]
            native['unit_ids'] = [u['id'] for u in units]
            x = x[nonzero]
            texts = [text for text, ok in zip(texts, nonzero) if ok]
        if ctx.route == 'B2' and len(units) >= 2:
            if task is not None or not nonzero.all():
                np.save(path, x, allow_pickle=False)
            options = dict(options=settings(ctx, len(units), None)) if research else {}
            info = _worker(ctx, 'topics', matrix=path, texts=texts, seed=ctx.seed, **options)
            native['bertopic'] = info
            if 'error' in info:
                native['warnings'].append(info['error'])
        return x, units


def _density_evidence(units, x, labels, native):
    # Keep HDBSCAN membership untouched. Score against the centroid to break strength
    # ties and report nearest competing groups for review, never to absorb outliers.
    clusters = np.unique(labels[labels >= 0])
    metrics = native['metrics']
    metrics.update(noise_count=len(native['noise']), noise_fraction=native['noise_fraction'])
    if not len(clusters):
        return
    centers = []
    centrality = np.zeros(len(labels))
    for label in clusters:
        indices = np.flatnonzero(labels == label)
        rows = x[indices]
        center = rows.mean(axis=0)
        centers.append(center)
        centrality[indices] = cosine_similarity(rows, center[None, :]).ravel()
    native.update(centrality=centrality.tolist(), noise_review=[],
                  evidence_rule='descending membership strength, centroid cosine for ties; distinct examples first')
    indices = np.flatnonzero(labels < 0)
    centers = np.asarray(centers)
    for start in range(0, len(indices), 256):
        batch = indices[start:start+256]
        for index, row in zip(batch, cosine_similarity(x[batch], centers)):
            best = int(row.argmax())
            score = float(row[best])
            row[best] = -np.inf
            native['noise_review'].append(dict(id=units[index]['id'], nearest_label=int(clusters[best]),
                                               cosine=score, margin=score-float(row.max()) if len(row)>1 else None))
    return centrality


def _groups(units, labels, scores, native, centrality=None):
    groups, hints, details = [], [], []
    for label in sorted(set(labels) - {-1}):
        indices = np.flatnonzero(labels == label)
        if centrality is not None:
            ranked = indices[np.lexsort((-centrality[indices], -scores[indices]))]
        else:
            ranked = indices[np.argsort(-scores[indices], kind='stable')]
        # Context.explain shows the first ten. Interleave extremes, then fill by quantiles.
        positions = [0, len(ranked)-1, *np.linspace(0, len(ranked)-1, min(10, len(ranked)), dtype=int)]
        order = dict.fromkeys([*(ranked[p] for p in positions), *ranked])
        if centrality is not None:
            unique = {}
            for i in order:
                unique.setdefault(units[i]['text'], i)
            order = dict.fromkeys([*unique.values(), *order])
        ids = [units[i]['id'] for i in order]
        words = native.get('terms', {}).get(str(label), [])
        groups.append(ids)
        hints.append('、'.join(word for word, _ in words) or '按语义向量分组')
        details.append(dict(label=int(label), members=ids, representative=ids[0], boundary=units[ranked[-1]]['id'],
                            examples=ids[:10], example_fraction=min(10,len(ids))/len(ids),
                            modules=dict(Counter(units[i]['module'] for i in order))))
    native.update(groups=details, effective_clusters=len(groups), labels=labels.tolist(), scores=scores.tolist())
    native['uncovered'].extend(u['id'] for u, label in zip(units, labels, strict=True) if label == -1)
    return groups, hints


def cluster(ctx, units):
    """B1 also accepts D1's abstract texts; IDs continue to refer to original units."""
    return _cluster(ctx, units, 'cluster_native' if ctx.route == 'D1' else 'native', False)


def discover(ctx):
    ctx.metrics.update(p1_count=0, p1_valid=0, pairs=0, constraints=0, conflicts=0,
                       satisfaction=None, conflict_rate=None, chosen_k=0, candidates=0, p2_changed=False)
    return _cluster(ctx, ctx.units, 'native', True)


def abstract_units(ctx):
    """P1-only ablation. Do not replace the evidence held by the context."""
    rows = phrases(ctx, ctx.units)
    ctx.check()
    ctx.save('p1', rows)
    return [dict(u, text=row['phrase'] or u['text']) for u, row in zip(ctx.units, rows, strict=True)]


def _views(ctx, units, native):
    native['view'] = 'original'
    if not ctx.config['p1']:
        if ctx.route in ('A1', 'B1'):
            task = [dict(text=_focus(u['text'], ctx.axis)) for u in units]
            changed = sum(t['text'] != u['text'] for t, u in zip(task, units))
            ctx.metrics['focus_changed'] = changed
            if changed:
                native.update(view='original+focus', view_weights=[.5, .5])
                if ctx.route == 'A1' and ctx.axis == 'behavior':
                    native['view'] = 'predicate+focus'
                    return [dict(u, text=surface(u['text'], ctx.axis)) for u in units], task
                return units, task
        if ctx.axis == 'behavior':
            native['view'] = 'predicate'
            return [dict(u, text=surface(u['text'], ctx.axis)) for u in units], None
        return units, None
    rows = phrases(ctx, units)
    native.update(view='original+task', view_weights=[.5, .5], phrases=rows)
    # Insufficient evidence: repeat the unenhanced view, never invent a phrase.
    task = [dict(text=row['phrase'] or surface(u['text'], ctx.axis)) for u, row in zip(units, rows)]
    return units, task


def _partition(ctx, units, x, native, research):
    fit = _nmf if ctx.route == 'A2' else _kmeans
    limit = native['distinct_vectors']
    if ctx.route == 'A2':
        limit = min(limit, x.shape[1])
    if not research:
        with threadpool_limits(limits=1):
            return fit(x, min(ctx.k, limit), ctx.seed, native)
    options = settings(ctx, len(units), limit)
    candidates = []
    with threadpool_limits(limits=1):
        for option in options:
            ctx.check()
            labels, scores = fit(x, **option, native=native if len(options) == 1 and ctx.route != 'D1' else None)
            candidates.append(dict(parameters=option, labels=labels))
        if ctx.route == 'D1':
            # Compare a lexical and semantic partition at the same target granularity.
            # One-hot lexical co-membership adds no dependence on numeric label order.
            ctx.check()
            lexical = _features(ctx, [dict(text=surface(u['text'], ctx.axis)) for u in units],
                                None, normalize=True, mode='char')
            anchor = len(options) // 2 if ctx.config['granularity'] == 'auto' else 0
            k = min(options[anchor]['k'], _distinct(lexical))
            lex_labels, _ = _kmeans(lexical, k, ctx.seed, None)
            native.update(consensus_views=dict(lexical=lex_labels, semantic=candidates[anchor]['labels']),
                          lexical_k=k, semantic_anchor=anchor)
            if 1 < k < len(units):
                joint = np.zeros((len(units), x.shape[1] + k), dtype=x.dtype)
                joint[:, :x.shape[1]] = x
                joint[np.arange(len(units)), x.shape[1] + lex_labels] = 1
                joint *= 1 / np.sqrt(2)
                for option in options:
                    ctx.check()
                    labels, _ = fit(joint, **option, native=None)
                    candidates.append(dict(parameters=option, labels=labels, space='semantic+lexical_partition'))
    chosen = select(ctx, units, x, candidates, native)
    if len(candidates) > 1 or ctx.route == 'D1':
        # Refit only the winner rather than retaining every dense topic-term matrix.
        ctx.check()
        with threadpool_limits(limits=1):
            winner = candidates[chosen]
            if 'space' in winner:
                native['partition_space'] = winner['space']
                x = joint
            labels, scores = fit(x, **winner['parameters'], native=native)
        if not np.array_equal(labels, candidates[chosen]['labels']):
            raise RuntimeError('复算的划分与候选不一致')
    return labels, scores


def _cluster(ctx, units, artifact, research):
    ctx.check()
    if ctx.axis not in ('behavior', 'knowledge') or ctx.route not in ('A1', 'A2', 'B1', 'B2', 'D1'):
        raise ValueError('Invalid discovery route or axis')
    eligible = [u for u in units if u['text'].strip()]
    native = dict(route=ctx.route, axis=ctx.axis, sklearn=sklearn.__version__, seed=ctx.seed,
                  unit_ids=[u['id'] for u in eligible], uncovered=[u['id'] for u in units if not u['text'].strip()],
                  warnings=[], groups=[], effective_clusters=0)
    if research:
        native.update(granularity=ctx.config['granularity'], metrics=ctx.metrics)
    if not eligible:
        native['warnings'].append('No nonblank text')
        ctx.save(artifact, native)
        return [], []
    if ctx.route == 'B2' and len(eligible) < 2:
        native['warnings'].append('HDBSCAN requires at least two documents')
        native['uncovered'].extend(native['unit_ids'])
        ctx.save(artifact, native)
        return [], []
    ctx.save(artifact, native)
    view, task = _views(ctx, eligible, native) if research else (eligible, None)
    ctx.check()
    if ctx.route.startswith('A'):
        normalize = research and ctx.route == 'A1'
        x = _features(ctx, view, native, normalize=normalize)
        if task is not None:
            ctx.check()
            extra = {}
            x = _fuse(x, _features(ctx, task, extra, normalize=normalize))
            native['task_offset'] = len(native['vocabulary'])
            native['vocabulary'].extend(extra['vocabulary'])
            native['idf'].extend(extra['idf'])
    else:
        x, eligible = _semantic(ctx, eligible, native, task, research, view)
        if not eligible or (ctx.route == 'B2' and len(eligible) < 2):
            native['warnings'].append('Insufficient nonzero embeddings')
            native['uncovered'].extend(native['unit_ids'])
            ctx.save(artifact, native)
            return [], []
    native['distinct_vectors'] = _distinct(x)
    centrality = None
    ctx.check()
    if ctx.route == 'B2':
        info = native['bertopic']
        if 'error' in info:
            native['uncovered'].extend(native['unit_ids'])
            ctx.save(artifact, native)
            return [], []
        if research:
            results = info['candidates']
            candidates = [dict(parameters=result['hdbscan'], labels=np.asarray(result['labels'])) for result in results]
            info = results[select(ctx, eligible, x, candidates, native)]
            native['bertopic'] = info
        native['terms'] = info['terms']
        labels = np.asarray(info['labels'])
        scores = np.asarray(info['strengths']) if info['strengths'] is not None else np.zeros(len(labels))
        native.update(score_type='HDBSCAN membership strength' if info['strengths'] is not None else 'unavailable',
                      noise_fraction=float(np.mean(labels == -1)),
                      noise=[u['id'] for u, label in zip(eligible, labels) if label == -1])
        if research:
            centrality = _density_evidence(eligible, x, labels, native)
        if not np.any(labels >= 0):
            native['warnings'].append('All documents are HDBSCAN noise')
    else:
        native['requested_k'] = ctx.k if not research or ctx.config['granularity'] == 'fixed' else None
        labels, scores = _partition(ctx, eligible, x, native, research)
    ctx.check()
    result = _groups(eligible, labels, scores, native, centrality)
    ctx.save(artifact, native)
    return result


def run(ctx):
    groups, hints = cluster(ctx, ctx.units)
    ctx.check()
    return ctx.explain(groups, hints) if groups else []
