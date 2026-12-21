import csv,re,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent/'04_全量分类开发'
# 只用定义源中的检索词重建未覆盖索引，不把未命中解释成分类遗漏。
def main():
    terms={m:[] for m in ['Word','Excel','PPT']}
    for line in (HERE/'17_知识点定义源.tsv').read_text(encoding='utf-8-sig').splitlines():
        if not line.strip(): continue
        parts=line.split('|'); mod=parts[0]; terms[mod].extend(parts[5:])
    compiled={m:[] for m in terms}
    for m,ts in terms.items():
        for t in ts:
            try: compiled[m].append((t,re.compile(t,re.I)))
            except re.error: pass
    rows=[]
    with (ROOT/'15_全量650条逐段阅读索引.csv').open(encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            text=r['原文片段']; hits=[t for t,p in compiled[r['课程模块']] if p.search(text)]
            if not hits:
                rows.append({'记录编号':r['记录编号'],'片段编号':r['片段编号'],'课程模块':r['课程模块'],'开始码点':r['开始码点'],'结束码点':r['结束码点'],'原文片段':text,'疑似问题线索':r['疑似问题线索']=='True','用途':'阅读核对，不代表独立问题或正式标签'})
    import datetime
    now=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat()
    out={'generated_at':now,'fragments':rows,'boundary':'仅按当前定义源检索词重建未覆盖片段，不是分类遗漏或错误率；文件名、标点、扣分说明和无证据文字也可能未覆盖。'}
    (HERE/'23_检索未覆盖片段.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'fragments':len(rows),'suspicious':sum(x['疑似问题线索'] for x in rows)},ensure_ascii=False))
if __name__=='__main__': main()
