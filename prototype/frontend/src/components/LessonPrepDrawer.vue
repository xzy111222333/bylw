<script setup>
import InfoTip from './InfoTip.vue'
import { computed, ref, watch } from 'vue'
import { X, Download, Printer, FileSpreadsheet, Sparkles, CheckSquare, Square, Clock } from 'lucide-vue-next'
import { formatDateTime } from '../utils/format'

const props = defineProps({
  open: { type: Boolean, default: false },
  scopeLabel: { type: String, default: '全部教学班 · 全部模块' },
  weakPoints: { type: Array, default: () => [] },
  caliber: { type: String, default: 'predicted' },
  courseId: { type: String, default: '' },
  api: { type: Function, required: true },
})
const emit = defineEmits(['close', 'browse-cases'])

const title = ref('《大学计算机基础》作业共性错题讲评备课单')
const teacherNote = ref('课堂建议：先用 5 分钟集中演示高频易错操作，再展示 2–3 条脱敏典型案例，引导学生对照自查。')
const selectedKps = ref([])
const bookmarks = ref([])
const selectedCases = ref([])
const loading = ref(false)
const saving = ref(false)
const savedId = ref('')
const snapshots = ref([])
const snapshotError = ref('')
const standard = ref(null)
const versionLabel = computed(() => standard.value ? 'v' + standard.value.version + ' · ' + standard.value.status : '')
const percent = value => value == null ? '—' : value + '%'
const caliberLabel = computed(() => props.caliber === 'verified_only' ? '仅已核验' : '采用结果（含预测）')
const scopeNote = '按模块内已分析且身份稳定的学生去重，事项按次计。'

watch(() => props.open, async val => {
  if (!val) return
  savedId.value = ''
  snapshotError.value = ''
  selectedKps.value = props.weakPoints.slice(0, 5).map(w => w.knowledge_id)
  standard.value = null
  bookmarks.value = []
  selectedCases.value = []
  loading.value = true
  try {
    const history = await props.api('/workspace/lesson-preps')
    standard.value = { version: history.taxonomy_version, status: history.taxonomy_status, fingerprint: history.taxonomy_fingerprint }
    snapshots.value = history.items || []
  } catch (e) {
    snapshotError.value = e.message
    snapshots.value = []
  }
  try {
    const res = await props.api('/workspace/bookmarks')
    bookmarks.value = res.items || []

  } catch {
    bookmarks.value = []
  } finally {
    loading.value = false
  }
})

function toggleKp(name) {
  selectedKps.value = selectedKps.value.includes(name)
    ? selectedKps.value.filter(x => x !== name)
    : [...selectedKps.value, name]
}
function toggleCase(id) {
  selectedCases.value = selectedCases.value.includes(id)
    ? selectedCases.value.filter(x => x !== id)
    : [...selectedCases.value, id]
}

const chosenWeak = computed(() => props.weakPoints.filter(w => selectedKps.value.includes(w.knowledge_id)))
const chosenCases = computed(() => bookmarks.value.filter(b => selectedCases.value.includes(b.record_id)))

const markdownText = computed(() => {
  const lines = [
    `# ${title.value}`,
    '',
    `- **诊断范围**：${props.scopeLabel}`,
    `- **统计口径**：${caliberLabel.value}`,
    '- **分类标准**：' + versionLabel.value,
    '- ' + scopeNote,
    `- **生成时间**：${new Date().toLocaleString('zh-CN')}`,
    `- **备课说明**：${teacherNote.value}`,
    '',
    '## 一、下节课重点补讲知识点',
    '',
    '| 序号 | 模块 | 薄弱知识点 | 涉及人数 / 模块人数 | 已分析学生涉及比例 | 问题事项数 | 建议演示重点 |',
    '| --- | --- | --- | ---: | ---: | ---: | --- |',
  ]
  chosenWeak.value.forEach((w, idx) => {
    lines.push(`| ${idx + 1} | ${w.module} | ${w.knowledge} | ${w.students} / ${w.total_students} | ${percent(w.rate)} | ${w.items} | 重点演示「${w.knowledge}」规范操作与核对方法 |`)
  })
  if (!chosenWeak.value.length) {
    lines.push('| - | - | 暂未勾选知识点 | - | - | - | - |')
  }
  lines.push('', '## 二、另选收藏案例（可能含未核验评语）', '')
  if (chosenCases.value.length) {
    chosenCases.value.forEach((c, idx) => {
      lines.push(`### 案例 ${idx + 1}：${c.record_id}（${c.module} · ${c.assignment} · 匿名学生 ${c.student}）`)
      if (c.knowledges?.length) lines.push(`- **涉及知识点**：${c.knowledges.join('、')}`)
      if (c.deduction) lines.push(`- **扣分线索**：${c.deduction}`)
      lines.push(`> ${c.text.replace(/\n/g, '\n> ')}`, '')
    })
  } else {
    lines.push('未选案例', '')
  }
  return lines.join('\n')
})

