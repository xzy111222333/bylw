<script setup>
import { computed, ref, watch } from 'vue'
import {
  BarChart3, Clock3, ArrowRight, Columns2, FolderOpen,
} from 'lucide-vue-next'
import EChartBox from '../EChartBox.vue'
import InfoTip from '../InfoTip.vue'
import BlindReview from './BlindReview.vue'
import ReferenceAlignment from './ReferenceAlignment.vue'
import { axisLabel, computeRunStats, downloadJson, isMixedCategory, moduleScopeLabel, routeMeta, runStateMeta,
  parseReference, referenceTemplate, structureAgreement } from '../../utils/induction'

const props = defineProps({
  api: { type: Function, required: true },
  groups: { type: Array, default: () => [] },
  activeGroupId: { type: String, default: '' },
})
const emit = defineEmits(['select-group', 'open-taxonomy', 'go-create'])

const selectedAxis = ref('knowledge')
const selectedModule = ref('all')
const subTab = ref('structure')
const pairLeftId = ref('')
const pairRightId = ref('')
const diffOnly = ref(true)

const round = ref(null)
const stage = ref('latest')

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
    return { ...r, version, versionId:edition.id, categories:edition.categories, memberships:edition.memberships,
      quality:edition.quality ?? (version === 1 ? r.quality : null) }
  }))
const candidates = computed(() => (activeGroup.value?.snapshot?.units || []).filter(u =>
  ['candidate', 'confirmed'].includes(u.status) && (selectedModule.value === 'all' || u.module === selectedModule.value)))
