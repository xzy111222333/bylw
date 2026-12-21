<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Ban, BookOpen, Check, ClipboardCheck, History, RotateCcw, X } from 'lucide-vue-next'

const props = defineProps({
  record: { type: Object, required: true },
  model: { type: String, required: true },
  itemId: { type: String, default: '' },
  api: { type: Function, required: true },
})
const emit = defineEmits(['close', 'saved'])
const models = ['GPT', 'Gemini', 'DeepSeek']
const labels = { confirmed: '已确认', excluded: '已排除', pending: '待复核' }
const base = `/teaching/${encodeURIComponent(props.record.id)}`
const dialog = ref(null)
const source = ref(null)
const list = ref(null)
const panel = ref(null)
const active = ref(props.model)
const items = computed(() => props.record.models[active.value])
const selected = ref(items.value.find(row => row.id === props.itemId)?.id ?? items.value[0]?.id)
const item = computed(() => items.value.find(row => row.id === selected.value))
const saving = ref(false)
const error = ref('')
const message = ref('')
const draft = ref({})
const savedFields = computed(() => {
  if (!item.value) return {}
  const { group, knowledge, behavior, reason = '' } = item.value.decision ?? item.value
  return { group, knowledge, behavior, reason }
})
const dirty = computed(() => Object.keys(savedFields.value).some(key => draft.value[key] !== savedFields.value[key]))
const evidence = computed(() => {
  const text = props.record.text
  const quote = item.value?.evidence
  const start = quote ? text.indexOf(quote) : -1
  if (start < 0) return { before: text }
  return { before: text.slice(0, start), quote, after: text.slice(start + quote.length) }
})

watch(savedFields, fields => { draft.value = { ...fields } }, { immediate: true })
function allowLeave() {
  return !saving.value && (!dirty.value || window.confirm('本条修改尚未保存，确定放弃修改吗？'))
}
function close() {
  if (allowLeave()) dialog.value.close()
}
function revealSelection() {
  const mark = source.value.querySelector('mark')
  source.value.scrollTop = mark ? mark.offsetTop - source.value.clientHeight / 3 : 0
  const current = list.value.querySelector('[aria-pressed="true"]')
  list.value.scrollTop = current ? current.offsetTop - list.value.clientHeight / 3 : 0
}
async function select(model, id) {
  if ((active.value === model && selected.value === id) || !allowLeave()) return
  active.value = model
  selected.value = id
  error.value = message.value = ''
  await nextTick()
  panel.value.scrollTop = 0
  revealSelection()
}

const historyOpen = ref(false)
const history = ref(null)
const loadingHistory = ref(false)
const historyError = ref('')
async function loadHistory() {
  loadingHistory.value = true
  historyError.value = ''
  try {
    history.value = (await props.api(`${base}/history`)).items
  } catch (e) {
    historyError.value = e.message
  } finally {
    loadingHistory.value = false
  }
}
function toggleHistory() {
  historyOpen.value = !historyOpen.value
  if (historyOpen.value && !history.value && !loadingHistory.value) loadHistory()
}
async function save(status) {
  const target = { model: active.value, item_id: selected.value }
  const fields = Object.fromEntries(Object.entries(draft.value).map(([key, value]) => [key, value.trim()]))
  error.value = message.value = ''
  if (!fields.group || !fields.knowledge || !fields.behavior) {
    error.value = '请填写问题类别、知识点和错误表现。'
    return
  }
  if (!fields.reason) {
    error.value = '请填写复核理由。'
    return
  }
  saving.value = true
  try {
    const decision = await props.api(`${base}/decisions`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...target, status, ...fields }),
    })
    emit('saved', { ...target, decision })
    if (history.value) history.value.unshift({ ...target, ...decision })
    message.value = `已保存：${target.model} · ${target.item_id} ${labels[status]}`
  } catch (e) {
    error.value = e.message
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  dialog.value.showModal()
  revealSelection()
})
onBeforeUnmount(() => dialog.value.close())
</script>

