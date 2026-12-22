<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { Upload, Play, SlidersHorizontal } from 'lucide-vue-next'
import InfoTip from '../InfoTip.vue'
import { INDUCTION_FAMILIES, ROUTE_ORDER, axisLabel, moduleScopeLabel, routeMeta } from '../../utils/induction'

const props = defineProps({ api: { type: Function, required: true } })
const emit = defineEmits(['import-file', 'plan-created'])

const source = ref('pool')
const file = ref(null)
const column = ref('')
const sheet = ref('')
const workbook = computed(() => /\.xlsx$/i.test(file.value?.name))
const moduleScope = ref('Word')
const axis = ref('both')
const limit = ref(0)
const split = ref('all')
const repeats = ref(1)
const name = ref('')
const showAdvanced = ref(false)
const preset = ref('custom')
const customRoutes = ref(['A1', 'A2'])
const presets = {
  custom: { label: '自定义', help: '可混选九条路线。A、B 不选介入阶段时在本地建类。' },
  quick: { label: '快速建类', routes: ['B1'], help: 'B1 自动选择粒度，生成分类手册。' },
  stages: { label: '介入阶段对照', routes: ['B1'], groups: 8, help: '比较 P1、P2、P3 的全部开关组合。开启 P3 时按原文修订结构。' },
  permissions: { label: '后处理权限对照', routes: ['B1'], groups: 4, help: '依次保留原始结果、规范名称、生成手册、按原文修订结构。' },
  contribution: { label: '分组贡献对照', routes: ['B1'], groups: 3, help: '比较 C1 直接归纳、随机分组后生成手册、B1 聚类后生成手册。' },
  routes: { label: '九路线对照', routes: ROUTE_ORDER, help: '在同一数据范围内运行全部九条路线。' },
  uniform: { label: '九路线 · 统一手册', routes: ROUTE_ORDER, groups: 2, help: '先建类，再隐藏原名称与定义，仅用成员证据统一重写，锁定归属。' },
  ablation: { label: '融合消融对照', routes: ['D1'], groups: 4, help: '比较 D1 完整流程与分别去掉抽象、聚类、修订的结果。' },
}
const plan = computed(() => presets[preset.value])
const custom = computed(() => preset.value === 'custom')
const routes = computed(() => plan.value.routes ?? customRoutes.value)
const canIntervene = computed(() => custom.value && routes.value.some(id => routeMeta(id).localDiscovery))
const p1 = ref(false)
const p2 = ref(false)
const post = ref('native')
const permissions = { native: '保留原始结果', name: '仅规范名称', manual: '生成分类手册', revise: '依据原文修订结构' }
const duplicates = ref('unique')
const sampling = ref('diverse')
const granularity = ref('auto')
const options = computed(() => ({
  preset: preset.value,
  p1: canIntervene.value && p1.value,
  p2: canIntervene.value && p2.value,
  post: canIntervene.value ? post.value : preset.value === 'quick' ? 'manual' : 'native',
  duplicates: duplicates.value,
  sampling: sampling.value,
  granularity: preset.value === 'quick' ? 'auto' : canTune.value ? granularity.value : 'fixed',
  random_groups: false,
}))
const consent = ref(false)
const preview = ref(null)
let sourceRevision = 0
const previewing = ref(false)
const submitting = ref(false)
const error = ref('')

