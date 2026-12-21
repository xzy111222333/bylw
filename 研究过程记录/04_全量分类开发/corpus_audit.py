"""建立650条逐字可回查的阅读索引，不自动认定错误事项。"""
from collections import Counter
import json,re
import pipeline as p

CUT=re.compile(r'[^。；;\n]+(?:[。；;]|\n|$)|[。；;\n]')
DEDUCTION=re.compile(r'(?:扣(?:除)?|减)\s*[0-9零一二三四五六七八九十百点.]+\s*分|(?:不扣分|未扣分|免扣分)')

def segments(text):
    parts=[{'start':m.start(),'end':m.end(),'text':m.group()} for m in CUT.finditer(text)]
    if ''.join(x['text'] for x in parts)!=text:raise ValueError('文本分段不完整')
    return parts

def build():
    if p.sha_bytes(p.DATA.read_bytes())!=p.EXPECTED_DATA_SHA:raise ValueError('650条源数据已变化')
    records=p.read_csv(p.DATA);rows=[];deductions=[];nondiagnostic=[]
    for record in records:
        rid=record['记录编号'];text=record['规范评语']
        for i,x in enumerate(segments(text),1):
            rows.append({'记录编号':rid,'片段编号':f'{rid}-C{i:03}','课程模块':record['课程模块'],'开始码点':x['start'],'结束码点':x['end'],'原文片段':x['text'],'疑似问题线索':bool(re.search(r'未|错误|不符|缺|漏|应为|要求|反了',x['text'])),'用途':'阅读核对，不代表独立问题或正式标签'})
        matches=[{'record_id':rid,'quote':m.group(),'start':m.start(),'end':m.end(),'status':'文字线索，范围和金额须核查'} for m in DEDUCTION.finditer(text)]
        deductions.extend(matches)
        if not re.search(r'[\u4e00-\u9fffA-Za-z0-9]',text):nondiagnostic.append({'record_id':rid,'text':text,'handling':'仅符号或空白，保留原文，不能自动当作无错误'})
    p.write_csv(p.HERE/'15_全量650条逐段阅读索引.csv',rows,list(rows[0]))
    p.write_json(p.HERE/'16_扣分文字线索.json',{'dataset_sha256':p.EXPECTED_DATA_SHA,'records_checked':len(records),'mentions':deductions,'boundary':'正则仅定位文字，可能漏写法，不能充当人工答案，不能将提到分数直接累加为扣分总数。'})
    summary={'updated_at':p.now(),'dataset_sha256':p.EXPECTED_DATA_SHA,'records':len(records),'chars':sum(len(r['规范评语']) for r in records),'segments':len(rows),'deduction_mentions':len(deductions),'symbol_only_records':nondiagnostic,'module_records':dict(Counter(r['课程模块'] for r in records)),'scope':'全部650条完成逐字分段与回拼验证，尚非650条完整语义分类或人工审定'}
    p.write_json(p.HERE/'17_全量阅读索引核验.json',summary)
    return summary
if __name__=='__main__':print(json.dumps(build(),ensure_ascii=False,indent=2))
