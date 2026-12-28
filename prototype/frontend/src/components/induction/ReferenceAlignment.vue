<script setup>
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { Download, Upload, RotateCcw, Trophy } from 'lucide-vue-next'
import InfoTip from '../InfoTip.vue'
import EChartBox from '../EChartBox.vue'
import { downloadJson, routeMeta } from '../../utils/induction'

const props = defineProps({ api: Function, groupId: String, axis: String, module: String, stage: String })
const emit = defineEmits(['open', 'summary'])

const data = shallowRef(null)
const manual = shallowRef(null)
const busy = ref(false)
const error = ref('')
const route = ref('')
const relation = ref('')
const search = ref('')
const file = ref(null)
const unique = ref(false)

const url = `/induction/groups/${props.groupId}/alignment?` + new URLSearchParams({
  axis: props.axis,
  module: props.module,
  stage: props.stage,
})

const metricOf = row => (unique.value ? row.distinct : row.metrics) || null

const rankedResults = computed(() => {
  const list = [...(data.value?.results || [])]
  return list.sort((a, b) => {
    const ma = metricOf(a)
    const mb = metricOf(b)
    const diffB3 = (mb?.b3_f1 ?? -1) - (ma?.b3_f1 ?? -1)
    if (diffB3 !== 0) return diffB3
    const diffAri = (mb?.ari ?? -2) - (ma?.ari ?? -2)
    if (diffAri !== 0) return diffAri
    const diffPair = (mb?.pair_f1 ?? -1) - (ma?.pair_f1 ?? -1)
    if (diffPair !== 0) return diffPair
    return (a.calls ?? 0) - (b.calls ?? 0) || (a.seconds ?? 0) - (b.seconds ?? 0)
  })
})

const active = computed(() => rankedResults.value.find(r => r.route === route.value) || rankedResults.value[0] || null)

const filtered = computed(() => (active.value?.edges || []).filter(e => {
  if (relation.value && relation.value !== e.relation) return false
  const q = search.value.trim().toLowerCase()
  if (!q) return true
  const node = data.value.nodes[e.reference]
  const card = active.value.cards[e.candidate]
  return [e.reference, node?.name, node?.domain, card?.name, card?.definition].join(' ').toLowerCase().includes(q)
}).sort((a, b) => b.count - a.count))

const pct = v => v == null ? '—' : `${v}%`
const dec = v => v == null ? '—' : Number(v).toFixed(4)
const sec = v => v == null ? '—' : `${Number(v).toFixed(1)} s`
const versionLabel = v => (!v || v === 'v1') ? '初始版' : `修订 ${String(v).replace(/^v/i, '')}`

function relationCls(rel) {
  if (rel === '1:1') return 'pill-green'
  if (rel === '1:N') return 'pill-blue'
  if (rel === 'N:1') return 'pill-amber'
  if (rel === 'N:M') return 'pill-red'
  return 'pill-slate'
}

const scoreChartHeight = computed(() => `${Math.max(185, rankedResults.value.length * 36 + 56)}px`)

const scoreChartOption = computed(() => {
  const rows = rankedResults.value
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: params => {
        const idx = params?.[0]?.dataIndex
        const row = rows[idx]
        if (!row) return ''
        const m = metricOf(row)
        return [
          `<b>${row.route} · ${routeMeta(row.route).name}</b>`,
          `B³ F1：${pct(m?.b3_f1)}`,
          `成对 F1：${pct(m?.pair_f1)}`,
          `ARI / AMI：${dec(m?.ari)} / ${dec(m?.ami)}`,
          `应合 / 应分：${pct(m?.pair_recall)} / ${pct(m?.separated)}`,
          `调用 / 耗时：${row.calls ?? 0} 次 / ${sec(row.seconds)}`,
        ].join('<br/>')
      },
    },
    legend: { bottom: 0, textStyle: { fontSize: 11.5, color: '#64748b' }, itemWidth: 10, itemHeight: 10 },
    grid: { left: 52, right: 44, top: 10, bottom: 34 },
    xAxis: {
      type: 'value',
      min: 0,
      max: 100,
      splitLine: { lineStyle: { color: '#eef3f9', type: 'dashed' } },
      axisLabel: { color: '#64748b', fontSize: 11, formatter: '{value}%' },
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: rows.map(r => r.route),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#0f172a', fontSize: 12, fontWeight: 700 },
    },
    series: [
      {
        name: 'B³ F1',
        type: 'bar',
        barMaxWidth: 14,
        itemStyle: { color: '#2563eb', borderRadius: [0, 4, 4, 0] },
        data: rows.map(r => metricOf(r)?.b3_f1 ?? 0),
        label: { show: true, position: 'right', fontSize: 11, color: '#1d4ed8', formatter: '{c}%' },
      },
      {
        name: '成对 F1',
        type: 'bar',
        barMaxWidth: 14,
        itemStyle: { color: '#14b8a6', borderRadius: [0, 4, 4, 0] },
        data: rows.map(r => metricOf(r)?.pair_f1 ?? 0),
      },
    ],
  }
})

