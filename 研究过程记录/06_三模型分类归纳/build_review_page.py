"""导出可搜索的第一轮中文分类建议，保留来源编号并明确未终审。"""
import collections,csv,html,json
from pathlib import Path
import cluster_candidates as c
OUT=c.BASE/'deliverables';OUT.mkdir(parents=True,exist_ok=True)
rows=[]
for model in c.MODELS:
 k,b=c.load_observations(model)
 for dim,module,source in [('knowledge',m,k) for m in ['Word','Excel','PPT']]+[('behavior','所有软件',b)]:
  items=c.make_candidates(model,dim,None if dim=='behavior' else module,source);byid={x['candidate_id']:x for x in items}
  folder=c.BASE/'proposals'/model/dim/c.safe('ALL' if dim=='behavior' else module)
  for file in sorted(folder.glob('cluster_*.json')):
   chunkno=int(file.stem.rsplit('_',1)[-1]);doc=c.p.read(file)
   for ci,cat in enumerate(doc['categories'],1):
    ids=[];cand=[];freq=0
    for cid in cat['candidate_ids']:
     z=byid[cid];freq+=z['count'];cand.append(z['key']);ids.extend(ex['record_id'] for ex in z['examples'])
    rows.append({'model':model,'dimension':dim,'module':'所有软件' if dim=='behavior' else module,'name':cat['name'],'definition':cat['definition'],'include':cat['include'],'exclude':cat['exclude'],'reported_mentions_in_model':freq,'candidate_count':len(cat['candidate_ids']),'source_record_ids':'、'.join(list(dict.fromkeys(ids))[:20]),'source_candidate_names':'；'.join(cand),'candidate_ids':' '.join(cat['candidate_ids']),'chunk':chunkno})
fields=list(rows[0])
with (OUT/'第一轮模型归类建议_可追溯.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
counts=collections.Counter((x['model'],x['dimension'],x['module']) for x in rows)
models=''.join(f'<option>{m}</option>' for m in c.MODELS);mods=''.join(f'<option>{m}</option>' for m in ['Word','Excel','PPT','所有软件'])
cards=[]
for i,x in enumerate(rows):
 cards.append(f'''<article data-model="{html.escape(x['model'])}" data-dim="{x['dimension']}" data-module="{html.escape(x['module'])}" data-search="{html.escape((x['name']+' '+x['definition']+' '+x['include']+' '+x['exclude']+' '+x['source_candidate_names']).lower(),quote=True)}"><div class="cap">{html.escape(x['model'])} · {'知识点 / 哪里错' if x['dimension']=='knowledge' else '错误表现 / 怎么错'} · {html.escape(x['module'])}</div><h3>{html.escape(x['name'])}</h3><p>{html.escape(x['definition'])}</p><p><b>什么情况归这里</b> {html.escape(x['include'])}</p><p><b>注意区分</b> {html.escape(x['exclude'])}</p><details><summary>查看来源和模型原始用词</summary><p>模型提到次数（同一模型中，非去重） {x['reported_mentions_in_model']}</p><p>评语编号 {html.escape(x['source_record_ids']) or '暂无示例编号'}</p><p>模型原始候选 {html.escape(x['source_candidate_names'])}</p></details></article>''')
page=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>三模型第一轮分类建议</title><style>body{{font:16px/1.7 system-ui;max-width:980px;margin:auto;padding:20px;background:#f4f7f8;color:#17344a}}header,article{{background:white;padding:17px 21px;border-radius:12px;margin:12px 0}}.note{{border-left:5px solid #d68b22}}.controls{{position:sticky;top:0;background:#f4f7f8;padding:10px;display:flex;gap:8px;flex-wrap:wrap}}input,select{{font:inherit;padding:9px;border:1px solid #9aa;border-radius:7px}}article h3{{margin:5px 0;color:#08776b}}.cap,small{{color:#637786}}summary{{cursor:pointer;color:#08776b}}#count{{font-weight:bold}}a{{color:#08776b}}</style><header><small>基于三路模型各自独立读取650条脱敏评语</small><h1>第一轮分类建议</h1><section class="note"><b>这不是最终答案。</b>每个模型先归并同一小批中的相似说法，尚未完成跨批统一，也未由教师审核。相同意思可能在不同卡片重复出现。次数表示模型抽取条目次数，不等于真实学生数或人工确认频次。这里展示评语编号，不展示原文，原文仍在本机脱敏数据表中。不要把类别票数当成正确率。</section><p>建议先看错误表现，再看每种软件的知识点。知识点回答“哪里错”，错误表现回答“怎么错”。点击卡片下方可看来源编号和模型原始说法。</p><p><a href="覆盖与数量.json">三路覆盖与提取数量</a> · <a href="全量问题观察_未合并.csv">650条逐项模型原始观察（CSV）</a> · <a href="第一轮模型归类建议_可追溯.csv">完整第一轮分类建议（CSV）</a> · <a href="../42_中文分类速查与新旧对照.html">旧版104项中文速查</a></p></header><div class="controls"><select id="model"><option value="">全部模型</option>{models}</select><select id="module"><option value="">全部范围</option>{mods}</select><input id="q" placeholder="搜页码、公式、缺失……" style="flex:1"><span id="count"></span></div>{''.join(cards)}<script>const els=[...document.querySelectorAll('article')],m=document.querySelector('#model'),u=document.querySelector('#module'),q=document.querySelector('#q'),c=document.querySelector('#count');function go(){{let n=0;for(const x of els){{const show=(!m.value||x.dataset.model===m.value)&&(!u.value||x.dataset.module===u.value)&&(!q.value||x.dataset.search.includes(q.value.toLowerCase()));x.hidden=!show;if(show)n++}}c.textContent='显示 '+n+' / '+els.length+' 条建议'}}for(const x of [m,u,q])x.addEventListener('input',go);go()</script></html>'''
(OUT/'三模型分类建议_中文审阅页.html').write_text(page,encoding='utf8')
print('候选数',len(rows));print(dict(counts))

