<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { X, ArrowRight, CheckCircle2, AlertTriangle } from 'lucide-vue-next'
import InfoTip from '../InfoTip.vue'
import {
  alignUnitAcrossRuns, axisLabel, routeMeta, runStateMeta, sliceUnicodeSpans,
} from '../../utils/induction'

const props = defineProps({
  open: { type: Boolean, default: false },
  group: { type: Object, default: null },
  unitId: { type: String, default: '' },
  initialAxis: { type: String, default: 'knowledge' },
  currentRunId: String,
  currentVersionId: String,
})
const emit = defineEmits(['close', 'jump-category'])

const axis = ref(props.initialAxis || 'knowledge')
const comparePair = ref([])

watch(() => props.open, open => { if (open) axis.value = props.initialAxis })
watch(() => [props.open, props.unitId, axis.value], () => { comparePair.value = [] })

const availableAxes = computed(() => {
  const set = new Set((props.group?.runs || []).map(r => r.axis))
  return ['knowledge', 'behavior'].filter(a => set.has(a))
})

const unitObj = computed(() => {
  if (!props.group?.snapshot?.units || !props.unitId) return null
  return props.group.snapshot.units.find(u => u.id === props.unitId) || null
})

const fullRecord = computed(() => {
  if (!unitObj.value) return ''
  return props.group?.snapshot?.records?.[unitObj.value.record_id] || ''
})

const recordSpans = computed(() => {
  if (!fullRecord.value || !unitObj.value) return []
  return sliceUnicodeSpans(fullRecord.value, [{ start: unitObj.value.start, end: unitObj.value.end, primary: true }])
})

const deductionInfo = computed(() => {
  const dg = unitObj.value?.deduction_group
  if (!dg) return null
  const raw = props.group?.snapshot?.deductions?.[dg]
  return raw ? { id: dg, ...raw } : null
})

const rows = computed(() => props.open ? alignUnitAcrossRuns(props.group, props.unitId, axis.value, props.currentRunId, props.currentVersionId) : [])

const pairDetails = computed(() => {
  return comparePair.value
    .map(rid => rows.value.find(r => r.run_id === rid))
    .filter(Boolean)
})

function toggleCompare(runId) {
  if (comparePair.value.includes(runId)) {
    comparePair.value = comparePair.value.filter(x => x !== runId)
  } else if (comparePair.value.length < 2) {
    comparePair.value = [...comparePair.value, runId]
  } else {
    comparePair.value = [comparePair.value[1], runId]
  }
}

