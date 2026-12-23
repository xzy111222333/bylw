<script setup>
import InfoTip from '../components/InfoTip.vue'
import ReviewFields from '../components/ReviewFields.vue'
import ReviewDeductions from '../components/ReviewDeductions.vue'
import { computed, onMounted, ref, watch } from 'vue'
import {
  Search, Star, Check, Ban, Edit3, PlusCircle, Trash2, History,
  UserCheck, CheckCircle2
} from 'lucide-vue-next'
import { formatDateTime } from '../utils/format'

const props = defineProps({
  api: { type: Function, required: true },
  initialRecordId: { type: String, default: '' },
})
const emit = defineEmits(['open-student', 'data-changed', 'manage'])

const sortBy = ref('attention')
const queueScope = ref('attention')
const moduleFilter = ref('')
const stateFilter = ref('')
const searchQ = ref('')
const page = ref(1)
const queue = ref([])
const queuePages = ref(1)
const queueTotal = ref(0)
const progress = ref({ verified: 0, total: 0, rate: 0 })
const queueLoading = ref(true)

const activeId = ref(props.initialRecordId || '')
const detail = ref(null)
const detailLoading = ref(false)
const activeModel = ref('')
const focusedItemId = ref('')
const availableSources = computed(() => Object.keys(detail.value?.models || {}))
const showHistory = ref(false)
const error = ref('')
const toast = ref('')

// Inline edit state for a candidate item
const editingItemId = ref('')
const taxonomy = ref(null)
const editForm = ref({})
const activeMeta = computed(() => detail.value?.sources_meta?.[activeModel.value])
const historyLabels = { added: '补录', revised: '修订', deleted: '移除', confirmed: '确认', excluded: '排除', pending: '待核验', deductions: '扣分组' }
const saving = ref(false)

// Text selection -> Add missed issue
const selectedQuote = ref('')
const showAddManual = ref(false)
const manualIssueForm = ref({})
const manualId = ref('')

const reasonChips = ['原文证据明确', '分类边界准确', '模型重复抽取', '修正知识点归属', '并非错误/仅建议']

async function loadQueue(autoSelect = false) {
  queueLoading.value = true
  error.value = ''
  try {
    const qs = new URLSearchParams({
      sort: sortBy.value,
      scope: queueScope.value,
      page: String(page.value),
      page_size: '25',
    })
    if (moduleFilter.value) qs.set('module', moduleFilter.value)
    if (stateFilter.value) qs.set('state', stateFilter.value)
    if (searchQ.value.trim()) qs.set('q', searchQ.value.trim())
    const res = await props.api(`/workspace/review/queue?${qs.toString()}`)
    queue.value = res.items || []
    queuePages.value = Math.max(1, res.pages || 1)
    queueTotal.value = res.total || 0
    progress.value = res.progress || progress.value
    if (autoSelect && !activeId.value && queue.value.length) {
      await openRecord(queue.value[0].id)
    }
  } catch (e) {
    error.value = e.message || '加载待审队列失败'
  } finally {
    queueLoading.value = false
  }
}

async function openRecord(id, source = '') {
  if (!id) return
  if (id !== activeId.value) {
    detail.value = null
    showHistory.value = false
    toast.value = ''
  }
  activeId.value = id
  detailLoading.value = true
  editingItemId.value = ''
  selectedQuote.value = ''
  showAddManual.value = false
  error.value = ''
  try {
    const record = await props.api(`/workspace/review/${encodeURIComponent(id)}`)
    if (activeId.value !== id) return
    detail.value = record
    const sources = Object.keys(record.models || {})
    activeModel.value = sources.includes(source) ? source : record.adopted_source || sources[0] || ''
    const firstItems = detail.value?.models?.[activeModel.value] || []
    focusedItemId.value = firstItems[0]?.id || ''
  } catch (e) {
    error.value = e.message || '加载评语详情失败'
  } finally {
    if (activeId.value === id) detailLoading.value = false
  }
}

onMounted(async () => {
  try {
    taxonomy.value = await props.api('/workspace/taxonomy')
  } catch (e) {
    error.value = e.message || '分类表加载失败'
    return
  }
  await loadQueue(!props.initialRecordId)
  if (props.initialRecordId) {
    await openRecord(props.initialRecordId)
  }
})

watch(() => props.initialRecordId, id => {
  if (id && id !== activeId.value) openRecord(id)
})

const activeItems = computed(() => detail.value?.models?.[activeModel.value] || [])

watch(availableSources, sources => {
  if (sources.length && !sources.includes(activeModel.value)) activeModel.value = detail.value?.adopted_source || sources[0]
}, { immediate: true })

