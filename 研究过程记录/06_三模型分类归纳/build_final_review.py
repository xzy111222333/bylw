"""输出三路最终独立候选体系，供协调端直接审阅和追溯。"""
import html,json
from pathlib import Path
import cluster_candidates as c
root=c.BASE/'deliverables';root.mkdir(parents=True,exist_ok=True)
allcats=[];missing=[]
for model in c.MODELS:
 for dim,module in [('knowledge','Word'),('knowledge','Excel'),('knowledge','PPT'),('behavior','ALL')]:
  choices=[c.BASE/'focused_v2_1'/model/dim/module/'最终候选.json',c.BASE/'focused_v3'/model/dim/module/'最终候选.json',c.BASE/'focused_v2'/model/dim/module/'最终候选.json']
  f=next((x for x in choices if x.exists()),None)
  if not f:missing.append(model+':'+dim+'/'+module);continue
  data=json.loads(f.read_text('utf8'))
  cats=data.get('candidate_categories',data.get('categories',[]))
  for i,item in enumerate(cats,1):
   allcats.append({'model':model,'dim':dim,'module':module,'id':item.get('category_id',f'{dim[0].upper()}{i:03}'),'name':item['name'],'definition':item['definition'],'include':item['include'],'exclude':item['exclude'],'source_ids':item.get('source_ids',[])})
 taxonomy={'model':model,'categories':{}}
 for x in allcats:
  if x['model']==model:taxonomy['categories'].setdefault(x['dim']+'_'+x['module'],[]).append(x)
 c.p.write(root/f'{model}_独立分类体系.json',taxonomy)
models=''.join(f'<option>{x}</option>' for x in c.MODELS)
mods=''.join(f'<option>{x}</option>' for x in ['Word','Excel','PPT','ALL'])
cards=[]
for x in allcats:
 cards.append(f'''<article data-model="{x['model']}" data-dim="{x['dim']}" data-module="{x['module']}" data-search="{html.escape((x['name']+' '+x['definition']+' '+x['include']+' '+x['exclude']).lower(),quote=True)}"><small>{x['model']} · {'知识点（哪里错）' if x['dim']=='knowledge' else '错误表现（怎么错）'} · {x['module']} · {x['id']}</small><h3>{html.escape(x['name'])}</h3><p>{html.escape(x['definition'])}</p><p><b>什么情况归这里：</b>{html.escape(x['include'])}</p><p><b>和什么情况区分：</b>{html.escape(x['exclude'])}</p><details><summary>查看支持评语编号</summary>{'、'.join(x['source_ids']) if x['source_ids'] else '没有关联到示例编号'}</details></article>''')
page=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>三模型独立分类体系</title><style>body{{font:16px/1.7 system-ui;max-width:1000px;margin:auto;padding:20px;background:#f4f7f8;color:#17344a}}header,article{{background:white;padding:18px 22px;border-radius:12px;margin:12px 0}}.warn{{border-left:5px solid #d68b22;padding-left:12px}}.bar{{position:sticky;top:0;background:#f4f7f8;padding:10px;display:flex;gap:8px;flex-wrap:wrap}}select,input{{font:inherit;padding:9px;border:1px solid #9aa;border-radius:7px}}article h3{{color:#08776b;margin:4px 0}}small{{color:#64798a}}summary{{cursor:pointer;color:#08776b}}#count{{font-weight:bold}}.stats{{display:flex;gap:14px;flex-wrap:wrap}}.stats b{{font-size:20px;color:#08776b}}</style><header><small>本机研究产物 · 三模型各自独立归纳</small><h1>三种模型各自归纳的分类建议</h1><p class="warn"><b>目前为模型独立候选，尚未合并三模型意见，也未经过老师审核。</b>相同分类出现得多不等于更正确；评语编号仅帮助回查原文，分类也不代表错误频次的最终统计。请分别看每家建议，再讨论哪些重复、哪些过细、哪些缺证据。</p><div class="stats"><span>GPT {sum(1 for x in allcats if x['model']=='GPT')}项</span><span>Gemini {sum(1 for x in allcats if x['model']=='Gemini')}项</span><span>DeepSeek {sum(1 for x in allcats if x['model']=='DeepSeek')}项</span></div><p>知识点回答“学生在哪项操作上出错”，错误表现回答“具体怎么错”。两者必须分开看。</p><p><a href="覆盖与数量.json">650条处理覆盖</a> · <a href="全量问题观察_未合并.csv">全部逐项原始观察</a> · <a href="第一轮模型归类建议_可追溯.csv">第一轮分类依据</a> · <a href="../42_中文分类速查与新旧对照.html">原104项中文速查</a></p>{'<p class="warn">尚未形成完整体系：'+html.escape('、'.join(missing))+'</p>' if missing else ''}</header><div class="bar"><select id="model"><option value="">全部模型</option>{models}</select><select id="module"><option value="">全部软件</option>{mods}</select><input id="q" placeholder="搜索页码、公式、缺失……" style="flex:1"><span id="count"></span></div>{''.join(cards)}<script>let a=[...document.querySelectorAll('article')],m=document.querySelector('#model'),u=document.querySelector('#module'),q=document.querySelector('#q'),c=document.querySelector('#count');function f(){{let n=0;for(let x of a){{let z=(!m.value||x.dataset.model===m.value)&&(!u.value||x.dataset.module===u.value)&&(!q.value||x.dataset.search.includes(q.value.toLowerCase()));x.hidden=!z;if(z)n++}}c.textContent='显示 '+n+' / '+a.length+' 项'}}for(let x of [m,u,q])x.addEventListener('input',f);f()</script></html>'''
(root/'三模型独立分类建议_中文审阅页.html').write_text(page,encoding='utf8')
print('总类别卡片',len(allcats),'未完成',missing)
