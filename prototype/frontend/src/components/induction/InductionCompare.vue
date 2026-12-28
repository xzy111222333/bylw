<script setup>
import { computed, ref, shallowRef, watch } from 'vue'
import {
  BarChart3, Clock3, ArrowRight, Columns2, FolderOpen,
} from 'lucide-vue-next'
import EChartBox from '../EChartBox.vue'
import InfoTip from '../InfoTip.vue'
import BlindReview from './BlindReview.vue'
import ReferenceAlignment from './ReferenceAlignment.vue'
import {
  axisLabel, computeRunStats, downloadJson, isMixedCategory, moduleScopeLabel, routeMeta, runStateMeta,
} from '../../utils/induction'

const props = defineProps({
  api: { type: Function, required: true },
  groups: { type: Array, default: () => [] },
  activeGroupId: { type: String, default: '' },
})
const emit = defineEmits(['select-group', 'open-taxonomy', 'go-create'])

const selectedAxis = ref('knowledge')
const selectedModule = ref('all')
const subTab = ref('alignment')
const pairLeftId = ref('')
const pairRightId = ref('')
const diffOnly = ref(true)

const round = ref(null)
const stage = ref('latest')
const alignmentSummary = shallowRef(null)
const promptRoute = ref('')
const promptCalls = shallowRef([])
const promptBusy = ref(false)
const promptError = ref('')

const activeGroup = computed(() =>
  props.groups.find(g => g.id === props.activeGroupId) || props.groups[0] || null
)

const availableAxes = computed(() => {
  const set = new Set((activeGroup.value?.runs || []).map(r => r.axis))
  return ['knowledge', 'behavior'].filter(a => set.has(a))
})

const scopedRuns = computed(() => (activeGroup.value?.runs || [])
  .filter(r => r.axis === selectedAxis.value && r.module === selectedModule.value)
  .map(r => {
    const version = stage.value === 'latest' ? r.versions.length : 1
    const edition = r.versions[version - 1]
    return {
      ...r,
      version,
      versionId: edition.id,
      categories: edition.categories,
      memberships: edition.memberships,
      quality: edition.quality ?? (version === 1 ? r.quality : null),
    }
  }))

const candidates = computed(() => (activeGroup.value?.snapshot?.units || []).filter(u =>
  ['candidate', 'confirmed'].includes(u.status) && (selectedModule.value === 'all' || u.module === selectedModule.value)))

const reviewKey = computed(() => JSON.stringify([activeGroup.value?.id, selectedAxis.value, selectedModule.value]))
const reviewSource = computed(() => ({ internal: '内评', holdout: '留出', external: '新题' })[round.value?.mode] || '')
const partition = computed(() => activeGroup.value?.snapshot?.partition)
const study = ref(null)
const studyError = ref('')

const strength = r => r?.level ? `${r.stages?.join('+') || 'P0'} · ${r.level}` : '未记录'
const versionText = v => (v === 1 ? '初始版' : `修订 ${v}`)

watch(reviewKey, () => {
  round.value = null
  alignmentSummary.value = null
  if (subTab.value === 'study' && activeGroup.value?.isLocalImport) subTab.value = 'alignment'
})

watch(stage, () => {
  alignmentSummary.value = null
})

function locate(row, item) {
  emit('open-taxonomy', {
    groupId: activeGroup.value.id,
    runId: row.run_id,
    versionId: row.versionId,
    categoryId: item?.categoryId,
    unitId: item?.unitId,
  })
}

const variants = { none: '完整', no_abstract: '去抽象', no_cluster: '去聚类', no_revision: '去修订' }
const decimal = n => n == null ? '—' : n.toFixed(2)
const percent = n => n == null ? '—' : `${(100 * n).toFixed(1)}%`

function intervention(research) {
  const m = research?.metrics
  if (!m) return ''
  return [
    m.p1_count > 0 && `有效增强 ${m.p1_valid}/${m.p1_count} 条`,
    m.constraints != null && `有效关系 ${m.constraints} 对，冲突 ${m.conflicts} 对`,
    m.view_disputes != null && `视角分歧 ${m.view_disputes} 对，送判 ${m.view_pairs ?? 0} 对`,
    m.ambiguous_count != null && `主题歧义 ${m.ambiguous_count} 项`,
    m.noise_count != null && `噪声 ${m.noise_count} 项`,
    m.focus_changed != null && `操作焦点变化 ${m.focus_changed} 项`,
    m.constraints > 0 && m.p2_changed != null && `关系指导${m.p2_changed ? '改变' : '未改变'}划分`,
    m.input_tokens != null && `输入 ${m.input_tokens} Token`,
    m.output_tokens != null && `输出 ${m.output_tokens} Token`,
    m.pairs != null && `关系 ${m.pairs} 对`,
    m.satisfaction != null && `满足率 ${percent(m.satisfaction)}`,
    m.chosen_k != null && `K ${m.chosen_k}`,
    m.splits != null && `拆出 ${m.splits} 类`,
    m.merges != null && `合并减少 ${m.merges} 类`,
    m.moved != null && `移动 ${m.moved} 条`,
  ].filter(Boolean).join(' · ')
}

