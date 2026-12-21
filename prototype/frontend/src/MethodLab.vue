<script setup>
import { computed, nextTick, onMounted, ref, shallowRef, watch } from 'vue'
import { Clock3, Download, History, LoaderCircle, Play, Search, ShieldCheck, X } from 'lucide-vue-next'

const props = defineProps({ api: { type: Function, required: true } })
const modes = { single: '单问题', full: '完整评语', local: '本地脱敏评语' }
const catalog = shallowRef(null)
const history = shallowRef([])
const mode = ref('full')
const query = ref('')
const ids = ref([])
const methods = ref([])
const consent = ref(false)
const pending = ref('')
const error = ref('')
const run = shallowRef(null)
const row = shallowRef(null)
const resultsPanel = ref(null)
const local = computed(() => mode.value === 'local')
const rows = computed(() => local.value ? catalog.value.records : catalog.value.examples[mode.value])
const filtered = computed(() => {
  const key = query.value.trim().toLowerCase()
  return key ? rows.value.filter(r => `${r.id} ${r.module} ${r.text}`.toLowerCase().includes(key)) : rows.value
})
const families = computed(() => {
  const groups = new Map()
  for (const method of catalog.value.methods) {
    if (!groups.has(method.family)) groups.set(method.family, [])
    groups.get(method.family).push(method)
  }
  return groups
})
const selectedRemote = computed(() => catalog.value.methods.filter(m => m.remote && methods.value.includes(m.id)))
const remoteBlocked = computed(() => local.value || !catalog.value.remote_ready)
const canRun = computed(() => !pending.value && ids.value.length && methods.value.length &&
  (!selectedRemote.value.length || (!remoteBlocked.value && consent.value)))
const methodName = id => catalog.value.methods.find(m => m.id === id)?.name || id
const dateLabel = value => new Date(value).toLocaleString('zh-CN', { hour12: false })
const pretty = data => JSON.stringify(data, null, 2)

watch([mode, ids, methods], () => { consent.value = false }, { flush: 'sync' })

function selectMode(next) {
  mode.value = next
  query.value = ''
  ids.value = local.value ? [] : rows.value.slice(0, 1).map(r => r.id)
  if (local.value) methods.value = methods.value.filter(id => !selectedRemote.value.some(m => m.id === id))
}

async function load() {
  pending.value = '正在读取样本和方法…'
  error.value = ''
  try {
    const data = await props.api('/lab')
    catalog.value = data
    history.value = data.history
    methods.value = data.methods.filter(m => !m.remote && !['nearest', 'prototype', 'setfit'].includes(m.id)).slice(0, 2).map(m => m.id)
    selectMode('full')
  } catch (e) {
    error.value = e.message
  } finally {
    pending.value = ''
  }
}
onMounted(load)

async function displayRun(id) {
  if (pending.value || (!id && !canRun.value)) return
  error.value = ''
  pending.value = id ? '正在读取实验档案…' : `正在运行 ${methods.value.length} 种方法，请勿重复提交或刷新页面…`
  const approved = !id && selectedRemote.value.length > 0 && consent.value
  consent.value = false
  try {
    const data = id ? await props.api(`/lab/runs/${encodeURIComponent(id)}`) : await props.api('/lab/runs', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ task: local.value ? 'full' : mode.value, source: local.value ? 'local' : 'synthetic', methods: methods.value, ids: ids.value, consent: approved })
    })
    if (!id) {
      const { id: key, created_at, task, methods: used, inputs } = data
      history.value = [{ id: key, created_at, task, methods: used, count: inputs.length }, ...history.value]
    }
    run.value = data
    row.value = data.inputs[0]
    await nextTick()
    resultsPanel.value?.focus({ preventScroll: true })
    resultsPanel.value?.scrollIntoView({ block: 'start' })
  } catch (e) {
    error.value = e.message
  } finally {
    pending.value = ''
  }
}

