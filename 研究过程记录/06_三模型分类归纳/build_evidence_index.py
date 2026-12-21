"""将三路650条已校验输出扁平化为可回查证据，不进行语义合并。"""
import csv,json
from pathlib import Path
import pipeline as p
OUT=p.RUN/'deliverables';OUT.mkdir(parents=True,exist_ok=True)
MODELS=p.MODELS
FIELDS=['model','record_id','module','local_id','object','group','knowledge','behavior','evidence','quantity','uncertain']
def main():
 with (OUT/'全量问题观察_未合并.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader()
  for model in MODELS:
   path=p.RUN/'outputs'/model/'all_650_valid.json'
   if not path.exists():raise SystemExit(f'{model}尚未形成650条完整有效输出')
   doc=p.validate(p.read(path),p.dataset())
   for r in doc['records']:
    source=next(x for x in p.dataset() if x['record_id']==r['record_id'])
    for x in r['items']:
     w.writerow({'model':model,'record_id':r['record_id'],'module':source['module'],'local_id':x['id'],'object':x['object'],'group':x['knowledge'][1],'knowledge':x['knowledge'][2],'behavior':x['behavior'],'evidence':' || '.join(x['evidence']),'quantity':'' if x['quantity'] is None else x['quantity'],'uncertain':' | '.join(r['uncertain'])})
 summary={'version':'three-independent-1.1','meaning':'原始模型提取逐条记录，尚未归并或人工确证','models':{},'input_records':650}
 for model in MODELS:
  doc=p.read(p.RUN/'outputs'/model/'all_650_valid.json');summary['models'][model]={'records':len(doc['records']),'items':sum(len(x['items']) for x in doc['records']),'states':sum(len(x['states']) for x in doc['records']),'deduction_groups':sum(len(x['deductions']) for x in doc['records']),'uncertain_records':sum(bool(x['uncertain']) for x in doc['records'])}
 (OUT/'覆盖与数量.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
 print(json.dumps(summary['models'],ensure_ascii=False,indent=2))
if __name__=='__main__':main()
