"""单条精简分类任务，保留原答、版本、失败及全量覆盖。"""
import argparse,concurrent.futures,copy,csv,importlib.util,json,os,sys,time,zipfile,hashlib,io
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'04_全量分类开发'))
import pipeline as p
import stream_transport,execution_lock
PROMPT=HERE/'02_公共任务_v0.3.txt'
OUTPUT=HERE/'独立原答_v0.3'
MANIFEST=HERE/'03_全量任务清单_v0.3.json'
PAUSES=HERE/'路由暂停_v0.3'

def normalize(doc,record):
    if not isinstance(doc,dict) or set(doc)!=set('record_id items record_states deduction_groups unresolved'.split()):
        raise ValueError('新版根字段不符')
    out=copy.deepcopy(doc)
    if not isinstance(out['items'],list) or not isinstance(out['deduction_groups'],list):raise ValueError('items或deduction_groups非数组')
    allowed=set('local_id status object evidence knowledge manifestation actual expected quantity uncertainty'.split())
    for item in out['items']:
        if not isinstance(item,dict) or set(item)!=allowed:raise ValueError('新版事项字段不符')
        item['brief_reason']='本地兼容层固定说明，模型依据见evidence'
        item['deduction_group_ids']=[g.get('group_id') for g in out['deduction_groups'] if isinstance(g,dict) and isinstance(g.get('item_ids'),list) and item['local_id'] in g['item_ids']]
    compatible={'schema_version':p.SCHEMA,'records':[out],'proposed_categories':[]}
    errors,locations=p.validate(compatible,[record])
    if errors:raise ValueError('；'.join(errors[:12]))
    return compatible,locations

def data():
    if p.sha_bytes(p.DATA.read_bytes())!=p.EXPECTED_DATA_SHA:raise ValueError('输入哈希变化')
    rows=p.read_csv(p.DATA)
    if len(rows)!=650 or len({r['记录编号'] for r in rows})!=650:raise ValueError('记录范围错误')
    if p.privacy_findings(rows):raise ValueError('隐私模式检查发现风险，停止外发')
    return rows

def archive_code():
    sources=list(HERE.glob('*.py'))+list((HERE.parent/'04_全量分类开发').glob('*.py'))+[p.ROOT/'研究过程记录/03_API接入检查/check_api.py']
    mapping={str(f.relative_to(p.ROOT)).replace('\\','/'):p.sha_bytes(f.read_bytes()) for f in sources}
    digest=p.sha_bytes(p.encode(mapping));target=HERE/'代码快照'/('source_'+digest[:16]+'.zip');target.parent.mkdir(exist_ok=True)
    if not target.exists():
        with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
            for f in sources:z.write(f,str(f.relative_to(p.ROOT)))
    return {'inventory':mapping,'archive':str(target.relative_to(HERE)),'archive_sha256':p.sha_bytes(target.read_bytes())}

def prepare():
    rows=data();cfg=json.loads(p.CONFIG.read_text(encoding='utf-8'));p.api.validate_config(cfg)
    old=json.loads((p.HERE/'12_试运行输入清单_v0.2.json').read_text(encoding='utf-8'))
    # 先检查原有复杂案例，再覆盖其他来源和全部记录，不改变原始记录。
    preferred=['R0132','R0428','R0317','R0059','R0066','R0060','R0658','R0622','R0423']
    priority=preferred+[r['record_id'] for b in old['batches'] for r in b['records']]
    order=list(dict.fromkeys(priority+[r['记录编号'] for r in rows]))
    value={'version':'compact-discovery-0.3','created_at':p.now(),'dataset_sha256':p.EXPECTED_DATA_SHA,'prompt_sha256':p.sha_bytes(PROMPT.read_bytes()),
        'models':{label:item['requested_model'] for label,item in zip(p.api.LABELS,cfg['candidates'])},'records':650,'order':order,
        'pilot_ids':order[:24],'max_attempts':2,'max_tokens':12000,'stream':True,'timeout_seconds':240,'concurrency_per_model':1,
        'normalization':'本地增加旧协议固定说明和由扣分组导出的反向引用，不增加语义结论','code':archive_code()}
    if MANIFEST.exists():
        existing=json.loads(MANIFEST.read_text(encoding='utf-8'))
        for field in ('dataset_sha256','prompt_sha256','models','order','max_tokens','stream','timeout_seconds'):
            if value[field]!=existing[field]:raise ValueError('冻结清单变化，须另建版本 '+field)
        return existing
    p.write_json(MANIFEST,value);return value

