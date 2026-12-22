"""Compare partitions on identical evidence. Unassigned items never form a class."""
from collections import Counter, defaultdict
from standard import release
from .reference import UNKNOWN, reference_nodes
from .transfer import evaluate


def pct(x,n):
    return round(100*x/n,2) if n else None


def pairs(n):
    return n*(n-1)//2


def structural(labels, predicted):
    from sklearn.metrics import adjusted_mutual_info_score, adjusted_rand_score
    n = len(labels)
    refs = Counter(labels.values())
    guesses = {u:predicted[u] for u in labels if u in predicted}
    columns = Counter(guesses.values())
    cells = Counter((labels[u], c) for u,c in guesses.items())
    tp = sum(map(pairs,cells.values()))
    actual = sum(map(pairs,refs.values()))
    proposed = sum(map(pairs,columns.values()))
    bp = sum(k*k/columns[c] for (r,c),k in cells.items())
    br = sum(k*k/refs[r] for (r,c),k in cells.items())
    truth = list(labels.values())
    assigned = [f'c:{guesses[u]}' if u in guesses else f'u:{u}' for u in labels]
    together = sum(map(pairs,Counter(labels[u] for u in guesses).values()))
    return dict(n=n, assigned=len(guesses), coverage=pct(len(guesses),n),
                pair_precision=pct(tp,proposed), pair_recall=pct(tp,actual),
                pair_f1=pct(2*tp,actual+proposed), same_pairs=actual, different_pairs=pairs(n)-actual,
                separated=pct(pairs(len(guesses))-together-proposed+tp,pairs(n)-actual),
                b3_precision=pct(bp,n), b3_recall=pct(br,n),
                b3_f1=pct(2*bp*br/(bp+br) if bp+br else 0,n),
                ari=round(adjusted_rand_score(truth,assigned),4) if n>1 else None,
                ami=round(adjusted_mutual_info_score(truth,assigned),4) if n>1 else None)


def compare(cards, labels, nodes, units, questions, test):
    predicted = {u:c['id'] for c in cards for u in c['members']}
    known = {u:r for u,r in labels.items() if r in nodes}
    metrics = structural(known,predicted)
    # Each incidence is local to a pair of nodes; no arbitrary similarity cutoff.
    links = defaultdict(list)
    left, right = defaultdict(set), defaultdict(set)
    for u,r in labels.items():
        c = predicted.get(u)
        if r in nodes and c:
            left[r].add(c)
            right[c].add(r)
        links[r,c].append(u)
    edges = []
    for (r,c),ids in links.items():
        if r not in nodes:
            relation = '待核新增' if r == UNKNOWN else '参考未定'
        elif not c:
            relation = '部分漏分' if left[r] else '未发现'
        else:
            split, merged = len(left[r])>1, len(right[c])>1
            relation = (('1:1','N:1'), ('1:N','N:M'))[split][merged]
        edges.append(dict(reference=r, candidate=c, relation=relation, ids=ids, count=len(ids)))
    counts = Counter(known.values())
    metrics.update(supported=len(counts), touched=sum(bool(left[r]) for r in counts),
                   split=sum(len(left[r])>1 for r in counts), merged=sum(len(v)>1 for v in right.values()),
                   linked=len(right), categories=len(cards), outside=sum(v==UNKNOWN for v in labels.values()))
    unique = {}
    for u in units:
        unique.setdefault((u['module'],u['text']),u['id'])
    # Only report a de-duplicated partition when repetitions agree, not an arbitrary first vote.
    def signature(uid):
        return labels[uid], predicted.get(uid)
    consistent = all(signature(u['id']) == signature(unique[u['module'],u['text']]) for u in units)
    distinct = structural({uid:known[uid] for uid in unique.values() if uid in known},predicted) if consistent else None
    return dict(metrics=metrics, distinct=distinct, edges=edges,
                cards={c['id']:{k:c[k] for k in ('name','definition','include','exclude')} for c in cards},
                transfer=evaluate(cards,labels,questions,test) if questions else None)


def report(runs, axis, module, units, labels, *, latest, source, questions=(), test=None):
    spec = release()
    nodes = reference_nodes(axis,module)
    ids = {u['id'] for u in units}
    if not ids or set(labels)!=ids or any(v and v!=UNKNOWN and v not in nodes for v in labels.values()):
        raise ValueError('参考范围不符，请使用 v1.0 编号')
    results = []
    for run in runs:
        if run['axis']!=axis or run['module']!=module or run['state']!='succeeded':
            continue
        versions = run.get('revisions',[])
        edition = versions[-1] if latest and versions else run
        if {m['unit_id'] for m in edition['memberships']}!=ids:
            raise ValueError('各方法的候选范围不一致')
        result = compare(edition['categories'],labels,nodes,units,questions,test or {})
        result.update(route=run['route'], method=run['method'], version=edition.get('id','v1'),
                      run_id=run['run_id'],calls=run['calls'],seconds=run['seconds'])
        results.append(result)
    if not results:
        raise ValueError('当前范围没有成功的建类结果')
    return dict(version=spec['version'], fingerprint=spec['fingerprint'], source=source,
                axis=axis,module=module,nodes=nodes,results=results, total=len(ids),
                missing=sum(v is None for v in labels.values()), uncertain=sum(v=='' for v in labels.values()),
                boundaries=[{k:b[k] for k in ('title','rule')} for b in spec['boundaries']],
                migrations=[{k:m[k] for k in ('old_name','knowledge_id','decision','reason')} for m in spec['mappings']
                            if axis=='knowledge' and m['software']==module],
                evidence={u['id']:u['text'] for u in units})
