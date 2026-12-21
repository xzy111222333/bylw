"""三路独立归纳，复用凭据和流式传输，完整校验后才记成功。"""
import argparse,concurrent.futures as futures,csv,hashlib,importlib.util,json,os,re,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
RUN=HERE/'v1_1'
ROOT=HERE.parents[1]
sys.path.insert(0,str(HERE.parent/'04_全量分类开发'))
import stream_transport,execution_lock
spec=importlib.util.spec_from_file_location('connection_api',HERE.parent/'03_API接入检查/check_api.py')
api=importlib.util.module_from_spec(spec);spec.loader.exec_module(api)
MODELS={'GPT':'gpt-6.3-astra','Gemini':'gemini-4-neon','DeepSeek':'deepseek-v4.1-flash'}
DATA=ROOT/'清洗后数据/02_非空评语_脱敏.csv'
PILOT=['R0059','R0264','R0663']
def write(path,doc):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n',encoding='utf8');tmp.replace(path)
def read(path):return json.loads(path.read_text('utf-8-sig'))
def digest(data):return hashlib.sha256(data).hexdigest()
def dataset():
    with DATA.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    if len(rows)!=650 or len({r['记录编号'] for r in rows})!=650:raise ValueError('数据条数或编号不符')
    return [{'record_id':r['记录编号'],'module':r['课程模块'],'text':r['规范评语']} for r in rows]
def prepare():
    rows=dataset();indexed={r['record_id']:r for r in rows};batches=[[indexed[k] for k in PILOT]];chunk=[];size=0
    for r in rows:
        if r['record_id'] in PILOT:continue
        if chunk and (len(chunk)>=8 or size+len(r['text'])>2400):batches.append(chunk);chunk=[];size=0
        chunk.append(r);size+=len(r['text'])
    if chunk:batches.append(chunk)
    value={'version':'three-independent-1.1','data_sha256':digest(DATA.read_bytes()),'prompt_sha256':digest((HERE/'prompt_v1_1.txt').read_bytes()),'models':MODELS,'batches':batches,'pilot_batch':0,'max_attempts':6,'concurrency_per_model':2,'max_tokens':16000,'timeout':240}
    path=RUN/'manifest.json'
    if path.exists():
        existing=read(path)
        frozen=('version','data_sha256','prompt_sha256','models','batches','pilot_batch','concurrency_per_model','max_tokens','timeout')
        if any(existing.get(k)!=value.get(k) for k in frozen):raise ValueError('冻结清单变化，须另建版本，不混用原答案')
        value=existing
    else:write(path,value)
    return value

def parse(text):
    text=re.sub(r'^```(?:json)?\s*|\s*```$','',text.strip());return json.loads(text)
def evidence(value,text):
    if not isinstance(value,list) or not value or any(not isinstance(q,str) or not q.strip() or q not in text for q in value):raise ValueError('证据必须为原文连续引文')
