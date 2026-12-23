<script setup>
import InfoTip from '../components/InfoTip.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import {
  Play, Download, History, Clock3, Search, ShieldCheck, FlaskConical,
  BarChart3, SlidersHorizontal, FileJson, Plus, Trash2,
  ChevronDown, Check
} from 'lucide-vue-next'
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

const taxonomyTarget = ref(null)
async function handleOpenTaxonomy(target) {
  if (await selectInduction(target.groupId, target.runId)) {
    taxonomyTarget.value = target
    buildTab.value = 'taxonomy'
  }
}
watch(buildTab, tab => { if (tab !== 'taxonomy') taxonomyTarget.value = null })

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
const selectedMethods = ref(['keyword-rules'])
const mainMethods = ['keyword-rules', 'llm-direct', 'llm-module']
const liveTask = computed(() => inputMode.value === 'synthetic' ? synthTask.value : 'full')
watch(liveTask, task => {
  if (task === 'full') selectedMethods.value = selectedMethods.value.filter(id => mainMethods.includes(id))
})
const consent = ref(false)
const customRows = ref([
  { id: 'U1', module: 'Word', text: '未插入自动目录，标题没有居中，正文页码未从1开始，合计扣2分。' },
])
watch([inputMode, synthTask, selectedMethods, selectedIds, customRows], () => { consent.value = false }, { deep: true })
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
    if (liveTask.value === 'full' && !mainMethods.includes(m.id)) continue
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
  for (const c of liveRun.value?.spec?.categories || []) m.set(c.id, c)
  return m
})
const behLookup = computed(() => {
  const m = new Map()
  for (const b of liveRun.value?.spec?.behaviors || []) m.set(b.id, b.name)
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
    ready_unscored: { label: '可运行', cls: 'pill-blue' },
    configured: { label: '已配置', cls: 'pill-blue' },
    predictions_generated_no_reference: { label: '已有预测', cls: 'pill-green' },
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
  customRows.value.forEach((row, i) => { row.id = 'U' + (i + 1) })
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
    liveError.value = '请启用云端抽取'
    return
  }
  const payload = {
    task: liveTask.value,
    taxonomy_version: catalog.value.version,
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
    consent.value = false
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

function exportRun(run) {
  const blob = new Blob([JSON.stringify(run, null, 2)], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `lab-run-${run.id.slice(0, 10)}.json`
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
const batchTask = ref('full')
const batchSource = ref('local')
const batchInput = ref(null)
const fullMethods = ref(['keyword-rules'])
const fullConsent = ref(false)
const external = computed(() => fullMethods.value.some(id => id !== 'keyword-rules'))
watch([batchSource, batchInput, fullMethods], () => {
  fullConsent.value = false
  if (batchSource.value === 'local' && external.value) fullMethods.value = ['keyword-rules']
}, { deep: true })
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
    batchMethods.value = (m.items || []).filter(m => m.id === 'keyword-rules' || m.id.startsWith('tfidf-') || m.id === 'majority-ensemble')
    taxVersions.value = (m.taxonomy_versions || []).filter(t => t.version === '1.0')
    expTax.value = taxVersions.value[0]?.version || ''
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
    const experimentId = activeExp.value.id
    const training_samples = await readJsonl(trainFile.value)
    const prediction_samples = await readJsonl(predictFile.value)
    const rules = rulesFile.value ? JSON.parse(await rulesFile.value.text()) : null
    const res = await props.api(`/experiments/${encodeURIComponent(experimentId)}/run`, {
      method: 'POST',
      body: JSON.stringify({ training_samples, prediction_samples, rules, repeats: Number(repeats.value) }),
    })
    batchMsg.value = `本地运行已完成（${res.id}），已保存预测。`
    await loadBatch()
    activeExp.value = experiments.value.find(x => x.id === experimentId)
  } catch (err) {
    batchError.value = err.message
  } finally {
    batchBusy.value = false
  }
}

// ==================== TAB 3: EVALUATION COMPARISON BOARD ====================
const evalData = ref(null)
const evalLoading = ref(false)

const report = shallowRef(null)
const evalError = ref('')
const fixedRuns = computed(() => evalData.value?.fixed_runs || [])
const sources = { local: '脱敏库', synthetic: '合成样例', custom: '自备评语' }
const percent = v => v == null ? '—' : (100 * v).toFixed(1) + '%'
let evalTicket = 0

async function loadEval(id = report.value?.id) {
  const ticket = ++evalTicket
  evalLoading.value = true
  evalError.value = ''
  try {
    const summary = await props.api('/workspace/eval-summary')
    if (ticket !== evalTicket) return
    evalData.value = summary
    const rid = id || fixedRuns.value[0]?.id
    if (rid && report.value?.id !== rid) {
      const saved = await props.api('/fixed-eval/runs/' + encodeURIComponent(rid))
      if (ticket === evalTicket) report.value = saved
    }
  } catch (err) {
    if (ticket === evalTicket) evalError.value = err.message
  } finally {
    if (ticket === evalTicket) evalLoading.value = false
  }
}

async function runFull() {
  batchBusy.value = true
  batchMsg.value = batchError.value = ''
  try {
    const config = { name: expName.value, taxonomy_version: expTax.value, random_seed: expSeed.value,
      methods: [...fullMethods.value], source: batchSource.value, consent: fullConsent.value }
    if (config.source === 'custom') config.rows = await readJsonl(batchInput.value)
    const result = await props.api('/fixed-eval/runs', { method: 'POST', body: JSON.stringify(config) })
    report.value = result
    activeTab.value = 'eval'
    await loadEval(result.id)
  } catch (err) {
    batchError.value = err.message
  } finally {
    batchBusy.value = false
    fullConsent.value = false
  }
}

function inspectRun() {
  liveRun.value = report.value
  activeResultRow.value = liveRun.value.inputs[0]
  activeTab.value = 'live'
  nextTick(() => resultsAnchor.value?.scrollIntoView({ block: 'start' }))
}

watch([batchTask, expSeed, expTax], () => { fullConsent.value = false })
watch(() => activeExp.value?.id, () => { trainFile.value = predictFile.value = rulesFile.value = null })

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
        @open-compare="async id => { if (await selectInduction(id)) buildTab = 'compare' }"
        @go-create="buildTab = 'create'"
      />
      <InductionTaxonomy
        :key="activeInductionGroupId"
        v-else-if="buildTab === 'taxonomy'"
        :groups="selectableGroups"
        :api="api"
        :active-group-id="activeInductionGroupId"
        :active-run-id="activeInductionRunId"
        :initial-target="taxonomyTarget"
        @plan-created="handlePlanCreated"
        :import-busy="inductionImportBusy"
        @select-group="selectInduction"
        @select-run="id => activeInductionRunId = id"
        @import-file="handleImportHandbook"
        :save-revision="handleSaveRevision"
        @go-create="buildTab = 'create'"
      />
      <InductionCompare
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
              <button type="button" class="seg-tab" :class="{ active: inputMode === 'local' }" @click="switchInputMode('local')">脱敏库</button>
              <button type="button" class="seg-tab" :class="{ active: inputMode === 'synthetic' }" @click="switchInputMode('synthetic')">合成样例</button>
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
                <button type="button" class="seg-tab" :class="{ active: synthTask === 'single' }" @click="synthTask = 'single'; selectedIds = [catalog.examples.single[0].id]">单事项</button>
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
            <h3 class="card-title"><span class="title-dot cyan"></span>{{ liveTask === 'full' ? '完整评语' : '单事项' }} · {{ catalog.version }} 正式冻结稿<InfoTip label="任务口径">完整评语同时拆分和分类；单事项只对已拆好的片段分类。实时运行不计分。</InfoTip></h3>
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
            <div v-if="liveTask === 'single' && catalog.training_coverage" class="card-sub">监督训练覆盖 {{ catalog.training_coverage.covered }} / {{ catalog.training_coverage.total }} 节点 <InfoTip label="监督训练范围">合成训练样例仅覆盖 {{ catalog.training_coverage.knowledge_ids.join('、') }}，不代表全部节点。</InfoTip></div>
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
              <span>云端抽取</span>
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
              {{ liveRun.task === 'single' ? '单事项' : '完整评语' }} · {{ sources[liveRun.source] }} · {{ liveRun.spec?.version }} · {{ liveRun.wall_ms }} ms
            </span>
          </div>
          <div class="res-ops">
            <button type="button" class="btn btn-sm" @click="jsonModalData = liveRun"><FileJson :size="14" /> 查看档案 JSON</button>
            <button id="lab-export" type="button" class="btn btn-soft btn-sm" @click="exportRun(liveRun)"><Download :size="14" /> 导出 JSON</button>
          </div>
        </div>

        <select v-if="liveRun.inputs.length > 10" v-model="activeResultRow" class="select" aria-label="回查评语">
          <option v-for="inp in liveRun.inputs" :key="inp.id" :value="inp">{{ inp.module }} · {{ inp.id }}</option>
        </select>
        <div v-else class="row-switcher">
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
            <div v-if="result.meta?.training_coverage" class="card-sub">训练覆盖 {{ result.meta.training_coverage.covered }} / {{ result.meta.training_coverage.total }} 节点</div>
            <div v-if="result.status !== 'ok' && !output" class="alert-box alert-error" style="margin-bottom:8px">{{ result.error || '未返回本条结果' }}</div>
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
                  <span v-else class="pill pill-amber">{{ it.group || '未定位' }}</span>
                </div>
                <div class="ci-sub">{{ [it.issue_status, it.evidence_precision, it.optional_detail, it.scope].filter(Boolean).join(' · ') }}</div>
                <div class="ci-kv">
                  <span>表现：</span>
                  <b v-if="it.manifestation_id">{{ it.manifestation_id }} {{ behLookup.get(it.manifestation_id) || '' }}</b>
                  <span v-else class="pill pill-slate">未知</span>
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
      <span v-if="!taxVersions.length && !batchError" role="status" class="card-sub">读取正式冻结稿…</span>
      <div v-if="batchError" class="alert-box alert-error">{{ batchError }}</div>
      <div v-if="batchMsg" class="alert-box alert-success">{{ batchMsg }}</div>

      <div class="batch-grid">
        <section class="card card-pad">
          <div class="card-head">
            <h3 class="card-title"><SlidersHorizontal :size="15" color="#2563eb" /> 批量实验</h3>
            <div class="seg-tabs">
              <button v-for="task in ['full','single']" :key="task" class="seg-tab" :class="{active:batchTask === task}" :disabled="batchBusy" @click="batchTask = task; batchError = batchMsg = ''">{{ task === 'full' ? '完整评语' : '单事项' }}</button>
            </div>
          </div>
          <div class="bf-stack">
            <div>
              <label class="f-lbl">实验名称 *</label>
              <input ref="nameInput" v-model="expName" class="input" style="width:100%" placeholder="例如：Word 作业分类对比" />
            </div>
            <div class="bf-row-2">
              <div>
                <label class="f-lbl" for="batch-standard">分类标准</label>
                <select id="batch-standard" v-model="expTax" class="select" style="width:100%">
                  <option v-for="t in taxVersions" :key="t.version" :value="t.version">{{ t.version }} 正式冻结稿</option>
                </select>
              </div>
              <label v-if="batchTask === 'full'" class="f-lbl">来源
                <select v-model="batchSource" class="select">
                  <option v-for="(name, key) in sources" :key="key" :value="key">{{ name }}</option>
                </select>
              </label>
              <div v-else>
                <label class="f-lbl">数据划分方式</label>
                <select v-model="expSplit" class="select" style="width:100%" aria-label="数据划分方式">
                  <option value="fixed_test">固定分区 · 查重</option>
                  <option value="near_duplicate_group">近重复组隔离</option>
                </select>
              </div>
            </div>
            <label v-if="batchTask === 'single' || batchSource !== 'synthetic'" class="f-lbl">随机种子
              <input v-model.number="expSeed" type="number" min="0" class="input" style="width:140px" />
            </label>
            <template v-if="batchTask === 'full'">
              <div v-if="batchSource === 'custom'">
                <b>评语 JSONL</b> <InfoTip label="文件格式">每行含 id、module、text，可指定 split 为 development 或 holdout。留出区可逐条附 items 数组：start、end、evidence、knowledge_id、issue_status、manifestation_id、evidence_precision、deduction_group_id。无事项填 []；无参考则省略 items。</InfoTip>
                <input type="file" aria-label="评语 JSONL" @change="batchInput = $event.target.files[0]" />
              </div>
              <div class="card-sub">{{ batchSource === 'synthetic' ? '合成样例 · 仅试运行' : '分组留出 · 开发性对照' }} <InfoTip label="分区规则">未指定分区时按种子留出约 20% 的组。标准化文本、二字组相似度 ≥ 0.8、相同 comment_id 或 duplicate_group 均须同区。脱敏库已参与开发。仅留出文本进入方法。</InfoTip></div>
              <div class="fam-chips">
                <label v-for="id in mainMethods" :key="id" class="m-chip" :class="{active:fullMethods.includes(id)}">
                  <input v-model="fullMethods" type="checkbox" :value="id" :disabled="batchSource === 'local' && id !== 'keyword-rules'" />{{ methodLabel(id) }}
                </label>
              </div>
              <label v-if="external" class="consent-check"><input v-model="fullConsent" type="checkbox" />云端抽取（最多 5 条）</label>
              <button class="btn btn-primary" :disabled="batchBusy || !fullMethods.length || !expTax || (external && !fullConsent)" @click="runFull">{{ batchBusy ? '执行中…' : '运行完整评语对照' }}</button>
            </template>
            <template v-else>
            <div>
              <label class="f-lbl">单事项分类</label>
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
            <button type="button" class="btn btn-primary" :disabled="!expTax || batchBusy" @click="saveExperiment">保存并检查前置条件</button>
            </template>
          </div>
        </section>

        <section v-if="batchTask === 'full'" class="card card-pad">
          <div class="card-head"><h3 class="card-title">运行记录 · {{ fixedRuns.length }}</h3></div>
          <div v-if="evalError" class="alert-box alert-error">{{ evalError }}</div>
          <div v-else-if="!fixedRuns.length" class="empty-box">暂无完整评语记录 <button class="link-btn" @click="$refs.nameInput.focus()">填写实验名称</button></div>
          <div v-else class="exp-list">
            <button v-for="r in fixedRuns" :key="r.id" class="exp-row" @click="activeTab = 'eval'; loadEval(r.id)">
              <div class="er-top"><b>{{ r.name }}</b><span>{{ r.complete_count }}/{{ r.methods.length }} 方法完成</span></div>
              <div class="card-sub">{{ formatDateTime(r.created_at) }} · {{ sources[r.source] }} · {{ r.count }} 条</div>
            </button>
          </div>
        </section>
        <section v-else class="card card-pad">
          <div class="card-head">
            <h3 class="card-title"><span class="title-dot cyan"></span> 单事项档案（{{ experiments.length }}）</h3>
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

            <div v-for="run in activeExp.runs" :key="run.id" class="run-bar">
              <span class="card-sub">{{ formatDateTime(run.created_at) }} · {{ run.result.manifest?.predict_rows }} 条 · 仅预测</span>
              <button class="btn btn-sm" @click="jsonModalData = run">查看记录</button>
              <button class="btn btn-sm" @click="exportRun(run)">导出</button>
            </div>
            <div v-if="activeExp.taxonomy_version === expTax && activeExp.preflight?.configuration_valid" :key="activeExp.id" class="method-run-input">
              <div class="pf-sub">本地批量分类 <InfoTip label="单事项格式">两份文件每行含 id 和 text；训练行另含 label（节点编号）。同源事项用 comment_id 标识。规则 JSON 以训练节点编号为键、短语数组为值。仅记录预测与重复一致率。</InfoTip></div>
              <div class="bf-row-2">
                <label class="f-lbl">训练样本 JSONL<input type="file" @change="e => trainFile = e.target.files?.[0] || null" /></label>
                <label class="f-lbl">预测样本 JSONL<input type="file" @change="e => predictFile = e.target.files?.[0] || null" /></label>
              </div>
              <div class="bf-row-2">
                <label class="f-lbl">规则 JSON（规则或投票必填）<input type="file" @change="e => rulesFile = e.target.files?.[0] || null" /></label>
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
      <div v-if="evalLoading" class="card card-pad empty-box" role="status">正在读取记录…</div>
      <div v-else-if="evalError" class="alert-box alert-error">{{ evalError }} <button class="btn btn-sm" @click="loadEval()">重试</button></div>
      <div v-else-if="!report" class="card card-pad empty-box">暂无完整评语对照 <button class="link-btn" @click="batchTask = 'full'; activeTab = 'batch'">新建实验</button></div>
      <template v-else>
        <section class="card card-pad">
          <div class="card-head">
            <h3 class="card-title"><BarChart3 :size="15"/>完整评语 · {{ report.taxonomy_version }}</h3>
            <select class="select" :value="report.id" aria-label="选择运行记录" @change="loadEval($event.target.value)">
              <option v-for="r in fixedRuns" :key="r.id" :value="r.id">{{ r.name }} · {{ formatDateTime(r.created_at) }}</option>
            </select>
          </div>
          <div class="run-bar">
            <span class="pill pill-blue">{{ sources[report.source] }} · {{ report.reference_count ? '参考试算' : '仅预测' }}</span>
            <div class="res-ops">
              <button class="btn btn-sm" @click="inspectRun">逐条回查</button>
              <button class="btn btn-sm" @click="jsonModalData = report">查看档案</button>
              <button class="btn btn-soft btn-sm" @click="exportRun(report)"><Download :size="14"/>导出 JSON</button>
            </div>
          </div>
        </section>
        <div class="eval-kpis">
          <div class="card card-pad"><div class="card-sub">开发区</div><div class="ek-val num">{{ report.partition.development_count }} <small>条</small></div></div>
          <div class="card card-pad"><div class="card-sub">{{ report.source === 'synthetic' ? '合成样例' : '留出区' }}</div><div class="ek-val num">{{ report.count }} <small>条 / {{ report.partition.holdout_groups }} 组</small></div></div>
          <div class="card card-pad"><div class="card-sub">附参考判断</div><div class="ek-val num">{{ report.reference_count }} <small>条</small></div></div>
          <div class="card card-pad"><div class="card-sub">方法完成</div><div class="ek-val num">{{ report.complete_count }} <small>/ {{ report.methods.length }}</small></div></div>
        </div>
        <section class="card card-pad">
          <div class="card-head">
            <h3 class="card-title">方法对照<InfoTip label="评测口径">只对完整返回且逐条附参考的批次试算。证据 IoU ≥ 0.5 一对一配对；事项 F1 按总数汇总，标签按端到端宏 F1，扣分按配对事项的同组成员一致率。仅供开发复核，非正式成绩。</InfoTip></h3>
            <span class="card-sub">{{ report.input_sha256.slice(0, 12) }} · {{ report.wall_ms }} ms</span>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>方法</th><th>返回</th><th>事项</th><th>未定位节点</th><th>耗时 ms</th>
                <template v-if="report.reference_count"><th>事项 F1</th><th>领域 F1</th><th>知识点 F1</th><th>状态 F1</th><th>表现 F1</th><th>精度 F1</th><th>扣分组一致率</th></template>
              </tr></thead>
              <tbody><tr v-for="r in report.measures" :key="r.method">
                <td><b>{{ methodLabel(r.method) }}</b></td><td>{{ r.output_count }}/{{ report.count }} {{ r.complete ? '' : '未完成' }}</td>
                <td>{{ r.item_count }}</td><td>{{ r.unassigned }}</td><td>{{ r.ms ?? '—' }}</td>
                <template v-if="report.reference_count">
                  <td>{{ percent(r.evaluation?.issue_detection.micro_f1) }}</td>
                  <td v-for="axis in ['group','knowledge_id','issue_status','manifestation_id','evidence_precision']" :key="axis">{{ percent(r.evaluation?.labels[axis].macro_f1_end_to_end) }}</td>
                  <td>{{ percent(r.evaluation?.deduction_linkage.agreement_rate) }}</td>
                </template>
              </tr></tbody>
            </table>
          </div>
          <template v-for="r in report.measures" :key="r.method">
            <details v-if="r.evaluation" class="preflight-box">
              <summary>{{ methodLabel(r.method) }} · 命中 {{ r.evaluation.issue_detection.tp }} / 漏抽 {{ r.evaluation.issue_detection.fn }} / 多抽 {{ r.evaluation.issue_detection.fp }}</summary>
              <div class="exp-list">
                <button v-for="(c, id) in r.evaluation.per_comment" :key="id" class="exp-row" @click="jsonModalData = { input: report.inputs.find(x => x.id === id), reference: report.references[id], prediction: report.results.find(x => x.method === r.method).outputs.find(o => o.id === id), evaluation: c }">
                  {{ id }} · 命中 {{ c.issue_detection.tp }} · 漏抽 {{ c.issue_detection.fn }} · 多抽 {{ c.issue_detection.fp }}
                </button>
              </div>
            </details>
          </template>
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

.tab-batch, .tab-live { display: grid; gap: 14px; }
.tab-batch *, .tab-eval *, .tab-live > * { min-width: 0; }
.tab-batch input, .tab-eval select, .tab-live select { max-width: 100%; }
.table-wrap { overflow-x: auto; }
.table-wrap th, .table-wrap td { white-space: nowrap; }
.card-head, .res-ops { flex-wrap: wrap; gap: 8px; }
summary, .m-chip { cursor: pointer; }
summary { font-size: 13px; margin-bottom: 10px; }
.json-pre { background: #0f172a; color: #e2e8f0; padding: 14px; border-radius: 8px; font-size: 12px; overflow: auto; margin: 0; line-height: 1.55; }

@media (max-width: 1024px) {
  .live-setup, .batch-grid { grid-template-columns: 1fr; }
  .eval-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
  .cmp-grid, .eval-kpis, .bf-row-2 { grid-template-columns: minmax(0, 1fr); }
  .hub-bar > .seg-tabs { width: 100%; display: grid; grid-template-columns: repeat(auto-fit, minmax(96px, 1fr)); }
  .hub-bar > .seg-tabs .seg-tab { padding: 6px 3px; white-space: nowrap; }
}
</style>
