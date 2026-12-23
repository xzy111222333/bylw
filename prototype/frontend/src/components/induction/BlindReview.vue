<script setup>
import { computed, ref, watch } from 'vue'
import { Download, Lock, Upload } from 'lucide-vue-next'
import InfoTip from '../InfoTip.vue'
import { downloadJson, routeMeta } from '../../utils/induction'
import formHtml from './BlindForm.html?raw'

const props = defineProps({ api: Function, group: Object, axis: String, module: String, runs: Array, count: Number })
const emit = defineEmits(['summary'])
const sessions = ref([])
const sid = ref('')
const selected = computed(() => sessions.value.find(s => s.session_id === sid.value))
const holdout = computed(() => (props.group.snapshot.partition?.strata || [])
  .filter(s => props.module === 'all' || s.module === props.module).reduce((n,s) => n + s.holdout, 0))
const mode = ref(holdout.value ? 'holdout' : 'external')
const size = ref(Math.min(props.count, 5))
const sample = ref(Math.min(holdout.value, 5))
const input = ref('')
const version = ref(1)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const newRound = ref(false)
const answerFile = ref(null)
const eligible = computed(() => props.runs.filter(r => ['succeeded', 'completed'].includes(r.state)))
const editions = computed(() => Math.max(1, ...eligible.value.map(r => r.versions.length)))
const participating = computed(() => eligible.value.filter(r => r.versions[version.value - 1]?.categories.length))
const root = `/induction/groups/${encodeURIComponent(props.group.id)}/blind`
const questions = computed(() => input.value.split(/\r?\n/).map(s => s.trim()).filter(Boolean))
const status = { fit:'唯一适配', ambiguous:'歧义', unfit:'无法归类', skip:'跳过' }
const pct = n => n == null ? '—' : `${n}%`
const source = s => ({ internal:'建类集内评', holdout:'固定留出', external:'独立新题' })[s.mode]
const questionCount = computed(() => mode.value === 'external' ? questions.value.length : mode.value === 'holdout' ? sample.value : size.value)
const post = (path, data) => props.api(root + path, { method:'POST', body:JSON.stringify(data) })
watch(selected, s => emit('summary', s), { immediate:true })

async function run(action) {
  busy.value = true
  notice.value = error.value = ''
  try { await action() }
  catch (err) { error.value = err.message }
  finally { busy.value = false }
}
if (props.group.persisted) run(async () => {
  const result = await props.api(root)
  sessions.value = result.sessions.filter(s => s.axis === props.axis && s.module === props.module)
  sid.value = sessions.value[0]?.session_id || ''
})

function create() {
  run(async () => {
    const session = await post('', { axis:props.axis, module:props.module, version:version.value, mode:mode.value,
      ...(mode.value === 'internal' ? { size:size.value } : mode.value === 'external' ? { questions:questions.value } : { sample:sample.value }) })
    sessions.value.unshift(session)
    sid.value = session.session_id
    newRound.value = false
    input.value = ''
  })
}
function issue() {
  run(async () => {
    const packet = await post(`/${sid.value}/packages`)
    const html = formHtml.replace('__BLIND_PACKET__', () => JSON.stringify(packet).replaceAll('<', '\\u003c'))
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([html], { type:'text/html;charset=utf-8' }))
    link.download = `独立盲审-${packet.package_id}.html`
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    selected.value.issued++
    notice.value = '已生成单人盲审包'
  })
}
function submit(event) {
  const file = event.target.files[0]
  event.target.value = ''
  if (!file) return
  run(async () => {
    let answer
    try { answer = JSON.parse(await file.text()) }
    catch { throw new Error('请选择评审员导出的 JSON 答卷') }
    const session = await post(`/${sid.value}/answers`, answer)
    sessions.value[sessions.value.indexOf(selected.value)] = session
    notice.value = '已锁定原答'
  })
}
function exportTable() {
  const { mode, size, axis, module, version, rows, reviewers, partition_id, question_hash } = selected.value
  const anonymous = rows.map(({ run_id, route, calls, seconds, ...metrics }, i) => ({ manual:i+1, ...metrics }))
  downloadJson({ mode, size, axis, module, version, partition_id, question_hash, reviewers:reviewers.length, rows:anonymous }, '匿名盲审统计.json')
}
</script>