def task_dir(label,rid):return OUTPUT/label/rid

def run_model(label,limit,phase):
    manifest=json.loads(MANIFEST.read_text(encoding='utf-8'));rows={r['记录编号']:r for r in data()}
    if p.sha_bytes(PROMPT.read_bytes())!=manifest['prompt_sha256']:raise ValueError('提示变化')
    cfg=json.loads(p.CONFIG.read_text(encoding='utf-8'));p.api.validate_config(cfg)
    item=cfg['candidates'][p.api.LABELS.index(label)]
    if item['requested_model']!=manifest['models'][label]:raise ValueError('模型配置变化')
    key=os.environ.get(item['api_key_env']) or p.api.load_secrets()[label]
    PAUSES.mkdir(exist_ok=True)
    with execution_lock.acquire(HERE/'执行锁'/(label+'.lock')) as acquired:
        if not acquired:raise RuntimeError('同路任务正在执行 '+label)
        count=0
        ids=manifest['pilot_ids'] if phase=='pilot' else manifest['order']
        for rid in ids:
            if count>=limit or (PAUSES/(label+'.json')).exists():break
            folder=task_dir(label,rid);folder.mkdir(parents=True,exist_ok=True)
            if (folder/'validated.json').exists():continue
            if any(not (folder/('attempt_'+x.stem.rsplit('_',1)[1]+'.json')).exists() for x in folder.glob('request_start_*.json')):
                p.write_json(folder/'interruption.json',{'at':p.now(),'billing_unknown':True,'reason':'已发送请求缺少完整归档，不自动重发'})
                continue
            attempts=sorted(folder.glob('attempt_*.json'))
            if len(attempts)>=manifest['max_attempts']:continue
            r=rows[rid];record={'record_id':rid,'module':r['课程模块'],'text':r['规范评语']}
            request={'model':item['requested_model'],'messages':[{'role':'system','content':PROMPT.read_text(encoding='utf-8')},{'role':'user','content':json.dumps(record,ensure_ascii=False)}], 'max_tokens':manifest['max_tokens'],'stream':True,'stream_options':{'include_usage':True}}
            task={'label':label,'record_id':rid,'module':r['课程模块'],'model':item['requested_model'],'version':manifest['version'],'dataset_sha256':manifest['dataset_sha256'],'prompt_sha256':manifest['prompt_sha256'],'base_url':item['base_url'],'payload_sha256':p.sha_bytes(p.encode(request)),'execution_phase':phase}
            p.write_json(folder/'task.json',task)
            previous=[]
            if attempts:previous=json.loads(attempts[-1].read_text(encoding='utf-8'))['errors']
            for attempt in range(len(attempts)+1,manifest['max_attempts']+1):
                if (PAUSES/(label+'.json')).exists():break
                actual=copy.deepcopy(request)
                if previous:actual['messages'].append({'role':'user','content':'上次核验失败，请完整重做本条。问题为'+json.dumps(previous[:8],ensure_ascii=False)})
                p.write_json(folder/f'request_start_{attempt:02}.json',{'at':p.now(),'request':actual,'request_sha256':p.sha_bytes(p.encode(actual)),'code':manifest['code']['archive_sha256']})
                result=stream_transport.request(item['base_url']+'/chat/completions',key,actual,timeout=manifest['timeout_seconds'],event_path=folder/f'stream_events_{attempt:02}.jsonl')
                body=result.get('body') or {};choices=body.get('choices') or [];text=p.api.extract_text(body,'chat');errors=[];out=None;loc=[]
                if result.get('http_status')!=200 or body.get('error'):errors.append('HTTP或上游响应错误')
                if not choices or choices[0].get('finish_reason') not in ('stop','end_turn'):errors.append('响应未正常结束')
                if not errors:
                    try:doc,_=p.parse(text);out,loc=normalize(doc,record)
                    except (ValueError,TypeError,KeyError) as exc:errors=[str(exc)]
                tokens=(body.get('usage') or {}).get('completion_tokens');anomaly=type(tokens) in (int,float) and tokens>manifest['max_tokens']
                saved={'finished_at':p.now(),'response':result,'text':text,'errors':errors,'mechanically_valid':not errors,'reported_usage_exceeds_request':anomaly,'note':'机械通过不表示语义正确，价格与实际账单未核实'}
                p.write_json(folder/f'attempt_{attempt:02}.json',p.api.sanitize(saved,[key]))
                if not errors:
                    p.write_json(folder/'validated.json',out);p.write_json(folder/'evidence_locations.json',loc)
                print(json.dumps({'model':label,'record':rid,'attempt':attempt,'http':result.get('http_status'),'seconds':result['seconds'],'valid':not errors,'errors':errors[:2]},ensure_ascii=False),flush=True)
                if anomaly or result.get('http_status') in (401,402,403):
                    p.write_json(PAUSES/(label+'.json'),{'at':p.now(),'record_id':rid,'reason':'报告用量超过请求值' if anomaly else '认证、权限或余额异常','usage':body.get('usage'),'http':result.get('http_status'),'action':'暂停此路新增请求，其他工作继续'})
                    break
                if not errors:break
                previous=errors;time.sleep(2)
            count+=1
    return label

