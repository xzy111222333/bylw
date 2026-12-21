"""小组处理DeepSeek跨软件错误表现，防止来源编号漏项。"""
import json,concurrent.futures as f
import cluster_candidates as c
import consolidate_focused as cf
p=c.p;BASE=c.BASE/'focused_v3';label='DeepSeek';dim='behavior';module=None
k,b=c.load_observations(label);keys=p.api.load_secrets();current=cf.candidates(label,dim,module,b);root=BASE/label/dim/'ALL';root.mkdir(parents=True,exist_ok=True);level=0
while len(current)>12:
 groups=[current[i:i+24] for i in range(0,len(current),24)];nxt=[]
 def one(pair):
  gi,g=pair;compact=[{q:x[q] for q in ('proposal_id','name','definition','include','exclude')} for x in g];tid=f'focus3_behavior_ALL_L{level}_{gi:03}';pp=cf.prompt(dim,module,g,8)
  doc=p.call(label,tid,pp,lambda x,gg=compact:c.validate_merge(x,gg),keys);lookup={x['proposal_id']:x for x in g};out=[]
  for ci,cat in enumerate(doc['categories']):
   src=[]
   for pid in cat['proposal_ids']:src.extend(lookup[pid].get('source_ids',[]))
   out.append({'proposal_id':f'L{level}_{gi:03}_{ci:03}','name':cat['name'],'definition':cat['definition'],'include':cat['include'],'exclude':cat['exclude'],'source_ids':list(dict.fromkeys(src))[:30]})
  return gi,out
 with f.ThreadPoolExecutor(max_workers=2) as pool:
  for gi,out in pool.map(one,enumerate(groups)):p.write(root/f'level_{level:02}_{gi:03}.json',out);nxt.extend(out)
 if len(nxt)>=len(current):raise SystemExit(f'归并不收敛，保留本层 {len(current)}→{len(nxt)}')
 print('DeepSeek错误表现归并',len(current),'→',len(nxt),flush=True);current=nxt;level+=1
final=[]
for i,x in enumerate(current):x=dict(x);x['category_id']=f'M{i+1:03}';final.append(x)
out={'model':label,'dimension':dim,'module':'ALL','records_covered':650,'initial_candidates':364,'candidate_categories':final,'status':'模型独立候选，未由人工确证'};p.write(root/'最终候选.json',out);print('DeepSeek错误表现完成',len(final))
