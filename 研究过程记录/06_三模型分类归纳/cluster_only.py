"""只执行候选分块归类，不做昂贵的跨块最终合并。"""
import concurrent.futures as f,json
import cluster_candidates as c

def work(model):
 k,b=c.load_observations(model);keys=c.p.api.load_secrets();dims=[('knowledge',m,k) for m in ['Word','Excel','PPT']]+[('behavior',None,b)]
 for dim,mod,source in dims:
  items=c.make_candidates(model,dim,mod,source);root=c.BASE/'proposals'/model/dim/c.safe(mod or 'ALL');root.mkdir(parents=True,exist_ok=True)
  jobs=[]
  for start in range(0,len(items),80):
   chunk=items[start:start+80];number=start//80;key=f'cluster_{dim}_{c.safe(mod or "ALL")}_{number:03}';path=root/f'{key}.json'
   if path.exists():continue
   jobs.append((key,chunk))
  def one(x):
   key,chunk=x;return key,c.p.call(model,key,c.batch_prompt(dim,mod,chunk),lambda d,ch=chunk:c.validate_cluster(d,ch),keys)
  print(model,dim,mod or 'ALL','待处理',len(jobs),flush=True)
  with f.ThreadPoolExecutor(max_workers=2) as pool:
   for result in pool.map(one,jobs):c.p.write(root/(result[0]+'.json'),result[1]);print(model,result[0],'完成',flush=True)
if __name__=='__main__':work('DeepSeek')
