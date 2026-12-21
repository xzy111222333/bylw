"""Discovery on frozen unit text. The interpreter never chooses membership."""
from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
import warnings

import numpy as np
from scipy import sparse
import sklearn
from sklearn.cluster import KMeans
from sklearn.decomposition import NMF
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from threadpoolctl import threadpool_limits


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


def _features(ctx, units, native):
    texts = [''.join(u['text'].split()) for u in units]
    mode = getattr(ctx, 'config', {}).get('lexical_features', 'char')
    if mode == 'word':
        tokens = _worker(ctx, 'segment', texts=texts)
        texts = [' '.join(row) for row in tokens]
        vectorizer = TfidfVectorizer(tokenizer=str.split, token_pattern=None, lowercase=False)
    elif mode == 'char':
        vectorizer = TfidfVectorizer(analyzer='char', ngram_range=(1, 3), lowercase=False)
    else:
        raise ValueError('lexical_features must be char or word')
    x = vectorizer.fit_transform(texts).tocsr()
    x.sort_indices()
    native.update(vectorizer=dict(mode=mode, ngram_range=list(vectorizer.ngram_range), lowercase=False,
                                  strip_whitespace=True, norm='l2', smooth_idf=True),
                  vocabulary=vectorizer.get_feature_names_out().tolist(), idf=vectorizer.idf_.tolist())
    return x


def _distinct(x):
    if sparse.issparse(x):
        return len({(x.indices[a:b].tobytes(), x.data[a:b].tobytes())
                    for a, b in zip(x.indptr, x.indptr[1:])})
    return len({row.tobytes() for row in x})


def _terms(rows, vocabulary):
    return {str(i): [[vocabulary[j], float(row[j])] for j in np.argsort(-row, kind='stable')[:12] if row[j] > 0]
            for i, row in enumerate(rows)}


def _nmf(x, k, seed, native):
    params = dict(n_components=min(k, x.shape[1]), init='random', random_state=seed, solver='cd',
                  alpha_W=0.0, alpha_H=0.0, l1_ratio=0.0, max_iter=400, tol=1e-4)
    model = NMF(**params)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        weights = model.fit_transform(x)
    native['warnings'].extend(str(item.message) for item in caught)
    labels = weights.argmax(axis=1)
    scores = weights.max(axis=1)
    labels[scores == 0] = -1
    secondary = [[int(j) for j in np.flatnonzero(row >= 0.8 * score) if j != label] if score else []
                 for row, label, score in zip(weights, labels, scores)]
    similarities = cosine_similarity(model.components_)
    native.update(parameters=params, iterations=model.n_iter_, document_topic=weights.tolist(),
                  topic_term=model.components_.tolist(), terms=_terms(model.components_, native['vocabulary']),
                  score_type='NMF weight (not probability)', primary='first positive maximum; all zero uncovered',
                  secondary_rule='other weights >= 0.8 * primary', secondary=secondary,
                  ambiguous=[uid for uid, items in zip(native['unit_ids'], secondary) if items],
                  near_duplicate_topics=np.argwhere(np.triu(similarities, 1) >= 0.95).tolist())
    return labels, scores


def _kmeans(x, k, seed, native):
    params = dict(n_clusters=k, n_init=10, init='k-means++', algorithm='lloyd',
                  random_state=seed, max_iter=300, tol=1e-4)
    model = KMeans(**params).fit(x)
    centers = model.cluster_centers_
    scores = np.empty(x.shape[0])
    for label, center in enumerate(centers):
        selected = model.labels_ == label
        if selected.any():
            scores[selected] = cosine_similarity(x[selected], center[None, :]).ravel()
    native.update(parameters=params, iterations=model.n_iter_, inertia=model.inertia_,
                  score_type='centroid cosine (not probability)', centers=centers.tolist())
    if 'vocabulary' in native:
        native['terms'] = _terms(centers, native['vocabulary'])
    return model.labels_, scores


