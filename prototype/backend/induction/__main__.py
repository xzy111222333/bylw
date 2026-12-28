"""Run with python -m induction from prototype/backend. No Web changes required."""
import argparse
import re
import uuid
from pathlib import Path
from .corpus import prepare, select, synthetic, MODULES, ROOT, digest
from .runtime import execute, write, read, AXES, ROUTES, configure_cache

BASE = ROOT/'prototype/data/induction'


def main():
    parser = argparse.ArgumentParser(description='从未标注问题发现候选分类体系；默认合成输入、禁外发')
    parser.add_argument('--prepare',action='store_true',help='本地导出开发候选及逐字来源，不运行模型')
    parser.add_argument('--snapshot',type=Path)
    parser.add_argument('--candidates',action='store_true')
    parser.add_argument('--group',default=uuid.uuid4().hex)
    parser.add_argument('--routes',nargs='+',choices=ROUTES,default=list(ROUTES))
    parser.add_argument('--axis',choices=AXES,default='knowledge')
    parser.add_argument('--module',choices=(*MODULES,'all'),default='Word')
    parser.add_argument('--seed',type=int,default=42)
    parser.add_argument('--k',type=int,default=4)
    parser.add_argument('--batch',type=int,default=6)
    parser.add_argument('--steps',type=int,default=12)
    parser.add_argument('--prompt',choices=('basic','optimized'),default='optimized')
    parser.add_argument('--features',choices=('char','word'),default='char')
    parser.add_argument('--ablation',choices=('none','no_abstract','no_cluster','no_revision'),default='none')
    parser.add_argument('--max-calls',type=int,default=0,help='整组付费请求上限；0不外发')
    parser.add_argument('--allow-snapshot-upload',action='store_true',help='仅用于另获许可的快照')
    parser.add_argument('--input-bytes',type=int,default=120000)
    parser.add_argument('--output-tokens',type=int,default=8192)
    args=parser.parse_args()
    if args.prepare:
        data=prepare()
        BASE.mkdir(parents=True,exist_ok=True)
        path=BASE/f'snapshot-{digest(data)[:16]}.json'
        if not path.exists():
            write(path,data)
        print(path,data['counts'])
        return 0
    if not re.fullmatch('[a-zA-Z0-9_-]{1,64}',args.group) or len(set(args.routes))!=len(args.routes):
        parser.error('非法实验组名或重复路线')
    if min(args.k,args.batch,args.steps,args.input_bytes,args.output_tokens)<1 or args.max_calls<0:
        parser.error('配置范围不合法')
    if args.snapshot and args.max_calls and not args.allow_snapshot_upload:
        parser.error('未明确授权快照外发')
    if args.snapshot:
        snapshot=read(args.snapshot)
        units=select(snapshot,args.module,args.candidates)
    else:
        if args.module not in ('Word','all') or args.candidates:
            parser.error('内置样例仅提供 Word，不接受 --candidates')
        units=synthetic()
    config={k:v for k,v in vars(args).items() if k not in ('group','snapshot','prepare','allow_snapshot_upload')}
    config['source']=digest(snapshot) if args.snapshot else 'synthetic'
    config['lexical_features']=args.features
    provider=None
    config['model']='offline'
    if args.max_calls:
        from lab_remote import get_key, send, MODEL
        key=get_key()
        if not key:
            parser.error('未配置研究GPT，不发请求')
        config['model']=MODEL
        def provider(body):
            return send(body,key)
    root=BASE/'groups'/args.group
    configure_cache(root.parent/'response-cache.db')
    print(root,len(units),config['model'],flush=True)
    result=execute(root,config,units,provider)
    return int(any(r['state']!='succeeded' for r in result.values()))


if __name__=='__main__':
    raise SystemExit(main())