<template>
  <dialog ref="dialog" class="evidence-desk" aria-labelledby="desk-title" @cancel.prevent="close" @close="emit('close')">
    <header class="desk-head">
      <div>
        <h2 id="desk-title">评语复核 <span>{{ record.id }}</span></h2>
        <p>{{ [record.student, record.module, record.assignment].filter(Boolean).join(' · ') }}</p>
      </div>
      <button class="history-toggle" :aria-expanded="historyOpen" :disabled="saving" @click="toggleHistory">
        <History :size="20" aria-hidden="true" />{{ historyOpen ? '返回复核' : '复核历史' }}
      </button>
      <button class="desk-close" aria-label="关闭复核" autofocus :disabled="saving" @click="close"><X :size="24" /></button>
    </header>

    <section v-if="historyOpen" class="desk-history">
      <h3>本条评语的复核历史</h3>
      <p v-if="loadingHistory" role="status">正在读取复核记录…</p>
      <p v-else-if="historyError" role="alert">{{ historyError }} <button @click="loadHistory">重新加载</button></p>
      <p v-else-if="!history?.length">暂无复核记录。</p>
      <ol v-else>
        <li v-for="(entry, index) in history" :key="index">
          <div class="history-meta">
            <strong>{{ entry.model }} · {{ entry.item_id }}</strong>
            <span class="desk-status" :data-state="entry.status">{{ labels[entry.status] }}</span>
            <time :datetime="entry.created_at">{{ new Date(entry.created_at).toLocaleString('zh-CN', { hour12: false }) }}</time>
          </div>
          <strong>{{ entry.group }} / {{ entry.knowledge }}</strong>
          <p>{{ entry.behavior }}</p>
          <p v-if="entry.reason" class="desk-muted">复核理由：{{ entry.reason }}</p>
        </li>
      </ol>
    </section>

    <div v-show="!historyOpen" class="desk-body">
      <section class="desk-context">
        <h3><BookOpen :size="21" aria-hidden="true" />评语原文</h3>
        <div ref="source" class="desk-source" tabindex="0">{{ evidence.before }}<mark v-if="evidence.quote">{{ evidence.quote }}</mark>{{ evidence.after }}</div>
        <div class="desk-models" role="group" aria-label="模型及问题数">
          <button v-for="name in models" :key="name" :aria-pressed="name === active" :disabled="saving"
            @click="name !== active && select(name, record.models[name][0]?.id)">
            {{ name }} <span>{{ record.models[name].length }}</span>
          </button>
        </div>
        <div ref="list" class="desk-items" role="group" :aria-label="`${active} 识别的问题`">
          <button v-for="row in items" :key="row.id" :aria-pressed="selected === row.id" :disabled="saving" @click="select(active, row.id)">
            <span class="item-id">{{ row.id }}</span>
            <span><strong>{{ row.knowledge }}</strong><span class="item-object">{{ row.object }}</span></span>
            <span class="desk-status" :data-state="row.decision?.status">{{ labels[row.decision?.status] || '待复核' }}</span>
          </button>
          <p v-if="!items.length">{{ active }} 未识别出问题。</p>
        </div>
      </section>

      <section ref="panel" class="desk-panel">
        <template v-if="item">
          <h3>{{ active }} 原始判断 · {{ item.id }}</h3>
          <div class="desk-original">
            <strong>{{ item.group }} / {{ item.knowledge }}</strong>
            <p>{{ item.behavior }}</p>
            <p class="desk-quote">原文依据：{{ item.evidence || '未提供' }}</p>
            <p v-if="item.evidence && !evidence.quote" class="desk-warning">原文中没有完全匹配的连续片段，请对照核实。</p>
          </div>
          <form class="desk-editor" @submit.prevent="save('confirmed')" @input="error = message = ''">
            <h3><ClipboardCheck :size="21" aria-hidden="true" />教师复核
              <span class="desk-status" :data-state="item.decision?.status">{{ labels[item.decision?.status] || '待复核' }}</span>
            </h3>
            <p class="desk-muted">可直接修正下方内容。复核结果单独保存，不改写原始判断或参考答案。</p>
            <fieldset :disabled="saving">
              <label>问题类别<input v-model="draft.group" name="group" required /></label>
              <label>知识点<input v-model="draft.knowledge" name="knowledge" required /></label>
              <label>错误表现<textarea v-model="draft.behavior" name="behavior" rows="2" required /></label>
              <label>复核理由<textarea v-model="draft.reason" name="reason" rows="2" required placeholder="请说明判断依据" /></label>
            </fieldset>
            <div class="desk-actions">
              <p v-if="error" role="alert">{{ error }}</p>
              <p v-else-if="message || saving" role="status">{{ saving ? '正在保存…' : message }}</p>
              <button v-if="item.decision && item.decision.status !== 'pending'" type="button" :disabled="saving || loadingHistory" @click="save('pending')">
                <RotateCcw :size="18" aria-hidden="true" />重新复核
              </button>
              <button type="button" class="desk-exclude" :disabled="saving || loadingHistory" @click="save('excluded')"><Ban :size="18" aria-hidden="true" />排除</button>
              <button type="submit" class="desk-confirm" :disabled="saving || loadingHistory"><Check :size="20" aria-hidden="true" />确认并保存</button>
            </div>
          </form>
        </template>
        <p v-else class="desk-muted">请选择其他模型查看判断依据。</p>
      </section>
    </div>
  </dialog>
