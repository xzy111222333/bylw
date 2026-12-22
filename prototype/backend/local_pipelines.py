import re
import subprocess
from time import perf_counter

from method_runner import _make_classifier
from standard import VERSION, normalize_item

LOCAL_METHODS = ('keyword-rules', 'tfidf-logistic-regression', 'tfidf-linear-svc', 'tfidf-complement-nb')
SEMANTIC_METHODS = ('nearest', 'prototype', 'setfit')
SUPPORTED_METHODS = LOCAL_METHODS + SEMANTIC_METHODS
ENGINE_ERRORS = (OSError, ValueError, RuntimeError, ImportError, subprocess.SubprocessError)

# Node names come from the release; aliases require evidence of the operation,
# not merely a result that could have been produced by it.
TERMS = {
    'KW003': '字号|小四|五号|字形|加粗|斜体|下划线', 'KW006': '缩进', 'KW008': '行距|行间距',
    'KW010': '页边距|装订线|上下左右边距', 'KW012': '分栏|栏间距', 'KW013': '分节|分页',
    'KW014': '水印', 'KW015': '首页不同|奇偶页不同', 'KW016': '页眉.*日期|日期.*页眉',
    'KW018': '链接到?前一节|链接到?上一节|仍链接|节间链接|取消链接', 'KW020': '页码',
    'KW023': '(?:未|没有|缺少|漏).{0,5}图片|插入图片', 'KW024': '环绕',
    'KW025': '图片.*(?:大小|尺寸|高度|宽度|位置|定位)', 'KW026': '文本框',
    'KW027': '文本框.*(?:位置|定位|移动)', 'KW028': '文本框.*(?:底纹|外观|边框|填充)',
    'KW030': '艺术字.*(?:效果|阴影|外观)', 'KW033': '(?:表格|单元格).*边[框线]', 'KW034': '表格.*公式',
    'KW035': '筛选收件人|邮件合并.*筛选', 'KW037': '邮件合并.*条件|条件输出', 'KW038': '生成合并|合并结果',
    'KW039': '标题样式|套用.*样式', 'KW040': '修改.*样式|样式.*(?:定义|参数|字号|字体|行距|缩进)',
    'KW041': '(?:新建|创建).*样式', 'KW042': '多级.*编号|自动编号', 'KW055': '文献.*编号',
    'KW043': '自动目录|正文目录|(?:生成|插入|创建|手打).*目录|目录.*(?:手打|生成|手工)',
    'KW044': '图目录|表目录|图表目录', 'KW046': '题注.*编号', 'KW048': '交叉引用', 'KW051': '脚注',
    'KW054': '目录.*(?:更新|刷新)|(?:更新|刷新).*目录', 'KW049': '日期.*自动更新|日期域',
    'KW052': '纸张|纸型', 'KW058': '页眉.*(?:引用|章节)', 'KW059': '页[眉脚].*(?:距|边缘)',
    'KE002': '字体|字号|字形|文字颜色|加粗|斜体|文字格式', 'KE003': '边框|边线', 'KE004': '表格样式',
    'KE005': '序列填充|自定义序列|填充柄', 'KE006': '数据验证|数据有效性', 'KE013': '条件格式',
    'KE017': '(?:插入|删除|新增).{0,4}[行列]', 'KE023': '小数位|数字格式|日期格式|货币格式', 'KE025': '行高',
    'KE007': '公式', 'KE008': r'(?<![a-z])(?:sum|average|count)(?![a-z])|求和|平均值|计数',
    'KE009': r'(?<![a-z])if(?![a-z])|条件分支|真假值', 'KE010': '取整|round|四舍五入',
    'KE026': '引用|绝对地址|相对地址', 'KE027': 'countifs?|sumifs?|条件计数|条件求和',
    'KE030': 'rank|名次|排名', 'KE031': '时长|时间差|时间间隔', 'KE015': '筛选',
    'KE019': '(?:创建|插入|缺少|没有|缺).{0,4}(?:图表|柱形图|饼图|折线图)', 'KE020': '图表.*(?:选区|数据源|数据来源|数据区域)',
    'KE021': '坐标轴|横轴|纵轴', 'KE028': '数据标签',
    'KP007': '字体|字号', 'KP024': '段落.*(?:对齐|居中)|段首空格', 'KP005': '母版',
    'KP017': '页面顺序|幻灯片顺序|页序', 'KP031': '版式', 'KP006': '(?:对象|图片|节点|形状|文本框).*(?:位置|对齐|大小|尺寸|加宽|宽度|高度)|加宽节点',
    'KP010': '(?:形状|图片).*(?:效果|发光|阴影)', 'KP011': '图片素材|图片选错', 'KP016': '音频|背景音乐',
    'KP019': '切换|换页', 'KP025': '超链接|链接|跳转|返回目录', 'KP028': '(?:创建|插入|没有|缺少|缺).*表格',
    'KP012': '数据系列|横轴类别', 'KP013': '图表标题|图例', 'KP020': '坐标轴|横轴|纵轴',
    'KP026': '(?:创建|插入|缺少|没有|缺).*(?:图表|柱形图|饼图|折线图)', 'KP030': '数据标签',
}
DOMAINS = {
    'Word': [('表格', '表格|单元格'), ('页眉、页脚与页码', '页眉|页脚|页码'), ('目录、题注与引用', '目录|题注'),
             ('页面与分节', '页面|分页|分节|边距'), ('邮件合并', '邮件合并'), ('图片与文字对象', '图片|文本框|艺术字'),
             ('样式与编号', '样式|编号'), ('文字与段落', '段落|标题|居中|对齐|字体|文字|字号|缩进')],
    'Excel': [('图表', '图表|图例'), ('筛选与结果整理', '筛选|字段标题'), ('公式与计算', '公式|计算|金额|合计|函数|补贴'),
              ('数据与单元格', '单元格|数据|录入|字段')],
    'PPT': [('图表', '图表|图例'), ('表格', '表格'), ('对象与布局', '形状|图片|节点|时间轴|年代顺序图'),
            ('文字与段落', '断行|换行|文字|标题'), ('页面与版式', '幻灯片|背景|版式|页面')],
}
CLAUSE = re.compile(r'[^，,；;。！？!?\n]+')
COMPOUND = re.compile(r'整体|复合|(?:、|和|与|及).*(?:均不符|未按.*要求|不符合要求)|上下左右.*不符')
DEDUCTION = re.compile(r'(?:合计|共计?|总计|一起)?\s*(?:不扣分|(?:扣除?|减)\s*(\d+(?:\.\d+)?)\s*分)')
PRAISE = re.compile(r'(?:全部|完全|均|都)?(?:正确|做得很好|优秀|无误|没有错误|无错误|很好|不错|完成得很好|符合要求|无问题)')
SCOPE = re.compile(r'奇数页|偶数页|首页|封面|末页|(?:第|前|后)?[一二三四五六七八九十百\d]+(?:至[一二三四五六七八九十百\d]+)?[页节行列段张]|未全部|部分|全文')
MANIFESTATIONS = [
    ('IM02', '多出|多余|重复|多写|叠加'),
    ('IM05', '代替|手[工打动]|模拟|而不是用|直接贴|未用页码域|用空格'),
    ('IM04', '表格.*(?:未|没有)居中|位置.*(?:错|不)|错行|偏了|顺序.*(?:错|不)|放在.*而非|插错|放错|引用到其他行'),
    ('IM03', '断行|仍链接|写反|相反|选错|应为|该用.+而不是|金额.*错|(?:字号|样式)未(?:达|按)|(?:格式|参数|数值|显示|颜色|目标).*(?:错误|不符|不是|不一致|写错)'),
    ('IM01', '没有|未(?!按|达|正确)|缺|遗漏|漏[了掉]|无页码|无目录|仅|只[有用应在覆]|空值'),
]


