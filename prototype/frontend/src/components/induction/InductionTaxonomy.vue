<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import {
  Search, Upload, Download, CheckCircle2, AlertTriangle, Layers,
  Edit3, Save, X, GitMerge, Scissors, Columns2, List, ChevronDown, ChevronRight, FolderOpen,
} from 'lucide-vue-next'
import InfoTip from '../InfoTip.vue'
import UnitAlignmentDrawer from './UnitAlignmentDrawer.vue'
import DiagnosisDrawer from './DiagnosisDrawer.vue'
import TaxonomyDerivation from './TaxonomyDerivation.vue'
import {
  axisLabel, computeDiagnostics, computeRunStats, detectCategoryTree,
  downloadJson, moduleScopeLabel, routeMeta, sliceUnicodeSpans, runStateMeta,
} from '../../utils/induction'

const props = defineProps({
  groups: { type: Array, default: () => [] },
  activeGroupId: { type: String, default: '' },
  activeRunId: { type: String, default: '' },
  initialTarget: { type: Object, default: null },
  importBusy: { type: Boolean, default: false },
  api: { type: Function, required: true },
  saveRevision: { type: Function, required: true },
})
const emit = defineEmits(['select-group', 'select-run', 'import-file', 'go-create', 'plan-created'])

const selectedAxis = ref('knowledge')
const selectedModule = ref('all')
const selectedVersionId = ref('v1')
const selectedCatId = ref('')
const searchQ = ref('')
const catFilter = ref('all') // 'all' | 'singleton' | 'mixed' | 'reviewed'
const viewMode = ref('flat') // 'flat' | 'tree'
const collapsedNodes = ref(new Set())
const expandedEvidence = ref(false)
const showUncoveredView = ref(false)

// Drawers & Modals
const alignOpen = ref(false)
const alignUnitId = ref('')
const diagOpen = ref(false)
const intakeDrawerOpen = ref(false)
const intakeFilter = ref('review') // 'review' | 'excluded' | 'deductions'

// Revision state (non-destructive: creates V2, never mutates V1)
const editing = ref(false)
const editMode = ref('edit') // 'edit' | 'merge' | 'split'
const editForm = ref({ name: '', definition: '', include: '', exclude: '', review_status: '待审核', reason: '' })
const mergeTargetId = ref('')
const splitSelectedUnits = ref([])
const splitForm = ref({})
const saving = ref(false)
const revisionError = ref('')
const artifactBusy = ref(false)
const artifactError = ref('')
const nativeData = ref('')
const artifactTitle = ref('原始发现')
const revisionNotice = ref('')

const activeGroup = computed(() =>
  props.groups.find(g => g.id === props.activeGroupId) || props.groups[0] || null
)

const availableAxes = computed(() => {
  const set = new Set((activeGroup.value?.runs || []).map(r => r.axis))
  return ['knowledge', 'behavior'].filter(a => set.has(a))
})

const axisRuns = computed(() =>
  (activeGroup.value?.runs || []).filter(r => r.axis === selectedAxis.value)
)

const availableModules = computed(() => {
  const mods = Array.from(new Set(axisRuns.value.map(r => r.module).filter(Boolean)))
  return mods
})

const scopedRuns = computed(() => {
  if (!availableModules.value.length) return axisRuns.value
  if (!availableModules.value.includes(selectedModule.value)) {
    return axisRuns.value.filter(r => r.module === availableModules.value[0])
  }
  return axisRuns.value.filter(r => r.module === selectedModule.value)
})

const activeRun = computed(() => {
  const list = scopedRuns.value
  if (!list.length) return null
  return list.find(r => r.run_id === props.activeRunId) || list[0]
})

const versions = computed(() => activeRun.value?.versions || [])

const activeVersion = computed(() => {
  const list = versions.value
  if (!list.length) return null
  return list.find(v => v.id === selectedVersionId.value) || list[list.length - 1]
})

const versionIndex = computed(() => versions.value.indexOf(activeVersion.value))
const activeCategories = computed(() => activeVersion.value?.categories || activeRun.value?.categories || [])
const activeMemberships = computed(() => activeVersion.value?.memberships || activeRun.value?.memberships || [])

const activeRunView = computed(() => {
  if (!activeRun.value) return null
  return {
    ...activeRun.value,
    quality: versionIndex.value > 0 ? activeVersion.value.quality : activeRun.value.quality,
    categories: activeCategories.value,
    memberships: activeMemberships.value,
  }
})

const runStats = computed(() => computeRunStats(activeRunView.value))
const diagnostics = computed(() => activeRunView.value ? computeDiagnostics(activeRunView.value, activeGroup.value?.snapshot) : [])
const priorityItems = computed(() => diagnostics.value.filter(d => d.review))
const detailPane = ref(null)
const focusUnit = ref('')
const domains = computed(() => {
  const names = activeRun.value?.research?.metrics?.domains
  const result = new Map()
  if (!names) return result
  for (const c of versions.value[0].categories) {
    if (Object.hasOwn(names, c.name)) result.set(c.id, names[c.name])
  }
  return result
})

const unitMap = computed(() => new Map((activeGroup.value?.snapshot?.units || []).map(u => [u.id, u])))
const recordMap = computed(() => activeGroup.value?.snapshot?.records || {})
const deductionMap = computed(() => activeGroup.value?.snapshot?.deductions || {})

const intakeUnits = computed(() => {
  const all = activeGroup.value?.snapshot?.units || []
  return {
    review: all.filter(u => u.status === 'review'),
    excluded: all.filter(u => u.status === 'excluded'),
    deductions: Object.entries(deductionMap.value).map(([id, d]) => ({ id, ...d })),
  }
})

const uncoveredMemberships = computed(() => diagnostics.value.filter(d => d.type === 'uncovered'))
const mixedIds = computed(() => new Set(diagnostics.value.filter(d => d.type === 'mixed').map(d => d.categoryId)))
const membershipMap = computed(() => new Map(activeMemberships.value.map(m => [m.unit_id, m])))

const filteredCategories = computed(() => {
  const q = searchQ.value.trim().toLowerCase()
  return activeCategories.value.filter(c => {
    if (catFilter.value === 'singleton' && (c.members?.length || 0) !== 1) return false
    if (catFilter.value === 'mixed' && !mixedIds.value.has(c.id)) return false
    if (catFilter.value === 'reviewed' && c.review_status === '待审核') return false
    if (!q) return true
    return [c.id, c.name, c.definition, c.include, c.exclude, domains.value.get(c.id)]
      .some(v => String(v || '').toLowerCase().includes(q))
  })
})

