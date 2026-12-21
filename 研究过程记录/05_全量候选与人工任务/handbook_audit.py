"""生成分类手册的结构化边界审计，不自动修改或合并类别。"""
from __future__ import annotations
import json,re
from collections import Counter
from itertools import combinations
from pathlib import Path
HERE=Path(__file__).resolve().parent


def read(path): return json.loads(path.read_text(encoding='utf-8'))

def tokens(text):
    text=re.sub(r'\s+','',str(text or '').lower())
    # 同时保留中文二字片段和英文/数字词，便于识别近似边界。
    out=set()
    for i in range(len(text)-1): out.add(text[i:i+2])
    out.update(re.findall(r'[a-z0-9]+',text))
    return out

def jaccard(a,b):
    if not a and not b:return 1.0
    return len(a&b)/len(a|b) if a|b else 0.0

def support_count(category):
    return len(category.get('support_records',[])) if isinstance(category.get('support_records'),list) else len({x.get('record_id') for x in category.get('support',[]) if isinstance(x,dict)})

def audit():
    h=read(HERE/'18_分类手册结构化草案.json'); cats=h['categories']
    duplicate_names=[]; zero_support=[]; pair_candidates=[]
    by_name={}
    for c in cats:
        by_name.setdefault((c['module'],c['name']),[]).append(c['id'])
        if support_count(c)==0: zero_support.append({'id':c['id'],'module':c['module'],'name':c['name'],'reason':'当前定义源没有明确支持记录'})
    for key,ids in by_name.items():
        if len(ids)>1: duplicate_names.append({'module':key[0],'name':key[1],'ids':ids})
    for a,b in combinations(cats,2):
        if a['module']!=b['module']:continue
        fields=[]
        for field in ['name','inclusion','exclusion']:
            score=jaccard(tokens(a.get(field)),tokens(b.get(field)))
            fields.append(score)
        score=max(fields)
        # 只把高相似度或名字相同/包含的项目列入人工队列，避免制造大量噪声。
        an,bn=a['name'],b['name']
        name_relation=an==bn or an in bn or bn in an
        if score>=0.28 or name_relation:
            pair_candidates.append({'module':a['module'],'left_id':a['id'],'left_name':an,'right_id':b['id'],'right_name':bn,'max_text_jaccard':round(score,4),'name_relation':name_relation,'decision':'人工检查是否同义、上下位或边界可区分'})
    pair_candidates.sort(key=lambda x:(-x['max_text_jaccard'],x['module'],x['left_id']))
    out={'schema':'handbook-audit-0.1','source':'18_分类手册结构化草案.json','handbook_version':h['version'],'category_count':len(cats),'support_counts':{c['id']:support_count(c) for c in cats},'duplicate_names':duplicate_names,'zero_support':zero_support,'pair_candidates':pair_candidates,'rules':{'support_count':'只统计定义源保存的支持记录，不等于标注正确次数','similarity':'名称、纳入边界和排除边界的字符二元组相似度仅用于排序人工审阅，不代表语义重复','action':'不自动合并、不自动改名、不根据模型票数决定类别'},'status':'待人工审阅'}
    (HERE/'34_分类手册结构审计.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['# 分类手册结构审计人工队列','',f'来源：`18_分类手册结构化草案.json`，版本：`{h["version"]}`。','',f'共{len(cats)}类。以下结果只用于安排人工审阅，不是语义正确性结论。','', '## 需要优先确认的类别对','', '|模块|类别A|类别B|相似度线索|处理要求|','|---|---|---|---:|---|']
    for x in pair_candidates:
        lines.append(f"|{x['module']}|{x['left_id']} {x['left_name']}|{x['right_id']} {x['right_name']}|{x['max_text_jaccard']}|人工判断同义、上下位或边界可区分|")
    lines += ['', '## 当前无定义源支持的类别','']
    if zero_support:
        for x in zero_support: lines.append(f"- {x['id']}（{x['module']}，{x['name']}）：先核对是否只是课程框架候选，不能凭空加入正式类别。")
    else: lines.append('- 无。')
    lines += ['', '## 审阅时每一对必须记录的结论','', '1. 是否描述同一个可观察对象。', '2. 如果不同，最小可执行边界是什么。', '3. 是否存在一个评语可以同时满足两类。', '4. 需要新增排除例句还是需要合并候选。', '5. 受影响的原始评语编号和后续人工任务批次。', '', '相似度只负责把可能有问题的类别排到前面，不能代替人工依据原文和定义进行判断。']
    (HERE/'35_分类手册边界审阅队列.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps({'category_count':len(cats),'pair_candidates':len(pair_candidates),'duplicate_names':len(duplicate_names),'zero_support':len(zero_support)},ensure_ascii=False))

if __name__=='__main__': audit()
