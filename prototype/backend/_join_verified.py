from _paired_run import base,root,ROUTES,read,write,s,manifest,uuid4,export,publish,digest
from shutil import copytree,copyfile


def assemble():
    pairs={}
    for p in base.glob('*/manifest.json'):
        spec=read(p)
        cfg=spec['config']
        if cfg.get('blind_manual') and spec['snapshot']==digest(s):
            route,=cfg['routes']
            ids=[cfg['reuse_id'],p.parent.name]
            if all((base/g/'候选分类手册.json').exists() and all(r['state']=='succeeded' for r in read(base/g/'候选分类手册.json')['runs']) for g in ids):
                assert route not in pairs,route
                pairs[route]=ids
    assert set(pairs)==set(ROUTES),pairs
    series=uuid4().hex
    gids=[uuid4().hex,uuid4().hex]
    locks={}
    for i,gid in enumerate(gids):
        folder=root/gid
        folder.mkdir()
        runs=[]
        parts=[]
        for j,route in enumerate(ROUTES):
            part=base/pairs[route][i]
            spec=read(part/'manifest.json');assert spec['snapshot']==digest(s)
            parts.append(part.name)
            copytree(part/route,folder/route)
            copyfile(part/'calls.db',folder/route/'calls.db')
            copyfile(part/'manifest.json',folder/route/'source-manifest.json')
            for a,r in enumerate(read(part/'候选分类手册.json')['runs']):
                assert r['route']==route and r['axis']==('knowledge','behavior')[a]
                key=(route,a)
                signature=sorted(tuple(sorted(c['members'])) for c in r['categories'])
                assert locks.setdefault(key,signature)==signature
                if i:
                    r['research']['parent'].update(group_id=gids[0],run_id=f'r{a*len(ROUTES)+j}')
                    path=folder/route/f"{a}-{r['axis']}"/'result.json'
                    original=read(path);original['research']=r['research'];write(path,original)
                runs.append(r)
        runs.sort(key=lambda r:r['axis']=='behavior')
        cfg=dict(spec['config'],routes=list(ROUTES))
        if i:cfg['reuse_id']=gids[0]
        spec.update(config=cfg,shards=parts,code={r:read(folder/r/'source-manifest.json')['code'] for r in ROUTES})
        write(folder/'manifest.json',spec);write(folder/'snapshot.json',s);export(folder,s,runs)
        publish('复验24 · 双轴九路线 · '+cfg['variant'],cfg,runs,series,gid)

if __name__=='__main__':assemble()
