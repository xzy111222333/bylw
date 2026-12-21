"""核对DeepSeek同一型号的消息接口与无可选参数调用。"""
import json
from pathlib import Path
import check_api as api
keys=api.load_secrets()
folder=sorted(Path(__file__).parent.glob('run_*'))[-1]
key=keys['DeepSeek']
model='deepseek-v4-pro'
expected={'连接':'成功','编号':3}
prompt='请原样返回JSON，不添加其他文字。'+json.dumps(expected,ensure_ascii=False)
tests=[('anthropic_messages','/messages',{'model':model,'messages':[{'role':'user','content':prompt}],'max_tokens':1024},{'x-api-key':key,'anthropic-version':'2023-06-01'}),('chat_minimal','/chat/completions',{'model':model,'messages':[{'role':'user','content':prompt}]},{})]
for protocol,endpoint,payload,headers in tests:
    result=api.request('https://mdkj.lol/v1'+endpoint,key,payload,extra_headers=headers)
    body=result.get('body',{})
    if protocol=='anthropic_messages':
        text=''.join(x.get('text','') for x in body.get('content',[]) if isinstance(x,dict))
    else: text=api.extract_text(body,'chat')
    record=api.sanitize(dict(label='DeepSeek',stage='protocol_diagnostic',protocol=protocol,requested_model=model,request=payload,text=text,valid=result.get('http_status')==200 and api.valid_answer(text,expected),**result),keys.values())
    with (folder/'attempts.jsonl').open('a',encoding='utf-8') as out: out.write(json.dumps(record,ensure_ascii=False)+'\n')
    print(json.dumps(record,ensure_ascii=False),flush=True)