const defaults = { k: 8, seed: 42, lexical_features: 'char', prompt: 'optimized', window: 48, batch: 15, steps: 24, ablation: 'none' }
const params = reactive({ ...defaults })
const ablationNames = { none: '完整流程', no_abstract: '去抽象', no_cluster: '去聚类', no_revision: '去修订' }
const fields = [
  { key: 'lexical_features', label: '特征粒度', choices: { char: '字符', word: '中文分词' } },
  { key: 'prompt', label: '归纳方式', choices: { optimized: '结构化提示', basic: '基础提示', panorama: '全景归纳与分批回填' } },
  { key: 'window', label: '每块问题上限', min: 1, max: 200 },
  { key: 'batch', label: '每批问题数', min: 1, max: 200 },
  { key: 'steps', label: '工具步数上限', min: 1, max: 100 },
  { key: 'ablation', label: '消融配置', choices: ablationNames },
]
const parameterRoutes = computed(() => preset.value === 'contribution' ? ['B1', 'C1'] : routes.value)
function usesParam(id, key) {
  if (key === 'ablation' && !custom.value) return false
  if (id === 'D1' && custom.value) {
    if (params.ablation === 'no_cluster' && key === 'k') return false
    if (params.ablation === 'no_abstract' && key === 'batch') return false
  }
  return routeMeta(id).params.includes(key)
}
const hasK = computed(() => parameterRoutes.value.some(id => usesParam(id, 'k')))
const canTune = computed(() => hasK.value || routes.value.includes('B2'))
const fixedK = computed(() => hasK.value && options.value.granularity === 'fixed')
const activeFields = computed(() => fields.map(field => ({
  ...field, ids: parameterRoutes.value.filter(id => usesParam(id, field.key)),
})).filter(field => field.ids.length))
const remote = computed(() => !custom.value || routes.value.some(id => !routeMeta(id).localDiscovery)
  || options.value.p1 || options.value.p2 || options.value.post !== 'native')
const groupCount = computed(() => (plan.value.groups ?? 1) * repeats.value)
const subRuns = computed(() => (preview.value?.scopes.length ?? 0) * routes.value.length * groupCount.value)
const blocker = computed(() => {
  if (!routes.value.length) return '请至少选择一种方法。'
  if (!inRange(params.seed, 0, 2147483647)) return '随机种子须为 0 至 2147483647 的整数。'
  if (fixedK.value && !inRange(params.k, 1, 200)) return '聚类或主题数 K 须为 1 至 200 的整数。'
  for (const { key, label, min, max } of activeFields.value) {
    if (min != null && !inRange(params[key], min, max)) return `${label}须为 ${min} 至 ${max} 的整数。`
  }
  if (!subRuns.value) return '没有可建类的候选单元，请调整数据范围后重新预检。'
  if (remote.value && (!preview.value.remote_ready || !preview.value.host || !preview.value.model)) return '外部模型未就绪，请检查服务配置或使用本地建类。'
  return ''
})

function inRange(value, min, max) {
  return Number.isInteger(value) && value >= min && value <= max
}

watch([source, file, column, sheet, moduleScope, axis, limit, split], () => {
  sourceRevision++
  preview.value = null
  consent.value = false
  error.value = ''
})
watch([routes, params, options, repeats], () => { consent.value = false }, { deep: true })

function chooseFile(event) {
  const selected = event.target.files[0]
  event.target.value = ''
  if (!selected) return
  if (source.value === 'handbook') return emit('import-file', selected)
  file.value = selected
  column.value = ''
  sheet.value = ''
}

async function runPreview() {
  if (previewing.value || submitting.value || (source.value === 'upload' && !file.value)) return
  previewing.value = true
  const revision = sourceRevision
  error.value = ''
  consent.value = false
  preview.value = null
  const body = new FormData()
  if (source.value === 'upload') {
    body.set('file', file.value)
    body.set('column', column.value.trim())
    if (workbook.value) body.set('sheet', sheet.value.trim())
  }
  body.set('module', moduleScope.value)
  body.set('axis', axis.value)
  body.set('limit', split.value === 'all' ? limit.value : 0)
  body.set('split', split.value)
  try {
    const result = await props.api('/induction/preview', { method: 'POST', body })
    if (revision !== sourceRevision) return
    if (!result?.preview_id) throw new Error('未取得预检编号，请重新预检。')
    preview.value = result
  } catch (err) {
    if (revision === sourceRevision) error.value = err.message || '预检失败，请检查输入数据。'
  } finally {
    previewing.value = false
  }
}

