<script setup>
import { computed, ref } from 'vue'
import {
  Search, Upload, ChevronDown, ChevronRight, ArrowRight, Plus, FolderOpen,
} from 'lucide-vue-next'
import {
  axisLabel, moduleScopeLabel, routeMeta, runStateMeta,
} from '../../utils/induction'
import { formatDateTime } from '../../utils/format'

const props = defineProps({
  groups: { type: Array, default: () => [] },
  activeGroupId: { type: String, default: '' },
})
const emit = defineEmits(['import-file', 'open-taxonomy', 'go-create', 'refresh', 'cancel'])

const searchQ = ref('')
const axisFilter = ref('all')
const stateFilter = ref('all')
const expandedGroups = ref(new Map())
const presetNames = {
  custom: '自定义', quick: '快速建类', stages: '介入阶段对照', permissions: '后处理权限对照',
  contribution: '分组贡献对照', routes: '九路线对照', uniform: '九路线 · 统一手册', ablation: '融合消融对照',
}

function settings(group) {
  const c = group.config
  const items = [c.model === 'offline' ? '本地运行' : c.model]
  if (group.repeats > 1) items.push(`第 ${group.repeat} / ${group.repeats} 次`)
  if (group.split) items.push(group.split === 'fixed' ? '固定分区' : '快速开发')
  if (c.duplicates) items.push(c.duplicates === 'unique' ? '去重保频' : '保留重复')
  if (c.sampling) items.push(c.sampling === 'diverse' ? '多样采样' : '顺序采样')
  if (c.routes?.some(r => routeMeta(r).params?.includes('k') && !(r === 'D1' && c.ablation === 'no_cluster'))) {
    items.push(c.granularity === 'auto' ? '自动粒度' : `K ${c.k}`)
  }
  if (c.seed != null) items.push(`种子 ${c.seed}`)
  if (c.random_groups) items.push('随机分组')
  return items.join(' · ')
}

function researchLabel({ stages, level, variant, unique }) {
  return [variant, stages?.join('+'), level, unique != null ? `${unique} 个不同问题` : ''].filter(Boolean).join(' · ')
}

const filteredGroups = computed(() => {
  const q = searchQ.value.trim().toLowerCase()
  return props.groups.filter(g => {
    if (q && !`${g.name} ${g.id} ${presetNames[g.config?.preset] || ''}`.toLowerCase().includes(q)) return false
    return true
  })
})

function isExpanded(g, idx) {
  return expandedGroups.value.get(g.id) ?? (props.activeGroupId ? g.id === props.activeGroupId : idx === 0)
}

function filteredRuns(group) {
  return (group.runs || []).filter(r => {
    if (axisFilter.value !== 'all' && r.axis !== axisFilter.value) return false
    if (stateFilter.value !== 'all' && r.state !== stateFilter.value) return false
    return true
  })
}

function groupProgress(group) {
  const list = group.runs || []
  const done = list.filter(r => r.state === 'succeeded').length
  const calls = list.reduce((s, r) => s + Number(r.calls || 0), 0)
  const sec = Math.round(list.reduce((s, r) => s + Number(r.seconds || 0), 0) * 10) / 10
  return { done, total: list.length, calls, sec }
}

function onFileChange(e) {
  const file = e.target.files?.[0]
  e.target.value = ''
  if (file) emit('import-file', file)
}

</script>

