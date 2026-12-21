import json,re,unicodedata
from collections import defaultdict,Counter
from pathlib import Path
HERE=Path(__file__).resolve().parent

def norm(path):
    s=unicodedata.normalize('NFKC',str(path)).lower().strip()
    s=re.sub(r'^\s*(word|excel|ppt)\s*[/|：:>_-]*','',s)
    s=re.sub(r'[\\/|＞>]+','/',s)
    s=re.sub(r'\s+','',s)
    s=re.sub(r'[，,。；;、（）()【】\[\]「」“”"\'：:·_-]+','',s)
    return s

def main():
    src=json.loads((HERE/'20_知识点语义归并提案.json').read_text(encoding='utf-8'))
    groups=defaultdict(list)
    for p in src['proposals']:
        groups[(p['module'],norm(p['raw_path']))].append(p)
    exact=[]
    for (module,key),items in groups.items():
        if len(items)<2: continue
        exact.append({'group_id':'EX'+str(len(exact)+1).zfill(4),'module':module,'normalized_path':key,
            'raw_ids':[x['raw_id'] for x in items],'raw_paths':sorted({x['raw_path'] for x in items}),
            'support_record_ids':sorted({r for x in items for r in x['support_record_ids']}),
            'candidate_option_ids':sorted({o['id'] for x in items for o in x['options']}),
            'decision':'人工确认是否属于同一知识点','reason':'仅依据规范化路径相同或分隔符差异，未作语义真值判断'})
    out={'generated_at':src['at'],'source':'20_知识点语义归并提案.json','source_proposals':len(src['proposals']),
         'exact_normalized_group_count':len(exact),'duplicate_proposal_count':sum(len(x['raw_ids'])-1 for x in exact),
         'groups':exact,'boundary':'这是人工审阅排序辅助，不是自动归并结果。原始路径、证据和模型来源必须保留。'}
    (HERE/'28_语义归并审阅辅助.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:out[k] for k in ['source_proposals','exact_normalized_group_count','duplicate_proposal_count']},ensure_ascii=False))
if __name__=='__main__':main()