async function startBuild() {
  if (!preview.value || submitting.value || blocker.value || (remote.value && !consent.value)) return
  submitting.value = true
  error.value = ''
  const config = { ...defaults, seed: params.seed }
  if (fixedK.value) config.k = params.k
  for (const { key } of activeFields.value) config[key] = params[key]
  const payload = {
    preview_id: preview.value.preview_id,
    name: name.value.trim() || `${moduleScope.value === 'all' ? '全模块' : moduleScope.value} · ${axisLabel(axis.value)}建类`,
    routes: routes.value,
    repeats: repeats.value,
    ...options.value,
    consent: remote.value && consent.value,
    params: config,
  }
  try {
    const result = await props.api('/induction/groups', { method: 'POST', body: JSON.stringify(payload) })
    if (!result?.id) throw new Error('未取得实验组编号，请检查运行记录。')
    preview.value = null
    emit('plan-created', { id: result.id })
  } catch (err) {
    error.value = err.message || '提交失败，请重新预检后再试。'
  } finally {
    consent.value = false
    submitting.value = false
  }
}
</script>

<template>
  <div class="ind-create">
    <div class="create-grid" :class="{ single: source === 'handbook' }">
      <form class="card card-pad" @submit.prevent="runPreview">
        <fieldset :disabled="submitting">
          <div class="card-head">
            <h3 class="card-title"><span class="title-dot"></span> {{ source === 'handbook' ? '导入手册' : '1. 选择评语数据' }}</h3>
            <div class="seg-tabs">
              <button v-for="(label, key) in { pool: '内置脱敏库', upload: '上传表格', handbook: '导入手册' }" :key="key"
                type="button" class="seg-tab" :class="{ active: source === key }" :aria-pressed="source === key" @click="source = key">{{ label }}</button>
            </div>
          </div>
          <div class="cfg-stack">
            <label v-if="source !== 'pool'" class="upload-drop">
              <Upload :size="20" color="#2563eb" />
              <strong>{{ source === 'handbook' ? '选择候选分类手册 JSON' : file?.name || '选择评语表格（XLSX / CSV）' }}</strong>
              <input type="file" :accept="source === 'handbook' ? '.json' : '.xlsx,.csv'" @change="chooseFile" />
            </label>
            <template v-if="source !== 'handbook'">
              <div v-if="source === 'upload'" class="cfg-row-2">
                <label><span class="f-lbl">评语列名</span><input v-model="column" class="input" placeholder="自动识别" /></label>
                <label v-if="workbook"><span class="f-lbl">工作表名</span><input v-model="sheet" class="input" placeholder="全部工作表" /></label>
              </div>
              <label><span class="f-lbl">实验名称</span><input v-model="name" class="input" placeholder="留空按模块与维度命名" /></label>
              <div>
                <span class="f-lbl">课程模块{{ source === 'upload' ? '（筛选并补全缺失模块）' : '' }}</span>
                <div class="seg-tabs module-tabs">
                  <button v-for="m in ['all', 'Word', 'Excel', 'PPT']" :key="m" type="button" class="seg-tab"
                    :class="{ active: moduleScope === m }" :aria-pressed="moduleScope === m" @click="moduleScope = m">{{ m === 'all' ? '全部' : m }}</button>
                </div>
              </div>
              <div class="cfg-row-2">
                <label><span class="f-lbl">构建维度</span>
                  <select v-model="axis" class="select">
                    <option value="both">课程知识点与错误表现</option>
                    <option value="knowledge">课程知识点</option>
                    <option value="behavior">错误表现</option>
                  </select>
                </label>
                <div>
                  <div class="f-lbl">数据分区 <InfoTip label="固定分区">按模块和作业批次分层，目标留出 20% 的记录。相同评语与规范化后相同的问题整组隔离，留出集去重。</InfoTip></div>
                  <select v-model="split" class="select" aria-label="数据分区">
                    <option value="all">快速开发</option><option value="fixed">固定建类与留出集</option>
                  </select>
                </div>
                <label v-if="split === 'all'"><span class="f-lbl">取前 N 个候选单元（0 为全部）</span>
                  <input v-model.number="limit" type="number" min="0" max="20000" required class="input" />
                </label>
                <div>
                  <label><span class="f-lbl">重复文本处理</span>
                    <select v-model="duplicates" class="select">
                      <option value="unique">去重并保留频次</option><option value="raw">保留全部问题</option>
                    </select>
                  </label>
                </div>
                <label><span class="f-lbl">证据采样</span>
                  <select v-model="sampling" class="select">
                    <option value="diverse">代表、边缘与相邻样本</option><option value="first">按原文顺序</option>
                  </select>
                </label>
                <label><span class="f-lbl">随机种子</span>
                  <input v-model.number="params.seed" type="number" min="0" max="2147483647" required class="input" />
                </label>
                <div>
                  <div class="f-lbl">重复次数 <InfoTip label="重复实验">每次独立建组，使用相同输入。本地随机种子逐次加一，远程模型不指定种子。</InfoTip></div>
                  <select v-model="repeats" class="select" aria-label="重复次数"><option v-for="n in 5" :key="n" :value="n">{{ n }} 次</option></select>
                </div>
              </div>
              <div class="run-bar">
                <InfoTip label="预检范围">在本机解析、脱敏并拆分问题。预检不调用模型。</InfoTip>
                <button type="submit" class="btn btn-soft" :disabled="previewing || (source === 'upload' && !file)">
                  {{ previewing ? '预检中…' : preview ? '重新预检' : '预检' }}
                </button>
              </div>
            </template>
          </div>
        </fieldset>
      </form>

      <section v-if="source !== 'handbook'" class="card card-pad">
        <fieldset :disabled="submitting">
          <div class="card-head">
            <h3 class="card-title"><span class="title-dot cyan"></span> 2. 选择构建方法（{{ routes.length }} / {{ ROUTE_ORDER.length }}）</h3>
            <div class="head-ops">
              <button v-if="custom" type="button" class="btn btn-sm" @click="customRoutes = routes.length === ROUTE_ORDER.length ? [] : [...ROUTE_ORDER]">
                {{ routes.length === ROUTE_ORDER.length ? '清空' : '全选' }}
              </button>
              <button v-if="activeFields.length" type="button" class="btn btn-sm" :class="{ 'btn-soft': showAdvanced }" :aria-expanded="showAdvanced" @click="showAdvanced = !showAdvanced">
                <SlidersHorizontal :size="13" /> 高级参数
              </button>
            </div>
          </div>
          <div class="family-list">
            <div>
              <div class="f-lbl">实验方案 <InfoTip label="方案说明">{{ plan.help }}</InfoTip></div>
              <select v-model="preset" aria-label="实验方案" class="select">
                <option v-for="(item, key) in presets" :key="key" :value="key">{{ item.label }}{{ item.groups ? ` · ${item.groups} 组` : '' }}</option>
              </select>
            </div>
            <div v-if="!custom" class="fam-chips">
              <span v-for="id in routes" :key="id" class="pill pill-blue">{{ routeMeta(id).fullName }}</span>
              <span v-if="preset === 'contribution'" class="pill pill-slate">对照：C1、随机分组</span>
              <span v-if="preset === 'quick'" class="pill pill-slate">自动粒度 · 生成分类手册</span>
            </div>
            <template v-else>
            <div v-for="fam in INDUCTION_FAMILIES" :key="fam.key">
              <div class="fam-lbl">{{ fam.label }}</div>
              <div class="fam-chips">
                <label v-for="r in fam.routes" :key="r.id" class="m-chip" :class="{ active: routes.includes(r.id) }">
                  <input v-model="customRoutes" type="checkbox" :value="r.id" />
                  <b class="num">{{ r.id }}</b> {{ r.name }}
                  <span v-if="r.localDiscovery" class="pill pill-green">可本地</span>
                </label>
              </div>
            </div>
            </template>
            <div v-if="canIntervene">
              <div class="f-lbl">大模型介入 · A / B <InfoTip label="介入阶段">P1 在聚类前增强问题语义，P2 在聚类中提供关系指导，P3 在聚类后处理结果。不选则保留原生方法。</InfoTip></div>
              <div class="fam-chips">
                <label class="consent-check"><input v-model="p1" type="checkbox" /> P1 语义增强</label>
                <label class="consent-check"><input v-model="p2" type="checkbox" /> P2 关系指导</label>
                <label class="consent-check"><input type="checkbox" :checked="post !== 'native'" @change="post = $event.target.checked ? 'manual' : 'native'" /> P3 规范与修订</label>
              </div>
            </div>
            <div v-if="custom && routes.some(id => !routeMeta(id).localDiscovery)" class="fam-chips">
              <span v-if="routes.some(id => id.startsWith('C'))" class="pill pill-blue">C · P4 自主建类 / L4</span>
              <span v-if="routes.includes('D1')" class="pill pill-blue">D1 · {{ ablationNames[params.ablation] }}</span>
            </div>
            <div v-if="canIntervene || (hasK && preset !== 'quick')" class="cfg-row-2">
              <label v-if="canIntervene"><span class="f-lbl">后处理权限 · A / B</span>
                <select v-model="post" class="select">
                  <option v-for="(label, key, i) in permissions" :key="key" :value="key">L{{ i }} · {{ label }}</option>
                </select>
              </label>
              <label v-if="canTune"><span class="f-lbl">聚类粒度</span>
                <select v-model="granularity" class="select">
                  <option value="fixed">{{ hasK ? '固定 K' : '固定密度参数' }}</option><option value="auto">自动选择</option>
                </select>
              </label>
              <label v-if="fixedK"><span class="f-lbl">聚类或主题数 K</span>
                <input v-model.number="params.k" type="number" min="1" max="200" class="input" />
              </label>
            </div>
          </div>
          <div v-if="showAdvanced && activeFields.length" class="adv-box cfg-stack">
            <div class="adv-grid">
              <label v-for="field in activeFields" :key="field.key">
                <span class="f-lbl">{{ field.label }} · {{ field.ids.join(' / ') }}</span>
                <select v-if="field.choices" v-model="params[field.key]" class="select select-sm">
                  <option v-for="(label, key) in field.choices" :key="key" :value="key">{{ label }}</option>
                </select>
                <input v-else v-model.number="params[field.key]" type="number" :min="field.min" :max="field.max" class="input input-sm" />
              </label>
            </div>
          </div>
        </fieldset>
      </section>
    </div>

    <section v-if="preview" class="card card-pad cfg-stack" aria-live="polite">
      <div class="card-head">
        <h3 class="card-title"><span class="title-dot"></span> 3. 核对预检结果</h3>
        <span class="pill pill-blue num">{{ groupCount }} 组 · {{ subRuns }} 个子任务</span>
      </div>
      <div class="stat-strip num">
        <div v-for="(label, key) in { records: '评语', candidates: '候选单元', review: '待审', excluded: '排除' }" :key="key" class="ss-cell">
          <span>{{ label }}</span><b>{{ key === 'review' ? preview.counts.review - (preview.counts.unsampled || 0) : preview.counts[key] }}</b>
        </div>
      </div>
      <div class="fam-chips">
        <span v-for="scope in preview.scopes" :key="`${scope.axis}-${scope.module}`" class="pill pill-blue">
          {{ moduleScopeLabel(scope.module) }} · {{ axisLabel(scope.axis) }} {{ scope.count }}
        </span>
      </div>
      <details v-if="preview.partition">
        <summary>建类 {{ preview.partition.build }} · 留出 {{ preview.partition.holdout }} · 去重 {{ preview.partition.duplicates }} · 跨区重复 {{ preview.partition.overlap.normalized_units }} · {{ preview.partition.fingerprint.slice(0, 12) }}</summary>
        <div class="table-wrap"><table class="data-table">
          <thead><tr><th>模块</th><th>批次</th><th>留出记录 / 总数</th><th>建类问题</th><th>留出问题</th></tr></thead>
          <tbody><tr v-for="s in preview.partition.strata" :key="JSON.stringify([s.module,s.batch])">
            <td>{{ s.module }}</td><td>{{ s.batch || '未标注' }}</td><td>{{ s.held_records }} / {{ s.records }}</td><td>{{ s.build }}</td><td>{{ s.holdout }}</td>
          </tr></tbody>
        </table></div>
      </details>
      <div v-if="preview.units.length" class="samples">
        <div v-for="unit in preview.units" :key="unit.id"><b>{{ unit.module }}</b> {{ unit.text }}</div>
      </div>
      <p v-if="blocker" class="notice">{{ blocker }}</p>
      <div class="run-bar">
        <div v-if="remote" class="remote-info">
          <label v-if="!blocker" class="consent-check">
            <input v-model="consent" type="checkbox" :disabled="submitting" />
            云端建类
          </label>
          <InfoTip v-if="!blocker" label="建类模型">{{ preview.model }} · 使用脱敏问题及中间结果</InfoTip>
        </div>
        <span v-else class="safe-note">本地运行</span>
        <InfoTip label="预检详情">预览前 100 个候选单元。未抽取 {{ preview.counts.unsampled || 0 }} 项。{{ preview.warnings.join(' ') }}</InfoTip>
        <button type="button" class="btn btn-primary" :disabled="submitting || !!blocker || (remote && !consent)" @click="startBuild">
          <Play :size="14" /> {{ submitting ? '提交中…' : '开始构建' }}
        </button>
      </div>
    </section>
    <div v-if="error" class="alert-box alert-error" role="alert">{{ error }}</div>
  </div>
