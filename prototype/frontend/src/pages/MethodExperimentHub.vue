<script setup>
import InfoTip from '../components/InfoTip.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import {
  Play, Download, History, Clock3, Search, ShieldCheck, FlaskConical,
  BarChart3, SlidersHorizontal, FileJson, Plus, Trash2,
  Layers, Cpu, ArrowRight, ChevronDown, Check
} from 'lucide-vue-next'
import EChartBox from '../components/EChartBox.vue'
import InductionCreate from '../components/induction/InductionCreate.vue'
import InductionRuns from '../components/induction/InductionRuns.vue'
import InductionTaxonomy from '../components/induction/InductionTaxonomy.vue'
import InductionCompare from '../components/induction/InductionCompare.vue'
import { formatDateTime } from '../utils/format'
import { normalizeHandbookPayload } from '../utils/induction'

const props = defineProps({
  api: { type: Function, required: true },
})

// Persist only opaque UI navigation state (no comment content).
const NAV_KEY = 'jiaoyantai_lab_nav_v1'
function loadNavState() {
  try {
    return JSON.parse(sessionStorage.getItem(NAV_KEY) || '{}')
  } catch {
    return {}
  }
}
const savedNav = loadNavState()
const hubMode = ref(savedNav.hubMode === 'apply' ? 'apply' : 'build') // 'build' | 'apply'
const buildTab = ref(['create', 'runs', 'taxonomy', 'compare'].includes(savedNav.buildTab) ? savedNav.buildTab : 'create')
const activeTab = ref(['live', 'batch', 'eval'].includes(savedNav.activeTab) ? savedNav.activeTab : 'live')
const modeMenuOpen = ref(false)
const modeMenuRef = ref(null)

watch([hubMode, buildTab, activeTab], () => {
  try {
    sessionStorage.setItem(NAV_KEY, JSON.stringify({ hubMode: hubMode.value, buildTab: buildTab.value, activeTab: activeTab.value }))
  } catch {
    // Ignore storage errors
  }
})

function selectMode(mode) {
  hubMode.value = mode
  modeMenuOpen.value = false
}

function onDocClick(e) {
  if (modeMenuOpen.value && modeMenuRef.value && !modeMenuRef.value.contains(e.target)) {
    modeMenuOpen.value = false
  }
}

// ==================== BUILD MODE (9-ROUTE TAXONOMY INDUCTION) ====================
const inductionGroups = ref([])
const activeInductionGroupId = ref('')
const activeInductionRunId = ref('')
const inductionImportBusy = ref(false)
const inductionError = ref('')

const historyRows = shallowRef([])
let pollTimer
let generation = 0
let selection = 0
const finishedGroups = computed(() => historyRows.value.filter(g => !['queued', 'running'].includes(g.status) && !g.error))
const selectableGroups = computed(() => inductionGroups.value.length ? finishedGroups.value.map(g => inductionGroups.value.find(item => item.id === g.id) || { ...g, runs: [] }) : [])

async function selectInduction(id, runId = '') {
  const ticket = ++selection
  inductionError.value = ''
  inductionImportBusy.value = true
  try {
    let group = inductionGroups.value.find(g => g.id === id)
    if (!group) {
      const raw = await props.api(`/induction/groups/${id}`)
      if (ticket !== selection) return
      group = normalizeHandbookPayload(raw)
      group.persisted = true
      group.isLocalImport = raw.source === 'local-import'
      const revisions = new Map(raw.runs.map(r => [r.run_id, r.revisions]))
      for (const run of group.runs) run.versions.push(...(revisions.get(run.run_id) || []))
      inductionGroups.value = [group]
    }
    activeInductionGroupId.value = id
    activeInductionRunId.value = runId || group.runs.find(r => r.state === 'succeeded')?.run_id || ''
    return true
  } catch (e) {
    if (ticket === selection) inductionError.value = e.message
  } finally {
    if (ticket === selection) inductionImportBusy.value = false
  }
}

async function refreshInduction() {
  const ticket = ++generation
  clearTimeout(pollTimer)
  try {
    const { items } = await props.api('/induction/groups')
    if (ticket !== generation) return
    historyRows.value = items
    if (items.some(g => ['queued', 'running'].includes(g.status))) pollTimer = setTimeout(refreshInduction, 1500)
    await ensureSelected()
  } catch (e) {
    if (ticket === generation) inductionError.value = e.message
  }
}

