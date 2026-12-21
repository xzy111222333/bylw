"""分类发现试运行，固定24条、七模型，保留每次请求与验证结果。"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone, timedelta
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import time
import uuid
import zipfile
import stream_transport
import execution_lock
import xml.etree.ElementTree as ET

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
DATA=ROOT/'清洗后数据/02_非空评语_脱敏.csv'
OLD=ROOT/'研究过程记录/02_分类标准开发/第二轮_80条开发/01_开发样本80条.csv'
CONFIG=ROOT/'研究过程记录/02_分类标准开发/07_API接入配置示例.json'
PROMPT=HERE/'01_发现阶段公共提示_v0.1.txt'
EXPECTED_DATA_SHA='9af730d86a67c8d6a1bc219265858c796273692edfa7236ac6393e2171e94658'
SCHEMA='discovery-0.1'
TZ=timezone(timedelta(hours=8))
spec=importlib.util.spec_from_file_location('research_api',ROOT/'研究过程记录/03_API接入检查/check_api.py')
api=importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)

def now(): return datetime.now(TZ).isoformat()
def sha_bytes(data): return hashlib.sha256(data).hexdigest()
def encode(obj): return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
def write_json(path,value):
    temporary=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    temporary.replace(path)
def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def write_csv(path,rows,fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(rows)

def locate(text,quote,occurrence):
    if not isinstance(quote,str) or not quote or type(occurrence) is not int or occurrence<1:
        raise ValueError('证据必须有非空quote和正整数occurrence')
    starts=[m.start() for m in re.finditer('(?='+re.escape(quote)+')',text)]
    if occurrence>len(starts): raise ValueError('证据不存在或出现次数越界')
    start=starts[occurrence-1]
    return {'start':start,'end':start+len(quote)}

def privacy_findings(records):
    findings=[]
    patterns={'邮箱':r'[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',
              '手机':r'(?<!\d)1[3-9]\d{9}(?!\d)','长编号':r'(?<!\d)\d{15,18}[0-9Xx]?(?!\d)',
              '令牌':r'sk-[A-Za-z0-9_-]{20,}'}
    for r in records:
        for label,pattern in patterns.items():
            if re.search(pattern,r['规范评语']): findings.append({'record_id':r['记录编号'],'kind':label})
    return findings

def framework():
    inventory=read_csv(ROOT/'研究过程记录/01_课程资料盘点/资料台账.csv')
    selected={'M003':[1,17,25],'M007':[1,3,7,9],'M008':[5,10,12,25]}
    sources=[]
    for row in inventory:
        if row['资料编号'] not in selected: continue
        path=ROOT/row['相对路径']
        digest=sha_bytes(path.read_bytes())
        if digest!=row['SHA256']: raise ValueError('课程源文件哈希变化 '+row['资料编号'])
        with zipfile.ZipFile(path) as z:
            xml=ET.fromstring(z.read('word/document.xml'))
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        paras=[''.join(t.text or '' for t in p.findall('.//w:t',ns)) for p in xml.findall('.//w:p',ns)]
        excerpts=[{'paragraph':n,'text':paras[n-1]} for n in selected[row['资料编号']]]
        sources.append({'source_id':row['资料编号'],'path':row['相对路径'],'sha256':digest,'excerpts':excerpts})
    return {'version':'course-scope-0.1','status':'工作框架，非正式教学大纲，非最终类别表',
      'principle':'仅作组织提示，学生具体偏差和要求值仍须来自该条评语；Word参考材料不保证与每份作业完全对应。',
      'modules':[
       {'module':'Word','topics':['文字与段落格式','页面与图文排版','表格与计算','邮件合并','样式、目录与长文档'],
        'basis':'现有Word任务说明正文，选取段落可回查；不是完整课程范围','source_ids':['M003','M007','M008']},
       {'module':'Excel','topics':['基本输入与格式','公式与函数','查找、排序与筛选'],
        'basis':'现有两个评语来源的任务名称与课程模块，仅为待完善范围线索；未获得独立教学大纲或操作要求','source_ids':[]},
       {'module':'PPT','topics':['演示文稿制作'],
        'basis':'现有PPT评语来源任务名称与课程模块；细类从评语发现，不假称已有完整课程依据','source_ids':[]}],
      'sources':sources,'limitations':['未读取参考效果图片中的参数','缺少独立全课程大纲，不能证明课程全覆盖','知识点粗框架与错误表现类别分开']}

def prepare():
    if sha_bytes(DATA.read_bytes())!=EXPECTED_DATA_SHA: raise ValueError('原始650条版本变化，停止')
    rows=read_csv(DATA);old=read_csv(OLD)
    if len(rows)!=650 or len({r['记录编号'] for r in rows})!=650: raise ValueError('记录数或编号不符')
    grouped=defaultdict(list)
    for r in old: grouped[r['来源文件']].append(r)
    if len(grouped)!=8: raise ValueError('开发样本不是八来源')
    ids=[r['记录编号'] for g in grouped.values() for r in g[:3]]
    lookup={r['记录编号']:r for r in rows}
    if len(ids)!=24 or len(set(ids))!=24: raise ValueError('试运行选择错误')
    findings=privacy_findings(rows)
    write_json(HERE/'02_隐私模式检查.json',{'checked_at':now(),'records':650,'findings':findings,
      'boundary':'承接已脱敏CSV，额外扫描邮箱、手机、长编号和令牌；未提供对任意人名的完全识别保证。外发不含匿名学生号、成绩、来源行号。'})
    if findings: raise ValueError('发现潜在敏感字段，先核查02隐私模式检查')
    course=framework();write_json(HERE/'03_课程工作框架与来源.json',course)
    batch=[]
    for number,(source,group) in enumerate(grouped.items(),1):
        chosen=[lookup[r['记录编号']] for r in group[:3]]
        batch.append({'batch_id':f'P{number:02}','source':source,
            'records':[{'record_id':r['记录编号'],'module':r['课程模块'],'text':r['规范评语']} for r in chosen]})
    manifest={'prepared_at':now(),'schema_version':SCHEMA,'dataset_sha256':EXPECTED_DATA_SHA,
      'old_selection_sha256':sha_bytes(OLD.read_bytes()),'prompt_sha256':sha_bytes(PROMPT.read_bytes()),
      'framework_sha256':sha_bytes(encode(course)),'scope':'24条任务试运行，650条全量开发不变',
      'selection':'既有80条开发样本按原来源顺序各取原顺序前3条；全部此前已暴露；无总体代表性或统计充分性宣称',
      'batch_size_reason':'首次真实结构化任务每批3条，观察输出长度后再决定后续批量，防止长输出截断',
      'records':24,'batches':batch,'course_framework':course,
      'transport':'七个指定平台型号，同一中转站，实际后端独立性未验证',
      'limits':{'tasks':56,'attempts_per_task':2,'max_tokens_per_request':12000,'timeout_seconds':180}}
    target=HERE/'04_试运行输入清单.json'
    if target.exists():
        oldmanifest=json.loads(target.read_text(encoding='utf-8'))
        for key in ('dataset_sha256','prompt_sha256','framework_sha256','batches','limits'):
            if oldmanifest[key]!=manifest[key]: raise ValueError('已固定清单发生变化，请显式新建版本 '+key)
    else: write_json(target,manifest)
    duplicate=Counter(r['规范评语'] for r in rows)
    ledger=[]
    for r in rows:
        ledger.append({'记录编号':r['记录编号'],'课程模块':r['课程模块'],'作业批次':r['作业批次'],
          '来源文件':r['来源文件'],'原文SHA256':sha_bytes(r['规范评语'].encode()),'同全文记录数':duplicate[r['规范评语']],
          '历史80条开发':'是' if r['记录编号'] in {x['记录编号'] for x in old} else '否',
          '本次24条试运行':'是' if r['记录编号'] in ids else '否','用途':'分类体系开发，非独立未见测试'})
    write_csv(HERE/'05_全量650条台账.csv',ledger,list(ledger[0]))
    write_json(HERE/'06_准备核验.json',{'checked_at':now(),'records':650,'students_in_650_nonempty':len({r['学生匿名编号'] for r in rows}),
      'students_in_704_all_records':len({r['学生匿名编号'] for r in read_csv(ROOT/'清洗后数据/01_评语主表_脱敏.csv')}),
      'modules':dict(Counter(r['课程模块'] for r in rows)),'pilot_modules':dict(Counter(lookup[i]['课程模块'] for i in ids)),
      'pilot_ids':ids,'privacy_pattern_findings':len(findings),'source_hash_verified':len(course['sources'])})
    print('准备完成，650条台账与24条试运行输入已固定',flush=True)

class ValidationError(ValueError): pass

def validate(doc,records):
    errors=[];locations=[]
    texts={r['record_id']:r['text'] for r in records}
    def check(test,msg):
        if not test: errors.append(msg)
    def keys(obj,fields,path):
        good=isinstance(obj,dict)
        check(good,path+'必须为对象')
        if good: check(set(obj)==set(fields.split()),path+'字段不符')
        return good
    def evidence(arr,rid,path):
        check(isinstance(arr,list) and bool(arr),path+'证据为空或非数组')
        if not isinstance(arr,list): return
        for ev in arr:
            if not keys(ev,'quote occurrence',path): continue
            try:
                offsets=locate(texts[rid],ev.get('quote'),ev.get('occurrence'))
                locations.append(dict(record_id=rid,path=path,quote=ev['quote'],occurrence=ev['occurrence'],**offsets))
            except (ValueError,KeyError) as e: errors.append(path+str(e))
    def nonempty(obj,fields,path):
        for key in fields.split(): check(isinstance(obj.get(key),str) and bool(obj[key].strip()),path+'.'+key+'需非空文字')
    if not keys(doc,'schema_version records proposed_categories','root'): return ['根结构不是对象'],[]
    check(doc.get('schema_version')==SCHEMA,'版本错误')
    output=doc.get('records')
    if not isinstance(output,list): return errors+['records必须为数组'],[]
    seen=[]
    for record in output:
        if not keys(record,'record_id items deduction_groups record_states unresolved','record'): continue
        rid=record.get('record_id');seen.append(rid)
        if not isinstance(rid,str) or rid not in texts: errors.append('意外记录编号 '+str(rid));continue
        for field in ('items','deduction_groups','record_states','unresolved'):
            check(isinstance(record.get(field),list),rid+field+'必须为数组')
        if any(not isinstance(record.get(f),list) for f in ('items','deduction_groups','record_states','unresolved')):continue
        items=record['items'];states=record['record_states'];groups=record['deduction_groups']
        check(bool(items or states or record['unresolved']),rid+'空结果未解释')
        check(all(isinstance(x,str) and bool(x.strip()) for x in record['unresolved']),rid+'unresolved类型不符')
        ids=[];refs={}
        for item in items:
            if not keys(item,'local_id status object evidence knowledge manifestation actual expected quantity uncertainty deduction_group_ids brief_reason',rid+'.item'):continue
            ident=item.get('local_id');ids.append(ident)
            if not isinstance(ident,str):errors.append(rid+'事项ID非文字');continue
            nonempty(item,'local_id object knowledge manifestation brief_reason',rid+ident)
            check(item.get('status') in ('明确错误','复合不符合','待确认'),rid+ident+'状态错误')
            evidence(item.get('evidence'),rid,rid+ident)
            for field in ('actual','expected','uncertainty'):
                check(item.get(field) is None or isinstance(item[field],str),rid+ident+field+'类型错误')
            q=item.get('quantity');check(q is None or type(q) is int and q>0,rid+ident+'quantity错误')
            refs[ident]=item.get('deduction_group_ids')
            check(isinstance(refs[ident],list) and all(isinstance(x,str) for x in refs[ident]),rid+ident+'扣分引用错误')
        for state in states:
            if not keys(state,'local_id state object evidence',rid+'.state'):continue
            ids.append(state.get('local_id'));nonempty(state,'local_id object',rid+'.state')
            check(state.get('state') in ('未提交','未找到','无明确错误','表扬','矛盾','其他'),rid+'状态类别错误')
            evidence(state.get('evidence'),rid,rid+'.state')
        check(all(isinstance(x,str) for x in ids) and len(set(str(x) for x in ids))==len(ids),rid+'事项状态ID重复或非法')
        gids=[];groupmap={}
        for group in groups:
            if not keys(group,'group_id evidence amount status item_ids scope scope_known',rid+'.group'):continue
            gid=group.get('group_id');gids.append(gid)
            if not isinstance(gid,str):errors.append(rid+'扣分组ID非法');continue
            groupmap[gid]=group
            nonempty(group,'group_id scope',rid+gid)
            evidence(group.get('evidence'),rid,rid+gid)
            amount=group.get('amount');check(type(amount) in (int,float) and math.isfinite(amount) and amount>=0,rid+gid+'金额错误')
            check(group.get('status') in ('扣分','不扣分'),rid+gid+'扣分状态错误')
            if group.get('status')=='不扣分':check(amount==0,rid+gid+'不扣分金额不为0')
            if group.get('status')=='扣分':check(type(amount) in (int,float) and amount>0,rid+gid+'扣分金额不为正')
            check(type(group.get('scope_known')) is bool,rid+gid+'scope_known错误')
            links=group.get('item_ids')
            check(isinstance(links,list) and all(isinstance(x,str) and x in ids for x in links),rid+gid+'关联不存在事项')
            if isinstance(links,list):check(len(set(str(x) for x in links))==len(links),rid+gid+'重复关联')
        check(len(set(str(x) for x in gids))==len(gids),rid+'重复扣分组')
        for ident,linked in refs.items():
            if not isinstance(linked,list):continue
            check(len(set(str(x) for x in linked))==len(linked),rid+ident+'重复扣分引用')
            for gid in linked:
                check(isinstance(gid,str) and gid in groupmap and ident in groupmap[gid].get('item_ids',[]),rid+ident+'扣分双向关系不符')
        for gid,group in groupmap.items():
            for ident in group.get('item_ids',[]) if isinstance(group.get('item_ids'),list) else []:
                if isinstance(ident,str) and ident in refs:
                    check(isinstance(refs[ident],list) and gid in refs[ident],rid+gid+'反向关系不符')
    check(len(seen)==len(texts) and len(set(str(x) for x in seen))==len(seen) and set(str(x) for x in seen)==set(texts),'记录覆盖缺失或重复')
    cats=doc.get('proposed_categories');check(isinstance(cats,list),'proposed_categories必须为数组')
    for cat in cats if isinstance(cats,list) else []:
        if not keys(cat,'knowledge definition boundary support','category'):continue
        nonempty(cat,'knowledge definition boundary','category')
        support=cat.get('support');check(isinstance(support,list) and bool(support),'类别缺证据')
        for ev in support if isinstance(support,list) else []:
            if not keys(ev,'record_id quote occurrence','category.support'):continue
            rid=ev.get('record_id')
            if not isinstance(rid,str) or rid not in texts:errors.append('类别支持编号不存在');continue
            evidence([{'quote':ev.get('quote'),'occurrence':ev.get('occurrence')}],rid,'category.support')
    return errors,locations

def parse(text):
    stripped=text.strip()
    fenced=stripped.startswith(chr(96)*3)
    if fenced:
        stripped=re.sub(r'^\x60\x60\x60(?:json)?\s*','',stripped)
        stripped=re.sub(r'\s*\x60\x60\x60$','',stripped)
    return json.loads(stripped),fenced

def version_paths(version):
    if version not in ('v0.1','v0.2'): raise ValueError('未知任务版本')
    return (HERE/'04_试运行输入清单.json',PROMPT,HERE/'试运行_v0.1') if version=='v0.1' else (HERE/'12_试运行输入清单_v0.2.json',HERE/'13_发现阶段公共提示_v0.2.txt',HERE/'试运行_v0.2')

def prepare_revision():
    manifest_path,prompt_path,output=version_paths('v0.2')
    original=json.loads((HERE/'04_试运行输入清单.json').read_text(encoding='utf-8'))
    original['prompt_sha256']=sha_bytes(prompt_path.read_bytes())
    original['task_revision']='v0.2'
    original['stream_labels']=['GPT','Grok']
    original['stream_timeout_seconds']=240
    original['revision_reason']='发现跨文件漏项与明确零扣分遗漏，加入逐段核对及简短输出要求；相同24条，不声称独立检验'
    original['previous_manifest_sha256']=sha_bytes((HERE/'04_试运行输入清单.json').read_bytes())
    if manifest_path.exists():
        if json.loads(manifest_path.read_text(encoding='utf-8'))!=original: raise ValueError('修订版清单变化，须另建版本')
    else: write_json(manifest_path,original)
    return original

def model_has_pause(label,root=None):
    root=HERE if root is None else root
    return any(root.glob('试运行_v*/'+label+'_*/usage_alert.json')) or any(root.glob('试运行_v*/'+label+'_*/authentication_alert.json'))

def run(only=None,max_tasks=56,version='v0.1'):
    manifest_path,prompt_path,output=version_paths(version)
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    if sha_bytes(DATA.read_bytes())!=manifest['dataset_sha256'] or sha_bytes(prompt_path.read_bytes())!=manifest['prompt_sha256']:
        raise ValueError('输入或提示变化，停止')
    config=json.loads(CONFIG.read_text(encoding='utf-8'));api.validate_config(config)
    stored=api.load_secrets() if any(not os.environ.get(x['api_key_env']) for x in config['candidates']) else {}
    keys={x['secret_label']:os.environ.get(x['api_key_env']) or stored[x['secret_label']] for x in config['candidates']}
    output.mkdir(exist_ok=True)
    selected=[x for x in config['candidates'] if not only or x['secret_label'] in only]
    done=0
    for item in selected:
        label=item['secret_label']
        with execution_lock.acquire(HERE/'执行锁'/(label+'.lock')) as acquired:
            if not acquired:
                print(json.dumps({'label':label,'status':'同一路任务正在运行，未发送重复请求'},ensure_ascii=False),flush=True)
                continue
            if model_has_pause(label):continue
            key=os.environ.get(item['api_key_env']) or keys[label]
            for batch in manifest['batches']:
                # 每个新批次前读取暂停标记，避免运行中新增的控制被忽略。
                if model_has_pause(label):break
                if done>=max_tasks:return summarize(version=version)
                prompt=prompt_path.read_text(encoding='utf-8')
                modules={r['module'] for r in batch['records']}
                course=manifest['course_framework']
                scope={'version':course['version'],'principle':course['principle'],'modules':[x for x in course['modules'] if x['module'] in modules]}
                if 'Word' in modules: scope['sources']=course['sources']
                material={'phase':'独立类别发现试运行','schema_version':SCHEMA,'course_framework':scope,'records':batch['records']}
                payload={'model':item['requested_model'],'messages':[{'role':'system','content':prompt},{'role':'user','content':json.dumps(material,ensure_ascii=False)}],'max_tokens':12000}
                if label in manifest.get('stream_labels',[]):payload.update(stream=True,stream_options={'include_usage':True})
                fingerprint=sha_bytes(encode(payload))
                taskdir=output/(label+'_'+batch['batch_id']+'_'+fingerprint[:12]);taskdir.mkdir(exist_ok=True)
                if (taskdir/'validated.json').exists():continue
                if (taskdir/'interruption.json').exists():continue
                starts=list(taskdir.glob('request_start_*.json'))
                if any(not (taskdir/('attempt_'+f.stem.rsplit('_',1)[1]+'.json')).exists() for f in starts):
                    write_json(taskdir/'interruption.json',{'reason':'请求已开始但未收到持久化响应，计费未知，不自动重发','billing_unknown':True})
                    continue
                attemptfiles=list(taskdir.glob('attempt_*.json'))
                if len(attemptfiles)>=2:continue
                write_json(taskdir/'task.json',{'label':label,'batch_id':batch['batch_id'],'requested_model':item['requested_model'],
                  'payload_sha256':fingerprint,'dataset_sha256':manifest['dataset_sha256'],'record_ids':[r['record_id'] for r in batch['records']],
                  'scope':'pilot','task_revision':version,'prompt_sha256':manifest['prompt_sha256'],'max_attempts':2})
                previous=json.loads(sorted(attemptfiles)[-1].read_text(encoding='utf-8'))['validation_errors'] if attemptfiles else []
                for attempt in range(len(attemptfiles)+1,3):
                    actual=json.loads(json.dumps(payload,ensure_ascii=False))
                    if previous: actual['messages'].append({'role':'user','content':'上次输出未通过结构或原文核验，请重做本批全部完整记录。核验问题为'+json.dumps(previous[:12],ensure_ascii=False)})
                    started=now()
                    write_json(taskdir/f'request_start_{attempt:02}.json',{'started_at':started,'request_sha256':sha_bytes(encode(actual)),'request':actual,'response_file':f'attempt_{attempt:02}.json'})
                    if actual.get('stream'):
                        result=stream_transport.request(item['base_url']+'/chat/completions',key,actual,timeout=manifest.get('stream_timeout_seconds',240),event_path=taskdir/f'stream_events_{attempt:02}.jsonl')
                    else:result=api.request(item['base_url']+'/chat/completions',key,actual,timeout=180)
                    body=result.get('body');text=api.extract_text(body,'chat');doc=None;locations=[];fenced=False
                    errors=[]
                    if result.get('http_status')!=200:errors.append('HTTP或网络失败')
                    if isinstance(body,dict) and body.get('error'):errors.append('响应包含error')
                    choices=body.get('choices') or [] if isinstance(body,dict) else []
                    finish=choices[0].get('finish_reason') if choices else None
                    if finish not in ('stop','end_turn'):errors.append('未正常结束 '+str(finish))
                    if not errors:
                        try:
                            doc,fenced=parse(text);errors,locations=validate(doc,batch['records'])
                        except (ValueError,TypeError,KeyError) as error:errors=['JSON或结构解析失败 '+str(error)]
                    reported=(body.get('usage') or {}).get('completion_tokens') if isinstance(body,dict) else None
                    usage_anomaly=type(reported) in (int,float) and reported>actual['max_tokens']
                    record={'usage_exceeds_requested_cap':usage_anomaly,'started_at':started,'finished_at':now(),'request':actual,'request_sha256':sha_bytes(encode(actual)),
                      'response':result,'text':text,'validation_errors':errors,'fenced_json':fenced,'mechanically_valid':not errors,
                      'note':'机械检查不检验语义完整性，不能充当模型准确率'}
                    write_json(taskdir/f'attempt_{attempt:02}.json',api.sanitize(record,keys.values()))
                    print(json.dumps({'label':label,'batch':batch['batch_id'],'attempt':attempt,'http':result.get('http_status'),
                      'seconds':result['seconds'],'mechanically_valid':not errors,'errors':errors[:2]},ensure_ascii=False),flush=True)
                    if usage_anomaly:
                        write_json(taskdir/'usage_alert.json',{'reported_completion_tokens':reported,'requested_max_tokens':actual['max_tokens'],'action':'停止该型号后续新增请求，待核查用量可信性'})
                    if not errors:
                        write_json(taskdir/'validated.json',api.sanitize(doc,keys.values()));write_json(taskdir/'evidence_locations.json',api.sanitize(locations,keys.values()));break
                    if usage_anomaly:break
                    previous=errors
                    if result.get('http_status') in (401,403):
                        write_json(taskdir/'authentication_alert.json',{'http_status':result['http_status'],'action':'停止该型号后续新增任务，保留失败，需排查认证或站点拒绝原因'})
                        break
                    time.sleep(2)
                done+=1
                summarize(quiet=True,version=version)
                if (taskdir/'usage_alert.json').exists() or (taskdir/'authentication_alert.json').exists():break
    return summarize(version=version)

def summarize(quiet=False,version='v0.1'):
    _,_,output=version_paths(version)
    tasks=[];usage=Counter();coverage=defaultdict(set);failures=[]
    candidates=[];issues=[]
    if not output.exists():return {}
    for taskfile in sorted(output.glob('*/task.json')):
        task=json.loads(taskfile.read_text(encoding='utf-8'));d=taskfile.parent
        attempts=[json.loads(p.read_text(encoding='utf-8')) for p in sorted(d.glob('attempt_*.json'))]
        for a in attempts:
            b=a['response'].get('body',{})
            for k,v in b.get('usage',{}).items() if isinstance(b,dict) else []:
                if type(v) in (int,float):usage[k]+=v
        good=(d/'validated.json').exists()
        pending_response=any(not (d/('attempt_'+start.stem.rsplit('_',1)[1]+'.json')).exists() for start in d.glob('request_start_*.json'))
        status='机械检查通过' if good else '客户端中断，计费未知' if (d/'interruption.json').exists() else '用量异常，已暂停' if (d/'usage_alert.json').exists() else '认证或站点拒绝，已暂停' if (d/'authentication_alert.json').exists() else '响应尚未存档，可能仍在执行' if pending_response else '两次尝试未通过' if len(attempts)>=2 else '尚可有限重试'
        row={**task,'attempts':len(attempts),'mechanically_valid':good,'execution_status':status,'item_count':0,'state_count':0}
        if good:
            doc=json.loads((d/'validated.json').read_text(encoding='utf-8'))
            coverage[task['label']].update(r['record_id'] for r in doc['records'])
            for r in doc['records']:
                row['item_count']+=len(r['items']);row['state_count']+=len(r['record_states'])
                for item in r['items']:
                    issues.append({'model_label':task['label'],'model':task['requested_model'],'record_id':r['record_id'],
                        'local_id':item['local_id'],'knowledge':item['knowledge'],'manifestation':item['manifestation'],'status':item['status'],
                        'object':item['object'],'evidence':json.dumps(item['evidence'],ensure_ascii=False),
                        'deduction_groups':json.dumps(item['deduction_group_ids'],ensure_ascii=False),'uncertainty':item['uncertainty'] or ''})
            for cat in doc['proposed_categories']:candidates.append(dict(model_label=task['label'],batch_id=task['batch_id'],**cat))
        elif not pending_response or (d/'interruption.json').exists():failures.append({'label':task['label'],'batch_id':task['batch_id'],'status':status,'errors':(['客户端中断，第二次响应及计费未知'] if (d/'interruption.json').exists() else attempts[-1]['validation_errors'] if attempts else ['尚无响应'])})
        tasks.append(row)
    summary={'updated_at':now(),'expected_tasks':56,'tasks_created':len(tasks),'tasks_with_attempts':sum(t['attempts']>0 for t in tasks),'mechanically_valid_tasks':sum(r['mechanically_valid'] for r in tasks),
      'coverage_records_by_model':{x:len(coverage[x]) for x in api.LABELS},'items_by_model':{x:sum(t['item_count'] for t in tasks if t['label']==x) for x in api.LABELS},
      'reported_usage_including_retries':dict(usage),'actual_cost_verified':False,'interrupted_tasks_with_unknown_billing':sum((f.parent/'interruption.json').exists() for f in output.glob('*/task.json')),'usage_alert_tasks':sum(1 for _ in output.glob('*/usage_alert.json')),'failures':failures,'tasks':tasks,
      'interpretation':'仅表示接口、格式、原文引用与关系机械核验；尚未人工验证，也未证明全部错误已抽全。'}
    write_json(HERE/'07_试运行覆盖与用量.json' if version=='v0.1' else output/'summary.json',summary)
    write_json(HERE/'08_模型候选原始汇总.json' if version=='v0.1' else output/'candidates.json',candidates)
    if issues:write_csv(HERE/'09_试运行事项对照.csv' if version=='v0.1' else output/'issues.csv',issues,list(issues[0]))
    if not quiet:print(json.dumps({k:v for k,v in summary.items() if k not in ('tasks','failures')},ensure_ascii=False,indent=2),flush=True)
    return summary

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['prepare','prepare-revision','run','summarize'])
    parser.add_argument('--version',choices=['v0.1','v0.2'],default='v0.2')
    parser.add_argument('--only',nargs='+',choices=api.LABELS)
    parser.add_argument('--max-tasks',type=int,default=56)
    args=parser.parse_args()
    if args.action=='prepare':prepare()
    elif args.action=='prepare-revision':prepare_revision()
    elif args.action=='run':
        if not 1<=args.max_tasks<=56:raise ValueError('试运行每次最多56任务')
        result=run(args.only,args.max_tasks,args.version)
        raise SystemExit(1 if result.get('failures') else 0)
    else:summarize(version=args.version)
