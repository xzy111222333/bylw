"""Read-only application standard. Research artefacts retain their own approval state."""
import hashlib
import json
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

VERSION = '1.0'
ROOT = Path(__file__).resolve().parents[2] / '研究过程记录' / '07_统一分类标准'
SOURCE = ROOT / '分类体系_v1.0' / '分类标准_v1.0.json'


@lru_cache(maxsize=1)
def draft():
    return json.loads((ROOT / '分类标准草案.json').read_text(encoding='utf-8-sig'))


@lru_cache(maxsize=1)
def release():
    raw = SOURCE.read_bytes()
    fingerprint = hashlib.sha256(raw.replace(b'\r\n', b'\n')).hexdigest()
    if fingerprint != 'f9feb5bb0555b2cc10a471c1691c7ffed1379861d9d8a13704a2bed95f025ce6':
        raise ValueError('v1.0 冻结文件已变化，请核对版本。')
    src = json.loads(raw)
    nodes = src['knowledge_nodes']
    dims = {key: src['issue_dimensions'][key] for key in ('issue_status', 'observable_manifestation', 'evidence_precision')}
    if (src['version'] != VERSION or len({n['id'] for n in nodes}) != 79
            or Counter(n['software'] for n in nodes) != {'Word': 40, 'Excel': 22, 'PPT': 17}
            or len({(n['software'], n['domain']) for n in nodes}) != 18):
        raise ValueError('分类标准与 v1.0 冻结清单不一致')
    evidence = defaultdict(list)
    for row in src['mappings']:
        if row['knowledge_id']:
            evidence[row['knowledge_id']].extend(row['evidence'])
    categories = [dict(n, module=n['software'], group=n['domain'], definition=n['rule'],
                       examples=evidence[n['id']], enabled=True) for n in nodes]
    return dict(version=VERSION, fingerprint=fingerprint,
                status='正式冻结稿', source_status=src['status'], source_approved=src['approved'],
                categories=categories, issue_dimensions=dims, behaviors=dims['observable_manifestation'],
                issue_status=dims['issue_status'], evidence_precision=dims['evidence_precision'],
                boundaries=src['boundaries'], mappings=src['mappings'])


@lru_cache(maxsize=1)
def _indexes():
    spec = release()
    nodes = {n['id']: n for n in spec['categories']}
    aliases = {}
    for row in spec['mappings']:
        for key in (row['old_id'], row['old_name']):
            aliases[row['software'], key] = row
    names = {(n['module'], n['name']): n['id'] for n in nodes.values()}
    manifestations = {b['id']: b['name'] for b in spec['behaviors']}
    codes = {v: k for k, v in manifestations.items()}
    for b in draft()['behaviors']:
        codes[b['id']] = codes[b['name']] = b['id']
    domains = {(n['module'], n['group']) for n in nodes.values()}
    return nodes, aliases, names, manifestations, codes, domains


def normalize_item(item, module, source_version=''):
    """Project only explicit ids or exact labels; never infer a leaf from partial evidence."""
    nodes, aliases, names, manifestations, codes, domains = _indexes()
    origin = source_version or item.get('taxonomy_version') or ''
    key = item.get('knowledge_id', item.get('knowledge', ''))
    detail = item.get('optional_detail') or None
    group = item.get('group') or ''
    mapping = aliases.get((module, key))
    kid = key if key in nodes else names.get((module, key))
    if not kid and mapping:
        kid, group = mapping['knowledge_id'], mapping['domain']
        detail = detail or mapping['optional_detail']
    if key in ('KE002', '单元格外观') and origin != VERSION and item.get('knowledge') != '单元格文字格式':
        kid = {'边框': 'KE003', '文字外观': 'KE002'}.get(detail)
        group = '数据与单元格'
    node = nodes.get(kid)
    if node and node['module'] != module:
        node = None
    if (module, group) not in domains:
        group = ''
    if not node or detail not in node['optional_details']:
        detail = None
    status = item.get('issue_status') or 'IS01'
    behavior = item.get('behavior') or ''
    code = item.get('manifestation_id', item.get('behavior_id') or codes.get(behavior.split('：', 1)[0]))
    precision = item.get('evidence_precision')
    if code in ('B06', 'B07'):
        precision = 'EP02' if code == 'B06' else 'EP03'
    elif code in ('B01', 'B02', 'B03', 'B04', 'B05'):
        code = 'IM' + code[1:]
    if status != 'IS01':
        precision = code = None
    elif code not in manifestations or precision in ('EP02', 'EP03'):
        code = None
    elif not precision:
        precision = 'EP01'
    return dict(item, knowledge_id=node['id'] if node else None, group=node['group'] if node else group,
                knowledge=node['name'] if node else '', optional_detail=detail,
                issue_status=status, manifestation_id=code, behavior=manifestations.get(code, ''),
                evidence_precision=precision, scope=item.get('scope') or '', taxonomy_version=VERSION,
                source_version=item.get('source_version') or origin,
                source_group=item.get('source_group', item.get('group', '')),
                source_knowledge=item.get('source_knowledge', item.get('knowledge', '')),
                source_behavior=item.get('source_behavior', behavior))
