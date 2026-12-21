from __future__ import annotations

import hashlib
import json
import re
from time import perf_counter

from lab_data import specification
from lab_remote import HOST, MODEL, get_key, normalize, payload, send
from local_pipelines import DEDUCTION, PRAISE, run_local, segment

BEHAVIOR_PATTERNS = [
    ('B01', '缺少或未完成', re.compile(r'缺[少失]|未[插设添填提启用给做加分]|没有[插设添填提启用做加分]|漏|无页码|无目录')),
    ('B02', '多余或重复', re.compile(r'多[余出写]|重复|保留默认')),
    ('B03', '内容、数值或参数不符', re.compile(r'应为|要求为|字号|磅|厘米|颜色|双线|格式|日期|公式|函数|写反|错误|不对|不符|保留\d+位|排序|名称|文字为')),
    ('B04', '位置或范围不符', re.compile(r'居中|对齐|位置|范围|区域|只[有用应在]|仅|未全部|顶端|底端|奇数页|偶数页|首页|分节|链接到前一节|取消链接|跨页')),
    ('B05', '实现方法不符', re.compile(r'手[工打动]|代替|空格|回车|自定义序列|自动|样式')),
    ('B06', '整体或复合不符合', re.compile(r'整体|全部未|较多|多处')),
]

RULE_KEYWORDS = [
    ('目录', '正文自动目录', '目录与引用'),
    ('页码', '页码设置', '页眉页脚与页码'),
    ('页眉', '页眉设置', '页眉页脚与页码'),
    ('页脚', '页脚设置', '页眉页脚与页码'),
    ('分节', '分节与页面布局', '页面布局'),
    ('页边距', '页边距设置', '页面布局'),
    ('装订线', '装订线设置', '页面布局'),
    ('邮件合并', '邮件合并', '邮件合并'),
    ('艺术字', '艺术字设置', '图文混排'),
    ('文本框', '文本框设置', '图文混排'),
    ('边框', '表格边框设置', '表格排版'),
    ('样式', '样式与段落格式', '样式与段落'),
    ('居中', '段落对齐', '文字与段落'),
    ('对齐', '段落对齐', '文字与段落'),
    ('字号', '字号设置', '文字与段落'),
    ('行距', '段落行距', '文字与段落'),
    ('首行缩进', '段落缩进', '文字与段落'),
    ('脚注', '脚注与尾注', '目录与引用'),
    ('IF', 'IF函数条件判断', '公式与函数'),
    ('SUM', '汇总统计函数', '公式与函数'),
    ('COUNT', '计数统计函数', '公式与函数'),
    ('公式', '公式与函数应用', '公式与函数'),
    ('条件格式', '条件格式', '数据格式'),
    ('数据验证', '数据验证', '数据管理'),
    ('筛选', '数据筛选', '数据管理'),
    ('排序', '数据排序', '数据管理'),
    ('自定义序列', '自定义序列填充', '数据填充'),
    ('图表', '图表制作', '图表与可视化'),
    ('柱形图', '图表制作', '图表与可视化'),
    ('饼图', '图表制作', '图表与可视化'),
    ('引用', '单元格引用', '公式与函数'),
    ('母版', '幻灯片母版', '母版与主题'),
    ('切换', '幻灯片切换效果', '动画与切换'),
    ('动画', '动画效果设置', '动画与切换'),
    ('超链接', '超链接与动作', '交互链接'),
]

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
    'llm-direct': '大模型直接抽取预测',
    'llm-module': '大模型模块约束预测',
}


def source_label(source_key: str) -> str:
    return SOURCE_LABELS.get(source_key, source_key or '未分析')


def classify_nature(text: str) -> tuple[str, str]:
    for bid, bname, pat in BEHAVIOR_PATTERNS:
        if pat.search(text or ''):
            return bid, bname
    return 'B07', '其他或笼统表述'


def has_shared_deduction(text: str) -> bool:
    return bool(re.search(r'(?:合计|共计?|总计|错误较多).*?(?:扣|减)\s*\d+(?:\.\d+)?\s*分', text or ''))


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


