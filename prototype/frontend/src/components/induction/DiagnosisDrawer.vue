<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { X, ArrowRight, GitMerge } from 'lucide-vue-next'
import InfoTip from '../InfoTip.vue'

const props = defineProps({
  open: { type: Boolean, default: false },
  items: { type: Array, default: () => [] },
  categories: { type: Array, default: () => [] },
  units: { type: Map, required: true },
  routeLabel: { type: String, default: '' },
})
const emit = defineEmits(['close', 'select-category', 'merge-pair', 'align-unit'])
const byId = computed(() => new Map(props.categories.map(c => [c.id, c])))
const filterType = ref('alerts')

const tabs = [
  { key: 'alerts', label: '需核查' },
  { key: 'review', label: '优先复核' },
  { key: 'state', label: '状态污染' },
  { key: 'mixed', label: '混杂' },
  { key: 'overlap', label: '重复' },
  { key: 'broad', label: '过宽' },
  { key: 'fine', label: '过细' },
  { key: 'uncovered', label: '遗漏' },
  { key: 'evidence_gap', label: '缺证' },
  { key: 'singleton', label: '单例（参考）' },
  { key: 'all', label: '全部' },
]

watch(() => props.open, open => {
  if (!open) return
  if (props.items.some(it => it.review)) filterType.value = 'review'
  else if (props.items.some(it => it.type !== 'singleton')) filterType.value = 'alerts'
  else filterType.value = 'singleton'
}, { immediate: true })

const counts = computed(() => {
  const map = Object.fromEntries(tabs.map(t => [t.key, 0]))
  map.all = props.items.length
  for (const it of props.items) {
    if (map[it.type] != null) map[it.type] += 1
    if (it.type !== 'singleton') map.alerts += 1
    if (it.review) map.review += 1
  }
  return map
})

const visibleTabs = computed(() => tabs.filter(t => ['alerts', 'all'].includes(t.key) || counts.value[t.key] > 0))

const filtered = computed(() => {
  if (filterType.value === 'all') return props.items
  if (filterType.value === 'alerts') return props.items.filter(it => it.type !== 'singleton')
  if (filterType.value === 'review') return props.items.filter(it => it.review)
  return props.items.filter(it => it.type === filterType.value)
})