watch([subTab, reviewKey, () => props.groups.length], async (_, __, cleanup) => {
  if (subTab.value !== 'study' || !activeGroup.value) return
  let stale = false
  cleanup(() => { stale = true })
  study.value = null
  studyError.value = ''
  const query = new URLSearchParams({ axis: selectedAxis.value, module: selectedModule.value })
  try {
    const result = await props.api(`/induction/groups/${activeGroup.value.id}/study?${query}`)
    if (!stale) study.value = result
  } catch (err) {
    if (!stale) studyError.value = err.message
  }
})

const availableModules = computed(() =>
  Array.from(new Set((activeGroup.value?.runs || []).filter(r => r.axis === selectedAxis.value).map(r => r.module).filter(Boolean)))
)

watch([() => activeGroup.value?.id, selectedAxis, availableModules], () => {
  if (!activeGroup.value) return
  if (!availableAxes.value.includes(selectedAxis.value) && availableAxes.value.length) {
    selectedAxis.value = availableAxes.value[0]
  }
  if (!availableModules.value.includes(selectedModule.value)) selectedModule.value = availableModules.value[0] || 'all'
}, { immediate: true })

const pairRuns = computed(() => scopedRuns.value.filter(r => r.categories.length && ['succeeded', 'completed', 'partial'].includes(r.state)))
watch([pairRuns, pairLeftId], ([list]) => {
  if (!list.some(r => r.run_id === pairLeftId.value)) pairLeftId.value = list[0]?.run_id || ''
  if (list.length < 2 && subTab.value === 'sidebyside') subTab.value = 'alignment'
  const other = list.filter(r => r.run_id !== pairLeftId.value)
  if (!other.some(r => r.run_id === pairRightId.value)) pairRightId.value = other[0]?.run_id || ''
}, { immediate: true })

const comparisonRows = computed(() =>
  scopedRuns.value.map(r => {
    const s = computeRunStats(r)
    const issues = r.quality?.items || []
    const mixed = new Set(issues.filter(it => it.type === 'mixed').map(it => it.categoryId))
    const review = round.value?.version === r.version && round.value.reviewers.length
      ? round.value.rows.find(row => row.run_id === r.run_id) : null
    return {
      run_id: r.run_id,
      version: r.version,
      versionId: r.versionId,
      research: r.research,
      review,
      route: r.route,
      name: routeMeta(r.route).name,
      family: routeMeta(r.route).family,
      module: r.module,
      state: r.state,
      calls: r.calls || 0,
      seconds: r.seconds || 0,
      ...s,
      coverage: candidates.value.length ? s.assignedUnits / candidates.value.length : null,
      uncoveredUnits: Math.max(0, candidates.value.length - s.assignedUnits),
      mixedSingletons: r.categories.filter(c => c.members?.length === 1 && (r.quality ? mixed.has(c.id) : isMixedCategory(c))).length,
    }
  })
)

const totalCalls = computed(() => comparisonRows.value.reduce((s, r) => s + r.calls, 0))
const totalSeconds = computed(() => comparisonRows.value.reduce((s, r) => s + r.seconds, 0))
const hasBlindReview = computed(() => Boolean(round.value?.reviewers?.length))

