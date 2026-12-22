"""python -m induction.file INPUT.xlsx [--allow-upload --max-calls N]."""
import argparse
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from .corpus import ROOT, digest
from .handbook import export
from .ingest import load
from .protocol import POST, effective
from .pipeline import execute_study
from .quality import assess
from .runtime import Context, FIELDS, ROUTES, Stopped, read, write

METHOD = dict(A1='字符或词 TF-IDF + K-means', A2='NMF 主题分解', B1='BGE + K-means',
              B2='BGE + BERTopic', C1='直接归纳', C2='TnT-LLM 第一阶段中文适配',
              C3='TopicGPT 中文适配', C4='工具建类智能体', D1='语义增强与证据修订')


def scopes(snapshot, axis):
    units = [{k: u[k] for k in ('id','module','text')} for u in snapshot['units'] if u['status']=='candidate']
    if axis != 'behavior':
        by_module = {}
        for u in units:
            by_module.setdefault(u['module'], []).append(u)
        for module, group in by_module.items():
            yield 'knowledge', module, group
    if axis != 'knowledge' and units:
        yield 'behavior', 'all', units


class FileContext(Context):
    """One ledger for all axes, modules and shards. Each call has a scoped stage key."""
    def __init__(self, root, route, config, units, db, provider, scope):
        super().__init__(root, route, config, units, db, provider)
        self.scope = scope
        self.folder = root / route / scope
        self.folder.mkdir(parents=True,exist_ok=True)

    def explain(self, groups, hints):
        if self.config.get('local_cards') and self.route[0] in 'AB':
            from .local_cards import describe
            return describe(self.units, groups, self.axis)
        return super().explain(groups, hints)

    def ask(self,stage,instruction,data):
        return super().ask(self.scope + ':' + stage,instruction,data)

    def check(self):
        super().check()
        if (self.root/self.route/'cancel').exists():
            raise Stopped('已取消')


def reduce_cards(ctx, cards, stage):
    # Only whole categories can be merged. Membership and original evidence stay local.
    compact = [dict(index=i, **{k:c[k] for k in FIELDS}) for i,c in enumerate(cards)]
    answer = ctx.ask(stage, '合并不同批次中真正同义的类别，保留罕见项。不同操作或边界不可仅因措辞相似而合并。'
                     '仅返回 {"merges":[{"indices":[0,1],"name":"名称","definition":"定义",'
                     '"include":"纳入条件","exclude":"排除条件"}]}。只列合并项，下标不重复，不合并则空数组。',
                     {'categories':compact})
    edits = answer.get('merges')
    if not isinstance(edits,list):
        raise ValueError('缺少合并清单')
    used, merged = set(), []
    for item in edits:
        if not isinstance(item,dict) or set(item)!=set(FIELDS)|{'indices'}:
            raise ValueError('跨批合并字段不合法')
        indices=item['indices']
        if not isinstance(indices,list) or len(indices)<2:
            raise ValueError('跨批合并至少两个来源')
        members=[]
        for i in indices:
            if type(i) is not int or not 0<=i<len(cards) or i in used:
                raise ValueError('合并引用错误或重复')
            used.add(i)
            members.extend(cards[i]['members'])
        merged.append(dict(members=members,**{k:item[k] for k in FIELDS}))
    out=merged+[c for i,c in enumerate(cards) if i not in used]
    ctx.save(stage,dict(before=compact,edits=edits,after=out))
    return out


def build(ctx, window):
    if ctx.config.get('predicate_view') and ctx.axis == 'behavior' and ctx.route[0] in 'AB':
        from .discovery import cluster
        from .local_cards import surface
        view = [dict(u, text=surface(u['text'], ctx.axis)) for u in ctx.units]
        groups, hints = cluster(ctx, view)
        if not groups:
            raise ValueError('没有形成有效类别，请查看原始聚类记录')
        return ctx.publish(ctx.explain(groups, hints))
    return _generate(ctx, window)