// Build non-overlapping highlighted spans over detail.text
const highlightedSpans = computed(() => {
  const text = detail.value?.text || ''
  if (!text) return []
  const items = activeItems.value.filter(it =>
    focusedItemId.value === it.id || (activeModel.value === detail.value?.adopted_source &&
      detail.value?.attention?.some(flag => flag.item_ids?.includes(it.id)))
  )
  const manuals = detail.value?.manual_issues || []
  const ranges = []
  const addRange = (id, quote, label, isManual = false) => {
    if (!quote) return
    const start = text.indexOf(quote)
    if (start < 0) return
    ranges.push({ id, start, end: start + quote.length, label, isManual })
  }
  items.forEach((it, idx) => addRange(it.id, it.evidence, String(idx + 1), false))
  manuals.forEach((mi, idx) => addRange(mi.id, mi.evidence, `补${idx + 1}`, true))
  ranges.sort((a, b) => a.start - b.start || (b.end - b.start) - (a.end - a.start))

  const spans = []
  let cursor = 0
  for (const r of ranges) {
    if (r.start < cursor) continue
    if (r.start > cursor) spans.push({ text: text.slice(cursor, r.start), marked: false })
    spans.push({ text: text.slice(r.start, r.end), marked: true, id: r.id, label: r.label, isManual: r.isManual })
    cursor = r.end
  }
  if (cursor < text.length) spans.push({ text: text.slice(cursor), marked: false })
  return spans
})

function onTextMouseUp() {
  const text = detail.value?.text || ''
  const sel = window.getSelection()?.toString()?.trim() || ''
  if (sel && text.includes(sel)) {
    selectedQuote.value = sel
  } else if (!showAddManual.value) {
    selectedQuote.value = ''
  }
}

function fields(src = {}) {
  return {
    taxonomy_version: taxonomy.value.version,
    knowledge_id: src.knowledge_id ?? null,
    group: taxonomy.value.categories.some(c => c.module === detail.value.module && c.group === src.group) ? src.group : '',
    optional_detail: src.optional_detail || '',
    issue_status: src.issue_status || 'IS01',
    manifestation_id: src.manifestation_id ?? null,
    evidence_precision: src.evidence_precision ?? null,
    scope: src.scope || '',
    reason: src.reason || '',
  }
}

function describe(src) {
  const dimensions = taxonomy.value?.issue_dimensions
  const name = (key, id) => dimensions?.[key]?.find(entry => entry.id === id)?.name
  return [name('issue_status', src.issue_status), src.behavior || '表现未定',
    name('evidence_precision', src.evidence_precision), src.optional_detail, src.scope].filter(Boolean).join(' · ')
}

function startEdit(it) {
  editingItemId.value = it.id
  focusedItemId.value = it.id
  editForm.value = fields(it.decision || it)
}

async function saveReview(path, method, data, message) {
  if (!detail.value || saving.value) return
  const { id, updated_at } = detail.value
  const source = activeModel.value
  saving.value = true
  toast.value = error.value = ''
  try {
    await props.api(`/workspace/records/${encodeURIComponent(id)}/${path}`, {
      method, body: JSON.stringify({ ...data, updated_at, output_id: activeMeta.value?.output_id || '' }),
    })
    await Promise.all([id === activeId.value && openRecord(id, source), loadQueue(false)])
    if (id === activeId.value) toast.value = message
    emit('data-changed')
  } catch (e) {
    error.value = e.message || '保存失败'
  } finally {
    saving.value = false
  }
}

function quickDecision(it, status, customPayload = null) {
  const src = customPayload || fields(it.decision || it)
  if (!customPayload && status === 'confirmed' && (!src.manifestation_id || !src.evidence_precision)) {
    startEdit(it)
    return
  }
  if (!customPayload) src.reason = status === 'confirmed' ? '原文证据明确，分类准确。' : '误报或重复项。'
  saveReview('decisions', 'POST', { ...src, model: activeModel.value, item_id: it.id, status },
    status === 'confirmed' ? '已确认事项。' : '已排除事项。')
}

function startManual(item) {
  manualId.value = item?.id || ''
  manualIssueForm.value = fields(item)
  if (item) selectedQuote.value = item.evidence
  showAddManual.value = true
}

function submitManualIssue() {
  const path = manualId.value ? `manual-issues/${encodeURIComponent(manualId.value)}` : 'manual-issues'
  saveReview(path, manualId.value ? 'PUT' : 'POST', { ...manualIssueForm.value, evidence: selectedQuote.value }, '已保存补录。')
}

