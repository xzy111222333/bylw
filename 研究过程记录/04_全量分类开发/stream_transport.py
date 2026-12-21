"""保存逐事件响应，严格检查流是否完整，不把中断当成功。"""
import json,time,urllib.error,urllib.request

class StreamError(ValueError): pass

class Accumulator:
    def __init__(self):
        self.content=[];self.finish=None;self.usage=None;self.model=None;self.ident=None;self.done=False;self.events=0
    def feed(self,data):
        if self.done: raise StreamError('结束标记后仍有数据')
        if data=='[DONE]':self.done=True;return
        doc=json.loads(data)
        if not isinstance(doc,dict):raise StreamError('流事件不是对象')
        if doc.get('error'):raise StreamError('上游返回错误 '+json.dumps(doc['error'],ensure_ascii=False))
        self.events+=1
        if doc.get('model'):self.model=doc['model']
        if doc.get('id'):self.ident=doc['id']
        if doc.get('usage') is not None:self.usage=doc['usage']
        for choice in doc.get('choices',[]):
            if choice.get('index',0)!=0:raise StreamError('未请求的多候选响应')
            delta=choice.get('delta') or {}
            content=delta.get('content')
            if content is not None:
                if not isinstance(content,str):raise StreamError('content不是文本')
                self.content.append(content)
            if choice.get('finish_reason') is not None:self.finish=choice['finish_reason']
    def body(self,strict=True):
        if strict and (not self.done or self.finish is None):raise StreamError('流缺少结束标记或finish_reason')
        return {'id':self.ident,'model':self.model,'choices':[{'index':0,'message':{'role':'assistant','content':''.join(self.content)},'finish_reason':self.finish}], 'usage':self.usage or {}}

def request(url,key,payload,timeout=240,event_path=None):
    started=time.monotonic();acc=Accumulator();status=None;headers={};first=None;error=None
    req=urllib.request.Request(url,data=json.dumps(payload,ensure_ascii=False).encode('utf-8'),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','Accept':'text/event-stream','User-Agent':'ThesisConnectionCheck/1.0'},method='POST')
    if event_path is None:raise ValueError('必须给出流事件存档路径')
    try:
        with urllib.request.urlopen(req,timeout=timeout) as response,event_path.open('x',encoding='utf-8') as trace:
            status=response.status;headers={k:v for k,v in response.headers.items() if k.lower() in ('content-type','x-request-id','cf-ray')}
            if 'text/event-stream' not in response.headers.get('Content-Type','').lower():
                raw=response.read().decode('utf-8');trace.write(raw.replace(key,'<REDACTED>'));trace.flush()
                return {'http_status':status,'seconds':round(time.monotonic()-started,3),'body':json.loads(raw),'headers':headers,'stream_requested_but_json':True}
            pending=[]
            for raw in response:
                if first is None:first=round(time.monotonic()-started,3)
                line=raw.decode('utf-8').rstrip('\r\n')
                trace.write(json.dumps({'seconds':round(time.monotonic()-started,3),'line':line.replace(key,'<REDACTED>')},ensure_ascii=False)+'\n');trace.flush()
                if time.monotonic()-started>timeout:raise StreamError('流超过总时间上限')
                if not line:
                    if pending:acc.feed('\n'.join(pending));pending=[]
                    if acc.done:break
                elif line.startswith('data:'):pending.append(line[5:].lstrip(' '))
            if pending:acc.feed('\n'.join(pending))
            body=acc.body()
    except urllib.error.HTTPError as exc:
        status=exc.code
        raw=exc.read().decode('utf-8',errors='replace')
        try:body=json.loads(raw)
        except ValueError:body={'error':raw}
    except (OSError,ValueError,TimeoutError) as exc:
        error=type(exc).__name__+': '+str(exc);body=acc.body(strict=False);body['error']=error
    return {'http_status':status,'seconds':round(time.monotonic()-started,3),'body':body,'headers':headers,'stream_complete':acc.done and error is None,'first_event_seconds':first,'stream_events':acc.events,'stream_error':error,'events_file':str(event_path)}