const treeInfo = computed(() => {
  const categories = activeCategories.value
  if (!domains.value.size || categories.some(c => c.parent_id)) {
    return detectCategoryTree(categories, versions.value[0]?.categories)
  }
  return detectCategoryTree(categories.map(c => ({ ...c, group: domains.value.get(c.id) })))
})
const visibleGroups = computed(() => {
  if (filteredCategories.value.length === activeCategories.value.length) return treeInfo.value.groups
  const matches = new Set(filteredCategories.value.map(c => c.id))
  return treeInfo.value.groups.map(g => ({ ...g, items: g.items.filter(c => matches.has(c.id)) })).filter(g => g.items.length)
})
const treeLabel = computed(() => ({ native: '原生层级', manual: '人工整理', grouped: domains.value.size ? '领域层级' : '原始分组' })[treeInfo.value.source])

const activeCat = computed(() =>
  filteredCategories.value.find(c => c.id === selectedCatId.value) || filteredCategories.value[0] || null
)

const activeCatUnits = computed(() => {
  if (!activeCat.value) return []
  return (activeCat.value.members || []).map(uid => {
    const u = unitMap.value.get(uid)
    const mem = membershipMap.value.get(uid)
    const full = u ? recordMap.value[u.record_id] || '' : ''
    const spans = u && full ? sliceUnicodeSpans(full, [{ start: u.start, end: u.end, primary: true }]) : []
    const dg = u?.deduction_group ? deductionMap.value[u.deduction_group] : null
    return {
      id: uid,
      record_id: u?.record_id || '',
      module: u?.module || activeRun.value?.module || '',
      text: u?.text || mem?.evidence || uid,
      start: u?.start,
      end: u?.end,
      full,
      spans,
      deduction: dg ? { id: u.deduction_group, ...dg } : null,
    }
  })
})

const uniqueRecordCount = computed(() => new Set(activeCatUnits.value.map(u => u.record_id).filter(Boolean)).size)
const visibleUnits = computed(() => expandedEvidence.value ? activeCatUnits.value : activeCatUnits.value.slice(0, 3))

const actionableDiagnostics = computed(() => diagnostics.value.filter(d => d.type !== 'singleton'))
const activeCatDiagnostics = computed(() => {
  if (!activeCat.value) return []
  return actionableDiagnostics.value.filter(d => d.categoryId === activeCat.value.id || d.peerCategoryId === activeCat.value.id)
})

// Sync defaults cleanly on group/run change
watch(() => activeGroup.value?.id, () => {
  if (!activeGroup.value) return
  if (!availableAxes.value.includes(selectedAxis.value) && availableAxes.value.length) {
    selectedAxis.value = availableAxes.value[0]
  }
  selectedModule.value = availableModules.value[0] || 'all'
  showUncoveredView.value = false
  editing.value = false
}, { immediate: true })

watch([() => props.activeRunId, () => activeGroup.value?.id], ([rid]) => {
  if (!rid || !activeGroup.value) return
  const found = (activeGroup.value.runs || []).find(r => r.run_id === rid)
  if (found) {
    selectedAxis.value = found.axis
    selectedModule.value = found.module
  }
}, { immediate: true })

watch([() => activeGroup.value?.id, () => activeRun.value?.run_id], () => {
  selectedVersionId.value = versions.value.at(-1)?.id || 'v1'
  viewMode.value = domains.value.size ? 'tree' : 'flat'
  focusUnit.value = ''
  selectCategory(activeCategories.value[0]?.id || '')
  revisionNotice.value = ''
  nativeData.value = ''
  artifactError.value = ''
  alignOpen.value = diagOpen.value = intakeDrawerOpen.value = false
}, { immediate: true })

watch(selectedVersionId, () => {
  focusUnit.value = ''
  editing.value = false
  showUncoveredView.value = false
  expandedEvidence.value = false
  collapsedNodes.value.clear()
})
watch(() => activeCat.value?.id, () => {
  focusUnit.value = ''
  expandedEvidence.value = false
  editing.value = false
}, { flush: 'sync' })

watch(() => activeCategories.value, list => {
  if (!list.some(c => c.id === selectedCatId.value)) {
    selectedCatId.value = list[0]?.id || ''
  }
})

function pickAxis(a) {
  selectedAxis.value = a
  const mods = Array.from(new Set((activeGroup.value?.runs || []).filter(r => r.axis === a).map(r => r.module)))
  selectedModule.value = mods[0] || 'all'
  const first = (activeGroup.value?.runs || []).find(r => r.axis === a && r.module === selectedModule.value)
  if (first) emit('select-run', first.run_id)
}

function pickRoute(run) {
  emit('select-run', run.run_id)
}

function openAlignment(unitId) {
  alignUnitId.value = unitId
  alignOpen.value = true
}

function selectCategory(id) {
  searchQ.value = ''
  catFilter.value = 'all'
  selectedCatId.value = id
  showUncoveredView.value = false
  editing.value = false
  collapsedNodes.value.clear()
}

async function inspect({ categoryId, unitId }) {
  const id = categoryId || membershipMap.value.get(unitId)?.category_id
  if (id) selectCategory(id)
  else if (unitId) showUncoveredView.value = true
  else { diagOpen.value = true; return }
  focusUnit.value = unitId || ''
  expandedEvidence.value = Boolean(id && unitId)
  await nextTick()
  const pane = detailPane.value
  const target = pane?.querySelector('[data-focused]') || pane
  target?.scrollIntoView({ block: 'nearest' })
}

onMounted(async () => {
  const target = props.initialTarget
  if (!target || target.groupId !== activeGroup.value?.id || target.runId !== activeRun.value?.run_id) return
  if (target.versionId) selectedVersionId.value = target.versionId
  await nextTick()
  if (target.categoryId || target.unitId) inspect(target)
})

async function handleJumpFromAlign({ runId, categoryId, versionId }) {
  alignOpen.value = false
  emit('select-run', runId)
  await nextTick()
  if (activeRun.value?.run_id !== runId) return
  if (versionId) selectedVersionId.value = versionId
  selectCategory(categoryId)
}

const mergeTarget = computed(() => activeCategories.value.find(c => c.id === mergeTargetId.value))
const boundaryLabels = { name: '类别名称', definition: '定义', include: '纳入条件', exclude: '排除与易混边界' }
function boundaries(c) {
  return Object.fromEntries(Object.keys(boundaryLabels).map(k => [k, c[k]?.trim() || '']))
}
function setMergeForm() {
  const target = mergeTarget.value
  const src = activeCat.value
  const form = boundaries(target)
  for (const key of ['definition', 'include', 'exclude']) {
    form[key] = [...new Set([form[key], src[key]?.trim()].filter(Boolean))].join('；')
  }
  editForm.value = { ...form, parent_id: target.parent_id === src.id ? src.parent_id || '' : target.parent_id || '', review_status: '已合并', reason: '' }
}
function openEdit(mode = 'edit', presetTargetId = '') {
  const src = activeCat.value
  if (!src) return
  editMode.value = mode
  mergeTargetId.value = presetTargetId || activeCategories.value.find(c => c.id !== src.id)?.id || ''
  if (mode === 'merge') setMergeForm()
  else editForm.value = { ...boundaries(src), parent_id: src.parent_id || '', review_status: src.review_status || '待审核', reason: '' }
  splitSelectedUnits.value = []
  splitForm.value = boundaries({})
  editing.value = true
  revisionError.value = revisionNotice.value = ''
}

