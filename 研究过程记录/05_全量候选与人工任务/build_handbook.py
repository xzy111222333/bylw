"""从全量原文建立可追溯知识点草案、归并提案与固定人工分层名单。"""
import collections,csv,hashlib,json,random,re
from pathlib import Path
import full_run as f
p=f.p;HERE=f.HERE
VERSION='handbook-0.2-candidate'

def read_json(path):return json.loads(path.read_text(encoding='utf-8-sig'))

def definitions():
    result=[];counts=collections.Counter()
    for line in (HERE/'17_知识点定义源.tsv').read_text(encoding='utf-8-sig').splitlines():
        if not line.strip():continue
        mod,group,name,inc,exc,*terms=line.split('|');counts[mod]+=1
        code={'Word':'W','Excel':'E','PPT':'P'}[mod]+f'{counts[mod]:03}'
        result.append(dict(id=code,module=mod,group=group,name=name,inclusion=inc,exclusion=exc,search_patterns=terms,status='协调AI编制，待独立人工验证'))
    if len({x['id'] for x in result})!=len(result):raise ValueError('类别编号重复')
    for x in result:
        for pat in x['search_patterns']:re.compile(pat,re.I)
    return result

MANIFESTATIONS=[
 ('M01','未设置或缺失','原文明说未插入、未做、缺少。','没有提供实际情况的要求句不得归缺失。'),
 ('M02','内容或取值不符','原文明确指出实际文字或值与要求不同。','不能由结果不符反推公式或心理原因。'),
 ('M03','对象范围或位置不符','明确说错页、错节、错区域、错对象位置。','只说未全部满足多个要求时用复合不符合。'),
 ('M04','数量不足或遗漏','明确指出少了记录、内容或输出对象。','未提交在状态中登记；示例数量不扩展为完整清单。'),
 ('M05','数量多余或重复','明确指出多出记录、示例系列或重复编号。','不能把同一错误的多种说法重复登记。'),
 ('M06','实现方法不符','原文能证明用了手工替代自动、直接页面替代母版或未用指定函数。','只有结果值或文件名不能证明实现方法。'),
 ('M07','复合不符合','原文整体否定多个要求，不能判断各属性是否分别出错。','能分别证明的独立偏差应拆开记录。'),
 ('M08','偏差表现不明','能确定有问题，但没有足够信息区分上述表现。','不能为了填表猜一个更具体表现。'),
 ('M09','尚不能认定错误','只有要求、建议或原文矛盾，没有充分错误证据。','状态也必须对应待确认、建议或矛盾，不计确定错误。')]
ITEM_STATUS=['明确错误','复合不符合','待确认','建议','矛盾']
RECORD_STATUS=['未提交','未找到','表扬','无明确错误','矛盾','其他状态']

def evidence_support(category,rows):
    found=[]
    for r in rows:
        if r['课程模块']!=category['module']:continue
        text=r['规范评语'];hits=[]
        for pattern in category['search_patterns']:
            for m in re.finditer(pattern,text,re.I):
                start=max(text.rfind('；',0,m.start()),text.rfind('。',0,m.start()),text.rfind('\n',0,m.start()))+1
                ends=[n for char in '；。\n' if (n:=text.find(char,m.end()))>=0]
                end=min(ends)+1 if ends else len(text)
                hits.append((start,end))
        if hits:
            start,end=sorted(set(hits))[0]
            found.append({'record_id':r['记录编号'],'start':start,'end':end,'quote':text[start:end],'kind':'关键词检索线索，不是确认该类错误'})
    return found

def proposals(categories):
    path=HERE/'08_知识点原始候选目录.csv'
    raw=p.read_csv(path) if path.exists() else []
    out=[]
    for x in raw:
        name=x['知识点候选'];options=[]
        for c in categories:
            if c['module']!=x['课程模块']:continue
            matches=[pat for pat in c['search_patterns'] if re.search(pat,name,re.I)]
            if c['name'] in name or matches:options.append({'id':c['id'],'name':c['name'],'matching_patterns':matches})
        out.append({'raw_id':x['候选编号'],'module':x['课程模块'],'raw_path':name,'support_record_ids':x['支持记录编号'].split(','),'options':options,'option_count':len(options),'decision':'待语义审查' if options else '待新增或重新检索','boundary':'同词命中不等于语义等价，不自动给原答改标签'})
    return out

def assignment(rows):
    path=HERE/'21_人工分层名单_协调端.json'
    practice=sorted({x['record_id'] for x in read_json(p.HERE/'18_边界案例与待定规则.json')['cases']} | {'R0404'})
    if len(practice)!=12:raise ValueError('练习记录应为12条')
    rng=random.Random(20261213);pools={}
    for mod in ['Word','Excel','PPT']:
        ids=sorted(r['记录编号'] for r in rows if r['课程模块']==mod and r['记录编号'] not in practice)
        rng.shuffle(ids);pools[mod]=ids
    rounds=[]
    for label in ['第一轮','第二轮']:
        ids=[]
        for mod,count in [('Word',25),('Excel',11),('PPT',4)]:ids+=pools[mod][:count];pools[mod]=pools[mod][count:]
        rng.shuffle(ids);rounds.append({'name':label,'ids':ids})
    remaining=[rid for mod in ['Word','Excel','PPT'] for rid in pools[mod]];rng.shuffle(remaining)
    allids=practice+rounds[0]['ids']+rounds[1]['ids']+remaining
    if len(allids)!=650 or len(set(allids))!=650:raise ValueError('名单未独立覆盖650')
    value={'version':'assignment-0.1','seed':20261213,'dataset_sha256':p.EXPECTED_DATA_SHA,'practice_ids':practice,'practice_selection_note':'原12个边界案例只涉及11条不同评语，补入R0404实际值与要求值相同的矛盾案例，形成12条练习；不算独立一致性样本。','rounds':rounds,'remaining_ids':remaining,'repeat_ids':rng.sample(rounds[1]['ids'],4),'boundary':'重复呈现编号仅协调端保留，练习不计独立一致性；第二轮和后续材料必须用修订后的手册重新构建'}
    if path.exists():
        if value!=read_json(path):raise ValueError('名单变化，不能覆盖冻结版本')
    else:p.write_json(path,value)
    return value