function deleteManualIssue(issueId) {
  saveReview(`manual-issues/${encodeURIComponent(issueId)}`, 'DELETE', {}, '已移除补录事项。')
}

function groupSummary(groups) {
  return groups.map(g => `${g.item_ids.join('、')}：${g.amount == null ? '未提' : `${g.amount} 分`}`).join('；') || '无扣分组'
}

function saveGroups(groups) {
  saveReview('deduction-groups', 'PUT', { groups, source: activeModel.value }, '已保存扣分组。')
}

async function adoptSource(source) {
  if (!detail.value || !source) return
  try {
    await props.api(`/workspace/records/${encodeURIComponent(detail.value.id)}/adopt`, {
      method: 'POST', body: JSON.stringify({ source }),
    })
    await Promise.all([openRecord(detail.value.id), loadQueue(false)])
    toast.value = '已采用该来源。'
    emit('data-changed')
  } catch (e) {
    error.value = e.message || '采用结果来源失败'
  }
}

async function completeReview() {
  if (!detail.value) return
  try {
    await props.api(`/workspace/records/${encodeURIComponent(detail.value.id)}/complete`, {
      method: 'POST', body: JSON.stringify({ updated_at: detail.value.updated_at }),
    })
    await Promise.all([openRecord(detail.value.id), loadQueue(false)])
    toast.value = '已完成整条评语核验。'
    emit('data-changed')
  } catch (e) {
    error.value = e.message || '完成核验失败'
  }
}

async function toggleBookmark() {
  if (!detail.value) return
  try {
    const res = await props.api(`/workspace/bookmarks/${encodeURIComponent(detail.value.id)}`, {
      method: 'POST',
      body: JSON.stringify({}),
    })
    detail.value.bookmarked = res.bookmarked
    toast.value = res.bookmarked ? '已收藏至下节课讲评典型案例。' : '已取消案例收藏。'
    await loadQueue(false)
    emit('data-changed')
  } catch (e) {
    error.value = e.message
  }
}

function modPill(m) {
  return m === 'Word' ? 'pill-blue' : m === 'Excel' ? 'pill-green' : 'pill-orange'
}
function stateDot(s) {
  return { verified: 'sd-green', partial: 'sd-amber', pending: 'sd-slate', clean: 'sd-blue' }[s] || 'sd-slate'
}
function sourceShort(key) {
  return {
    'keyword-rules': '规则',
    'tfidf-linear-svc': '字符SVM',
    'tfidf-logistic-regression': '字符逻辑回归',
    'llm-direct': '大模型直连',
    'llm-module': '大模型模块约束',
    manual: '补录',
    GPT: '旧GPT来源',
    Gemini: '旧Gemini来源',
    DeepSeek: '旧DeepSeek来源',
  }[key] || key
}
function sourceSummary(row) {
  const source = row?.adopted_source
  return source ? `采用 ${sourceShort(source)} · ${row.counts?.[source] || 0}项` : '尚未采用分析结果'
}
</script>

