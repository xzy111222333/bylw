"""使用合成文本检查七模型，逐次记录，令牌不写入项目。"""
import argparse, ctypes, json, os, re, time, urllib.request, urllib.error
from ctypes import wintypes
from pathlib import Path
from datetime import datetime, timezone, timedelta
ROOT=Path(__file__).resolve().parents[2]
CONFIG=ROOT/'研究过程记录/02_分类标准开发/07_API接入配置示例.json'
SECRET=Path.home()/'.codex/research-secrets/thesis-mdkj.dpapi'
LABELS=['GPT','Claude','Gemini','Kimi','DeepSeek','Grok','GLM']
def load_secrets():
    class Blob(ctypes.Structure):
        _fields_=[('cbData',wintypes.DWORD),('pbData',ctypes.POINTER(ctypes.c_ubyte))]
    data=SECRET.read_bytes()
    buf=ctypes.create_string_buffer(data)
    src=Blob(len(data),ctypes.cast(buf,ctypes.POINTER(ctypes.c_ubyte)))
    dst=Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(src),None,None,None,None,0,ctypes.byref(dst)):
        raise ctypes.WinError()
    try:
        return json.loads(ctypes.string_at(dst.pbData,dst.cbData))
    finally:
        ctypes.windll.kernel32.LocalFree(dst.pbData)
def sanitize(value,secrets=()):
    text=json.dumps(value,ensure_ascii=False)
    for key in secrets:
        if key: text=text.replace(key,'[REDACTED]')
    return json.loads(re.sub(r'sk-[A-Za-z0-9_-]+','[REDACTED]',text))
def extract_text(body,protocol):
    if not isinstance(body,dict) or body.get('error'): return ''
    if protocol=='chat':
        choices=body.get('choices') or []
        content=choices[0].get('message',{}).get('content','') if choices else ''
        if isinstance(content,str): return content.strip()
        if isinstance(content,list): return ''.join(x.get('text','') for x in content if isinstance(x,dict)).strip()
        return ''
    return ''.join(c.get('text','') for item in body.get('output',[]) if isinstance(item,dict) for c in item.get('content',[]) if isinstance(c,dict) and c.get('type')=='output_text').strip()
def valid_answer(text,expected):
    text=re.sub(r'^\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60$','',text.strip())
    try: return json.loads(text)==expected
    except (ValueError,TypeError): return False
