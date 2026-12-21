<script setup>
import { computed, nextTick, onMounted, ref, shallowRef } from 'vue'
import {
  Play, Download, History, Clock3, Search, ShieldCheck, FlaskConical,
  BarChart3, SlidersHorizontal, FileJson, Plus, Trash2, AlertTriangle, CheckCircle2
} from 'lucide-vue-next'
import EChartBox from '../components/EChartBox.vue'

const props = defineProps({
  api: { type: Function, required: true },
})

const activeTab = ref('live') // 'live' | 'batch' | 'eval'

// ==================== TAB 1: LIVE MULTI-METHOD COMPARE ====================
const catalog = shallowRef(null)
const history = shallowRef([])
const inputMode = ref('custom') // 'custom' | 'local' | 'synthetic'
const synthTask = ref('full') // 'full' | 'single'
const localQuery = ref('')
const selectedIds = ref([])
const selectedMethods = ref(['keyword-rules', 'tfidf-linear-svc'])
const consent = ref(false)
const customRows = ref([
  { id: 'U1', module: 'Word', text: '未插入自动目录，标题没有居中，正文页码未从1开始，合计扣2分。' },
])
const runPending = ref(false)
const liveError = ref('')
const liveRun = shallowRef(null)
const activeResultRow = shallowRef(null)
const resultsAnchor = ref(null)
const jsonModalData = shallowRef(null)

async function loadLabCatalog() {
  try {
    const data = await props.api('/lab')
    catalog.value = data
    history.value = data.history || []
    if (!selectedIds.value.length && data.examples?.full?.length) {
      selectedIds.value = [data.examples.full[0].id]
    }
  } catch (e) {
    liveError.value = e.message || '加载多方法实验室失败'
  }
}

const methodFamilies = computed(() => {
  const map = new Map()
  for (const m of catalog.value?.methods || []) {
    if (!map.has(m.family)) map.set(m.family, [])
    map.get(m.family).push(m)
  }
  return Array.from(map.entries())
})

const poolRows = computed(() => {
  if (!catalog.value) return []
  if (inputMode.value === 'local') return catalog.value.records || []
  return catalog.value.examples?.[synthTask.value] || []
})

const filteredPool = computed(() => {
  const q = localQuery.value.trim().toLowerCase()
  if (!q) return poolRows.value.slice(0, 60)
  return poolRows.value
    .filter(r => `${r.id} ${r.module} ${r.text}`.toLowerCase().includes(q))
    .slice(0, 60)
})

const hasRemoteSelected = computed(() => {
  const list = catalog.value?.methods || []
  return list.some(m => m.remote && selectedMethods.value.includes(m.id))
})

const catLookup = computed(() => {
  const m = new Map()
  for (const c of catalog.value?.categories || []) m.set(c.id, c)
  return m
})
const behLookup = computed(() => {
  const m = new Map()
  for (const b of catalog.value?.behaviors || []) m.set(b.id, b.name)
  return m
})

function methodLabel(id) {
  return catalog.value?.methods?.find(m => m.id === id)?.name || id
}

function toggleMethod(id) {
  selectedMethods.value = selectedMethods.value.includes(id)
    ? selectedMethods.value.filter(x => x !== id)
    : [...selectedMethods.value, id]
}

function toggleId(id) {
  if (selectedIds.value.includes(id)) {
    selectedIds.value = selectedIds.value.filter(x => x !== id)
  } else if (selectedIds.value.length < 5) {
    selectedIds.value = [...selectedIds.value, id]
  }
}

function switchInputMode(mode) {
  inputMode.value = mode
  liveError.value = ''
  if (mode === 'local') {
    selectedMethods.value = selectedMethods.value.filter(id => !catalog.value?.methods?.find(m => m.id === id)?.remote)
    selectedIds.value = catalog.value?.records?.slice(0, 2).map(r => r.id) || []
  } else if (mode === 'synthetic') {
    selectedIds.value = catalog.value?.examples?.[synthTask.value]?.slice(0, 1).map(r => r.id) || []
  }
}

function addCustomRow() {
  if (customRows.value.length >= 5) return
  customRows.value.push({ id: `U${customRows.value.length + 1}`, module: 'Word', text: '' })
}
function removeCustomRow(idx) {
  if (customRows.value.length <= 1) return
  customRows.value.splice(idx, 1)
}
function fillCustomPreset(mod, text) {
  customRows.value = [{ id: 'U1', module: mod, text }]
}