// ECharts 1: Granularity breakdown per route
const granularityOption = computed(() => {
  const rows = comparisonRows.value
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { bottom: 0, textStyle: { fontSize: 11, color: '#64748b' }, itemWidth: 10, itemHeight: 10 },
    grid: { left: 42, right: 16, top: 14, bottom: 38 },
    xAxis: {
      type: 'category',
      data: rows.map(r => r.route),
      axisLine: { lineStyle: { color: '#dce6f2' } },
      axisTick: { show: false },
      axisLabel: { color: '#334155', fontSize: 11.5, fontWeight: 600 },
    },
    yAxis: {
      type: 'value',
      splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } },
      axisLabel: { color: '#64748b', fontSize: 11 },
    },
    series: [
      {
        name: '多例类',
        type: 'bar',
        stack: 'cats',
        barMaxWidth: 26,
        itemStyle: { color: '#2563eb', borderRadius: [0, 0, 3, 3] },
        data: rows.map(r => r.categoryCount - r.singletonCount - r.mixedCount + r.mixedSingletons),
      },
      {
        name: '单例类',
        type: 'bar',
        stack: 'cats',
        barMaxWidth: 26,
        itemStyle: { color: '#0ea5e9' },
        data: rows.map(r => r.singletonCount - r.mixedSingletons),
      },
      {
        name: '混杂提示',
        type: 'bar',
        stack: 'cats',
        barMaxWidth: 26,
        itemStyle: { color: '#f59e0b', borderRadius: [4, 4, 0, 0] },
        data: rows.map(r => r.mixedCount),
      },
    ],
  }
})

// ECharts 2: Runtime latency & call counts
const runtimeOption = computed(() => {
  const rows = comparisonRows.value
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: params => {
        const p = params[0]
        const row = rows[p.dataIndex]
        if (!row) return ''
        return `<b>${row.route} · ${row.name}</b><br/>耗时：${row.seconds.toFixed(1)} s<br/>调用：${row.calls} 次<br/>类别：${row.categoryCount} 类`
      },
    },
    grid: { left: 48, right: 56, top: 14, bottom: 26 },
    xAxis: {
      type: 'value',
      name: '秒',
      nameTextStyle: { color: '#94a3b8', fontSize: 11 },
      splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } },
      axisLabel: { color: '#64748b', fontSize: 11 },
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: rows.map(r => r.route),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#0f172a', fontSize: 11.5, fontWeight: 600 },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 16,
        itemStyle: { color: '#14b8a6', borderRadius: [0, 5, 5, 0] },
        data: rows.map(r => Math.round(r.seconds * 10) / 10),
        label: { show: true, position: 'right', fontSize: 11, color: '#0f766e', formatter: '{c} s' },
      },
    ],
  }
})

// ECharts 3: 效果 vs 大模型调用成本
const costEffectOption = computed(() => {
  const rows = alignmentSummary.value?.rows || []
  if (!rows.length) return null
  const meta = new Map(comparisonRows.value.map(r => [r.route, r]))
  const families = [
    { key: 'A', label: 'A 词汇统计', color: '#64748b' },
    { key: 'B', label: 'B 语义聚类', color: '#0ea5e9' },
    { key: 'C', label: 'C 大模型自主', color: '#7c3aed' },
    { key: 'D', label: 'D 混合融合', color: '#14b8a6' },
  ]
  const series = families.map(family => ({
    name: family.label,
    type: 'scatter',
    symbolSize: value => Math.min(34, 14 + (value?.[4] || 0)),
    itemStyle: { color: family.color, opacity: 0.85 },
    label: {
      show: true,
      position: 'top',
      fontSize: 11,
      color: '#334155',
      formatter: params => params.data.route,
    },
    data: rows
      .filter(row => row.route?.startsWith(family.key) && row.b3_f1 != null)
      .map(row => ({
        value: [row.calls || 0, row.b3_f1, row.seconds || 0, row.pair_f1, meta.get(row.route)?.categoryCount || 0],
        route: row.route,
        name: row.name,
        seconds: row.seconds || 0,
        pairF1: row.pair_f1,
        categories: meta.get(row.route)?.categoryCount || 0,
      })),
  })).filter(series => series.data.length)
  return {
    tooltip: {
      trigger: 'item',
      formatter: params => {
        const d = params.data
        return [
          `<b>${d.route} · ${d.name}</b>`,
          `B³ F1：${d.value[1] == null ? '—' : d.value[1] + '%'}`,
          `成对 F1：${d.pairF1 == null ? '—' : d.pairF1 + '%'}`,
          `调用：${d.value[0]} 次 · 耗时：${Number(d.seconds).toFixed(1)} s`,
          `类别数：${d.categories}`,
        ].join('<br/>')
      },
    },
    legend: { bottom: 0, textStyle: { fontSize: 11, color: '#64748b' }, itemWidth: 10, itemHeight: 10 },
    grid: { left: 52, right: 32, top: 18, bottom: 42 },
    xAxis: {
      type: 'value',
      name: '调用次数',
      nameTextStyle: { color: '#94a3b8', fontSize: 11 },
      min: 0,
      splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } },
      axisLabel: { color: '#64748b', fontSize: 11 },
    },
    yAxis: {
      type: 'value',
      name: 'B³ F1 (%)',
      nameTextStyle: { color: '#94a3b8', fontSize: 11 },
      min: 0,
      max: 100,
      splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } },
      axisLabel: { color: '#64748b', fontSize: 11, formatter: '{value}%' },
    },
    series,
  }
})

