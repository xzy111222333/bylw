<script setup>
import InfoTip from '../components/InfoTip.vue'
import { computed, onMounted, ref, watch } from 'vue'
import {
  Filter, RotateCcw, Sparkles, Star, Users, FileText, AlertCircle,
  CheckCircle2, ExternalLink, TrendingUp, BookOpen, GitCompare
} from 'lucide-vue-next'
import EChartBox from '../components/EChartBox.vue'
import {
  splitKnowledgeTags,
} from '../utils/format'

const props = defineProps({
  api: { type: Function, required: true },
  initialParams: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['open-student', 'open-review', 'open-prep', 'manage'])

const classId = ref(props.initialParams?.class_id || '')
const moduleFilter = ref(props.initialParams?.module || '')
const assignment = ref(props.initialParams?.assignment || '')
const caliber = ref('predicted')
const metricMode = ref('students') // 'students' | 'rate'
const selectedKp = ref(props.initialParams?.knowledge || '')
const rightChartTab = ref('detail') // 'detail' | 'trend'
const pairIdx = ref(0)
const caseTab = ref('top_freq') // 'top_freq' | 'shared_deduction' | 'bookmarked'

const loading = ref(true)
const error = ref('')
const data = ref(null)
const axis = ref('manifestation_id')
const axes = { manifestation_id: '可观察表现', issue_status: '事项性质', evidence_precision: '证据精度', domain: '领域' }
const selection = ref(null)
const evidencePage = ref(1)
const evidencePanel = ref(null)
const percent = value => value == null ? '—' : value + '%'
const deduction = value => value == null ? '未提扣分' : '扣 ' + value + ' 分'
const heatRows = computed(() => (data.value?.weak_points || []).map(point => ({
  point, cells: data.value.dimensions.manifestation_id.map(col => point.behaviors.find(b => b.id === col.id))
})))
const heatMax = computed(() => Math.max(1, ...heatRows.value.flatMap(row => row.point.behaviors.map(b => b.students))))
let sequence = 0
function changeScope() {
  selection.value = null
  selectedKp.value = ''
  evidencePage.value = 1
  pairIdx.value = 0
  load()
}
async function inspect(dimension, value, name, kid = '', page = 1) {
  if (kid) selectedKp.value = kid
  selection.value = dimension ? { dimension, value, name } : null
  evidencePage.value = page
  await load()
  evidencePanel.value?.scrollIntoView({ block: 'nearest' })
}
function paginate(page) {
  const s = selection.value
  inspect(s?.dimension, s?.value, s?.name, '', page)
}

async function load() {
  const seq = ++sequence
  loading.value = true
  error.value = ''
  try {
    const qs = new URLSearchParams()
    if (classId.value) qs.set('class_id', classId.value)
    if (moduleFilter.value) qs.set('module', moduleFilter.value)
    if (assignment.value) qs.set('assignment', assignment.value)
    qs.set('caliber', caliber.value)
    if (selectedKp.value) qs.set('knowledge', selectedKp.value)
    if (selection.value) {
      qs.set('dimension', selection.value.dimension)
      qs.set('value', selection.value.value)
    }
    qs.set('page', evidencePage.value)
    const result = await props.api('/workspace/diagnostics?' + qs)
    if (seq !== sequence) return
    data.value = result
    selectedKp.value = result.drilldown?.knowledge_id || ''
    evidencePage.value = result.evidence.page
    if (pairIdx.value >= (data.value?.cross_class?.length || 0)) {
      pairIdx.value = 0
    }
  } catch (e) {
    if (seq === sequence) error.value = e.message || '加载教学诊断数据失败'
  } finally {
    if (seq === sequence) loading.value = false
  }
}

onMounted(load)

watch(() => props.initialParams, p => {
  if (!p) return
  let changed = false
  if (p.class_id !== undefined && p.class_id !== classId.value) { classId.value = p.class_id || ''; changed = true }
  if (p.module !== undefined && p.module !== moduleFilter.value) { moduleFilter.value = p.module || ''; changed = true }
  if (p.assignment !== undefined && p.assignment !== assignment.value) { assignment.value = p.assignment || ''; changed = true }
  if (p.knowledge !== undefined && p.knowledge !== selectedKp.value) { selectedKp.value = p.knowledge || ''; changed = true }
  if (changed) {
    selection.value = null
    evidencePage.value = 1
    load()
  }
}, { deep: true })

function resetFilters() {
  classId.value = ''
  moduleFilter.value = ''
  assignment.value = ''
  caliber.value = 'predicted'
  changeScope()
}

function selectKnowledge(id) {
  rightChartTab.value = 'detail'
  inspect('', '', '', id)
}

const assignmentKey = computed(() => filteredAssignments.value.find(a => a.name === assignment.value && a.class_id === classId.value && a.module === moduleFilter.value)?.id || '')
function selectBatch(id) {
  const batch = filteredAssignments.value.find(a => a.id === id)
  assignment.value = batch?.name || ''
  if (batch) {
    moduleFilter.value = batch.module
    classId.value = batch.class_id
  }
  changeScope()
}
const filteredAssignments = computed(() => {
  const list = data.value?.options?.assignments || []
  return list.filter(a =>
    (!classId.value || a.class_id === classId.value) &&
    (!moduleFilter.value || a.module === moduleFilter.value)
  )
})

const scopeLabel = computed(() => {
  const parts = []
  const cls = data.value?.options?.classes?.find(c => c.id === classId.value)
  parts.push(cls ? cls.name : '全部教学班')
  parts.push(moduleFilter.value || '全部模块')
  if (assignment.value) parts.push(assignment.value)
  return parts.join(' · ')
})

const summary = computed(() => data.value?.summary || {})
const coverage = computed(() => data.value?.coverage || { included_records: 0, excluded_records: 0, denominator_note: '' })
const drilldown = computed(() => data.value?.drilldown || null)
const activePair = computed(() => (data.value?.cross_class || [])[pairIdx.value] || null)
const activeCases = computed(() => data.value?.typical_cases?.[caseTab.value] || [])

const coverageRate = computed(() => {
  const total = Number(summary.value.comments || 0)
  const inc = Number(coverage.value.included_records || 0)
  if (!total) return null
  return Math.min(100, Math.round((inc / total) * 1000) / 10)
})

// Chart 1: Weak Points Bar Chart (click to drill down)
const weakBarOption = computed(() => {
  const list = (data.value?.weak_points || []).slice(0, 10)
  const isRate = metricMode.value === 'rate'
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: params => {
        const p = params[0]
        const item = list[p.dataIndex]
        if (!item) return ''
        return `<b>${item.knowledge}</b><br/>模块：${item.module} · ${item.group}<br/>出错学生：${item.students} / ${item.total_students} 人（${percent(item.rate)}）<br/>问题事项：${item.items} 项`
      },
    },
    grid: { left: 36, right: 14, top: 18, bottom: 54 },
    xAxis: {
      type: 'category',
      data: list.map(x => x.knowledge.length > 6 ? x.knowledge.slice(0, 6) + '…' : x.knowledge),
      axisLine: { lineStyle: { color: '#dce6f2' } },
      axisTick: { show: false },
      axisLabel: { color: '#475569', fontSize: 11, interval: 0, rotate: 24 },
    },
    yAxis: {
      type: 'value',
      name: isRate ? '%' : '人',
      nameTextStyle: { color: '#94a3b8', fontSize: 11 },
      splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } },
      axisLabel: { color: '#64748b', fontSize: 11 },
    },
    animationDuration: 260,
    series: [{
      type: 'bar',
      barMaxWidth: 24,
      data: list.map(item => ({
        value: isRate ? item.rate : item.students,
        itemStyle: {
          borderRadius: [5, 5, 0, 0],
          color: item.knowledge_id === selectedKp.value ? '#1d4ed8' : '#3b82f6',
        },
      })),
      label: {
        show: true,
        position: 'top',
        fontSize: 11,
        color: '#334155',
        formatter: p => isRate ? `${p.value}%` : `${p.value}`,
      },
    }],
  }
})