async function ensureSelected() {
  if (!['taxonomy','compare'].includes(buildTab.value) || inductionImportBusy.value) return
  const group = finishedGroups.value.find(g => g.id === activeInductionGroupId.value) || finishedGroups.value[0]
  if (group && (group.id !== inductionGroups.value[0]?.id || group.id !== activeInductionGroupId.value)) await selectInduction(group.id)
}
watch(buildTab, ensureSelected)

async function handleImportHandbook(file) {
  if (inductionImportBusy.value) return
  inductionImportBusy.value = true
  inductionError.value = ''
  try {
    const raw = JSON.parse(await file.text())
    const { id } = await props.api('/induction/import', {
      method: 'POST', body: JSON.stringify({ ...raw, name: raw.name || file.name.replace(/\.json$/i, '') }),
    })
    await refreshInduction()
    if (await selectInduction(id)) buildTab.value = 'taxonomy'
  } catch (e) {
    inductionError.value = e.message || '导入手册 JSON 失败'
  } finally {
    inductionImportBusy.value = false
  }
}

function handlePlanCreated({ id }) {
  activeInductionGroupId.value = id
  activeInductionRunId.value = ''
  buildTab.value = 'runs'
  refreshInduction()
}

async function handleOpenTaxonomy({ groupId, runId }) {
  if (await selectInduction(groupId, runId)) buildTab.value = 'taxonomy'
}

async function cancelInduction(id) {
  try {
    await props.api(`/induction/groups/${id}/cancel`, { method: 'POST' })
    await refreshInduction()
  } catch (e) { inductionError.value = e.message }
}

async function handleSaveRevision({ groupId, runId, version }) {
  const run = inductionGroups.value.find(g => g.id === groupId)?.runs.find(r => r.run_id === runId)
  if (!run) throw new Error('请重新选择手册')
  const saved = await props.api(`/induction/groups/${groupId}/revisions/${runId}`, {
    method: 'POST', body: JSON.stringify(version),
  })
  run.versions.push(saved.version)
}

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
  const found = catalog.value?.methods?.find(m => m.id === id) || batchMethods.value.find(m => m.id === id)
  if (found?.name) return found.name
  return {
    'keyword-rules': '关键词与正则规则',
    'tfidf-linear-svc': 'TF-IDF + Linear SVC',
    'tfidf-logistic-regression': 'TF-IDF + 逻辑回归',
    'tfidf-complement-nb': 'TF-IDF + ComplementNB',
    'embedding-knn': '语义向量近邻匹配',
    'setfit-fewshot': 'SetFit 少样本分类',
    'llm-direct': '大模型直接提取',
    'llm-zero-shot': '大模型零样本提取',
    'llm-rag': '知识约束大模型 (RAG)',
    'llm-module': '课程知识约束大模型',
    'rules-llm-hybrid': '规则拆分 + 大模型分类',
  }[id] || id
}

