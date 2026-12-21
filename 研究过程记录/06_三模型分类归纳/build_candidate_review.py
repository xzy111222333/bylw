from __future__ import annotations
import csv, html, json
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / '研究过程记录' / '06_三模型分类归纳' / 'v1_1' / 'taxonomy' / 'deliverables'
DATA = ROOT / '清洗后数据' / '02_非空评语_脱敏.csv'
OUT = BASE / '三模型候选分类对照审查_v1.html'
MODELS = ['GPT', 'Gemini', 'DeepSeek']

comments = {}
with DATA.open(encoding='utf-8-sig', newline='') as f:
    for row in csv.DictReader(f):
        comments[row['记录编号']] = row['规范评语'] or row['脱敏原文']

cards = []
for model in MODELS:
    doc = json.loads((BASE / f'{model}_独立分类体系.json').read_text(encoding='utf-8'))
    for key, items in doc['categories'].items():
        dim, module = key.split('_', 1)
        for item in items:
            card = dict(item)
            card['model'] = model
            card['dim'] = dim
            card['module'] = module
            card['uid'] = f"{model}|{dim}|{module}|{item['id']}"
            card['source_ids'] = list(dict.fromkeys(item.get('source_ids', [])))
            cards.append(card)

by_scope = defaultdict(list)
for c in cards:
    by_scope[(c['dim'], c['module'])].append(c)

for c in cards:
    matches = []
    a = set(c['source_ids'])
    for other in by_scope[(c['dim'], c['module'])]:
        if other['model'] == c['model']:
            continue
        b = set(other['source_ids'])
        common = sorted(a & b)
        if common:
            matches.append({
                'uid': other['uid'], 'model': other['model'], 'id': other['id'],
                'name': other['name'], 'definition': other['definition'],
                'shared': len(common), 'denom': max(1, min(len(a), len(b))),
                'ids': common[:6]
            })
    matches.sort(key=lambda m: (m['shared'] / m['denom'], m['shared'], m['model'] == 'GPT'), reverse=True)
    # Limit per other model, so reviewers see the strongest evidence-linked alternatives without a wall of links.
    c['matches'] = []
    for model in MODELS:
        if model == c['model']:
            continue
        c['matches'].extend([m for m in matches if m['model'] == model][:3])
    c['examples'] = []
    for rid in c['source_ids'][:4]:
        if rid in comments:
            c['examples'].append({'id': rid, 'text': comments[rid]})