def validate(doc,records):
    if not isinstance(doc,dict) or set(doc)!={'records'} or not isinstance(doc['records'],list):raise ValueError('根结构错误')
    source={r['record_id']:r for r in records};seen=set()
    for r in doc['records']:
        if not isinstance(r,dict) or set(r)!={'record_id','items','states','deductions','uncertain'}:raise ValueError('记录结构错误')
        rid=r['record_id']
        if rid not in source or rid in seen:raise ValueError('记录多出或重复')
        seen.add(rid);text=source[rid]['text'];ids=set()
        if any(not isinstance(r[k],list) for k in ['items','states','deductions','uncertain']):raise ValueError('字段必须为数组')
        if any(not isinstance(v,str) for v in r['uncertain']):raise ValueError('不确定说明须文字')
        for x in r['items']:
            if not isinstance(x,dict) or set(x)!={'id','object','knowledge','behavior','evidence','quantity'}:raise ValueError('问题字段错误')
            if not isinstance(x['id'],str) or not re.fullmatch('I[0-9]+',x['id']) or x['id'] in ids:raise ValueError('事项编号错误或重复')
            ids.add(x['id']);evidence(x['evidence'],text)
            if any(not isinstance(x[k],str) or not x[k].strip() for k in ['object','behavior']):raise ValueError('对象和表现为空')
            k=x['knowledge']
            if not isinstance(k,list) or len(k)!=3 or any(not isinstance(v,str) or not v.strip() for v in k) or k[0]!=source[rid]['module']:raise ValueError('知识路径或课程模块错误')
            if x['quantity'] is not None and (type(x['quantity'])!=int or x['quantity']<=0):raise ValueError('数量格式错误')
        for x in r['states']:
            required={'status','evidence'}
            if not isinstance(x,dict) or not required.issubset(x) or set(x)-required-{'item_ids'} or not isinstance(x['status'],str) or not x['status'].strip():raise ValueError('状态错误')
            evidence(x['evidence'],text)
            refs=x.get('item_ids',[])
            if not isinstance(refs,list) or any(i not in ids for i in refs) or len(set(refs))!=len(refs):raise ValueError('状态事项引用错误')
        for x in r['deductions']:
            if not isinstance(x,dict) or set(x)!={'amount','evidence','item_ids','scope'}:raise ValueError('扣分字段错误')
            if type(x['amount']) not in (int,float) or not 0<=x['amount']<10000:raise ValueError('扣分非有效数字')
            evidence(x['evidence'],text)
            if not isinstance(x['item_ids'],list) or any(i not in ids for i in x['item_ids']) or len(set(x['item_ids']))!=len(x['item_ids']):raise ValueError('扣分引用不存在或重复')
            if not isinstance(x['scope'],str) or not x['scope'].strip():raise ValueError('扣分范围缺失')
        if '不扣分' in text and not any(x['amount']==0 for x in r['deductions']):raise ValueError('明确不扣分却漏记0分组')
        if not r['items'] and not r['states'] and not r['uncertain']:raise ValueError('空记录缺少说明')
    if seen!=set(source):raise ValueError('遗漏输入记录')
    return doc

def call(label,task,prompt,validate_result,keys):
    # 每个任务单独落盘，断点续跑不重复发送已验证结果。
    folder=RUN/'outputs'/label/task;folder.mkdir(parents=True,exist_ok=True)
    result_path=folder/'valid.json'
    if result_path.exists():
        result=read(result_path);validate_result(result);return result
    prior=[int(f.stem.split('_')[-1]) for pat in ('attempt_*.json','events_*.jsonl') for f in folder.glob(pat) if f.stem.split('_')[-1].isdigit()];n=max(prior,default=0)
    max_attempts=json.loads((RUN/'manifest.json').read_text('utf8'))['max_attempts']
    if n>=max_attempts:raise RuntimeError(f'{label}/{task} 已达{max_attempts}次尝试，见任务记录')
    key=keys[label];last=''
    for attempt in range(n+1,max_attempts+1):
        payload={'model':MODELS[label],'messages':[{'role':'user','content':prompt}],'max_tokens':16000,'stream':True,'stream_options':{'include_usage':True}}
        result=stream_transport.request('https://mdkj.lol/v1/chat/completions',key,payload,timeout=240,event_path=folder/f'events_{attempt}_{time.time_ns()}.jsonl')
        body=result.get('body') or {};text=api.extract_text(body,'chat');doc=None;error=''
        try:
            if result.get('http_status')!=200 or result.get('stream_error') or result.get('transport_error'):raise ValueError(str(result.get('transport_error') or result.get('stream_error') or body.get('error') or result)[:600])
            choices=body.get('choices') or []
            if not choices or choices[0].get('finish_reason')!='stop':raise ValueError('回复被截断或无完整结束标记')
            doc=parse(text);validate_result(doc)
        except (ValueError,TypeError,KeyError) as ex:error=str(ex)
        clean=api.sanitize({'requested_model':MODELS[label],'prompt_sha256':digest(prompt.encode()),'result':result,'validation_error':error},keys.values());write(folder/f'attempt_{attempt}.json',clean)
        if not error:
            write(result_path,doc);print(f'{label} {task} 成功 {result.get("seconds")}秒',flush=True);return doc
        last=error;print(f'{label} {task} 第{attempt}次失败 {error[:220]}',flush=True)
        if result.get('http_status') in (401,403,404):break
        if attempt<max_attempts:time.sleep(min(4*attempt,20))
    raise RuntimeError(f'{label} {task} 未成功：{last[:300]}')