def request(url,key,payload=None,timeout=90,extra_headers=None):
    start=time.monotonic()
    req=urllib.request.Request(url,data=None if payload is None else json.dumps(payload).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','User-Agent':'ThesisConnectionCheck/1.0',**(extra_headers or {})})
    try:
        with urllib.request.urlopen(req,timeout=timeout) as response:
            status,raw=response.status,response.read().decode('utf-8',errors='replace')
    except urllib.error.HTTPError as error:
        status,raw=error.code,error.read().decode('utf-8',errors='replace')
    except (urllib.error.URLError,TimeoutError,OSError) as error:
        return {'http_status':None,'seconds':round(time.monotonic()-start,3),'transport_error':str(error)}
    try: body=json.loads(raw)
    except ValueError: body={'non_json_response':raw[:3000]}
    return {'http_status':status,'seconds':round(time.monotonic()-start,3),'body':body}
def validate_config(config):
    items=config.get('candidates',[])
    if len(items)!=len(LABELS): raise ValueError('配置必须包含七个已选模型')
    for label,item in zip(LABELS,items):
        if item.get('api_key_env')!='RESEARCH_'+label.upper()+'_API_KEY':
            raise ValueError('配置顺序或令牌标签不一致，停止请求')
        if not item.get('requested_model'): raise ValueError('缺少指定模型')

def run(only=None):
    config=json.loads(CONFIG.read_text(encoding='utf-8'))
    validate_config(config)
    stored=load_secrets() if any(not os.environ.get(item['api_key_env']) for item in config['candidates']) else {}
    keys={label:os.environ.get(item['api_key_env']) or stored[label] for label,item in zip(LABELS,config['candidates'])}
    folder=Path(__file__).parent/('run_'+datetime.now(timezone(timedelta(hours=8))).strftime('%Y%m%d_%H%M%S'))
    folder.mkdir()
    def save(record):
        clean=sanitize(dict(record,recorded_at=datetime.now(timezone(timedelta(hours=8))).isoformat()),keys.values())
        with (folder/'attempts.jsonl').open('a',encoding='utf-8') as out: out.write(json.dumps(clean,ensure_ascii=False)+'\n')
        print(json.dumps({k:clean.get(k) for k in ('label','stage','http_status','seconds','valid')},ensure_ascii=False),flush=True)
    summary=[]
    for label,item in zip(LABELS,config['candidates']):
        if only and label not in only: continue
        key,model=keys[label],item['requested_model']
        base=item.get('base_url') or 'https://mdkj.lol/v1'
        listing=request(base+'/models',key,timeout=40)
        body=listing.get('body',{})
        ids=[m.get('id') for m in body.get('data',[]) if isinstance(m,dict)] if isinstance(body,dict) else []
        save(dict(label=label,stage='models',requested_model=model,**listing))
        successes=0
        protocol='chat'
        for number in (1,2):
            expected={'连接':'成功','编号':number}
            prompt='这是合成连接测试。请原样返回以下JSON，不添加其他文字。'+json.dumps(expected,ensure_ascii=False)
            for attempt in range(3):
                if protocol=='chat':
                    payload={'model':model,'messages':[{'role':'user','content':prompt}],'max_tokens':1024}
                    endpoint='/chat/completions'
                else:
                    payload={'model':model,'input':prompt,'max_output_tokens':1024}
                    endpoint='/responses'
                result=request(base+endpoint,key,payload)
                text=extract_text(result.get('body'),protocol)
                good=result.get('http_status')==200 and valid_answer(text,expected)
                save(dict(label=label,stage='generation',requested_model=model,protocol=protocol,task=number,attempt=attempt+1,request=payload,text=text,valid=good,**result))
                if good:
                    successes+=1
                    break
                status=result.get('http_status')
                message=str(result.get('body',result.get('transport_error',''))).lower()
                if status in (400,404,405,422) and protocol=='chat' and any(x in message for x in ('responses','endpoint','not supported','unsupported','not found','路由')):
                    protocol='responses'
                    continue
                if status in (401,403): break
                if status is None or status in (429,500,502,503,504):
                    time.sleep(3)
                    continue
                break
            if successes==0: break
        state='两次合成调用通过' if successes==2 else '仅一次合成调用通过' if successes else '调用未通过'
        item.update(base_url=base,protocol='openai_chat_completions' if protocol=='chat' else 'openai_responses',secret_label=label,secret_store=str(SECRET),connection_status=state)
        item.update(model_listed=model in ids,successful_synthetic_tasks=successes,protocol_verified=successes>0,connection_checked_on=datetime.now(timezone(timedelta(hours=8))).date().isoformat(),latest_evidence=str(folder/'attempts.jsonl'))
        if successes==2: item.pop('failure_reason',None)
        else: item['failure_reason']='本轮未完成两次合成任务，详见latest_evidence中逐次响应'
        summary.append(dict(label=label,requested_model=model,listed=model in ids,list_http_status=listing.get('http_status'),successful_tasks=successes,status=state,protocol=item['protocol']))
        (folder/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
        config.update(status='已执行合成文本接入检查，详见03_API接入检查',base_url=base,secret_storage='环境变量优先，否则读取当前Windows用户的DPAPI加密文件')
        CONFIG.write_text(json.dumps(config,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('REPORT='+str(folder),flush=True)
    return summary
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--only',nargs='+',choices=LABELS)
    result=run(parser.parse_args().only)
    raise SystemExit(0 if all(row['successful_tasks']==2 for row in result) else 1)