function expStatusMeta(status) {
  return {
    blocked: { label: '待补齐前置条件', cls: 'pill-amber' },
    ready: { label: '就绪可运行', cls: 'pill-blue' },
    completed: { label: '已完成', cls: 'pill-green' },
    saved_pending_runner: { label: '已保存待运行', cls: 'pill-slate' },
  }[status] || { label: status || '已保存', cls: 'pill-slate' }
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
    batchMsg.value = `已保存实验档案 ${res.id}（状态：${expStatusMeta(res.status).label}）。`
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

// ==================== TAB 3: EVALUATION COMPARISON BOARD ====================
const evalData = ref(null)
const evalLoading = ref(false)

const FIVE_FAMILIES = [
  {
    key: 'rules',
    name: '规则方法',
    desc: '关键词、正则与否定/范围边界规则',
    cost: '很低 · 本地',
    match: m => m.id.includes('rule') || String(m.family || '').includes('规则'),
  },
  {
    key: 'ml',
    name: '传统机器学习',
    desc: '字符级 TF-IDF + SVM / 逻辑回归 / NB',
    cost: '很低 · 本地',
    match: m => m.id.includes('tfidf') || String(m.family || '').includes('传统'),
  },
  {
    key: 'embedding',
    name: '语义向量匹配',
    desc: '句向量近邻 / 原型相似度检索',
    cost: '较低 · 本地向量',
    match: m => m.id.includes('embed') || m.id.includes('knn') || String(m.family || '').includes('向量'),
  },
  {
    key: 'fewshot',
    name: '少样本学习',
    desc: 'SetFit 对比学习与小样本学习曲线',
    cost: '中等 · 本地训练',
    match: m => m.id.includes('setfit') || String(m.family || '').includes('少样本'),
  },
  {
    key: 'llm',
    name: '大模型及组合管线',
    desc: '零样本 / 课程知识约束 RAG / 规则+大模型',
    cost: '较高 · 远程 API',
    match: m => m.id.includes('llm') || m.remote || String(m.family || '').includes('大模型') || String(m.family || '').includes('组合'),
  },
]

const CORE_ROUTES = [
  { id: 'keyword-rules', name: '关键词规则', family: '规则方法', cost: '很低', matchIds: ['keyword-rules'] },
  { id: 'tfidf-linear-svc', name: 'TF-IDF + SVM', family: '传统机器学习', cost: '很低', matchIds: ['tfidf-linear-svc', 'tfidf-logistic-regression'] },
  { id: 'embedding-knn', name: '语义向量匹配', family: '语义向量', cost: '较低', matchIds: ['embedding-knn', 'bge-knn', 'sentence-knn'] },
  { id: 'llm-direct', name: '大模型直接提取', family: '大语言模型', cost: '较高', matchIds: ['llm-direct', 'llm-zero-shot'] },
  { id: 'llm-rag', name: '知识约束大模型', family: '混合 / RAG', cost: '较高', matchIds: ['llm-rag', 'llm-module', 'rules-llm-hybrid'] },
]

async function loadEval() {
  evalLoading.value = true
  try {
    const summary = await props.api('/workspace/eval-summary')
    const liveTelemetry = (liveRun.value?.results || []).filter(r => r.status === 'ok').map(result => {
      const items = (result.outputs || []).flatMap(output => output.items || [])
      const abstentions = items.filter(item => !item.knowledge_id || item.knowledge_id === 'ABSTAIN').length
      return {
        method: result.method,
        runs: 1,
        avg_ms: result.ms,
        preds: items.length,
        abstain_rate: items.length ? Math.round(abstentions * 1000 / items.length) / 10 : 0,
      }
    })
    const backendTelemetry = Array.isArray(summary.method_telemetry) ? summary.method_telemetry : []
    summary.method_telemetry = liveTelemetry.length ? liveTelemetry : backendTelemetry
    evalData.value = summary
  } catch (err) {
    liveError.value = err.message
  } finally {
    evalLoading.value = false
  }
}

const allRegisteredMethods = computed(() => {
  const map = new Map()
  for (const m of [...(catalog.value?.methods || []), ...(batchMethods.value || [])]) {
    if (m?.id && !map.has(m.id)) map.set(m.id, m)
  }
  return Array.from(map.values())
})

const familyCoverage = computed(() => {
  const list = allRegisteredMethods.value
  return FIVE_FAMILIES.map(f => {
    const matched = list.filter(f.match)
    const hasLocal = matched.some(m => !m.remote && !String(m.status || '').includes('待'))
    const hasRemote = matched.some(m => m.remote)
    let badge = '待接入验证'
    let badgeCls = 'pill-slate'
    if (hasLocal) { badge = '本地已接入'; badgeCls = 'pill-green' }
    else if (hasRemote) { badge = 'API 待授权'; badgeCls = 'pill-amber' }
    else if (matched.length) { badge = '待模型环境'; badgeCls = 'pill-blue' }
    return { ...f, count: matched.length, badge, badgeCls, names: matched.map(m => m.name) }
  })
})

// Combine backend formal_matrix (when gold standard exists) with real telemetry for the 5 core routes
const benchmarkRows = computed(() => {
  const formalList = Array.isArray(evalData.value?.formal_matrix) ? evalData.value.formal_matrix : []
  const formalById = new Map(formalList.map(r => [r.method_id || r.method, r]))
  const telemetryList = evalData.value?.method_telemetry || []
  const telemetryById = new Map(telemetryList.map(t => [t.method, t]))
  const formalReady = Boolean(evalData.value?.formal_metrics_available && formalList.length)

  const rows = CORE_ROUTES.map(route => {
    const f = route.matchIds.map(id => formalById.get(id)).find(Boolean) || null
    const t = route.matchIds.map(id => telemetryById.get(id)).find(Boolean) || null
    return {
      id: route.id,
      name: f?.method_name || route.name,
      family: f?.family || route.family,
      cost: f?.cost_level || route.cost,
      issue_f1: formalReady && f?.issue_f1 != null ? Number(f.issue_f1) : null,
      knowledge_acc: formalReady && f?.knowledge_acc != null ? Number(f.knowledge_acc) : null,
      behavior_acc: formalReady && f?.behavior_acc != null ? Number(f.behavior_acc) : null,
      deduction_acc: formalReady && f?.deduction_acc != null ? Number(f.deduction_acc) : null,
      runs: t?.runs ?? f?.runs ?? 0,
      avg_ms: t?.avg_ms ?? f?.avg_ms ?? null,
      preds: t?.preds ?? f?.preds ?? null,
      abstain_rate: t?.abstain_rate ?? f?.abstain_rate ?? null,
      formalReady,
    }
  })

  // Append any extra telemetry methods from current live run not already in CORE_ROUTES
  const coveredIds = new Set(CORE_ROUTES.flatMap(r => r.matchIds))
  for (const t of telemetryList) {
    if (coveredIds.has(t.method)) continue
    rows.push({
      id: t.method,
      name: methodLabel(t.method),
      family: catalog.value?.methods?.find(m => m.id === t.method)?.family || '对照路线',
      cost: t.method.includes('llm') ? '较高' : '很低',
      issue_f1: null,
      knowledge_acc: null,
      behavior_acc: null,
      deduction_acc: null,
      runs: t.runs,
      avg_ms: t.avg_ms,
      preds: t.preds,
      abstain_rate: t.abstain_rate,
      formalReady: false,
    })
  }
  return rows
})

// ECharts Heatmap for 4 Thesis Core Metrics x 5 Representative Methods
const heatmapOption = computed(() => {
  const cols = ['问题识别 F1', '知识点准确率', '错误表现准确率', '扣分关系准确率']
  const rows = benchmarkRows.value.slice(0, 5)
  const yLabels = rows.map(r => r.name)
  const formalReady = rows.some(r => r.issue_f1 != null)

  const data = []
  rows.forEach((r, y) => {
    const vals = [r.issue_f1, r.knowledge_acc, r.behavior_acc, r.deduction_acc]
    vals.forEach((v, x) => {
      data.push([x, y, v == null ? -1 : v])
    })
  })

  return {
    tooltip: {
      position: 'top',
      formatter: params => {
        const [x, y, v] = params.data
        const row = rows[y]
        if (v < 0) {
          return `<b>${row.name}</b> · ${cols[x]}<br/>状态：缺少独立人工参考集`
        }
        return `<b>${row.name}</b> · ${cols[x]}<br/>实测得分：<b>${v}%</b>`
      },
    },
    grid: { left: 108, right: 18, top: 14, bottom: 48 },
    xAxis: {
      type: 'category',
      data: cols,
      splitArea: { show: false },
      axisLine: { lineStyle: { color: '#dce6f2' } },
      axisTick: { show: false },
      axisLabel: { color: '#334155', fontSize: 11, interval: 0 },
    },
    yAxis: {
      type: 'category',
      data: yLabels,
      inverse: true,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#0f172a', fontSize: 11.5, fontWeight: 600 },
    },
    visualMap: formalReady
      ? {
          min: 50,
          max: 100,
          calculable: false,
          orient: 'horizontal',
          left: 'center',
          bottom: 0,
          itemWidth: 12,
          itemHeight: 120,
          text: ['100%', '50%'],
          textStyle: { fontSize: 11, color: '#64748b' },
          inRange: { color: ['#dbeafe', '#60a5fa', '#2563eb', '#0f766e'] },
        }
      : {
          show: false,
          pieces: [{ min: -2, max: 0, color: '#f1f5f9' }],
        },
    series: [{
      name: '评测矩阵',
      type: 'heatmap',
      data,
      itemStyle: {
        borderRadius: 6,
        borderColor: '#ffffff',
        borderWidth: 4,
      },
      label: {
        show: true,
        fontSize: 11.5,
        fontWeight: 600,
        formatter: p => (p.data[2] < 0 ? '待金标' : `${p.data[2]}%`),
        color: p => (p.data[2] < 0 ? '#94a3b8' : p.data[2] >= 80 ? '#ffffff' : '#0f172a'),
      },
    }],
  }
})

const latencyOption = computed(() => {
  const list = evalData.value?.method_telemetry || []
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: params => {
        const p = params[0]
        const item = list[p.dataIndex]
        if (!item) return ''
        return `<b>${methodLabel(item.method)}</b><br/>平均耗时：${item.avg_ms} ms<br/>预测片段：${item.preds} 项<br/>知识弃权率：${item.abstain_rate}%`
      },
    },
    grid: { left: 132, right: 56, top: 14, bottom: 28 },
    xAxis: {
      type: 'value',
      name: 'ms',
      nameTextStyle: { color: '#94a3b8', fontSize: 11 },
      splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } },
      axisLabel: { color: '#64748b', fontSize: 11 },
    },
    yAxis: {
      type: 'category',
      data: list.map(x => methodLabel(x.method)),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#334155', fontSize: 11.5 },
    },
    series: [{
      type: 'bar',
      barMaxWidth: 20,
      itemStyle: { color: '#2563eb', borderRadius: [0, 5, 5, 0] },
      data: list.map(x => x.avg_ms),
      label: { show: true, position: 'right', fontSize: 11, color: '#1e3a8a', formatter: '{c} ms' },
    }],
  }
})