def extract_model(label,pilot,manifest,keys):
    with execution_lock.acquire(HERE/'locks'/(label+'.lock')) as got:
        if not got:raise RuntimeError(label+'已有执行进程')
        prompt=(HERE/'prompt_v1_1.txt').read_text('utf-8-sig');batches=manifest['batches'][:1] if pilot else manifest['batches']
        def batch(pair):
            i,rows=pair
            return call(label,f'extract_{i:03}',prompt+'\n输入评语：\n'+json.dumps(rows,ensure_ascii=False),lambda d:validate(d,rows),keys)
        # 一次只在途2批，异常即暴露，不继续向池中塞全量任务。
        with futures.ThreadPoolExecutor(max_workers=2) as pool:
            for start in range(0,len(batches),2):
                tasks=[pool.submit(batch,(i,batches[i])) for i in range(start,min(start+2,len(batches)))]
                for task in tasks:task.result()
    return label

def coverage(manifest):
    report={}
    expected={r['record_id'] for r in dataset()}
    for label in MODELS:
        found={}
        combined=RUN/'outputs'/label/'all_650_valid.json'
        if combined.exists():
            doc=validate(read(combined),dataset())
            found={r['record_id'] for r in doc['records']}
        else:
            for i,rows in enumerate(manifest['batches']):
                path=RUN/'outputs'/label/f'extract_{i:03}'/'valid.json'
                if path.exists():
                    doc=validate(read(path),rows)
                    found.update({r['record_id']:True for r in doc['records']})
            repair_root=RUN/'outputs'/label
            for path in repair_root.glob('repair_*/valid.json'):
                doc=read(path)
                for record in doc.get('records',[]):
                    rid=record.get('record_id')
                    if rid not in expected:raise ValueError('补跑结果含陌生记录')
                    found[rid]=True
        report[label]={'valid_records':len(found),'target':650,'missing_ids':[r['record_id'] for r in dataset() if r['record_id'] not in found]}
    write(RUN/'coverage.json',report);print(json.dumps({k:v['valid_records'] for k,v in report.items()},ensure_ascii=False),flush=True);return report

def main():
    parser=argparse.ArgumentParser();parser.add_argument('stage',choices=['prepare','pilot','extract','status']);args=parser.parse_args();manifest=prepare()
    if args.stage in ['prepare','status']:coverage(manifest);return
    if args.stage=='extract':
        gate=read(RUN/'pilot_review.json')
        if gate.get('approved_models')!=list(MODELS) or gate.get('prompt_sha256')!=manifest['prompt_sha256']:raise ValueError('缺少协调端实测内容审查，不能启动全量')
    keys=api.load_secrets();assert all(keys.get(k) for k in MODELS)
    errors=[]
    with futures.ThreadPoolExecutor(max_workers=3) as pool:
        tasks={pool.submit(extract_model,l,args.stage=='pilot',manifest,keys):l for l in MODELS}
        for task in futures.as_completed(tasks):
            try:task.result()
            except Exception as ex:errors.append({'model':tasks[task],'error':str(ex)});print(str(ex),flush=True)
    coverage(manifest);write(RUN/('last_'+args.stage+'.json'),{'errors':errors})
    if errors:raise SystemExit(1)
if __name__=='__main__':main()