function downloadFile(content, filename, mime) {
  const blob = new Blob(['\uFEFF' + content], { type: mime })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

function exportMarkdown() {
  downloadFile(markdownText.value, '下节课讲评备课单.md', 'text/markdown;charset=utf-8')
}

function exportCsv() {
  const header = ['分类标准', '口径', '模块', '知识点编号', '薄弱知识点', '涉及人数', '模块有效人数', '涉及比例(%)', '问题事项数']
  const rows = chosenWeak.value.map(w => [versionLabel.value, caliberLabel.value, w.module, w.knowledge_id, w.knowledge, w.students, w.total_students, w.rate ?? '', w.items])
  const csv = [header, ...rows].map(r => r.map(v => `"${String(v).replace(/"/g, '""')}"`).join(',')).join('\n')
  downloadFile(csv, '薄弱知识点讲评清单.csv', 'text/csv;charset=utf-8')
}

async function saveSnapshot() {
  saving.value = true
  savedId.value = ''
  try {
    const res = await props.api('/workspace/lesson-preps', {
      method: 'POST',
      body: JSON.stringify({
        course_id: props.courseId,
        scope_label: props.scopeLabel,
        caliber_label: caliberLabel.value,
        verified_coverage_text: scopeNote,
        title: title.value,
        teacher_note: teacherNote.value,
        snapshot: {
          taxonomy_version: standard.value.version,
          taxonomy_fingerprint: standard.value.fingerprint,
          caliber: props.caliber,
          denominator_note: scopeNote,
          weak_points: chosenWeak.value,
          cases: chosenCases.value,
          generated_at: new Date().toISOString(),
        },
        contains_unverified: props.caliber !== 'verified_only' || chosenCases.value.length > 0,
      }),
    })
    savedId.value = res.id || ''
    const history = await props.api('/workspace/lesson-preps')
    snapshots.value = history.items || []
  } catch {
    savedId.value = '保存失败'
  } finally {
    saving.value = false
  }
}

function printSheet() {
  const win = window.open('', '_blank', 'width=900,height=720')
  if (!win) return
  const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  const rowsHtml = chosenWeak.value.map((w, i) =>
    `<tr><td>${i + 1}</td><td>${esc(w.module)}</td><td><b>${esc(w.knowledge)}</b></td><td>${w.students} / ${w.total_students}</td><td>${percent(w.rate)}</td><td>${w.items}</td></tr>`
  ).join('')
  const casesHtml = chosenCases.value.map((c, i) =>
    `<div style="border:1px solid #dbe4f0;border-radius:8px;padding:10px 12px;margin-bottom:10px;"><b>案例 ${i + 1} · ${esc(c.record_id)}（${esc(c.assignment)}）</b><pre style="white-space:pre-wrap;font-family:inherit;margin:6px 0 0;color:#334155;">${esc(c.text)}</pre></div>`
  ).join('')
  win.document.write(`<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>${esc(title.value)}</title><style>body{font-family:"Microsoft YaHei UI",sans-serif;padding:28px;color:#0f172a;line-height:1.6}table{width:100%;border-collapse:collapse;margin:12px 0 20px}th,td{border:1px solid #cbd5e1;padding:8px 10px;text-align:left}th{background:#f1f5f9}</style></head><body><h2>${esc(title.value)}</h2><p style="color:#475569">${esc(versionLabel.value)} ｜ 范围：${esc(props.scopeLabel)} ｜ ${scopeNote} ｜ ${esc(caliberLabel.value)} ｜ ${esc(teacherNote.value)}</p><h3>一、重点补讲知识点</h3><table><thead><tr><th>#</th><th>模块</th><th>知识点</th><th>涉及人数 / 模块人数</th><th>涉及比例</th><th>事项数</th></tr></thead><tbody>${rowsHtml}</tbody></table><h3>二、另选收藏案例（可能含未核验评语）</h3>${casesHtml || '<p>暂未勾选典型案例。</p>'}</body></html>`)
  win.document.close()
  win.focus()
  win.print()
}
</script>

<template>
  <div v-if="open" class="drawer-backdrop" @click.self="emit('close')">
    <aside class="drawer-panel" role="dialog" aria-label="生成下节课讲评备课单">
      <div class="drawer-head">
        <div class="prep-head">
          <span class="prep-icon"><Sparkles :size="18" /></span>
          <div>
            <h2>生成下节课讲评备课单</h2>
            <div class="card-sub">当前范围：{{ scopeLabel }}</div>
            <div class="card-sub">{{ caliberLabel }} · {{ versionLabel }}</div>
          </div>
        </div>
        <button class="btn btn-icon" @click="emit('close')" aria-label="关闭"><X :size="16" /></button>
      </div>
      <div class="drawer-body">
        <div class="field-row">
          <label class="field-label">讲评单标题</label>
          <input v-model="title" class="input" style="width:100%" />
        </div>
        <div class="field-row">
          <label class="field-label">课堂讲评提示</label>
          <textarea v-model="teacherNote" class="textarea" rows="2" style="width:100%"></textarea>
        </div>

        <div class="prep-sec">
          <div class="prep-sec-head">
            <strong>1. 补讲知识点（已选 {{ selectedKps.length }} 项）</strong>
          </div>
          <div class="check-list">
            <button v-for="w in weakPoints" :key="w.knowledge_id" type="button"
              class="check-item" :class="{ active: selectedKps.includes(w.knowledge_id) }"
              @click="toggleKp(w.knowledge_id)">
              <component :is="selectedKps.includes(w.knowledge_id) ? CheckSquare : Square" :size="15" />
              <span class="ci-name">{{ w.module }} · {{ w.knowledge }}</span>
              <span class="pill pill-blue num">{{ w.students }}/{{ w.total_students }}人 · {{ w.items }}项</span>
            </button>
            <div v-if="!weakPoints.length" class="card-sub">暂无薄弱知识点</div>
          </div>
        </div>

        <div class="prep-sec">
          <div class="prep-sec-head">
            <strong>2. 收藏案例（{{ bookmarks.length }}）</strong>
            <InfoTip label="收藏案例范围">收藏案例单独选取，可能包含未核验评语。</InfoTip>
          </div>
          <div v-if="loading" class="card-sub">读取收藏案例中…</div>
          <div v-else-if="!bookmarks.length" class="empty-box">
            暂无收藏案例<button type="button"  class="link-btn" @click="emit('browse-cases')">去核验台选案例</button>
          </div>
          <div v-else class="case-list">
            <button v-for="b in bookmarks" :key="b.record_id" type="button"
              class="case-item" :class="{ active: selectedCases.includes(b.record_id) }"
              @click="toggleCase(b.record_id)">
              <component :is="selectedCases.includes(b.record_id) ? CheckSquare : Square" :size="15" style="flex:none;margin-top:2px" />
              <div class="case-body">
                <div class="case-top"><b>{{ b.record_id }}</b> · {{ b.assignment }} · {{ b.student }}</div>
                <div class="case-txt">{{ b.text.slice(0, 100) }}{{ b.text.length > 100 ? '…' : '' }}</div>
              </div>
            </button>
          </div>
        </div>

        <div class="prep-sec">
          <div class="prep-sec-head"><strong>3. 讲评单预览（Markdown）</strong></div>
          <pre class="md-preview">{{ markdownText }}</pre>
        </div>
        <div class="prep-sec">
          <div class="prep-sec-head"><strong>4. 已保存讲评快照（{{ snapshots.length }} 份）</strong></div>
          <p v-if="snapshotError" class="alert-box alert-error">{{ snapshotError }}</p>
          <p v-else-if="!snapshots.length" class="card-sub">暂无快照</p>
          <div v-else class="snap-list">
            <details v-for="snapshot in snapshots" :key="snapshot.id" class="snap-card">
              <summary class="snap-sum">
                <div class="snap-title-row">
                  <b>{{ snapshot.title }}</b>
                  <span class="pill" :class="snapshot.contains_unverified ? 'pill-amber' : 'pill-green'">
                    {{ snapshot.caliber_label || (snapshot.contains_unverified ? '含预测口径' : '仅人工核验') }}
                  </span>
                </div>
                <div class="snap-meta num">
                  <span><Clock :size="11" /> {{ formatDateTime(snapshot.created_at) }}</span>
                  <span>{{ snapshot.scope_label }}</span>
                  <span>{{ snapshot.snapshot?.taxonomy_version ? 'v' + snapshot.snapshot.taxonomy_version : '版本未记录' }}</span>
                  <span>{{ (snapshot.snapshot?.weak_points || []).length }} 个知识点 · {{ (snapshot.snapshot?.cases || []).length }} 条案例</span>
                </div>
              </summary>
              <div class="snap-detail">
                <p v-if="snapshot.teacher_note" class="snap-note">{{ snapshot.teacher_note }}</p>
                <div v-if="(snapshot.snapshot?.weak_points || []).length" class="snap-kps">
                  <span
                    v-for="point in snapshot.snapshot.weak_points"
                    :key="`${point.module}-${point.knowledge}`"
                    class="pill pill-blue num"
                  >{{ point.module }} · {{ point.knowledge }}（{{ point.students }}人 / {{ percent(point.rate) }}）</span>
                </div>
                <div v-if="(snapshot.snapshot?.cases || []).length" class="snap-quotes">
                  <blockquote v-for="record in snapshot.snapshot.cases" :key="record.record_id" class="snap-quote">
                    <b>{{ record.record_id }}</b>：{{ record.text }}
                  </blockquote>
                </div>
              </div>
            </details>
          </div>
        </div>
      </div>
      <div class="drawer-foot">
        <span v-if="savedId && savedId !== '保存失败'" class="card-sub">已保存快照 {{ savedId }}</span>
        <span v-else-if="savedId === '保存失败'" class="card-sub" style="color:var(--red)">保存失败，请重试</span>
        <button class="btn btn-soft" :disabled="saving || !standard" @click="saveSnapshot">{{ saving ? '保存中…' : '保存快照' }}</button>
        <button class="btn" :disabled="!standard || !chosenWeak.length" @click="exportCsv"><FileSpreadsheet :size="15" /> 导出清单 CSV</button>
        <button class="btn" :disabled="!standard" @click="printSheet"><Printer :size="15" /> 打印 / 存 PDF</button>
        <button class="btn btn-primary" :disabled="!standard" @click="exportMarkdown"><Download :size="15" /> 导出 Markdown 备课单</button>
      </div>
    </aside>
  </div>
</template>

<style scoped>
.prep-head { display: flex; align-items: center; gap: 10px; }
.prep-icon { width: 36px; height: 36px; border-radius: 9px; background: var(--primary-soft); color: var(--primary); display: grid; place-items: center; }
.field-row { margin-bottom: 12px; }
.field-label { display: block; font-size: 12.5px; font-weight: 600; color: var(--ink-2); margin-bottom: 5px; }
.prep-sec { margin-top: 14px; }
.prep-sec-head { font-size: 13px; margin-bottom: 8px; color: var(--ink); }
.check-list { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; }
.check-item {
  display: flex; align-items: center; gap: 7px; padding: 7px 10px; border-radius: 7px;
  border: 1px solid var(--border); background: #fff; text-align: left; font-size: 12.5px;
}
.check-item.active { border-color: #93c5fd; background: var(--primary-soft); color: var(--primary); }
.ci-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 500; }
.case-list { display: flex; flex-direction: column; gap: 7px; }
.case-item {
  display: flex; align-items: flex-start; gap: 8px; padding: 8px 10px; border-radius: 7px;
  border: 1px solid var(--border); background: #fff; text-align: left;
}
.case-item.active { border-color: #93c5fd; background: var(--primary-soft); }
.case-body { min-width: 0; }
.case-top { font-size: 12px; color: var(--ink); margin-bottom: 2px; }
.case-txt { font-size: 12px; color: var(--muted); }
.md-preview {
  background: #f8fafd; border: 1px solid var(--border); border-radius: 8px;
  padding: 12px; font-size: 12px; line-height: 1.6; white-space: pre-wrap;
  max-height: 220px; overflow: auto; margin: 0; color: var(--ink-2);
}
.snap-list { display: flex; flex-direction: column; gap: 8px; }
.snap-card {
  border: 1px solid var(--border); border-radius: 8px; background: #fff;
  padding: 10px 12px; transition: border-color 0.15s;
}
.snap-card[open] { border-color: #93c5fd; background: #fbfdff; }
.snap-sum { list-style: none; cursor: pointer; display: flex; flex-direction: column; gap: 5px; }
.snap-sum::-webkit-details-marker { display: none; }
.snap-title-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; font-size: 13px; color: var(--ink); }
.snap-meta { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 11.5px; color: var(--muted); }
.snap-meta span { display: inline-flex; align-items: center; gap: 4px; }
.snap-detail { margin-top: 9px; padding-top: 9px; border-top: 1px dashed var(--border); display: flex; flex-direction: column; gap: 8px; }
.snap-note { margin: 0; font-size: 12px; color: var(--ink-2); line-height: 1.5; }
.snap-kps { display: flex; flex-wrap: wrap; gap: 5px; }
.snap-quotes { display: flex; flex-direction: column; gap: 6px; }
.snap-quote { margin: 0; padding: 7px 10px; border-left: 3px solid #93c5fd; background: var(--surface-subtle); border-radius: 0 6px 6px 0; font-size: 12px; color: var(--ink-2); line-height: 1.55; }
@media (max-width: 600px) { .check-list { grid-template-columns: 1fr; } }
</style>
