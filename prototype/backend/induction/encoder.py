"""Offline CLI workers. BGE runs in semantic/.venv, BERTopic in topics-env."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

import numpy as np


def _digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _encode(texts, output):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from semantic import BASE, FILES, MODEL_ID, MODEL_REVISION, PARAMS, ROOT
    from importlib.metadata import version

    missing = [name for name in FILES if not (BASE / name).is_file()]
    if missing:
        raise RuntimeError(f'Missing {missing}; run semantic.py --setup in semantic/.venv')
    with (BASE / 'model.safetensors').open('rb') as handle:
        weights = hashlib.file_digest(handle, 'sha256').hexdigest()
    if weights != '354763b9b1357bc9c44f62c6be2276321081ed2567773608c0d0785b61d5a026':
        raise ValueError('Unexpected BGE weights for pinned revision')
    pooling = json.loads((BASE / '1_Pooling/config.json').read_text('utf-8'))
    if [key for key in pooling if key.startswith('pooling_mode_') and pooling[key]] != ['pooling_mode_cls_token']:
        raise ValueError('Expected CLS pooling')
    config = dict(model=MODEL_ID, revision=MODEL_REVISION, weights_sha256=weights,
                  files={name: hashlib.sha256((BASE / name).read_bytes()).hexdigest()
                         for name in FILES if name != 'model.safetensors'},
                  device='cpu', pooling=pooling, normalize=True, prefix='', preprocessing='raw-v1',
                  batch_size=PARAMS['batch_size'], max_seq_length=PARAMS['max_seq_length'],
                  versions={name: version(name) for name in ('sentence-transformers', 'transformers', 'torch', 'tokenizers')})
    fingerprint = _digest(json.dumps(config, sort_keys=True))
    folder = ROOT / 'induction-cache' / fingerprint
    folder.mkdir(parents=True, exist_ok=True)
    keys = [_digest(text) for text in texts]
    distinct = dict(zip(keys, texts))
    missing = [key for key in distinct if not (folder / (key + '.npz')).exists()]
    vectors, lengths = {}, {}
    if missing:
        import torch
        from sentence_transformers import SentenceTransformer
        torch.set_num_threads(PARAMS['torch_threads'])
        model = SentenceTransformer(str(BASE), device='cpu', local_files_only=True)
        model.max_seq_length = config['max_seq_length']
        batch = config['batch_size']
        for start in range(0, len(missing), batch):
            chunk = missing[start:start + batch]
            inputs = [distinct[key] for key in chunk]
            token_ids = model.tokenizer(inputs, truncation=False, verbose=False)['input_ids']
            encoded = model.encode(inputs, prompt='', batch_size=batch, normalize_embeddings=True,
                                   convert_to_numpy=True, show_progress_bar=False)
            for key, ids, vector in zip(chunk, token_ids, encoded):
                vectors[key], lengths[key] = vector, len(ids)
                with NamedTemporaryFile(dir=folder, delete=False) as tmp:
                    np.savez(tmp, vector=vector, length=len(ids))
                # Immutable, content-addressed entries: a concurrent reader may hold the winner open.
                source = Path(tmp.name)
                try:
                    (folder / (key + '.npz')).hardlink_to(source)
                except FileExistsError:
                    del vectors[key]  # read the winning vector below
                finally:
                    source.unlink()
    for key in distinct:
        if key not in vectors:
            with np.load(folder / (key + '.npz'), allow_pickle=False) as cached:
                vectors[key], lengths[key] = cached['vector'], int(cached['length'])
    matrix = np.stack([vectors[key] for key in keys])
    if matrix.shape != (len(keys), pooling['word_embedding_dimension']) or not np.isfinite(matrix).all():
        raise ValueError('Invalid local embedding matrix')
    np.save(output, matrix, allow_pickle=False)
    return dict(config=config, fingerprint=fingerprint, text_sha256=keys, cache_hits=len(distinct)-len(missing),
                duplicates=len(keys)-len(distinct), token_lengths=[lengths[key] for key in keys])


def _words(text):
    import jieba
    return [word for word in jieba.cut(text, HMM=False) if word.strip()]


def _topics(payload):
    from bertopic.dimensionality import BaseDimensionalityReduction
    from umap import UMAP
    from importlib.metadata import version

    texts = payload['texts']
    n = len(texts)
    # Tiny samples cannot support a UMAP neighbourhood; decide before fitting.
    reduction = (dict(n_neighbors=min(15, n - 1), n_components=min(5, n - 2), metric='cosine',
                      random_state=payload['seed'], init='random', min_dist=0.0, n_jobs=1) if n >= 6 else None)
    density = dict(min_cluster_size=max(2, min(10, n // 8)), min_samples=1,
                   metric='euclidean', cluster_selection_method='eom', core_dist_n_jobs=1)
    info = dict(versions={name: version(name) for name in ('bertopic', 'hdbscan', 'umap-learn', 'jieba', 'scikit-learn')},
                umap=reduction, hdbscan=density, vectorizer='CountVectorizer jieba HMM=False unigram lowercase=False',
                representation='ClassTfidfTransformer', outlier_recovery=False)
    # BERTopic 0.17.3 squeezes a single feature to a scalar in c-TF-IDF.
    if len({word for text in texts for word in _words(text)}) < 2:
        return dict(info, error='BERTopic c-TF-IDF requires at least two distinct tokens')
    embeddings = np.load(payload['matrix'], allow_pickle=False)
    if 'options' in payload:
        # Reuse one manifold, so changing density does not change the projection.
        if reduction:
            embeddings = UMAP(**reduction).fit_transform(embeddings)
        return {'candidates': [_topic_result(texts, embeddings, dict(info, hdbscan=dict(density, **option)),
                                             BaseDimensionalityReduction()) for option in payload['options']]}
    return _topic_result(texts, embeddings, info, UMAP(**reduction) if reduction else BaseDimensionalityReduction())


def _topic_result(texts, embeddings, info, reducer):
    from bertopic import BERTopic
    from hdbscan import HDBSCAN
    from sklearn.feature_extraction.text import CountVectorizer

    vectorizer = CountVectorizer(tokenizer=_words, lowercase=False, token_pattern=None)
    model = BERTopic(language='chinese', embedding_model=None, umap_model=reducer,
                     hdbscan_model=HDBSCAN(**info['hdbscan']), vectorizer_model=vectorizer, calculate_probabilities=False)
    labels, strengths = model.fit_transform(texts, embeddings=embeddings)
    info['labels'] = list(map(int, labels))
    info['strengths'] = None if strengths is None else strengths.tolist()
    info['terms'] = {str(k): [[word, float(weight)] for word, weight in values if word]
                     for k, values in model.get_topics().items()}
    info['representative_docs'] = {str(k): model.get_representative_docs(k) or [] for k in set(labels)}
    matrix = model.c_tf_idf_.tocsr()
    info['c_tf_idf'] = dict(row_topics=sorted(set(info['labels'])), vocabulary=vectorizer.get_feature_names_out().tolist(),
                            data=matrix.data.tolist(), indices=matrix.indices.tolist(), indptr=matrix.indptr.tolist())
    return info


if __name__ == '__main__':
    request = json.load(sys.stdin)
    if sys.argv[1] == 'encode':
        result = _encode(request['texts'], request['matrix'])
    elif sys.argv[1] == 'segment':
        result = [_words(text) for text in request['texts']]
    elif sys.argv[1] == 'topics':
        result = _topics(request)
    else:
        raise SystemExit('Expected encode, segment or topics')
    json.dump(result, sys.stdout, ensure_ascii=False, allow_nan=False)