async function handleMergeFromDiag({ sourceId, targetId }) {
  selectCategory(sourceId)
  await nextTick()
  openEdit('merge', targetId)
}

function buildRevision() {
  const src = activeCat.value
  const mode = editMode.value
  const current = mode === 'merge' ? mergeTarget.value : src
  const updated = { ...current, ...boundaries(editForm.value), parent_id: editForm.value.parent_id, review_status: editForm.value.review_status }
  const cats = []
  let selection = updated.id
  let note = '修订 ' + src.id
  if (mode === 'merge') {
    updated.members = [...current.members, ...src.members]
    note = '合并 ' + src.id + ' → ' + current.id
  }
  for (const c of activeCategories.value) {
    if (mode === 'merge' && c.id === src.id) continue
    if (c.id === updated.id) cats.push(updated)
    else if (mode === 'merge' && c.parent_id === src.id) cats.push({ ...c, parent_id: updated.id })
    else cats.push(c)
  }
  if (mode === 'split') {
    const picked = new Set(splitSelectedUnits.value)
    if (!picked.size || picked.size >= src.members.length) throw new Error('原类和新类各需至少一条问题。')
    const newFields = boundaries(splitForm.value)
    if (Object.values(newFields).some(v => !v)) throw new Error('请补齐新类别名称、定义和边界。')
    if (newFields.name === updated.name) throw new Error('请区分拆分后的类别名称。')
    const used = new Set(versions.value.flatMap(v => v.categories.map(c => c.id)))
    let n = cats.length + 1
    do { selection = activeRun.value.route + '-S' + n++ } while (used.has(selection))
    updated.review_status = '已拆分'
    updated.members = src.members.filter(uid => !picked.has(uid))
    cats.push({ ...newFields, id: selection, members: [...picked], parent_id: updated.parent_id, review_status: '已拆分' })
    note = '拆分 ' + src.id + ' → ' + selection + '（' + picked.size + ' 条）'
  }
  if (Object.values(boundaries(updated)).some(v => !v)) throw new Error('请补齐类别名称、定义和边界。')
  const tree = detectCategoryTree(cats)
  if (tree.anomalies.length) throw new Error(tree.anomalies[0])
  for (const uid of src.members) {
    if (membershipMap.value.get(uid)?.category_id !== src.id) throw new Error('成员与原归属不一致：' + uid)
  }
  const owners = new Map()
  for (const cat of cats) {
    for (const id of cat.members) {
      if (owners.has(id)) throw new Error('成员重复：' + id)
      owners.set(id, cat.id)
    }
  }
  if (membershipMap.value.size !== activeMemberships.value.length) throw new Error('同一问题存在多条归属记录。')
  const memberships = activeMemberships.value.map(m => {
    const id = owners.get(m.unit_id)
    const moved = m.category_id === src.id && mode !== 'edit' && id === selection
    if (Boolean(id) !== (m.status === 'assigned') || (!moved && (id || '') !== (m.category_id || ''))) {
      throw new Error('归属表与成员不一致：' + m.unit_id)
    }
    owners.delete(m.unit_id)
    return id && id !== m.category_id ? { ...m, category_id: id } : m
  })
  if (owners.size) throw new Error('成员缺少归属记录：' + owners.keys().next().value)
  const n = versions.value.length + 1
  const reason = editForm.value.reason.trim()
  return { selection, version: {
    id: 'v' + n, label: 'V' + n + ' 修订稿', base_version_id: activeVersion.value.id,
    created_at: new Date().toISOString(), categories: cats, memberships,
    note: note + ' · ' + updated.name + (reason ? '：' + reason : ''),
  } }
}

async function commitRevision() {
  if (saving.value || !activeCat.value) return
  const groupId = activeGroup.value.id
  const runId = activeRun.value.run_id
  saving.value = true
  revisionError.value = ''
  try {
    const { version, selection } = buildRevision()
    await props.saveRevision({ groupId, runId, version })
    if (activeGroup.value?.id !== groupId || activeRun.value?.run_id !== runId) return
    selectedVersionId.value = version.id
    selectCategory(selection)
    if (version.categories.some(c => c.parent_id)) viewMode.value = 'tree'
    revisionNotice.value = '已另存为 ' + version.label
  } catch (error) {
    revisionError.value = error.message
  } finally {
    saving.value = false
  }
}

async function loadArtifact(excel, artifact = 'native') {
  const group = activeGroup.value
  const runId = activeRun.value.run_id
  const path = '/induction/groups/' + encodeURIComponent(group.id) + '/'
  artifactBusy.value = true
  artifactError.value = ''
  try {
    if (excel) {
      const blob = await props.api(path + 'excel', { responseType: 'blob' })
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = group.name + '-原版手册.xlsx'
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    } else {
      artifactTitle.value = artifact === 'native' ? '原始发现' : '证据与修订'
      const result = await props.api(path + 'native/' + encodeURIComponent(runId) + '?artifact=' + artifact)
      if (activeGroup.value?.id === group.id && activeRun.value?.run_id === runId) nativeData.value = JSON.stringify(result, null, 2)
    }
  } catch (error) {
    if (activeGroup.value?.id === group.id && activeRun.value?.run_id === runId) artifactError.value = error.message
  } finally {
    artifactBusy.value = false
  }
}

function exportCurrentRun() {
  if (!activeRunView.value) return
  downloadJson(
    {
      group_id: activeGroup.value.id,
      version: activeVersion.value?.label || 'V1',
      route: activeRunView.value.route,
      axis: activeRunView.value.axis,
      module: activeRunView.value.module,
      categories: activeCategories.value,
      memberships: activeMemberships.value,
    },
    `taxonomy-${activeRunView.value.route}-${activeRunView.value.axis}-${selectedVersionId.value}.json`,
  )
}

function exportFullGroup() {
  if (!activeGroup.value) return
  downloadJson(
    {
      status: activeGroup.value.status,
      snapshot: activeGroup.value.snapshot,
      runs: activeGroup.value.runs,
    },
    `handbook-${activeGroup.value.name}.json`,
  )
}

function onFileChange(e) {
  const file = e.target.files?.[0]
  e.target.value = ''
  if (file) emit('import-file', file)
}