function onKeydown(e) {
  if (e.key === 'Escape' && props.open) emit('close')
}
onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div v-if="open" class="drawer-backdrop" @click.self="emit('close')">
    <aside class="drawer-panel align-drawer" role="dialog" aria-label="同题跨路线对齐">
      <div class="drawer-head">
        <div class="ad-head-left">
          <h2>同题跨路线对齐</h2>
          <span class="pill pill-blue num">{{ unitId }}</span>
          <span v-if="unitObj" class="pill pill-slate">{{ unitObj.module }}</span>
        </div>
        <button type="button" class="btn btn-icon btn-sm" aria-label="关闭" @click="emit('close')">
          <X :size="15" />
        </button>
      </div>

      <div class="drawer-body">
        <!-- Fixed Quote Box -->
        <p v-if="!unitObj" role="alert">快照缺少此单元，无法核对原文。</p>
        <section v-else class="quote-card">
          <div class="qc-top">
            <span class="pill pill-blue num">{{ unitObj.record_id }}</span>
            <span class="card-sub num">[{{ unitObj.start }}, {{ unitObj.end }})</span>
            <span v-if="deductionInfo" class="pill pill-amber num">
              {{ deductionInfo.id }} · {{ deductionInfo.text }}
            </span>
            <div v-if="availableAxes.length > 1" class="seg-tabs qc-axis">
              <button
                v-for="a in availableAxes"
                :key="a"
                type="button"
                class="seg-tab"
                :class="{ active: axis === a }"
                @click="axis = a"
              >{{ axisLabel(a) }}</button>
            </div>
          </div>
          <div class="qc-text"><mark class="ev-mark">{{ unitObj.text }}</mark></div>
          <details v-if="fullRecord" class="qc-ctx">
            <summary>完整脱敏评语</summary>
            <div class="qc-full">
              <template v-for="(sp, i) in recordSpans" :key="i">
                <mark v-if="sp.marked" class="ev-mark active">{{ sp.text }}</mark>
                <template v-else>{{ sp.text }}</template>
              </template>
            </div>
          </details>
        </section>

        <!-- Alignment Table -->
        <div class="ad-bar">
          <strong class="ad-sec-title">{{ axisLabel(axis) }} · {{ rows.length }} 条路线</strong>
          <InfoTip label="对读规则">勾选两条路线对读。当前路线按选中版本，其余路线按最新版本。</InfoTip>
        </div>

        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th style="width:36px">对读</th>
                <th>路线</th>
                <th>归属类别</th>
                <th>状态</th>
                <th style="text-align:right">定位</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in rows" :key="r.run_id" :class="{ 'row-picked': comparePair.includes(r.run_id) }">
                <td>
                  <input
                    type="checkbox"
                    :aria-label="`对读 ${r.route}`"
                    :checked="comparePair.includes(r.run_id)"
                    :disabled="!r.category"
                    @change="toggleCompare(r.run_id)"
                  />
                </td>
                <td>
                  <span class="pill pill-blue num">{{ r.route }}</span>
                  <span class="route-sub">{{ routeMeta(r.route).name }} · {{ r.versionId?.toUpperCase() }}</span>
                </td>
                <td>
                  <template v-if="r.category">
                    <b class="cat-name">{{ r.categoryName }}</b>
                    <span class="card-sub num" style="margin-left:6px">{{ r.categoryId }}</span>
                  </template>
                  <span v-else class="card-sub">—</span>
                </td>
                <td>
                  <span v-if="r.status === 'assigned'" class="pill pill-green">已归类</span>
                  <span v-else-if="r.status === 'noise'" class="pill pill-amber">离群</span>
                  <span v-else class="pill pill-slate">{{ r.status === 'uncovered' ? '未覆盖' : runStateMeta(r.status).label }}</span>
                </td>
                <td style="text-align:right">
                  <button
                    v-if="r.category"
                    type="button"
                    class="btn btn-soft btn-sm"
                    @click="emit('jump-category', { runId: r.run_id, categoryId: r.categoryId, axis, versionId: r.versionId })"
                  >
                    查看 <ArrowRight :size="12" />
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="!rows.length" class="empty-box">此模块没有对应路线</div>
        <!-- Side-by-side 2-route definition comparison -->
        <section v-if="pairDetails.length === 2" class="pair-box">
          <div class="pair-head">
            <strong>双路线定义对读</strong>
            <button type="button" class="btn btn-sm" @click="comparePair = []">清除勾选</button>
          </div>
          <div class="pair-grid">
            <article v-for="item in pairDetails" :key="item.run_id" class="pair-card">
              <div class="pc-top">
                <span class="pill pill-blue num">{{ item.route }}</span>
                <b>{{ item.category.name }}</b>
                <span class="card-sub num">{{ item.category.members?.length || 0 }}条</span>
              </div>
              <div class="pc-def">{{ item.category.definition || '未生成定义' }}</div>
              <div class="pc-rule pc-in"><CheckCircle2 :size="12" color="#059669" /> {{ item.category.include || '—' }}</div>
              <div class="pc-rule pc-ex"><AlertTriangle :size="12" color="#d97706" /> {{ item.category.exclude || '—' }}</div>
            </article>
          </div>
        </section>
      </div>
    </aside>
  </div>
</template>

<style scoped>
.align-drawer { width: min(760px, 96vw); }
.ad-head-left { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.quote-card {
  background: var(--surface-subtle); border: 1px solid var(--border); border-left: 4px solid var(--primary);
  border-radius: 8px; padding: 12px 14px; margin-bottom: 16px;
}
.qc-top { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; margin-bottom: 8px; }
.qc-axis { margin-left: auto; }
.qc-text { font-size: 14px; line-height: 1.65; color: var(--ink); }
.qc-ctx { margin-top: 8px; font-size: 12px; color: var(--muted); }
.qc-ctx summary { cursor: pointer; color: var(--primary); font-weight: 500; }
.qc-full { margin-top: 6px; padding: 9px 11px; background: #fff; border: 1px solid var(--border); border-radius: 6px; white-space: pre-wrap; line-height: 1.65; color: var(--ink-2); }

.ad-bar { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
.ad-sec-title { font-size: 13.5px; color: var(--ink); }
.route-sub { margin-left: 6px; font-size: 12px; color: var(--muted); }
.cat-name { font-size: 13px; color: var(--ink); }
.row-picked { background: var(--primary-soft) !important; }

.pair-box { margin-top: 16px; padding-top: 14px; border-top: 1px solid var(--border); }
.pair-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; font-size: 13.5px; }
.pair-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.pair-card { border: 1px solid var(--border); border-radius: 8px; padding: 11px 12px; background: var(--surface-subtle); display: flex; flex-direction: column; gap: 7px; }
.pc-top { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; font-size: 13px; }
.pc-def { font-size: 12.5px; color: var(--ink); line-height: 1.55; }
.pc-rule { font-size: 12px; color: var(--ink-2); line-height: 1.5; display: flex; align-items: flex-start; gap: 5px; }
.pc-rule svg { flex: none; margin-top: 3px; }

@media (max-width: 768px) {
  .pair-grid { grid-template-columns: 1fr; }
}
</style>
