<script setup>
import { computed, onMounted, ref, shallowRef } from 'vue'
import InfoTip from '../InfoTip.vue'
import { downloadJson } from '../../utils/induction'
const props = defineProps({ api:Function, groupId:String, axis:String, module:String, stage:String })
const emit = defineEmits(['open'])
const data = shallowRef(null), manual = shallowRef(null), busy = ref(false), error = ref('')
const route = ref(''), relation = ref(''), search = ref(''), file = ref(null), unique = ref(false)
const url = `/induction/groups/${props.groupId}/alignment?` + new URLSearchParams({axis:props.axis,module:props.module,stage:props.stage})
const active = computed(() => data.value?.results?.find(r => r.route === route.value))
const filtered = computed(() => (active.value?.edges || []).filter(e => {
  if (relation.value && relation.value !== e.relation) return false
  const node = data.value.nodes[e.reference], card = active.value.cards[e.candidate]
  return [e.reference,node?.name,node?.domain,card?.name,card?.definition].join(' ').includes(search.value.trim())
}).sort((a,b) => b.count - a.count))
const pct = v => v == null ? '—' : v + '%'
const post = body => body ? {method:'POST', body:JSON.stringify(body)} : {}
async function execute(action) {
  busy.value = true
  error.value = ''
  try { await action() } catch (e) { error.value = e instanceof SyntaxError ? '请检查 JSON 格式' : e.message }
  finally { busy.value = false }
}
async function load(body) {
  const result = await props.api(url,post(body))
  data.value = result
  manual.value = body?.human ? body : null
  route.value = result.results?.[0]?.route || ''
  search.value = relation.value = ''
}
onMounted(() => execute(() => load()))
function importLabels(event) {
  const source = event.target.files[0]
  event.target.value = ''
  if (source) execute(async () => {
    const raw = JSON.parse(await source.text())
    await load(raw?.human ? {human:raw.human,holdout:raw.holdout} : {human:raw})
  })
}
async function save() {
  const blob = await props.api(url+'&format=xlsx',{...post(manual.value),responseType:'blob'})
  if (!blob.type.includes('spreadsheet')) throw new Error('当前参考不完整')
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = `v1.0对齐-${props.module}-${props.axis}.xlsx`
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href),1000)
}
function open(e) {
  emit('open',{groupId:props.groupId,runId:active.value.run_id,versionId:active.value.version,categoryId:e.candidate,unitId:e.ids[0]})
}
</script>
<template>
  <section class="card card-pad alignment" :aria-busy="busy">
    <div class="actions">
      <h3 class="card-title">参考对齐 <span v-if="data?.results" class="pill pill-blue">{{ data.source }}</span>
        <InfoTip label="评价口径">仅对 v1.0 已判定问题计结构分。触达按参考类有成员归入任一候选类计算，不等于正确发现。拆合只提示粒度差异。未归属在 B³ 中记零，ARI 和 AMI 中各自独立。模型代理不作为人工答案。</InfoTip>
      </h3>
      <button class="btn btn-sm" :disabled="busy" @click="execute(async () => downloadJson(await api(url+'&format=template'),'v1.0标注模板.json'))">标注模板</button>
      <input ref="file" hidden type="file" accept=".json" @change="importLabels" />
      <button class="btn btn-sm" :disabled="busy" @click="file.click()">导入人工参考</button>
      <InfoTip label="参考文件">按模板填写 category_id，未判定留空，范围外填 UNKNOWN。独立审核后将对应的 independent_human 设为 true。不评留出时可删除 holdout。</InfoTip>
      <button v-if="manual" class="btn btn-sm" :disabled="busy" @click="execute(() => load())">返回模型代理</button>
      <button v-if="data?.results" class="btn btn-sm" :disabled="busy" @click="execute(save)">导出对齐表</button>
    </div>
    <div v-if="error" class="alert-box alert-error" role="alert">{{ error }}</div>
    <div v-if="busy" role="status">正在处理参考数据…</div>
    <div v-if="data?.missing" class="actions">{{ data.missing }} 项缺少参考
      <button class="btn btn-primary btn-sm" :disabled="busy" @click="execute(() => load({generate:true}))">用模型标注脱敏问题</button>
    </div>
    <template v-if="active">
      <div class="actions num">共 {{ data.total }} 项 · 已知 {{ active.metrics.n }} · 范围外 {{ active.metrics.outside }} · 未判定 {{ data.uncertain }}
        <label><input type="checkbox" v-model="unique" /> 按模块和原文去重计分</label>
        <InfoTip label="去重规则">同文归属不一致时不报去重分。触达和拆合始终按全部证据显示。</InfoTip>
      </div>
      <div class="table-wrap"><table class="data-table num">
        <thead><tr><th>路线</th><th>候选类</th><th>参考触达</th><th>拆分 / 合并</th><th>应合保持</th><th>应分保持</th><th>成对 F1</th><th>B³ F1</th><th>ARI</th><th>AMI</th></tr></thead>
        <tbody><tr v-for="row in data.results" :key="row.route">
          <td><button :class="['btn','btn-sm',route === row.route && 'btn-primary']" @click="route=row.route; relation=''">{{ row.route }} · {{ row.version }}</button></td>
          <td>{{ row.metrics.categories }}</td><td>{{ row.metrics.touched }} / {{ row.metrics.supported }}</td><td>{{ row.metrics.split }} / {{ row.metrics.merged }}</td>
          <td v-for="k in ['pair_recall','separated','pair_f1','b3_f1','ari','ami']" :key="k">{{ ['ari','ami'].includes(k) ? (unique ? row.distinct : row.metrics)?.[k] ?? '—' : pct((unique ? row.distinct : row.metrics)?.[k]) }}</td>
        </tr></tbody>
      </table></div>
      <details v-if="active.transfer"><summary>留出应用 · {{ active.transfer.n }} 项</summary>
        <div class="table-wrap"><table class="data-table"><thead><tr><th>路线</th><th>Macro F1</th><th>Micro F1</th><th>未知召回</th><th>低频召回</th><th>非拒分</th></tr></thead>
          <tbody><tr v-for="row in data.results" :key="row.route"><td>{{ row.route }}</td><td v-for="k in ['macro_f1','micro_f1','unknown_recall','rare_recall','coverage']" :key="k">{{ pct(row.transfer[k]) }}</td></tr></tbody></table></div>
        <p v-for="e in active.transfer.errors" :key="e.id">{{ e.text }} · 参考 {{ e.expected }} / 预测 {{ e.predicted }}</p>
      </details>
      <div class="actions"><h3 class="card-title">{{ active.route }} · {{ active.method }}</h3>
        <select class="select select-sm" v-model="relation" aria-label="对齐关系"><option value="">全部关系</option><option v-for="k in new Set(active.edges.map(e=>e.relation))" :key="k">{{ k }}</option></select>
        <input class="input input-sm" v-model="search" aria-label="查找对齐类别" placeholder="搜索知识点或类别" />
      </div>
      <div class="table-wrap"><table class="data-table"><thead><tr><th>v1.0 参考</th><th>关系</th><th>候选类别</th><th>证据</th></tr></thead>
        <tbody><tr v-for="e in filtered" :key="JSON.stringify([e.reference,e.candidate])">
          <td>{{ data.nodes[e.reference]?.name || (e.reference==='UNKNOWN'?'范围外':'未判定') }}</td>
          <td>{{ e.relation }}</td><td><button v-if="e.candidate" class="link" @click="open(e)">{{ active.cards[e.candidate].name }}</button><span v-else>未分配</span></td>
          <td><details><summary>{{ e.count }} 项</summary>
            <template v-if="data.nodes[e.reference]"><p>{{ data.nodes[e.reference].domain }} · {{ data.nodes[e.reference].rule }}</p>
              <p v-if="data.nodes[e.reference].granularity">{{ data.nodes[e.reference].granularity }}</p>
              <p v-if="data.nodes[e.reference].optional_details?.length">细节：{{ data.nodes[e.reference].optional_details.join('、') }}</p></template>
            <p v-if="e.candidate">候选：{{ active.cards[e.candidate].definition }}</p>
            <p v-for="uid in e.ids" :key="uid">{{ uid }} · {{ data.evidence[uid] }}</p>
          </details></td>
        </tr></tbody></table></div>
      <span v-if="!filtered.length">没有匹配的对齐关系</span>
      <details><summary>参考边界 · {{ data.boundaries.length }} 组</summary><p v-for="b in data.boundaries" :key="b.title"><b>{{ b.title }}</b> · {{ b.rule }}</p></details>
      <details v-if="data.migrations.length"><summary>旧类去向 · {{ data.migrations.length }} 项</summary><p v-for="(m,i) in data.migrations" :key="i">{{ m.old_name }} → {{ data.nodes[m.knowledge_id]?.name || m.decision }} · {{ m.reason }}</p></details>
    </template>
  </section>
</template>
<style scoped>
.alignment { display:grid;grid-template-columns:minmax(0,1fr);gap:16px;font-size:13px;overflow-wrap:anywhere }
.actions { display:flex;align-items:center;flex-wrap:wrap;gap:8px }
.actions h3 { margin-right:auto }.actions :is(input,select) { width:auto;max-width:100% }
.table-wrap { overflow-x:auto }.data-table th {white-space:nowrap}.data-table td {vertical-align:top}
summary,.link {cursor:pointer;color:var(--primary);white-space:nowrap}.link {border:none;background:none;padding:0;text-align:left;white-space:normal;font:inherit}
p {max-width:58ch;white-space:normal;line-height:1.65;margin:6px 0}
</style>