function onKeydown(e) {
  if (e.key === 'Escape' && props.open) emit('close')
}
onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div v-if="open" class="drawer-backdrop" @click.self="emit('close')">
    <aside class="drawer-panel diag-drawer" role="dialog" aria-label="数据核查清单">
      <div class="drawer-head">
        <div class="dd-head">
          <h2>
            数据核查
            <InfoTip label="核查说明">用于排查混杂、重复、状态污染及证据错位，不计入 v1.0 评分。单例仅表示当前样本中仅 1 条证据支持，不代表分类错误。</InfoTip>
          </h2>
          <span v-if="routeLabel" class="pill pill-blue">{{ routeLabel }}</span>
          <span class="pill pill-slate num">需核查 {{ counts.alerts }} 项</span>
        </div>
        <button type="button" class="btn btn-icon btn-sm" aria-label="关闭" @click="emit('close')">
          <X :size="15" />
        </button>
      </div>

      <div class="drawer-body">
        <div class="dd-filters">
          <button
            v-for="t in visibleTabs"
            :key="t.key"
            type="button"
            class="dd-chip"
            :class="{ active: filterType === t.key }"
            @click="filterType = t.key"
          >
            {{ t.label }} <span class="num">{{ counts[t.key] }}</span>
          </button>
        </div>

        <div v-if="!filtered.length" class="empty-box">
          当前筛选下无异常项
          <button v-if="filterType !== 'all' && counts.all > 0" type="button" class="link-btn" @click="filterType = 'all'">查看全部</button>
        </div>

        <div v-else class="dd-list">
          <article v-for="it in filtered" :key="it.id" class="dd-card">
            <div class="dd-top">
              <span class="pill" :class="it.cls">{{ it.label }}</span>
              <span v-if="it.priority === 'high'" class="card-sub">高风险</span>
              <b class="dd-name">{{ it.categoryName }}</b>
              <span v-if="it.categoryId" class="card-sub num">{{ it.categoryId }}</span>
            </div>
            <div class="dd-detail">{{ it.detail }}</div>
            <button v-if="units.has(it.unitId)" type="button" class="dd-unit" @click="emit('align-unit', it.unitId); emit('close')">
              {{ units.get(it.unitId).record_id }} [{{ units.get(it.unitId).start }}, {{ units.get(it.unitId).end }}) · {{ units.get(it.unitId).text }}
            </button>
            <details v-if="it.peerCategoryId" class="dd-detail" :open="filterType === 'overlap'">
              <summary>对照定义、边界与原文</summary>
              <div v-for="id in [it.categoryId, it.peerCategoryId]" :key="id" class="dd-peer">
                <strong>{{ id }} · {{ byId.get(id).name }}</strong>
                <div>{{ byId.get(id).definition || '无定义' }}</div>
                <div>纳入：{{ byId.get(id).include || '未提供' }}</div>
                <div>排除：{{ byId.get(id).exclude || '未提供' }}</div>
                <button v-for="uid in byId.get(id).members.slice(0, 2)" :key="uid" type="button" class="dd-unit" @click="emit('align-unit', uid); emit('close')">
                  {{ uid }} · {{ units.get(uid)?.text || '原文缺失' }}
                </button>
              </div>
            </details>
            <div class="dd-ops">
              <button v-if="it.unitId" type="button" class="btn btn-sm" @click="emit('align-unit', it.unitId); emit('close')">
                对照问题 {{ it.unitId }}
              </button>
              <button v-if="it.peerCategoryId" type="button" class="btn btn-sm" @click="emit('select-category', it.peerCategoryId); emit('close')">
                查看 {{ it.peerCategoryId }}
              </button>
              <button
                v-if="it.categoryId"
                type="button"
                class="btn btn-soft btn-sm"
                @click="emit('select-category', it.categoryId); emit('close')"
              >
                定位类别 <ArrowRight :size="12" />
              </button>
              <button
                v-if="it.type === 'overlap' && it.categoryId && it.peerCategoryId"
                type="button"
                class="btn btn-sm"
                @click="emit('merge-pair', { sourceId: it.categoryId, targetId: it.peerCategoryId }); emit('close')"
              >
                <GitMerge :size="12" /> 合并复核
              </button>
            </div>
          </article>
        </div>
      </div>
    </aside>
  </div>
</template>

<style scoped>
.diag-drawer { width: min(560px, 95vw); }
.dd-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.dd-filters { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 14px; }
.dd-chip {
  display: inline-flex; align-items: center; gap: 5px; padding: 4px 10px; border-radius: 999px;
  border: 1px solid var(--border-strong); background: #fff; font-size: 12px; color: var(--ink-2);
}
.dd-chip:hover { border-color: #93c5fd; color: var(--primary); }
.dd-chip.active { background: var(--primary-soft); border-color: var(--primary); color: var(--primary); font-weight: 600; }
.dd-list { display: flex; flex-direction: column; gap: 9px; }
.dd-card { border: 1px solid var(--border); border-radius: 8px; padding: 11px 13px; background: #fff; display: flex; flex-direction: column; gap: 7px; overflow-wrap: anywhere; }
.dd-top { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.dd-name { font-size: 13.5px; color: var(--ink); }
.dd-detail { font-size: 12.5px; color: var(--ink-2); line-height: 1.5; }
.dd-ops { display: flex; flex-wrap: wrap; gap: 7px; }
.dd-peer { margin-top: 6px; padding: 8px; background: var(--primary-soft); border-radius: 6px; }
summary { cursor: pointer; }
.dd-unit { display: block; padding: 5px 0; color: var(--primary); text-align: left; border: none; background: none; cursor: pointer; }
.dd-unit:hover { text-decoration: underline; }
</style>