watch([data, unique, busy, error], () => {
  const top = rankedResults.value[0] || null
  const m = top ? metricOf(top) : null
  const rows = rankedResults.value.map(row => {
    const rowMetric = metricOf(row) || {}
    return {
      route: row.route,
      name: routeMeta(row.route).name,
      b3_f1: rowMetric.b3_f1 ?? null,
      pair_f1: rowMetric.pair_f1 ?? null,
      pair_precision: rowMetric.pair_precision ?? null,
      pair_recall: rowMetric.pair_recall ?? null,
      ari: rowMetric.ari ?? null,
      ami: rowMetric.ami ?? null,
      calls: row.calls ?? 0,
      seconds: row.seconds ?? 0,
    }
  })
  emit('summary', {
    loading: busy.value,
    error: error.value,
    missing: data.value?.missing || 0,
    source: data.value?.source || '',
    total: data.value?.total || 0,
    known: top?.metrics?.n || 0,
    outside: top?.metrics?.outside || 0,
    uncertain: data.value?.uncertain || 0,
    routeCount: rankedResults.value.length,
    rows,
    topRoute: top ? {
      route: top.route,
      name: routeMeta(top.route).name,
      b3_f1: m?.b3_f1 ?? null,
      ari: m?.ari ?? null,
      pair_f1: m?.pair_f1 ?? null,
      calls: top.calls ?? 0,
      seconds: top.seconds ?? 0,
    } : null,
  })
}, { immediate: true })

const post = body => body ? { method: 'POST', body: JSON.stringify(body) } : {}

async function execute(action) {
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (e) {
    error.value = e instanceof SyntaxError ? '请检查 JSON 格式' : e.message
  } finally {
    busy.value = false
  }
}

async function load(body) {
  const result = await props.api(url, post(body))
  data.value = result
  manual.value = body?.human ? body : null
  route.value = rankedResults.value[0]?.route || ''
  search.value = ''
  relation.value = ''
}

onMounted(() => execute(() => load()))

function importLabels(event) {
  const source = event.target.files[0]
  event.target.value = ''
  if (source) {
    execute(async () => {
      const raw = JSON.parse(await source.text())
      await load(raw?.human ? { human: raw.human, holdout: raw.holdout } : { human: raw })
    })
  }
}