def _semantic(ctx, units, native):
    texts = [u['text'] for u in units]
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / 'vectors.npy')
        meta = _worker(ctx, 'encode', texts=texts, matrix=path)
        truncated = [u['id'] for u, length in zip(units, meta['token_lengths'], strict=True)
                     if length > meta['config']['max_seq_length']]
        native.update(encoder=meta, truncated=truncated)
        if truncated:
            native['warnings'].append(f'BGE truncated {len(truncated)} texts')
        x = np.load(path, allow_pickle=False)
        nonzero = np.any(x, axis=1)
        if not nonzero.all():
            meta['unit_ids'] = native['unit_ids']
            native['uncovered'].extend(u['id'] for u, ok in zip(units, nonzero) if not ok)
            units = [u for u, ok in zip(units, nonzero) if ok]
            native['unit_ids'] = [u['id'] for u in units]
            x = x[nonzero]
            if ctx.route == 'B2':
                texts = [u['text'] for u in units]
                np.save(path, x, allow_pickle=False)
        if ctx.route == 'B2' and len(units) >= 2:
            info = _worker(ctx, 'topics', matrix=path, texts=texts, seed=ctx.seed)
            native['bertopic'] = info
            if 'error' in info:
                native['warnings'].append(info['error'])
            else:
                native['terms'] = info['terms']
        return x, units


def _groups(units, labels, scores, native):
    groups, hints, details = [], [], []
    for label in sorted(set(labels) - {-1}):
        indices = np.flatnonzero(labels == label)
        ranked = indices[np.argsort(-scores[indices], kind='stable')]
        # Context.explain shows the first ten. Interleave extremes, then fill by quantiles.
        positions = [0, len(ranked)-1, *np.linspace(0, len(ranked)-1, min(10, len(ranked)), dtype=int)]
        order = dict.fromkeys([*(ranked[p] for p in positions), *ranked])
        ids = [units[i]['id'] for i in order]
        words = native.get('terms', {}).get(str(label), [])
        groups.append(ids)
        hints.append('、'.join(word for word, _ in words) or '按语义向量分组')
        details.append(dict(label=int(label), members=ids, representative=ids[0], boundary=ids[min(1,len(ids)-1)],
                            examples=ids[:10], example_fraction=min(10,len(ids))/len(ids),
                            modules=dict(Counter(units[i]['module'] for i in order))))
    native.update(groups=details, effective_clusters=len(groups), labels=labels.tolist(), scores=scores.tolist())
    native['uncovered'].extend(u['id'] for u, label in zip(units, labels, strict=True) if label == -1)
    return groups, hints


def cluster(ctx, units):
    """B1 also accepts D1's abstract texts; IDs continue to refer to original units."""
    ctx.check()
    if ctx.axis not in ('behavior', 'knowledge') or ctx.route not in ('A1', 'A2', 'B1', 'B2', 'D1'):
        raise ValueError('Invalid discovery route or axis')
    artifact = 'cluster_native' if ctx.route == 'D1' else 'native'
    eligible = [u for u in units if u['text'].strip()]
    native = dict(route=ctx.route, axis=ctx.axis, sklearn=sklearn.__version__, seed=ctx.seed,
                  unit_ids=[u['id'] for u in eligible], uncovered=[u['id'] for u in units if not u['text'].strip()],
                  warnings=[], groups=[], effective_clusters=0)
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
    if ctx.route.startswith('A'):
        x = _features(ctx, eligible, native)
    else:
        x, eligible = _semantic(ctx, eligible, native)
        if not eligible or (ctx.route == 'B2' and len(eligible) < 2):
            native['warnings'].append('Insufficient nonzero embeddings')
            native['uncovered'].extend(native['unit_ids'])
            ctx.save(artifact, native)
            return [], []
    native['distinct_vectors'] = _distinct(x)
    ctx.check()
    if ctx.route == 'B2':
        info = native['bertopic']
        if 'error' in info:
            native['uncovered'].extend(native['unit_ids'])
            ctx.save(artifact, native)
            return [], []
        labels = np.asarray(info['labels'])
        scores = np.asarray(info['strengths']) if info['strengths'] is not None else np.zeros(len(labels))
        native.update(score_type='HDBSCAN membership strength' if info['strengths'] is not None else 'unavailable',
                      noise_fraction=float(np.mean(labels == -1)),
                      noise=[u['id'] for u, label in zip(eligible, labels) if label == -1])
        if not np.any(labels >= 0):
            native['warnings'].append('All documents are HDBSCAN noise')
    else:
        native['requested_k'] = ctx.k
        k = min(ctx.k, native['distinct_vectors'])
        with threadpool_limits(limits=1):
            fit = _nmf if ctx.route == 'A2' else _kmeans
            labels, scores = fit(x, k, ctx.seed, native)
    result = _groups(eligible, labels, scores, native)
    ctx.save(artifact, native)
    return result


def run(ctx):
    groups, hints = cluster(ctx, ctx.units)
    ctx.check()
    return ctx.explain(groups, hints) if groups else []
