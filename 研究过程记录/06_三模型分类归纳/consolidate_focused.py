"""对第一轮候选做有明确粒度目标的分层归并，独立保留每模型结果。"""
import concurrent.futures as futures,json,re
from pathlib import Path
import pipeline as p
import cluster_candidates as c
BASE=c.BASE/'focused_v2_1'

def candidates(model,dim,module,source):
 root=c.BASE/'proposals'/model/dim/c.safe(module or 'ALL');out=[]
 # 重建原候选映射，用每个模型同一输入顺序回连candidate ID。
 items=c.make_candidates(model,dim,module,source);lookup={x['candidate_id']:x for x in items}
 for file in sorted(root.glob('cluster_*.json')):
  doc=c.p.read(file)
  for i,cat in enumerate(doc['categories']):
   ids=[];freq=0
   for cid in cat['candidate_ids']:
    z=lookup[cid];freq+=z['count'];ids.extend(x['record_id'] for x in z['examples'])
   out.append({'proposal_id':f'P{len(out):05}','name':cat['name'],'definition':cat['definition'],'include':cat['include'],'exclude':cat['exclude'],'source_ids':list(dict.fromkeys(ids))[:30],'mentions':freq})
 return out

def prompt(dim,module,group,target):
 kind='课程知识点（回答哪里错）' if dim=='knowledge' else '可观察错误表现（回答怎么错）'
 context=f'软件为{module}。' if module else '须跨Word、Excel和PPT通用。'
 return f'''请对以下第一轮小批候选做有边界的语义归并。目标是得到{kind}。{context}
本批{len(group)}个候选应归纳为不超过{target}个类别；请主动合并意思重复或可作为同一教学主题的候选，不要为了保留原话而一项一个类。确有不同操作、教师会分别讲授时才分开。最终批次间还会再次统一，本批使用较宽的功能层级。
每个输入proposal_id必须恰好进入一个类别，不可漏、不可重复、不可改写编号。类别名用不带编号的普通中文。定义说清在教什么；纳入写明确证据条件；排除写最易混淆项。不得凭频次删类别，不从结果推断心理原因。source_ids只追溯，不是确证。
严格输出JSON：{{"categories":[{{"name":"...","definition":"...","include":"...","exclude":"...","proposal_ids":["P00001"]}}]}}。
{json.dumps([{k:x[k] for k in ('proposal_id','name','definition','include','exclude')} for x in group],ensure_ascii=False,separators=(',',':'))}'''

def merge_one(model,dim,module,source,keys):
 raw=candidates(model,dim,module,source)
 root=BASE/model/dim/c.safe(module or 'ALL');root.mkdir(parents=True,exist_ok=True)
 existing=root/'最终候选.json'
 if existing.exists():return json.loads(existing.read_text('utf8'))
 current=raw;level=0;target=12 if dim=='behavior' else 28
 while len(current)>target:
  size=48;groups=[current[i:i+size] for i in range(0,len(current),size)];nxt=[]
  def one(pair):
   gi,g=pair;tid=f'focus21_{dim}_{c.safe(module or "ALL")}_L{level}_{gi:03}'
   compact=[{k:x[k] for k in ('proposal_id','name','definition','include','exclude')} for x in g]
   pp=prompt(dim,module,g,target)
   d=p.call(model,tid,pp,lambda x,gg=compact:c.validate_merge(x,gg),keys)
   index={x['proposal_id']:x for x in g};tmp=[]
   for j,cat in enumerate(d['categories']):
    ids=[]
    for pid in cat['proposal_ids']:ids.extend(index[pid].get('source_ids',[]))
    tmp.append({'proposal_id':f'L{level}_{gi:03}_{j:03}','name':cat['name'],'definition':cat['definition'],'include':cat['include'],'exclude':cat['exclude'],'source_ids':list(dict.fromkeys(ids))[:30]})
   return gi,tmp
  with futures.ThreadPoolExecutor(max_workers=2) as pool:
   for gi,result in pool.map(one,enumerate(groups)):
    p.write(root/f'level_{level:02}_{gi:03}.json',result);nxt.extend(result)
  if len(nxt)>=len(current):raise ValueError(f'{model} {dim}/{module}归并没有减少候选，保留已完成层并停止')
  print(model,dim,module or 'ALL','层',level,len(current),'→',len(nxt),flush=True);current=nxt;level+=1
 # final output retains source IDs and all prior candidates.
 final=[]
 for i,x in enumerate(current):
  y=dict(x);y['category_id']=f'{dim[:1].upper()}{i+1:03}';final.append(y)
 out={'model':model,'dimension':dim,'module':module or 'ALL','records_covered':650,'initial_candidates':len(raw),'candidate_categories':final,'status':'模型独立候选，未由人工确证'}
 p.write(root/'最终候选.json',out);return out

def run(model):
 k,b=c.load_observations(model);keys=p.api.load_secrets();res={}
 for dim,module,source in [('knowledge',x,k) for x in ['Word','Excel','PPT']]+[('behavior',None,b)]:
  out=merge_one(model,dim,module,source,keys);res[dim+'_'+(module or 'ALL')]=out
 p.write(BASE/model/'taxonomy.json',res);print(model,'focused taxonomy complete',flush=True)

def main():
 ap=p.argparse.ArgumentParser();ap.add_argument('model',choices=list(p.MODELS)+['all']);a=ap.parse_args();ms=list(p.MODELS) if a.model=='all' else [a.model];fail=[]
 with futures.ThreadPoolExecutor(max_workers=len(ms)) as pool:
  jobs={pool.submit(run,m):m for m in ms}
  for job,m in jobs.items():
   try:job.result()
   except Exception as e:fail.append((m,str(e)));print(m,'归并失败',str(e),flush=True)
 if fail:raise SystemExit(1)
if __name__=='__main__':main()


