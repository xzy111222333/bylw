from pathlib import Path
import csv,json,html
base=Path('研究过程记录'); d=next(base.glob('05_*')); old=next(base.glob('02_*'))
def read(p):return list(csv.DictReader(p.open(encoding='utf-8-sig')))
r={x['记录编号']:x['规范评语'] for x in read(next(Path('清洗后数据').glob('02*csv')))}
a=read(next(old.glob('分类候选*csv'))); b=json.loads(next(d.glob('18*json')).read_text('utf8')); cats={x['id']:x for x in b['categories']}; e=html.escape
names={}
for prefix,words in [('W','正文文字和标点 文字用哪种字体 字有多大 加粗、斜体等文字效果 段落靠左、居中等 段落往里缩多少 两段之间的距离 同一段内两行的距离 多项文字格式没全达标 页边留白 装订预留位置 文字分成几栏 怎样分节或换页 水印和页面背景 首页或奇偶页是否分开设置 页眉里写什么 页脚里写什么 是否沿用上一节的页眉页脚 背景图放在哪 页码有没有、放在哪 页码从几开始、是否连续 页码用哪种数字 插图有没有、选得对不对 文字怎样绕着图片排 图片大小和位置 文字是否完整放进文本框 文本框的位置和文字方向 文本框的底色和边线 艺术字写了什么 艺术字的外观 表格行列和内容 整张表怎么对齐 表格边框 表格里的计算公式 邮件发给哪些人 合并时插入哪些数据 按条件显示不同内容 最终合并输出哪些记录 标题用了哪种样式 样式里的字体、段落等设置 正文样式和标题层级 标题是否自动分级编号 正文的自动目录 图片目录 表格目录 图表标题自动编号 图表标题文字格式 正文自动引用图表或文献编号 日期自动更新和格式 段首第一个字放大下沉 页底的脚注 纸张大小与方向 新章节从哪一页开始 目录是否更新、页码是否对应 参考文献的编号 表格中的数字和显示方式'),('E','数据有没有填对、填全 单元格文字和外观 单元格边框 整张表的样式 自定义顺序自动填充 限制允许输入的数据 公式有没有、怎么写 计数、最大值、平均值等函数 条件判断和多层函数 取整后的结果 按条件算出的结果 合计和金额结果 按条件改变颜色等格式 按哪列排序、升序还是降序 筛出了哪些记录 筛选结果放在哪、保留哪些列 增删或插入行列 原始数据是否保留 图表有没有、类型对不对 图表用了哪部分数据 坐标轴和标题 日期按什么规律排列 数字和日期怎么显示 粘贴数值还是公式等 行高、列宽与合并单元格'),('P','文字和标点 内容是否齐全 数据是否准确一致 幻灯片有没有缺页 是否在母版中统一设置 页面布局和对象位置 字体 字号 图片等对象的大小 底色、边线和效果 图片选得对不对、有没有插入 图表中哪些数据归为一组 图表标题和标签 时间顺序图及其内容 表格还能不能编辑 有没有插入音频 幻灯片前后顺序 背景和模板 翻页切换效果 图表坐标轴 图表中空数据怎么处理 文字换行和可读性 图形的组成方式')]:
 for i,w in enumerate(words.split(),1):names[f'{prefix}{i:03}']=w
