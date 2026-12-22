"""Small, explicitly synthetic development corpus; never an evaluation reference."""
from functools import lru_cache

from standard import release

# Re-annotated examples, not a prefix conversion. Word alignment and generic
# header text have no knowledge node; partial omissions are IM01, not IM04.
TRAIN = {
    'KW003': [('IM03', '正文该用小四而不是三号'), ('IM01', '遗漏了标题字号设置'), ('IM01', '只有第一段用了要求的字号'), ('EP03', '字号有问题')],
    'KW016': [('IM03', '页眉的日期格式不是指定样式'), ('IM03', '页眉日期显示为长日期而非短日期')],
    'KW020': [('IM04', '页码放在页顶而非页底'), ('IM01', '全文缺少页码'), ('IM02', '封面多出页码'), ('IM05', '页码是手工输入的数字')],
    'KW043': [('IM01', '文档没有自动目录'), ('IM05', '目录条目都是手打的'), ('IM02', '自动目录重复生成了两份'), ('EP02', '自动目录的显示与层级整体未达要求')],
    'KE009': [('IM03', 'IF函数真假值分支相反'), ('IM01', '缺少IF判断'), ('IM05', '直接填等级而没有用IF函数'), ('EP03', 'IF函数判断异常')],
    'KE015': [('IM01', '遗漏了数据筛选步骤'), ('IM02', '筛选结果多出不合格记录'), ('IM01', '筛选区域只覆盖了前三行'), ('EP02', '筛选条件与结果整体不符')],
    'KE026': [('IM03', '公式中绝对引用符号写错了'), ('IM04', '公式引用到其他行'), ('IM05', '公式直接写数字代替单元格引用'), ('EP03', '引用有误')],
    'KP005': [('IM01', '没有编辑幻灯片母版'), ('IM01', '母版未应用到所有幻灯片'), ('IM05', '逐张改版式代替母版设置'), ('EP02', '母版的字体及背景整体不满足要求')],
    'KP019': [('IM03', '幻灯片切换效果选错'), ('IM01', '整套幻灯片没有切换效果'), ('IM01', '切换只应用到首页'), ('EP03', '页面切换有问题')],
    'KP025': [('IM03', '超链接跳转目标错误'), ('IM01', '缺少返回目录的超链接'), ('IM02', '重复添加了返回目录的链接'), ('IM01', '仅前三页加入了超链接')],
}

EXAMPLES = {
    'single': [
        {'id': 'S1', 'module': 'Word', 'text': '没有通过标题层级生成自动目录'},
        {'id': 'S2', 'module': 'Excel', 'text': '公式里的单元格引用偏了一行'},
        {'id': 'S3', 'module': 'PPT', 'text': '末页未添加返回目录链接'},
        {'id': 'S4', 'module': 'Word', 'text': '标题用了空格来模拟居中效果'},
    ],
    'full': [
        {'id': 'F1', 'module': 'Word', 'text': '未插入自动目录，标题没有居中，合计扣2分。'},
        {'id': 'F2', 'module': 'Excel', 'text': 'IF条件写反了；没有筛选数据。'},
        {'id': 'F3', 'module': 'PPT', 'text': '全部正确，做得很好。'},
        {'id': 'F4', 'module': 'PPT', 'text': '幻灯片切换效果只用于第一张，扣1分。没有设置母版，不扣分。'},
        {'id': 'F5', 'module': 'Word', 'text': '标题的字号和对齐方式整体不符合要求。'},
    ],
}


@lru_cache(maxsize=1)
def specification():
    spec = release()
    # Fixed-task runs store only definitions, never research quotations or mappings.
    categories = [{k: c[k] for k in ('id', 'module', 'group', 'name', 'definition', 'optional_details')}
                  for c in spec['categories']]
    nodes = {c['id']: c for c in categories}
    manifestations = {b['id'] for b in spec['behaviors']}
    train = []
    for kid, examples in TRAIN.items():
        for index, (label, text) in enumerate(examples):
            if kid not in nodes or label not in manifestations | {'EP02', 'EP03'}:
                raise ValueError('开发样例与冻结分类不兼容。')
            train.append(dict(id=f'{kid}-{index}', text=text, module=nodes[kid]['module'], knowledge_id=kid,
                              issue_status='IS01', manifestation_id=label if label in manifestations else None,
                              evidence_precision='EP01' if label in manifestations else label))
    coverage = dict(knowledge_ids=sorted(TRAIN), covered=len(TRAIN), total=len(nodes),
                    manifestation_ids=sorted({r['manifestation_id'] for r in train if r['manifestation_id']}))
    return dict(version=spec['version'], fingerprint=spec['fingerprint'], status=spec['status'], frozen=True,
                approved=False, categories=categories, behaviors=spec['behaviors'], issue_dimensions=spec['issue_dimensions'],
                train=train, seed=42, training_source='synthetic', training_coverage=coverage)