function download() {
  const url = URL.createObjectURL(new Blob([pretty(run.value)], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `lab-${run.value.id}.json`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

const categories = computed(() => new Map(run.value.spec.categories.map(c => [c.id, c])))
const behaviors = computed(() => new Map(run.value.spec.behaviors.map(b => [b.id, b.name])))
// Offsets are Python code points, not UTF-16 units. Merge overlapping highlights without duplicating text.
function highlights(chars, items) {
  const spans = []
  let cursor = 0
  for (const { start, end } of [...items].sort((a, b) => a.start - b.start)) {
    if (end <= cursor || start < 0 || end > chars.length || start >= end) continue
    if (start > cursor) spans.push({ text: chars.slice(cursor, start).join('') })
    spans.push({ text: chars.slice(Math.max(start, cursor), end).join(''), marked: true })
    cursor = end
  }
  if (cursor < chars.length) spans.push({ text: chars.slice(cursor).join('') })
  return spans
}
const comparisons = computed(() => {
  const chars = Array.from(row.value.text)
  return run.value.results.map(result => {
    const output = result.outputs?.find(o => o.id === row.value.id)
    return { result, output, spans: output && highlights(chars, output.items) }
  })
})
function showJson(event, data) {
  const details = event.currentTarget
  details.querySelector('pre').textContent = details.open ? pretty(data) : ''
}
</script>

<template>
  <div id="method-lab">
    <template v-if="catalog">
      <div class="lab-bar">
        <span>开发实验 · 不评分　{{ catalog.version }} · {{ catalog.categories.length }} 个知识点 / {{ catalog.behaviors.length }} 类表现</span>
        <label class="archive"><History :size="18" />
          <select id="lab-history" aria-label="打开历史实验" :disabled="!!pending || !history.length" @change="displayRun($event.target.value); $event.target.value = ''">
            <option disabled selected value="">实验历史（{{ history.length }}）</option>
            <option v-for="h in history" :key="h.id" :value="h.id">{{ dateLabel(h.created_at) }} · {{ modes[h.task] }} {{ h.count }} 条 · {{ h.methods.map(methodName).join('、') }} · {{ h.id }}</option>
          </select>
        </label>
      </div>
      <fieldset :disabled="!!pending" aria-label="实验配置">
        <div class="setup">
          <section class="panel">
            <div class="lab-bar"><h2>选择输入</h2><strong>已选 {{ ids.length }} / 5 条</strong></div>
            <div class="switches">
              <button v-for="(label, key) in modes" :key="key" :data-mode="key" :aria-pressed="mode === key" @click="mode !== key && selectMode(key)">{{ label }}</button>
            </div>
            <p>{{ local ? '完整评语仅供本地开发，不外发。' : '预置合成样例 · ' + (mode === 'single' ? '每条已拆为一个问题。' : '从完整原文中提取问题和扣分。') }}</p>
            <div class="search-line"><Search :size="18" /><input v-model="query" type="search" aria-label="搜索样本" placeholder="搜索编号、模块或原文"><span>{{ filtered.length }} 条</span></div>
            <div :key="mode + query" class="samples">
              <label v-for="r in filtered" :key="r.id" class="sample" :class="{ checked: ids.includes(r.id) }">
                <input v-model="ids" name="lab-row" type="checkbox" :value="r.id" :disabled="ids.length >= 5 && !ids.includes(r.id)">
                <span><small>{{ r.module }} · {{ r.id }}</small>{{ r.text }}</span>
              </label>
              <p v-if="!filtered.length">没有匹配的样本，请换个关键词。</p>
            </div>
            <div class="chips">
              <button v-for="id in ids" :key="id" :aria-label="`移除 ${id}`" @click="ids = ids.filter(item => item !== id)">{{ id }} <X :size="15" /></button>
              <span v-if="!ids.length">请至少选择一条输入</span>
            </div>
          </section>
          <section class="panel">
            <div class="lab-bar"><h2>选择方法</h2><strong>已选 {{ methods.length }} 种</strong></div>
            <div v-for="[family, choices] in families" :key="family" class="family">
              <h3>{{ family }}</h3>
              <div class="options">
                <label v-for="m in choices" :key="m.id" :class="{ checked: methods.includes(m.id) }">
                  <input v-model="methods" type="checkbox" name="lab-method" :value="m.id" :disabled="m.remote && remoteBlocked">
                  {{ m.name }}<small v-if="m.remote">付费</small>
                </label>
              </div>
            </div>
            <p v-if="remoteBlocked">{{ local ? '使用本地评语时，外部方法已禁用。' : '外部服务尚未就绪，仅可运行本地方法。' }}</p>
          </section>
        </div>
        <div class="launch">
          <label v-if="selectedRemote.length" class="consent">
            <input id="lab-consent" v-model="consent" type="checkbox">
            <span>我同意将所选合成输入与课程定义发送给外部服务并承担费用。<br>{{ selectedRemote.length }} 种外部方法 × {{ ids.length }} 条输入，实际费用未知，以服务商账单为准。</span>
          </label>
          <span v-else><ShieldCheck :size="20" /> 仅在本地分析，不调用付费接口</span>
          <button id="lab-run" :disabled="!canRun" @click="displayRun()"><Play :size="18" />运行实验</button>
        </div>
      </fieldset>
    </template>
    <p v-if="pending" role="status"><LoaderCircle class="spinner" :size="19" />{{ pending }}</p>
    <div v-if="error" role="alert">{{ error }} <button v-if="!catalog" @click="load">重新读取</button></div>

    <section v-if="run" id="lab-results" :key="run.id" ref="resultsPanel" class="panel" tabindex="-1" aria-label="实验结果">
      <div class="lab-bar">
        <div><h2>逐条对照 · {{ modes[run.task] }}</h2>
          <p>{{ run.source === 'local' ? '本地脱敏数据' : '合成样例' }} · {{ run.spec.version }} · {{ dateLabel(run.created_at) }} · {{ run.id }}</p>
        </div>
        <button id="lab-export" @click="download"><Download :size="18" />导出 JSON</button>
      </div>
      <div class="switches">
        <button v-for="r in run.inputs" :key="r.id" :data-input="r.id" :aria-pressed="row.id === r.id" @click="row = r">{{ r.module }} · {{ r.id }}</button>
      </div>
      <div class="original"><strong>原文</strong><div>{{ row.text }}</div></div>
      <p>高亮为原文证据。方法耗时不含共用环境启动时间，整批墙钟耗时 {{ run.wall_ms }} ms；同组扣分只列一次。监督方法使用合成训练标签。</p>
      <div class="comparisons">
        <article v-for="{ result, output, spans } in comparisons" :key="result.method" :data-method="result.method">
          <div class="lab-bar"><h3>{{ methodName(result.method) }}</h3><span><Clock3 :size="16" />{{ result.ms == null ? '耗时未知' : `${result.ms} ms` }}</span></div>
          <div v-if="result.status === 'error'" role="alert">本批存在失败：{{ result.error }}</div>
          <p v-if="!output">此样本没有返回结果。</p>
          <template v-else>
            <div class="excerpt"><template v-for="(span, index) in spans" :key="index"><mark v-if="span.marked">{{ span.text }}</mark><template v-else>{{ span.text }}</template></template></div>
            <p v-if="!output.items.length">未提取到问题</p>
            <div v-for="(item, index) in output.items" :key="index" class="finding">
              <b>{{ index + 1 }}. {{ item.evidence }}</b>
              <small>原文位置 [{{ item.start }}, {{ item.end }})</small>
              <dl>
                <dt>知识点</dt><dd>{{ item.knowledge_id || '弃权' }} {{ categories.get(item.knowledge_id)?.name }}</dd>
                <dt>表现</dt><dd>{{ item.manifestation_id || '弃权' }} {{ behaviors.get(item.manifestation_id) }}</dd>
                <template v-if="item.candidates?.length">
                  <dt>候选</dt><dd>{{ item.candidates.join(' · ') }}<span v-if="item.top_probability!=null">（首选概率 {{item.top_probability.toFixed(3)}}，未校准）</span></dd>
                </template>
                <template v-if="!item.manifestation_id && item.top_behavior"><dt>表现候选</dt><dd>{{item.top_behavior}} {{behaviors.get(item.top_behavior)}}</dd></template>
                <dt>扣分组</dt><dd>{{ item.deduction_group_id ?? '未关联' }}</dd>
              </dl>
              <details v-if="categories.get(item.knowledge_id)"><summary>知识点定义</summary>{{ categories.get(item.knowledge_id).definition }}</details>
            </div>
            <div v-if="output.groups.length" class="deductions">
              <div v-for="group in output.groups" :key="group.id"><b>{{ group.id }} · {{ group.amount == null ? '分值未知' : `${group.amount} 分` }}</b>　{{ group.evidence }}</div>
            </div>
          </template>
          <details class="lab-raw" @toggle="showJson($event, result)"><summary>原始输出与规范化结果（整批）</summary><pre></pre></details>
        </article>
      </div>
      <details @toggle="showJson($event, run)"><summary>查看完整实验档案</summary><pre></pre></details>
    </section>
  </div>
</template>

<style scoped>
#method-lab {
  --deep: #105951;
  --tint: #e7f5f1;
  --edge: #d6e4e0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  color: var(--ink);
  font-size: 16px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
fieldset, h2, h3, p, dl, dd { margin: 0; padding: 0; border: 0; min-width: 0 }
h2 { font-size: 21px }
h3 { font-size: 17px }
p, small, dt, .lab-bar, .chips, .search-line { color: #506966; font-size: 15px }
.lab-bar h2, .lab-bar h3 { color: var(--ink) }
strong, summary, .family h3 { color: var(--deep) }
button, select, .search-line, .options label { border: 1px solid #bdcfca; border-radius: 9px; color: var(--deep); background: white; min-height: 42px; padding: 7px 12px; max-width: 100% }
button, select, label, summary, input[type=checkbox] { cursor: pointer }
button, label, .search-line, .launch > span, article .lab-bar span, [role=status] { display: flex; align-items: center; gap: 8px }
svg, input[type=checkbox] { flex: none }
input[type=checkbox] { margin: 0; accent-color: var(--deep); width: 18px; height: 18px }
button:hover:enabled, .sample:hover, .options label:hover { background: #f1f8f6; border-color: var(--teal) }
button:disabled, label:has(input:disabled), select:disabled { opacity: .65; cursor: not-allowed }
button:focus-visible, summary:focus-visible, select:focus-visible, input[type=checkbox]:focus-visible, .search-line:focus-within { outline: 3px solid #318b83; outline-offset: 2px }
.lab-bar, .launch, .options, .chips, .switches { display: flex; align-items: center; flex-wrap: wrap; gap: 9px }
.lab-bar, .launch { justify-content: space-between }
.archive { max-width: 100%; min-width: 0 }
.archive select { width: 310px; min-width: 0; text-overflow: ellipsis }
.setup, .comparisons { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px }
.panel, article { min-width: 0; padding: clamp(14px, 1.6vw, 24px); background: white; border: 1px solid var(--edge); border-radius: 15px }
.panel { box-shadow: var(--shadow); display: flex; flex-direction: column; gap: 14px }
button[aria-pressed=true], #lab-run { color: white; background: var(--deep); border-color: var(--deep) }
button[aria-pressed=true]:hover:enabled, #lab-run:hover:enabled { background: #0c443f }
.search-line input { border: none; background: transparent; padding: 0; min-width: 0; flex: 1; outline: none }
.samples { overflow: auto; max-height: 355px; border-block: 1px solid var(--edge); scrollbar-gutter: stable }
.sample { padding: 11px 8px; align-items: start; gap: 12px; white-space: pre-wrap }
.sample + .sample { border-top: 1px solid var(--edge) }
.sample small, .finding small { display: block; font-size: 14px }
.sample input, .consent input { margin-top: 3px }
.chips button { font-size: 14px; min-height: 34px; padding: 3px 8px }
.family h3 { font-size: 15px; margin-bottom: 5px }
.options label { color: var(--ink); padding: 6px 10px }
.options small { color: #915011; font-size: 14px }
.sample.checked, .options label.checked { background: var(--tint); border-color: #64a99e }
.launch { padding: 16px 20px; background: #dceee9; border-radius: 12px; margin-top: 14px; color: var(--deep) }
#lab-run { padding: 10px 24px; font-weight: bold }
.consent { align-items: flex-start; color: #704210 }
[role=alert], .deductions { padding: 10px 14px; background: #fff3df; color: #76420c; border-radius: 8px }
[role=alert] { background: #fef0ee; color: #9b342c; white-space: pre-wrap }
.spinner { animation: spin 1s linear infinite }
@keyframes spin { to { transform: rotate(360deg) } }
#lab-results { scroll-margin-top: 68px }
.original, .excerpt { font-size: 18px; white-space: pre-wrap; line-height: 1.85 }
.original { min-height:0; position:static; background: #f0f7f5; border-left: 4px solid var(--teal); padding: 10px 16px }
.original strong { font-size: 15px }
.comparisons { align-items: start; grid-template-columns: repeat(auto-fit, minmax(min(100%, 345px), 1fr)) }
article { display: grid; gap: 12px; grid-template-columns: minmax(0, 1fr); padding: 16px }
mark { color: #033933; background: #b9ecdf; border-bottom: 2px solid var(--teal) }
.finding, .lab-raw { border-top: 1px solid var(--edge); padding-top: 10px }
dl { margin-top: 6px; display: grid; grid-template-columns: 4em 1fr; gap: 4px }
summary { font-size: 15px; padding: 5px 0 }
summary:hover { text-decoration: underline }
pre { font-size: 14px; line-height: 1.6; background: #123b3a; color: #e5f7f2; border-radius: 8px; padding: 14px; white-space: pre-wrap; overflow: auto; max-height: 420px; margin: 0 }
@media (max-width: 1000px) {
  .setup { grid-template-columns: minmax(0, 1fr) }
}
@media (max-width: 540px) {
  .switches button { font-size: 15px; padding: 6px 9px }
  .launch, article { padding: 12px }
  #lab-run { justify-content: center; width: 100% }
}
</style>