async function save() {
  const blob = await props.api(url + '&format=xlsx', { ...post(manual.value), responseType: 'blob' })
  if (!blob.type.includes('spreadsheet')) throw new Error('当前参考不完整')
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = `v1.0对齐-${props.module}-${props.axis}.xlsx`
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

function open(e) {
  emit('open', {
    groupId: props.groupId,
    runId: active.value.run_id,
    versionId: active.value.version,
    categoryId: e.candidate,
    unitId: e.ids[0],
  })
}
</script>

<template>
  <div class="alignment-wrap" :aria-busy="busy">
    <section class="card card-pad alignment">
      <div class="actions">
        <h3 class="card-title">
          <span class="title-dot"></span>
          v1.0 参考对齐评分
          <span v-if="data?.results" class="pill pill-blue">{{ data.source }}</span>
          <InfoTip label="评分口径">按 v1.0 固定分类体系的成员归属列联计分，不按类别名称或类别数量打分，默认按 B³ F1 降序排列。未归属项在 B³ 中记零，在 ARI / AMI 中各自独立。按教师审核的 v1.0 固定分类体系评分。</InfoTip>
        </h3>
        <button type="button" class="btn btn-sm" :disabled="busy" @click="execute(async () => downloadJson(await api(url + '&format=template'), 'v1.0标注模板.json'))">
          <Download :size="13" /> 下载模板
        </button>
        <input ref="file" hidden type="file" accept=".json" @change="importLabels" />
        <button type="button" class="btn btn-sm" :disabled="busy" @click="file.click()">
          <Upload :size="13" /> 导入人工参考
        </button>
        <InfoTip label="导入格式">按模板填写 category_id，未判定留空，范围外填 UNKNOWN；独立审核后将 independent_human 设为 true。</InfoTip>
        <button v-if="manual" type="button" class="btn btn-sm" :disabled="busy" @click="execute(() => load())">
          <RotateCcw :size="13" /> 返回参考归属
        </button>
        <button v-if="data?.results" type="button" class="btn btn-soft btn-sm" :disabled="busy" @click="execute(save)">
          <Download :size="13" /> 导出对齐表
        </button>
      </div>

      <div v-if="error" class="alert-box alert-error" role="alert">{{ error }}</div>
      <div v-else-if="busy && !data" class="empty-box" role="status">正在计算 v1.0 对齐指标…</div>

      <div v-else-if="data?.missing" class="empty-box">
        <div>当前有 {{ data.missing }} 项缺少 v1.0 参考标注。</div>
        <div class="empty-ops">
          <button type="button" class="btn btn-primary btn-sm" :disabled="busy" @click="file.click()">导入人工参考</button>
          <button type="button" class="btn btn-sm" :disabled="busy" @click="execute(() => load({ generate: true }))">生成参考归属</button>
        </div>
      </div>

      <template v-else-if="active">
        <div class="meta-strip num">
          <span>共 {{ data.total }} 项 · 已知参考 {{ active.metrics.n }} · 范围外 {{ active.metrics.outside }} · 未判定 {{ data.uncertain }}</span>
          <label class="dedup-toggle">
            <input v-model="unique" type="checkbox" />
            <span>去重计分</span>
            <InfoTip label="去重规则">按模块与原文去重后重新计算指标；同文归属不一致时不报去重分。触达与拆合始终按全部证据统计。</InfoTip>
          </label>
        </div>

        <div v-if="rankedResults.length >= 2" class="chart-panel">
          <EChartBox :option="scoreChartOption" :height="scoreChartHeight" />
        </div>

        <div class="table-wrap">
          <table class="data-table num">
            <thead>
              <tr>
                <th v-if="rankedResults.length > 1" style="width:68px">排名</th>
                <th>路线</th>
                <th>
                  B³ F1（综合结构）
                  <InfoTip label="B³ F1">逐题评估所在类别纯度与同类召回的调和平均，衡量整体分组准确度，越高越好。</InfoTip>
                </th>
                <th>
                  ARI
                  <InfoTip label="ARI">调整兰德指数，扣除随机分组影响后的整体一致性，范围 [-1, 1]，越接近 1 越好。</InfoTip>
                </th>
                <th>
                  成对 F1（防乱合/防拆碎）
                  <InfoTip label="成对 F1">应合保持与成对精确率的调和平均，同时惩罚错并和过细拆分。</InfoTip>
                </th>
                <th>
                  应合 / 应分（同类/异类保持）
                  <InfoTip label="应合与应分">应合保持：v1.0 同类问题仍在一起的比例；应分保持：v1.0 异类问题仍分开的比例。</InfoTip>
                </th>
                <th>
                  AMI
                  <InfoTip label="AMI">调整互信息，衡量分组信息一致度，越接近 1 越好。</InfoTip>
                </th>
                <th>
                  参考触达
                  <InfoTip label="参考触达">参考类有成员落入任一候选类的比例，仅反映覆盖广度。</InfoTip>
                </th>
                <th>
                  拆分 / 合并
                  <InfoTip label="拆分与合并">拆分：同一参考类落入多个候选类的个数；合并：多个参考类混入同一候选类的个数。</InfoTip>
                </th>
                <th>候选类</th>
                <th>调用 / 耗时</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(row, idx) in rankedResults"
                :key="row.route"
                :class="{ 'row-selected': active.route === row.route, 'row-top': idx === 0 && rankedResults.length > 1 }"
              >
                <td v-if="rankedResults.length > 1">
                  <span class="rank-badge" :class="idx === 0 ? 'rank-1' : 'rank-n'">
                    <Trophy v-if="idx === 0" :size="11" /> #{{ idx + 1 }}
                  </span>
                </td>
                <td>
                  <button
                    type="button"
                    class="route-select-btn"
                    :class="{ active: active.route === row.route }"
                    @click="route = row.route; relation = ''"
                  >
                    <span class="pill pill-blue">{{ row.route }}</span>
                    <b>{{ routeMeta(row.route).name }}</b>
                    <span class="ver-tag">{{ versionLabel(row.version) }}</span>
                  </button>
                </td>
                <td class="metric-primary">{{ pct(metricOf(row)?.b3_f1) }}</td>
                <td class="metric-strong">{{ dec(metricOf(row)?.ari) }}</td>
                <td>{{ pct(metricOf(row)?.pair_f1) }}</td>
                <td>{{ pct(metricOf(row)?.pair_recall) }} / {{ pct(metricOf(row)?.separated) }}</td>
                <td>{{ dec(metricOf(row)?.ami) }}</td>
                <td>{{ row.metrics.touched }} / {{ row.metrics.supported }}</td>
                <td>{{ row.metrics.split }} / {{ row.metrics.merged }}</td>
                <td>{{ row.metrics.categories }}</td>
                <td>{{ row.calls ?? 0 }} 次 / {{ sec(row.seconds) }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <details v-if="active.transfer" class="fold-block">
          <summary>留出集应用评分 · {{ active.transfer.n }} 项</summary>
          <div class="table-wrap" style="margin-top:8px">
            <table class="data-table num">
              <thead>
                <tr>
                  <th>路线</th>
                  <th>Macro F1</th>
                  <th>Micro F1</th>
                  <th>未知召回</th>
                  <th>低频召回</th>
                  <th>非拒分率</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in rankedResults" :key="row.route">
                  <td><b>{{ row.route }}</b> · {{ routeMeta(row.route).name }}</td>
                  <td v-for="k in ['macro_f1', 'micro_f1', 'unknown_recall', 'rare_recall', 'coverage']" :key="k">
                    {{ pct(row.transfer?.[k]) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-for="e in active.transfer.errors" :key="e.id" class="err-line">
            {{ e.text }} · 参考 {{ e.expected }} / 预测 {{ e.predicted }}
          </p>
        </details>

        <div class="detail-head">
          <h3 class="card-title">
            <span class="title-dot teal"></span>
            {{ active.route }} · {{ routeMeta(active.route).name }} 对齐明细
          </h3>
          <div class="detail-controls">
            <select v-model="relation" class="select select-sm" aria-label="对齐关系">
              <option value="">全部关系</option>
              <option v-for="k in new Set(active.edges.map(e => e.relation))" :key="k">{{ k }}</option>
            </select>
            <input v-model="search" class="input input-sm" aria-label="查找对齐类别" placeholder="搜索知识点或类别…" />
          </div>
        </div>

        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>v1.0 参考</th>
                <th>关系</th>
                <th>候选类别</th>
                <th>证据</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="e in filtered" :key="JSON.stringify([e.reference, e.candidate])">
                <td>{{ data.nodes[e.reference]?.name || (e.reference === 'UNKNOWN' ? '范围外' : '未判定') }}</td>
                <td><span class="pill" :class="relationCls(e.relation)">{{ e.relation }}</span></td>
                <td>
                  <button v-if="e.candidate" type="button" class="link" @click="open(e)">
                    {{ active.cards[e.candidate]?.name || e.candidate }}
                  </button>
                  <span v-else class="card-sub">未分配</span>
                </td>
                <td>
                  <details>
                    <summary>{{ e.count }} 项</summary>
                    <template v-if="data.nodes[e.reference]">
                      <p>{{ data.nodes[e.reference].domain }} · {{ data.nodes[e.reference].rule }}</p>
                      <p v-if="data.nodes[e.reference].granularity">{{ data.nodes[e.reference].granularity }}</p>
                      <p v-if="data.nodes[e.reference].optional_details?.length">细节：{{ data.nodes[e.reference].optional_details.join('、') }}</p>
                    </template>
                    <p v-if="e.candidate && active.cards[e.candidate]">候选定义：{{ active.cards[e.candidate].definition }}</p>
                    <p v-for="uid in e.ids" :key="uid">{{ uid }} · {{ data.evidence[uid] }}</p>
                  </details>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="!filtered.length" class="empty-box" style="padding:14px">没有匹配的对齐关系</div>

        <div class="fold-row">
          <details class="fold-block">
            <summary>参考边界 · {{ data.boundaries.length }} 组</summary>
            <p v-for="b in data.boundaries" :key="b.title"><b>{{ b.title }}</b> · {{ b.rule }}</p>
          </details>
          <details v-if="data.migrations.length" class="fold-block">
            <summary>旧类去向 · {{ data.migrations.length }} 项</summary>
            <p v-for="(m, i) in data.migrations" :key="i">{{ m.old_name }} → {{ data.nodes[m.knowledge_id]?.name || m.decision }} · {{ m.reason }}</p>
          </details>
        </div>
      </template>
    </section>
  </div>
</template>

<style scoped>
.alignment-wrap { display: flex; flex-direction: column; gap: 14px; }
.alignment { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; font-size: 13px; overflow-wrap: anywhere; }
.actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.actions h3 { margin-right: auto; }
.meta-strip {
  display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px;
  padding: 8px 12px; border-radius: 8px; background: var(--surface-subtle); border: 1px solid var(--border);
  font-size: 12.5px; color: var(--ink-2);
}
.dedup-toggle { display: inline-flex; align-items: center; gap: 5px; cursor: pointer; font-weight: 500; }
.chart-panel { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; background: #fff; }
.empty-ops { display: flex; justify-content: center; gap: 8px; margin-top: 10px; }

.table-wrap { overflow-x: auto; }
.data-table th { white-space: nowrap; }
.data-table td { vertical-align: middle; }
.row-selected { background: #f8fbff; }
.row-top td:first-child { border-left: 3px solid var(--primary); }
.rank-badge {
  display: inline-flex; align-items: center; gap: 3px; padding: 2px 8px; border-radius: 999px;
  font-size: 11.5px; font-weight: 700; white-space: nowrap;
}
.rank-1 { background: #dbeafe; color: #1d4ed8; }
.rank-n { background: var(--surface-subtle); color: var(--muted); }

.route-select-btn {
  display: inline-flex; align-items: center; gap: 7px; padding: 4px 8px; border-radius: 7px;
  border: 1px solid transparent; background: transparent; color: var(--ink); font: inherit; cursor: pointer;
  text-align: left;
}
.route-select-btn:hover { background: var(--surface-subtle); border-color: var(--border); }
.route-select-btn.active { background: var(--primary-soft); border-color: #93c5fd; color: var(--primary); }
.ver-tag { font-size: 11px; color: var(--muted); font-weight: 500; }

.metric-primary { font-weight: 800; color: var(--primary); font-size: 13.5px; }
.metric-strong { font-weight: 700; color: var(--ink); }

.detail-head { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; padding-top: 6px; border-top: 1px solid var(--border); }
.detail-controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.detail-controls :is(input, select) { width: auto; max-width: 100%; }

summary, .link { cursor: pointer; color: var(--primary); white-space: nowrap; }
.link { border: none; background: none; padding: 0; text-align: left; white-space: normal; font: inherit; font-weight: 500; }
.link:hover { text-decoration: underline; }
.fold-row { display: flex; flex-direction: column; gap: 8px; }
.fold-block { padding: 8px 12px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface-subtle); }
.err-line { font-size: 12.5px; color: var(--ink-2); }
p { max-width: 68ch; white-space: normal; line-height: 1.65; margin: 6px 0; }
</style>