def _generate(ctx, window, direct=False):
    def execute(part):
        if direct:
            from .generative import _direct
            return part.publish(_direct(part))
        return part.execute()

    if len(ctx.units)<=window or ctx.route.startswith(('A','B')) or (ctx.route=='C1' and ctx.prompt=='panorama'):
        return execute(ctx)
    cards=[]
    history=[]
    for start in range(0,len(ctx.units),window):
        block=ctx.units[start:start+window]
        part=FileContext(ctx.root,ctx.route,ctx.config,block,ctx.db,ctx.provider,ctx.scope+f'/part-{start}')
        execute(part)
        current=read(part.folder/'categories.json')
        for card in current:
            card.pop('id')
        cards.extend(current)
        history.append(dict(part=start,units=len(block),classes=len(current)))
    # Place equivalent names adjacent and reconcile with bounded inputs. Log every edit.
    cards.sort(key=lambda c:c['name'])
    for n in range(2):
        size=32
        if n and len(cards)>size:
            # Offset boundaries so adjacent names separated by a block can meet.
            cards=cards[size//2:]+cards[:size//2]
        old_size=len(cards)
        merged=[]
        for i in range(0,old_size,size):
            group=cards[i:i+size]
            merged.extend(reduce_cards(ctx,group,f'merge_{n}_{i}') if len(group)>1 else group)
        cards=sorted(merged,key=lambda c:c['name'])
        if old_size<=size:
            break
    # Preserve separate senses when no semantic merge was justified.
    seen=set()
    for i,card in enumerate(cards):
        name=card['name'].strip()
        while name in seen:
            name+=f'（跨批重名待审{i+1}）'
        card['name']=name
        seen.add(name)
    ctx.save('native',dict(parts=history,method='分块生成后跨批归并，非单次全量',categories=cards))
    return ctx.publish(cards)


def run_one(ctx, module, window):
    result_path=ctx.folder/'result.json'
    if result_path.exists():
        previous=read(result_path)
        if previous['state']=='succeeded':
            return previous
    method=METHOD[ctx.route]
    if 'preset' in ctx.config:
        if ctx.config.get('blind_manual'):
            method += ' · 统一盲写手册'
        elif ctx.route=='C1' and ctx.prompt=='panorama':
            method += ' · 全景归纳与分批回填'
        elif ctx.config.get('parent'):
            method = '派生 · ' + POST[ctx.config['post']]
        elif ctx.route[0] in 'AB':
            method = ('等规模随机分组' if ctx.config.get('random_groups') else method) + ' · ' + POST[ctx.config['post']]
    elif ctx.route[0] in 'AB':
        if ctx.config.get('predicate_view') and ctx.axis == 'behavior':
            method += ' · 偏差谓词视图'
        method += ' · 本地代表句与对照词' if ctx.config.get('local_cards') else ' · GPT 命名'
    if len(ctx.units)>window and ctx.route[0] in 'CD' and 'preset' not in ctx.config and not (ctx.route=='C1' and ctx.prompt=='panorama'):
        method+='（分块归并版）'
    run=dict(route=ctx.route,axis=ctx.axis,module=module,method=method,state='running',error='',
             categories=[],memberships=[],calls=0,seconds=0)
    write(result_path,run)
    start=time.monotonic()
    try:
        if 'preset' in ctx.config:
            execute_study(ctx, window, _generate)
            run['research'] = ctx.research
            if ctx.metrics.get('windows', 1) > 1:
                run['method'] += '（分块归并版）'
        else:
            build(ctx,window)
        run.update(state='succeeded',categories=read(ctx.folder/'categories.json'),
                   memberships=read(ctx.folder/'memberships.json'))
    except Stopped as exc:
        run.update(state='cancelled' if str(exc)=='已取消' else 'partial',error=str(exc))
    except Exception as exc:  # isolate a failed method; do not discard successful siblings
        run.update(state='failed',error=f'{type(exc).__name__}: {exc}')
    rows=ctx.db.execute('SELECT stage,state,seconds,raw FROM calls WHERE route=? AND (stage LIKE ? OR stage LIKE ?)',
                        (ctx.route,ctx.scope+':%',ctx.scope+'/%'))
    ledger=[dict(stage=s,state=t,seconds=sec,usage=json.loads(raw).get('usage') if raw else None)
            for s,t,sec,raw in rows]
    ctx.save('usage',ledger)
    run.update(seconds=round(time.monotonic()-start,3),calls=len(ledger))
    if hasattr(ctx, 'research'):
        run['research'] = ctx.research
        usage = [row['usage'] for row in ledger if row['usage']]
        for field in ('input_tokens', 'output_tokens'):
            if len(usage) == len(ledger) and all(type(u.get(field)) is int for u in usage):
                ctx.metrics[field] = sum(u[field] for u in usage)
    write(result_path,run)
    return run


def process(folder, snapshot, config, provider=None, progress=None):
    folder.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(folder/'owner.db',timeout=0)) as lock:
        lock.execute('BEGIN EXCLUSIVE')
        manifest=dict(snapshot=digest(snapshot),config=config,code={f.name:digest(f.read_text('utf8'))
                      for f in Path(__file__).parent.glob('*.py') if not f.name.startswith('test_')})
        plan=folder/'manifest.json'
        if plan.exists() and read(plan)!=manifest:
            raise ValueError('输入、参数或代码已改变，请使用新组名')
        write(plan,manifest)
        write(folder/'snapshot.json',snapshot)
        runs=[]
        with closing(sqlite3.connect(folder/'calls.db')) as db:
            db.execute('CREATE TABLE IF NOT EXISTS calls(route TEXT,stage TEXT,hash TEXT,request TEXT,state TEXT,raw TEXT,seconds REAL,PRIMARY KEY(route,stage))')
            for i,(axis,module,units) in enumerate(scopes(snapshot,config['axis'])):
                for route in config['routes']:
                    settings = effective(config,route) if 'preset' in config else config
                    ctx=FileContext(folder,route,{**settings,'axis':axis},units,db,provider,f'{i}-{axis}')
                    if progress:
                        progress(len(runs), {'state': 'running'})
                    run=run_one(ctx,module,config['window'])
                    if run['state']=='succeeded':
                        run['quality'] = assess(run, snapshot)
                    if progress:
                        progress(len(runs), run)
                    runs.append(run)
                    print(axis,module,route,run['state'],len(run['categories']),run['calls'],run['error'],flush=True)
        return export(folder,snapshot,runs),runs