def segment(row, task):
    text = row['text']
    if task == 'single':
        match = DEDUCTION.search(text)
        groups = [dict(id='G1', amount=float(match[1] or 0), evidence=match[0].strip())] if match else []
        return [dict(start=0, end=len(text), evidence=text, deduction_group_id='G1' if match else None)], groups
    items, groups, pending = [], [], []
    for clause in CLAUSE.finditer(text):
        raw = clause.group()
        offset = 0
        for match in [*DEDUCTION.finditer(raw), None]:
            fragment = raw[offset:match.start() if match else None]
            evidence = fragment.strip(' ：:，、\t')
            if evidence and not PRAISE.fullmatch(evidence) and evidence not in ('错误较多', '少量错误', '该项错误较多'):
                start = clause.start() + offset + fragment.index(evidence)
                end = start + len(evidence)
                # Comma-separated parameter lists followed by one collective
                # judgement are a single evidence span, not separate violations.
                if COMPOUND.search(evidence):
                    while pending and text[pending[-1]['end']:start].strip() in ('，', ',') and _status(pending[-1]['evidence']) == 'IS05':
                        start = pending.pop()['start']
                        items.pop()
                    evidence = text[start:end]
                item = dict(start=start, end=end, evidence=evidence, deduction_group_id=None)
                pending.append(item)
                items.append(item)
            if match:
                gid = f'G{len(groups)+1}'
                groups.append(dict(id=gid, amount=float(match[1] or 0), evidence=match[0].strip()))
                targets = pending if re.search('合计|共|总计|一起', match[0]) else pending[-1:]
                for target in targets:
                    target['deduction_group_id'] = gid
                pending.clear()
                offset = match.end()
        if text[clause.end():clause.end()+1] == '\n':
            pending.clear()
    return items, groups