</template>

<style scoped>
.ind-create, .cfg-stack, .family-list { display: flex; flex-direction: column; gap: 12px; }
.ind-create { font-size: 12.5px; color: var(--ink-2); overflow-wrap: anywhere; }
.create-grid { display: grid; grid-template-columns: minmax(0, 1.02fr) minmax(0, 1fr); gap: 14px; align-items: start; }
.create-grid.single { grid-template-columns: 1fr; }
fieldset { min-width: 0; padding: 0; margin: 0; border: 0; }
summary { cursor:pointer; color:var(--primary); }
.card-head, .seg-tabs { flex-wrap: wrap; gap: 6px; }
.input, .select, .module-tabs { width: 100%; min-width: 0; }
.module-tabs .seg-tab { flex: 1; }
.upload-drop {
  position: relative; display: flex; flex-direction: column; align-items: center; gap: 7px;
  padding: 20px 14px; border: 1.5px dashed #bfd4f2; border-radius: 9px; background: #f8fbff;
  cursor: pointer; font-size: 13px;
}
.upload-drop:hover, .upload-drop:focus-within { border-color: var(--primary); background: var(--primary-soft); color: var(--primary); }
.upload-drop input, .m-chip input { position: absolute; width: 1px; height: 1px; opacity: 0; }
.cfg-row-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; align-items: end; }
.f-lbl { display: block; font-size: 12px; font-weight: 600; margin-bottom: 5px; }
.head-ops, .fam-chips { display: flex; flex-wrap: wrap; gap: 7px; }
.family-list { margin-bottom: 12px; gap: 10px; }
.fam-lbl { font-size: 12px; font-weight: 700; color: var(--muted); margin-bottom: 5px; }
.m-chip {
  position: relative; display: inline-flex; align-items: center; gap: 5px; padding: 6px 10px; border-radius: 7px;
  border: 1px solid var(--border-strong); background: #fff; cursor: pointer;
}
.m-chip:hover { border-color: #93c5fd; background: #f8fbff; }
.m-chip.active { border-color: var(--primary); background: var(--primary-soft); color: var(--primary); font-weight: 600; }
.m-chip:focus-within, .upload-drop:focus-within { outline: 2px solid var(--primary); outline-offset: 2px; }
.m-chip .pill { font-size: 10px; padding: 0 5px; }
.adv-box { padding: 11px 12px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface-subtle); margin-bottom: 12px; }
.adv-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); align-items: end; gap: 10px; }
.run-bar { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; padding-top: 12px; border-top: 1px solid var(--border); }
.consent-check, .safe-note { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; }
.remote-info { display: inline-flex; align-items: center; gap: 4px; }
.consent-check { cursor: pointer; align-items: baseline; }
.safe-note { color: #047857; }
.notice { color: #92400e; margin: 0; }
.run-bar + .notice { margin-top: 8px; }
.stat-strip { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
.ss-cell { padding: 9px 10px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface-subtle); display: flex; flex-direction: column; gap: 2px; }
.ss-cell span { font-size: 11.5px; color: var(--muted); }
.ss-cell b { font-size: 17px; font-weight: 800; color: var(--ink); }
.samples { max-height: 160px; overflow-y: auto; line-height: 1.7; }
.samples b { color: var(--muted); margin-right: 6px; }
@media (max-width: 1024px) {
  .create-grid { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 640px) {
  .stat-strip { grid-template-columns: repeat(2, 1fr); }
  .cfg-row-2 { grid-template-columns: minmax(0, 1fr); }
}
</style>