const totalDecisions = computed(() => {
  const td = evalData.value?.teacher_decisions || {}
  return Number(td.confirmed || 0) + Number(td.excluded || 0)
})

onMounted(async () => {
  document.addEventListener('click', onDocClick)
  await Promise.all([loadLabCatalog(), loadBatch(), loadEval(), refreshInduction()])
})

onBeforeUnmount(() => {
  document.removeEventListener('click', onDocClick)
  generation++
  selection++
  clearTimeout(pollTimer)
})
</script>

<template>
  <div class="lab-hub">
    <!-- Top Hub Mode & Tab Switcher -->
    <section class="card hub-bar">
      <div ref="modeMenuRef" class="hb-left mode-wrap">
        <span class="hb-ico"><FlaskConical :size="17" /></span>
        <button
          id="lab-mode-trigger"
          type="button"
          class="mode-btn"
          aria-haspopup="menu"
          :aria-expanded="modeMenuOpen"
          @click="modeMenuOpen = !modeMenuOpen"
        >
          <strong class="hb-title">{{ hubMode === 'build' ? '构建分类体系' : '应用已有体系' }}</strong>
          <ChevronDown :size="15" class="mode-caret" :class="{ open: modeMenuOpen }" />
        </button>
        <div v-if="modeMenuOpen" class="card mode-dropdown" role="menu">
          <button
            type="button"
            class="md-item"
            :class="{ active: hubMode === 'build' }"
            role="menuitem"
            @click="selectMode('build')"
          >
            <div class="md-text">
              <b>构建分类体系</b>
              <span>从评语发现候选类别与标准</span>
            </div>
            <Check v-if="hubMode === 'build'" :size="14" color="#2563eb" />
          </button>
          <button
            type="button"
            class="md-item"
            :class="{ active: hubMode === 'apply' }"
            role="menuitem"
            @click="selectMode('apply')"
          >
            <div class="md-text">
              <b>应用已有体系</b>
              <span>按固定标准抽取并对比评测</span>
            </div>
            <Check v-if="hubMode === 'apply'" :size="14" color="#2563eb" />
          </button>
        </div>
      </div>

      <div v-if="hubMode === 'build'" class="seg-tabs">
        <button type="button" class="seg-tab" :class="{ active: buildTab === 'create' }" @click="buildTab = 'create'">
          新建实验
        </button>
        <button type="button" class="seg-tab" :class="{ active: buildTab === 'runs' }" @click="buildTab = 'runs'">
          运行记录
        </button>
        <button type="button" class="seg-tab" :class="{ active: buildTab === 'taxonomy' }" @click="buildTab = 'taxonomy'">
          候选体系
        </button>
        <button type="button" class="seg-tab" :class="{ active: buildTab === 'compare' }" @click="buildTab = 'compare'">
          评价与对比
        </button>
      </div>

      <div v-else class="seg-tabs">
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

    <!-- ==================== MODE 1: BUILD TAXONOMY (9 ROUTES) ==================== -->
    <template v-if="hubMode === 'build'">
      <div v-if="inductionError" class="alert-box alert-error">
        <span>{{ inductionError }}</span>
        <button type="button" class="btn btn-sm" @click="inductionError = ''">关闭</button>
      </div>

      <InductionCreate
        v-if="buildTab === 'create'"
        :api="api"
        @import-file="handleImportHandbook"
        @plan-created="handlePlanCreated"
      />
      <InductionRuns
        v-else-if="buildTab === 'runs'"
        :groups="historyRows"
        @refresh="refreshInduction"
        @cancel="cancelInduction"
        :active-group-id="activeInductionGroupId"
        @import-file="handleImportHandbook"
        @open-taxonomy="handleOpenTaxonomy"
        @go-create="buildTab = 'create'"
      />
      <InductionTaxonomy
        :key="activeInductionGroupId"
        v-else-if="buildTab === 'taxonomy'"
        :groups="selectableGroups"
        :api="api"
        :active-group-id="activeInductionGroupId"
        :active-run-id="activeInductionRunId"
        :import-busy="inductionImportBusy"
        @select-group="selectInduction"
        @select-run="id => activeInductionRunId = id"
        @import-file="handleImportHandbook"
        :save-revision="handleSaveRevision"
        @go-create="buildTab = 'create'"
      />
      <InductionCompare
        :key="activeInductionGroupId"
        v-else
        :groups="selectableGroups"
        :api="api"
        :active-group-id="activeInductionGroupId"
        @select-group="selectInduction"
        @open-taxonomy="handleOpenTaxonomy"
        @go-create="buildTab = 'create'"
      />
    </template>

    <!-- ==================== MODE 2: APPLY EXISTING TAXONOMY ==================== -->
    <template v-else>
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
              <span class="card-sub">示例</span>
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
              <Plus :size="13" /> 添加评语（最多 5 条）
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
                  {{ formatDateTime(h.created_at) }} · {{ h.count }}条 · {{ h.methods.map(methodLabel).join('、') }}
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
              <span>同意将测试文本发送至外部 GPT 接口并保存原始响应（按量计费）</span>
            </label>
            <div v-else class="safe-note"><ShieldCheck :size="14" color="#059669" /> 本地运行</div>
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
              {{ liveRun.spec?.version }} · 整批耗时 {{ liveRun.wall_ms }} ms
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
              <div v-if="!output.items.length" class="card-sub" style="padding:6px 0">未抽取到问题</div>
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
            <h3 class="card-title"><SlidersHorizontal :size="15" color="#2563eb" /> 新建批量实验</h3>
          </div>
          <div class="bf-stack">
            <div>
              <label class="f-lbl">实验名称 *</label>
              <input ref="nameInput" v-model="expName" class="input" style="width:100%" placeholder="例如：Word 作业分类对比" />
            </div>
            <div class="bf-row-2">
              <div>
                <label class="f-lbl">已批准分类标准版本</label>
                <select v-model="expTax" class="select" style="width:100%" aria-label="已批准分类标准">
                  <option value="">请选择分类标准</option>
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
          <div v-if="!experiments.length" class="empty-box">暂无实验档案<button type="button"  class="link-btn" @click="$refs.nameInput.focus()">填写实验名称</button></div>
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
                <span class="pill" :class="expStatusMeta(e.status).cls">{{ expStatusMeta(e.status).label }}</span>
              </div>
              <div class="card-sub num">{{ e.id }} · 种子 {{ e.random_seed }} · {{ e.methods.map(methodLabel).join('、') }} · 运行 {{ e.runs?.length || 0 }} 次</div>
            </button>
          </div>

          <div v-if="activeExp" class="preflight-box preflight">
            <div class="pf-title">预检状态：<b>{{ activeExp.name }}</b></div>
            <div v-if="activeExp.preflight?.blockers?.length" class="alert-box alert-error" style="margin:8px 0">
              阻塞条件：{{ activeExp.preflight.blockers.join('；') }}
            </div>
            <div v-if="activeExp.preflight?.score_blockers?.length" class="alert-box alert-warn" style="margin:8px 0">
              暂不能评分：{{ activeExp.preflight.score_blockers.join('；') }}
            </div>

            <div v-if="activeExp.preflight?.configuration_valid" class="method-run-input">
              <div class="pf-sub">本地批量分类</div>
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
        <!-- Top 4 Eval KPI Cards -->
        <div class="eval-kpis">
          <div class="card card-pad">
            <div class="card-sub">全量基线评语数</div>
            <div class="ek-val num">{{ evalData.base_record_count }} <small>条</small></div>
          </div>
          <div class="card card-pad">
            <div class="card-sub">五大路线已注册方法</div>
            <div class="ek-val num">{{ allRegisteredMethods.length }} <small>种</small></div>
          </div>
          <div class="card card-pad">
            <div class="card-sub">已留档实验室运行</div>
            <div class="ek-val num">{{ evalData.lab_run_count }} <small>次</small></div>
          </div>
          <div class="card card-pad">
            <div class="card-sub">累计教师人工核验决策</div>
            <div class="ek-val num">{{ totalDecisions }} <small>条</small></div>
            <div class="card-sub num">确认 {{ evalData.teacher_decisions?.confirmed || 0 }} · 排除 {{ evalData.teacher_decisions?.excluded || 0 }}</div>
          </div>
        </div>

        <!-- 5 Method Families Coverage Strip -->
        <section class="card card-pad">
          <div class="card-head" style="margin-bottom:10px">
            <h3 class="card-title"><Layers :size="15" color="#2563eb" /> 五大方法家族覆盖总览</h3>
          </div>
          <div class="fam-overview-grid">
            <div v-for="f in familyCoverage" :key="f.key" class="fo-card">
              <div class="fo-top">
                <b>{{ f.name }}</b>
                <span class="pill" :class="f.badgeCls">{{ f.badge }}</span>
              </div>
              <div class="fo-desc">{{ f.desc }}</div>
              <div class="fo-foot num">
                <span>已登记 {{ f.count }} 项</span>
                <span>{{ f.cost }}</span>
              </div>
            </div>
          </div>
        </section>

        <!-- Dual-Column High-Density BI Charts -->
        <div class="eval-charts">
          <section class="card card-pad">
            <div class="card-head">
              <div>
                <h3 class="card-title"><BarChart3 :size="15" color="#2563eb" /> 分类效果对比<InfoTip label="评分条件">{{ evalData.reference_set?.message || '准确率和 F1 需要独立人工参考集。' }}</InfoTip></h3>
              </div>
              <span class="pill" :class="evalData.formal_metrics_available ? 'pill-green' : 'pill-slate'">
                {{ evalData.formal_metrics_available ? '参考集就绪' : '待导入参考集' }}
              </span>
            </div>
            <EChartBox :option="heatmapOption" height="268px" />
          </section>

          <section class="card card-pad">
            <div class="card-head">
              <div>
                <h3 class="card-title"><Clock3 :size="15" color="#0ea5e9" /> 各方法实测耗时对比</h3>
              </div>
              <span class="pill pill-blue num">{{ evalData.method_telemetry.length }} 条实测</span>
            </div>
            <EChartBox v-if="evalData.method_telemetry.length" :option="latencyOption" height="268px" />
            <div v-else class="empty-box empty-action">
              <Cpu :size="26" color="#94a3b8" />
              <p>暂无耗时记录</p>
              <button type="button" class="btn btn-soft btn-sm" @click="activeTab = 'live'">
                打开实时对照 <ArrowRight :size="13" />
              </button>
            </div>
          </section>
        </div>

        <!-- Unified Thesis Benchmark & Telemetry Matrix Table -->
        <section class="card card-pad">
          <div class="card-head">
            <div>
              <h3 class="card-title"><span class="title-dot teal"></span> 各方法实测耗时与弃权率明细表</h3>
            </div>
            <span class="pill pill-blue">统一评测协议</span>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>方法路线</th>
                  <th>方法家族</th>
                  <th>问题识别 F1</th>
                  <th>知识点准确率</th>
                  <th>错误表现准确率</th>
                  <th>扣分关系准确率</th>
                  <th>实测耗时</th>
                  <th>知识弃权率</th>
                  <th>处理成本</th>
                  <th>正式状态</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in benchmarkRows" :key="r.id">
                  <td><b>{{ r.name }}</b></td>
                  <td><span class="card-sub">{{ r.family }}</span></td>
                  <td class="num">{{ r.issue_f1 != null ? `${r.issue_f1}%` : '待金标' }}</td>
                  <td class="num">{{ r.knowledge_acc != null ? `${r.knowledge_acc}%` : '待金标' }}</td>
                  <td class="num">{{ r.behavior_acc != null ? `${r.behavior_acc}%` : '待金标' }}</td>
                  <td class="num">{{ r.deduction_acc != null ? `${r.deduction_acc}%` : '待金标' }}</td>
                  <td class="num">{{ r.avg_ms != null ? `${r.avg_ms} ms` : '—' }}</td>
                  <td class="num">
                    <span v-if="r.abstain_rate != null" class="pill" :class="r.abstain_rate > 50 ? 'pill-amber' : 'pill-green'">
                      {{ r.abstain_rate }}%
                    </span>
                    <span v-else class="card-sub">—</span>
                  </td>
                  <td>
                    <span class="pill" :class="r.cost === '很低' ? 'pill-green' : r.cost === '较低' ? 'pill-blue' : 'pill-amber'">
                      {{ r.cost }}
                    </span>
                  </td>
                  <td>
                    <span class="pill" :class="r.formalReady ? 'pill-green' : r.avg_ms != null ? 'pill-blue' : 'pill-slate'">
                      {{ r.formalReady ? '已正式评测' : r.avg_ms != null ? '已工程实测' : '待运行/待金标' }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </div>

    </template>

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
.hb-ico { width: 34px; height: 34px; border-radius: 9px; background: var(--primary-soft); color: var(--primary); display: grid; place-items: center; flex: none; }
.hb-title { display: block; font-size: 15px; font-weight: 700; color: var(--ink); }
.mode-wrap { position: relative; }
.mode-btn {
  display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px; border-radius: 7px;
  border: 1px solid transparent; background: transparent; transition: background 0.15s, border-color 0.15s;
}
.mode-btn:hover { background: var(--surface-subtle); border-color: var(--border); }
.mode-caret { color: var(--muted); transition: transform 0.15s; }
.mode-caret.open { transform: rotate(180deg); }
.mode-dropdown {
  position: absolute; left: 0; top: calc(100% + 8px); width: 256px; padding: 6px;
  box-shadow: var(--shadow-md); z-index: 45; display: flex; flex-direction: column; gap: 2px;
}
.md-item {
  width: 100%; border: none; background: transparent; border-radius: 7px; padding: 9px 10px;
  display: flex; align-items: center; justify-content: space-between; gap: 8px; text-align: left;
}
.md-item:hover { background: var(--surface-hover); }
.md-item.active { background: var(--primary-soft); }
.md-text { display: flex; flex-direction: column; gap: 2px; }
.md-text b { font-size: 13.5px; color: var(--ink); }
.md-item.active .md-text b { color: var(--primary); }
.md-text span { font-size: 11.5px; color: var(--muted); }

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
.hist-select select { max-width: 240px; }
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
.tab-eval { display: flex; flex-direction: column; gap: 14px; }
.eval-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.ek-val { font-size: 24px; font-weight: 800; color: var(--ink); margin-top: 4px; }
.ek-val small { font-size: 12px; font-weight: 500; color: var(--muted); }

.fam-overview-grid { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; }
.fo-card {
  border: 1px solid var(--border); border-radius: 9px; padding: 11px 12px;
  background: var(--surface-subtle); display: flex; flex-direction: column; gap: 6px;
}
.fo-top { display: flex; align-items: center; justify-content: space-between; gap: 6px; font-size: 13px; color: var(--ink); }
.fo-desc { font-size: 11.5px; color: var(--muted); line-height: 1.45; flex: 1; }
.fo-foot { display: flex; align-items: center; justify-content: space-between; gap: 6px; font-size: 11px; color: var(--ink-2); padding-top: 5px; border-top: 1px dashed #e2e8f0; }

.eval-charts { display: grid; grid-template-columns: 1.12fr 1fr; gap: 14px; }
.empty-action { padding: 48px 18px; display: flex; flex-direction: column; align-items: center; gap: 10px; }
.empty-action p { margin: 0; max-width: 300px; line-height: 1.5; }
.json-pre { background: #0f172a; color: #e2e8f0; padding: 14px; border-radius: 8px; font-size: 12px; overflow: auto; margin: 0; line-height: 1.55; }

@media (max-width: 1200px) {
  .fam-overview-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 1024px) {
  .live-setup, .batch-grid, .eval-charts { grid-template-columns: 1fr; }
  .eval-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
  .fam-overview-grid, .eval-kpis, .bf-row-2 { grid-template-columns: 1fr; }
  .hub-bar > .seg-tabs { width: 100%; display: grid; grid-template-columns: repeat(auto-fit, minmax(96px, 1fr)); }
  .hub-bar > .seg-tabs .seg-tab { padding: 6px 3px; white-space: nowrap; }
}
</style>
