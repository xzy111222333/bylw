"""独立归纳知识点与错误表现，再在模型内部合并分块候选。"""
import concurrent.futures as futures,csv,hashlib,json,re
from collections import Counter,defaultdict
from pathlib import Path
import pipeline as p

BASE=p.RUN/'taxonomy'; MODELS=p.MODELS

def safe(text):return re.sub(r'[^A-Za-z0-9_-]+','_',text)[:36]
def load_observations(model):
 d=p.read(BASE.parent/'outputs'/model/'all_650_valid.json');p.validate(d,p.dataset());records={x['record_id']:x for x in p.dataset()}
 knowledge=defaultdict(list);behaviors=defaultdict(list)
 for r in d['records']:
  mod=records[r['record_id']]['module']
  for x in r['items']:
   knowledge[(mod,tuple(x['knowledge']))].append({'record_id':r['record_id'],'behavior':x['behavior'],'evidence':x['evidence'][0]})
   behaviors[re.sub(r'\s+',' ',x['behavior']).strip()].append({'record_id':r['record_id'],'module':mod,'knowledge':x['knowledge'][2],'evidence':x['evidence'][0]})
 return knowledge,behaviors

def make_candidates(model,dimension,module,source):
 raw=[]
 if dimension=='knowledge':
  for (mod,path),examples in source.items():
   if mod!=module:continue
   raw.append({'key':' / '.join(path),'count':len(examples),'examples':examples[:3]})
 else:
  for phrase,examples in source.items():raw.append({'key':phrase,'count':len(examples),'examples':examples[:3]})
 raw.sort(key=lambda x:(x['key'].casefold(),x['key']))
 for i,x in enumerate(raw,1):x['candidate_id']=f'C{i:05}'
 out=BASE/'candidates'/model/f'{dimension}_{safe(module or "ALL")}.json';p.write(out,raw);return raw

def validate_cluster(doc,candidates):
 if not isinstance(doc,dict) or set(doc)!={'categories'} or not isinstance(doc['categories'],list):raise ValueError('归类结果根字段错误')
 wanted={x['candidate_id'] for x in candidates};seen=set()
 for c in doc['categories']:
  required={'name','definition','include','exclude','candidate_ids'}
  if not isinstance(c,dict) or set(c)!=required:raise ValueError('类别字段错误')
  if any(not isinstance(c[k],str) or not c[k].strip() for k in ['name','definition','include','exclude']):raise ValueError('类别说明空缺')
  if not isinstance(c['candidate_ids'],list) or not c['candidate_ids']:raise ValueError('类别没有来源候选')
  for cid in c['candidate_ids']:
   if cid not in wanted or cid in seen:raise ValueError('候选编号不存在或被重复归类 '+str(cid))
   seen.add(cid)
 if seen!=wanted:raise ValueError('有候选没有归类 '+str(len(wanted-seen)))
 return doc

def batch_prompt(dimension,module,items):
 if dimension=='knowledge':
  task='把意思相同或指向同一可教操作的候选知识点合并。不同操作即使常在一起出错也要分开。保留“功能组/知识点/属性”层次，类别名用老师容易懂的中文。不要只按名称字面相似合并。'
 else:
  task='把相同的可观察错误行为归并，尽量不依赖软件、课程对象或错误原因。不要推断粗心、基础差、不会等心理或能力原因；把建议、状态与操作错误分开。不要按出现次数删除少见但真实的行为。'
 return f'''你为计算机基础课程作业评语建立候选分类。{task}
每个候选都要且只能进入一个类别。保留所有候选ID，不能遗漏或虚构ID。每个类别提供通俗名称、定义、纳入规则、排除边界。source example仅供理解，禁止编造其未表达的细节。记录数量用于寻找常见项，不能作为删除少见类别的依据。模块为{module or '跨Word/Excel/PPT错误行为'}。
只返回JSON：{{"categories":[{{"name":"...","definition":"...","include":"...","exclude":"...","candidate_ids":["C00001"]}}]}}。
候选清单：{json.dumps(items,ensure_ascii=False,separators=(',',':'))}'''

def consolidation_prompt(dimension,module,proposals):
 task='知识点' if dimension=='knowledge' else '可观察错误表现'
 compact=[{'proposal_id':x['proposal_id'],'name':x['name'],'definition':x['definition'],'include':x['include'],'exclude':x['exclude']} for x in proposals]
 if len(compact)>72:
  raise ValueError('二次归并候选超过72类，须分级归并，避免输出截断')
 return f'''把不同小批提出的{task}候选归并成一套稳定、通俗、可执行的分类。合并语义相同项，保留边界清楚的细分项。知识点应回答“哪里错”，错误表现应回答“怎么错”，两维不可混成一类。不得根据频次删除少见但真实问题。不能凭空添加来源；每个输入proposal_id必须且只能归入一个最终类别。source_ids只作为追溯线索。
模块：{module or '跨Word/Excel/PPT'}
只返回JSON：{{"categories":[{{"name":"...","definition":"...","include":"...","exclude":"...","proposal_ids":["P00001"]}}]}}。
候选：{json.dumps(compact,ensure_ascii=False,separators=(',',':'))}'''

def validate_merge(doc,proposals):
 if not isinstance(doc,dict) or set(doc)!={'categories'} or not isinstance(doc['categories'],list):raise ValueError('最终归并根字段错误')
 wanted={x['proposal_id'] for x in proposals};seen=set()
 for x in doc['categories']:
  if not isinstance(x,dict) or set(x)!={'name','definition','include','exclude','proposal_ids'}:raise ValueError('最终类别字段错误')
  for k in ['name','definition','include','exclude']:
   if not isinstance(x[k],str) or not x[k].strip():raise ValueError('最终类别说明空缺')
  if not isinstance(x['proposal_ids'],list) or not x['proposal_ids']:raise ValueError('最终类别没有输入来源')
  for q in x['proposal_ids']:
   if q not in wanted or q in seen:raise ValueError('proposal重复或不存在 '+str(q))
   seen.add(q)
 if seen!=wanted:raise ValueError('有分块类别未进入最终表 '+str(len(wanted-seen)))
 return doc