async function openPrompts(row) {
  promptRoute.value = `${row.route} · ${row.name}`
  promptCalls.value = []
  promptError.value = ''
  promptBusy.value = true
  try {
    const result = await props.api(`/induction/groups/${activeGroup.value.id}/calls?route=${encodeURIComponent(row.route)}`)
    promptCalls.value = result.calls || []
  } catch (err) {
    promptError.value = err.message
  } finally {
    promptBusy.value = false
  }
}

function closePrompts() {
  promptRoute.value = ''
  promptCalls.value = []
  promptError.value = ''
}

// Side-by-side 2-route unit diff
const leftRun = computed(() => scopedRuns.value.find(r => r.run_id === pairLeftId.value) || null)
const rightRun = computed(() => scopedRuns.value.find(r => r.run_id === pairRightId.value) || null)

const sideBySideRows = computed(() => {
  if (!leftRun.value || !rightRun.value) return []
  const lCats = new Map((leftRun.value.categories || []).map(c => [c.id, c]))
  const rCats = new Map((rightRun.value.categories || []).map(c => [c.id, c]))
  const lMem = new Map(leftRun.value.memberships.map(m => [m.unit_id, m]))
  const rMem = new Map(rightRun.value.memberships.map(m => [m.unit_id, m]))
  const rows = candidates.value.map(unit => {
    const lm = lMem.get(unit.id)
    const rm = rMem.get(unit.id)
    const lc = lm?.category_id ? lCats.get(lm.category_id) : null
    const rc = rm?.category_id ? rCats.get(rm.category_id) : null
    const sameName = lc?.name === rc?.name
    return {
      unit_id: unit.id,
      evidence: unit.text,
      leftName: lc?.name || '未覆盖',
      leftId: lm?.category_id || '',
      rightName: rc?.name || '未覆盖',
      rightId: rm?.category_id || '',
      sameName,
    }
  })
  return diffOnly.value ? rows.filter(r => !r.sameName) : rows
})

function openPairFor(runId) {
  pairLeftId.value = runId
  const other = pairRuns.value.find(r => r.run_id !== runId)
  if (other) pairRightId.value = other.run_id
  subTab.value = 'sidebyside'
}
</script>