def rule_extract_structured(text: str, module: str) -> tuple[list[dict], list[dict]]:
    raw_items, groups = segment({'id': 'tmp', 'text': text, 'module': module}, 'full')
    out_items = []
    for idx, it in enumerate(raw_items, 1):
        ev = it['evidence']
        bid, bname = classify_nature(ev)
        know = '待归类操作点'
        grp = f'{module}综合操作'
        for kw, kname, gname in RULE_KEYWORDS:
            if kw.lower() in ev.lower():
                know, grp = kname, gname
                break
        out_items.append({
            'id': f'R{idx}',
            'knowledge': know,
            'group': grp,
            'behavior': f'{bname}：{ev}',
            'manifestation_id': bid,
            'object': module,
            'evidence': ev,
            'deduction_group_id': it.get('deduction_group_id'),
        })
    return out_items, groups


def execute_single_record(record: dict, method: str, taxonomy_version: str = '') -> tuple[list[dict], list[dict], dict]:
    started = perf_counter()
    text = (record.get('text') or '').strip()
    module = record.get('module') or 'Word'
    if not text:
        return [], [], {'empty_comment': True, 'ms': 0.0}

    if method == 'keyword-rules':
        items, groups = rule_extract_structured(text, module)
        return items, groups, {'engine': 'keyword-rules', 'ms': round((perf_counter() - started) * 1000, 2)}

    if method in ('tfidf-linear-svc', 'tfidf-logistic-regression'):
        spec = specification()
        cat_map = {c['id']: c for c in spec['categories']}
        beh_map = {b['id']: b['name'] for b in spec['behaviors']}
        res = run_local([{'id': record['id'], 'text': text, 'module': module}], 'full', spec, [method])[0]
        if res.get('status') != 'ok':
            raise RuntimeError(res.get('error') or '本地分类器执行失败')
        out = res['outputs'][0]
        items = []
        for idx, it in enumerate(out.get('items', []), 1):
            kid = it.get('knowledge_id')
            bid = it.get('manifestation_id') or 'B07'
            cat = cat_map.get(kid)
            bname = beh_map.get(bid, '其他或笼统表述')
            items.append({
                'id': f'M{idx}',
                'knowledge': cat['name'] if cat else '待归类操作点',
                'group': f'{module}分类预测',
                'behavior': f"{bname}：{it['evidence']}",
                'manifestation_id': bid,
                'object': module,
                'evidence': it['evidence'],
                'deduction_group_id': it.get('deduction_group_id'),
            })
        return items, out.get('groups', []), {
            'engine': method,
            'spec_version': spec['version'],
            'ms': round((perf_counter() - started) * 1000, 2),
        }

    if method in ('llm-direct', 'llm-module'):
        key = get_key()
        if not key:
            raise RuntimeError('未检测到本机研究用大模型 API 凭据，无法发送外部请求。')
        spec = specification()
        cat_map = {c['id']: c for c in spec['categories']}
        beh_map = {b['id']: b['name'] for b in spec['behaviors']}
        row = {'id': record['id'], 'module': module, 'text': text}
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
        items = []
        for idx, it in enumerate(normalized.get('items', []), 1):
            kid = it.get('knowledge_id')
            bid = it.get('manifestation_id') or 'B07'
            cat = cat_map.get(kid)
            bname = beh_map.get(bid, '其他或笼统表述')
            items.append({
                'id': f'L{idx}',
                'knowledge': cat['name'] if cat else '待归类操作点',
                'group': f'{module}大模型抽取',
                'behavior': f"{bname}：{it['evidence']}",
                'manifestation_id': bid,
                'object': module,
                'evidence': it['evidence'],
                'deduction_group_id': it.get('deduction_group_id'),
            })
        return items, normalized.get('groups', []), {
            'engine': method,
            'model': response.get('model') or MODEL,
            'endpoint': HOST + '/v1/responses',
            'request_hash': req_hash,
            'usage': response.get('usage'),
            'ms': round((perf_counter() - started) * 1000, 2),
        }

    raise ValueError(f'不支持的分析方法：{method}')