function onWeakBarClick(params) {
  const list = (data.value?.weak_points || []).slice(0, 10)
  const item = list[params.dataIndex]
  if (item) selectKnowledge(item.knowledge_id)
}

// Chart 2A: Drilldown Behavior Breakdown
const drilldownOption = computed(() => {
  const behs = (drilldown.value?.behaviors || []).slice(0, 6).reverse()
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: params => {
        const b = behs[params[0].dataIndex]
        return b ? `<div style="max-width:280px;white-space:normal"><b>${b.behavior}</b><br/>涉及学生：${b.students} 人（占该知识点 ${percent(b.rate)}）</div>` : ''
      },
    },
    grid: { left: 138, right: 44, top: 10, bottom: 20 },
    xAxis: {
      type: 'value',
      splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } },
      axisLabel: { color: '#64748b', fontSize: 11 },
    },
    yAxis: {
      type: 'category',
      data: behs.map(b => b.behavior.length > 11 ? b.behavior.slice(0, 11) + '…' : b.behavior),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#334155', fontSize: 11.5 },
    },
    animationDuration: 260,
    series: [{
      type: 'bar',
      barMaxWidth: 16,
      data: behs.map(b => b.students),
      itemStyle: { color: '#0ea5e9', borderRadius: [0, 5, 5, 0] },
      label: { show: true, position: 'right', fontSize: 11, color: '#0369a1', formatter: '{c}人' },
    }],
  }
})

// Chart 2B: Batch Error Rate Area Curve
const batchRateOption = computed(() => {
  const bt = data.value?.batch_trend || { batches: [], error_rates: [] }
  return {
    tooltip: { trigger: 'axis', formatter: '{b}<br/>含错学生占比：{c}%' },
    grid: { left: 38, right: 16, top: 18, bottom: 48 },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: bt.batches,
      axisLine: { lineStyle: { color: '#dce6f2' } },
      axisLabel: { color: '#475569', fontSize: 11, width: 88, overflow: 'truncate', rotate: 20 },
    },
    yAxis: {
      type: 'value',
      max: 100,
      axisLabel: { color: '#64748b', fontSize: 11, formatter: '{value}%' },
      splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } },
    },
    series: [{
      type: 'line',
      smooth: true,
      symbolSize: 7,
      data: bt.error_rates,
      lineStyle: { width: 2.5, color: '#2563eb' },
      itemStyle: { color: '#2563eb' },
      areaStyle: {
        color: {
          type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
          colorStops: [{ offset: 0, color: 'rgba(37, 99, 235, 0.24)' }, { offset: 1, color: 'rgba(37, 99, 235, 0.02)' }],
        },
      },
    }],
  }
})

// Chart 3: Cross-Class Grouped Comparison
const crossClassOption = computed(() => {
  const p = activePair.value
  if (!p) return {}
  const isRate = metricMode.value === 'rate'
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { type: 'scroll', top: 0, right: 4, itemWidth: 10, itemHeight: 10, textStyle: { fontSize: 11.5, color: '#475569' } },
    grid: { left: 36, right: 12, top: 32, bottom: 48 },
    xAxis: {
      type: 'category',
      data: p.items.map(i => i.knowledge.length > 6 ? i.knowledge.slice(0, 6) + '…' : i.knowledge),
      axisLine: { lineStyle: { color: '#dce6f2' } },
      axisLabel: { color: '#475569', fontSize: 11, interval: 0, rotate: 22 },
    },
    yAxis: {
      type: 'value',
      name: isRate ? '%' : '人',
      nameTextStyle: { color: '#94a3b8', fontSize: 11 },
      splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } },
      axisLabel: { color: '#64748b', fontSize: 11 },
    },
    series: [
      {
        name: p.left_class + ' · ' + p.left_assignment,
        type: 'bar',
        barMaxWidth: 15,
        itemStyle: { color: '#2563eb', borderRadius: [4, 4, 0, 0] },
        data: p.items.map(i => isRate ? i.left_rate : i.left_count),
      },
      {
        name: p.right_class + ' · ' + p.right_assignment,
        type: 'bar',
        barMaxWidth: 15,
        itemStyle: { color: '#14b8a6', borderRadius: [4, 4, 0, 0] },
        data: p.items.map(i => isRate ? i.right_rate : i.right_count),
      },
    ],
  }
})

