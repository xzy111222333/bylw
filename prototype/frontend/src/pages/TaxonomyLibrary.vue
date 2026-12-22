<script setup>
import InfoTip from '../components/InfoTip.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { BookOpen, Upload, Search, ChevronDown, ChevronRight, Layers, ExternalLink } from 'lucide-vue-next'

const props = defineProps({
  api: { type: Function, required: true },
})
const emit = defineEmits(['open-review', 'data-changed'])

const loading = ref(true)
const error = ref('')
const notice = ref('')
const data = ref(null)
const selectedVersion = ref('')
const moduleTab = ref('ALL')
const searchQ = ref('')
const collapsedGroups = ref(new Set())
const selectedCatId = ref('')

const uploading = ref(false)
const axis = ref('behaviors')
const dimensions = computed(() => {
  const spec = data.value
  if (!spec) return []
  const tabs = [['behaviors', '错误表现', spec.behaviors]]
  if (spec.issue_dimensions) tabs.push(
    ['status', '事项性质', spec.issue_dimensions.issue_status],
    ['precision', '证据明确度', spec.issue_dimensions.evidence_precision],
    ['boundaries', '易混边界', spec.boundaries],
  )
  return tabs
})
const entries = computed(() => dimensions.value.find(t => t[0] === axis.value)?.[2] || [])

async function load(ver = '') {
  loading.value = true
  error.value = ''
  try {
    const qs = ver ? `?version=${encodeURIComponent(ver)}` : ''
    data.value = await props.api(`/workspace/taxonomy${qs}`)
    selectedVersion.value = data.value.selected_version
    moduleTab.value = 'ALL'
    searchQ.value = ''
    axis.value = 'behaviors'
    collapsedGroups.value.clear()
  } catch (e) {
    selectedVersion.value = data.value?.selected_version || ''
    error.value = e.message || '加载课程知识点库失败'
  } finally {
    loading.value = false
  }
}

onMounted(() => load())

const filteredCategories = computed(() => {
  const list = data.value?.categories || []
  const q = searchQ.value.trim().toLowerCase()
  return list.filter(c => {
    if (moduleTab.value !== 'ALL' && c.module !== moduleTab.value) return false
    if (!q) return true
    return [c.id, c.name, c.group, c.definition, c.include, c.exclude, c.granularity, ...(c.optional_details || []), ...(c.sources || [])]
      .some(v => (v || '').toLowerCase().includes(q))
  })
})

const groupedTree = computed(() => {
  const tree = new Map()
  for (const c of filteredCategories.value) {
    const key = `${c.module}::${c.group}`
    if (!tree.has(key)) tree.set(key, { key, module: c.module, group: c.group, items: [] })
    tree.get(key).items.push(c)
  }
  return Array.from(tree.values())
})

watch(filteredCategories, list => {
  if (!list.some(c => c.id === selectedCatId.value)) selectedCatId.value = list[0]?.id || ''
  if (searchQ.value) collapsedGroups.value.clear()
})
const activeCat = computed(() => filteredCategories.value.find(c => c.id === selectedCatId.value))