const reviewKey = computed(() => JSON.stringify([activeGroup.value?.id, selectedAxis.value, selectedModule.value]))
const reviewSource = computed(() => ({ internal:'内评', holdout:'留出', external:'新题' })[round.value?.mode] || '')
const partition = computed(() => activeGroup.value?.snapshot?.partition)
const study = ref(null)
const studyError = ref('')
const labels = ref(null)
const importError = ref('')
const fileInput = ref(null)
const dimensions = { coverage:'覆盖', evidence:'证据', purity:'无混杂', state:'无污染', granularity:'粒度', distinct:'区分' }
const strength = r => r?.level ? `${r.stages?.join('+') || 'P0'} · ${r.level}` : '未记录'
const units = computed(() => new Map((activeGroup.value?.snapshot?.units || []).map(u => [u.id,u])))
watch(reviewKey, () => {
  labels.value = null
  importError.value = ''
  round.value = null
  if (subTab.value === 'study' && activeGroup.value?.isLocalImport) subTab.value = 'structure'
})
async function importReference(event) {
  const file = event.target.files[0]
  if (!file) return
  event.target.value = ''
  labels.value = null
  importError.value = ''
  const scope = reviewKey.value
  try {
    const text = await file.text()
    if (scope === reviewKey.value) labels.value = parseReference(JSON.parse(text), candidates.value, selectedAxis.value, selectedModule.value)
  } catch (err) {
    if (scope === reviewKey.value) importError.value = err instanceof SyntaxError ? '参考文件不是有效 JSON' : err.message
  }
}
function locate(row, item) {
  emit('open-taxonomy', { groupId:activeGroup.value.id, runId:row.run_id, versionId:row.versionId,
    categoryId:item?.categoryId, unitId:item?.unitId })
}
const variants = { none:'完整', no_abstract:'去抽象', no_cluster:'去聚类', no_revision:'去修订' }
const decimal = n => n == null ? '—' : n.toFixed(2)
const percent = n => n == null ? '—' : `${(100*n).toFixed(1)}%`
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
watch([subTab, reviewKey, () => props.groups.length], async (_, previous, cleanup) => {
  if (subTab.value !== 'study') return
  let stale = false
  cleanup(() => { stale = true })
  study.value = null
  studyError.value = ''
  const query = new URLSearchParams({ axis:selectedAxis.value, module:selectedModule.value })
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
  if (list.length < 2 && subTab.value === 'sidebyside') subTab.value = 'structure'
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
      versionId:r.versionId,
      research:r.research,
      quality:r.quality,
      risks:issues.filter(it => it.review),
      agreement:structureAgreement(r, labels.value),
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
      <!-- Top 4 KPI Cards (mirrors MethodExperimentHub Tab 3) -->
      <div class="eval-kpis">
        <div class="card card-pad">
          <div class="card-sub">脱敏评语记录</div>
          <div class="ek-val num">{{ activeGroup.snapshot?.counts?.records || 0 }} <small>条</small></div>
        </div>
        <div class="card card-pad">
          <div class="card-sub">本模块候选问题</div>
          <div class="ek-val num">{{ candidates.length }} <small>项</small></div>
        </div>
        <div class="card card-pad">
          <div class="card-sub">当前维度路线</div>
          <div class="ek-val num">{{ comparisonRows.length }} <small>条</small></div>
        </div>
        <div class="card card-pad">
          <div class="card-sub">{{ round?.mode === 'internal' ? '建类集内评' : `${reviewSource}盲审` }}</div>
          <div class="ek-val num">
            <template v-if="round">{{ round.reviewers.length }} / {{ round.issued }} <small>份</small></template>
            <span v-else class="ek-pending">未发起</span>
          </div>
        </div>
      </div>

      <!-- Context & Sub-view Bar -->
      <section class="card cmp-bar">
        <div class="cb-left">
          <select class="select select-sm" :value="activeGroup.id" @change="emit('select-group', $event.target.value)">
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
          <select v-if="['structure','sidebyside','alignment'].includes(subTab)" v-model="stage" class="select select-sm" aria-label="版本">
            <option value="latest">各路线最新版</option><option value="original">V1 自动手册</option>
          </select>
        </div>
        <div class="seg-tabs">
          <button type="button" class="seg-tab" :class="{ active: subTab === 'structure' }" @click="subTab = 'structure'">结构与成本</button>
          <button type="button" class="seg-tab" :class="{ active: subTab === 'alignment' }" @click="subTab = 'alignment'">v1.0 对齐</button>
          <button type="button" class="seg-tab" :disabled="pairRuns.length < 2" :class="{ active: subTab === 'sidebyside' }" @click="subTab = 'sidebyside'">双路线对读</button>
          <button v-if="!activeGroup.isLocalImport" type="button" class="seg-tab" :class="{ active: subTab === 'study' }" @click="subTab = 'study'">重复与消融</button>
          <button type="button" class="seg-tab" :class="{ active: subTab === 'blind' }" @click="subTab = 'blind'">独立盲审</button>
        </div>
      </section>

      <!-- SUBTAB 1: STRUCTURE & COST -->
      <template v-if="subTab === 'structure'">
        <section class="card card-pad study">
          <div class="card-head">
            <h3 class="card-title">自动筛查
              <InfoTip label="筛查口径">依次为候选分配率、证据一致率、未提示混杂的成员占比、无状态污染的归属记录占比、无极端粒度的类别占比、无近重复的类别占比。混杂依据去重原文双字集中度、类名匹配及定义提示。</InfoTip>
            </h3>
            <div class="cb-left">
              <input ref="fileInput" hidden type="file" accept=".json" @change="importReference" />
              <button class="btn btn-sm" @click="downloadJson(referenceTemplate(candidates, selectedAxis, selectedModule), '独立标注模板.json')">标注模板</button>
              <button class="btn btn-sm" @click="fileInput.click()">导入人工参考</button>
              <InfoTip label="结构评价">独立标注模板中每个 category_id，确认后将 independent_human 设为 true。仅同一批原文全量归类时计算 ARI 和 B³ 精确率、召回率、F1。</InfoTip>
              <button v-if="labels" class="btn btn-sm" @click="labels = null">清除参考 · {{ labels.size }}</button>
            </div>
          </div>
          <div v-if="importError" class="alert-box alert-error" role="alert">{{ importError }}</div>
          <div class="table-wrap"><table class="data-table">
            <thead><tr><th>路线</th><th>介入 · 权限</th><th>优先复核</th>
              <th v-for="(title,key) in dimensions" :key="key">{{ title }}</th>
              <template v-if="labels"><th>ARI</th><th>B³ P / R / F1</th></template></tr></thead>
            <tbody><tr v-for="row in comparisonRows" :key="row.run_id">
              <td><button class="btn btn-sm" @click="locate(row)">{{ row.route }} · V{{ row.version }}</button></td>
              <td>{{ strength(row.research) }}
                <InfoTip v-if="intervention(row.research)" label="自动阶段实测">{{ intervention(row.research) }}</InfoTip>
              </td>
              <td>
                <details v-if="row.risks.length"><summary>{{ row.risks.length }} 项 · {{ row.risks[0].label }}</summary>
                  <button v-for="it in row.risks" :key="it.id" class="risk-link" @click="locate(row,it)">
                    <b>{{ it.categoryId }} {{ it.label }}</b> · {{ it.detail }}
                    <span v-if="units.has(it.unitId)">{{ it.unitId }} · {{ units.get(it.unitId).text }}</span>
                  </button>
                </details>
                <span v-else>{{ row.quality?.score != null ? '无' : '—' }}</span>
              </td>
              <td v-for="(_,key) in dimensions" :key="key" class="num">{{ row.quality?.parts?.[key] ?? '—' }}</td>
              <template v-if="labels"><td>{{ decimal(row.agreement?.ari) }}</td>
                <td>{{ row.agreement ? [row.agreement.precision,row.agreement.recall,row.agreement.f1].map(decimal).join(' / ') : '无完整归属' }}</td>
              </template>
            </tr></tbody>
          </table></div>
        </section>
        <div class="eval-charts">
          <section class="card card-pad">
            <div class="card-head">
              <h3 class="card-title">
                <BarChart3 :size="15" color="#2563eb" /> 各路线类别粒度分布
                <InfoTip label="结构口径">类别数、单例数与混杂提示反映结构粒度，不代表分类准确率。</InfoTip>
              </h3>
              <span class="pill pill-blue num">{{ comparisonRows.length }} 条路线</span>
            </div>
            <EChartBox :option="granularityOption" height="250px" />
          </section>

          <section class="card card-pad">
            <div class="card-head">
              <h3 class="card-title"><Clock3 :size="15" color="#14b8a6" /> 各路线实测耗时</h3>
              <span class="pill pill-slate num">合计 {{ comparisonRows.reduce((s, r) => s + r.calls, 0) }} 次调用</span>
            </div>
            <EChartBox :option="runtimeOption" height="250px" />
          </section>
        </div>

        <section class="card card-pad">
          <div class="card-head">
            <h3 class="card-title"><span class="title-dot teal"></span> 多路线结构与成本对照表</h3>
            <InfoTip label="分配覆盖">已分配数 / 本模块候选数，不代表准确率。</InfoTip>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>路线</th>
                  <th>方法家族</th>
                  <th>版本 / 状态</th>
                  <th>类别数</th>
                  <th>单例</th>
                  <th>混杂提示</th>
                  <th>分配覆盖</th>
                  <th>未覆盖</th>
                  <th>最大类占比</th>
                  <th>调用</th>
                  <th>耗时</th>
                  <th>{{ reviewSource || '盲审' }}有效覆盖</th>
                  <th style="text-align:right">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in comparisonRows" :key="r.run_id">
                  <td>
                    <span class="pill pill-blue num">{{ r.route }}</span>
                    <b style="margin-left:6px">{{ r.name }}</b>
                  </td>
                  <td><span class="card-sub">{{ r.family }}</span></td>
                  <td>V{{ r.version }} · {{ runStateMeta(r.state).label }}</td>
                  <template v-if="['succeeded','completed','partial'].includes(r.state)">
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
                  <td>{{ r.review?.coverage == null ? '—' : `${r.review.coverage}%` }}</td>
                  <td style="text-align:right">
                    <div class="row-ops">
                      <button v-if="pairRuns.length > 1 && pairRuns.some(p => p.run_id === r.run_id)" type="button" class="btn btn-sm" @click="openPairFor(r.run_id)"><Columns2 :size="12" /> 对读</button>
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

      <ReferenceAlignment v-else-if="subTab === 'alignment'" :key="reviewKey + stage" :api="api" :group-id="activeGroup.id"
        :axis="selectedAxis" :module="selectedModule" :stage="stage" @open="emit('open-taxonomy', $event)" />
      <section v-else-if="subTab === 'study'" class="card card-pad study">
        <div class="card-head">
          <h3 class="card-title">V1 重复实验
            <InfoTip label="匹配规则">匹配本账号相同快照、分区、代码、模块、维度及路线参数的已结束实验。允许种子不同。仅成功运行计入均值，成本含失败尝试。稳定性为每两次共同已归类单元的同类对 Jaccard 均值，剔除无同类对的组合。</InfoTip>
          </h3>
          <button v-if="study" class="btn btn-sm" @click="downloadJson({ ...study, partition }, '重复与消融.json')">导出参数与结果</button>
        </div>
        <div v-if="studyError" role="alert" class="alert-box alert-error">{{ studyError }}</div>
        <div v-else-if="!study" role="status">正在匹配实验…</div>
        <template v-else>
          <div class="cb-left">
            <span class="pill pill-blue">快照 {{ study.snapshot.slice(0,12) }}</span>
            <span v-if="partition" class="pill pill-slate">分区 {{ partition.fingerprint.slice(0,12) }} · 建类 {{ partition.build }} / 留出 {{ partition.holdout }}</span>
            <span v-else class="pill pill-slate">快速开发</span>
            <span class="card-sub">{{ study.config.model }} · {{ study.config.granularity === 'auto' ? '自动粒度' : '固定参数' }} · 种子 {{ study.config.seed }}</span>
          </div>
          <template v-if="study.experiments?.length">
            <h3 class="card-title">同系列方案对照</h3>
            <div class="table-wrap"><table class="data-table">
              <thead><tr><th>实验</th><th>路线</th><th>方案</th><th>介入 · 权限</th><th>轮次 / 种子</th><th>状态</th><th>筛查分</th><th>类别</th><th>分配覆盖</th><th>调用</th><th>秒</th></tr></thead>
              <tbody><tr v-for="x in study.experiments" :key="x.group_id + ':' + x.run_id">
                <td><button class="btn btn-sm" @click="emit('open-taxonomy',{groupId:x.group_id,runId:x.run_id,versionId:'v1'})">{{ x.name }} <ArrowRight :size="12" /></button></td>
                <td>{{ x.route }}</td><td>{{ x.research?.variant || '—' }}</td><td>{{ strength(x.research) }}
                  <InfoTip v-if="intervention(x.research)" label="自动阶段实测">{{ intervention(x.research) }}</InfoTip>
                </td>
                <td>{{ x.repeat }} / {{ x.seed }}</td><td>{{ runStateMeta(x.state).label }}</td><td>{{ x.score ?? '—' }}</td>
                <td>{{ x.categoryCount ?? '—' }}</td><td>{{ x.assignedUnits ?? '—' }} / {{ x.totalUnits ?? '—' }}</td><td>{{ x.calls }}</td><td>{{ decimal(x.seconds) }}</td>
              </tr></tbody>
            </table></div>
          </template>
          <div class="table-wrap"><table class="data-table">
            <thead><tr><th>路线</th><th>成功 / 尝试</th><th>平均类别数</th><th>平均分配覆盖</th><th>稳定性</th><th>有效配对</th><th>总调用</th><th>总耗时（秒）</th></tr></thead>
            <tbody><tr v-for="r in study.rows" :key="r.route+r.ablation">
              <td>{{ r.route }} {{ r.route === 'D1' ? variants[r.ablation] : '' }}</td><td>{{ r.succeeded }} / {{ r.attempts.length }}</td>
              <td>{{ decimal(r.categories) }}</td><td>{{ percent(r.coverage) }}</td>
              <td>{{ r.succeeded < 2 ? '待重复运行' : r.valid_pairs ? percent(r.stability) : '无同类对' }}</td>
              <td>{{ r.valid_pairs }} / {{ r.pairs.length }}</td><td>{{ r.calls }}</td><td>{{ decimal(r.seconds) }}</td>
            </tr></tbody>
          </table></div>
          <template v-if="study.contrasts.length">
            <h3 class="card-title">D1 消融差值 <InfoTip label="对照口径">消融减完整流程，仅配对同种子的成功结果。先按种子求平均，再取差值均值。远程生成不锁定随机性。</InfoTip></h3>
            <div class="table-wrap"><table class="data-table">
              <thead><tr><th>配置</th><th>共同种子</th><th>类别数</th><th>分配覆盖（百分点）</th><th>调用</th><th>耗时（秒）</th></tr></thead>
              <tbody><tr v-for="c in study.contrasts" :key="c.ablation">
                <td>{{ variants[c.ablation] }}</td><td>{{ c.seeds.join('、') || '无配对' }}</td><td>{{ decimal(c.delta.categories) }}</td>
                <td>{{ c.delta.coverage == null ? '—' : decimal(c.delta.coverage*100) }}</td><td>{{ decimal(c.delta.calls) }}</td><td>{{ decimal(c.delta.seconds) }}</td>
              </tr></tbody>
            </table></div>
          </template>
          <details><summary>运行明细</summary>
            <div v-for="r in study.rows" :key="r.route+r.ablation">
              <p v-for="a in r.attempts" :key="a.group_id" class="cb-left">
                <button class="btn btn-sm" @click="emit('open-taxonomy', { groupId:a.group_id, runId:a.run_id })">{{ a.name }} · {{ r.route }}</button>
                <span>{{ a.group_id.slice(0,12) }} · 种子 {{ a.seed }} · {{ runStateMeta(a.state).label }} {{ a.error }}</span>
              </p>
            </div>
          </details>
        </template>
      </section>

      <!-- SUBTAB 2: SIDE-BY-SIDE 2-ROUTE COMPARISON -->
      <section v-else-if="subTab === 'sidebyside'" class="card card-pad">
        <div class="card-head">
          <div class="pair-controls">
            <select v-model="pairLeftId" class="select select-sm" aria-label="左侧手册">
              <option v-for="r in pairRuns" :key="r.run_id" :value="r.run_id">{{ r.route }} · {{ routeMeta(r.route).name }} V{{ r.version }}</option>
            </select>
            <span class="card-sub">对比</span>
            <select v-model="pairRightId" class="select select-sm" aria-label="右侧手册">
              <option v-for="r in pairRuns" :key="r.run_id" :disabled="r.run_id === pairLeftId" :value="r.run_id">{{ r.route }} · {{ routeMeta(r.route).name }} V{{ r.version }}</option>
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

      <BlindReview v-show="subTab === 'blind'" :key="reviewKey" :api="api" :group="activeGroup"
        :axis="selectedAxis" :module="selectedModule" :runs="scopedRuns" :count="candidates.length"
        @summary="round = $event" />
    </template>
  </div>
</template>

<style scoped>
.ind-cmp { display: flex; flex-direction: column; gap: 14px; }
.study { display:grid; grid-template-columns:minmax(0,1fr); gap:14px; font-size:13px; overflow-wrap:anywhere; }
.study summary { cursor:pointer; color:var(--primary); }
.study .table-wrap { overflow-x:auto; }
.risk-link { cursor:pointer; display:block; width:min(320px,70vw); white-space:normal; text-align:left; background:none; border:0; border-top:1px solid var(--border); padding:8px 0; color:var(--ink); }
.risk-link span { display:block; color:var(--primary); margin-top:4px; }
.risk-link:hover { text-decoration:underline; }
.empty-ops { display: flex; justify-content: center; gap: 8px; margin-top: 12px; }

.eval-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.ek-val { font-size: 24px; font-weight: 800; color: var(--ink); margin-top: 4px; }
.ek-val small { font-size: 12px; font-weight: 500; color: var(--muted); }
.ek-pending { font-size: 17px; font-weight: 700; color: var(--muted); }

.cmp-bar { padding: 10px 14px; display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.cmp-bar .seg-tabs, .study .card-head { flex-wrap:wrap; gap:6px; }
.cb-left { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

.eval-charts { display: grid; grid-template-columns: 1.05fr 1fr; gap: 14px; }
.row-ops { display: inline-flex; align-items: center; gap: 6px; }
.pair-controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.diff-toggle { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--ink-2); cursor: pointer; }

@media (max-width: 1024px) {
  .eval-charts { grid-template-columns: 1fr; }
  .eval-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
  .eval-kpis { grid-template-columns: 1fr; }
}
</style>