// Chart 4: Aggregated Nature Multi-Line Trend (scrollable single-row legend, never overlaps axis)
const natureTrendOption = computed(() => {
  const bt = data.value?.batch_trend || { batches: [], series: [] }
  const aggregated = bt.series || []
  const colors = ['#2563eb', '#0ea5e9', '#14b8a6', '#f59e0b', '#8b5cf6']
  return {
    color: colors,
    tooltip: { trigger: 'axis' },
    legend: {
      type: 'scroll',
      top: 0,
      left: 0,
      right: 0,
      itemWidth: 10,
      itemHeight: 8,
      itemGap: 12,
      pageIconSize: 10,
      textStyle: { fontSize: 11, color: '#475569' },
    },
    grid: { left: 38, right: 14, top: 34, bottom: 44 },
    xAxis: {
      type: 'category',
      data: bt.batches || [],
      axisLine: { lineStyle: { color: '#dce6f2' } },
      axisTick: { show: false },
      axisLabel: { color: '#475569', fontSize: 10.5, width: 88, overflow: 'truncate', rotate: 20 },
    },
    yAxis: {
      type: 'value',
      splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } },
      axisLabel: { color: '#64748b', fontSize: 11 },
    },
    series: aggregated.map(s => ({
      name: s.name,
      type: 'line',
      smooth: true,
      symbolSize: 5,
      lineStyle: { width: 2 },
      data: s.data,
    })),
  }
})

// Symmetric Semicircle Gauge Builder (value centered cleanly inside arc)
function makeGauge(value, color) {
  return {
    series: [{
      type: 'gauge',
      startAngle: 180,
      endAngle: 0,
      min: 0,
      max: 100,
      radius: '104%',
      center: ['50%', '74%'],
      progress: { show: true, width: 11, roundCap: true, itemStyle: { color } },
      axisLine: { roundCap: true, lineStyle: { width: 11, color: [[1, '#e8eff8']] } },
      pointer: { show: false },
      axisTick: { show: false },
      splitLine: { show: false },
      axisLabel: { show: false },
      detail: {
        valueAnimation: false,
        offsetCenter: [0, '-12%'],
        fontSize: 17,
        fontWeight: 800,
        color: '#0f172a',
        formatter: value == null ? '—' : '{value}%',
      },
      data: [{ value: Number(value || 0) }],
    }],
  }
}

const verifyGaugeOption = computed(() => makeGauge(summary.value.verified_rate, '#2563eb'))
const coverageGaugeOption = computed(() => makeGauge(coverageRate.value, '#14b8a6'))

function caseTags(raw) {
  const tags = splitKnowledgeTags(raw)
  return { shown: tags.slice(0, 2), more: Math.max(0, tags.length - 2) }
}

async function toggleBookmark(recordId) {
  try {
    await props.api(`/workspace/bookmarks/${encodeURIComponent(recordId)}`, { method: 'POST', body: JSON.stringify({}) })
    await load()
  } catch (e) {
    error.value = e.message || '收藏状态更新失败'
  }
}
</script>