def build():
    rows=f.data();categories=definitions()
    for c in categories:
        c['support']=evidence_support(c,rows)
        c['support_records']=len(c['support'])
        c['evidence_boundary']='正文提及或文件名命中均仅作检索线索；不用于断言发生错误'
    proposed=proposals(categories)
    value={'version':VERSION,'dataset_sha256':p.EXPECTED_DATA_SHA,'classification_unit':'有原文证据的独立问题，或范围明确的复合问题','categories':categories,'manifestations':[dict(zip(['id','name','inclusion','exclusion'],x)) for x in MANIFESTATIONS],'item_status':ITEM_STATUS,'record_status':RECORD_STATUS,'boundary':'草案待人工验证，不能称完美标准或人工参考答案'}
    p.write_json(HERE/'18_分类手册结构化草案.json',value)
    p.write_json(HERE/'20_知识点语义归并提案.json',{'at':p.now(),'proposals':proposed,'proposal_counts':{'total':len(proposed),'no_lexical_option':sum(not x['options'] for x in proposed),'one_lexical_option':sum(len(x['options'])==1 for x in proposed),'multiple_lexical_options':sum(len(x['options'])>1 for x in proposed)},'unresolved_semantic_decisions':len(proposed),'boundary':'词形检索提出归并选项，尚未完成逐类语义裁决；无多数票真值'})
    lines=['# 分类手册草案 v0.2','','本手册是待人工试标的协调草案。类别编号用于本版本，后续合并需保留旧新映射。全部650条参与开发，类别并不代表已覆盖计算机基础课的所有可能内容。','','## 标注顺序','','通读全部评语，划出对象与证据，再拆事项，再选知识点、表现与状态，最后关联扣分。未提交等记录状态单独登记。具体拆分及扣分规则见上一阶段24号文件和本阶段14号说明。','','例如“字体和字号未全部符合要求”不能认定两项都错，保留文字段落组合要求与复合不符合；“字体是宋体应为楷体，字号是18磅应为20磅”可以拆为两项。','','## 如何选类别','','先看原文能证明的操作对象，再看操作属性。对象专属类别优先于普通格式类别，例如“图题注字号不符”选题注格式，“标题1样式行距不符”选样式属性。同一偏差只选一个最具体且有依据的知识点，不同时登记父子两类。需要另一类别时使用新增出口，记录建议及证据，不硬塞现有选项。','','以下支持数量只表示原文检索命中记录数，含正确要求、建议和文件名线索，不是错误频次，也不代表定义已经验证。','','## 知识点目录','']
    for c in categories:
        lines += [f"### {c['id']} {c['module']} / {c['group']} / {c['name']}",'',c['inclusion']+'。','',c['exclusion']+'。','',f"原文检索支持 {len(c['support'])} 条。"]
        if c['support']:
            s=c['support'][0];lines += ['',f"例证位置为 {s['record_id']} 的第{s['start']+1}至{s['end']}个字符。",'', '> '+s['quote'].replace('\n','\n> ')]
        else:lines+=['','尚无直接命中支持，保留为课程框架候选，人工选择时仍必须给出证据；不据此声称已观察到错误。']
        lines+=['']
    lines+=['## 错误表现目录','']
    for code,name,inc,exc in MANIFESTATIONS:lines += [f'### {code} {name}','',inc, '',exc,'']
    lines += ['## 状态与扣分','','待确认、建议和矛盾单独统计，不能直接算确定错误。明确不扣分记0分，未提扣分保持未知。共享扣分建一个组，可关联多条事项或状态，不将分数平均摊给知识点。','','## 面向教师的统计','','问题次数与涉及学生人数分开，原文写“9处”只说明范围内有9处，不允许编造8条没有指明的位置。给出例证及范围，不能由排序结果错误推断学生粗心。模型候选必须按模型分开统计，不相加。原文及类别归并尚未人工验证时，统计标记候选。','','## 冻结条件','','必须经过独立人工应用、分歧复盘和修订复验，形成定义清楚且可执行的版本，再制作参考答案和正式自动评分。保留全部初判及修改，不将一致票数当真值。']
    (HERE/'19_分类手册草案_v0.2.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    assigned=assignment(rows)
    fragments=p.read_csv(p.HERE/'15_全量650条逐段阅读索引.csv')
    # 覆盖检查只定位尚未被检索词覆盖的片段，不能把命中率解释为分类准确率。
    print('fragment fields',list(fragments[0]))
    report={'at':p.now(),'categories':len(categories),'zero_support_ids':[c['id'] for c in categories if not c['support']],'raw_paths':len(proposed),'raw_paths_without_options':sum(not x['options'] for x in proposed),'raw_paths_with_multiple_options':sum(len(x['options'])>1 for x in proposed),'semantic_decisions_pending':len(proposed),'semantic_merge_complete':False,'human_validation_complete':False,'assignment_counts':{'practice':12,'round1':40,'round2':40,'remaining':558,'extra_presentations':4}}
    p.write_json(HERE/'22_手册与人工准备核验.json',report);print(json.dumps(report,ensure_ascii=False))
    return value,assigned
if __name__=='__main__':build()