<template>
  <div class="rev-page">
    <div v-if="error" class="alert-box alert-error">
      <span>{{ error }}</span>
      <button class="btn btn-sm" @click="error = ''">关闭</button>
    </div>
    <div v-if="toast" class="alert-box alert-success">
      <span>{{ toast }}</span>
      <button class="btn btn-sm" @click="toast = ''">好的</button>
    </div>

    <div class="rev-grid">
      <!-- Column 1: Smart Prioritized Queue -->
      <aside class="card rev-queue">
        <div class="rq-prog">
          <div class="rq-prog-top">
            <b>异常核验</b>
            <InfoTip label="异常依据">仅检查采用结果的原文证据、知识点缺失、重复事项及扣分关联。普通未核验记录不进入异常列表。规则检查不能保证语义正确。</InfoTip>
          </div>
          <div class="card-sub num">{{ queueLoading ? '加载中…' : `${queueScope === 'attention' ? '需关注' : '记录'} ${queueTotal} 条` }}</div>
        </div>

        <div class="rq-filters">
          <select v-model="queueScope" class="select select-sm" aria-label="核验范围" @change="page = 1; activeId = ''; detail = null; loadQueue(true)">
            <option value="attention">系统发现的异常</option>
            <option value="all">全部记录</option>
          </select>
          <div class="search-wrap">
            <Search :size="13" class="search-ico" />
            <input v-model="searchQ" class="input input-sm search-input" placeholder="搜索编号/学生/关键词" @keyup.enter="page = 1; loadQueue(false)" />
          </div>
          <div class="rq-selects">
            <select v-model="sortBy" class="select select-sm" @change="page = 1; loadQueue(false)">
              <option value="attention">异常数量优先</option>
              <option value="deduction">共享扣分优先</option>
              <option value="id">按记录编号</option>
            </select>
            <select v-model="moduleFilter" class="select select-sm" @change="page = 1; loadQueue(false)">
              <option value="">全部模块</option>
              <option value="Word">Word</option>
              <option value="Excel">Excel</option>
              <option value="PPT">PPT</option>
            </select>
          </div>
          <select v-model="stateFilter" class="select select-sm" style="width:100%" @change="page = 1; loadQueue(false)">
            <option value="">全部核验状态</option>
            <option value="pending">仅看未核验</option>
            <option value="partial">部分核验</option>
            <option value="verified">已核验</option>
          </select>
        </div>

        <div class="rq-list">
          <div v-if="queueLoading && !queue.length" class="empty-box">加载队列中…</div>
          <button
            v-for="q in queue"
            :key="q.id"
            type="button"
            class="rq-item"
            :class="{ active: activeId === q.id }"
            @click="openRecord(q.id)"
          >
            <div class="rq-top">
              <span class="sd" :class="stateDot(q.review_state)"></span>
              <b class="num">{{ q.id }}</b>
              <span class="pill" :class="modPill(q.module)">{{ q.module }}</span>
              <span v-if="q.attention?.length" class="pill pill-orange num">{{ q.attention.length }} 项提示</span>
              <Star v-if="q.bookmarked" :size="12" color="#d97706" fill="#f59e0b" style="margin-left:auto" />
            </div>
            <div class="rq-excerpt">{{ q.excerpt }}</div>
            <div v-if="q.attention?.length" class="card-sub">{{ [...new Set(q.attention.map(a => a.label))].join(' · ') }}</div>
            <div class="rq-meta num">
              <span>{{ sourceSummary(q) }}</span>
              <span v-if="q.shared_deduction" class="shared-tag">共享扣分</span>
            </div>
          </button>
        </div>

        <div class="rq-pager">
          <button type="button" class="btn btn-sm" :disabled="page <= 1" @click="page--; loadQueue(false)">上页</button>
          <span class="card-sub num">{{ page }} / {{ queuePages }}</span>
          <button type="button" class="btn btn-sm" :disabled="page >= queuePages" @click="page++; loadQueue(false)">下页</button>
        </div>
      </aside>

      <!-- Column 2: Full Comment Reading & Highlighter Pane -->
      <section class="card rev-reader">
        <div v-if="(detailLoading || queueLoading) && !detail" class="empty-box">正在加载原文与抽取证据…</div>
        <div v-else-if="!detail && !queueLoading" class="empty-box">
          <template v-if="queue.length">未选择评语<button type="button"  class="link-btn" @click="openRecord(queue[0].id)">核验第一条</button></template>
          <template v-else-if="searchQ || moduleFilter || stateFilter">没有匹配的评语<button type="button"  class="link-btn" @click="searchQ = ''; moduleFilter = ''; stateFilter = ''; page = 1; loadQueue(true)">清除筛选</button></template>
          <template v-else>{{ queueScope === 'attention' ? '未发现需要关注的异常' : '暂无评语记录' }}<button type="button" class="link-btn" @click="queueScope = 'all'; loadQueue(true)">查看全部记录</button></template>
        </div>
        <template v-else>
          <div class="rr-head">
            <div class="rr-meta">
              <h2 class="card-title num">{{ detail.id }}</h2>
              <InfoTip label="原文核验操作">选择高亮文字定位问题；划选原文可补录漏抽的问题。</InfoTip>
              <span class="pill" :class="modPill(detail.module)">{{ detail.module }}</span>
              <span class="pill pill-slate">{{ detail.assignment }}</span>
              <span class="pill" :class="detail.analysis_status === 'stale' ? 'pill-red' : 'pill-blue'">{{ detail.adopted_source_label || (detail.adopted_source ? sourceShort(detail.adopted_source) : '尚未采用结果') }}</span>
              <button type="button" class="stu-link-btn num" @click="emit('open-student', detail.student)">
                <UserCheck :size="13" /> 匿名学生 {{ detail.student }}
              </button>
              <span v-if="detail.score" class="pill pill-slate num">分数 {{ detail.score }}</span>
              <span v-if="detail.shared_deduction" class="pill pill-red">含共享扣分</span>
            </div>
            <div class="rr-actions">
              <button type="button" class="btn btn-sm" :class="{ 'btn-soft': detail.bookmarked }" @click="toggleBookmark">
                <Star :size="14" :fill="detail.bookmarked ? '#f59e0b' : 'none'" :color="detail.bookmarked ? '#d97706' : 'currentColor'" />
                {{ detail.bookmarked ? '已收藏讲评案例' : '收藏为典型案例' }}
              </button>
              <button v-if="detail.text && !showAddManual && !selectedQuote" type="button" class="btn btn-sm" @click="startManual()">
                <PlusCircle :size="14" /> 补录事项
              </button>
              <button type="button" class="btn btn-sm" @click="showHistory = !showHistory">
                <History :size="14" /> 核验记录({{ detail.history?.length || 0 }})
              </button>
              <button v-if="detail.adopted_source !== activeModel" type="button" class="btn btn-soft btn-sm" @click="adoptSource(activeModel)">
                采用 {{ detail.sources_meta?.[activeModel]?.label || sourceShort(activeModel) }}
              </button>
              <button
                type="button"
                class="btn btn-success btn-sm"
                :disabled="detail.review_state !== 'verified' && detail.review_state !== 'clean'"
                :title="detail.review_state !== 'verified' && detail.review_state !== 'clean' ? '请先在右侧确认或排除当前采用来源下的全部待核验项' : '标记本条评语已完成人工核验'"
                @click="completeReview"
              >
                <CheckCircle2 :size="14" /> 完成整条核验
              </button>
            </div>
          </div>

          <div class="reading-canvas" @mouseup="onTextMouseUp" @keyup="onTextMouseUp" @touchend="onTextMouseUp">
            <template v-for="(sp, idx) in highlightedSpans" :key="idx">
              <mark
                v-if="sp.marked"
                class="ev-mark"
                :class="{ active: focusedItemId === sp.id }"
                @click="focusedItemId = sp.id"
              ><span class="ev-idx">{{ sp.label }}</span>{{ sp.text }}</mark>
              <template v-else>{{ sp.text }}</template>
            </template>
          </div>

          <!-- Text-Selection Capture Bar -->
          <div v-if="selectedQuote || showAddManual" class="sel-capture">
            <div class="sel-quote-row">
              <label v-if="showAddManual">原文证据 <input v-model.trim="selectedQuote" class="input input-sm" placeholder="划选或粘贴连续原文" /></label>
              <mark v-else class="ev-mark">{{ selectedQuote }}</mark>
              <button v-if="!showAddManual" type="button" class="btn btn-primary btn-sm" @click="startManual()">
                <PlusCircle :size="13" /> 补录问题
              </button>
              <button type="button" class="btn btn-sm" @click="selectedQuote = ''; showAddManual = false">取消</button>
            </div>

            <div v-if="showAddManual" class="manual-form">
              <ReviewFields v-model="manualIssueForm" :taxonomy="taxonomy" :module="detail.module" />
              <div class="mf-foot">
                <button type="button" class="btn btn-primary btn-sm" :disabled="saving || !selectedQuote" @click="submitManualIssue">
                  {{ manualId ? '保存修订' : '保存补录' }}
                </button>
              </div>
            </div>
          </div>

          <ReviewDeductions
            v-if="activeMeta && !activeMeta.is_stale && (activeItems.length || detail.manual_issues.length)"
            :key="`${detail.id}:${activeModel}:${detail.updated_at}`"
            :groups="detail.deduction_groups[activeModel]" :items="[...activeItems, ...detail.manual_issues]"
            :saving="saving" @save="saveGroups"
          />

          <!-- Audit History Drawer/Panel -->
          <div v-if="showHistory" class="hist-panel">
            <div class="hist-head"><b>核验记录</b></div>
            <div v-if="!detail.history?.length" class="card-sub" style="padding:8px 0">尚无人工核验记录</div>
            <div v-for="(h, i) in detail.history" :key="i" class="hist-row">
              <span class="pill pill-slate">{{ historyLabels[h.status] || h.status }}</span>
              <b>{{ sourceShort(h.source_key) }} {{ h.item_id }} · {{ h.version }}</b>
              <small v-if="h.output_id">{{ h.output_id }} · 原文 v{{ h.text_version }}</small>
              <span v-if="h.groups">{{ groupSummary(h.groups) }}</span>
              <span v-else>{{ h.knowledge || h.group_name }} · {{ h.fields?.issue_status ? describe(h.fields) : h.behavior }}</span>
              <small>{{ h.reason }} · {{ h.operator_name }} · {{ formatDateTime(h.created_at) }}</small>
              <details v-if="h.groups || h.previous?.issue_status">
                <summary>修订前</summary>
                <div v-if="h.groups">{{ groupSummary(h.previous) }}</div>
                <div v-else>{{ h.previous.knowledge || h.previous.group }} · {{ describe(h.previous) }}</div>
              </details>
            </div>
          </div>
        </template>
      </section>

      <!-- Column 3: Structured Decision Cards & 3-Model Comparison -->
      <aside class="card rev-cards">
        <div class="rc-head">
          <h3 class="card-title">事项核验 <span v-if="taxonomy" class="pill pill-slate">v{{ taxonomy.version }} 正式冻结稿</span></h3>
          <div v-if="detail" class="seg-tabs model-tabs">
            <button
              v-for="m in availableSources"
              :key="m"
              type="button"
              class="seg-tab num"
              :class="{ active: activeModel === m }"
              :title="detail.sources_meta?.[m]?.label || sourceShort(m)"
              @click="activeModel = m; editingItemId = ''"
            >
              {{ detail.sources_meta?.[m]?.label || sourceShort(m) }} ({{ detail.models?.[m]?.length || 0 }})
            </button>
          </div>
        </div>

        <div v-if="detail" class="rc-body">
          <div v-if="activeMeta?.taxonomy_version" class="card-sub">来源版本：{{ activeMeta.taxonomy_version }}<span v-if="activeMeta.projection"> · v1.0 原文规则映射</span></div>
          <div v-if="activeMeta?.is_stale" class="empty-box">结果已过期 <button class="link-btn" @click="emit('manage')">管理评语</button></div>
          <div v-else-if="!activeItems.length && !detail.manual_issues.length" class="empty-box">
            暂无候选事项 <button class="link-btn" @click="emit('manage')">管理评语</button>
          </div>

          <article
            v-for="(it, idx) in activeItems"
            :key="it.id"
            class="issue-card"
            :class="{
              focused: focusedItemId === it.id,
              confirmed: it.decision?.status === 'confirmed',
              excluded: it.decision?.status === 'excluded'
            }"
            @click="focusedItemId = it.id"
          >
            <div v-for="flag in (detail.attention || []).filter(a => activeModel === detail.adopted_source && a.item_ids.includes(it.id))" :key="flag.code" class="alert-box alert-error">{{ flag.label }}</div>
            <div class="ic-top">
              <span class="ev-idx">{{ idx + 1 }}</span>
              <strong class="ic-kp">{{ (it.decision || it).knowledge_id ? (it.decision || it).knowledge : (it.decision || it).group || '领域未定' }}</strong>
              <span v-if="(it.decision || it).knowledge_id" class="pill pill-slate">{{ (it.decision || it).group }}</span>
              <span v-if="it.decision?.status === 'confirmed'" class="pill pill-green" style="margin-left:auto">已确认</span>
              <span v-else-if="it.decision?.status === 'excluded'" class="pill pill-red" style="margin-left:auto">已排除</span>
              <span v-else-if="activeModel === detail.adopted_source && detail.attention?.some(flag => flag.item_ids?.includes(it.id))" class="pill pill-amber" style="margin-left:auto">需关注</span>
              <span v-else class="pill pill-slate" style="margin-left:auto">自动结果</span>
            </div>

            <div class="ic-beh">{{ describe(it.decision || it) }}</div>
            <details v-if="it.projection" class="card-sub"><summary>模型原判断</summary>{{ it.source_group }} · {{ it.source_knowledge }} · {{ it.source_behavior }}</details>
            <div v-else-if="!it.knowledge_id && it.source_knowledge" class="card-sub">原分类：{{ it.source_knowledge }}</div>
            <div class="ic-ev">原文证据：“{{ it.evidence }}”</div>
            <div v-if="it.decision?.reason" class="ic-reason">核验依据：{{ it.decision.reason }}</div>

            <!-- Inline Edit Form -->
            <div v-if="editingItemId === it.id" class="ic-editor" @click.stop>
              <ReviewFields v-model="editForm" :taxonomy="taxonomy" :module="detail.module" />
              <div v-if="editForm.manifestation_id" class="chip-row">
                <button v-for="ch in reasonChips" :key="ch" type="button" class="chip-btn" @click="editForm.reason = ch">{{ ch }}</button>
              </div>
              <div class="ic-edit-btns">
                <button type="button" class="btn btn-success btn-sm" :disabled="saving" @click="quickDecision(it, 'confirmed', editForm)">
                  <Check :size="13" /> 确认并保存修正
                </button>
                <button type="button" class="btn btn-danger-soft btn-sm" :disabled="saving" @click="quickDecision(it, 'excluded', editForm)">
                  <Ban :size="13" /> 排除误报
                </button>
                <button type="button" class="btn btn-sm" @click="editingItemId = ''">取消</button>
              </div>
            </div>

            <!-- Quick Action Strip -->
            <div v-else-if="!activeMeta?.is_stale" class="ic-actions" @click.stop>
              <button type="button" class="btn btn-soft btn-sm" :disabled="saving" @click="quickDecision(it, 'confirmed')">
                <Check :size="13" /> 确认
              </button>
              <button type="button" class="btn btn-sm" @click="startEdit(it)">
                <Edit3 :size="13" /> 修正
              </button>
              <button type="button" class="btn btn-danger-soft btn-sm" :disabled="saving" @click="quickDecision(it, 'excluded')">
                <Ban :size="13" /> 排除
              </button>
            </div>
          </article>

          <!-- Teacher Supplemented Manual Issues -->
          <div v-if="detail.manual_issues?.length" class="manual-sec">
            <div class="ms-title">教师划词补充问题（{{ detail.manual_issues.length }}）</div>
            <article v-for="(mi, idx) in detail.manual_issues" :key="mi.id" class="issue-card manual">
              <div class="ic-top">
                <span class="ev-idx" style="background:#2563eb">补{{ idx + 1 }}</span>
                <strong class="ic-kp">{{ mi.knowledge_id ? mi.knowledge : mi.group || '领域未定' }}</strong>
                <span class="pill pill-blue">人工补充</span>
                <span v-if="mi.knowledge_id" class="pill pill-slate">{{ mi.group }}</span>
                <button type="button" class="btn btn-sm" style="margin-left:auto" :disabled="saving" @click="startManual(mi)">修订</button>
                <button type="button" class="btn btn-danger-soft btn-icon btn-sm" aria-label="移除补录事项" :disabled="saving" @click="deleteManualIssue(mi.id)">
                  <Trash2 :size="12" />
                </button>
              </div>
              <div class="ic-beh">{{ describe(mi) }}</div>
              <div v-if="!mi.knowledge_id && mi.source_knowledge" class="card-sub">原分类：{{ mi.source_knowledge }}</div>
              <div class="ic-reason">{{ mi.reason }}</div>
              <div class="ic-ev">原文证据：“{{ mi.evidence }}”</div>
            </article>
          </div>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.rev-grid { display: grid; grid-template-columns: 280px minmax(0, 1fr) 375px; gap: 14px; align-items: start; }