<template>
  <div class="ind-cmp">
    <section v-if="!activeGroup || !activeGroup.runs?.length" class="card card-pad empty-box">
      <FolderOpen :size="26" color="#94a3b8" style="margin-bottom:8px" />
      <div>暂无可对比的建类实验结果</div>
      <div class="empty-ops">
        <button type="button" class="btn btn-primary btn-sm" @click="emit('go-create')">新建实验</button>
      </div>
    </section>

    <template v-else>
      <!-- Top 4 Executive KPI Cards -->
      <div class="eval-kpis">
        <div class="card card-pad">
          <div class="card-sub">v1.0 最佳路线（B³ F1）</div>
          <div class="ek-val num">
            <template v-if="alignmentSummary?.topRoute">
              <span class="ek-accent">{{ alignmentSummary.topRoute.route }}</span>
              {{ alignmentSummary.topRoute.b3_f1 != null ? `${alignmentSummary.topRoute.b3_f1}%` : '—' }}
              <small v-if="alignmentSummary.topRoute.ari != null">ARI {{ Number(alignmentSummary.topRoute.ari).toFixed(2) }}</small>
            </template>
            <span v-else-if="alignmentSummary?.loading" class="ek-pending">计算中…</span>
            <span v-else-if="alignmentSummary?.missing" class="ek-pending">待补参考</span>
            <span v-else class="ek-pending">—</span>
          </div>
        </div>
        <div class="card card-pad">
          <div class="card-sub">已评问题 / 候选问题</div>
          <div class="ek-val num">
            <template v-if="alignmentSummary?.known">{{ alignmentSummary.known }} / {{ candidates.length }} <small>项</small></template>
            <template v-else>{{ candidates.length }} <small>项</small></template>
          </div>
        </div>
        <div class="card card-pad">
          <div class="card-sub">参与对比路线</div>
          <div class="ek-val num">{{ comparisonRows.length }} <small>条</small></div>
        </div>
        <div class="card card-pad">
          <div class="card-sub">累计调用 / 耗时</div>
          <div class="ek-val num">
            {{ totalCalls }} <small>次</small>
            <small class="ek-sep">·</small>
            {{ totalSeconds.toFixed(1) }} <small>s</small>
          </div>
        </div>
      </div>

      <!-- Context & Sub-view Bar -->
      <section class="card cmp-bar">
        <div class="cb-left">
          <select class="select select-sm" aria-label="选择实验组" :value="activeGroup.id" @change="emit('select-group', $event.target.value)">
            <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</option>
          </select>
          <div class="seg-tabs">
            <button
              v-for="a in availableAxes"
              :key="a"
              type="button"
              class="seg-tab"
              :class="{ active: selectedAxis === a }"
              @click="selectedAxis = a"
            >{{ axisLabel(a) }}</button>
          </div>
          <select v-model="selectedModule" class="select select-sm" aria-label="模块">
            <option v-for="m in availableModules" :key="m" :value="m">{{ moduleScopeLabel(m) }}</option>
          </select>
          <select v-if="['alignment', 'structure', 'sidebyside'].includes(subTab)" v-model="stage" class="select select-sm" aria-label="产物版本">
            <option value="latest">修订最新版</option>
            <option value="original">初始自动版</option>
          </select>
        </div>
        <div class="seg-tabs">
          <button type="button" class="seg-tab" :class="{ active: subTab === 'alignment' }" @click="subTab = 'alignment'">v1.0 评分</button>
          <button type="button" class="seg-tab" :class="{ active: subTab === 'structure' }" @click="subTab = 'structure'">成本与结构</button>
          <button
            type="button"
            class="seg-tab"
            :disabled="pairRuns.length < 2"
            :title="pairRuns.length < 2 ? '当前实验组仅 1 条路线，请选择含多条路线的实验组' : ''"
            :class="{ active: subTab === 'sidebyside' }"
            @click="subTab = 'sidebyside'"
          >
            双路线对读
            <span v-if="pairRuns.length < 2" class="tab-hint">需≥2路线</span>
          </button>
          <button v-if="!activeGroup.isLocalImport" type="button" class="seg-tab" :class="{ active: subTab === 'study' }" @click="subTab = 'study'">重复与消融</button>
          <button type="button" class="seg-tab" :class="{ active: subTab === 'blind' }" @click="subTab = 'blind'">独立盲审</button>
        </div>
      </section>

      <!-- SUBTAB 1 (DEFAULT): v1.0 REFERENCE ALIGNMENT SCORING -->
      <ReferenceAlignment
        v-show="subTab === 'alignment'"
        :key="reviewKey + stage"
        :api="api"
        :group-id="activeGroup.id"
        :axis="selectedAxis"
        :module="selectedModule"
        :stage="stage"
        @open="emit('open-taxonomy', $event)"
        @summary="alignmentSummary = $event"
      />

      <!-- SUBTAB 2: COST & STRUCTURE -->
      <template v-if="subTab === 'structure'">
        <div class="eval-charts">
          <section class="card card-pad">
            <div class="card-head">
              <h3 class="card-title">
                <BarChart3 :size="15" color="#2563eb" /> 各路线类别粒度分布
                <InfoTip label="结构口径">类别数、单例数与混杂提示仅反映结构分布，不代表分类准确率。</InfoTip>
              </h3>
              <span class="pill pill-blue num">{{ comparisonRows.length }} 条路线</span>
            </div>
            <EChartBox :option="granularityOption" height="250px" />
          </section>

          <section class="card card-pad">
            <div class="card-head">
              <h3 class="card-title"><Clock3 :size="15" color="#14b8a6" /> 各路线实测耗时</h3>
              <span class="pill pill-slate num">合计 {{ totalCalls }} 次调用</span>
            </div>
            <EChartBox :option="runtimeOption" height="250px" />
          </section>
        </div>

        <section v-if="costEffectOption" class="card card-pad">
          <div class="card-head">
            <h3 class="card-title">
              <span class="title-dot"></span> 效果 vs 大模型成本
              <InfoTip label="读图">横轴为调用次数，纵轴为 v1.0 结构得分（B³ F1），气泡大小表示类别数；越靠左上表示用更少调用得到更高结构分。</InfoTip>
            </h3>
          </div>
          <EChartBox :option="costEffectOption" height="320px" />
        </section>

        <section class="card card-pad">
          <div class="card-head">
            <h3 class="card-title">
              <span class="title-dot teal"></span> 多路线结构与成本对照表
              <InfoTip label="分配覆盖">已分配数 / 本模块候选数，不代表准确率。</InfoTip>
            </h3>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>路线</th>
                  <th>介入 · 权限</th>
                  <th>版本 / 状态</th>
                  <th>类别数</th>
                  <th>单例</th>
                  <th>混杂提示</th>
                  <th>分配覆盖</th>
                  <th>未覆盖</th>
                  <th>最大类占比</th>
                  <th>调用</th>
                  <th>耗时</th>
                  <th v-if="hasBlindReview">{{ reviewSource || '盲审' }}有效覆盖</th>
                  <th style="text-align:right">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in comparisonRows" :key="r.run_id">
                  <td>
                    <span class="pill pill-blue num">{{ r.route }}</span>
                    <b style="margin-left:6px">{{ r.name }}</b>
                  </td>
                  <td>
                    {{ strength(r.research) }}
                    <InfoTip v-if="intervention(r.research)" label="介入实测">{{ intervention(r.research) }}</InfoTip>
                  </td>
                  <td>{{ versionText(r.version) }} · {{ runStateMeta(r.state).label }}</td>
                  <template v-if="['succeeded', 'completed', 'partial'].includes(r.state)">
                    <td class="num"><b>{{ r.categoryCount }}</b></td>
                    <td class="num">{{ r.singletonCount }}</td>
                    <td class="num">{{ r.mixedCount }}</td>
                    <td class="num">{{ r.coverage == null ? '—' : `${r.assignedUnits}/${candidates.length}` }}</td>
                    <td class="num">{{ r.uncoveredUnits }}</td>
                    <td class="num">{{ r.maxShare == null ? '—' : `${Math.round(r.maxShare * 100)}%` }}</td>
                  </template>
                  <td v-else colspan="6">—</td>
                  <td class="num">{{ r.calls }}</td>
                  <td class="num">{{ r.seconds ? `${r.seconds.toFixed(1)} s` : '—' }}</td>
                  <td v-if="hasBlindReview">{{ r.review?.coverage == null ? '—' : `${r.review.coverage}%` }}</td>
                  <td style="text-align:right">
                    <div class="row-ops">
                      <button v-if="pairRuns.length > 1 && pairRuns.some(p => p.run_id === r.run_id)" type="button" class="btn btn-sm" @click="openPairFor(r.run_id)"><Columns2 :size="12" /> 对读</button>
                      <button type="button" class="btn btn-soft btn-sm" @click="openPrompts(r)">提示词</button>
                      <button type="button" class="btn btn-soft btn-sm" @click="locate(r)">
                        体系 <ArrowRight :size="12" />
                      </button>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>

      <div v-if="promptRoute" class="prompt-modal" role="dialog" aria-label="提示词与调用过程">
        <div class="card card-pad prompt-panel">
          <div class="card-head">
            <h3 class="card-title">提示词与调用过程 · {{ promptRoute }}</h3>
            <button type="button" class="btn btn-sm" @click="closePrompts">关闭</button>
          </div>
          <div v-if="promptBusy" class="empty-box">正在读取调用记录…</div>
          <div v-else-if="promptError" class="alert-box alert-error">{{ promptError }}</div>
          <div v-else-if="!promptCalls.length" class="empty-box">该路线没有大模型调用（纯本地方法）。</div>
          <div v-else class="prompt-list">
            <details v-for="(call, idx) in promptCalls" :key="call.stage + idx" class="prompt-item">
              <summary>
                <b>{{ call.stage }}</b>
                <span class="pill pill-slate">{{ call.state }}</span>
                <span class="prompt-meta">{{ Number(call.seconds || 0).toFixed(1) }} s</span>
              </summary>
              <pre class="prompt-text">{{ call.prompt }}</pre>
            </details>
          </div>
        </div>
      </div>

      <!-- SUBTAB 3: REPEAT & ABLATION STUDY -->
      <section v-else-if="subTab === 'study'" class="card card-pad study">
        <div class="card-head">
          <h3 class="card-title">
            <span class="title-dot"></span> 重复实验与消融对照
            <InfoTip label="匹配规则">匹配本账号相同快照、分区、代码、模块、维度及路线参数的已结束实验（允许种子不同）。仅成功运行计入均值，成本含失败尝试。稳定性为共同已归类单元同类对的 Jaccard 均值。</InfoTip>
          </h3>
          <button v-if="study" type="button" class="btn btn-sm" @click="downloadJson({ ...study, partition }, '重复与消融.json')">导出结果</button>
        </div>
        <div v-if="studyError" role="alert" class="alert-box alert-error">{{ studyError }}</div>
        <div v-else-if="!study" class="empty-box" role="status">正在匹配同条件实验…</div>
        <template v-else>
          <div class="cb-left">
            <span class="pill pill-blue">快照 {{ study.snapshot.slice(0, 12) }}</span>
            <span v-if="partition" class="pill pill-slate">分区 {{ partition.fingerprint.slice(0, 12) }} · 建类 {{ partition.build }} / 留出 {{ partition.holdout }}</span>
            <span v-else class="pill pill-slate">快速开发</span>
            <span class="card-sub">{{ study.config.model }} · {{ study.config.granularity === 'auto' ? '自动粒度' : '固定参数' }} · 种子 {{ study.config.seed }}</span>
          </div>
          <template v-if="study.experiments?.length">
            <h3 class="card-title">同系列方案对照</h3>
            <div class="table-wrap"><table class="data-table num">
              <thead><tr><th>实验</th><th>路线</th><th>方案</th><th>介入 · 权限</th><th>轮次 / 种子</th><th>状态</th><th>类别</th><th>分配覆盖</th><th>调用</th><th>耗时（秒）</th></tr></thead>
              <tbody><tr v-for="x in study.experiments" :key="x.group_id + ':' + x.run_id">
                <td><button type="button" class="btn btn-sm" @click="emit('open-taxonomy', { groupId: x.group_id, runId: x.run_id, versionId: 'v1' })">{{ x.name }} <ArrowRight :size="12" /></button></td>
                <td>{{ x.route }}</td>
                <td>{{ x.research?.variant || '—' }}</td>
                <td>
                  {{ strength(x.research) }}
                  <InfoTip v-if="intervention(x.research)" label="介入实测">{{ intervention(x.research) }}</InfoTip>
                </td>
                <td>{{ x.repeat }} / {{ x.seed }}</td>
                <td>{{ runStateMeta(x.state).label }}</td>
                <td>{{ x.categoryCount ?? '—' }}</td>
                <td>{{ x.assignedUnits ?? '—' }} / {{ x.totalUnits ?? '—' }}</td>
                <td>{{ x.calls }}</td>
                <td>{{ decimal(x.seconds) }}</td>
              </tr></tbody>
            </table></div>
          </template>
          <div class="table-wrap"><table class="data-table num">
            <thead><tr><th>路线</th><th>成功 / 尝试</th><th>平均类别数</th><th>平均分配覆盖</th><th>稳定性</th><th>有效配对</th><th>总调用</th><th>总耗时（秒）</th></tr></thead>
            <tbody><tr v-for="r in study.rows" :key="r.route + r.ablation">
              <td>{{ r.route }} {{ r.route === 'D1' ? variants[r.ablation] : '' }}</td>
              <td>{{ r.succeeded }} / {{ r.attempts.length }}</td>
              <td>{{ decimal(r.categories) }}</td>
              <td>{{ percent(r.coverage) }}</td>
              <td>{{ r.succeeded < 2 ? '待重复运行' : r.valid_pairs ? percent(r.stability) : '无同类对' }}</td>
              <td>{{ r.valid_pairs }} / {{ r.pairs.length }}</td>
              <td>{{ r.calls }}</td>
              <td>{{ decimal(r.seconds) }}</td>
            </tr></tbody>
          </table></div>
          <template v-if="study.contrasts.length">
            <h3 class="card-title">D1 消融差值 <InfoTip label="对照口径">消融减完整流程，仅配对同种子的成功结果。先按种子求平均，再取差值均值。</InfoTip></h3>
            <div class="table-wrap"><table class="data-table num">
              <thead><tr><th>配置</th><th>共同种子</th><th>类别数</th><th>分配覆盖（百分点）</th><th>调用</th><th>耗时（秒）</th></tr></thead>
              <tbody><tr v-for="c in study.contrasts" :key="c.ablation">
                <td>{{ variants[c.ablation] }}</td>
                <td>{{ c.seeds.join('、') || '无配对' }}</td>
                <td>{{ decimal(c.delta.categories) }}</td>
                <td>{{ c.delta.coverage == null ? '—' : decimal(c.delta.coverage * 100) }}</td>
                <td>{{ decimal(c.delta.calls) }}</td>
                <td>{{ decimal(c.delta.seconds) }}</td>
              </tr></tbody>
            </table></div>
          </template>
          <details><summary>运行明细</summary>
            <div v-for="r in study.rows" :key="r.route + r.ablation">
              <p v-for="a in r.attempts" :key="a.group_id" class="cb-left">
                <button type="button" class="btn btn-sm" @click="emit('open-taxonomy', { groupId: a.group_id, runId: a.run_id })">{{ a.name }} · {{ r.route }}</button>
                <span>种子 {{ a.seed }} · {{ runStateMeta(a.state).label }} {{ a.error }}</span>
              </p>
            </div>
          </details>
        </template>
      </section>

      <!-- SUBTAB 4: SIDE-BY-SIDE 2-ROUTE COMPARISON -->
      <section v-else-if="subTab === 'sidebyside'" class="card card-pad">
        <div class="card-head">
          <div class="pair-controls">
            <select v-model="pairLeftId" class="select select-sm" aria-label="左侧手册">
              <option v-for="r in pairRuns" :key="r.run_id" :value="r.run_id">{{ r.route }} · {{ routeMeta(r.route).name }}（{{ versionText(r.version) }}）</option>
            </select>
            <span class="card-sub">对比</span>
            <select v-model="pairRightId" class="select select-sm" aria-label="右侧手册">
              <option v-for="r in pairRuns" :key="r.run_id" :disabled="r.run_id === pairLeftId" :value="r.run_id">{{ r.route }} · {{ routeMeta(r.route).name }}（{{ versionText(r.version) }}）</option>
            </select>
          </div>
          <label class="diff-toggle">
            <input v-model="diffOnly" type="checkbox" />
            <span>仅看类别名不同</span>
          </label>
        </div>

        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>问题单元</th>
                <th>原文证据</th>
                <th>{{ leftRun?.route || '路线 A' }} 归类</th>
                <th>{{ rightRun?.route || '路线 B' }} 归类</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in sideBySideRows" :key="row.unit_id">
                <td class="num"><b>{{ row.unit_id }}</b></td>
                <td>{{ row.evidence }}</td>
                <td>
                  <span class="pill pill-blue num">{{ row.leftId || '—' }}</span>
                  <span style="margin-left:6px">{{ row.leftName }}</span>
                </td>
                <td>
                  <span class="pill pill-violet num">{{ row.rightId || '—' }}</span>
                  <span style="margin-left:6px">{{ row.rightName }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- SUBTAB 5: INDEPENDENT BLIND REVIEW -->
      <BlindReview
        v-show="subTab === 'blind'"
        :key="reviewKey"
        :api="api"
        :group="activeGroup"
        :axis="selectedAxis"
        :module="selectedModule"
        :runs="scopedRuns"
        :count="candidates.length"
        @summary="round = $event"
      />
    </template>
  </div>
</template>

<style scoped>
.ind-cmp { display: flex; flex-direction: column; gap: 14px; }
.study { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; font-size: 13px; overflow-wrap: anywhere; }
.study summary { cursor: pointer; color: var(--primary); }
.study .table-wrap { overflow-x: auto; }
.empty-ops { display: flex; justify-content: center; gap: 8px; margin-top: 12px; }

.eval-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.ek-val { font-size: 23px; font-weight: 800; color: var(--ink); margin-top: 4px; display: flex; align-items: baseline; gap: 6px; flex-wrap: wrap; }
.ek-val small { font-size: 12px; font-weight: 500; color: var(--muted); }
.ek-accent { color: var(--primary); }
.ek-sep { color: var(--border-strong); }
.ek-pending { font-size: 16px; font-weight: 600; color: var(--muted); }

.cmp-bar { padding: 10px 14px; display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.cmp-bar .seg-tabs, .study .card-head { flex-wrap: wrap; gap: 6px; }
.cb-left { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.tab-hint { margin-left: 4px; font-size: 10.5px; font-weight: 500; opacity: 0.78; }

.eval-charts { display: grid; grid-template-columns: 1.05fr 1fr; gap: 14px; }
.row-ops { display: inline-flex; align-items: center; gap: 6px; }
.pair-controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.diff-toggle { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--ink-2); cursor: pointer; }
.prompt-modal { position: fixed; inset: 0; z-index: 60; background: rgba(15, 23, 42, .45); display: flex; align-items: center; justify-content: center; padding: 24px; }
.prompt-panel { width: min(900px, 100%); max-height: 82vh; overflow: auto; display: flex; flex-direction: column; gap: 10px; }
.prompt-list { display: flex; flex-direction: column; gap: 8px; }
.prompt-item { border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; }
.prompt-item summary { cursor: pointer; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.prompt-meta { color: var(--muted); font-size: 12px; }
.prompt-text { margin: 8px 0 0; padding: 10px; background: #f8fafc; border-radius: 6px; white-space: pre-wrap; word-break: break-word; font-size: 12px; line-height: 1.55; max-height: 320px; overflow: auto; }

@media (max-width: 1024px) {
  .eval-charts { grid-template-columns: 1fr; }
  .eval-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
  .eval-kpis { grid-template-columns: 1fr; }
}
</style>
