<script setup>
import { computed, ref, shallowRef, watch } from 'vue'
import { membershipDiff } from './membershipDiff'

const props = defineProps({
  api: { type: Function, required: true },
  group: { type: Object, required: true },
  run: { type: Object, required: true },
  version: { type: Number, required: true },
  units: { type: Map, required: true },
})
const emit = defineEmits(['plan-created', 'inspect'])
const levels = { name: 'L1 仅规范名称', manual: 'L2 生成分类手册', revise: 'L3 依据原文修订结构' }
const post = ref('manual')
const sampling = ref('diverse')
const consent = ref(false)
const submitting = ref(false)
const error = ref('')
const model = shallowRef(null)
const configuring = ref(false)
const ready = computed(() => model.value?.remote_ready && model.value.model)
const edition = computed(() => props.run.versions[props.version])
const research = computed(() => props.run.research)
const metrics = computed(() => research.value?.metrics)
const parent = computed(() => research.value?.parent)
const comparing = ref(false)
const source = shallowRef(null)
const compareError = ref('')
const changedOnly = ref(true)
const rows = computed(() => source.value ? membershipDiff(source.value, edition.value) : [])
const changes = computed(() => rows.value.filter(row => row.changed))
const visible = computed(() => changedOnly.value ? changes.value : rows.value)

watch([post, sampling, configuring], () => { consent.value = false })
watch(configuring, async (open, _, cleanup) => {
  if (!open) return
  let stale = false
  cleanup(() => { stale = true })
  model.value = null
  error.value = ''
  try {
    const data = await props.api('/induction/model')
    if (!stale) model.value = data
  } catch (e) {
    if (!stale) error.value = e.message
  }
})

async function derive() {
  if (!ready.value || !consent.value || submitting.value) return
  submitting.value = true
  error.value = ''
  try {
    const result = await props.api(`/induction/groups/${encodeURIComponent(props.group.id)}/derive`, {
      method: 'POST',
      body: JSON.stringify({ run_id: props.run.run_id, version: props.version, post: post.value, sampling: sampling.value, consent: true }),
    })
    if (!result?.id) throw new Error('未取得派生实验编号，请检查运行记录。')
    emit('plan-created', result)
  } catch (e) {
    error.value = e.message
  } finally {
    consent.value = false
    submitting.value = false
  }
}

async function compare() {
  comparing.value = !comparing.value
  if (!comparing.value || source.value) return
  compareError.value = ''
  try {
    const base = parent.value
    let original
    if (!base) {
      original = props.run.versions.find(v => v.id === edition.value.base_version_id)
    } else if (base.group_id === props.group.id) {
      original = props.group.runs.find(r => r.run_id === base.run_id)?.versions[base.version]
    } else {
      const data = await props.api(`/induction/groups/${encodeURIComponent(base.group_id)}`)
      const run = data.runs.find(r => r.run_id === base.run_id)
      original = base.version ? run?.revisions?.[base.version - 1] : run
    }
    if (!original) throw new Error('未找到来源版本。')
    source.value = original
    changedOnly.value = changes.value.length > 0
  } catch (e) {
    compareError.value = e.message
  }
}

function label(entry) {
  if (!entry) return '无记录'
  return entry.card ? `${entry.card.id} · ${entry.card.name}` : entry.status === 'noise' ? '离群' : '未覆盖'
}
</script>

