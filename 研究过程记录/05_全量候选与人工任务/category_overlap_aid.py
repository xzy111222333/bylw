import json,re
from collections import defaultdict
from pathlib import Path
HERE=Path(__file__).resolve().parent
rows=[]
for line in (HERE/'17_知识点定义源.tsv').read_text(encoding='utf-8-sig').splitlines():
 if not line.strip(): continue
 p=line.split('|'); rows.append({'module':p[0],'group':p[1],'name':p[2],'terms':p[5:]})
by=defaultdict(list)
for i,r in enumerate(rows):
 for t in r['terms']:
  t=t.strip()
  if len(t)<2 or re.fullmatch(r'.*[.*+?\[\](){}|\\].*',t): continue
  by[(r['module'],t)].append(i)
groups=[]
for (mod,t),ids in by.items():
 ids=sorted(set(ids))
 if len(ids)>1:
  groups.append({'module':mod,'term':t,'categories':[{'id':('W' if mod=='Word' else 'E' if mod=='Excel' else 'P')+f'{i+1:03}',**{k:rows[i][k] for k in ['group','name']}} for i in ids], 'reason':'共享检索词，需要人工确认具体对象属性和排他边界'})
groups.sort(key=lambda x:(x['module'],x['term']))
import datetime
now=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat()
out={'generated_at':now,'shared_literal_term_groups':len(groups),'groups':groups,'boundary':'共享词只用于排序审阅，不表示类别重叠或需要合并；最终按原文证据和定义边界裁决。'}
(HERE/'31_类别边界重叠审阅辅助.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'shared_literal_term_groups':len(groups),'total_categories':len(rows)},ensure_ascii=False))