assert names.keys()==cats.keys() and len(r)==650
links='- - W016,W017,W019 W018 W041 W048 E007 E020 E010,E011,E012 W009 W028 W043,W044,W045,W054 P005,P006 P007,P008 W049 W001,P001 W053 E008 W032 W027 P009 W020,W021,W022 W027 + W006 P022 W035,W038 + W043,W044,W045 E013 E016 W039,W041 W042 P012 W051 W013 W040 E021 E015 W014 E023 E024 W050 W034 W024 P015 W046 E006 + E002 W036 E001 + P019 P004 W033 + E019 E004 E017 + W005,W006,W007,W008 W010,W011 W047 W031 W002,W003,W004 E005'.split()
assert len(a)==len(links)==67
missing={'X.REFERENCE':'公式引用了哪个单元格','W.SHAPECOUNT':'艺术字或标题对象数量','W.HEADERPOS':'页眉页脚离纸边多远','P.LINK':'幻灯片跳转链接','W.HEADERFIELD':'页眉随章节自动变化','W.STYLECREATE':'有没有创建指定样式'}
assert {x['candidate_id'] for x,l in zip(a,links) if l=='+'}==missing.keys()
plain='完全没做或没有 内容或数值不对 位置或范围不对 做了一部分、数量不够 多做或重复了 没用要求的方法 几项要求没全做到，但不知哪项错 确实错了，但没说怎么错'.split()
s='''<!doctype html><html lang=zh-CN><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>评语分类速查</title><style>body{max-width:880px;margin:auto;padding:22px;font:17px/1.75 system-ui;color:#17334a;background:#f6f8fa}h2{margin-top:36px}section,details{background:white;border-radius:10px;padding:12px 18px;margin:9px 0}summary{cursor:pointer;color:#086759;font-weight:bold}small{color:#54677a}a{color:#076b60}nav{position:sticky;top:0;background:#f6f8fa;padding:8px 0}h2,details{scroll-margin-top:72px}</style><small>大学计算机基础 / 分类讨论稿 · 非正式答案</small><h1>老师指出了什么问题？</h1><nav><a href=#how>怎么错</a>　<a href=#Word>Word</a>　<a href=#Excel>Excel</a>　<a href=#PPT>PPT</a>　<a href=#gap>待补</a>　<a href=#old>旧表对照</a></nav><section><b>先找老师批评的操作，再说它怎么错。没有证据就别猜。</b><p>R0059「偶数页未插入页码」 → 页码有没有、放在哪 → 完全没做或没有。只针对偶数页，不能推断没打开奇偶页开关。</p><p>R0378「员工人数未用COUNT统计」 → 统计函数 → 没用要求的方法。不能推断人数算错了。</p><p>R0348「一级水果调价后的金额有9处错误」 → 金额结果 → 数值不对。文件名里有“筛选”，不代表筛选错了。记一个问题、涉及9处。</p>不同操作能分别改就分开；同一问题重复描述只记一次。多项共扣1分只记一次，未说扣分就留空。</section><h2 id=how>怎么错？</h2>原表9项中，建议把“尚不能认定错误”移到状态栏。只有建议、没交文件、原文矛盾等不算已确认的操作错误。以下8项仍需试标验证。'''
for x,t in zip(b['manifestations'][:8],plain):s+=f"<details><summary>{t}</summary>{x['inclusion']} {x['exclusion']}<br><small>原名：{x['name']}</small></details>"
s+='<h2>哪里错？</h2>点击名称看判断规则。沿用05手册的104项候选，不是104个已验证类别。排序项暂不启用。关键词命中只用于回查，不当作例题答案。'
for mod in ['Word','Excel','PPT']:
 s+=f'<h2 id={mod}>{mod}</h2>'; items=[x for x in cats.values() if x['module']==mod]
 for g in dict.fromkeys(x['group'] for x in items):
  s+=f'<h3>{g}</h3>'
  for x in items:
   if x['group']!=g:continue
   k=x['id'];qs=x['support']; assert all(q['quote'] in r[q['record_id']] for q in qs)
   s+=f'''<details id={k}><summary>{names[k]}{'（暂无例证，不启用）' if not qs else ''}</summary>选它：{e(x['inclusion'])}<br>注意：{e(x['exclusion'])}<br><small>原表：{k} {x['name']}　检索线索编号（非确证）：{'、'.join(list(dict.fromkeys(q['record_id'] for q in qs))[:5])}</small></details>'''
s+='<h2 id=gap>旧表有、目前没找到直接对应的6项</h2>建议保留待审，先不硬塞进相邻类别。'
for x,l in zip(a,links):
 if l=='+':s+=f"<section>{missing[x['candidate_id']]}<br>原表例句：{e(x['first_evidence'])} <small>{x['source_record_ids'].split('|')[0]}</small></section>"
s+='<h2 id=old>旧表逐项对照</h2>按含义找相邻项，不是自动转换规则。多个选项需根据原文再选；若没有匹配，保留待新增。'
for x,l in zip(a,links):
 t='另记状态' if l=='-' else '待补：'+missing[x['candidate_id']] if l=='+' else ' / '.join(names[k] for k in l.split(','));s+=f"<p>{x['candidate_name']} → {t}</p>"
s+='<h3>旧表的错误表现如何改读</h3>'
for x,t in zip(read(next(old.glob('错误表现*csv'))),['全缺或部分缺，看对象范围','数值不对；若是位置错则选位置','位置或范围不对','区分全缺、少了一部分、写错','多做或重复','结果数值不对，不推断公式','没用要求的方法','先看具体异常，不清楚则选确实错但细节不明','确实错了，但没说怎么错','另记状态']):s+=f"<p>{x['manifestation_name']} → {t}</p>"
s+='''<h2>依据与限制</h2>Hua 等，参考论文1，PDF第9–10页图2：从1738条反馈提炼258种行为，模型归为8类，人工审查后留5类，再写定义和边界。这是错误行为，不是课程知识点。Parker 等，参考论文2，PDF第17、19页：分批找主题再跨批合并，研究对象是问卷。这里借鉴步骤，不照搬数量。<p>本页为人工审阅用的中文改写，未重跑模型、未逐条复判650条。原始定义和检索线索见05目录18号文件，旧表见02目录两份候选证据台账。正式采用前用没看过提示答案的样本检查分歧，修订后换题复验。AI预填校对记录与独立答案分开保存。</p></html>'''
for i,t in [('R0059','偶数页未插入页码'),('R0378','员工人数未用COUNT统计'),('R0348','一级水果调价后的金额有9处错误')]:assert t in r[i]
assert s.count('<details')==112
(d/'42_中文分类速查与新旧对照.html').write_text(s,encoding='utf8')

