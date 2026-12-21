"""把本轮两份首答放在本脚本旁边，运行 python 比对答卷.py。只读原答。"""
import csv
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parent
page = (root / '独立试标_A.html').read_text(encoding='utf8')
data = page.split('const [tasks,nodes]=', 1)[1].split(",role='A'", 1)[0]
tasks, nodes = json.loads(data)
batch = hashlib.sha256(data.encode()).hexdigest()[:14]


def load(role):
    path = root / f'独立试标_{role}_{batch}.json'
    doc = json.loads(path.read_text(encoding='utf8'))
    if doc['batch'] != batch or doc['role'] != role or not doc.get('final') or len(doc['answers']) != len(tasks):
        raise ValueError(f'{role} 答卷版本、身份或完成状态不匹配')
    for task, answer in zip(tasks, doc['answers']):
        if not answer['done'] or not answer['issues'] or any(task[k] != answer[k] for k in task):
            raise ValueError(f"{role} 任务不符：{task['id']}")
        for x in answer['issues']:
            start = x['start'] - task['offset']
            if start < 0 or task['text'][start:x['end'] - task['offset']] != x['quote']:
                raise ValueError(f"{role} 引文不符：{task['id']}")
    return doc['answers']


def signature(answer):
    spans = {x['id']: (x['start'], x['end']) for x in answer['issues']}
    fields = {'性质': ['status'], '领域和知识点': ['domain', 'node'], '细节': ['detail'], '表现和精度': ['how', 'precision'], '对象和参数': ['object', 'range', 'actual', 'required']}
    result = {'拆分或证据': sorted(spans.values())}
    for name, keys in fields.items():
        result[name] = sorted((spans[x['id']], *(x.get(k, '') for k in keys)) for x in answer['issues'])
    result['扣分'] = answer['mode'], sorted((g['scope'], g['amount'], sorted(spans[i] for i in g['issues'])) for g in answer['groups'])
    return result


def describe(answer):
    lines = [' / '.join(str(x[k]) for k in ('quote','status','domain','node','detail','how','precision','object','range','actual','required','note') if x.get(k)) for x in answer['issues']]
    return '\n'.join(lines + [answer['mode'], json.dumps(answer['groups'], ensure_ascii=False), answer.get('note', '')])


left, right = load('A'), load('B')
with (root / '试标分歧_待人工复核.csv').open('w', encoding='utf-8-sig', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(['题组','片段','任务','原文','严格对比（非信度）','A','B'])
    for a, b in zip(left, right):
        x, y = signature(a), signature(b)
        diff = [k for k in x if x[k] != y[k]]
        if '拆分或证据' in diff:
            diff = ['先配对事项，再复核其他字段']
        elif len(set(x['拆分或证据'])) < len(x['拆分或证据']):
            diff.insert(0, '同引文多事项，人工配对')
        writer.writerow([a['q'], a['id'], a['title'], a['text'], '；'.join(diff) or '结构字段相同，另看备注', describe(a), describe(b)])
print('已生成试标分歧_待人工复核.csv，不覆盖原始答卷。')
