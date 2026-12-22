import sys, random, json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from pathlib import Path
from induction.web import _config,_summary,_now
from induction.runtime import read,write,ROUTES
from induction.file import process
from induction.corpus import SOURCE
from induction.ingest import load
from induction.partition import partition, restrict, normalized
from induction.handbook import export
from induction.study import trials
from auth import DEMO_USER_ID
from lab_remote import send,get_key
root=Path('../data/induction/web/research')/DEMO_USER_ID
base=Path('../data/induction/paired');base.mkdir(exist_ok=True)
key=get_key()
s=load(SOURCE); manifest,hold=partition(s,'Word')
items=random.Random(42).sample(list({normalized(u['text']):u for u in s['units'] if u['status']=='candidate'}.values()),24)
restrict(s,items);s['counts'].update(candidates=len(items),review=0,excluded=0)
from induction.corpus import digest
manifest.update(build_ids=[u['id'] for u in items],build=len(items),sample_seed=42,sample_size=24)
manifest.pop('fingerprint'); manifest['fingerprint']=digest(manifest)
def make(preset):
 return _config(dict(preset=preset,routes=list(ROUTES),consent=True,granularity='auto',params=dict(prompt='panorama' if preset=='uniform' else 'optimized',batch=12,window=48,seed=42)), 'both' if preset=='uniform' else 'knowledge')
def run(folder,trial):
 return process(folder,s,trial,lambda b:send(b,key))[1]
def publish(name,trial,runs,series,gid):
 folder=root/gid
 folder.mkdir(exist_ok=True)
 write(folder/'partition.json',manifest);write(folder/'holdout.json',hold)
 meta=dict(id=gid,name=name,created_at=_now(),status='succeeded' if all(r['state']=='succeeded' for r in runs) else 'partial',series=series,repeat=1,repeats=1,compare_ablations=trial['preset']=='ablation',counts=s['counts'],config=trial,runs=[_summary(r,i) for i,r in enumerate(runs)],axis=trial['axis'],module='Word',limit=24,split='fixed',source='library',partition_id=manifest['fingerprint'])
 write(folder/'index.json',meta);print(name,gid,flush=True)
def paired(route):
 ids=[];res=[]
 for _,t in trials(make('uniform'),1,False):
  t.update(routes=[route],local_cards=t['post']=='native')
  if ids:t['reuse_id']=ids[0]
  ids.append(uuid4().hex);res.append(run(base/ids[-1],t))
 return ids,res

def control(preset):
 series=uuid4().hex
 for _,t in trials(make(preset),1,preset=='ablation'):
  t['local_cards']=t['post']=='native'
  gid=uuid4().hex
  if t.get('reuse'):t['reuse_id']=parent
  else:parent=gid
  runs=run(root/gid,t)
  publish('实测24 · '+t.get('variant',t['ablation']),t,runs,series,gid)
if __name__=='__main__':
 with ThreadPoolExecutor(5) as pool:
  futures=[pool.submit(control,p) for p in sys.argv[1:] if p!='uniform']
  if 'uniform' in sys.argv:
   results=list(pool.map(paired,ROUTES)); series=uuid4().hex
   for i,(_,trial) in enumerate(trials(make('uniform'),1,False)):
    import shutil
    gid=uuid4().hex; folder=root/gid;folder.mkdir()
    if i:trial.update(reuse_id=parent,local_cards=False)
    else:parent=gid
    runs=[]
    for j,(route,(ids,rs)) in enumerate(zip(ROUTES,results)):
     part=base/ids[i];shutil.copytree(part/route,folder/route);shutil.copyfile(part/'calls.db',folder/route/'calls.db')
     for a,r in enumerate(rs[i]):
      if i and 'parent' in r.get('research',{}):
       r['research']['parent'].update(group_id=parent,run_id='r'+str(a*len(ROUTES)+j))
       write(folder/route/f"{a}-{r['axis']}"/'result.json',r)
    runs=[rs[i][a] for a in range(2) for ids,rs in results];export(folder,s,runs);write(folder/'snapshot.json',s)
    meta=read(part/'manifest.json');meta.update(config=trial,shards=[ids[i] for ids,rs in results]);write(folder/'manifest.json',meta)
    publish('实测24 · 双轴九路线 · '+trial['variant'],trial,runs,series,gid)
  for f in futures:f.result()