function toggleNode(key) {
  const next = new Set(collapsedNodes.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  collapsedNodes.value = next
}
</script>

<template>
  <div class="ind-tax" :inert="saving" :aria-busy="saving">
    <!-- Empty State: 1 sentence + action buttons -->
    <section v-if="!activeGroup || !activeGroup.runs?.length" class="card card-pad empty-box">
      <FolderOpen :size="26" color="#94a3b8" style="margin-bottom:8px" />
      <div>{{ importBusy ? '正在读取手册…' : '暂无候选体系' }}</div>
      <button v-if="!importBusy" type="button" class="btn btn-primary btn-sm" @click="emit('go-create')">新建实验</button>
    </section>

    <template v-else>
      <!-- Top Context Bar -->
      <section class="card tax-bar">
        <div class="tb-left">
          <select
            class="select select-sm"
            aria-label="选择实验组"
            :value="activeGroup.id"
            @change="emit('select-group', $event.target.value)"
          >
            <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</option>
          </select>

          <div class="seg-tabs">
            <button
              v-for="a in availableAxes"
              :key="a"
              type="button"
              class="seg-tab"
              :class="{ active: selectedAxis === a }"
              @click="pickAxis(a)"
            >{{ axisLabel(a) }}</button>
          </div>

          <select
            v-if="availableModules.length > 1"
            v-model="selectedModule"
            class="select select-sm"
            aria-label="课程模块"
            @change="pickRoute(scopedRuns[0])"
          >
            <option v-for="m in availableModules" :key="m" :value="m">{{ moduleScopeLabel(m) }}</option>
          </select>
          <span v-else-if="activeRun" class="pill pill-blue">{{ moduleScopeLabel(activeRun.module) }}</span>

          <select
            v-if="versions.length"
            v-model="selectedVersionId"
            class="select select-sm"
            aria-label="版本"
            @change="revisionNotice = ''"
          >
            <option v-for="v in versions" :key="v.id" :value="v.id">{{ v.label }}</option>
          </select>

          <InfoTip label="候选标准边界">自动归纳生成的候选体系，修订另存为新版本，不改动正式课程知识点库。</InfoTip>
        </div>

        <div class="tb-right">
          <details class="export-menu">
            <summary class="btn btn-sm"><Download :size="13" /> 导出与档案</summary>
            <div class="card export-pop" @click="$event.currentTarget.parentElement?.removeAttribute('open')">
              <button v-if="activeGroup.persisted" type="button" class="exp-item" :disabled="artifactBusy" @click="loadArtifact(true)">导出原版 Excel</button>
              <button type="button" class="exp-item" @click="exportCurrentRun">导出当前路线 JSON</button>
              <button type="button" class="exp-item" @click="exportFullGroup">导出整组手册 JSON</button>
              <button v-if="activeGroup.persisted && activeGroup.source !== 'local-import' && activeRun" type="button" class="exp-item" :disabled="artifactBusy" @click="loadArtifact(false)">查看原始发现</button>
              <button v-if="activeRun?.state === 'succeeded' && activeRun.research?.post && ['name','manual','revise'].includes(activeRun.research.post)" type="button" class="exp-item" :disabled="artifactBusy" @click="loadArtifact(false,'intervention')">查看证据与修订</button>
            </div>
          </details>
          <label class="btn btn-soft btn-sm" style="cursor:pointer">
            <Upload :size="13" /> 导入手册
            <input type="file" accept=".json" hidden @change="onFileChange" />
          </label>
        </div>
      </section>

      <div v-if="artifactError" class="alert-box" role="alert">{{ artifactError }}</div>
      <div v-if="nativeData" class="drawer-backdrop" @click.self="nativeData = ''" @keydown.esc="nativeData = ''">
        <aside class="drawer-panel" role="dialog" aria-label="原始发现">
          <div class="drawer-head">
            <h2>{{ activeRun.route }} · {{ artifactTitle }}</h2>
            <button type="button" class="btn btn-sm" @click="nativeData = ''">关闭</button>
          </div>
          <div class="drawer-body"><pre class="native-json">{{ nativeData }}</pre></div>
        </aside>
      </div>
      <!-- 9-Route Instant Switcher Strip -->
      <section class="card route-strip">
        <div class="rs-items">
          <button
            v-for="r in scopedRuns"
            :key="r.run_id"
            type="button"
            class="rs-pill"
            :class="{ active: activeRun?.run_id === r.run_id }"
            @click="pickRoute(r)"
          >
            <span class="rs-code num">{{ r.route }}</span>
            <span class="rs-name">{{ routeMeta(r.route).name }}</span>
            <span v-if="r.research?.variant || r.research?.level">{{ r.research.variant || r.research.level }}</span>
            <span v-if="scopedRuns.filter(x => x.route === r.route).length > 1" class="num">{{ r.run_id }}</span>
            <span class="rs-cnt num">{{ (r.versions?.[r.versions.length - 1]?.categories || r.categories || []).length }}</span>
          </button>
        </div>
      </section>

      <TaxonomyDerivation
        v-if="activeGroup.persisted && activeRun?.state === 'succeeded' && activeVersion && activeCategories.length"
        :key="`${activeRun.run_id}:${activeVersion.id}`"
        :api="api" :group="activeGroup" :run="activeRun" :version="versionIndex" :units="unitMap"
        @plan-created="emit('plan-created', $event)" @inspect="inspect"
      />

      <details v-if="priorityItems.length" class="card priority-panel">
        <summary>优先复核 · {{ priorityItems.length }} 项</summary>
        <button v-for="item in priorityItems" :key="item.id" type="button" class="tt-item" @click="inspect(item)">
          <span class="pill pill-amber">{{ item.label }}</span>
          <b>{{ item.categoryName || item.unitId }}</b>
          <span>{{ item.detail }}</span>
        </button>
      </details>

      <div v-if="revisionNotice" class="alert-box alert-success">
        <span>{{ revisionNotice }}</span>
        <button type="button" class="btn btn-sm" @click="revisionNotice = ''">关闭</button>
      </div>

      <!-- Main 2-Column Layout (mirrors TaxonomyLibrary.vue) -->
      <div v-if="activeRun" class="tax-grid">
        <!-- Left 340px Sticky Directory -->
        <aside class="card tax-tree">
          <div class="tt-top">
            <div class="search-wrap">
              <Search :size="13" class="search-ico" />
              <input v-model="searchQ" class="input input-sm search-input" placeholder="搜索类别编号、名称或边界…" />
            </div>
            <div class="tt-filter-row">
              <button type="button" class="tf-chip" :class="{ active: catFilter === 'all' && !showUncoveredView }" @click="catFilter = 'all'; showUncoveredView = false">全部 <span class="num">{{ activeCategories.length }}</span></button>
              <button type="button" class="tf-chip" :class="{ active: catFilter === 'mixed' && !showUncoveredView }" @click="catFilter = 'mixed'; showUncoveredView = false">混杂 <span class="num">{{ mixedIds.size }}</span></button>
              <button type="button" class="tf-chip" :class="{ active: catFilter === 'singleton' && !showUncoveredView }" @click="catFilter = 'singleton'; showUncoveredView = false">单例 <span class="num">{{ runStats.singletonCount }}</span></button>
              <button
                v-if="treeInfo.hasTree"
                type="button"
                class="tf-chip"
                style="margin-left:auto"
                @click="viewMode = viewMode === 'tree' ? 'flat' : 'tree'"
              >
                <List :size="11" /> {{ viewMode === 'tree' ? '平面' : treeLabel }}
              </button>
            </div>
          </div>

          <div class="tt-list">
            <div v-if="treeInfo.anomalies.length" class="card-sub" role="alert">{{ treeInfo.anomalies[0] }}</div>
            <template v-if="viewMode === 'tree' && treeInfo.hasTree">
              <div class="card-sub">{{ treeLabel }} · 数量仅计直接成员</div>
              <div v-for="grp in visibleGroups" :key="grp.key" class="tt-group">
                <button type="button" class="tt-grp-head" @click="toggleNode(grp.key)">
                  <component :is="collapsedNodes.has(grp.key) ? ChevronRight : ChevronDown" :size="14" />
                  <b>{{ grp.label }}</b>
                  <span class="grp-cnt num">{{ grp.items.length }}</span>
                </button>
                <div v-if="!collapsedNodes.has(grp.key)" class="tt-items">
                  <button
                    v-for="c in grp.items"
                    :style="{ paddingLeft: 10 + Math.min(c.depth || 0, 8) * 12 + 'px' }"
                    :key="c.id"
                    type="button"
                    class="tt-item"
                    :class="{ active: !showUncoveredView && activeCat?.id === c.id }"
                    @click="selectedCatId = c.id; showUncoveredView = false; editing = false"
                  >
                    <span class="ti-id num">{{ c.id }}</span>
                    <span class="ti-name">{{ c.name }}</span>
                    <span class="ti-hit num">{{ c.members?.length || 0 }}</span>
                  </button>
                </div>
              </div>
            </template>

            <template v-else>
              <button
                v-for="c in filteredCategories"
                :key="c.id"
                type="button"
                class="tt-item"
                :class="{ active: !showUncoveredView && activeCat?.id === c.id }"
                @click="selectedCatId = c.id; showUncoveredView = false; editing = false"
              >
                <span class="ti-id num">{{ c.id }}</span>
                <span class="ti-name">{{ c.name }}</span>
                <span v-if="mixedIds.has(c.id)" class="ti-flag amber" title="疑似混杂">混</span>
                <span class="ti-hit num">{{ c.members?.length || 0 }}</span>
              </button>
            </template>

            <div v-if="!filteredCategories.length" class="empty-box" style="padding:20px 10px">
              没有匹配的类别
              <button type="button" class="link-btn" @click="searchQ = ''; catFilter = 'all'">重置筛选</button>
            </div>
          </div>

          <!-- Uncovered & Intake Footer -->
          <div class="tt-foot">
            <button
              type="button"
              class="tt-foot-btn"
              :class="{ active: showUncoveredView }"
              @click="showUncoveredView = !showUncoveredView"
            >
              <span>未覆盖 / 离群</span>
              <span class="pill num" :class="uncoveredMemberships.length ? 'pill-amber' : 'pill-slate'">{{ uncoveredMemberships.length }}</span>
            </button>
            <button
              type="button"
              class="tt-foot-btn"
              @click="intakeDrawerOpen = true"
            >
              <span>待复核 / 排除</span>
              <span class="pill pill-slate num">{{ intakeUnits.review.length + intakeUnits.excluded.length }}</span>
            </button>
          </div>
        </aside>

        <!-- Right Detail Column -->
        <section ref="detailPane" class="tax-detail">
          <div v-if="!activeCat || showUncoveredView" class="card card-pad">
            <span class="card-sub">{{ activeRun.error || runStateMeta(activeRun.state).label }}</span>
            <button type="button" class="btn btn-sm" @click="diagOpen = true">数据核查 {{ actionableDiagnostics.length }}</button>
          </div>
          <!-- Uncovered / Noise View -->
          <div v-if="showUncoveredView" class="card card-pad">
            <div class="card-head">
              <h3 class="card-title"><span class="title-dot amber"></span> 未覆盖与离群问题（{{ uncoveredMemberships.length }}）</h3>
              <button type="button" class="btn btn-sm" @click="showUncoveredView = false">返回类别</button>
            </div>
            <div v-if="!uncoveredMemberships.length" class="empty-box">当前路线无未覆盖或离群问题</div>
            <div v-else class="ex-list">
              <article v-for="m in uncoveredMemberships" :key="m.unitId" class="ex-card" :data-focused="focusUnit === m.unitId || undefined">
                <div class="ex-top">
                  <span class="pill pill-blue num">{{ m.unitId }}</span>
                  <span class="pill pill-amber">{{ m.detail }}</span>
                  <button type="button" class="link-mini" @click="openAlignment(m.unitId)">
                    看其他路线 <Columns2 :size="12" />
                  </button>
                </div>
                <div class="ex-quote">{{ m.categoryName }}</div>
              </article>
            </div>
          </div>

          <!-- Category Detail Card -->
          <div v-else-if="activeCat" class="card card-pad">
            <div class="td-head">
              <div class="td-title-row">
                <span class="id-badge num">{{ activeCat.id }}</span>
                <div>
                  <h2 class="td-name">{{ activeCat.name }}</h2>
                  <div class="td-crumbs">
                    <span class="pill pill-blue">{{ activeRun.route }} · {{ routeMeta(activeRun.route).name }}</span>
                    <span class="pill pill-slate">{{ moduleScopeLabel(activeRun.module) }}</span>
                    <span v-if="activeCat.parent_id" class="pill pill-slate">{{ treeLabel }} · 上级 {{ activeCat.parent_id }}</span>
                    <span v-if="domains.has(activeCat.id)" class="pill pill-blue">领域 · {{ domains.get(activeCat.id) }}</span>
                    <span class="pill" :class="activeCat.review_status === '待审核' ? 'pill-amber' : 'pill-green'">
                      {{ activeCat.review_status || '待审核' }}
                    </span>
                    <span class="card-sub num">{{ activeCatUnits.length }} 条问题 · {{ uniqueRecordCount }} 条评语</span>
                  </div>
                </div>
              </div>

              <div class="td-actions">
                <button type="button" class="btn btn-sm" @click="diagOpen = true">
                  <AlertTriangle :size="13" :color="actionableDiagnostics.length ? '#d97706' : '#64748b'" />
                  数据核查 <span class="num">{{ actionableDiagnostics.length }}</span>
                </button>
                <button v-if="!editing" type="button" class="btn btn-sm" @click="openEdit('edit')">
                  <Edit3 :size="13" /> 修订
                </button>
              </div>
            </div>

            <!-- Non-destructive Revision Editor -->
            <div v-if="editing" class="edit-panel">
              <div class="ep-mode-bar">
                <div class="seg-tabs">
                  <button type="button" class="seg-tab" :class="{ active: editMode === 'edit' }" @click="openEdit()">定义与层级</button>
                  <button type="button" class="seg-tab" :class="{ active: editMode === 'merge' }" :disabled="activeCategories.length < 2" @click="openEdit('merge')">合并类别</button>
                  <button type="button" class="seg-tab" :class="{ active: editMode === 'split' }" :disabled="activeCatUnits.length < 2" @click="openEdit('split')">拆分类别</button>
                </div>
                <span class="card-sub">基于 {{ activeVersion.label }} 另存</span>
              </div>
              <template v-if="editMode === 'merge'">
                <label class="f-lbl">将 {{ activeCat.name }} 合并至
                  <select v-model="mergeTargetId" class="select" @change="setMergeForm">
                    <option v-for="c in activeCategories.filter(x => x.id !== activeCat.id)" :key="c.id" :value="c.id">{{ c.id }} · {{ c.name }}（{{ c.members.length }} 条）</option>
                  </select>
                </label>
                <div class="diff-strip">
                  <GitMerge :size="14" /> 迁移 {{ activeCatUnits.length }} 条。请核对合并后的纳入与排除条件。
                </div>
              </template>
              <template v-if="editMode === 'split'">
                <div class="split-list">
                  <label v-for="u in activeCatUnits" :key="u.id" class="split-row">
                    <input v-model="splitSelectedUnits" type="checkbox" :value="u.id" />
                    <span class="pill pill-blue num">{{ u.id }}</span>
                    <span>{{ u.text }}</span>
                  </label>
                </div>
                <div class="diff-strip">
                  <Scissors :size="14" /> 原类保留 {{ activeCatUnits.length - splitSelectedUnits.length }} 条，勾选 {{ splitSelectedUnits.length }} 条移至新类
                </div>
              </template>
              <div class="ep-grid">
                <label class="f-lbl">上级类别（人工整理）
                  <select v-model="editForm.parent_id" class="select">
                    <option value="">顶层</option>
                    <option v-for="c in activeCategories.filter(c => c.id !== activeCat.id && (editMode !== 'merge' || c.id !== mergeTargetId))" :key="c.id" :value="c.id">{{ c.id }} · {{ c.name }}</option>
                  </select>
                </label>
                <label v-if="editMode === 'edit'" class="f-lbl">审核结论
                  <select v-model="editForm.review_status" class="select">
                    <option v-for="s in ['待审核','保留','已修订','待删除','已合并','已拆分']" :key="s">{{ s }}</option>
                  </select>
                </label>
              </div>
              <div v-for="(form,index) in editMode === 'split' ? [editForm, splitForm] : [editForm]" :key="index">
                <b v-if="editMode === 'split'" class="f-lbl">{{ index ? '新类别' : '保留类别' }}</b>
                <div class="ep-grid">
                  <label v-for="(label,key) in boundaryLabels" :key="key" class="f-lbl">{{ label }} *
                    <input v-if="key === 'name'" v-model="form[key]" class="input" required />
                    <textarea v-else v-model="form[key]" class="textarea" rows="2" required></textarea>
                  </label>
                </div>
              </div>
              <label class="f-lbl">修订理由（可选）<input v-model="editForm.reason" class="input" /></label>
              <div v-if="revisionError" class="revision-error" role="alert">{{ revisionError }}</div>
              <div class="ep-actions">
                <button type="button" class="btn btn-sm" @click="editing = false"><X :size="13" /> 取消</button>
                <button type="button" class="btn btn-primary btn-sm" :disabled="saving" @click="commitRevision">
                  <Save :size="13" /> {{ saving ? '保存中…' : '另存修订稿' }}
                </button>
              </div>
            </div>

            <!-- Read Mode: Definition + Boundaries + Evidence -->
            <template v-else>
              <div class="def-box">
                <div class="box-lbl">类别核心定义</div>
                <p>{{ activeCat.definition || '仅原生分组，未生成定义' }}</p>
              </div>

              <div class="boundary-grid">
                <div class="b-card b-include">
                  <div class="b-head"><CheckCircle2 :size="15" color="#059669" /> 纳入条件</div>
                  <p>{{ activeCat.include || '未提供' }}</p>
                </div>
                <div class="b-card b-exclude">
                  <div class="b-head"><AlertTriangle :size="15" color="#d97706" /> 排除与易混边界</div>
                  <p>{{ activeCat.exclude || '未提供' }}</p>
                </div>
              </div>

              <div v-if="activeCatDiagnostics.length" class="diag-strip">
                <AlertTriangle :size="14" color="#d97706" />
                <span>{{ activeCatDiagnostics[0].detail }}（{{ activeCatDiagnostics.length }} 项）</span>
                <button type="button" class="link-mini" @click="diagOpen = true">查看核查</button>
              </div>

              <!-- Supporting Evidence List -->
              <div class="ex-sec">
                <div class="ex-head">
                  <Layers :size="14" color="#2563eb" />
                  <b>支持原文证据（{{ activeCatUnits.length }}）</b>
                </div>

                <div v-if="!activeCatUnits.length" class="empty-box" style="padding:16px">该类别暂无原文证据</div>
                <div v-else class="ex-list">
                  <article v-for="u in visibleUnits" :key="u.id" class="ex-card" :data-focused="focusUnit === u.id || undefined">
                    <div class="ex-top">
                      <span class="pill pill-blue num">{{ u.id }}</span>
                      <span class="pill pill-slate num">{{ u.record_id }}</span>
                      <span v-if="u.deduction" class="pill pill-amber num">{{ u.deduction.id }} · {{ u.deduction.text }}</span>
                      <button type="button" class="link-mini" @click="openAlignment(u.id)">
                        <Columns2 :size="12" /> 看其他路线
                      </button>
                    </div>
                    <div class="ex-quote"><mark class="ev-mark">{{ u.text }}</mark></div>
                    <details v-if="u.full" class="ex-ctx">
                      <summary>展开完整脱敏评语 <span class="num">[{{ u.start }}, {{ u.end }})</span></summary>
                      <div class="ex-full">
                        <template v-for="(sp, i) in u.spans" :key="i">
                          <mark v-if="sp.marked" class="ev-mark active">{{ sp.text }}</mark>
                          <template v-else>{{ sp.text }}</template>
                        </template>
                      </div>
                    </details>
                  </article>
                </div>

                <button
                  v-if="activeCatUnits.length > 3"
                  type="button"
                  class="btn btn-sm"
                  style="align-self:flex-start"
                  @click="expandedEvidence = !expandedEvidence"
                >
                  {{ expandedEvidence ? '收起证据' : `展开全部 ${activeCatUnits.length} 条` }}
                </button>
              </div>
            </template>
          </div>

          <!-- Version History Strip when > 1 version -->
          <section v-if="versions.length > 1" class="card card-pad ver-card">
            <div class="card-head" style="margin-bottom:8px">
              <h3 class="card-title"><span class="title-dot cyan"></span> 版本变更记录（{{ versions.length }}）</h3>
            </div>
            <div class="ver-list">
              <button
                v-for="v in versions"
                :key="v.id"
                type="button"
                class="ver-row"
                :class="{ active: selectedVersionId === v.id }"
                @click="selectedVersionId = v.id; revisionNotice = ''"
              >
                <b>{{ v.label }}</b>
                <span class="card-sub"><template v-if="v.base_version_id">基于 {{ v.base_version_id.toUpperCase() }} · </template>{{ v.note }}</span>
                <span class="pill pill-slate num" style="margin-left:auto">{{ v.categories.length }}类</span>
              </button>
            </div>
          </section>
        </section>
      </div>
    </template>

    <!-- Same-Unit Cross-Route Alignment Drawer -->
    <UnitAlignmentDrawer
      :open="alignOpen"
      :group="activeGroup"
      :unit-id="alignUnitId"
      :initial-axis="selectedAxis"
      :current-run-id="activeRun?.run_id"
      :current-version-id="activeVersion?.id"
      @close="alignOpen = false"
      @jump-category="handleJumpFromAlign"
    />

    <!-- Diagnosis Drawer -->
    <DiagnosisDrawer
      :open="diagOpen"
      :items="diagnostics"
      :route-label="activeRun ? `${activeRun.route} · ${axisLabel(selectedAxis)}` : ''"
      @close="diagOpen = false"
      :categories="activeCategories"
      :units="unitMap"
      @select-category="selectCategory"
      @align-unit="openAlignment"
      @merge-pair="handleMergeFromDiag"
    />

    <!-- Snapshot Intake Review / Excluded / Deductions Drawer -->
    <div v-if="intakeDrawerOpen && activeGroup" class="drawer-backdrop" @click.self="intakeDrawerOpen = false">
      <aside class="drawer-panel" role="dialog" aria-label="预处理分流清单">
        <div class="drawer-head">
          <h2>预处理分流清单</h2>
          <button type="button" class="btn btn-icon btn-sm" aria-label="关闭" @click="intakeDrawerOpen = false"><X :size="15" /></button>
        </div>
        <div class="drawer-body">
          <div class="seg-tabs" style="margin-bottom:14px">
            <button type="button" class="seg-tab" :class="{ active: intakeFilter === 'review' }" @click="intakeFilter = 'review'">待复核 ({{ intakeUnits.review.length }})</button>
            <button type="button" class="seg-tab" :class="{ active: intakeFilter === 'excluded' }" @click="intakeFilter = 'excluded'">已排除 ({{ intakeUnits.excluded.length }})</button>
            <button type="button" class="seg-tab" :class="{ active: intakeFilter === 'deductions' }" @click="intakeFilter = 'deductions'">共享扣分组 ({{ intakeUnits.deductions.length }})</button>
          </div>

          <div v-if="intakeFilter === 'deductions'" class="table-wrap">
            <table class="data-table">
              <thead><tr><th>扣分组</th><th>记录</th><th>扣分原文</th><th>分值</th></tr></thead>
              <tbody>
                <tr v-for="d in intakeUnits.deductions" :key="d.id">
                  <td class="num"><b>{{ d.id }}</b></td>
                  <td class="num">{{ d.record_id }}</td>
                  <td>{{ d.text }}</td>
                  <td class="num">{{ d.amount == null ? '未确定' : `${d.amount} 分` }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="ex-list">
            <article v-for="u in intakeUnits[intakeFilter]" :key="u.id" class="ex-card">
              <div class="ex-top">
                <span class="pill pill-blue num">{{ u.id }}</span>
                <span class="pill pill-slate num">{{ u.record_id }}</span>
                <span class="card-sub">{{ u.reason }}</span>
              </div>
              <div class="ex-quote">{{ u.text }}</div>
            </article>
          </div>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.ind-tax { display: flex; flex-direction: column; gap: 12px; }
.priority-panel { padding: 10px 14px; font-size: 12.5px; }
.priority-panel summary { cursor: pointer; font-weight: 600; }
.priority-panel summary span { margin-left: 12px; color: var(--ink-2); }
.priority-panel .tt-item { flex-wrap: wrap; margin-top: 6px; overflow-wrap: anywhere; }
.ex-card[data-focused] { outline: 2px solid var(--primary); scroll-margin: 80px; }
.empty-ops { display: flex; justify-content: center; gap: 8px; margin-top: 12px; }

.tax-bar { padding: 10px 14px; display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.tb-left, .tb-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.export-menu { position: relative; }
.export-menu summary { list-style: none; cursor: pointer; }
.export-menu summary::-webkit-details-marker { display: none; }
.export-pop {
  position: absolute; right: 0; top: calc(100% + 6px); z-index: 30;
  min-width: 170px; padding: 5px; display: flex; flex-direction: column; gap: 2px;
  box-shadow: var(--shadow-md);
}
.exp-item {
  width: 100%; border: none; background: transparent; border-radius: 6px;
  padding: 7px 10px; text-align: left; font-size: 12.5px; color: var(--ink-2); cursor: pointer;
}
.exp-item:hover:not(:disabled) { background: var(--primary-soft); color: var(--primary); }
.exp-item:disabled { opacity: 0.5; cursor: not-allowed; }

.route-strip { padding: 8px 12px; }
.rs-items { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.rs-pill {
  display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px; border-radius: 7px;
  border: 1px solid var(--border); background: var(--surface-subtle); color: var(--ink-2);
  font-size: 12.5px; transition: background 0.15s, border-color 0.15s, color 0.15s;
}
.rs-pill:hover { border-color: #93c5fd; background: #f8fbff; color: var(--ink); }
.rs-pill.active { background: var(--primary-soft); border-color: var(--primary); color: var(--primary); font-weight: 600; }
.rs-code { font-weight: 700; }
.rs-name { max-width: 140px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rs-cnt { font-size: 11px; padding: 0 5px; border-radius: 999px; background: rgba(15, 23, 42, 0.06); }
.rs-pill.active .rs-cnt { background: #dbeafe; color: var(--primary); }

.tax-grid { display: grid; grid-template-columns: 340px minmax(0, 1fr); gap: 14px; align-items: start; }
.tax-tree { display: flex; flex-direction: column; max-height: calc(100vh - 180px); position: sticky; top: 70px; overflow: hidden; }
.tt-top { padding: 12px; border-bottom: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; }
.search-wrap { position: relative; }
.search-ico { position: absolute; left: 8px; top: 50%; transform: translateY(-50%); color: var(--muted); }
.search-input { width: 100%; padding-left: 26px; }
.tt-filter-row { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; }
.tf-chip {
  display: inline-flex; align-items: center; gap: 4px; padding: 3px 8px; border-radius: 999px;
  border: 1px solid var(--border); background: #fff; font-size: 11.5px; color: var(--ink-2);
}
.tf-chip.active { background: var(--primary-soft); border-color: #bfdbfe; color: var(--primary); font-weight: 600; }

.tt-list { flex: 1; overflow-y: auto; padding: 8px; display: flex; flex-direction: column; gap: 2px; }
.tt-grp-head {
  width: 100%; border: none; background: var(--surface-subtle); padding: 6px 8px; border-radius: 6px;
  display: flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--ink);
}
.grp-cnt { margin-left: auto; font-size: 11.5px; color: var(--muted); }
.tt-items { padding: 4px 0 2px 10px; display: flex; flex-direction: column; gap: 2px; }
.tt-item {
  width: 100%; border: 1px solid transparent; background: transparent; border-radius: 6px;
  padding: 6px 8px; display: flex; align-items: center; gap: 7px; text-align: left; font-size: 12.5px;
}
.tt-item:hover { background: var(--surface-hover); }
.tt-item.active { background: var(--primary-soft); border-color: #bfdbfe; color: var(--primary); font-weight: 600; }
.ti-id { font-size: 11.5px; font-weight: 700; color: var(--muted); width: 42px; flex: none; }
.tt-item.active .ti-id { color: var(--primary); }
.ti-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ti-flag { font-size: 10.5px; padding: 0 5px; border-radius: 4px; flex: none; }
.ti-flag.amber { background: var(--amber-soft); color: var(--amber); }
.ti-hit { font-size: 11px; color: #0369a1; background: #e0f2fe; padding: 1px 6px; border-radius: 999px; flex: none; }

.tt-foot { padding: 8px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 4px; background: var(--surface-subtle); }
.tt-foot-btn {
  width: 100%; border: 1px solid transparent; background: transparent; border-radius: 6px;
  padding: 5px 8px; display: flex; align-items: center; justify-content: space-between; font-size: 12px; color: var(--ink-2);
}
.tt-foot-btn:hover, .tt-foot-btn.active { background: #fff; border-color: var(--border); color: var(--ink); }

.tax-detail { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.td-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding-bottom: 14px; border-bottom: 1px solid var(--border); margin-bottom: 14px; }
.td-title-row { display: flex; align-items: flex-start; gap: 12px; }
.td-actions { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.id-badge { padding: 7px 11px; border-radius: 8px; background: var(--primary-soft); color: var(--primary); font-size: 15px; font-weight: 800; border: 1px solid #bfdbfe; flex: none; }
.td-name { margin: 0 0 6px; font-size: 18px; font-weight: 800; color: var(--ink); }
.td-crumbs { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }

.def-box { background: var(--surface-subtle); border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; margin-bottom: 14px; }
.box-lbl { font-size: 12px; font-weight: 700; color: var(--muted); margin-bottom: 4px; }
.def-box p { margin: 0; font-size: 14px; color: var(--ink); line-height: 1.65; }

.boundary-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 14px; }
.b-card { border-radius: 8px; padding: 12px 14px; border: 1px solid var(--border); }
.b-include { border-left: 4px solid var(--green); background: #f6fef9; }
.b-exclude { border-left: 4px solid var(--amber); background: #fffdf5; }
.b-head { display: flex; align-items: center; gap: 6px; font-size: 12.5px; font-weight: 700; margin-bottom: 6px; color: var(--ink); }
.b-card p { margin: 0; font-size: 13px; color: var(--ink-2); line-height: 1.65; }

.diag-strip {
  padding: 9px 12px; border-radius: 7px; background: var(--amber-soft); border: 1px solid #fde68a;
  font-size: 12.5px; color: #92400e; display: flex; align-items: center; gap: 8px; margin-bottom: 14px;
}
.diag-strip svg { flex: none; }

.ex-sec { display: flex; flex-direction: column; gap: 9px; }
.ex-head { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.ex-list { display: flex; flex-direction: column; gap: 9px; }
.ex-card { border: 1px solid var(--border); border-radius: 8px; padding: 11px 13px; background: #fff; }
.ex-top { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; margin-bottom: 7px; }
.link-mini { margin-left: auto; border: none; background: transparent; color: var(--primary); font-size: 12px; font-weight: 600; display: inline-flex; align-items: center; gap: 4px; padding: 2px 4px; }
.link-mini:hover { text-decoration: underline; }
.ex-quote { font-size: 13.5px; line-height: 1.6; }
.ex-ctx { margin-top: 8px; font-size: 12px; color: var(--muted); }
.ex-ctx summary { cursor: pointer; color: var(--primary); }
.ex-full { margin-top: 6px; padding: 9px 11px; border-radius: 6px; background: var(--surface-subtle); white-space: pre-wrap; color: var(--ink-2); line-height: 1.65; }

.edit-panel { display: flex; flex-direction: column; gap: 12px; }
.native-json { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 13px; }
.revision-error { font-size: 13px; color: #b91c1c; }
.f-lbl { min-width: 0; }
.f-lbl :is(input, textarea, select) { display: block; width: 100%; margin-top: 4px; font-weight: 400; }
.ep-mode-bar { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.ep-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.f-lbl { display: block; font-size: 12px; font-weight: 600; color: var(--ink-2); margin-bottom: 4px; }
.ep-actions { display: flex; justify-content: flex-end; gap: 8px; }
.diff-strip { display: flex; align-items: center; gap: 7px; padding: 9px 12px; border-radius: 7px; background: var(--primary-soft); color: #1e40af; font-size: 12.5px; }
.split-list { display: flex; flex-direction: column; gap: 6px; max-height: 200px; overflow-y: auto; }
.split-row { display: flex; align-items: center; gap: 7px; padding: 7px 9px; border: 1px solid var(--border); border-radius: 6px; font-size: 12.5px; cursor: pointer; }

.ver-list { display: flex; flex-direction: column; gap: 6px; }
.ver-row {
  width: 100%; border: 1px solid var(--border); background: #fff; border-radius: 7px;
  padding: 8px 11px; display: flex; align-items: center; gap: 10px; font-size: 12.5px; text-align: left;
}
.ver-row.active { border-color: var(--primary); background: var(--primary-soft); }

@media (max-width: 1024px) {
  .tax-grid { grid-template-columns: 1fr; }
  .tax-tree { position: static; max-height: 360px; }
}
@media (max-width: 680px) {
  .boundary-grid, .ep-grid { grid-template-columns: 1fr; }
}
</style>
