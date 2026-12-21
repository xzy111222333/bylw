"""Small, explicitly synthetic development corpus; never an evaluation reference."""
import json
from pathlib import Path

DRAFT = Path(__file__).resolve().parents[2] / '研究过程记录/07_统一分类标准/分类标准草案.json'
TRAIN = {
    'W003': [('B03', '正文该用小四而不是三号'), ('B01', '遗漏了标题字号设置'), ('B04', '只有第一段用了要求的字号'), ('B07', '字号有问题')],
    'W005': [('B03', '段落对齐选成左对齐了'), ('B01', '缺少段落居中设置'), ('B05', '用空格代替段落居中'), ('B06', '段落对齐和缩进未按整体要求设置')],
    'W016': [('B03', '页眉的日期格式不是指定样式'), ('B02', '页眉多写了一个日期'), ('B01', '未填写页眉文字'), ('B07', '页眉文字有误')],
    'W020': [('B04', '页码放在页顶而非页底'), ('B01', '全文缺少页码'), ('B02', '封面多出页码'), ('B05', '页码是手工输入的数字')],
    'W043': [('B01', '文档没有自动目录'), ('B05', '目录条目都是手打的'), ('B02', '自动目录重复生成了两份'), ('B06', '自动目录的显示与层级整体未达要求')],
    'E009': [('B03', 'IF函数真假值分支相反'), ('B01', '缺少IF判断'), ('B05', '直接填等级而没有用IF函数'), ('B07', 'IF函数判断异常')],
    'E015': [('B01', '遗漏了数据筛选步骤'), ('B02', '筛选结果多出不合格记录'), ('B04', '筛选区域只覆盖了前三行'), ('B06', '筛选条件与结果整体不符')],
    'E026': [('B03', '公式中绝对引用符号写错了'), ('B04', '公式引用到其他行'), ('B05', '公式直接写数字代替单元格引用'), ('B07', '引用有误')],
    'P005': [('B01', '没有编辑幻灯片母版'), ('B04', '母版未应用到所有幻灯片'), ('B05', '逐张改版式代替母版设置'), ('B06', '母版的字体及背景整体不满足要求')],
    'P019': [('B03', '幻灯片切换效果选错'), ('B01', '整套幻灯片没有切换效果'), ('B04', '切换只应用到首页'), ('B07', '页面切换有问题')],
    'P025': [('B03', '超链接跳转目标错误'), ('B01', '缺少返回目录的超链接'), ('B02', '重复添加了返回目录的链接'), ('B04', '仅前三页加入了超链接')],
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


def specification():
    draft = json.loads(DRAFT.read_text(encoding='utf-8-sig'))
    cats = [{k: c[k] for k in ('id', 'module', 'name', 'definition')} for c in draft['categories'] if c['id'] in TRAIN]
    behaviors = [{k: b[k] for k in ('id', 'name', 'definition')} for b in draft['behaviors']]
    train = [dict(id=f'{k}-{i}', text=t, knowledge_id=k, manifestation_id=b)
             for k, examples in TRAIN.items() for i, (b, t) in enumerate(examples)]
    if {c['id'] for c in cats} != TRAIN.keys() or not {b['id'] for b in behaviors} >= {t['manifestation_id'] for t in train}:
        raise ValueError('开发样例与当前分类草案不兼容。')
    return dict(version=draft['version'] + '/lab-11-v1', categories=cats, behaviors=behaviors,
                train=train, seed=42, training_source='synthetic', approved=False)