payload = json.dumps(cards, ensure_ascii=False).replace('</', '<\\/')
page = r'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>三模型候选分类对照审查</title>
<style>
:root{--ink:#17344a;--muted:#587082;--teal:#08776b;--line:#d4e0e5;--bg:#f3f7f8}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.65 system-ui,"Microsoft YaHei",sans-serif}header{max-width:1180px;margin:20px auto 12px;padding:24px;background:white;border-radius:14px}.warning{background:#fff6e7;border-left:4px solid #d68b22;padding:10px 14px}.toolbar{position:sticky;top:0;background:#f3f7f8ee;backdrop-filter:blur(8px);z-index:2;padding:12px max(calc((100% - 1180px)/2),16px);display:flex;gap:8px;flex-wrap:wrap}.toolbar input,.toolbar select,textarea,button{font:inherit;padding:9px 11px;border:1px solid #a9bdc6;border-radius:8px;background:white;color:var(--ink)}.toolbar input{flex:1;min-width:220px}.wrap{max-width:1180px;margin:0 auto;padding:0 10px 40px}.card{background:white;border:1px solid var(--line);border-radius:12px;margin:12px 0;padding:18px 20px}.top{display:flex;gap:12px;align-items:center;flex-wrap:wrap}.tag{color:var(--teal);font-weight:700}.id{color:var(--muted);font-size:13px}.card h2{font-size:20px;margin:4px 0 8px}.section{margin-top:10px}.section b{color:#344f60}.matches{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:10px;margin-top:8px}.match{border:1px solid var(--line);border-radius:9px;padding:11px;background:#f8fbfc}.match strong{color:var(--teal)}details{margin-top:9px}summary{cursor:pointer;color:var(--teal)}.ev{border-top:1px solid var(--line);padding:8px 0}.review{display:grid;grid-template-columns:220px 1fr;gap:10px;margin-top:16px}.review textarea{min-height:62px;resize:vertical}.controls{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.status{min-width:190px}.actions{display:flex;gap:8px;flex-wrap:wrap}button{cursor:pointer;background:#e9f4f2;border-color:#a7d0c8}#count{font-weight:700;color:var(--teal)}.empty{color:var(--muted)}@media(max-width:650px){.review{grid-template-columns:1fr}}
</style><header><div class="tag">650条课程评语 · 三家模型独立结果</div><h1>候选分类对照审查</h1><p class="warning"><b>这页是审查工具，当前219项都还是候选。</b>系统只按“候选类别引用过同一条评语”来找可能相关项。两项引用重合，不代表它们应该合并；没显示匹配项，也不代表两项一定不同。最终判断要看定义、边界和下面的原评语。</p><p>每张卡片只要先做一个判断。这个类别可以保留、需要改名或改边界、应该和别项合并、应该拆开、缺乏依据，或者暂时说不清。若涉及合并，请在备注里写对方的模型和类别编号。你的记录保存在当前浏览器，可导出CSV，不会上传。</p><div class="actions"><button id="export">导出审查记录CSV</button><button id="clear">清除此浏览器的本页记录</button><span id="saved"></span></div><p class="empty">来源说明：三模型独立归纳的类别说明，加上脱敏评语原文。这里只整理已有结果，没有重新调用模型，也没有把模型结果当成正确答案。</p></header>
<div class="toolbar"><select id="dim"><option value="">知识点和错误表现</option><option value="knowledge">知识点（哪里错）</option><option value="behavior">错误表现（怎么错）</option></select><select id="module"><option value="">所有软件</option><option>Word</option><option>Excel</option><option>PPT</option><option>ALL</option></select><select id="model"><option value="">三家模型</option><option>GPT</option><option>Gemini</option><option>DeepSeek</option></select><input id="q" placeholder="搜类别名、定义或评语内容"><span id="count"></span></div><main class="wrap" id="list"></main>
<script>
const data = __DATA__;
const key='taxonomy-review-v1';
let decisions={};try{decisions=JSON.parse(localStorage.getItem(key)||'{}')}catch(e){decisions={}}
const list=document.querySelector('#list'),q=document.querySelector('#q'),dim=document.querySelector('#dim'),moduleSel=document.querySelector('#module'),modelSel=document.querySelector('#model');
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function save(){localStorage.setItem(key,JSON.stringify(decisions));document.querySelector('#saved').textContent='已保存 '+Object.keys(decisions).length+' 项'}
function render(){const term=q.value.trim().toLowerCase();const rows=data.filter(x=>(!dim.value||x.dim===dim.value)&&(!moduleSel.value||x.module===moduleSel.value)&&(!modelSel.value||x.model===modelSel.value)&&(!term||[x.name,x.definition,x.include,x.exclude,...x.examples.map(e=>e.text)].join(' ').toLowerCase().includes(term)));document.querySelector('#count').textContent=`显示 ${rows.length} / ${data.length} 项`;list.innerHTML=rows.map(x=>{const d=decisions[x.uid]||{};return `<article class="card" data-uid="${esc(x.uid)}"><div class="top"><span class="tag">${esc(x.model)} · ${x.dim==='knowledge'?'知识点（哪里错）':'错误表现（怎么错）'} · ${esc(x.module)}</span><span class="id">${esc(x.id)} · 支持评语 ${x.source_ids.length} 条</span></div><h2>${esc(x.name)}</h2><div class="section"><b>它想表达什么</b><br>${esc(x.definition)}</div><div class="section"><b>哪些情况放进来</b><br>${esc(x.include)}</div><div class="section"><b>哪些情况不放这里</b><br>${esc(x.exclude)}</div><details><summary>看可能相关的其他模型类别（按评语编号重合排序）</summary>${x.matches.length?`<div class="matches">${x.matches.map(m=>`<div class="match"><strong>${esc(m.model)} · ${esc(m.id)} · ${esc(m.name)}</strong><div>${esc(m.definition)}</div><small>共同引用 ${m.shared} 条评语：${m.ids.join('、')}</small></div>`).join('')}</div>`:'<p>没有通过相同评语编号找到对照项。请结合名称和定义自行判断。</p>'}</details><details><summary>看原始评语证据（最多展示4条）</summary>${x.examples.map(e=>`<div class="ev"><b>${esc(e.id)}</b><br>${esc(e.text)}</div>`).join('')||'<p>没有可显示的原文。</p>'}</details><div class="review"><select class="status"><option value="">请选择审查结果</option><option value="保留">保留，意思清楚且有依据</option><option value="修改">保留主题，改名字或边界</option><option value="合并">建议与其他项合并</option><option value="拆分">一个类别里混了几种不同问题</option><option value="删除">证据不足或不适合做类别</option><option value="待讨论">现在无法判断</option></select><textarea placeholder="写判断理由。合并或拆分类别时，请写对方编号。">${esc(d.note||'')}</textarea></div></article>`}).join('');for(const el of list.querySelectorAll('.card')){const uid=el.dataset.uid,s=el.querySelector('.status'),t=el.querySelector('textarea');s.value=decisions[uid]?.status||'';s.onchange=()=>{decisions[uid]={...(decisions[uid]||{}),status:s.value};save()};t.onchange=()=>{decisions[uid]={...(decisions[uid]||{}),note:t.value};save()}}}
for(const el of [q,dim,moduleSel,modelSel])el.addEventListener('input',render);
document.querySelector('#export').onclick=()=>{const rows=[['模型','维度','软件','类别编号','类别名称','来源评语编号','审查结果','判断理由']];for(const x of data){const d=decisions[x.uid]||{};rows.push([x.model,x.dim,x.module,x.id,x.name,x.source_ids.join(' '),d.status||'',d.note||''])}const csv='\ufeff'+rows.map(r=>r.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\r\n');const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));a.download='三模型候选分类人工审查记录.csv';a.click();URL.revokeObjectURL(a.href)};
document.querySelector('#clear').onclick=()=>{if(confirm('确认删除本浏览器保存的审查记录？')){decisions={};localStorage.removeItem(key);render();save()}};save();render();
</script></html>'''.replace('__DATA__', payload)
OUT.write_text(page, encoding='utf-8')
print(f'写入 {OUT}，候选类别 {len(cards)}，有来源证据 {sum(bool(c["source_ids"]) for c in cards)}')