<template>
  <div class="diag-page">
    <!-- Sticky Global Filter Bar (flushed cleanly to 58px topbar) -->
    <section class="card filter-bar">
      <div class="filter-controls">
        <span class="filter-tag"><Filter :size="14" /> 诊断范围</span>
        <select :value="classId" class="select select-sm" aria-label="教学班" @change="classId = $event.target.value; assignment = ''; changeScope()">
          <option value="">全部教学班</option>
          <option v-for="c in data?.options?.classes || []" :key="c.id" :value="c.id">{{ c.name }}</option>
        </select>
        <select :value="moduleFilter" class="select select-sm" aria-label="模块" @change="moduleFilter = $event.target.value; assignment = ''; changeScope()">
          <option value="">全部模块</option>
          <option value="Word">Word</option>
          <option value="Excel">Excel</option>
          <option value="PPT">PPT</option>
        </select>
        <select :value="assignmentKey" class="select select-sm" aria-label="作业批次" @change="selectBatch($event.target.value)">
          <option value="">全部作业批次</option>
          <option v-for="a in filteredAssignments" :key="a.id" :value="a.id">{{ a.module }} · {{ data.options.classes.find(c => c.id === a.class_id)?.name }} · {{ a.name }}</option>
        </select>
        <select :value="caliber" class="select select-sm" aria-label="统计口径" @change="caliber = $event.target.value; changeScope()">
          <option value="predicted">采用结果（含预测）</option>
          <option value="verified_only">仅已核验</option>
        </select>
        <div class="seg-tabs">
          <button type="button" class="seg-tab" :class="{ active: metricMode === 'students' }" @click="metricMode = 'students'">学生数</button>
          <button type="button" class="seg-tab" :class="{ active: metricMode === 'rate' }" @click="metricMode = 'rate'">涉及比例</button>
        </div>
        <button type="button" class="btn btn-sm" @click="resetFilters"><RotateCcw :size="13" /> 重置</button>
      </div>
      <button
        type="button"
        class="btn btn-primary btn-sm"
        :disabled="loading || !!error"
        @click="emit('open-prep', { scopeLabel, weakPoints: data?.weak_points || [], caliber })"
      >
        <Sparkles :size="14" /> 生成下节课讲评单
      </button>
    </section>

    <div v-if="error" class="alert-box alert-error">
      <span>{{ error }}</span>
      <button class="btn btn-sm" @click="load">重试</button>
    </div>
    <div v-else-if="loading && !data" class="card card-pad empty-box">正在加载教学诊断看板…</div>

    <div v-else-if="data" class="bi-layout">
      <!-- Left BI Main (72%) -->
      <div class="bi-main">
        <!-- Row 1: Dual KPI Strip Cards -->
        <div class="bi-row-2">
          <section class="card card-pad">
            <div class="card-head" style="margin-bottom:10px">
              <h3 class="card-title"><span class="title-dot"></span> 范围概览 <InfoTip label="人数口径">{{ coverage.denominator_note }}</InfoTip></h3>
              <span class="card-sub">{{ scopeLabel }}</span>
            </div>
            <div class="mini-kpi-3">
              <div class="mk-item">
                <span class="mk-icon blue"><FileText :size="16" /></span>
                <div>
                  <div class="mk-lbl">批改评语</div>
                  <div class="mk-val num">{{ summary.comments }} <small>条</small></div>
                </div>
              </div>
              <div class="mk-item">
                <span class="mk-icon cyan"><Users :size="16" /></span>
                <div>
                  <div class="mk-lbl">已分析学生</div>
                  <div class="mk-val num">{{ summary.students }} <small>人</small></div>
                </div>
              </div>
              <div class="mk-item">
                <span class="mk-icon amber"><AlertCircle :size="16" /></span>
                <div>
                  <div class="mk-lbl">明确问题</div>
                  <div class="mk-val num">{{ summary.issues }} <small>项</small></div>
                </div>
              </div>
            </div>
          </section>

          <section class="card card-pad">
            <div class="card-head" style="margin-bottom:10px">
              <h3 class="card-title"><span class="title-dot cyan"></span> 重点薄弱与核验态势</h3>
            </div>
            <div class="mini-kpi-3">
              <div class="mk-item">
                <span class="mk-icon orange"><TrendingUp :size="16" /></span>
                <div>
                  <div class="mk-lbl">最高涉及比例</div>
                  <div class="mk-val num">{{ percent(summary.max_rate) }}</div>
                </div>
              </div>
              <div class="mk-item">
                <span class="mk-icon green"><CheckCircle2 :size="16" /></span>
                <div>
                  <div class="mk-lbl">已人工核验</div>
                  <div class="mk-val num">{{ percent(summary.verified_rate) }}</div>
                </div>
              </div>
              <div class="mk-item">
                <span class="mk-icon violet"><Star :size="16" /></span>
                <div>
                  <div class="mk-lbl">讲评收藏</div>
                  <div class="mk-val num">{{ data.typical_cases?.bookmarked?.length || 0 }} <small>例</small></div>
                </div>
              </div>
            </div>
          </section>
        </div>

        <!-- Row 2: Interactive Drilldown Master-Detail -->
        <div class="bi-row-2">
          <section class="card card-pad">
            <div class="card-head">
              <h3 class="card-title"><span class="title-dot"></span> 高频薄弱知识点排行</h3>
              <InfoTip label="查看知识点详情">选择柱条可查看对应的错误表现和原文。</InfoTip>
            </div>
            <EChartBox v-if="data.weak_points.length" :option="weakBarOption" height="245px" @chart-click="onWeakBarClick" />
            <div v-else class="empty-box">当前筛选条件下暂无问题数据<button type="button" v-if="classId || assignment || moduleFilter || caliber !== 'predicted'" class="link-btn" @click="resetFilters">重置筛选</button><button type="button" v-else class="link-btn" @click="emit('manage')">管理评语</button></div>
          </section>

          <section class="card card-pad">
            <div class="card-head">
              <h3 class="card-title">
                <span class="title-dot cyan"></span>
                <span v-if="rightChartTab === 'detail' && drilldown">「{{ drilldown.knowledge }}」具体错在哪</span>
                <span v-else>各作业批次出错率波动</span>
              </h3>
              <div class="seg-tabs">
                <button type="button" class="seg-tab" :class="{ active: rightChartTab === 'detail' }" @click="rightChartTab = 'detail'">细项解剖</button>
                <button type="button" class="seg-tab" :class="{ active: rightChartTab === 'trend' }" @click="rightChartTab = 'trend'">批次趋势</button>
              </div>
            </div>
            <template v-if="rightChartTab === 'detail' && drilldown">
              <div class="drill-meta">
                <span class="pill pill-blue">{{ drilldown.module }} · {{ drilldown.group }}</span>
                <span class="card-sub num">涉及 <b>{{ drilldown.students }}/{{ drilldown.total_students }}</b> 人（{{ percent(drilldown.rate) }}）· 共 {{ drilldown.items }} 项</span>
              </div>
              <EChartBox :option="drilldownOption" height="180px" />
              <div class="nature-strip">
                <button v-for="d in drilldown.details" :key="d.name" class="pill pill-slate num" @click="inspect('detail', d.name, drilldown.knowledge + ' · ' + d.name)">
                  {{ d.name }} · {{ d.students }}/{{ d.total_students }}人 · {{ d.items }}项
                </button>
              </div>
            </template>
            <EChartBox v-else :option="batchRateOption" height="245px" />
          </section>
        </div>

        <section class="card card-pad">
          <div class="card-head axis-head">
            <h3 class="card-title"><span class="title-dot teal"></span>事项分析
              <InfoTip label="事项统计">v{{ data.taxonomy_version }} 正式冻结稿。旧三模型事项按原文规则映射。性质含全部事项，其余仅统计明确问题。领域含未定位到知识点的问题；细节仅以细节明确者为分母。共享扣分按组计一次。</InfoTip>
            </h3>
            <div class="seg-tabs">
              <button v-for="(name, key) in axes" :key="key" class="seg-tab" :class="{ active: axis === key }" @click="axis = key">{{ name }}</button>
            </div>
          </div>
          <div class="axis-list">
            <button v-for="row in data.dimensions[axis]" :key="row.id" class="axis-item" :class="{ chosen: selection?.dimension === axis && selection.value === row.id }" @click="inspect(axis, row.id, row.name)">
              {{ row.name }} <b class="num">{{ row.students }}人 · {{ row.items }}项</b>
            </button>
            <div v-if="!data.dimensions[axis].length" class="empty-box">暂无对应事项<button class="link-btn" @click="axis === 'issue_status' ? resetFilters() : (axis = 'issue_status')">{{ axis === 'issue_status' ? '重置筛选' : '查看事项性质' }}</button></div>
          </div>
          <div class="axis-list totals num">
            <span>已定位 {{ summary.operation_items }} 项</span><span>未定位 {{ summary.unassigned_items }} 项</span>
            <span>已知扣分 {{ summary.deduction_total == null ? '未提' : summary.deduction_total + ' 分' }}</span>
            <span>共享 {{ summary.shared_groups }} 组</span><span>未提分值 {{ summary.unpriced_groups }} 组</span>
          </div>
        </section>
        <section v-if="heatRows.length" class="card card-pad">
          <div class="card-head">
            <h3 class="card-title"><span class="title-dot"></span>知识点 × 表现</h3>
            <span class="card-sub">人数 / 事项 <InfoTip label="热力图口径">颜色越深，涉及学生越多。点击数字回查原文；横线表示没有对应事项。</InfoTip></span>
          </div>
          <div class="heat-scroll">
            <table class="heat-table">
              <thead><tr><th scope="col">模块 · 知识点</th><th v-for="col in data.dimensions.manifestation_id" :key="col.id" scope="col">{{ col.name }}</th></tr></thead>
              <tbody><tr v-for="{point, cells} in heatRows" :key="point.knowledge_id">
                <th scope="row"><button class="link-btn" @click="selectKnowledge(point.knowledge_id)">{{ point.module }} · {{ point.knowledge }}</button></th>
                <td v-for="(cell, i) in cells" :key="i">
                  <button v-if="cell" class="heat-cell num" :class="{ chosen: selection?.dimension === 'cell' && selectedKp === point.knowledge_id && selection.value === cell.id }"
                    :style="{ backgroundColor: 'rgba(37, 99, 235,' + (.05 + .32 * cell.students / heatMax) + ')' }"
                    :aria-label="point.knowledge + '，' + cell.behavior + '，' + cell.students + '人，' + cell.items + '项'"
                    @click="inspect('cell', cell.id, point.knowledge + ' · ' + cell.behavior, point.knowledge_id)">{{ cell.students }} / {{ cell.items }}</button>
                  <span v-else>—</span>
                </td>
              </tr></tbody>
            </table>
          </div>
        </section>
        <section v-if="data.evidence.total" ref="evidencePanel" class="card card-pad evidence-panel">
          <div class="card-head axis-head">
            <h3 class="card-title"><BookOpen :size="15" color="#2563eb" /> {{ selection?.name || drilldown?.knowledge }} · 评语原文（{{ data.evidence.total }} 项）</h3>
            <div v-if="data.evidence.total > 6" class="axis-list">
              <button class="btn btn-sm" :disabled="loading || evidencePage === 1" @click="paginate(evidencePage - 1)">上一页</button>
              <span class="num">{{ evidencePage }}/{{ Math.ceil(data.evidence.total / 6) }}</span>
              <button class="btn btn-sm" :disabled="loading || evidencePage * 6 >= data.evidence.total" @click="paginate(evidencePage + 1)">下一页</button>
            </div>
          </div>
          <div class="sample-grid">
            <article v-for="(s, i) in data.evidence.items" :key="s.record_id + ':' + i" class="sample-card">
              <div class="sample-top">
                <span class="pill pill-blue">{{ s.record_id }}</span>
                <button type="button" class="stu-link" @click="emit('open-student', s.student)">{{ s.student }}</button>
                <span class="card-sub">{{ s.assignment }}</span>
                <button
                  type="button"
                  class="star-btn"
                  :class="{ active: s.bookmarked }"
                  :title="s.bookmarked ? '取消收藏' : '收藏进讲评单'"
                  @click="toggleBookmark(s.record_id)"
                >
                  <Star :size="14" :fill="s.bookmarked ? '#f59e0b' : 'none'" />
                </button>
              </div>
              <div class="sample-quote"><mark class="ev-mark">{{ s.evidence || s.text }}</mark></div>
              <details v-if="s.evidence && s.evidence !== s.text" class="card-sub"><summary>完整评语</summary>{{ s.text }}</details>
              <div class="card-sub">{{ [s.module, s.knowledge || s.group, s.optional_detail, s.scope].filter(Boolean).join(' · ') }}</div>
              <div class="card-sub">{{ [s.status_name, s.precision_name].filter(Boolean).join(' · ') }}</div>
              <div v-if="s.issue_status === 'IS01'" class="card-sub">{{ s.deduction_kind === 'shared' ? '共享组 ' + s.deduction_group_id + ' · ' : '' }}{{ deduction(s.deduction_amount) }}</div>
              <div class="sample-foot">
                <span class="sample-beh">{{ s.behavior || (s.issue_status === 'IS01' ? '表现不明' : '') }}</span>
                <button type="button" class="link-mini" @click="emit('open-review', s.record_id)">
                  核验 <ExternalLink :size="11" />
                </button>
              </div>
            </article>
          </div>
        </section>

        <!-- Row 3: Cross-Class Comparison + Coverage Bars -->
        <div class="bi-row-2">
          <section class="card card-pad">
            <div class="card-head">
              <h3 class="card-title"><GitCompare :size="15" color="#2563eb" /> 同题作业对比</h3>
              <div v-if="data.cross_class?.length" class="seg-tabs">
                <button
                  v-for="(pair, idx) in data.cross_class"
                  :key="pair.id"
                  type="button"
                  class="seg-tab"
                  :class="{ active: pairIdx === idx }"
                  @click="pairIdx = idx"
                >
                  {{ pair.module }} · {{ pair.left_class }} / {{ pair.right_class }} · {{ pair.title }}
                </button>
              </div>
            </div>
            <EChartBox v-if="activePair" :option="crossClassOption" height="225px" />
            <div v-else class="empty-box empty-compact">
              <p>暂无同题批次</p>
              <button v-if="classId || assignment" type="button" class="btn btn-soft btn-sm" @click="classId = ''; assignment = ''; load()">
                查看全部教学班
              </button>
              <button type="button" v-else class="link-btn" @click="emit('manage')">管理作业</button>
            </div>
            <div v-if="activePair" class="pair-tags">
              <span v-for="it in activePair.items.slice(0, 4)" :key="it.knowledge" class="pill pill-blue">
                {{ it.knowledge }}：{{ it.left_count }} / {{ it.right_count }} 人
              </span>
            </div>
          </section>

          <section class="card card-pad">
            <div class="card-head">
              <h3 class="card-title"><span class="title-dot teal"></span> 高频知识点涉及学生比例</h3>
              <InfoTip label="学生比例口径">{{ coverage.denominator_note }}</InfoTip>
            </div>
            <div class="cov-list">
              <button
                v-for="c in data.coverage_bars"
                :key="c.knowledge_id"
                type="button"
                class="cov-row"
                :class="{ active: c.knowledge_id === selectedKp }"
                @click="selectKnowledge(c.knowledge_id)"
              >
                <div class="cov-label" :title="c.knowledge">{{ c.module }} · {{ c.knowledge }}</div>
                <div class="cov-track">
                  <div class="cov-fill" :style="{ width: `${c.rate ?? 0}%` }"></div>
                </div>
                <div class="cov-stat num">
                  <b>{{ c.students }}/{{ c.total_students }}</b>
                  <span>{{ percent(c.rate) }}</span>
                </div>
              </button>
            </div>
          </section>
        </div>

        <!-- Row 4: Nature Trend + Symmetric Dual Semicircle Gauges -->
        <div class="bi-row-2">
          <section class="card card-pad">
            <div class="card-head">
              <h3 class="card-title"><span class="title-dot"></span> 各作业批次错误表现趋势</h3>
            </div>
            <EChartBox :option="natureTrendOption" height="215px" />
          </section>

          <div class="gauge-pair">
            <section class="card card-pad gauge-card">
              <div class="card-head" style="margin-bottom:4px">
                <h3 class="card-title"><span class="title-dot"></span> 人工核验覆盖率</h3>
              </div>
              <div class="gauge-body">
                <div class="gauge-nums">
                  <div class="gn-big num">{{ summary.verified_issues ?? 0 }}</div>
                  <div class="gn-sub">已确认事项</div>
                  <div class="gn-big-2 num">{{ summary.issues ?? 0 }}</div>
                  <div class="gn-sub">当前口径事项</div>
                </div>
                <div class="gauge-box">
                  <EChartBox :option="verifyGaugeOption" height="140px" />
                </div>
              </div>

            </section>

            <section class="card card-pad gauge-card">
              <div class="card-head" style="margin-bottom:4px">
                <h3 class="card-title"><span class="title-dot teal"></span> 当前口径分析覆盖</h3>
              </div>
              <div class="gauge-body">
                <div class="gauge-nums">
                  <div class="gn-big num">{{ coverage.included_records }}</div>
                  <div class="gn-sub">纳入统计评语</div>
                  <div class="gn-big-2 num">{{ summary.comments ?? 0 }}</div>
                  <div class="gn-sub">范围批改总数</div>
                </div>
                <div class="gauge-box">
                  <EChartBox :option="coverageGaugeOption" height="140px" />
                </div>
              </div>
              <div class="gauge-foot" :title="coverage.denominator_note">
                未纳入 {{ coverage.excluded_records }} 条
              </div>
            </section>
          </div>
        </div>
      </div>

      <!-- Right Auxiliary Rail (28%) -->
      <aside class="bi-rail">
        <!-- Blue Course Focus Banner Card -->
        <section class="blue-focus-card">
          <div class="bf-top">
            <span class="bf-badge">下节课优先补讲建议</span>
            <span class="bf-scope">{{ scopeLabel }}</span>
          </div>
          <div class="bf-main">
            <div class="bf-kp">{{ summary.top_knowledge || '暂无高发薄弱项' }}</div>
            <div class="bf-sub num"><template v-if="data.weak_points.length">{{ data.weak_points[0].module }} · {{ data.weak_points[0].students }}/{{ data.weak_points[0].total_students }} 人 · <b>{{ percent(summary.top_rate) }}</b></template></div>
          </div>
          <button
            type="button"
            class="bf-btn"
            :disabled="loading"
            @click="emit('open-prep', { scopeLabel, weakPoints: data.weak_points, caliber })"
          >
            <Sparkles :size="14" /> 一键生成课堂讲评备课单
          </button>
        </section>

        <!-- Repeated-Error Student Alerts -->
        <section class="card card-pad">
          <div class="card-head">
            <h3 class="card-title"><span class="title-dot orange"></span> 反复出错学生预警</h3>
          </div>
          <div class="alert-list">
            <button
              v-for="st in data.repeat_students.slice(0, 6)"
              :key="st.modules[0] + st.student"
              type="button"
              class="alert-row"
              @click="emit('open-student', st.student)"
            >
              <span class="ar-dot" :class="st.total_items >= 12 ? 'high' : 'mid'"></span>
              <div class="ar-body">
                <div class="ar-title">
                  <b>匿名学生 {{ st.student }}</b>
                  <span class="pill pill-amber num">{{ st.assignments }} 次作业 · {{ st.total_items }} 项</span>
                </div>
                <div class="ar-desc">反复涉及：{{ st.top_knowledge }}（{{ st.top_count }}次）<template v-if="st.modules?.length"> · {{ st.modules.join('/') }}</template></div>
              </div>
            </button>
            <div v-if="!data.repeat_students.length" class="empty-box" style="padding:18px">暂无跨作业重复错误<button type="button"  class="link-btn" @click="emit('manage')">查看作业</button></div>
          </div>
        </section>

        <!-- Typical Error Cases Table -->
        <section class="card card-pad">
          <div class="card-head">
            <h3 class="card-title"><span class="title-dot"></span> 典型评语案例</h3>
          </div>
          <div class="seg-tabs case-tabs">
            <button type="button" class="seg-tab" :class="{ active: caseTab === 'top_freq' }" @click="caseTab = 'top_freq'">高频多错</button>
            <button type="button" class="seg-tab" :class="{ active: caseTab === 'shared_deduction' }" @click="caseTab = 'shared_deduction'">共享扣分</button>
            <button type="button" class="seg-tab" :class="{ active: caseTab === 'bookmarked' }" @click="caseTab = 'bookmarked'">已收藏({{ data.typical_cases?.bookmarked?.length || 0 }})</button>
          </div>
          <div class="case-table-list">
            <div v-for="c in activeCases.slice(0, 6)" :key="c.id" class="ct-row">
              <div class="ct-main" @click="emit('open-review', c.id)">
                <div class="ct-top">
                  <b class="num">{{ c.id }}</b>
                  <span
                    v-for="tag in caseTags(c.knowledge).shown"
                    :key="tag"
                    class="pill pill-slate ct-pill"
                    :title="tag"
                  >{{ tag }}</span>
                  <span v-if="caseTags(c.knowledge).more > 0" class="pill pill-blue num" :title="c.knowledge">
                    +{{ caseTags(c.knowledge).more }}
                  </span>
                  <span class="pill pill-red num">{{ deduction(c.deduction) }}</span>
                </div>
                <div class="ct-txt">{{ c.excerpt }}</div>
              </div>
              <button
                type="button"
                class="star-btn"
                :class="{ active: c.bookmarked }"
                @click="toggleBookmark(c.id)"
                :title="c.bookmarked ? '取消收藏' : '收藏进讲评单'"
              >
                <Star :size="14" :fill="c.bookmarked ? '#f59e0b' : 'none'" />
              </button>
            </div>
            <div v-if="!activeCases.length" class="empty-box" style="padding:20px">
              {{ caseTab === 'bookmarked' ? '暂无收藏' : '暂无匹配案例' }}
              <button type="button" v-if="caseTab !== 'top_freq'" class="link-btn" @click="caseTab = 'top_freq'">查看高频案例</button>
              <button type="button" v-else class="link-btn" @click="emit('manage')">查看评语</button>
            </div>
          </div>
        </section>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.axis-head, .axis-head .seg-tabs { flex-wrap: wrap; }
