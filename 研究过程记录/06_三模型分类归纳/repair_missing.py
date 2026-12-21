"""补跑失败批次中的记录，优先复用逐条已校验答案，输入切为2条以降低截断。"""
import argparse,concurrent.futures as futures,json,sys
from pathlib import Path
import pipeline as p

def main():
 ap=argparse.ArgumentParser();ap.add_argument('model',choices=list(p.MODELS));a=ap.parse_args();m=p.prepare();label=a.model
 src={r['record_id']:r for r in p.dataset()};records={}
 for i,batch in enumerate(m['batches']):
  f=p.RUN/'outputs'/label/f'extract_{i:03}'/'valid.json'
  if not f.exists():continue
  d=p.validate(p.read(f),batch)
  for r in d['records']:records[r['record_id']]=r
 for f in (p.RUN/'outputs'/label).glob('repair_*/valid.json'):
  d=p.read(f)
  for r in d.get('records',[]):
   if r.get('record_id') in src:records[r['record_id']]=r
 missing=[r for r in p.dataset() if r['record_id'] not in records]
 print(f'{label} 已复用{len(records)}条，待补{len(missing)}条',flush=True)
 prompt=(p.HERE/'prompt_v1_1.txt').read_text('utf-8-sig')
 # one cached unprotect result per process
 keys=p.api.load_secrets()
 def call_one(pair):
  i,rows=pair
  task_id='repair_'+'_'.join(r['record_id'] for r in rows)
  return p.call(label,task_id,prompt+'\n输入评语：\n'+json.dumps(rows,ensure_ascii=False),lambda d:p.validate(d,rows),keys)
 chunks=[missing[i:i+1] for i in range(0,len(missing),1)]
 with futures.ThreadPoolExecutor(max_workers=2) as pool:
  pending={pool.submit(call_one,(i,ch)):i for i,ch in enumerate(chunks)}
  for task in futures.as_completed(pending):
   i=pending[task]
   try:
    d=task.result()
    for r in d['records']:records[r['record_id']]=r
   except Exception as ex:print(f'{label} repair batch {i} 失败：{ex}',flush=True)
   if i%10==0 or len(records)==650: p.write(p.RUN/'outputs'/label/'repair_progress.json',{'valid':len(records),'target':650,'remaining':[r['record_id'] for r in p.dataset() if r['record_id'] not in records]})
 expected=set(src)
 if set(records)==expected:
  combined={'records':[records[r['record_id']] for r in p.dataset()]};p.validate(combined,p.dataset());p.write(p.RUN/'outputs'/label/'all_650_valid.json',combined);print(label+' 650/650全部通过结构及证据核验',flush=True)
 else:print(label+f' 尚缺{len(expected-set(records))}条，进度已保存',flush=True);raise SystemExit(1)
if __name__=='__main__':main()