def classify_status(valid,pending,interrupted,running,attempts):
    if valid:return 'valid'
    if pending:return 'interrupted' if interrupted or not running else 'in_progress'
    return 'failed' if attempts else 'not_started'

def summarize():
    # 各路独立进程都会在结束时重算。用独立锁串行写汇总，避免Windows替换临时文件时互相占用。
    lock_path=HERE/'执行锁'/'summary.lock'
    for _ in range(120):
        with execution_lock.acquire(lock_path) as available:
            if available:
                return _summarize_locked()
        time.sleep(0.25)
    raise TimeoutError('等待汇总写锁超时')

def _summarize_locked():
    rows=data();coverage=[];totals={}
    for label in p.api.LABELS:
        counts={'valid':0,'failed':0,'not_started':0,'in_progress':0,'interrupted':0};usage={}
        with execution_lock.acquire(HERE/'执行锁'/(label+'.lock')) as available:running=not available
        for r in rows:
            rid=r['记录编号'];folder=task_dir(label,rid)
            valid=(folder/'validated.json').exists();attempts=list(folder.glob('attempt_*.json'))
            pending=any(not (folder/('attempt_'+x.stem.rsplit('_',1)[1]+'.json')).exists() for x in folder.glob('request_start_*.json'))
            interrupted=(folder/'interruption.json').exists()
            status=classify_status(valid,pending,interrupted,running,attempts);counts[status]+=1
            for a in attempts:
                d=json.loads(a.read_text(encoding='utf-8'))
                for k,v in (d['response'].get('body',{}).get('usage') or {}).items():
                    if type(v) in (int,float):usage[k]=usage.get(k,0)+v
            coverage.append({'model':label,'record_id':rid,'module':r['课程模块'],'status':status,'attempts':len(attempts),'meaning':'候选机械结果，非人工答案'})
        totals[label]={'coverage':counts,'reported_usage':usage,'paused':(PAUSES/(label+'.json')).exists()}
    summary={'at':p.now(),'models':totals,'actual_cost_verified':False,'boundary':'各路报告用量原样分列，不推算实际扣费；全部650条用于开发'}
    p.write_json(HERE/'04_全量覆盖与用量.json',summary)
    p.write_csv(HERE/'05_逐条处理状态.csv',coverage,list(coverage[0]));return summary

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('action',choices=['prepare','run','summarize']);ap.add_argument('--phase',choices=['pilot','full'],default='pilot');ap.add_argument('--only',nargs='+',choices=p.api.LABELS);ap.add_argument('--limit',type=int,default=650);args=ap.parse_args()
    if args.action=='prepare':prepare()
    elif args.action=='summarize':print(json.dumps(summarize(),ensure_ascii=False,indent=2))
    else:
        prepare()
        if not 1<=args.limit<=650:raise ValueError('每路任务上限必须为1至650')
        with concurrent.futures.ThreadPoolExecutor(max_workers=7) as pool:
            futures=[pool.submit(run_model,label,args.limit,args.phase) for label in (args.only or p.api.LABELS)]
            for future in concurrent.futures.as_completed(futures):print('FINISHED',future.result(),flush=True)
        summarize()