def _status(text):
    if re.search('未交|未提交|没有提交|交错|提交错|错误文件|文件.*(?:打不开|缺失)|任务缺失', text):
        return 'IS04'
    if re.search('无相关信息|未提及|没有相关信息', text):
        return 'IS06'
    if re.search('无法判断|矛盾|不确定|可能有误|看不清', text):
        return 'IS05'
    if PRAISE.fullmatch(text) or re.search('(?<![不未])符合要求|没有问题|均正确|无误$', text):
        return 'IS03'
    if re.search('建议|注意|提醒|请检查|可以|应设为|应为|最好|请将', text) and not re.search('实际|未[设添插]|缺少|错误|不符|有误|而非', text):
        return 'IS02'
    return 'IS01' if re.search('错|误|未|没有|缺|不|问题|漏|多|重复|偏|反|代替|手[打工动]|模拟|只|仅|断行|异常|空值|仍链接|无[页目]|叠加|直接贴', text) else 'IS05'


def _nodes(part, categories):
    text, module = part['text'], part['module']
    hits = {c['id']: c for c in categories if c['module'] == module and
            (c['name'] in text or re.search(TERMS.get(c['id'], r'(?!)'), text, re.I))}
    # Prefer the evidenced specific operation over generic or incidental terms.
    for specific, generic in [({'KW054'}, {'KW043', 'KW020', 'KW044'}), ({'KW044'}, {'KW043'}),
                              ({'KW049'}, {'KW016'}), ({'KW027', 'KW028'}, {'KW026'}),
                              ({'KW040', 'KW041'}, {'KW039', 'KW003', 'KW006', 'KW008'}),
                              ({'KE013'}, {'KE002'}), ({'KE027'}, {'KE008'}), ({'KP005'}, {'KP031'})]:
        if hits.keys() & specific:
            for kid in generic:
                hits.pop(kid, None)
    if len(hits) > 1:
        hits.pop('KE007', None)
    if re.search('字段标题|筛选结果.*(?:错行|位置)', text):
        hits.pop('KE015', None)
    if re.search('目录.*(?:条目|清单).*(?:少|缺)|目录.*缺.*条目', text):
        hits.pop('KW043', None)
        hits.pop('KW044', None)
    return hits


def rule(part, categories):
    text, module = part['text'], part['module']
    status = _status(text)
    hits = {} if status in ('IS04', 'IS06') else _nodes(part, categories)
    node = next(iter(hits.values())) if len(hits) == 1 else None
    domains = {n['group'] for n in hits.values()}
    group = next(iter(domains)) if len(domains) == 1 else ''
    if not hits and status not in ('IS04', 'IS06'):
        group = next((g for g, pat in DOMAINS[module] if re.search(pat, text)), '')
    if module == 'Word' and re.search('对齐|居中', text) and re.search('整体|复合', text):
        node = None
    detail = next((d for d in node['optional_details'] if d in text), '') if node else ''
    if node and node['id'] == 'KW020' and not detail:
        if re.search('起算|连续|起始', text):
            detail = '起算或连续性'
        elif re.search('数字样式|数字格式|罗马|阿拉伯', text):
            detail = '数字样式'
        elif re.search('缺|没有|未显示|未插入页码|位置|页顶|页底', text):
            detail = '显示或位置'
    manifestation = precision = None
    if status == 'IS01':
        if COMPOUND.search(text):
            precision = 'EP02'
        else:
            if not re.search('缺.*或.*错|错.*或.*缺|未完成或|未正确', text):
                manifestation = next((bid for bid, pat in MANIFESTATIONS if re.search(pat, text)), None)
            precision = 'EP01' if manifestation else 'EP03'
    return dict(knowledge_id=node['id'] if node else None, group=group, optional_detail=detail,
                issue_status=status, manifestation_id=manifestation, evidence_precision=precision,
                scope='、'.join(dict.fromkeys(SCOPE.findall(text))), candidates=list(hits))