async function runLiveCompare() {
  liveError.value = ''
  if (!selectedMethods.value.length) {
    liveError.value = '请至少勾选一种方法路线'
    return
  }
  if (hasRemoteSelected.value && !consent.value) {
    liveError.value = '已选大模型 API 路线，请先勾选下方外发与费用确认'
    return
  }
  const payload = {
    task: inputMode.value === 'synthetic' ? synthTask.value : 'full',
    source: inputMode.value,
    methods: selectedMethods.value,
    consent: consent.value,
  }
  if (inputMode.value === 'custom') {
    const clean = customRows.value.filter(r => r.text.trim())
    if (!clean.length) {
      liveError.value = '请输入至少一条评语文本'
      return
    }
    payload.custom_rows = clean
  } else {
    if (!selectedIds.value.length) {
      liveError.value = '请至少选择一条样本'
      return
    }
    payload.ids = selectedIds.value
  }

  runPending.value = true
  try {
    const res = await props.api('/lab/runs', { method: 'POST', body: JSON.stringify(payload) })
    liveRun.value = res
    activeResultRow.value = res.inputs?.[0] || null
    await Promise.all([loadLabCatalog(), loadEval()])
    await nextTick()
    resultsAnchor.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  } catch (e) {
    liveError.value = e.message || '运行对比实验失败'
  } finally {
    runPending.value = false
  }
}

async function openSavedRun(rid) {
  if (!rid) return
  liveError.value = ''
  runPending.value = true
  try {
    const res = await props.api(`/lab/runs/${encodeURIComponent(rid)}`)
    liveRun.value = res
    activeResultRow.value = res.inputs?.[0] || null
  } catch (e) {
    liveError.value = e.message || '读取历史实验失败'
  } finally {
    runPending.value = false
  }
}

function exportLiveRun() {
  if (!liveRun.value) return
  const blob = new Blob([JSON.stringify(liveRun.value, null, 2)], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `lab-run-${liveRun.value.id.slice(0, 10)}.json`
  a.click()
  URL.revokeObjectURL(url)
}

function highlightSpans(text, items) {
  const chars = Array.from(text || '')
  const spans = []
  let cursor = 0
  const sorted = [...(items || [])].sort((a, b) => a.start - b.start)
  for (const it of sorted) {
    const s = Math.max(cursor, it.start || 0)
    const e = Math.min(chars.length, it.end || 0)
    if (e <= s) continue
    if (s > cursor) spans.push({ text: chars.slice(cursor, s).join(''), marked: false })
    spans.push({ text: chars.slice(s, e).join(''), marked: true })
    cursor = e
  }
  if (cursor < chars.length) spans.push({ text: chars.slice(cursor).join(''), marked: false })
  return spans
}

const comparisons = computed(() => {
  if (!liveRun.value || !activeResultRow.value) return []
  return (liveRun.value.results || []).map(res => {
    const out = res.outputs?.find(o => o.id === activeResultRow.value.id)
    return { result: res, output: out, spans: out ? highlightSpans(activeResultRow.value.text, out.items) : [] }
  })
})

// ==================== TAB 2: BATCH EXPERIMENTS ====================
const batchMethods = ref([])
const taxVersions = ref([])
const refSet = ref(null)
const experiments = ref([])
const expName = ref('')
const expTax = ref('')
const expSplit = ref('fixed_test')
const expSeed = ref(42)
const expMethods = ref(['keyword-rules', 'tfidf-linear-svc'])
const batchError = ref('')
const batchMsg = ref('')
const activeExp = ref(null)
const trainFile = ref(null)
const predictFile = ref(null)
const rulesFile = ref(null)
const repeats = ref(2)
const batchBusy = ref(false)

async function loadBatch() {
  try {
    const [m, e] = await Promise.all([props.api('/methods'), props.api('/experiments')])
    batchMethods.value = m.items || []
    taxVersions.value = m.taxonomy_versions || []
    refSet.value = m.reference_set
    experiments.value = e.items || []
    if (!activeExp.value && experiments.value.length) activeExp.value = experiments.value[0]
  } catch (err) {
    batchError.value = err.message || '加载批量实验配置失败'
  }
}

function toggleExpMethod(id) {
  expMethods.value = expMethods.value.includes(id)
    ? expMethods.value.filter(x => x !== id)
    : [...expMethods.value, id]
}

async function saveExperiment() {
  batchError.value = ''
  batchMsg.value = ''
  try {
    const res = await props.api('/experiments', {
      method: 'POST',
      body: JSON.stringify({
        name: expName.value,
        taxonomy_version: expTax.value || null,
        methods: expMethods.value,
        split_strategy: expSplit.value,
        random_seed: Number(expSeed.value),
      }),
    })
    batchMsg.value = `已保存实验档案 ${res.id}（状态：${res.status}）。`
    expName.value = ''
    await loadBatch()
    activeExp.value = experiments.value.find(x => x.id === res.id) || experiments.value[0]
  } catch (err) {
    batchError.value = err.message
  }
}

async function readJsonl(file) {
  if (!file) return []
  const text = await file.text()
  return text.split(/\r?\n/).map(l => l.trim()).filter(Boolean).map(l => JSON.parse(l))
}

async function runBatchLocal() {
  if (!activeExp.value) return
  batchBusy.value = true
  batchError.value = ''
  batchMsg.value = ''
  try {
    const training_samples = await readJsonl(trainFile.value)
    const prediction_samples = await readJsonl(predictFile.value)
    const rules = rulesFile.value ? JSON.parse(await rulesFile.value.text()) : null
    const res = await props.api(`/experiments/${encodeURIComponent(activeExp.value.id)}/run`, {
      method: 'POST',
      body: JSON.stringify({ training_samples, prediction_samples, rules, repeats: Number(repeats.value) }),
    })
    batchMsg.value = `本地运行已完成（${res.id}），已保存预测和重复一致率（未计算准确率/F1）。`
    await loadBatch()
    activeExp.value = experiments.value.find(x => x.id === activeExp.value.id)
  } catch (err) {
    batchError.value = err.message
  } finally {
    batchBusy.value = false
  }
}

// ==================== TAB 3: EVALUATION BOARD ====================
const evalData = ref(null)
const evalLoading = ref(false)

async function loadEval() {
  evalLoading.value = true
  try {
    evalData.value = await props.api('/workspace/eval-summary')
  } catch (err) {
    liveError.value = err.message
  } finally {
    evalLoading.value = false
  }
}

const threeModelOption = computed(() => {
  const bm = evalData.value?.three_model?.by_module
  if (!bm) return {}
  const mods = ['Word', 'Excel', 'PPT']
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { top: 0, right: 0, textStyle: { fontSize: 12 } },
    grid: { left: 46, right: 16, top: 32, bottom: 28 },
    xAxis: { type: 'category', data: mods, axisLine: { lineStyle: { color: '#dce6f2' } } },
    yAxis: { type: 'value', name: '抽取事项数', splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } } },
    series: [
      { name: 'GPT', type: 'bar', barMaxWidth: 26, itemStyle: { color: '#2563eb', borderRadius: [4, 4, 0, 0] }, data: mods.map(m => bm.GPT?.[m] || 0) },
      { name: 'Gemini', type: 'bar', barMaxWidth: 26, itemStyle: { color: '#0ea5e9', borderRadius: [4, 4, 0, 0] }, data: mods.map(m => bm.Gemini?.[m] || 0) },
      { name: 'DeepSeek', type: 'bar', barMaxWidth: 26, itemStyle: { color: '#14b8a6', borderRadius: [4, 4, 0, 0] }, data: mods.map(m => bm.DeepSeek?.[m] || 0) },
    ],
  }
})