</template>

<style scoped>
.evidence-desk {
  --deep: #123b3a;
  --border: #d6e3df;
  --secondary: #506966;
  width: min(1180px, 95vw);
  height: min(880px, 92dvh);
  max-width: none;
  max-height: none;
  margin: auto;
  padding: 0;
  border: 0;
  border-radius: 18px;
  background: white;
  color: var(--deep);
  font-size: 16px;
  line-height: 1.55;
  overflow: hidden;
  overflow-wrap: anywhere;
  box-shadow: 0 24px 80px #082b2940;
}
.evidence-desk[open] { display: flex; flex-direction: column; }
.evidence-desk::backdrop { background: #08262499; }
.evidence-desk :is(h2, h3, p, ol) { margin: 0; font-size: inherit; color: inherit; line-height: inherit; }
.evidence-desk h2 { font-size: 23px; }
.evidence-desk h2 span { font-size: 16px; color: #bde2db; margin-left: 8px; }
.evidence-desk h3 { display: flex; align-items: center; gap: 9px; font-size: 19px; }
.evidence-desk button {
  display: inline-flex; align-items: center; justify-content: center; gap: 7px;
  min-height: 44px; padding: 8px 14px; border: 1px solid var(--border);
  border-radius: 9px; background: white; color: var(--deep); font: inherit; cursor: pointer;
}
.evidence-desk button:enabled:hover { background: #ecf6f3; border-color: #59978e; }
.evidence-desk button:disabled { opacity: .6; cursor: wait; }
.evidence-desk :focus-visible { outline: 3px solid #297eac; outline-offset: -3px; }
.desk-head { display: flex; align-items: center; gap: 12px; background: var(--deep); color: white; padding: 16px 24px; }
.desk-head p { color: #daebe8; }
.desk-head button { color: white; border-color: #ffffff55; background: transparent; flex-shrink: 0; }
.desk-head button:enabled:hover { background: #ffffff20; }
.desk-head button:focus-visible { outline-color: #ffd47a; }
.history-toggle { margin-left: auto; }
.desk-head .desk-close { width: 44px; padding: 0; border: none; }
.desk-body { display: grid; grid-template-columns: 45% 55%; min-height: 0; flex: 1; }
.desk-context, .desk-panel, .desk-history { min-width: 0; min-height: 0; padding: 22px 26px; overflow: auto; overscroll-behavior: contain; }
.desk-context { display: flex; flex-direction: column; background: #f5f9f8; border-right: 1px solid var(--border); }
.desk-source, .desk-items { position: relative; overflow: auto; }
.desk-source { flex: 0 1 auto; min-height: 86px; max-height: 38%; margin-top: 12px; padding: 14px 16px; background: white; border: 1px solid var(--border); border-radius: 10px; font-size: 18px; line-height: 1.9; white-space: pre-wrap; }
.desk-source mark { background: #ffe4a1; color: #482e06; box-shadow: 0 2px #dfac42; }
.desk-models { display: flex; flex-wrap: wrap; gap: 4px; margin: 20px 0 12px; }
.desk-models button { flex: 1; padding: 7px; gap: 5px; font-weight: 600; }
.desk-models span { font-variant-numeric: tabular-nums; }
.desk-models button[aria-pressed=true], .desk-actions .desk-confirm { background: var(--deep); color: white; border-color: var(--deep); }
.desk-models button[aria-pressed=true]:enabled:hover, .desk-actions .desk-confirm:enabled:hover { background: #235c58; }
.desk-items { min-height: 96px; }
.desk-items button { display: grid; grid-template-columns: auto 1fr auto; width: 100%; text-align: left; gap: 12px; padding: 12px; }
.desk-items button + button { margin-top: 8px; }
.desk-items [aria-pressed=true] { background: #e5f4ef; border-color: #24766c; box-shadow: inset 4px 0 #24766c; }
.item-id, .item-object, .evidence-desk .desk-muted, .desk-history time { color: var(--secondary); }
.item-object { display: block; }
.desk-status { font-size: 16px; font-weight: 500; border-radius: 6px; background: #fff3d8; color: #805414; padding: 2px 8px; }
.desk-status[data-state=confirmed] { background: #d7efe7; color: #145745; }
.desk-status[data-state=excluded] { background: #ebedef; color: #495961; }
.desk-original { margin: 12px 0 20px; background: #f3f7f6; padding: 14px 16px; border-radius: 10px; }
.desk-original p, .desk-editor .desk-muted { margin-top: 6px; }
.desk-original .desk-quote { border-top: 1px solid var(--border); margin-top: 10px; padding-top: 10px; color: #3b5d59; }
.desk-original .desk-warning { color: #85520a; }
.desk-editor fieldset { padding: 0; border: 0; margin: 16px 0 0; min-width: 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 14px; }
.desk-editor label { display: grid; gap: 5px; font-size: inherit; font-weight: 600; color: inherit; }
.desk-editor label:nth-child(n+3) { grid-column: 1 / -1; }
.desk-editor :is(input, textarea) { width: 100%; min-width: 0; height: auto; padding: 9px 11px; font: inherit; font-weight: 400; color: inherit; background: white; border: 1px solid #9fb7b1; border-radius: 8px; resize: vertical; }
.desk-editor textarea::placeholder { color: #637976; }
.desk-actions { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: 8px; margin-top: 18px; border-top: 1px solid var(--border); padding-top: 15px; }
.desk-actions .desk-exclude { color: #993c32; border-color: #dfbbb6; }
.desk-actions .desk-exclude:enabled:hover { background: #fff4f1; border-color: #bd7167; }
.desk-actions p { width: 100%; color: #17624e; }
.evidence-desk [role=alert] { color: #993c32; }
.desk-history ol { padding: 0; list-style: none; }
.desk-history li, .desk-history > p { padding: 18px 0; border-bottom: 1px solid var(--border); }
.history-meta { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-bottom: 8px; }
.history-meta time { margin-left: auto; }
@media (max-width: 900px) {
  .desk-body { display: block; overflow: auto; overscroll-behavior: contain; }
  .desk-context, .desk-panel { overflow: visible; padding: 18px; }
  .desk-source { max-height: 28dvh; }
  .desk-items { max-height: 210px; min-height: 0; }
}
@media (max-width: 600px) {
  .evidence-desk { width: 100%; height: 100dvh; border-radius: 0; }
  .desk-head { padding: 12px; gap: 4px; }
  .desk-head h2 { font-size: 19px; }
  .desk-head h2 span { margin: 0; }
  .desk-head .history-toggle { padding: 6px; }
  .history-toggle svg { display: none; }
  .desk-context, .desk-panel, .desk-history { padding: 14px; }
  .desk-models button { flex-direction: column; padding: 6px 3px; gap: 0; }
  .desk-editor fieldset { grid-template-columns: minmax(0, 1fr); }
  .desk-actions button { flex: 1 0 auto; }
}
</style>
