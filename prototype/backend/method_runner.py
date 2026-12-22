from __future__ import annotations

import argparse
import hashlib
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import make_pipeline
from sklearn.svm import LinearSVC

from evaluation_split import check_partitions
from standard import VERSION, release

METHODS = ('keyword-rules', 'tfidf-logistic-regression', 'tfidf-linear-svc', 'tfidf-complement-nb', 'majority-ensemble')


def _read_jsonl(path: Path, *, labeled: bool) -> list[dict[str, Any]]:
    rows = []
    for line_number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            raise ValueError(f'{path.name}:{line_number}不是有效JSON：{error.msg}') from error
        required = {'id', 'text'} | ({'label'} if labeled else set())
        if not isinstance(row, dict) or not required.issubset(row):
            raise ValueError(f'{path.name}:{line_number}缺少字段：{", ".join(sorted(required))}')
        if not isinstance(row['id'], str) or not row['id'] or not isinstance(row['text'], str) or not row['text'].strip():
            raise ValueError(f'{path.name}:{line_number}的id和text必须是非空字符串。')
        if labeled and (not isinstance(row['label'], str) or not row['label']):
            raise ValueError(f'{path.name}:{line_number}的label必须是非空字符串。')
        rows.append(row)
    if not rows:
        raise ValueError(f'{path.name}没有可运行的数据。')
    ids = [row['id'] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError(f'{path.name}包含重复id。')
    return rows


def _make_classifier(method: str, random_seed: int):
    vectorizer = TfidfVectorizer(analyzer='char', ngram_range=(1, 3), min_df=1, sublinear_tf=True)
    if method == 'tfidf-logistic-regression':
        classifier = LogisticRegression(C=1.0, max_iter=1000, random_state=random_seed)
    elif method == 'tfidf-linear-svc':
        classifier = LinearSVC(C=1.0, random_state=random_seed)
    elif method == 'tfidf-complement-nb':
        classifier = ComplementNB(alpha=0.5)
    else:
        raise ValueError(f'未知分类器：{method}')
    return make_pipeline(vectorizer, classifier)


def _rule_predict(text: str, rules: dict[str, list[str]]) -> tuple[str | None, list[str]]:
    matched = sorted(label for label, terms in rules.items() if any(term in text for term in terms))
    return (matched[0] if len(matched) == 1 else None), matched



def run_experiment(
    train_rows: list[dict[str, str]],
    predict_rows: list[dict[str, str]],
    *,
    methods: list[str],
    rules: dict[str, list[str]] | None = None,
    taxonomy_version: str,
    repeats: int = 3,
    random_seed: int = 31,
    split_strategy: str = 'provided-fixed-split',
) -> dict[str, Any]:
    if taxonomy_version != VERSION:
        raise ValueError(f'分类标准版本必须为 {VERSION}。')
    if not isinstance(train_rows, list) or not train_rows or not isinstance(predict_rows, list) or not predict_rows:
        raise ValueError('训练样本和预测样本都必须是非空数组。')
    for name, rows, labeled in (('训练', train_rows, True), ('预测', predict_rows, False)):
        for index, row in enumerate(rows):
            required = {'id', 'text'} | ({'label'} if labeled else set())
            if not isinstance(row, dict) or not required.issubset(row):
                raise ValueError(f'{name}样本第{index + 1}条缺少必需字段。')
            if not isinstance(row['id'], str) or not row['id'] or not isinstance(row['text'], str) or not row['text'].strip():
                raise ValueError(f'{name}样本第{index + 1}条的id和text必须是非空字符串。')
            if labeled and (not isinstance(row['label'], str) or not row['label']):
                raise ValueError(f'训练样本第{index + 1}条的label必须是非空字符串。')
        ids = [row['id'] for row in rows]
        if len(ids) != len(set(ids)):
            raise ValueError(f'{name}样本包含重复id。')
    if type(random_seed) is not int or not 0 <= random_seed < 2**32:
        raise ValueError('random_seed必须为32位无符号整数。')
    if split_strategy not in ('fixed_test', 'provided-fixed-split', 'near_duplicate_group'):
        raise ValueError('仅支持预先划分的分区和近重复组隔离。')
    if type(repeats) is not int or not 1 <= repeats <= 20:
        raise ValueError('repeats必须在1到20之间。')
    if not isinstance(methods, list) or not methods or any(method not in METHODS for method in methods) or len(methods) != len(set(methods)):
        raise ValueError('methods必须是无重复且受支持的方法编号。')
    train_ids = {row['id'] for row in train_rows}
    predict_ids = {row['id'] for row in predict_rows}
    if train_ids & predict_ids:
        raise ValueError('训练集和预测集存在相同id，必须先隔离样本。')
    if any(row.get('taxonomy_version', VERSION) != VERSION for rows in (train_rows, predict_rows) for row in rows):
        raise ValueError('样本分类标准版本不一致。')
    labels = sorted({row['label'] for row in train_rows})
    standard = release()
    nodes = {row['id']: row['module'] for row in standard['categories']}
    if any(row['label'] not in nodes or row.get('module', nodes[row['label']]) != nodes[row['label']] for row in train_rows):
        raise ValueError('训练标签必须属于正式冻结稿及对应模块。')
    partition = check_partitions(train_rows, predict_rows)
    if len(labels) < 2 and any(method != 'keyword-rules' for method in methods):
        raise ValueError('监督分类至少需要两个训练类别。')
    rules = rules or {}
    if not isinstance(rules, dict):
        raise ValueError('规则表必须是类别到短语数组的JSON对象。')
    if 'keyword-rules' in methods or 'majority-ensemble' in methods:
        if not rules:
            raise ValueError('关键词规则和多数投票管线需要显式规则表。')
        if any(label not in labels or not isinstance(terms, list) or not terms or any(not isinstance(term, str) or not term for term in terms) for label, terms in rules.items()):
            raise ValueError('规则标签必须存在于训练类别中，每类至少配置一个非空短语。')
    base_methods = [method for method in METHODS[1:4] if method in methods or 'majority-ensemble' in methods]
    predictions_by_method: dict[str, list[list[str | None]]] = {method: [] for method in methods}
    details: dict[str, list[dict[str, Any]]] = {method: [] for method in methods}
    total_started = time.perf_counter()

    train_text = [row['text'] for row in train_rows]
    train_labels = [row['label'] for row in train_rows]
    predict_text = [row['text'] for row in predict_rows]
    for _ in range(repeats):
        predicted = {}
        for method in base_methods:
            model = _make_classifier(method, random_seed)
            model.fit(train_text, train_labels)
            predicted[method] = model.predict(predict_text).tolist()
        per_method = {method: [] for method in methods}
        for index, row in enumerate(predict_rows):
            for method in methods:
                if method == 'keyword-rules':
                    label, matched = _rule_predict(row['text'], rules)
                    per_method[method].append({'id': row['id'], 'label': label, 'matched_rule_labels': matched})
                elif method == 'majority-ensemble':
                    votes = [predicted[name][index] for name in METHODS[1:4]]
                    rule_label, matched = _rule_predict(row['text'], rules)
                    if rule_label is not None:
                        votes.append(rule_label)
                    counts = {label: votes.count(label) for label in set(votes)}
                    top = max(counts.values(), default=0)
                    winners = sorted(label for label, count in counts.items() if count == top)
                    chosen = winners[0] if top >= 2 and len(winners) == 1 else None
                    per_method[method].append({'id': row['id'], 'label': chosen, 'votes': votes, 'matched_rule_labels': matched})
                else:
                    per_method[method].append({'id': row['id'], 'label': predicted[method][index]})
        for method in methods:
            details[method] = per_method[method]
            predictions_by_method[method].append([item['label'] for item in per_method[method]])

    for method in methods:
        runs = predictions_by_method[method]
        same_positions = [all(run[index] == runs[0][index] for run in runs[1:]) for index in range(len(predict_rows))]
        for index, item in enumerate(details[method]):
            item['repeat_stable'] = same_positions[index] if repeats > 1 else None
    train_fingerprint = hashlib.sha256(json.dumps(train_rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    predict_fingerprint = hashlib.sha256(json.dumps(predict_rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    runner_bytes = Path(__file__).read_bytes()
    rules_fingerprint = hashlib.sha256(json.dumps(rules, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return {
        'run_id': datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'),
        'status': 'predictions-generated-no-reference-scoring',
        'score': None,
        'taxonomy_version': taxonomy_version,
        'taxonomy_fingerprint': standard['fingerprint'],
        'task': 'single',
        'environment': {'python': platform.python_version(), 'scikit_learn': sklearn.__version__},
        'manifest': {
            'methods': methods,
            'repeats': repeats,
            'random_seed': random_seed,
            'split_strategy': split_strategy,
            'runner_version': '2.0',
            'partition': partition,
            'training_coverage': {'ids': labels, 'total': len(nodes)},
            'runner_sha256': hashlib.sha256(runner_bytes).hexdigest(),
            'rules_sha256': rules_fingerprint,
            'classifier_parameters': {'tfidf-logistic-regression': {'C': 1.0, 'max_iter': 1000}, 'tfidf-linear-svc': {'C': 1.0}, 'tfidf-complement-nb': {'alpha': 0.5}, 'majority-ensemble': {'minimum_votes': 2, 'members': ['keyword-rules', 'tfidf-logistic-regression', 'tfidf-linear-svc', 'tfidf-complement-nb']}},
            'text_features': {'analyzer': 'char', 'ngram_range': [1, 3], 'sublinear_tf': True},
            'rules': rules,
            'train_rows': len(train_rows),
            'predict_rows': len(predict_rows),
            'train_sha256': train_fingerprint,
            'predict_sha256': predict_fingerprint,
            'execution_seconds': round(time.perf_counter() - total_started, 6),
        },
        'repeat_stability': {
            method: {
                'repeat_count': repeats,
                'stable_prediction_count': sum(item['repeat_stable'] for item in details[method]) if repeats > 1 else None,
                'prediction_count': len(predict_rows),
                'rate': sum(item['repeat_stable'] for item in details[method]) / len(predict_rows) if repeats > 1 else None,
            } for method in methods
        },
        'predictions': details,
        'repeat_labels': predictions_by_method,
        'notice': '本次输出只记录方法执行与重复运行一致性。没有独立人工参考判断，因此不计算准确率、F1或方法排名。',
    }


def main() -> None:
    parser = argparse.ArgumentParser(description='运行可复现的中文文本方法组件并保存预测，不自动计算正式分类指标。')
    parser.add_argument('--train', type=Path, required=True, help='JSONL，每行包含id、text、label')
    parser.add_argument('--predict', type=Path, required=True, help='JSONL，每行包含id、text')
    parser.add_argument('--methods', required=True, help='逗号分隔的方法编号')
    parser.add_argument('--taxonomy-version', required=True)
    parser.add_argument('--rules', type=Path, help='规则JSON，键为类别名，值为短语数组')
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--random-seed', type=int, default=31)
    parser.add_argument('--split-strategy', default='provided-fixed-split')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    rules = json.loads(args.rules.read_text(encoding='utf-8-sig')) if args.rules else None
    result = run_experiment(_read_jsonl(args.train, labeled=True), _read_jsonl(args.predict, labeled=False), methods=args.methods.split(','), rules=rules, taxonomy_version=args.taxonomy_version, repeats=args.repeats, random_seed=args.random_seed, split_strategy=args.split_strategy)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'run_id': result['run_id'], 'status': result['status'], 'methods': result['manifest']['methods'], 'score': result['score'], 'output': str(args.output)}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