def do_dimension(model,dimension,module,source,keys):
 items=make_candidates(model,dimension,module,source);chunk_size=80
 root=BASE/'proposals'/model/dimension/safe(module or 'ALL');root.mkdir(parents=True,exist_ok=True);proposals=[]
 for start in range(0,len(items),chunk_size):
  chunk=items[start:start+chunk_size];number=start//chunk_size
  prompt=batch_prompt(dimension,module,chunk);key=f'cluster_{dimension}_{safe(module or "ALL")}_{number:03}'
  doc=p.call(model,key,prompt,lambda d,c=chunk:validate_cluster(d,c),keys)
  p.write(root/f'{key}.json',doc)
  for j,cat in enumerate(doc['categories'],1):
   cand={x['candidate_id']:x for x in chunk};support=[]
   for cid in cat['candidate_ids']:
    support.extend(z['record_id'] for z in cand[cid]['examples'])
   proposals.append({'proposal_id':f'P{number:03}_{j:03}','name':cat['name'],'definition':cat['definition'],'include':cat['include'],'exclude':cat['exclude'],'source_ids':list(dict.fromkeys(support))[:24],'candidate_ids':cat['candidate_ids']})
 if not proposals:raise ValueError('该维度没有候选')
 # 逐级合并精简候选，控制每次回复长度，保留每层来源映射。
 original_by_id={x['proposal_id']:x for x in proposals}
 current=[{'proposal_id':x['proposal_id'],'name':x['name'],'definition':x['definition'],'include':x['include'],'exclude':x['exclude'],'source_ids':x['source_ids']} for x in proposals]
 round_no=0
 while len(current)>48:
  next_level=[]
  for gi in range(0,len(current),48):
   group=current[gi:gi+48];group_no=gi//48
   compact=[{k:x[k] for k in ('proposal_id','name','definition','include','exclude')} for x in group]
   subprompt=consolidation_prompt(dimension,module,compact)
   sid=f'merge_round{round_no}_{dimension}_{safe(module or "ALL")}_{group_no:03}'
   sub=p.call(model,sid,subprompt,lambda d,g=compact:validate_merge(d,g),keys)
   lookup={x['proposal_id']:x for x in group}
   for ci,cat in enumerate(sub['categories']):
    sources=[]
    for pid in cat['proposal_ids']:sources.extend(lookup[pid].get('source_ids',[]))
    next_level.append({'proposal_id':f'R{round_no}_{group_no:03}_{ci:03}','name':cat['name'],'definition':cat['definition'],'include':cat['include'],'exclude':cat['exclude'],'source_ids':list(dict.fromkeys(sources))[:24]})
  if len(next_level)>=len(current):raise ValueError('归并未减少候选数量，停止以免空耗调用')
  current=next_level;round_no+=1
 compact=[{k:x[k] for k in ('proposal_id','name','definition','include','exclude')} for x in current]
 merged_prompt=consolidation_prompt(dimension,module,compact);merge_id=f'merge_final_{dimension}_{safe(module or "ALL")}'
 final=p.call(model,merge_id,merged_prompt,lambda d:validate_merge(d,compact),keys)
 lookup={x['proposal_id']:x for x in current}
 final['source_proposals']=[{'proposal_id':pid,'name':lookup[pid]['name'],'definition':lookup[pid]['definition'],'source_ids':lookup[pid].get('source_ids',[])} for cat in final['categories'] for pid in cat['proposal_ids']]
 final['initial_cluster_proposals']=[{'proposal_id':x['proposal_id'],'name':x['name'],'definition':x['definition'],'include':x['include'],'exclude':x['exclude'],'source_ids':x['source_ids'],'candidate_ids':x['candidate_ids']} for x in proposals]
 p.write(root/'最终候选.json',final)
 return final
 final['source_proposals']=[{'proposal_id':x['proposal_id'],'name':x['name'],'definition':x['definition'],'source_ids':x['source_ids'],'candidate_ids':x['candidate_ids']} for x in proposals]
 p.write(root/'最终候选.json',final)
 return final

def run_model(model):
 k,b=load_observations(model);keys=p.api.load_secrets();result={}
 dimensions=[('knowledge',m,k) for m in ['Word','Excel','PPT']]+[('behavior',None,b)]
 for dim,mod,source in dimensions:
  print(model,dim,mod or '跨模块','开始',flush=True);result[f'{dim}_{mod or "ALL"}']=do_dimension(model,dim,mod,source,keys)
  print(model,dim,mod or '跨模块','完成 '+str(len(result[f'{dim}_{mod or "ALL"}']['categories']))+'类',flush=True)
 p.write(BASE/'proposals'/model/'taxonomy.json',result)
 return model

def main():
 BASE.mkdir(parents=True,exist_ok=True);parser=p.argparse.ArgumentParser();parser.add_argument('model',choices=list(MODELS)+['all']);args=parser.parse_args();models=list(MODELS) if args.model=='all' else [args.model]
 failures=[]
 with futures.ThreadPoolExecutor(max_workers=len(models)) as pool:
  tasks={pool.submit(run_model,m):m for m in models}
  for task in futures.as_completed(tasks):
   try:print(tasks[task]+' taxonomy complete',flush=True)
   except Exception as e:failures.append((tasks[task],str(e)));print(tasks[task]+' taxonomy failed '+str(e),flush=True)
 if failures:raise SystemExit(1)
if __name__=='__main__':main()
