import re
import subprocess
from time import perf_counter

from method_runner import _make_classifier

LOCAL_METHODS = ('keyword-rules', 'tfidf-logistic-regression', 'tfidf-linear-svc', 'tfidf-complement-nb')
SEMANTIC_METHODS = ('nearest', 'prototype', 'setfit')
SUPPORTED_METHODS = LOCAL_METHODS + SEMANTIC_METHODS
ENGINE_ERRORS = (OSError, ValueError, RuntimeError, ImportError, subprocess.SubprocessError)
TERMS = {
    'W003': '字号|小四|五号|字太[大小]', 'W005': '对齐|居中|靠左|靠右',
    'W016': '页眉', 'W020': '页码', 'W043': '目录', 'E009': r'\bIF\b|IF函数|IF条件|IF判断|嵌套',
    'E015': '筛选', 'E026': '引用|绝对地址|相对地址', 'P005': '母版',
    'P019': '切换|换页', 'P025': '超链接|链接|跳转|返回目录',
}
BEHAVIORS = [('B06','整体|未按.+和.+要求'), ('B05','代替|手工|手打|模拟|而不是用'),
             ('B02','多出|多余|重复'), ('B04','区域|仅|只[有用应在]|错行|偏了|位置|范围|未全部'),
             ('B01','没有|未(?!按)|缺少|漏|未插入'), ('B03','写反|相反|应为|格式|参数|不符|错误|选错|不一致')]
CLAUSE = re.compile(r'[^，,；;。！？!?\n]+')
DEDUCTION = re.compile(r'(?:合计|共计?|总计)?\s*(?:不扣分|(?:扣除?|减)\s*(\d+(?:\.\d+)?)\s*分)')
PRAISE = re.compile(r'(?:全部|完全|均|都)?(?:正确|做得很好|优秀|无误|没有错误|无错误|很好|不错|完成得很好|符合要求|无问题)')


def segment(row, task):
    text = row['text']
    if task == 'single':
        return [dict(start=0, end=len(text), evidence=text, deduction_group_id=None)], []
    items, groups = [], []
    pending = []
    for clause in CLAUSE.finditer(text):
        raw = clause.group()
        match = DEDUCTION.search(raw)
        evidence = raw[:match.start() if match else None].strip(' ：:，、\t')
        if evidence and not PRAISE.fullmatch(evidence) and evidence not in ('错误较多', '少量错误', '该项错误较多'):
            start = clause.start() + raw.index(evidence)
            item = dict(start=start, end=start+len(evidence), evidence=evidence, deduction_group_id=None)
            pending.append(item)
            items.append(item)
        if match:
            gid = f'G{len(groups)+1}'
            groups.append(dict(id=gid, amount=float(match[1] or 0), evidence=match[0].strip()))
            targets = pending if re.search('合计|共|总计', match[0]) else pending[-1:]
            for target in targets:
                target['deduction_group_id'] = gid
            pending.clear()
        if text[clause.end():clause.end()+1] == '\n':
            pending.clear()
    return items, groups


def rule(part, categories):
    text = part['text']
    hits = [c['id'] for c in categories if c['module'] == part['module'] and re.search(TERMS[c['id']], text, re.I)]
    behavior = next((b for b, pattern in BEHAVIORS if re.search(pattern, text)), 'B07')
    return dict(knowledge_id=hits[0] if len(hits)==1 else None, manifestation_id=behavior, candidates=hits)


def classify(method, parts, spec):
    if method == 'keyword-rules':
        return [rule(p, spec['categories']) for p in parts]
    train = spec['train']
    x = [r['text'] for r in train]
    queries = [p['text'] for p in parts]
    model = _make_classifier(method, spec['seed'])
    features, classifier = model.steps[0][1], model.steps[1][1]
    matrix = features.fit_transform(x)
    tests = features.transform(queries)
    predictions = [{} for _ in parts]
    for field in ('knowledge_id', 'manifestation_id'):
        classifier.fit(matrix, [r[field] for r in train])
        for result, label in zip(predictions, classifier.predict(tests)):
            result[field] = str(label)
    return predictions


def run_local(rows, task, spec, methods):
    if task not in ('single','full') or len(set(methods)) != len(methods) or not set(methods) <= set(SUPPORTED_METHODS):
        raise ValueError('未知任务或方法重复、无效')
    started = perf_counter()
    segments = [segment(r, task) for r in rows]
    parts = [dict(id=f"{r['id']}:{i}", text=item['evidence'], module=r['module'])
             for r, (items, _) in zip(rows, segments) for i, item in enumerate(items)]
    split_ms = (perf_counter()-started)*1000
    requested = [m for m in methods if m in SEMANTIC_METHODS]
    semantic_values = {}
    if requested and parts:
        try:
            import semantic
            semantic_values = semantic.classify(parts, spec, requested)
        except ENGINE_ERRORS as error:
            semantic_values = {m: dict(error=str(error)) for m in requested}
    results = []
    for method in methods:
        started = perf_counter()
        value = semantic_values.get(method, {})
        result = dict(method=method, raw=[], outputs=[], status='ok', meta=value.get('meta', {}), split_ms=split_ms)
        try:
            if value.get('error'):
                raise RuntimeError(value['error'])
            predictions = [] if not parts else (value.get('predictions', []) if method in requested else classify(method, parts, spec))
            result['raw'] = predictions
            if len(predictions) != len(parts):
                raise ValueError('预测数与输入片段数不符')
            iterator = iter(predictions)
            for r, (items, groups) in zip(rows, segments):
                output = []
                for item in items:
                    pred = next(iterator)
                    output.append(dict(item, knowledge_id=pred['knowledge_id'], manifestation_id=pred['manifestation_id'],
                                       candidates=pred.get('candidates', []), top_behavior=pred.get('manifestation_id_top'),
                                       top_probability=pred.get('knowledge_id_probability')))
                result['outputs'].append(dict(id=r['id'], items=output, groups=groups))
        except ENGINE_ERRORS as error:
            result.update(status='error', error=str(error))
        result['ms'] = round(value.get('ms', (perf_counter()-started)*1000) + split_ms, 3)
        results.append(result)
    return results
