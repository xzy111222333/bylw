from __future__ import annotations

import hashlib
import json
import re
from time import perf_counter

from lab_data import specification
from lab_remote import HOST, MODEL, get_key, normalize, payload, send
from local_pipelines import DEDUCTION, PRAISE, run_local
from standard import VERSION

ANALYSIS_METHODS = [
    {
        'id': 'keyword-rules',
        'name': '关键词与正则规则',
        'family': '规则方法',
        'remote': False,
        'available': True,
        'cost_note': '本地免费运行，不调用外部接口',
        'description': '按标点与扣分规则拆分独立问题，映射常见课程操作知识点并识别共享扣分组。',
    },
    {
        'id': 'tfidf-linear-svc',
        'name': '字符 TF-IDF · 线性 SVM',
        'family': '传统监督学习',
        'remote': False,
        'available': True,
        'cost_note': '本地免费运行（基于开发集特征）',
        'description': '先用规则拆句与扣分组，再以字符级 TF-IDF + Linear SVC 分类知识点与表现。',
    },
    {
        'id': 'tfidf-logistic-regression',
        'name': '字符 TF-IDF · 逻辑回归',
        'family': '传统监督学习',
        'remote': False,
        'available': True,
        'cost_note': '本地免费运行（基于开发集特征）',
        'description': '先用规则拆句与扣分组，再以字符级 TF-IDF + Logistic Regression 分类。',
    },
    {
        'id': 'llm-review',
        'name': 'GPT-6.3 Astra · 两遍自动复核',
        'family': '大语言模型 API',
        'remote': True,
        'available': bool(get_key()),
        'cost_note': '每段抽取与复核各调用一次付费 API，无效结构最多显式修复一次，费用按实际 Token 计费',
        'description': '按文件边界抽取完整评语，再检查遗漏、重复、知识点与扣分关联，保留请求响应及证据位置。',
    },
    {
        'id': 'llm-direct',
        'name': '大语言模型 · 直接抽取',
        'family': '大语言模型 API',
        'remote': True,
        'available': bool(get_key()),
        'cost_note': '需调用外部付费模型 API，费用按实际 Token 计费（运行前无法精确预估，以服务端返回为准）',
        'description': '将完整脱敏评语与全量知识点规范发送给大模型，一次完成拆分、分类与扣分关联。',
    },
    {
        'id': 'llm-module',
        'name': '大语言模型 · 课程模块约束',
        'family': '大语言模型 API',
        'remote': True,
        'available': bool(get_key()),
        'cost_note': '需调用外部付费模型 API，费用按实际 Token 计费（运行前无法精确预估，以服务端返回为准）',
        'description': '在同模型与同提示下按作业模块（Word/Excel/PPT）收窄可选知识点范围，减少跨类混淆。',
    },
]

SOURCE_LABELS = {
    'GPT': 'GPT 模型预测',
    'Gemini': 'Gemini 模型预测',
    'DeepSeek': 'DeepSeek 模型预测',
    'keyword-rules': '关键词规则预测',
    'tfidf-linear-svc': 'TF-IDF 线性SVM预测',
    'tfidf-logistic-regression': 'TF-IDF 逻辑回归预测',
    'llm-review': 'GPT-6.3 Astra 自动复核预测',
    'llm-direct': '大模型直接抽取预测',
    'llm-module': '大模型模块约束预测',
}


def source_label(source_key: str) -> str:
    return SOURCE_LABELS.get(source_key, source_key or '未分析')


def has_shared_deduction(text: str) -> bool:
    return bool(re.search(r'(?:合计|共计?|总计|一起|错误较多).*?(?:扣除?|减)\s*\d+(?:\.\d+)?\s*分', text or ''))


def extract_deduction_tag(text: str) -> str:
    m = DEDUCTION.search(text or '')
    return m.group(0).strip() if m else ''


def is_praise_only(row_status: str, text: str, item_count: int) -> bool:
    if row_status == '仅表扬':
        return True
    stripped = (text or '').strip()
    if not stripped:
        return False
    if item_count == 0 and PRAISE.search(stripped) and len(stripped) <= 36:
        return True
    return False


def execute_single_record(record: dict, method: str, taxonomy_version: str = VERSION) -> tuple[list[dict], list[dict], dict]:
    if taxonomy_version not in (VERSION, 'current'):
        raise ValueError('仅支持当前冻结分类')
    started = perf_counter()
    spec = specification()
    text = record.get('text') or ''
    module = record.get('module')
    meta = dict(engine=method, spec_version=VERSION, taxonomy_version=VERSION, taxonomy_fingerprint=spec['fingerprint'])
    if not text.strip():
        return [], [], dict(meta, empty_comment=True, ms=0.0)
    row = dict(id=record['id'], module=module, text=text)
    if method in ('keyword-rules', 'tfidf-linear-svc', 'tfidf-logistic-regression'):
        res = run_local([row], 'full', spec, [method])[0]
        if res['status'] != 'ok':
            raise RuntimeError(res.get('error') or '本地分类器执行失败')
        normalized = res['outputs'][0]
        meta.update(res['meta'])
    elif method == 'llm-review':
        from automatic_review import review_record
        normalized, review_meta = review_record(record)
        meta.update(review_meta)
    elif method in ('llm-direct', 'llm-module'):
        key = get_key()
        if not key:
            raise RuntimeError('未检测到本机研究用大模型 API 凭据，无法发送外部请求。')
        body, allowed = payload(row, 'full', spec, method, [])
        req_hash = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        response = send(body, key)
        if not isinstance(response, dict):
            raise RuntimeError('大模型返回了无效响应结构。')
        from lab_remote import credentials
        answer = credentials.extract_text(response, 'responses')
        if response.get('status') != 'completed' or not answer:
            raise RuntimeError('大模型响应未完成或缺少有效文本。')
        normalized = normalize(answer, row, allowed, {b['id'] for b in spec['behaviors']}, 'full')
        meta.update(model=response.get('model') or MODEL, endpoint=HOST + '/v1/responses',
                    request_hash=req_hash, usage=response.get('usage'))
    else:
        raise ValueError(f'不支持的分析方法：{method}')
    meta['ms'] = round((perf_counter() - started) * 1000, 2)
    return normalized['items'], normalized['groups'], meta
