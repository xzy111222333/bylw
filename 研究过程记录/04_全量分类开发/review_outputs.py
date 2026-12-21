"""生成待审查的遗漏线索，不将字符覆盖率当准确率。"""
import json,re
from pathlib import Path
import pipeline as p

def scan(version='v0.1'):
    manifest_path,_,output=p.version_paths(version)
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    texts={r['record_id']:r['text'] for b in manifest['batches'] for r in b['records']}
    flags=[]
    for f in sorted(output.glob('*/validated.json')):
        task=json.loads((f.parent/'task.json').read_text(encoding='utf-8'))
        doc=json.loads(f.read_text(encoding='utf-8'))
        for r in doc['records']:
            text=texts[r['record_id']]
            intervals=[]
            for x in r['items']+r['record_states']:
                for ev in x['evidence']:
                    pos=p.locate(text,ev['quote'],ev['occurrence']);intervals.append((pos['start'],pos['end']))
            for m in re.finditer(r'[^。；\n]+',text):
                clause=m.group()
                if re.search(r'未|错误|不符|缺|漏|应为|要求|反了|不扣分',clause):
                    if not any(a<m.end() and b>m.start() for a,b in intervals):
                        flags.append({'label':task['label'],'record_id':r['record_id'],'kind':'未被事项或状态证据引用的疑似问题片段','quote':clause,'start':m.start(),'end':m.end(),'status':'待语义核查'})
            for g in r['deduction_groups']:
                if g['scope_known'] and not g['item_ids']:
                    flags.append({'label':task['label'],'record_id':r['record_id'],'kind':'范围已知但未关联事项或状态的扣分组','group_id':g['group_id'],'scope':g['scope'],'status':'待语义核查'})
    result={'updated_at':p.now(),'flags':flags,'interpretation':'仅供审查线索，可能包含误报与漏报。字符覆盖不能证明完整抽取，不自动修改结果。'}
    p.write_json(p.HERE/'10_遗漏与扣分待审查线索.json' if version=='v0.1' else output/'review_flags.json',result)
    print('待审查线索',len(flags))
    return result
if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--version',choices=['v0.1','v0.2'],default='v0.1')
    scan(parser.parse_args().version)