<template>
  <div class="ind-runs">
    <!-- Filter Toolbar -->
    <section class="card runs-bar">
      <div class="rb-left">
        <div class="search-wrap">
          <Search :size="13" class="search-ico" />
          <input v-model="searchQ" class="input input-sm search-input" aria-label="搜索实验" placeholder="搜索实验、编号或方案…" />
        </div>
        <select v-model="axisFilter" class="select select-sm" aria-label="维度筛选">
          <option value="all">全部维度</option>
          <option value="knowledge">课程知识点</option>
          <option value="behavior">错误表现</option>
        </select>
        <select v-model="stateFilter" class="select select-sm" aria-label="状态筛选">
          <option value="all">全部状态</option>
          <option value="succeeded">已完成</option>
          <option value="partial">部分产物</option>
          <option value="queued">排队中</option>
          <option value="running">执行中</option>
          <option value="cancelled">已取消</option>
          <option value="failed">失败</option>
        </select>
      </div>
      <div class="rb-right">
        <button type="button" class="btn btn-sm" @click="emit('refresh')">刷新</button>
        <label class="btn btn-soft btn-sm" style="cursor:pointer">
          <Upload :size="13" /> 导入手册 JSON
          <input type="file" accept=".json" hidden @change="onFileChange" />
        </label>
        <button type="button" class="btn btn-primary btn-sm" @click="emit('go-create')">
          <Plus :size="13" /> 新建实验
        </button>
      </div>
    </section>

    <!-- Empty State -->
    <section v-if="!filteredGroups.length" class="card card-pad empty-box">
      <FolderOpen :size="26" color="#94a3b8" style="margin-bottom:8px" />
      <div>暂无建类实验运行记录</div>
      <div class="empty-ops">
        <label class="btn btn-primary btn-sm" style="cursor:pointer">
          <Upload :size="13" /> 导入手册 JSON
          <input type="file" accept=".json" hidden @change="onFileChange" />
        </label>
      </div>
    </section>

    <!-- Experiment Group Accordion List -->
    <div v-else class="grp-list">
      <section v-for="(g, idx) in filteredGroups" :key="g.id" class="card grp-card">
        <button type="button" class="grp-head" :aria-expanded="isExpanded(g, idx)" @click="expandedGroups.set(g.id, !isExpanded(g, idx))">
          <component :is="isExpanded(g, idx) ? ChevronDown : ChevronRight" :size="16" color="#64748b" />
          <div class="gh-main">
            <strong>{{ g.name }}</strong>
            <span class="card-sub num">{{ g.id }} · {{ formatDateTime(g.created_at) }}</span>
          </div>
          <div class="gh-pills num">
            <span v-if="presetNames[g.config?.preset]" class="pill pill-slate">{{ presetNames[g.config.preset] }}</span>
            <span class="pill pill-blue">{{ groupProgress(g).done }} / {{ groupProgress(g).total }} 任务完成</span>
            <span class="pill pill-slate">{{ g.counts.candidates }} 候选问题</span>
            <span v-if="g.source === 'local-import'" class="pill pill-slate">导入</span>
            <span v-else class="pill" :class="runStateMeta(g.status).cls">{{ runStateMeta(g.status).label }}</span>
            <span v-if="groupProgress(g).calls" class="pill pill-slate">{{ groupProgress(g).calls }} 次调用</span>
            <span v-if="groupProgress(g).sec" class="pill pill-slate">{{ groupProgress(g).sec }} s</span>
          </div>
        </button>

        <div v-if="isExpanded(g, idx)" class="grp-body">
          <div v-if="g.config" class="cli-strip">
            <span>{{ settings(g) }}</span>
            <button v-if="['queued','running'].includes(g.status)" class="btn btn-sm" @click="emit('cancel', g.id)">取消未完成任务</button>
          </div>
          <div v-if="g.error" class="alert-box alert-error">{{ g.error }}</div>

          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>路线</th>
                  <th>维度</th>
                  <th>范围</th>
                  <th>状态</th>
                  <th>类别数</th>
                  <th>已归类 / 候选</th>
                  <th>调用</th>
                  <th>耗时</th>
                  <th style="text-align:right">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="r in filteredRuns(g)" :key="r.run_id">
                  <td>
                    <span class="pill pill-blue num">{{ r.route }}</span>
                    <span class="r-name" :title="r.method">{{ routeMeta(r.route).name }}</span>
                    <div v-if="r.research" class="card-sub">{{ researchLabel(r.research) }}</div>
                  </td>
                  <td>{{ axisLabel(r.axis) }}</td>
                  <td>{{ moduleScopeLabel(r.module) }}</td>
                  <td>
                    <span class="pill" :class="runStateMeta(r.state).cls">{{ runStateMeta(r.state).label }}</span>
                  </td>
                  <td class="num"><b>{{ r.categoryCount ?? '—' }}</b></td>
                  <td class="num">
                    <template v-if="r.totalUnits">
                      {{ r.assignedUnits ?? '—' }} / {{ r.totalUnits }}
                    </template>
                    <span v-else class="card-sub">—</span>
                  </td>
                  <td class="num">{{ r.calls }}</td>
                  <td class="num">{{ r.seconds ? `${r.seconds.toFixed(1)} s` : '—' }}</td>
                  <td style="text-align:right">
                    <button
                      v-if="r.categoryCount && !g.error && !['queued','running'].includes(g.status)"
                      type="button"
                      class="btn btn-soft btn-sm"
                      @click="emit('open-taxonomy', { groupId: g.id, runId: r.run_id })"
                    >
                      查看体系 <ArrowRight :size="12" />
                    </button>
                    <span v-else class="card-sub">{{ r.error || (r.categoryCount ? '汇总中' : '待产出') }}</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.ind-runs { display: flex; flex-direction: column; gap: 12px; }
.runs-bar { padding: 10px 14px; display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.rb-left, .rb-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.search-wrap { position: relative; min-width: 210px; }
.search-ico { position: absolute; left: 8px; top: 50%; transform: translateY(-50%); color: var(--muted); }
.search-input { width: 100%; padding-left: 26px; }
.empty-ops { display: flex; justify-content: center; gap: 8px; margin-top: 12px; }

.grp-list { display: flex; flex-direction: column; gap: 12px; }
.grp-card { overflow: hidden; }
.grp-head {
  width: 100%; border: none; background: #fff; padding: 13px 16px;
  display: flex; align-items: center; gap: 10px; text-align: left; flex-wrap: wrap;
}
.grp-head:hover { background: var(--surface-subtle); }
.gh-main { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.gh-main strong { font-size: 14px; color: var(--ink); }
.gh-pills { margin-left: auto; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }

.grp-body { border-top: 1px solid var(--border); padding: 12px 16px; }
.cli-strip {
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
  padding: 8px 11px; border-radius: 7px; background: #0f172a; color: #e2e8f0;
  font-size: 12px; margin-bottom: 12px; overflow-x: auto;
}
.cli-strip code { white-space: nowrap; }
.r-name { margin-left: 6px; font-size: 12.5px; color: var(--ink-2); }
</style>
