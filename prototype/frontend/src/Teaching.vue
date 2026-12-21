<script setup>
import { computed, onMounted, ref, shallowRef, triggerRef, watch } from 'vue'
import { ArrowUpRight, ChevronLeft, ChevronRight, Download, Search, ListFilter, ChartNoAxesColumn, Columns3 } from 'lucide-vue-next'
import EvidenceDesk from './EvidenceDesk.vue'

const props = defineProps({api: Function})
const archive = shallowRef(null), error = ref('')
const models = ['GPT','Gemini','DeepSeek']
const source = ref(models[0]), moduleName = ref(''), batch = ref('')
const labels = {active:'候选与已确认', pending:'待核验', confirmed:'已确认', excluded:'已排除'}
const state = ref('active'), metric = ref('students'), level = ref('group'), selected = ref('')
const search = ref(''), compare = ref(false), differing = ref(true), focus = ref(null)
const page = ref(1), chartPage = ref(1), limit = 6
const status = item => item.decision?.status || 'pending'
const value = item => status(item)==='confirmed' ? item.decision : item
const unique = (rows,key) => new Set(rows.map(row=>row[key])).size
const matches = text => text.toLowerCase().includes(search.value.trim().toLowerCase())
async function load(){
  error.value=''
  try {archive.value=await props.api('/teaching')} catch(e){error.value=e.message}
}
onMounted(load)
const moduleRows = computed(()=>archive.value.records.filter(r=>!moduleName.value || r.module===moduleName.value))
const batches = computed(()=>[...new Set(moduleRows.value.map(r=>r.assignment))])
const records = computed(()=>moduleRows.value.filter(r=>!batch.value || r.assignment===batch.value))
const observations = computed(()=>records.value.flatMap(r=>r.models[source.value].map(item=>({r,item}))))
const summary = computed(()=>{
  const counts = {confirmed:0,excluded:0,pending:0}
  for(const {item} of observations.value) counts[status(item)]++
  return counts
})
const visible = computed(()=>observations.value.filter(({item})=>state.value==='active' ? status(item)!=='excluded' : status(item)===state.value))
function category(item){return value(item)[level.value] || '未指定'}
const ranking = computed(()=>{
  const groups=new Map()
  for(const {r,item} of visible.value){
    const name=category(item)
    if(!groups.has(name)) groups.set(name,{name,students:new Set(),comments:new Set(),count:0})
    const row=groups.get(name)
    row.students.add(r.student);row.comments.add(r.id);row.count++
  }
  return Array.from(groups.values(),g=>({name:g.name,students:g.students.size,comments:g.comments.size,count:g.count})).sort((a,b)=>b[metric.value]-a[metric.value] || b.count-a.count)
})
const chartRows = computed(()=>ranking.value.slice((chartPage.value-1)*7,chartPage.value*7))
const evidence = computed(()=>visible.value.filter(({r,item})=>{
  if(selected.value && category(item)!==selected.value) return false
  const v=value(item)
  return !search.value || matches(`${r.id} ${item.evidence} ${v.group} ${v.knowledge} ${v.behavior}`)
}))
const comparison = computed(()=>records.value.map(r=>{
  const sizes=models.map(m=>r.models[m].length)
  return {r,sizes,gap:Math.max(...sizes)-Math.min(...sizes)}
}).filter(({r,gap})=>(!differing.value || gap>0) && matches(r.id+' '+r.text)).sort((a,b)=>b.gap-a.gap))
const list = computed(()=>compare.value ? comparison.value : evidence.value)
const rows = computed(()=>list.value.slice((page.value-1)*limit,page.value*limit))
const pages = computed(()=>Math.max(1,Math.ceil(list.value.length/limit)))
const chartPages = computed(()=>Math.max(1,Math.ceil(ranking.value.length/7)))
watch(moduleName,()=>batch.value='')
watch([moduleName,batch,source,state,level,metric],()=>{selected.value='';chartPage.value=1})
watch([compare,selected],()=>search.value='')
watch([moduleName,batch,source,state,level,selected,compare,differing,search],()=>page.value=1)
function saved({model,item_id,decision}){
  focus.value.r.models[model].find(i=>i.id===item_id).decision=decision
  triggerRef(archive)
  if(!ranking.value.some(g=>g.name===selected.value))selected.value=''
  chartPage.value=Math.min(chartPage.value,chartPages.value)
  page.value=Math.min(page.value,pages.value)
}
function exportRows(){
  const data=compare.value ? [['记录编号','课程模块','作业批次',...models,'最大条数差'],...list.value.map(({r,sizes,gap})=>[r.id,r.module,r.assignment,...sizes,gap])] :
    [['记录编号','课程模块','作业批次','来源','事项','操作组','知识点','表现','证据','核验状态','理由','来源版本'],...list.value.map(({r,item})=>{
      const v=value(item)
      return [r.id,r.module,r.assignment,source.value,item.id,v.group,v.knowledge,v.behavior,item.evidence,labels[status(item)],item.decision?.reason,archive.value.version]
    })]
  const cell=x=>'"'+String(x??'').replace(/^([\s]*[=+@-])/,"'$1").replaceAll('"','""')+'"'
  const csv=data.map(row=>row.map(cell).join(',')).join('\r\n')
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob(['\uFEFF',csv],{type:'text/csv;charset=utf-8'}))
  a.download=compare.value?'三路原始事项数量.csv':`${source.value}-${labels[state.value]}-教学核验.csv`
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
</script>
<template>
<div class="teaching">
  <div v-if="error" role="alert">{{error}} <button @click="load">重新加载</button></div>
  <p v-else-if="!archive" role="status">正在关联评语与三路模型的原文证据…</p>
  <template v-else>
    <div class="t-line tabs">
      <button :aria-pressed="!compare" @click="compare=false"><ChartNoAxesColumn/>问题分布</button>
      <button :aria-pressed="compare" @click="compare=true"><Columns3/>三模型对照</button>
      <button class="download" :disabled="!list.length" @click="exportRows"><Download :size="17"/>导出明细 · {{list.length}}</button>
    </div>
    <div class="t-line filters">
      <ListFilter :size="20"/>
      <select v-model="moduleName" aria-label="课程模块"><option value="">全部模块</option><option v-for="m in ['Word','Excel','PPT']" :key="m">{{m}}</option></select>
      <select v-model="batch" aria-label="作业批次"><option value="">全部作业批次</option><option v-for="b in batches" :key="b">{{b}}</option></select>
      <template v-if="!compare">
        <select v-model="source" aria-label="模型来源"><option v-for="m in models" :key="m" :value="m">{{m}} 提取</option></select>
        <select v-model="state" aria-label="核验筛选"><option v-for="(name,k) in labels" :value="k" :key="k">{{name}}</option></select>
      </template>
      <label v-else><input type="checkbox" v-model="differing"> 仅显示事项数不同的评语</label>
    </div>
    <div class="totals">
      <div><span>非空评语</span><strong>{{records.length}}</strong><small>{{unique(records,'assignment')}} 个作业批次</small></div>
      <div><span>涉及学生</span><strong>{{unique(records,'student')}}</strong><small>按匿名编号去重</small></div>
      <template v-if="!compare">
        <div><span>{{source}} 原始候选</span><strong>{{observations.length.toLocaleString()}}</strong><small>{{summary.pending}} 项待核验</small></div>
        <div><span>教师已确认</span><strong>{{summary.confirmed}}</strong><small>另有 {{summary.excluded}} 项已排除</small></div>
      </template>
      <div v-else v-for="m in models" :key="m"><span>{{m}}</span><strong>{{records.reduce((n,r)=>n+r.models[m].length,0).toLocaleString()}}</strong><small>原始候选事项</small></div>
    </div>
    <div class="panels" :class="{wide:compare}">
      <section v-if="!compare" class="sheet">
        <div class="t-line"><h2>高频问题</h2><select v-model="metric" aria-label="统计口径"><option value="students">去重人数</option><option value="comments">评语条数</option><option value="count">事项次数</option></select></div>
        <div class="t-line switch"><button v-for="(text,key) in {group:'操作组',knowledge:'知识点'}" :key="key" :aria-pressed="level===key" @click="level=key">{{text}}</button></div>
        <p class="hint">按{{source}}提取的名称汇总，未统一归类。点击条形查看证据。</p>
        <button v-for="g in chartRows" :key="g.name" class="bar" :aria-pressed="selected===g.name" @click="selected=selected===g.name?'':g.name">
          <span>{{g.name}}</span><b>{{g[metric]}}</b><i><i :style="{width:100*g[metric]/ranking[0][metric]+'%'}"></i></i>
        </button>
        <p v-if="!ranking.length" class="hint">该范围暂无{{labels[state]}}事项。</p>
        <div v-else class="t-line controls"><span>共 {{ranking.length}} 类</span><button aria-label="上一组" :disabled="chartPage===1" @click="chartPage--"><ChevronLeft/></button>{{chartPage}} / {{chartPages}}<button aria-label="下一组" :disabled="chartPage===chartPages" @click="chartPage++"><ChevronRight/></button></div>
      </section>
      <section class="sheet">
        <div class="t-line"><h2>{{compare?'同一评语 · 三路原始提取':'评语证据'}} <small>{{list.length}} {{compare?'条':'项'}}</small></h2><button v-if="selected&&!compare" class="reset" @click="selected=''">{{selected}} ×</button></div>
        <p v-if="compare" class="hint">按三路事项数的最大差值排序。数量不同提示拆分可能不同，并不代表准确性高低。点击数字逐条核对。</p>
        <label class="search"><Search :size="19"/><input v-model="search" type="search" :placeholder="compare?'查找评语编号或原文':'查找编号、知识点或证据'" aria-label="检索分析明细"></label>
        <template v-if="compare">
          <div class="cross colnames"><b>原始评语</b><b v-for="m in models" :key="m">{{m}}</b></div>
          <div v-for="{r,sizes} in rows" :key="r.id" class="cross">
            <div><b>{{r.id}} · {{r.assignment}}</b><span>{{r.text}}</span></div>
            <button v-for="(m,i) in models" :key="m" :aria-label="`${r.id} ${m} ${sizes[i]}项`" @click="focus={r,model:m}"><small>{{m}}</small>{{sizes[i]}}<ArrowUpRight :size="15"/></button>
          </div>
        </template>
        <template v-else>
          <button v-for="{r,item} in rows" :key="r.id+':'+item.id" class="finding" @click="focus={r,model:source,itemId:item.id}">
            <span><b>{{value(item).knowledge || value(item).group}}</b><small>{{r.id}} · {{r.module}}</small><em :class="status(item)">{{labels[status(item)]}}</em><ArrowUpRight :size="18"/></span>
            <span>{{item.evidence}}</span>
          </button>
        </template>
        <p v-if="!list.length" class="hint">没有符合条件的记录，请更换核验状态或搜索内容。</p>
        <div v-else class="t-line controls"><span>第 {{page}} / {{pages}} 页</span><button :disabled="page===1" @click="page--">上一页</button><button :disabled="page===pages" @click="page++">下一页</button></div>
      </section>
    </div>
    <p class="hint">来源：{{archive.version}} · 离线抽取。各模型分别统计，核验只影响所选来源，不进入独立参考集。候选数不等于实际错误数。</p>
    <EvidenceDesk v-if="focus" :key="focus.r.id" :record="focus.r" :model="focus.model" :item-id="focus.itemId||''" :api="api" @close="focus=null" @saved="saved"/>
  </template>