def classify(method, parts, spec):
    if method == 'keyword-rules':
        return [rule(p, spec['categories']) for p in parts]
    predictions = [dict(knowledge_id=None, manifestation_id=None) for _ in parts]
    for module in {p['module'] for p in parts}:
        positions = [i for i, p in enumerate(parts) if p['module'] == module]
        train = [row for row in spec['train'] if row['module'] == module]
        if not train:
            continue
        features, classifier = [step for _, step in _make_classifier(method, spec['seed']).steps]
        matrix = features.fit_transform([r['text'] for r in train])
        tests = features.transform([parts[i]['text'] for i in positions])
        for field in ('knowledge_id', 'manifestation_id'):
            indices = [i for i, r in enumerate(train) if r[field]]
            labels = [train[i][field] for i in indices]
            if len(set(labels)) < 2:
                continue
            classifier.fit(matrix[indices], labels)
            for index, (pos, label) in enumerate(zip(positions, classifier.predict(tests))):
                if tests.indptr[index] != tests.indptr[index + 1]:
                    predictions[pos][field] = str(label)
    return predictions


def _project(item, pred, context, module, nodes, covered):
    kid = pred['knowledge_id']
    hits = context['candidates']
    # A closed-set classifier always returns a label, even outside its training
    # vocabulary. Do not force a domain, an unknown or an unseen operation into it.
    if not kid or nodes[kid]['module'] != module or (covered is not None and (kid not in covered or covered.isdisjoint(hits))):
        kid = None
    if (not context['knowledge_id'] and (hits or context['group'])) or context['issue_status'] in ('IS04', 'IS05', 'IS06'):
        kid = None
    bid = pred['manifestation_id'] if context['evidence_precision'] == 'EP01' else None
    precision = 'EP03' if not bid and context['evidence_precision'] == 'EP01' else context['evidence_precision']
    data = dict(item, knowledge_id=kid, group=nodes[kid]['group'] if kid else context['group'],
                optional_detail=context['optional_detail'] if kid and kid == context['knowledge_id'] else '',
                issue_status=context['issue_status'], scope=context['scope'], manifestation_id=bid,
                evidence_precision=precision, candidates=pred.get('candidates', []),
                top_behavior=pred.get('manifestation_id_top'), top_probability=pred.get('knowledge_id_probability'))
    return normalize_item(data, module, VERSION)


def run_local(rows, task, spec, methods):
    if task not in ('single','full') or len(set(methods)) != len(methods) or not set(methods) <= set(SUPPORTED_METHODS):
        raise ValueError('未知任务或方法重复、无效')
    nodes = {c['id']: c for c in spec['categories']}
    if any(row['module'] not in DOMAINS for row in rows):
        raise ValueError('课程模块无效')
    covered = set(spec['training_coverage']['knowledge_ids'])
    started = perf_counter()
    segments = [segment(r, task) for r in rows]
    parts = [dict(id=f"{r['id']}:{i}", text=item['evidence'], module=r['module'])
             for r, (items, _) in zip(rows, segments) for i, item in enumerate(items)]
    contexts = classify('keyword-rules', parts, spec)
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
        supervised = method not in ('prototype', 'keyword-rules')
        meta = dict(value.get('meta', {}), taxonomy_version=spec['version'], taxonomy_fingerprint=spec['fingerprint'],
                    training_coverage=spec['training_coverage'] if supervised else None)
        result = dict(method=method, raw=[], outputs=[], status='ok', meta=meta, split_ms=split_ms)
        try:
            if value.get('error'):
                raise RuntimeError(value['error'])
            if method == 'keyword-rules':
                predictions = contexts
            elif method in requested:
                predictions = value.get('predictions', [])
            else:
                predictions = classify(method, parts, spec)
            result['raw'] = predictions
            if len(predictions) != len(parts):
                raise ValueError('预测数与输入片段数不符')
            iterator = iter(zip(predictions, contexts))
            for r, (items, groups) in zip(rows, segments):
                output = []
                for index, item in enumerate(items, 1):
                    pred, context = next(iterator)
                    output.append(_project(dict(item, id=f'I{index}'), pred, context, r['module'], nodes, covered if supervised else None))
                result['outputs'].append(dict(id=r['id'], items=output, groups=groups))
        except ENGINE_ERRORS as error:
            result.update(status='error', error=str(error))
        result['ms'] = round(value.get('ms', (perf_counter()-started)*1000) + split_ms, 3)
        results.append(result)
    return results