.axis-list { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 12px; }
.axis-item { border-radius: 7px; border: 1px solid var(--border); color: var(--ink-2); padding: 8px 10px; background: var(--surface-subtle); cursor: pointer; }
.axis-item b { color: var(--primary); margin-left: 5px; }
.totals { color: var(--ink-2); gap: 6px 16px; margin-top: 12px; }
.heat-scroll { overflow: auto; max-height: 330px; }
.heat-table { width: 100%; font-size: 12px; text-align: center; color: var(--ink-2); border-spacing: 3px; border-collapse: separate; }
.heat-table th { min-width: 74px; background: white; padding: 5px; }
.heat-table thead th { position: sticky; top: 0; z-index: 2; }
.heat-table th:first-child { position: sticky; left: 0; text-align: left; min-width: 128px; max-width: 190px; }
.heat-table thead th:first-child { z-index: 3; }
.heat-cell { color: #0f172a; font-weight: 600; cursor: pointer; border: none; border-radius: 5px; min-height: 34px; width: 100%; }
.heat-cell:hover, .axis-item:hover, .chosen { outline: 2px solid var(--primary); outline-offset: -2px; }
.evidence-panel { scroll-margin-top: 145px; }
.evidence-panel .sample-quote { max-height: 140px; overflow: auto; overflow-wrap: anywhere; }
.diag-page { display: flex; flex-direction: column; gap: 14px; }
.filter-bar {
  padding: 10px 14px; display: flex; align-items: center; justify-content: space-between;
  gap: 10px; flex-wrap: wrap; position: sticky; top: 58px; z-index: 15;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.05);
}
.filter-controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.filter-tag { display: inline-flex; align-items: center; gap: 5px; font-size: 12.5px; font-weight: 700; color: var(--ink-2); }