<template>
  <section class="card card-pad review">
    <div class="line heading">
      <h3 class="card-title"><Lock :size="15" color="#2563eb" /> 独立盲审
        <InfoTip label="盲审规则">每人一份 HTML，用浏览器离线填写。手册匿名轮换，题目相同。请分配唯一代号并核对交卷人，导入后不可覆盖。</InfoTip>
      </h3>
      <div v-if="sessions.length" class="line">
        <select v-model="sid" aria-label="盲审轮次" class="select select-sm" :disabled="busy" @change="newRound = false; error = notice = ''">
          <option v-for="(s,i) in sessions" :key="s.session_id" :value="s.session_id">第 {{ sessions.length-i }} 轮 · {{ s.version === 1 ? '初始自动版' : `修订 ${s.version}` }} · {{ source(s) }} · {{ s.size }} 题</option>
        </select>
        <button class="btn btn-sm" :disabled="busy" @click="newRound = !newRound; error = notice = ''">{{ newRound ? '返回本轮' : '新建盲审' }}</button>
      </div>
    </div>
    <div v-if="error" class="alert-box alert-error" role="alert">{{ error }}</div>
    <div v-if="notice" class="alert-box alert-success" role="status">{{ notice }}</div>
    <div v-if="!group.persisted" class="empty-box">请先保存实验组再发起盲审。</div>
    <div v-else-if="busy && !sessions.length" role="status">正在读取盲审…</div>
    <form v-else-if="!selected || newRound" @submit.prevent="create">
      <div class="line">
        <select v-model="version" class="select select-sm" aria-label="冻结版本">
          <option v-for="n in editions" :key="n" :value="n">{{ n === 1 ? '初始自动版' : `修订 ${n}` }}</option>
        </select>
        <span class="pill pill-blue">参评 {{ participating.length }} / {{ runs.length }} 条路线</span>
        <span class="card-sub">{{ participating.map(r => r.route).join('、') || '此版本无完整手册' }}</span>
      </div>
      <div class="line">
        <label v-if="holdout"><input v-model="mode" type="radio" value="holdout" /> 固定留出 · {{ holdout }} 题</label>
        <label><input v-model="mode" type="radio" value="external" /> 独立新题</label>
        <label><input v-model="mode" type="radio" value="internal" /> 建类集内评</label>
        <InfoTip label="题源区别">同一分区按固定顺序抽取留出问题，设为上限可全评。独立新题由协调者核实来源，内评随机抽取建类问题。</InfoTip>
        <label v-if="mode === 'holdout'">抽查 <input v-model.number="sample" type="number" min="1" :max="holdout" required /> / {{ holdout }} 题</label>
        <label v-if="mode === 'internal'">抽取 <input v-model.number="size" type="number" min="1" :max="Math.min(count,500)" required /> / {{ count }} 题</label>
      </div>
      <textarea v-if="mode === 'external'" v-model="input" required rows="5" placeholder="粘贴本模块未参与建类的脱敏问题，每行一题（最多 500 题）" aria-label="独立新题"></textarea>
      <div class="line">
        <button type="submit" class="btn btn-primary btn-sm" :disabled="busy || !participating.length || !questionCount">冻结手册与题目</button>
        <span class="card-sub">每人 {{ questionCount * participating.length }} 条判断</span>
      </div>
    </form>
    <template v-else>
      <div class="line">
        <span class="pill" :class="selected.mode === 'internal' ? 'pill-amber' : 'pill-blue'">{{ source(selected) }} · {{ selected.size }} 题</span>
        <span>参评 {{ selected.rows.length }}/{{ selected.planned }} 条路线 · 回收 {{ selected.reviewers.length }}/{{ selected.issued }} 份</span>
        <button class="btn btn-soft btn-sm" :disabled="busy" @click="issue"><Download :size="13" /> 生成单人盲审包</button>
        <button class="btn btn-primary btn-sm" :disabled="busy || selected.issued === selected.reviewers.length" @click="answerFile.click()"><Upload :size="13" /> 导入答卷</button>
        <input ref="answerFile" hidden type="file" accept=".json" @change="submit" />
      </div>
      <div v-if="!selected.reviewers.length" class="empty-box">尚未回收答卷</div>
      <template v-else>
        <div class="line heading">
          <div class="line">手册使用质量
            <InfoTip label="指标口径">有效覆盖、歧义、无法归类、可教学占全部未跳过判断的比例；粒度恰当以已选类判断为分母。一致率按同题全部有效评审对中判断和选类均相同的比例计算。耗时为填写中位数。重复运行稳定性需另做同条件复跑。</InfoTip>
          </div>
          <button class="btn btn-sm" @click="exportTable">导出匿名统计</button>
        </div>
        <div class="table-wrap"><table class="data-table">
          <thead><tr><th>路线</th><th>有效判断</th><th>跳过</th><th>有效覆盖</th><th>歧义</th><th>无法归类</th><th>粒度恰当</th><th>可教学</th><th>一致率 / 配对数</th><th>用时中位</th><th>建类调用</th><th>建类耗时</th></tr></thead>
          <tbody><tr v-for="r in selected.rows" :key="r.run_id">
            <td>{{ r.route }} · {{ routeMeta(r.route).name }}</td><td>{{ r.judgments }}</td><td>{{ r.skipped }}</td>
            <td>{{ pct(r.coverage) }}</td><td>{{ pct(r.ambiguity) }}</td><td>{{ pct(r.unfit) }}</td><td>{{ pct(r.granularity) }}</td><td>{{ pct(r.teaching) }}</td>
            <td>{{ r.pairs ? `${pct(r.agreement)} / ${r.pairs}` : '待同题双评' }}</td><td>{{ r.median_seconds == null ? '—' : `${r.median_seconds} 秒` }}</td>
            <td>{{ r.calls ?? '—' }}</td><td>{{ r.seconds == null ? '—' : `${r.seconds.toFixed(1)} 秒` }}</td>
          </tr></tbody>
        </table></div>
        <details><summary>锁定原答 · {{ selected.reviewers.length }} 人</summary>
          <p v-for="(r,i) in selected.reviewers" :key="r.reviewer_id">评审 {{ i+1 }} · {{ r.reviewer_id }} · {{ r.exposed ? '已看草案' : '未看草案' }}</p>
        </details>
        <details v-if="selected.differences.length"><summary>同题分歧 · {{ selected.differences.length }} 项</summary>
          <div v-for="(d,i) in selected.differences" :key="i" class="difference"><b>{{ d.route }} · {{ d.text }}</b>
            <p v-for="a in d.answers" :key="a.reviewer">评审 {{ a.reviewer }} · {{ status[a.status] }} {{ a.category }} · {{ a.note }}</p>
          </div>
        </details>
      </template>
    </template>
  </section>
</template>

<style scoped>
.review, form { display:grid; gap:16px; grid-template-columns:minmax(0,1fr); font-size:13px; }
.line { display:flex; flex-wrap:wrap; align-items:center; gap:10px; }
.heading { justify-content:space-between; }
textarea, input[type=number] { border:1px solid #cbd5e1; border-radius:8px; padding:9px; font:inherit; color:inherit; }
textarea { resize:vertical; }
summary, label { cursor:pointer; }
.difference { border-top:1px solid #e2e8f0; margin-top:10px; padding-top:10px; overflow-wrap:anywhere; }
p { margin:6px 0; color:var(--ink-2); }
</style>