function toggleGroup(key) {
  const next = new Set(collapsedGroups.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  collapsedGroups.value = next
}

async function onImportJson(e) {
  const file = e.target.files?.[0]
  if (!file) return
  uploading.value = true
  error.value = ''
  try {
    const fd = new FormData()
    fd.append('file', file)
    const res = await props.api('/taxonomies', { method: 'POST', body: fd })
    notice.value = `已成功导入已批准分类标准 ${res.version}（共 ${res.category_count} 项知识点）。`
    await load(res.version)
    emit('data-changed')
  } catch (err) {
    error.value = err.message || '导入分类标准 JSON 失败'
  } finally {
    uploading.value = false
    e.target.value = ''
  }
}

function modPill(m) {
  return m === 'Word' ? 'pill-blue' : m === 'Excel' ? 'pill-green' : 'pill-orange'
}
</script>

<template>
  <div class="tax-page">
    <!-- Top Version Switcher & JSON Import Bar -->
    <section class="card tax-bar">
      <div class="tb-left">
        <span class="tb-title"><BookOpen :size="16" color="#2563eb" /> 当前分类标准版本</span>
        <select v-model="selectedVersion" aria-label="查看分类版本" :disabled="loading" class="select select-sm" @change="load(selectedVersion)">
          <option v-for="v in data?.versions || []" :key="v.version" :value="v.version">{{ v.label }}</option>
        </select>
        <span v-if="data" class="pill" :class="data.fingerprint ? 'pill-green' : 'pill-slate'">{{ data.status_text }}</span>
        <InfoTip label="版本与统计口径">v1.0 为当前生效标准。历史版本仅供查阅。人数按本课程可识别学生去重，次数按当前采纳来源的明确问题统计，含待核验项。</InfoTip>
      </div>
      <label class="btn btn-sm" style="cursor:pointer">
        <Upload :size="14" /> {{ uploading ? '导入中…' : '导入历史版本' }}
        <input type="file" accept=".json" @change="onImportJson" hidden />
      </label>
    </section>

    <div v-if="error" class="alert-box alert-error">
      <span>{{ error }}</span>
      <button class="btn btn-sm" @click="error = ''">关闭</button>
    </div>
    <div v-if="notice" class="alert-box alert-success">
      <span>{{ notice }}</span>
      <button class="btn btn-sm" @click="notice = ''">关闭</button>
    </div>

    <div v-if="loading && !data" class="card card-pad empty-box">正在加载课程知识点库…</div>

    <div v-else-if="data" class="tax-grid">
      <!-- Left 3-Level Knowledge Tree -->
      <aside class="card tax-tree">
        <div class="tt-top">
          <div class="seg-tabs tt-tabs">
            <button
              v-for="m in [['ALL','全部'], ['Word','Word'], ['Excel','Excel'], ['PPT','PPT']]"
              :key="m[0]"
              type="button"
              class="seg-tab"
              :class="{ active: moduleTab === m[0] }"
              @click="moduleTab = m[0]"
            >{{ m[1] }}</button>
          </div>
          <div class="search-wrap">
            <Search :size="13" class="search-ico" />
            <input v-model="searchQ" class="input input-sm search-input" placeholder="搜编号、名称、边界词（如 页码/IF）" />
          </div>
          <div class="card-sub num">{{ groupedTree.length }} 个领域 · {{ filteredCategories.length }} 项知识点</div>
        </div>

        <div class="tt-list">
          <div v-for="grp in groupedTree" :key="grp.key" class="tt-group">
            <button type="button" class="tt-grp-head" @click="toggleGroup(grp.key)">
              <component :is="collapsedGroups.has(grp.key) ? ChevronRight : ChevronDown" :size="14" />
              <span class="pill" :class="modPill(grp.module)">{{ grp.module }}</span>
              <b>{{ grp.group }}</b>
              <span class="grp-cnt num">{{ grp.items.length }}</span>
            </button>
            <div v-if="!collapsedGroups.has(grp.key)" class="tt-items">
              <button
                v-for="c in grp.items"
                :key="c.id"
                type="button"
                class="tt-item"
                :class="{ active: selectedCatId === c.id, disabled: !c.enabled }"
                @click="selectedCatId = c.id"
              >
                <span class="ti-id num">{{ c.id }}</span>
                <span class="ti-name">{{ c.name }}</span>
                <span v-if="c.hit_students > 0" class="ti-hit num">{{ c.hit_students }}人</span>
              </button>
            </div>
          </div>
          <div v-if="!groupedTree.length" class="empty-box">没有匹配的知识点<button type="button"  class="link-btn" @click="searchQ = ''; moduleTab = 'ALL'">清除筛选</button></div>
        </div>
      </aside>

      <!-- Right Standard Detail & Boundary Card -->
      <section class="tax-detail">
        <div v-if="activeCat" class="card card-pad">
          <div class="td-head">
            <div class="td-title-row">
              <span class="id-badge num">{{ activeCat.id }}</span>
              <div>
                <h2 class="td-name">{{ activeCat.name }}</h2>
                <div class="td-crumbs">
                  <span class="pill" :class="modPill(activeCat.module)">{{ activeCat.module }}</span>
                  <span class="card-sub">{{ activeCat.group }}</span>
                  <span v-if="data.fingerprint" class="pill pill-blue num">{{ activeCat.hit_students }} 人 · {{ activeCat.hit_count }} 次</span>
                </div>
              </div>
            </div>
          </div>
          <div class="b-card b-include">
            <div class="b-head">判定规则</div>
            <p>{{ activeCat.definition }}</p>
            <div v-if="activeCat.optional_details?.length" class="td-crumbs details">
              <span class="card-sub">可选细节</span>
              <span v-for="d in activeCat.optional_details" :key="d" class="pill pill-blue">{{ d }}</span>
            </div>
          </div>
          <div v-if="activeCat.granularity || activeCat.exclude" class="note-strip">{{ activeCat.granularity || activeCat.exclude }}</div>
          <template v-if="activeCat">
            <div v-if="activeCat.examples?.length" class="ex-sec">
              <div class="ex-head">
                <Layers :size="14" color="#2563eb" />
                <b>评语原文样例（{{ activeCat.examples?.length || 0 }}）</b>
              </div>
              <div class="ex-list">
                <article v-for="(ex, i) in activeCat.examples" :key="i" class="ex-card">
                  <div class="ex-top">
                    <span class="pill pill-blue num">{{ ex.record_id }}</span>
                    <span class="pill pill-slate">{{ ex.batch || activeCat.module }}</span>
                    <span v-if="ex.source_model" class="card-sub">线索来源：{{ ex.source_model }}</span>
                    <button v-if="data.can_review" type="button" class="link-mini" @click="emit('open-review', ex.record_id)">
                      进入核验台 <ExternalLink :size="11" />
                    </button>
                  </div>
                  <div class="ex-quote"><mark class="ev-mark">{{ ex.quote }}</mark></div>
                  <details v-if="ex.context" class="ex-ctx">
                    <summary>展开完整脱敏评语上下文</summary>
                    <pre>{{ ex.context }}</pre>
                  </details>
                </article>
              </div>
            </div>
          </template>
        </div>

        <section v-if="entries.length" class="card card-pad">
          <div class="seg-tabs dimension-tabs">
            <button v-for="[key, label, rows] in dimensions" :key="key" type="button" class="seg-tab" :class="{active: axis === key}" @click="axis = key">{{ label }} {{ rows.length }}</button>
          </div>
          <div class="beh-grid">
            <div v-for="b in entries" :key="b.id" class="beh-card">
              <div class="beh-top"><span class="pill pill-blue num">{{ b.id }}</span><b>{{ b.name || b.title }}</b></div>
              <div v-if="b.definition || b.include || b.rule" class="beh-def">{{ b.definition || b.include || b.rule }}</div>
              <details v-if="b.evidence?.length" class="ex-ctx"><summary>原文证据</summary><p v-for="e in b.evidence" :key="e.record_id + ':' + e.start">{{ e.record_id }} · {{ e.quote }}</p></details>
            </div>
          </div>
        </section>
      </section>
    </div>
  </div>
</template>

<style scoped>
.tax-page { display: flex; flex-direction: column; gap: 14px; }
.tax-bar { padding: 11px 16px; display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.tb-left { display: flex; align-items: center; gap: 9px; flex-wrap: wrap; }
.tb-title { display: inline-flex; align-items: center; gap: 6px; font-weight: 700; font-size: 13.5px; }

.tax-grid { display: grid; grid-template-columns: 340px minmax(0, 1fr); gap: 14px; align-items: start; }
.tax-tree { display: flex; flex-direction: column; max-height: calc(100vh - 144px); position: sticky; top: 70px; overflow: hidden; }
.tt-top { padding: 12px; border-bottom: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; }
.tt-tabs { width: 100%; }
.tt-tabs .seg-tab { flex: 1; text-align: center; }
.search-wrap { position: relative; }
.search-ico { position: absolute; left: 8px; top: 50%; transform: translateY(-50%); color: var(--muted); }
.search-input { width: 100%; padding-left: 26px; }

.tt-list { flex: 1; overflow-y: auto; padding: 8px; display: flex; flex-direction: column; gap: 6px; }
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
.tt-item.disabled { opacity: 0.55; }
.ti-id { font-size: 11.5px; font-weight: 700; color: var(--muted); width: 40px; flex: none; }
.tt-item.active .ti-id { color: var(--primary); }
.ti-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ti-hit { font-size: 11px; color: #0369a1; background: #e0f2fe; padding: 1px 6px; border-radius: 999px; flex: none; }

.tax-detail { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.td-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding-bottom: 14px; border-bottom: 1px solid var(--border); margin-bottom: 14px; }
.td-title-row { display: flex; align-items: flex-start; gap: 12px; }
.id-badge { padding: 7px 11px; border-radius: 8px; background: var(--primary-soft); color: var(--primary); font-size: 15px; font-weight: 800; border: 1px solid #bfdbfe; }
.td-name { margin: 0 0 6px; font-size: 18px; font-weight: 800; color: var(--ink); }
.td-crumbs { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }

.tb-left, .tb-left select { min-width: 0; max-width: 100%; }
.tb-left select { width: auto; max-width: min(200px, 100%); }
.details { margin-top: 8px; }
.dimension-tabs { flex-wrap: wrap; max-width: 100%; margin-bottom: 12px; }
.b-card { border-radius: 8px; padding: 12px 14px; border: 1px solid var(--border); margin-bottom: 14px; }
.b-include { border-left: 4px solid var(--green); background: #f6fef9; }
.b-head { display: flex; align-items: center; gap: 6px; font-size: 12.5px; font-weight: 700; margin-bottom: 6px; color: var(--ink); }
.b-card p { margin: 0; font-size: 13px; color: var(--ink-2); line-height: 1.65; }

.note-strip { padding: 9px 12px; border-radius: 7px; background: #f8fafd; border: 1px solid var(--border); font-size: 12.5px; color: var(--muted); margin-bottom: 14px; }

.ex-sec { display: flex; flex-direction: column; gap: 9px; }
.ex-head { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.ex-list { display: flex; flex-direction: column; gap: 9px; }
.ex-card { border: 1px solid var(--border); border-radius: 8px; padding: 11px 13px; background: #fff; }
.ex-top { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; margin-bottom: 7px; }
.link-mini { margin-left: auto; border: none; background: transparent; color: var(--primary); font-size: 12px; font-weight: 600; display: inline-flex; align-items: center; gap: 3px; }
.ex-quote { font-size: 13.5px; line-height: 1.6; }
.ex-ctx { margin-top: 8px; font-size: 12px; color: var(--muted); }
.ex-ctx summary { cursor: pointer; color: var(--primary); }
.ex-ctx pre { white-space: pre-wrap; font-family: inherit; background: var(--surface-subtle); padding: 9px 11px; border-radius: 6px; margin: 6px 0 0; color: var(--ink-2); line-height: 1.6; }


.beh-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 10px; }
.beh-card { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; background: var(--surface-subtle); display: flex; flex-direction: column; gap: 5px; }
.beh-top { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.beh-def { font-size: 12px; color: var(--ink-2); line-height: 1.5; }
.beh-tip { font-size: 11.5px; color: var(--muted); }

@media (max-width: 1024px) {
  .tax-grid { grid-template-columns: 1fr; }
  .tax-tree { position: static; max-height: 360px; }
}
@media (max-width: 680px) {
  .td-title-row, .ex-top { flex-wrap: wrap; }
  .beh-grid { grid-template-columns: minmax(0, 1fr); }
}
</style>
