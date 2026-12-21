<script setup>
import { computed, onMounted, ref } from 'vue'
import {
  BookOpen, Upload, Search, CheckCircle2, AlertTriangle, Edit3, Save, X,
  ChevronDown, ChevronRight, Layers, ExternalLink, ShieldCheck
} from 'lucide-vue-next'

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

const editing = ref(false)
const editForm = ref({ name: '', definition: '', include: '', exclude: '', status: '', enabled: true })
const saving = ref(false)
const uploading = ref(false)
const showBehaviors = ref(true)

async function load(ver = '') {
  loading.value = true
  error.value = ''
  try {
    const qs = ver ? `?version=${encodeURIComponent(ver)}` : ''
    data.value = await props.api(`/workspace/taxonomy${qs}`)
    selectedVersion.value = data.value.active_version
    if (!selectedCatId.value || !data.value.categories.some(c => c.id === selectedCatId.value)) {
      selectedCatId.value = data.value.categories[0]?.id || ''
    }
  } catch (e) {
    error.value = e.message || '加载课程知识点库失败'
  } finally {
    loading.value = false
  }
}

onMounted(() => load())

const catMap = computed(() => {
  const m = new Map()
  for (const c of data.value?.categories || []) m.set(c.id, c)
  return m
})

const filteredCategories = computed(() => {
  const list = data.value?.categories || []
  const q = searchQ.value.trim().toLowerCase()
  return list.filter(c => {
    if (moduleTab.value !== 'ALL' && c.module !== moduleTab.value) return false
    if (!q) return true
    return [c.id, c.name, c.group, c.definition, c.include, c.exclude]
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

const activeCat = computed(() => catMap.value.get(selectedCatId.value) || null)

// Parse neighboring category IDs (e.g. W044, E009, P005) inside exclude text for instant jumping
const excludeTokens = computed(() => {
  const text = activeCat.value?.exclude || ''
  if (!text) return []
  const parts = []
  const regex = /\b([WEP]\d{3})\b/g
  let last = 0
  let m
  while ((m = regex.exec(text)) !== null) {
    if (m.index > last) parts.push({ text: text.slice(last, m.index), id: null })
    const id = m[1]
    parts.push({ text: id, id: catMap.value.has(id) ? id : null })
    last = m.index + id.length
  }
  if (last < text.length) parts.push({ text: text.slice(last), id: null })
  return parts
})

function toggleGroup(key) {
  const next = new Set(collapsedGroups.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  collapsedGroups.value = next
}

function pickCat(id) {
  selectedCatId.value = id
  editing.value = false
}

function startEdit() {
  if (!activeCat.value) return
  editing.value = true
  editForm.value = {
    name: activeCat.value.name,
    definition: activeCat.value.definition,
    include: activeCat.value.include,
    exclude: activeCat.value.exclude,
    status: activeCat.value.status,
    enabled: activeCat.value.enabled,
  }
}

async function saveEdit() {
  if (!activeCat.value) return
  saving.value = true
  error.value = ''
  try {
    await props.api(`/workspace/taxonomy/category/${encodeURIComponent(activeCat.value.id)}`, {
      method: 'PUT',
      body: JSON.stringify({ version: selectedVersion.value, ...editForm.value }),
    })
    editing.value = false
    notice.value = `已保存知识点 ${activeCat.value.id}（${editForm.value.name}）的修订。`
    await load(selectedVersion.value)
  } catch (e) {
    error.value = e.message || '保存失败'
  } finally {
    saving.value = false
  }
}

async function setActiveVersion() {
  try {
    await props.api('/workspace/taxonomy/active', {
      method: 'PUT',
      body: JSON.stringify({ version: selectedVersion.value }),
    })
    notice.value = `已将「${selectedVersion.value}」设为系统当前生效分类标准版本。`
  } catch (e) {
    error.value = e.message
  }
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
        <select v-model="selectedVersion" class="select select-sm" @change="load(selectedVersion)">
          <option v-for="v in data?.versions || []" :key="v.version" :value="v.version">{{ v.label }}</option>
        </select>
        <span v-if="data" class="pill" :class="data.approved ? 'pill-green' : 'pill-amber'">
          {{ data.approved ? '教师已批准冻结' : 'AI 协调草案 · 待审核' }}
        </span>
        <button type="button" class="btn btn-soft btn-sm" @click="setActiveVersion">
          <ShieldCheck :size="13" /> 设为生效版本
        </button>
      </div>
      <label class="btn btn-primary btn-sm" style="cursor:pointer">
        <Upload :size="14" /> {{ uploading ? '导入中…' : '导入已批准分类 JSON' }}
        <input type="file" accept=".json" @change="onImportJson" hidden />
      </label>
    </section>

    <!-- Data-Driven Taxonomy Provenance Strip (Hua et al., 2026) -->
    <section class="card prov-strip">
      <div class="prov-badge">数据驱动归纳体系</div>
      <p class="prov-text">
        本知识点库采用<b>数据驱动 × 课程目标对齐</b>的归纳范式（参考 Hua 等, 2026, <i>Curriculum-aligned analysis of assessment feedback</i>），从真实作业评语中自底向上提炼细粒度知识点与 7 类错误表现，并作为版本化 JSON 规范独立演进与冻结，确保多方法实验与教学统计基于同一套可审计口径。
      </p>
    </section>

    <div v-if="error" class="alert-box alert-error">
      <span>{{ error }}</span>
      <button class="btn btn-sm" @click="error = ''">关闭</button>
    </div>
    <div v-if="notice" class="alert-box alert-success">
      <span>{{ notice }}</span>
      <button class="btn btn-sm" @click="notice = ''">好的</button>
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
          <div class="card-sub num">匹配 {{ filteredCategories.length }} / {{ data.categories.length }} 项知识点</div>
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
                @click="pickCat(c.id)"
              >
                <span class="ti-id num">{{ c.id }}</span>
                <span class="ti-name">{{ c.name }}</span>
                <span v-if="c.hit_students > 0" class="ti-hit num">{{ c.hit_students }}人</span>
              </button>
            </div>
          </div>
          <div v-if="!groupedTree.length" class="empty-box">没有匹配的知识点</div>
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
                  <span class="pill" :class="activeCat.enabled ? 'pill-green' : 'pill-slate'">
                    {{ activeCat.enabled ? activeCat.status : '已停用' }}
                  </span>
                  <span class="pill pill-blue num">当前评语库命中约 {{ activeCat.hit_students }} 名学生</span>
                </div>
              </div>
            </div>
            <button v-if="!editing" type="button" class="btn btn-sm" @click="startEdit">
              <Edit3 :size="14" /> 编辑边界与定义
            </button>
          </div>

          <!-- Inline Edit Mode -->
          <div v-if="editing" class="edit-panel">
            <div class="ep-grid">
              <div>
                <label class="f-lbl">知识点名称 *</label>
                <input v-model="editForm.name" class="input" style="width:100%" />
              </div>
              <div>
                <label class="f-lbl">审核状态标签</label>
                <input v-model="editForm.status" class="input" style="width:100%" />
              </div>
            </div>
            <div>
              <label class="f-lbl">标准定义 *</label>
              <textarea v-model="editForm.definition" class="textarea" rows="2" style="width:100%"></textarea>
            </div>
            <div class="ep-grid">
              <div>
                <label class="f-lbl">包含情况（适用边界）</label>
                <textarea v-model="editForm.include" class="textarea" rows="3" style="width:100%"></textarea>
              </div>
              <div>
                <label class="f-lbl">排除与易混边界</label>
                <textarea v-model="editForm.exclude" class="textarea" rows="3" style="width:100%"></textarea>
              </div>
            </div>
            <label class="ep-check">
              <input v-model="editForm.enabled" type="checkbox" />
              <span>启用该知识点参与后续抽取与教学统计</span>
            </label>
            <div class="ep-actions">
              <button type="button" class="btn" @click="editing = false"><X :size="14" /> 取消</button>
              <button type="button" class="btn btn-primary" :disabled="saving" @click="saveEdit">
                <Save :size="14" /> {{ saving ? '保存中…' : '保存修订' }}
              </button>
            </div>
          </div>

          <!-- Read Mode: Standard Boundary Cards -->
          <template v-else>
            <div class="def-box">
              <div class="box-lbl">知识点核心定义</div>
              <p>{{ activeCat.definition || '暂无定义说明' }}</p>
            </div>

            <div class="boundary-grid">
              <div class="b-card b-include">
                <div class="b-head"><CheckCircle2 :size="15" color="#059669" /> 包含情况（适用范围）</div>
                <p>{{ activeCat.include || '同核心定义' }}</p>
              </div>
              <div class="b-card b-exclude">
                <div class="b-head"><AlertTriangle :size="15" color="#d97706" /> 排除与易混边界（点击编号跳转对照）</div>
                <p>
                  <template v-if="excludeTokens.length">
                    <template v-for="(tk, idx) in excludeTokens" :key="idx">
                      <button v-if="tk.id" type="button" class="code-jump" @click="pickCat(tk.id)">
                        {{ tk.id }} {{ catMap.get(tk.id)?.name }}
                      </button>
                      <span v-else>{{ tk.text }}</span>
                    </template>
                  </template>
                  <span v-else>暂无特殊排除边界说明</span>
                </p>
              </div>
            </div>

            <div v-if="activeCat.researcher_note" class="note-strip">
              <b>边界与研究提示：</b>{{ activeCat.researcher_note }}
            </div>

            <!-- Real Examples -->
            <div class="ex-sec">
              <div class="ex-head">
                <Layers :size="14" color="#2563eb" />
                <b>评语原文样例（{{ activeCat.examples?.length || 0 }}）</b>
              </div>
              <div v-if="!activeCat.examples?.length" class="card-sub">该知识点目前为课程扩展预留项，本批评语中尚无挂接样例。</div>
              <div v-else class="ex-list">
                <article v-for="(ex, i) in activeCat.examples" :key="i" class="ex-card">
                  <div class="ex-top">
                    <span class="pill pill-blue num">{{ ex.record_id }}</span>
                    <span class="pill pill-slate">{{ ex.batch || activeCat.module }}</span>
                    <span v-if="ex.source_model" class="card-sub">线索来源：{{ ex.source_model }}</span>
                    <button type="button" class="link-mini" @click="emit('open-review', ex.record_id)">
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

        <!-- 7 Standard Error Manifestations Reference -->
        <section class="card card-pad">
          <div class="card-head" style="margin-bottom:8px">
            <h3 class="card-title"><span class="title-dot cyan"></span> 统一错误表现维度（7 类可观察偏差）</h3>
            <button type="button" class="btn btn-sm" @click="showBehaviors = !showBehaviors">
              {{ showBehaviors ? '收起' : '展开' }}
            </button>
          </div>
          <div v-if="showBehaviors" class="beh-grid">
            <div v-for="b in data.behaviors" :key="b.id" class="beh-card">
              <div class="beh-top">
                <span class="pill pill-blue num">{{ b.id }}</span>
                <b>{{ b.name }}</b>
              </div>
              <div class="beh-def">{{ b.definition }}</div>
              <div v-if="b.include" class="beh-tip">可用：{{ b.include }}</div>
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
.prov-strip {
  padding: 10px 14px; display: flex; align-items: flex-start; gap: 10px;
  background: linear-gradient(90deg, #f8fbff 0%, #ffffff 100%);
  border-left: 3.5px solid var(--primary);
}
.prov-badge {
  flex: none; font-size: 11.5px; font-weight: 700; color: var(--primary);
  background: var(--primary-soft); border: 1px solid #bfdbfe;
  padding: 2px 8px; border-radius: 6px; margin-top: 1px;
}
.prov-text { margin: 0; font-size: 12.5px; color: var(--ink-2); line-height: 1.6; }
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

.def-box { background: var(--surface-subtle); border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; margin-bottom: 14px; }
.box-lbl { font-size: 12px; font-weight: 700; color: var(--muted); margin-bottom: 4px; }
.def-box p { margin: 0; font-size: 14px; color: var(--ink); line-height: 1.65; }

.boundary-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 14px; }
.b-card { border-radius: 8px; padding: 12px 14px; border: 1px solid var(--border); }
.b-include { border-left: 4px solid var(--green); background: #f6fef9; }
.b-exclude { border-left: 4px solid var(--amber); background: #fffdf5; }
.b-head { display: flex; align-items: center; gap: 6px; font-size: 12.5px; font-weight: 700; margin-bottom: 6px; color: var(--ink); }
.b-card p { margin: 0; font-size: 13px; color: var(--ink-2); line-height: 1.65; }
.code-jump {
  display: inline-flex; align-items: center; border: 1px solid #fcd34d; background: #fef3c7;
  color: #92400e; border-radius: 5px; padding: 0 6px; margin: 0 2px; font-size: 12px; font-weight: 600;
}
.code-jump:hover { background: #fde68a; }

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

.edit-panel { display: flex; flex-direction: column; gap: 12px; }
.ep-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.f-lbl { display: block; font-size: 12px; font-weight: 600; color: var(--ink-2); margin-bottom: 4px; }
.ep-check { display: flex; align-items: center; gap: 7px; font-size: 13px; cursor: pointer; }
.ep-actions { display: flex; justify-content: flex-end; gap: 8px; }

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
  .boundary-grid, .ep-grid { grid-template-columns: 1fr; }
}
</style>