const latencyOption = computed(() => {
  const list = evalData.value?.method_telemetry || []
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 132, right: 48, top: 14, bottom: 26 },
    xAxis: { type: 'value', name: 'ms', splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } } },
    yAxis: { type: 'category', data: list.map(x => methodLabel(x.method)), axisLine: { show: false }, axisTick: { show: false } },
    series: [{
      type: 'bar',
      barMaxWidth: 18,
      itemStyle: { color: '#3b82f6', borderRadius: [0, 5, 5, 0] },
      data: list.map(x => x.avg_ms),
      label: { show: true, position: 'right', fontSize: 11, formatter: '{c} ms' },
    }],
  }
})

onMounted(async () => {
  await Promise.all([loadLabCatalog(), loadBatch(), loadEval()])
})
</script>

<template>
  <div class="lab-hub">
    <!-- Top Hub Tab Switcher -->
    <section class="card hub-bar">
      <div class="hb-left">
        <FlaskConical :size="17" color="#2563eb" />
        <div>
          <strong class="hb-title">多方法抽取实验台</strong>
          <span class="card-sub">研究与答辩专用 · 覆盖规则、传统监督、语义向量、SetFit 与大模型 API 五大路线</span>
        </div>
      </div>
      <div class="seg-tabs">
        <button type="button" class="seg-tab" :class="{ active: activeTab === 'live' }" @click="activeTab = 'live'">
          实时多方法对照
        </button>
        <button type="button" class="seg-tab" :class="{ active: activeTab === 'batch' }" @click="activeTab = 'batch'; loadBatch()">
          批量实验配置与运行
        </button>
        <button type="button" class="seg-tab" :class="{ active: activeTab === 'eval' }" @click="activeTab = 'eval'; loadEval()">
          方法评测对比看板
        </button>
      </div>
    </section>

    <!-- ==================== TAB 1: LIVE COMPARE ==================== -->
    <div v-if="activeTab === 'live'" class="tab-live">
      <div v-if="liveError" class="alert-box alert-error">
        <span>{{ liveError }}</span>
        <button class="btn btn-sm" @click="liveError = ''">关闭</button>
      </div>

      <div v-if="catalog" class="live-setup">
        <!-- Left Input Panel -->
        <section class="card card-pad">
          <div class="card-head">
            <h3 class="card-title"><span class="title-dot"></span> 1. 选择或自由输入评语</h3>
            <div class="seg-tabs">
              <button type="button" class="seg-tab" :class="{ active: inputMode === 'custom' }" @click="switchInputMode('custom')">自由输入</button>
              <button type="button" class="seg-tab" :class="{ active: inputMode === 'local' }" @click="switchInputMode('local')">650条脱敏库</button>
              <button type="button" class="seg-tab" :class="{ active: inputMode === 'synthetic' }" @click="switchInputMode('synthetic')">合成基准题</button>
            </div>
          </div>

          <!-- Free-text Custom Input -->
          <div v-if="inputMode === 'custom'" class="custom-area">
            <div class="preset-row">
              <span class="card-sub">快速填入测试句：</span>
              <button type="button" class="chip-btn" @click="fillCustomPreset('Word', '未插入自动目录，标题没有居中，正文页码未从1开始，合计扣2分。')">Word 多错共享扣分</button>
              <button type="button" class="chip-btn" @click="fillCustomPreset('Excel', 'IF函数条件写反了；未按要求对商品数据进行筛选，扣1分。')">Excel 公式+筛选</button>
              <button type="button" class="chip-btn" @click="fillCustomPreset('PPT', '没有编辑幻灯片母版，末页缺少返回目录的超链接。')">PPT 母版+链接</button>
            </div>
            <div v-for="(cr, idx) in customRows" :key="cr.id" class="custom-row">
              <div class="cr-top">
                <span class="pill pill-blue num">{{ cr.id }}</span>
                <select v-model="cr.module" class="select select-sm">
                  <option value="Word">Word</option>
                  <option value="Excel">Excel</option>
                  <option value="PPT">PPT</option>
                </select>
                <button v-if="customRows.length > 1" type="button" class="btn btn-danger-soft btn-icon btn-sm" style="margin-left:auto" @click="removeCustomRow(idx)">
                  <Trash2 :size="13" />
                </button>
              </div>
              <textarea v-model="cr.text" class="textarea" rows="3" style="width:100%" placeholder="粘贴或输入任意中文作业评语，验证未见过的真实表述…"></textarea>
            </div>
            <button v-if="customRows.length < 5" type="button" class="btn btn-sm" @click="addCustomRow">
              <Plus :size="13" /> 添加一条对比评语（最多5条）
            </button>
          </div>

          <!-- Pool Selector (Local 650 or Synthetic) -->
          <div v-else class="pool-area">
            <div class="pool-controls">
              <div v-if="inputMode === 'synthetic'" class="seg-tabs">
                <button type="button" class="seg-tab" :class="{ active: synthTask === 'full' }" @click="synthTask = 'full'; selectedIds = [catalog.examples.full[0].id]">完整评语</button>
                <button type="button" class="seg-tab" :class="{ active: synthTask === 'single' }" @click="synthTask = 'single'; selectedIds = [catalog.examples.single[0].id]">单问题</button>
              </div>
              <div class="search-wrap" style="flex:1">
                <Search :size="13" class="search-ico" />
                <input v-model="localQuery" class="input input-sm search-input" placeholder="搜索编号、模块或评语正文…" />
              </div>
              <span class="pill pill-blue num">已选 {{ selectedIds.length }} / 5</span>
            </div>
            <div class="pool-list">
              <label v-for="r in filteredPool" :key="r.id" class="pool-item" :class="{ selected: selectedIds.includes(r.id) }">
                <input type="checkbox" :checked="selectedIds.includes(r.id)" :disabled="!selectedIds.includes(r.id) && selectedIds.length >= 5" @change="toggleId(r.id)" />
                <div class="pi-body">
                  <div class="pi-top"><b>{{ r.id }}</b> · {{ r.module }}</div>
                  <div class="pi-txt">{{ r.text }}</div>
                </div>
              </label>
            </div>
          </div>
        </section>

        <!-- Right Method Selector Panel -->
        <section class="card card-pad">
          <div class="card-head">
            <h3 class="card-title"><span class="title-dot cyan"></span> 2. 选择对比方法（已选 {{ selectedMethods.length }} 种）</h3>
            <label class="hist-select">
              <History :size="14" />
              <select id="lab-history" class="select select-sm" @change="openSavedRun($event.target.value); $event.target.value = ''">
                <option value="" disabled selected>实验历史 ({{ history.length }})</option>
                <option v-for="h in history" :key="h.id" :value="h.id">
                  {{ h.created_at.slice(0, 16).replace('T', ' ') }} · {{ h.count }}条 · {{ h.methods.map(methodLabel).join('、') }}
                </option>
              </select>
            </label>
          </div>

          <div class="family-list">
            <div v-for="[fam, list] in methodFamilies" :key="fam" class="fam-group">
              <div class="fam-lbl">{{ fam }}</div>
              <div class="fam-chips">
                <button
                  v-for="m in list"
                  :key="m.id"
                  type="button"
                  class="m-chip"
                  :class="{ active: selectedMethods.includes(m.id) }"
                  :disabled="m.remote && inputMode === 'local'"
                  @click="toggleMethod(m.id)"
                >
                  <span>{{ m.name }}</span>
                  <span v-if="m.remote" class="pill pill-amber" style="font-size:10px;padding:0 5px">API</span>
                </button>
              </div>
            </div>
          </div>

          <div class="run-bar">
            <label v-if="hasRemoteSelected" class="consent-check">
              <input v-model="consent" type="checkbox" />
              <span>确认调用外部 GPT Responses 接口（仅发送合成或手动测试文本，记录完整原始响应）</span>
            </label>
            <div v-else class="safe-note"><ShieldCheck :size="14" color="#059669" /> 仅在本地分析运行，不调用外部付费接口</div>
            <button id="lab-run" type="button" class="btn btn-primary" :disabled="runPending" @click="runLiveCompare">
              <Play :size="14" /> {{ runPending ? '正在运行对比…' : '运行多方法对比' }}
            </button>
          </div>
        </section>
      </div>

      <!-- Live Comparison Results -->
      <section v-if="liveRun" id="lab-results" ref="resultsAnchor" class="card card-pad">
        <div class="card-head">
          <div>
            <h3 class="card-title"><span class="title-dot teal"></span> 逐条原文证据与分类对照</h3>
            <span class="card-sub num">
              规范版本 {{ liveRun.spec?.version }} · 整批墙钟耗时 {{ liveRun.wall_ms }} ms · 开发对比模式（无人工参考集不输出正式准确率）
            </span>
          </div>
          <div class="res-ops">
            <button type="button" class="btn btn-sm" @click="jsonModalData = liveRun"><FileJson :size="14" /> 查看档案 JSON</button>
            <button id="lab-export" type="button" class="btn btn-soft btn-sm" @click="exportLiveRun"><Download :size="14" /> 导出 JSON</button>
          </div>
        </div>

        <div class="row-switcher">
          <button
            v-for="inp in liveRun.inputs"
            :key="inp.id"
            type="button"
            class="btn btn-sm"
            :class="{ 'btn-primary': activeResultRow?.id === inp.id }"
            @click="activeResultRow = inp"
          >
            {{ inp.module }} · {{ inp.id }}
          </button>
        </div>

        <div v-if="activeResultRow" class="orig-box">
          <div class="orig-lbl">评语原文（{{ activeResultRow.module }} · {{ activeResultRow.id }}）</div>
          <div class="orig-txt">{{ activeResultRow.text }}</div>
        </div>

        <div class="cmp-grid">
          <article v-for="{ result, output, spans } in comparisons" :key="result.method" :data-method="result.method" class="cmp-card">
            <div class="cmp-head">
              <h4>{{ methodLabel(result.method) }}</h4>
              <span class="pill pill-slate num"><Clock3 :size="12" /> {{ result.ms }} ms</span>
            </div>
            <div v-if="result.status === 'error'" class="alert-box alert-error" style="margin-bottom:8px">{{ result.error }}</div>
            <template v-if="output">
              <div class="cmp-excerpt">
                <template v-for="(sp, i) in spans" :key="i">
                  <mark v-if="sp.marked" class="ev-mark">{{ sp.text }}</mark>
                  <template v-else>{{ sp.text }}</template>
                </template>
              </div>
              <div v-if="!output.items.length" class="card-sub" style="padding:6px 0">无错误项（达标或表扬）</div>
              <div v-for="(it, idx) in output.items" :key="idx" class="cmp-item">
                <div class="ci-head"><b>{{ idx + 1 }}. {{ it.evidence }}</b> <span class="num">[{{ it.start }}, {{ it.end }})</span></div>
                <div class="ci-kv">
                  <span>知识点：</span>
                  <b v-if="it.knowledge_id">{{ it.knowledge_id }} {{ catLookup.get(it.knowledge_id)?.name || '' }}</b>
                  <span v-else class="pill pill-amber">弃权</span>
                </div>
                <div class="ci-kv">
                  <span>表现：</span>
                  <b v-if="it.manifestation_id">{{ it.manifestation_id }} {{ behLookup.get(it.manifestation_id) || '' }}</b>
                  <span v-else class="pill pill-amber">弃权</span>
                </div>
                <div v-if="it.candidates?.length" class="ci-sub num">
                  候选：{{ it.candidates.join(' · ') }}
                  <span v-if="it.top_probability != null">（首选概率 {{ it.top_probability.toFixed(3) }}，未校准）</span>
                </div>
                <div v-if="it.deduction_group_id" class="ci-sub">扣分组：{{ it.deduction_group_id }}</div>
              </div>
              <div v-if="output.groups?.length" class="deduct-strip">
                <div v-for="g in output.groups" :key="g.id">
                  <b>{{ g.id }} · {{ g.amount == null ? '分值未知' : `${g.amount} 分` }}</b> {{ g.evidence }}
                </div>
              </div>
            </template>
          </article>
        </div>
      </section>
    </div>

    <!-- ==================== TAB 2: BATCH EXPERIMENT CONFIG & RUNS ==================== -->
    <div v-else-if="activeTab === 'batch'" class="tab-batch">
      <div v-if="batchError" class="alert-box alert-error">{{ batchError }}</div>
      <div v-if="batchMsg" class="alert-box alert-success">{{ batchMsg }}</div>

      <div class="batch-grid">
        <section class="card card-pad">
          <div class="card-head">
            <h3 class="card-title"><SlidersHorizontal :size="15" color="#2563eb" /> 新建批量对比实验档案</h3>
          </div>
          <div class="bf-stack">
            <div>
              <label class="f-lbl">实验名称 *</label>
              <input v-model="expName" class="input" style="width:100%" placeholder="例如：任务书三路线对比实验 v1" />
            </div>
            <div class="bf-row-2">
              <div>
                <label class="f-lbl">已批准分类标准版本</label>
                <select v-model="expTax" class="select" style="width:100%" aria-label="已批准分类标准">
                  <option value="">未选择（将触发预检阻塞）</option>
                  <option v-for="t in taxVersions" :key="t.version" :value="t.version">{{ t.version }}（{{ t.category_count }}类）</option>
                </select>
              </div>
              <div>
                <label class="f-lbl">数据划分方式</label>
                <select v-model="expSplit" class="select" style="width:100%">
                  <option value="fixed_test">固定测试集（fixed_test）</option>
                  <option value="near_duplicate_group">近重复等价组划分</option>
                  <option value="stratified">分层随机划分</option>
                </select>
              </div>
            </div>
            <div>
              <label class="f-lbl">随机种子</label>
              <input v-model="expSeed" type="number" min="0" class="input" style="width:140px" />
            </div>
            <div>
              <label class="f-lbl">勾选候选方法</label>
              <div class="fam-chips">
                <button
                  v-for="m in batchMethods"
                  :key="m.id"
                  type="button"
                  class="m-chip"
                  :class="{ active: expMethods.includes(m.id) }"
                  @click="toggleExpMethod(m.id)"
                >{{ m.name }}</button>
              </div>
            </div>
            <button type="button" class="btn btn-primary" @click="saveExperiment">保存并检查前置条件</button>
          </div>
        </section>

        <section class="card card-pad">
          <div class="card-head">
            <h3 class="card-title"><span class="title-dot cyan"></span> 已保存实验档案（{{ experiments.length }}）</h3>
          </div>
          <div v-if="!experiments.length" class="empty-box">尚未创建实验档案</div>
          <div v-else class="exp-list">
            <button
              v-for="e in experiments"
              :key="e.id"
              type="button"
              class="exp-row"
              :class="{ active: activeExp?.id === e.id }"
              @click="activeExp = e"
            >
              <div class="er-top">
                <b>{{ e.name }}</b>
                <span class="pill" :class="e.status === 'blocked' ? 'pill-red' : 'pill-green'">{{ e.status }}</span>
              </div>
              <div class="card-sub num">{{ e.id }} · 种子 {{ e.random_seed }} · {{ e.methods.join(', ') }} · 运行 {{ e.runs?.length || 0 }} 次</div>
            </button>
          </div>

          <div v-if="activeExp" class="preflight-box preflight">
            <div class="pf-title">预检状态：<b>{{ activeExp.name }}</b></div>
            <div v-if="activeExp.preflight?.blockers?.length" class="alert-box alert-error" style="margin:8px 0">
              阻塞条件：{{ activeExp.preflight.blockers.join('；') }}
            </div>
            <div v-if="activeExp.preflight?.score_blockers?.length" class="alert-box alert-warn" style="margin:8px 0">
              评分边界提示：{{ activeExp.preflight.score_blockers.join('；') }}
            </div>

            <div v-if="activeExp.preflight?.configuration_valid" class="method-run-input">
              <div class="pf-sub">上传 JSONL 样本执行本地批量分类（记录指纹与重复一致率，无人工参考不计分）</div>
              <div class="bf-row-2">
                <label class="f-lbl">训练样本 JSONL<input type="file" @change="e => trainFile = e.target.files?.[0] || null" /></label>
                <label class="f-lbl">预测样本 JSONL<input type="file" @change="e => predictFile = e.target.files?.[0] || null" /></label>
              </div>
              <div class="bf-row-2">
                <label class="f-lbl">规则 JSON（可选）<input type="file" @change="e => rulesFile = e.target.files?.[0] || null" /></label>
                <label class="f-lbl">重复运行次数<input v-model="repeats" type="number" min="1" max="10" class="input input-sm" /></label>
              </div>
              <button type="button" class="btn btn-primary btn-sm" :disabled="batchBusy" @click="runBatchLocal">
                {{ batchBusy ? '执行中…' : '运行所选本地方法' }}
              </button>
            </div>
          </div>
        </section>
      </div>
    </div>

    <!-- ==================== TAB 3: EVALUATION COMPARISON BOARD ==================== -->
    <div v-else class="tab-eval">
      <div v-if="evalLoading && !evalData" class="card card-pad empty-box">正在加载评测看板数据…</div>
      <template v-else-if="evalData">
        <!-- Honest Reference Set Gate Notice -->
        <div class="alert-box" :class="evalData.formal_metrics_available ? 'alert-success' : 'alert-warn'">
          <div style="display:flex;align-items:center;gap:8px">
            <component :is="evalData.formal_metrics_available ? CheckCircle2 : AlertTriangle" :size="16" />
            <span>
              <b>正式指标边界说明：</b>{{ evalData.reference_set?.message }}
              （当前页面仅展示真实可测的三模型提取规模、一致性、实测耗时与弃权率，绝不伪造 Precision / Recall / F1。）
            </span>
          </div>
        </div>

        <div class="eval-kpis">
          <div class="card card-pad">
            <div class="card-sub">全量基线评语数</div>
            <div class="ek-val num">{{ evalData.base_record_count }} 条</div>
          </div>
          <div class="card card-pad">
            <div class="card-sub">三模型事项数完全一致率</div>
            <div class="ek-val num">{{ evalData.three_model.exact_count_agree_rate }}%</div>
            <div class="card-sub num">{{ evalData.three_model.exact_count_agree }} / {{ evalData.base_record_count }} 条完全一致</div>
          </div>
          <div class="card card-pad">
            <div class="card-sub">已留档实验室运行</div>
            <div class="ek-val num">{{ evalData.lab_run_count }} 次</div>
          </div>
          <div class="card card-pad">
            <div class="card-sub">累计教师人工核验决策</div>
            <div class="ek-val num">{{ (evalData.teacher_decisions.confirmed || 0) + (evalData.teacher_decisions.excluded || 0) }} 条</div>
            <div class="card-sub num">确认 {{ evalData.teacher_decisions.confirmed || 0 }} · 排除 {{ evalData.teacher_decisions.excluded || 0 }}</div>
          </div>
        </div>

        <div class="eval-charts">
          <section class="card card-pad">
            <div class="card-head">
              <h3 class="card-title"><BarChart3 :size="15" color="#2563eb" /> 三模型全量抽取事项数对比（650条真实评语）</h3>
              <span class="card-sub num">
                GPT {{ evalData.three_model.totals.GPT }} · Gemini {{ evalData.three_model.totals.Gemini }} · DeepSeek {{ evalData.three_model.totals.DeepSeek }}
              </span>
            </div>
            <EChartBox :option="threeModelOption" height="260px" />
          </section>

          <section class="card card-pad">
            <div class="card-head">
              <h3 class="card-title"><Clock3 :size="15" color="#0ea5e9" /> 实验室方法实测平均耗时对比</h3>
              <span class="card-sub">源自已保存的真实运行档案</span>
            </div>
            <EChartBox v-if="evalData.method_telemetry.length" :option="latencyOption" height="260px" />
            <div v-else class="empty-box">尚无已保存的实验运行，请在「实时多方法对照」中运行一次即可生成耗时对比图。</div>
          </section>
        </div>

        <section v-if="evalData.method_telemetry.length" class="card card-pad">
          <div class="card-head">
            <h3 class="card-title"><span class="title-dot teal"></span> 各方法实测耗时与弃权率明细表</h3>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>方法路线</th>
                  <th>实测次数</th>
                  <th>平均耗时 (ms)</th>
                  <th>累计预测片段</th>
                  <th>知识标签弃权率</th>
                  <th>正式 F1 状态</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="t in evalData.method_telemetry" :key="t.method">
                  <td><b>{{ methodLabel(t.method) }}</b></td>
                  <td class="num">{{ t.runs }}</td>
                  <td class="num">{{ t.avg_ms }} ms</td>
                  <td class="num">{{ t.preds }}</td>
                  <td class="num">
                    <span class="pill" :class="t.abstain_rate > 50 ? 'pill-amber' : 'pill-green'">{{ t.abstain_rate }}%</span>
                  </td>
                  <td><span class="pill pill-slate">待导入人工参考集</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </div>

    <!-- Raw JSON Archive Drawer -->
    <div v-if="jsonModalData" class="drawer-backdrop" @click.self="jsonModalData = null">
      <aside class="drawer-panel" role="dialog" aria-label="原始实验档案JSON">
        <div class="drawer-head">
          <h2>完整实验留档 JSON（含指纹与原始输出）</h2>
          <button class="btn btn-sm" @click="jsonModalData = null">关闭</button>
        </div>
        <div class="drawer-body">
          <pre class="json-pre">{{ JSON.stringify(jsonModalData, null, 2) }}</pre>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.lab-hub { display: flex; flex-direction: column; gap: 14px; }
