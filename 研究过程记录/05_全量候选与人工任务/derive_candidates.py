"""只读模型原答，生成可追溯候选和待审查线索，不生成参考答案。"""
import csv,json,re,hashlib,collections
from pathlib import Path
import full_run as f
p=f.p;HERE=f.HERE

def category_id(module,name):return 'K'+hashlib.sha256((module+'|'+name).encode()).hexdigest()[:12].upper()
def manifestation_id(name):return 'E'+hashlib.sha256(name.encode()).hexdigest()[:12].upper()
def normalize_name(name):return re.sub(r'[\s／>＞]+','/',name).strip('/')

def build():
    data={r['记录编号']:r for r in f.data()};items=[];states=[];deductions=[];category=collections.defaultdict(list);expressions=collections.defaultdict(list);per_record=collections.defaultdict(dict);flags=[]
    for path in sorted(f.OUTPUT.glob('*/*/validated.json')):
        task=json.loads((path.parent/'task.json').read_text(encoding='utf-8'));label=task['label'];rid=task['record_id'];r=data[rid]
        doc=json.loads(path.read_text(encoding='utf-8'))['records'][0]
        per_record[rid][label]={'items':len(doc['items']),'states':len(doc['record_states'])}
        for x in doc['items']:
            knowledge=normalize_name(x['knowledge']);kid=category_id(r['课程模块'],knowledge);eid=manifestation_id(x['manifestation'])
            locations=[dict(e,**p.locate(r['规范评语'],e['quote'],e['occurrence'])) for e in x['evidence']]
            row={'model':label,'record_id':rid,'module':r['课程模块'],'local_id':x['local_id'],'candidate_id':kid,'knowledge_original':x['knowledge'],'knowledge_candidate':knowledge,'manifestation_id':eid,'manifestation':x['manifestation'],'status':x['status'],'object':x['object'],'evidence':json.dumps(locations,ensure_ascii=False),'actual':x['actual'] or '', 'expected':x['expected'] or '','quantity':x['quantity'] or '', 'uncertainty':x['uncertainty'] or '', 'source':str(path.relative_to(HERE)),'source_sha256':p.sha_bytes(path.read_bytes())}
            items.append(row);category[(r['课程模块'],knowledge)].append(row);expressions[x['manifestation']].append(row)
            evidence=' '.join(e['quote'] for e in x['evidence'])
            if '未全部' in evidence and x['status']!='复合不符合':flags.append({'record_id':rid,'model':label,'local_id':x['local_id'],'kind':'复合状态需核对','reason':'未全部相关文字，需人工或协调审阅，可能误报'})
            if any(t in x['knowledge']+x['manifestation'] for t in ['粗心','基础薄弱','能力不足','基础不扎实']):flags.append({'record_id':rid,'model':label,'local_id':x['local_id'],'kind':'疑似原因推断','reason':'检查是否越过可观察证据'})
        for x in doc['record_states']:states.append({'model':label,'record_id':rid,**x})
        for x in doc['deduction_groups']:deductions.append({'model':label,'record_id':rid,**x})
        if rid=='R0317' and not any(x['state']=='矛盾' for x in doc['record_states']) and not any('矛盾' in x or '冲突' in x for x in doc['unresolved']):flags.append({'record_id':rid,'model':label,'local_id':'','kind':'已知冲突疑似漏记','reason':'提交状态与批改细节的已知冲突未显式标记'})
    fields='model record_id module local_id candidate_id knowledge_original knowledge_candidate manifestation_id manifestation status object evidence actual expected quantity uncertainty source source_sha256'.split()
    p.write_csv(HERE/'07_全量模型事项候选.csv',items,fields)
    cats=[]
    for (module,name),support in sorted(category.items()):
        ids=sorted({x['record_id'] for x in support});students={data[rid]['学生匿名编号'] for rid in ids};example=support[0]
        cats.append({'候选编号':category_id(module,name),'课程模块':module,'知识点候选':name,'定义状态':'尚待语义归并与逐类撰写，不能作为正式类别','支持记录数':len(ids),'涉及学生数':len(students),'来源模型':','.join(sorted({x['model'] for x in support})),'支持记录编号':','.join(ids),'原文正例':json.loads(example['evidence'])[0]['quote'],'正例记录':example['record_id'],'排除边界':'候选仅按相同路径聚合；同义、重叠、复合属性仍待逐类审阅','人工验证':'未开始'})
    p.write_csv(HERE/'08_知识点原始候选目录.csv',cats,list(cats[0]) if cats else ['候选编号','知识点候选'])
    expr=[{'表现编号':manifestation_id(name),'原始表现':name,'支持记录数':len({x['record_id'] for x in support}),'支持记录编号':','.join(sorted({x['record_id'] for x in support})),'状态':'原始自由文本，尚未同义归并'} for name,support in sorted(expressions.items())]
    p.write_csv(HERE/'09_错误表现原始目录.csv',expr,list(expr[0]) if expr else ['表现编号','原始表现'])
    p.write_json(HERE/'10_状态与扣分原始候选.json',{'states':states,'deductions':deductions,'boundary':'同一记录不同模型各自建组，绝不能跨模型相加为真实总扣分'})
    diff=[{'record_id':rid,'kind':'事项数量不一致','counts':values,'boundary':'数量差异是复核线索，不是某一路错误证明'} for rid,values in sorted(per_record.items()) if len({v['items'] for v in values.values()})>1]
    p.write_json(HERE/'11_分歧与待审查线索.json',{'automatic_flags':flags,'count_differences':diff,'boundary':'自动线索可能误报漏报；同数不证明同义，模型共识不证明正确'})
    report={'at':p.now(),'records_with_any_valid_model':len(per_record),'model_record_results':sum(len(v) for v in per_record.values()),'raw_item_rows':len(items),'raw_knowledge_paths':len(cats),'raw_manifestation_texts':len(expr),'records_with_count_difference':len(diff),'known_boundary_flags':len(flags),'boundary':'此处是候选整理，不是正式分类表、错误频率或准确率'}
    p.write_json(HERE/'12_候选归并进度.json',report);print(json.dumps(report,ensure_ascii=False));return report
if __name__=='__main__':build()