def main():
    parser=argparse.ArgumentParser(description='无预设类别：Excel/CSV → 候选分类手册。默认仅本地预览，正数预算需明确授权。')
    parser.add_argument('input',type=Path)
    parser.add_argument('--sheet',action='append',help='工作表名，可重复指定')
    parser.add_argument('--column',help='手动指定评语列标题')
    parser.add_argument('--module',choices=('Word','Excel','PPT'),help='缺失时的模块')
    parser.add_argument('--group',default=uuid4().hex)
    parser.add_argument('--axis',choices=('knowledge','behavior','both'),default='both')
    parser.add_argument('--routes',nargs='+',choices=ROUTES,default=['C1'])
    parser.add_argument('--allow-upload',action='store_true')
    parser.add_argument('--max-calls',type=int,default=0)
    parser.add_argument('--limit',type=int,help='仅将前N个候选问题用于建类，其余留在待审表')
    parser.add_argument('--window',type=int,default=48,help='生成路线单块最大问题数')
    parser.add_argument('--batch',type=int,default=15)
    parser.add_argument('--steps',type=int,default=24)
    parser.add_argument('--k',type=int,default=8)
    parser.add_argument('--seed',type=int,default=42)
    parser.add_argument('--features',choices=('word','char'),default='char')
    parser.add_argument('--prompt',choices=('basic','optimized','panorama'),default='optimized')
    parser.add_argument('--ablation',choices=('none','no_abstract','no_cluster','no_revision'),default='none')
    args=parser.parse_args()
    if not re.fullmatch('[A-Za-z0-9_-]{1,64}',args.group) or len(set(args.routes))!=len(args.routes):
        parser.error('非法实验组或重复路线')
    if min(args.window,args.batch,args.steps,args.k,args.limit if args.limit is not None else 1)<1 or args.max_calls<0:
        parser.error('预算或批量参数非法')
    if args.max_calls and not args.allow_upload:
        parser.error('真实文件外发须显式 --allow-upload，请先本地预览并核对脱敏')
    snapshot=load(args.input,sheets=args.sheet,column=args.column,module=args.module)
    if args.limit:
        n=0
        for u in snapshot['units']:
            if u['status']=='candidate':
                n+=1
                if n>args.limit:
                    u.update(status='review',reason='超出本次样本范围，未外发')
        skipped=max(0,n-args.limit)
        snapshot['counts']['review']+=skipped
        snapshot['counts']['candidates']-=skipped
        snapshot['warnings'].append(f'本次仅使用前{args.limit}个候选问题，不代表全量结果。')
    folder=ROOT/'prototype/data/induction/files'/args.group
    print(folder,snapshot['counts'],flush=True)
    config={k:v for k,v in vars(args).items() if k not in ('group','input','allow_upload','column','sheet','module')}
    config.update(lexical_features=args.features,model='offline',input_bytes=120000,output_tokens=12000)
    provider=None
    if args.max_calls and snapshot['counts']['candidates']:
        from lab_remote import get_key, send, MODEL
        key=get_key()
        if not key:
            parser.error('研究GPT未配置')
        config['model']=MODEL
        def provider(body):
            return send(body,key)
    path,runs=process(folder,snapshot,config,provider)
    print(path)
    return int(not runs or any(r['state']!='succeeded' for r in runs))


if __name__=='__main__':
    raise SystemExit(main())