.hub-bar { padding: 12px 16px; display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.hb-left { display: flex; align-items: center; gap: 10px; }
.hb-title { display: block; font-size: 15px; font-weight: 700; color: var(--ink); }

.live-setup { display: grid; grid-template-columns: 1.05fr 1fr; gap: 14px; align-items: start; }
.custom-area { display: flex; flex-direction: column; gap: 10px; }
.preset-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.chip-btn { border: 1px solid var(--border); background: var(--surface-subtle); color: var(--ink-2); font-size: 11.5px; padding: 3px 9px; border-radius: 999px; }
.chip-btn:hover { border-color: var(--primary); color: var(--primary); background: var(--primary-soft); }
.custom-row { border: 1px solid var(--border); border-radius: 8px; padding: 10px; background: var(--surface-subtle); display: flex; flex-direction: column; gap: 7px; }
.cr-top { display: flex; align-items: center; gap: 7px; }

.pool-area { display: flex; flex-direction: column; gap: 10px; }
.pool-controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.search-wrap { position: relative; }
.search-ico { position: absolute; left: 8px; top: 50%; transform: translateY(-50%); color: var(--muted); }
.search-input { width: 100%; padding-left: 26px; }
.pool-list { max-height: 270px; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; }
.pool-item { display: flex; align-items: flex-start; gap: 8px; padding: 8px 10px; border: 1px solid var(--border); border-radius: 7px; cursor: pointer; background: #fff; }
.pool-item.selected { border-color: #93c5fd; background: var(--primary-soft); }
.pi-body { min-width: 0; }
.pi-top { font-size: 12px; color: var(--ink); }
.pi-txt { font-size: 12px; color: var(--muted); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }

.hist-select { display: inline-flex; align-items: center; gap: 6px; color: var(--muted); }
.hist-select select { max-width: 220px; }
.family-list { display: flex; flex-direction: column; gap: 10px; margin-bottom: 14px; }
.fam-lbl { font-size: 12px; font-weight: 700; color: var(--muted); margin-bottom: 5px; }
.fam-chips { display: flex; flex-wrap: wrap; gap: 7px; }
.m-chip {
  display: inline-flex; align-items: center; gap: 5px; padding: 6px 11px; border-radius: 7px;
  border: 1px solid var(--border-strong); background: #fff; font-size: 12.5px; color: var(--ink-2);
}
.m-chip:hover:not(:disabled) { border-color: #93c5fd; background: #f8fbff; }
.m-chip.active { border-color: var(--primary); background: var(--primary-soft); color: var(--primary); font-weight: 600; }
.m-chip:disabled { opacity: 0.45; cursor: not-allowed; }

.run-bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding-top: 12px; border-top: 1px solid var(--border); }
.safe-note { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; color: #047857; }
.consent-check { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--ink-2); cursor: pointer; max-width: 420px; }

.res-ops { display: flex; gap: 7px; }
.row-switcher { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }
.orig-box { padding: 11px 14px; border-radius: 8px; background: #f8fbff; border-left: 4px solid var(--primary); margin-bottom: 14px; }
.orig-lbl { font-size: 11.5px; font-weight: 700; color: var(--primary); margin-bottom: 4px; }
.orig-txt { font-size: 14.5px; color: var(--ink); line-height: 1.75; white-space: pre-wrap; }

.cmp-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 12px; align-items: start; }
.cmp-card { border: 1px solid var(--border); border-radius: 9px; padding: 12px 14px; background: #fff; display: flex; flex-direction: column; gap: 8px; }
.cmp-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.cmp-head h4 { margin: 0; font-size: 14px; font-weight: 700; }
.cmp-excerpt { font-size: 13px; line-height: 1.7; background: var(--surface-subtle); padding: 8px 10px; border-radius: 6px; white-space: pre-wrap; }
.cmp-item { border: 1px solid #edf2f8; border-radius: 7px; padding: 8px 10px; font-size: 12.5px; display: flex; flex-direction: column; gap: 4px; }
.ci-head { display: flex; justify-content: space-between; gap: 6px; color: var(--ink); }
.ci-head span { font-size: 11px; color: var(--muted); }
.ci-kv { display: flex; align-items: center; gap: 4px; color: var(--ink-2); }
.ci-sub { font-size: 11.5px; color: var(--muted); }
.deduct-strip { padding: 7px 10px; border-radius: 6px; background: #fffbeb; border: 1px solid #fde68a; font-size: 12px; color: #92400e; }

/* Tab 2 Batch */
.batch-grid { display: grid; grid-template-columns: 1fr 1.15fr; gap: 14px; align-items: start; }
.bf-stack { display: flex; flex-direction: column; gap: 12px; }
.bf-row-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.f-lbl { display: flex; flex-direction: column; gap: 5px; font-size: 12px; font-weight: 600; color: var(--ink-2); }
.exp-list { display: flex; flex-direction: column; gap: 6px; max-height: 220px; overflow-y: auto; margin-bottom: 12px; }
.exp-row { width: 100%; text-align: left; padding: 9px 11px; border: 1px solid var(--border); border-radius: 8px; background: #fff; }
.exp-row.active { border-color: var(--primary); background: var(--primary-soft); }
.er-top { display: flex; justify-content: space-between; gap: 8px; margin-bottom: 3px; font-size: 13px; }
.preflight-box { border-top: 1px solid var(--border); padding-top: 12px; }
.pf-title { font-size: 13.5px; }
.pf-sub { font-size: 12px; color: var(--muted); margin-bottom: 10px; }
.method-run-input { margin-top: 10px; display: flex; flex-direction: column; gap: 10px; }

/* Tab 3 Eval */
.eval-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 14px; }
.ek-val { font-size: 24px; font-weight: 800; color: var(--ink); margin-top: 4px; }
.eval-charts { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-bottom: 14px; }
.json-pre { background: #0f172a; color: #e2e8f0; padding: 14px; border-radius: 8px; font-size: 12px; overflow: auto; margin: 0; line-height: 1.55; }

@media (max-width: 1024px) {
  .live-setup, .batch-grid, .eval-charts { grid-template-columns: 1fr; }
  .eval-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 560px) {
  .eval-kpis, .bf-row-2 { grid-template-columns: 1fr; }
}
</style>