.rev-queue { display: flex; flex-direction: column; max-height: calc(100vh - 92px); position: sticky; top: 70px; overflow: hidden; }
.rq-prog { padding: 12px 14px; border-bottom: 1px solid var(--border); background: var(--surface-subtle); }
.rq-prog-top { display: flex; align-items: center; justify-content: space-between; font-size: 12.5px; margin-bottom: 6px; }
.rq-prog-top span { font-size: 11.5px; color: var(--primary); font-weight: 600; }
.prog-track { height: 6px; border-radius: 999px; background: #e2e8f0; overflow: hidden; }
.prog-fill { height: 100%; background: var(--primary); border-radius: 999px; transition: width 0.3s; }

.rq-filters { padding: 10px 12px; border-bottom: 1px solid var(--border); display: flex; flex-direction: column; gap: 7px; }
.search-wrap { position: relative; }
.search-ico { position: absolute; left: 8px; top: 50%; transform: translateY(-50%); color: var(--muted); }
.search-input { width: 100%; padding-left: 26px; }
.rq-selects { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }

.rq-list { flex: 1; overflow-y: auto; padding: 8px; display: flex; flex-direction: column; gap: 5px; }
.rq-item {
  width: 100%; text-align: left; padding: 8px 9px; border-radius: 8px;
  border: 1px solid #edf2f8; background: #fff; transition: all 0.14s;
}
.rq-item:hover { border-color: #bfdbfe; background: #f8fbff; }
.rq-item.active { border-color: var(--primary); background: var(--primary-soft); }
.rq-top { display: flex; align-items: center; gap: 5px; font-size: 12.5px; margin-bottom: 4px; }
.sd { width: 7px; height: 7px; border-radius: 50%; flex: none; }
.sd-green { background: var(--green); }
.sd-amber { background: var(--amber); }
.sd-blue { background: var(--cyan); }
.sd-slate { background: #cbd5e1; }
.rq-excerpt { font-size: 12px; color: var(--ink-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-bottom: 4px; }
.rq-meta { display: flex; align-items: center; justify-content: space-between; font-size: 11px; color: var(--muted); }
.shared-tag { color: var(--red); font-weight: 600; }
.rq-pager { padding: 8px 12px; border-top: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; }

/* Column 2: Reader */
.rev-reader { padding: 16px 18px; min-width: 0; display: flex; flex-direction: column; gap: 12px; }
.rr-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; padding-bottom: 10px; border-bottom: 1px solid var(--border); }
.rr-meta, .rr-actions { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.stu-link-btn { display: inline-flex; align-items: center; gap: 4px; border: 1px solid #dbeafe; background: var(--primary-soft); color: var(--primary); border-radius: 6px; padding: 3px 8px; font-size: 12px; font-weight: 600; }
.reading-canvas {
  padding: 18px 20px; border-radius: 9px; border: 1px solid var(--border); background: #fff;
  font-size: 15.5px; line-height: 1.95; color: var(--ink); white-space: pre-wrap;
  user-select: text; min-height: 220px;
}
.sel-capture { border: 1px solid #93c5fd; background: #f8fbff; border-radius: 8px; padding: 11px 13px; display: flex; flex-direction: column; gap: 10px; }
.sel-quote-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12.5px; }
.manual-form { display: flex; flex-direction: column; gap: 8px; }
.mf-foot { display: flex; justify-content: flex-end; }

.hist-panel { border-top: 1px solid var(--border); padding-top: 12px; display: flex; flex-direction: column; gap: 6px; }
.hist-head { font-size: 12.5px; color: var(--ink-2); }
.hist-row { display: flex; align-items: baseline; gap: 7px; flex-wrap: wrap; font-size: 12px; padding: 6px 8px; background: var(--surface-subtle); border-radius: 6px; }
.hist-row small { color: var(--muted); width: 100%; }

/* Column 3: Decision Cards */
.rev-cards { display: flex; flex-direction: column; max-height: calc(100vh - 92px); position: sticky; top: 70px; overflow: hidden; }
.rc-head { padding: 13px 14px; border-bottom: 1px solid var(--border); display: flex; flex-direction: column; gap: 9px; }
.model-tabs { width: 100%; flex-wrap: wrap; }
.ev-idx { user-select: none; }
.hist-row details { cursor: pointer; }
.model-tabs .seg-tab { flex: 1; text-align: center; font-size: 12px; }
.rc-body { flex: 1; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 10px; }

.issue-card {
  border: 1px solid var(--border); border-radius: 9px; padding: 11px 12px; background: #fff;
  display: flex; flex-direction: column; gap: 7px; transition: border-color 0.15s, box-shadow 0.15s;
}
.issue-card.focused { border-color: var(--primary); box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.12); }
.issue-card.confirmed { border-left: 3.5px solid var(--green); }
.issue-card.excluded { border-left: 3.5px solid var(--red); opacity: 0.78; }
.issue-card.manual { border-left: 3.5px solid var(--primary); background: #f8fbff; }
.ic-top { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.ic-kp { font-size: 13.5px; color: var(--ink); }
.ic-beh { font-size: 12.5px; color: var(--ink-2); line-height: 1.5; }
.ic-ev { font-size: 12px; color: var(--muted); background: #fefce8; padding: 5px 8px; border-radius: 5px; border-left: 2px solid #eab308; }
.ic-reason { font-size: 11.5px; color: #047857; }
.ic-actions { display: flex; align-items: center; gap: 6px; padding-top: 4px; border-top: 1px dashed #e2e8f0; }
.ic-editor { display: flex; flex-direction: column; gap: 7px; padding-top: 6px; border-top: 1px dashed #cbd5e1; }
.chip-row { display: flex; flex-wrap: wrap; gap: 4px; }
.chip-btn { border: 1px solid var(--border); background: var(--surface-subtle); color: var(--ink-2); font-size: 11px; padding: 2px 7px; border-radius: 999px; }
.chip-btn:hover { border-color: var(--primary); color: var(--primary); }
.ic-edit-btns { display: flex; gap: 6px; flex-wrap: wrap; }
.manual-sec { margin-top: 6px; padding-top: 10px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; }
.ms-title { font-size: 12px; font-weight: 700; color: var(--primary); }

@media (max-width: 1220px) {
  .rev-grid { grid-template-columns: 260px minmax(0, 1fr); }
  .rev-cards { grid-column: 1 / -1; position: static; max-height: none; }
}
@media (max-width: 860px) {
  .rev-grid { grid-template-columns: 1fr; }
  .rev-queue { position: static; max-height: 360px; }
  .rev-reader, .rev-cards, .rev-queue { min-width: 0; overflow-wrap: anywhere; }
}
</style>