<template>
  <section class="card derivation">
    <div class="controls">
      <b>{{ run.route }} · {{ edition.label }}</b>
      <span v-if="research?.level" class="pill pill-blue">{{ research.level }}</span>
      <span v-if="research?.stages?.length">{{ research.stages.join(' → ') }}</span>
      <span v-if="research?.unique != null">唯一文本 {{ research.unique }} 条</span>
      <span v-if="research && run.calls != null">模型调用 {{ run.calls }} 次</span>
      <span v-if="metrics?.moved != null">自动修订：拆出 {{ metrics.splits }} 类 · 合并减少 {{ metrics.merges }} 类 · 单独调整 {{ metrics.moved }} 条</span>
      <button v-if="parent || edition.base_version_id" type="button" class="btn btn-sm" :aria-expanded="comparing" @click="compare">
        {{ comparing ? '收起对照' : '与来源对照' }}
      </button>
      <button type="button" class="btn btn-sm btn-soft" :aria-expanded="configuring" :disabled="submitting" @click="configuring = !configuring">
        {{ configuring ? '取消派生' : '从此版本派生' }}
      </button>
    </div>
    <form v-if="configuring" @submit.prevent="derive">
      <fieldset class="controls" :disabled="submitting">
        <select v-model="post" aria-label="派生权限" class="select select-sm">
          <option v-for="(text, mode) in levels" :key="mode" :value="mode">{{ text }}</option>
        </select>
        <select v-model="sampling" aria-label="证据采样" class="select select-sm">
          <option value="diverse">代表、边缘与相邻样本</option>
          <option value="first">按原顺序采样</option>
        </select>
        <label v-if="ready" :title="model.model"><input v-model="consent" type="checkbox" /> 云端处理</label>
        <span v-else-if="!error">{{ model ? '云端模型未就绪' : '正在检查云端模型…' }}</span>
        <button class="btn btn-primary btn-sm" type="submit" :disabled="!ready || !consent">{{ submitting ? '提交中…' : '派生新实验' }}</button>
        <span class="card-sub">不重跑建类</span>
      </fieldset>
      <div v-if="error" class="alert-box" role="alert">{{ error }}</div>
    </form>
    <div v-if="comparing">
      <div v-if="compareError" class="alert-box" role="alert">{{ compareError }}</div>
      <template v-else-if="source">
        <div class="controls">
          <span v-if="parent">来源 {{ parent.group_id }} · {{ parent.run_id }} · V{{ parent.version + 1 }}</span>
          <span v-else>来源 {{ source.label }}</span>
          <b>{{ source.categories.length }} → {{ edition.categories.length }} 类</b>
          <label><input v-model="changedOnly" type="checkbox" /> 仅看同组成员或状态变化（{{ changes.length }}/{{ rows.length }}）</label>
        </div>
        <div v-if="!visible.length" class="card-sub">无成员差异</div>
        <div v-else class="comparison">
          <table>
            <thead><tr><th>原文</th><th>来源类别</th><th>当前类别</th></tr></thead>
            <tbody>
              <tr v-for="row in visible" :key="row.id">
                <td>
                  <button v-if="row.after" class="link-mini" type="button" @click="emit('inspect', { unitId: row.id, categoryId: row.after.card?.id })">{{ row.id }}</button>
                  <span v-else>{{ row.id }}</span> {{ units.get(row.id)?.text }}
                </td>
                <td v-for="side in ['before', 'after']" :key="side">
                  <details v-if="row[side]?.card">
                    <summary>{{ label(row[side]) }}（{{ row[side].card.members.length }}）</summary>
                    <div>{{ row[side].card.definition }}</div>
                    <div v-if="row[side].card.include">纳入：{{ row[side].card.include }}</div>
                    <div v-if="row[side].card.exclude">排除：{{ row[side].card.exclude }}</div>
                  </details>
                  <span v-else>{{ label(row[side]) }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <span v-else role="status">读取来源版本…</span>
    </div>
  </section>
</template>

<style scoped>
.derivation { padding: 10px 14px; display: grid; gap: 10px; grid-template-columns: minmax(0, 1fr); font-size: 12.5px; }
.controls { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; overflow-wrap: anywhere; }
.controls label, summary { cursor: pointer; }
fieldset { border: 0; padding: 0; margin: 0; min-width: 0; }
.comparison { overflow: auto; max-height: 38vh; margin-top: 8px; }
table { width: 100%; min-width: 530px; table-layout: fixed; border-collapse: collapse; }
th, td { text-align: left; padding: 7px; border-bottom: 1px solid var(--border); vertical-align: top; overflow-wrap: anywhere; }
th { position: sticky; top: 0; background: var(--surface-subtle); }
summary:hover { color: var(--primary); }
.link-mini { padding: 2px 4px; color: var(--primary); background: var(--primary-soft); border: 0; border-radius: 4px; cursor: pointer; }
.link-mini:hover { text-decoration: underline; }
</style>