</div>
</template>
<style scoped>
.teaching{font-size:16px;color:#183938;line-height:1.5;font-variant-numeric:tabular-nums}
.t-line,.teaching button,.finding span:first-child,.search{display:flex;align-items:center;gap:10px}.t-line{flex-wrap:wrap}
.teaching button{background:transparent;color:inherit;border:none;justify-content:center;min-height:38px;border-radius:8px;padding:6px 12px;transition:background .16s}
.teaching button:disabled{opacity:.43;cursor:default}.teaching button:hover:not(:disabled){background:#e2f2ed}.teaching :focus-visible{outline:3px solid #30857e;outline-offset:2px}
.tabs{border-bottom:1px solid #d1dfdb;padding-bottom:10px}.tabs button{font-weight:600;font-size:17px}.tabs button[aria-pressed=true]{background:#175b55;color:white}.tabs button[aria-pressed=true]:hover{background:#104843}.tabs .download{margin-left:auto;background:white;border:1px solid #cbded8;font-size:15px}
.filters{margin:16px 0}.teaching select,.search{background:white;border:1px solid #ceddd8;border-radius:8px;min-height:42px;color:#203f3e;font-size:15px;padding:6px 10px;max-width:100%}.filters select{max-width:min(100%,320px)}.filters label{display:flex;align-items:center}.filters input{width:18px;height:18px;accent-color:#14645d}
.totals{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;background:#143f3e;color:#fff;border-radius:16px;padding:20px 0;gap:0;margin-bottom:18px}.totals div{display:grid;gap:2px;padding:0 clamp(16px,2vw,36px)}.totals div+div{border-left:1px solid #ffffff36}.totals strong{font-size:clamp(28px,2.4vw,40px);line-height:1.25}.totals small{color:#c0dcd5}.totals div:last-child strong{color:#9be2c6}
.panels{display:grid;grid-template-columns:minmax(0,4fr) minmax(0,6fr);gap:18px;align-items:start}.panels.wide{grid-template-columns:minmax(0,1fr)}.sheet{background:white;border:1px solid #dbe6e2;border-radius:16px;padding:clamp(15px,1.6vw,28px);box-shadow:0 3px 9px #18383605;min-width:0}.sheet h2{font-size:21px;line-height:1.5;margin:0 auto 0 0}.hint,.teaching small,.controls{color:#526964;font-size:14px;font-weight:400}.hint{margin:12px 0;line-height:1.65}.switch{margin-top:15px;background:#eff4f2;border-radius:9px;padding:4px}.switch button{flex:1;font-size:15px}.switch button[aria-pressed=true]{background:white;color:#0d6056;box-shadow:0 1px 4px #19463f20;font-weight:600}
.sheet .bar{display:grid;grid-template-columns:1fr auto;width:100%;text-align:left;padding:9px;gap:6px}.bar span,.reset{overflow-wrap:anywhere}.bar>i{grid-column:1/-1;background:#eef4f2}.bar i{display:block;height:9px;border-radius:8px}.bar i i{background:#339082}.bar[aria-pressed=true],.sheet .reset{background:#e0f3ec;color:#0f5b50}.bar[aria-pressed=true] i i{background:#104c47}.sheet .reset{font-size:14px;max-width:100%}
.search{margin:14px 0 6px;color:#55736c}.search input{border:0;background:transparent;min-width:0;flex:1;color:inherit;font-size:16px;padding:2px}.sheet .finding{width:100%;text-align:left;display:grid;grid-template-columns:minmax(0,1fr);gap:5px;border-radius:0;border-bottom:1px solid #e6eeea;padding:12px 4px}.finding b{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.finding small{white-space:nowrap}.finding em{margin-left:auto;font-size:13px;font-style:normal;padding:2px 8px;border-radius:5px;background:#fff4da;color:#875613;white-space:nowrap}.finding em.confirmed{color:#105c50;background:#dcf4ea}.finding em.excluded{background:#eee;color:#465655}.finding span:last-child,.cross div span{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:anywhere;color:#435957}.controls{margin-top:16px}.controls span{margin-right:auto}.controls button,.cross button{border:1px solid #d5e2de;color:#13594f}.controls button{padding:5px 8px}.controls svg{width:18px}
.cross{display:grid;grid-template-columns:minmax(0,1fr) repeat(3,105px);align-items:center;text-align:center;gap:12px;border-bottom:1px solid #dce7e3;padding:15px 0}.cross>:first-child{text-align:left}.cross button{font-weight:600;background:#f3f9f6}.cross small{display:none}.colnames{font-size:15px;color:#536864}
@media(max-width:1120px){.panels{grid-template-columns:minmax(0,1fr)}.totals{grid-auto-flow:row;grid-template-columns:repeat(2,1fr);row-gap:18px}.filters select{flex:1 1 150px}.cross{grid-template-columns:minmax(0,1fr) repeat(3,85px)}}
@media(max-width:650px){.tabs{gap:5px}.tabs button{font-size:15px;padding:6px}.tabs .download{margin:5px 0 0}.cross{grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}.cross div{grid-column:1/-1}.colnames,.cross svg,.filters>svg{display:none}.cross button{flex-direction:column;padding:5px;gap:2px}.cross small{display:block;font-size:12px}.finding span:first-child{flex-wrap:wrap;gap:6px}.totals div{padding:0 12px}.totals{font-size:14px}.totals small{font-size:12px}.sheet{padding:14px}.filters select{max-width:100%}.sheet .controls{gap:5px}}
</style>