.bi-layout { display: grid; grid-template-columns: minmax(0, 1fr) 338px; gap: 14px; align-items: start; }
.bi-main { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.bi-rail { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.bi-row-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.bi-row-2 > * { min-width: 0; }

.mini-kpi-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.mk-item { display: flex; align-items: center; gap: 9px; padding: 8px 10px; background: var(--surface-subtle); border: 1px solid #edf2f8; border-radius: 8px; min-width: 0; }
.mk-icon { width: 34px; height: 34px; border-radius: 8px; flex: none; display: grid; place-items: center; }
.mk-icon.blue { background: #dbeafe; color: #1d4ed8; }
.mk-icon.cyan { background: #e0f2fe; color: #0369a1; }
.mk-icon.amber { background: #fef3c7; color: #b45309; }
.mk-icon.orange { background: #ffedd5; color: #c2410c; }
.mk-icon.green { background: #d1fae5; color: #047857; }
.mk-icon.violet { background: #ede9fe; color: #6d28d9; }
.mk-lbl { font-size: 11.5px; color: var(--muted); white-space: nowrap; }
.mk-val { font-size: 17px; font-weight: 800; color: var(--ink); line-height: 1.2; }
.mk-val small { font-size: 11px; font-weight: 500; color: var(--muted); }

.drill-meta { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; margin-bottom: 4px; }
.nature-strip { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }

.sample-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.sample-card { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; background: var(--surface-subtle); display: flex; flex-direction: column; gap: 7px; }
.sample-top { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.stu-link { border: none; background: transparent; color: var(--primary); font-size: 12px; font-weight: 600; padding: 0; }
.stu-link:hover { text-decoration: underline; }
.sample-quote { font-size: 12.5px; line-height: 1.6; }
.sample-foot { display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-top: auto; }
.sample-beh { font-size: 11.5px; color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.link-mini { border: none; background: transparent; color: var(--primary); font-size: 11.5px; font-weight: 600; display: inline-flex; align-items: center; gap: 3px; flex: none; }
.star-btn { margin-left: auto; width: 26px; height: 26px; border-radius: 6px; border: 1px solid var(--border); background: #fff; color: #94a3b8; display: grid; place-items: center; flex: none; }
.star-btn.active { border-color: #fcd34d; background: #fffbeb; color: #d97706; }

.empty-compact { padding: 36px 16px; display: flex; flex-direction: column; align-items: center; gap: 10px; }
.empty-compact p { margin: 0; }
.pair-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }

.cov-list { display: flex; flex-direction: column; gap: 9px; }
.cov-row {
  display: grid; grid-template-columns: 112px minmax(0, 1fr) 86px; align-items: center; gap: 10px;
  padding: 6px 8px; border-radius: 7px; border: 1px solid transparent; background: transparent; text-align: left;
}
.cov-row:hover { background: var(--surface-hover); }
.cov-row.active { background: var(--primary-soft); border-color: #bfdbfe; }
.cov-label { font-size: 12.5px; font-weight: 600; color: var(--ink-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cov-track { height: 8px; border-radius: 999px; background: #e8eff8; overflow: hidden; }
.cov-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, #0ea5e9, #14b8a6); }
.cov-stat { text-align: right; font-size: 12px; display: flex; justify-content: flex-end; gap: 5px; }
.cov-stat b { color: var(--ink); }
.cov-stat span { color: var(--primary); font-weight: 700; }

.gauge-pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; min-width: 0; }
.gauge-card { display: flex; flex-direction: column; justify-content: space-between; min-width: 0; overflow: hidden; }
.gauge-body { display: grid; grid-template-columns: 74px minmax(0, 1fr); align-items: center; gap: 4px; min-width: 0; }
.gauge-nums, .gauge-box { min-width: 0; }
.gn-big { font-size: 18px; font-weight: 800; color: var(--ink); line-height: 1.2; }
.gn-big-2 { font-size: 15px; font-weight: 700; color: var(--ink-2); margin-top: 8px; }
.gn-sub { font-size: 11px; color: var(--muted); }
.gauge-foot {
  margin-top: 4px; padding-top: 6px; border-top: 1px dashed #e6edf7;
  font-size: 11px; color: var(--muted); line-height: 1.4;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}

/* Right Rail */
.blue-focus-card {
  border-radius: var(--radius); padding: 16px 18px; color: #fff;
  background: linear-gradient(135deg, #2563eb 0%, #0ea5e9 100%);
  box-shadow: 0 6px 18px rgba(37, 99, 235, 0.22);
  display: flex; flex-direction: column; gap: 10px;
}
.bf-top { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }
.bf-badge { font-size: 11.5px; font-weight: 700; padding: 2px 8px; border-radius: 999px; background: rgba(255, 255, 255, 0.2); }
.bf-scope { font-size: 11.5px; opacity: 0.88; }
.bf-kp { font-size: 19px; font-weight: 800; line-height: 1.3; }
.bf-sub { font-size: 12.5px; opacity: 0.92; margin-top: 3px; }
.bf-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  height: 34px; border-radius: 7px; border: 1px solid rgba(255, 255, 255, 0.35);
  background: rgba(255, 255, 255, 0.16); color: #fff; font-size: 12.5px; font-weight: 600;
}
.bf-btn:hover { background: rgba(255, 255, 255, 0.26); }

.alert-list { display: flex; flex-direction: column; gap: 6px; }
.alert-row {
  display: flex; align-items: flex-start; gap: 8px; padding: 8px 9px; border-radius: 7px;
  border: 1px solid #edf2f8; background: var(--surface-subtle); text-align: left; width: 100%;
}
.alert-row:hover { border-color: #bfdbfe; background: var(--primary-soft); }
.ar-dot { width: 8px; height: 8px; border-radius: 50%; margin-top: 5px; flex: none; }
.ar-dot.high { background: var(--red); }
.ar-dot.mid { background: var(--amber); }
.ar-body { flex: 1; min-width: 0; }
.ar-title { display: flex; align-items: center; justify-content: space-between; gap: 6px; font-size: 12.5px; margin-bottom: 2px; }
.ar-desc { font-size: 11.5px; color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.case-tabs { width: 100%; margin-bottom: 10px; }
.case-tabs .seg-tab { flex: 1; text-align: center; font-size: 12px; }
.case-table-list { display: flex; flex-direction: column; gap: 7px; }
.ct-row { display: flex; align-items: flex-start; gap: 8px; padding: 8px 9px; border: 1px solid #edf2f8; border-radius: 7px; background: #fff; }
.ct-row:hover { border-color: #cbd9ee; background: #f8fbff; }
.ct-main { flex: 1; min-width: 0; cursor: pointer; }
.ct-top { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; font-size: 12px; margin-bottom: 4px; }
.ct-pill { max-width: 112px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ct-txt { font-size: 12px; color: var(--muted); line-height: 1.45; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }

@media (max-width: 1280px) {
  .bi-layout { grid-template-columns: 1fr; }
  .bi-rail { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .blue-focus-card { grid-column: 1 / -1; }
}
@media (max-width: 960px) {
  .bi-row-2, .sample-grid, .gauge-pair, .bi-rail { grid-template-columns: 1fr; }
  .filter-bar { position: static; }
}
@media (max-width: 560px) {
  .mini-kpi-3 { grid-template-columns: 1fr; }
  .cov-row { grid-template-columns: 88px minmax(0, 1fr) 74px; }
}
</style>
