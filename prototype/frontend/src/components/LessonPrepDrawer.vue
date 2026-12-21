<script setup>
import { computed, ref, watch } from 'vue'
import { X, Download, Printer, FileSpreadsheet, Sparkles, CheckSquare, Square } from 'lucide-vue-next'

const props = defineProps({
  open: { type: Boolean, default: false },
  scopeLabel: { type: String, default: '全部教学班 · 全部模块' },
  weakPoints: { type: Array, default: () => [] },
  api: { type: Function, required: true },
})
const emit = defineEmits(['close'])

const title = ref('《大学计算机基础》作业共性错题讲评备课单')
const teacherNote = ref('课堂建议：先用 5 分钟集中演示高频易错操作，再展示 2–3 条脱敏典型案例，引导学生对照自查。')
const selectedKps = ref([])
const bookmarks = ref([])
const selectedCases = ref([])
const loading = ref(false)

watch(() => props.open, async val => {
  if (!val) return
  selectedKps.value = props.weakPoints.slice(0, 5).map(w => w.knowledge)
  loading.value = true
  try {
    const res = await props.api('/workspace/bookmarks')
    bookmarks.value = res.items || []
    selectedCases.value = bookmarks.value.slice(0, 5).map(b => b.record_id)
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

const chosenWeak = computed(() => props.weakPoints.filter(w => selectedKps.value.includes(w.knowledge)))
const chosenCases = computed(() => bookmarks.value.filter(b => selectedCases.value.includes(b.record_id)))

const markdownText = computed(() => {
  const lines = [
    `# ${title.value}`,
    '',
    `- **诊断范围**：${props.scopeLabel}`,
    `- **生成时间**：${new Date().toLocaleString('zh-CN')}`,
    `- **备课说明**：${teacherNote.value}`,
    '',
    '## 一、下节课重点补讲知识点',
    '',
    '| 序号 | 模块 | 薄弱知识点 | 出错学生数 | 班级出错率 | 问题事项数 | 建议演示重点 |',
    '| --- | --- | --- | ---: | ---: | ---: | --- |',
  ]
  chosenWeak.value.forEach((w, idx) => {
    lines.push(`| ${idx + 1} | ${w.module} | ${w.knowledge} | ${w.students} 人 | ${w.rate}% | ${w.items} | 重点演示「${w.knowledge}」规范操作与核对方法 |`)
  })
  if (!chosenWeak.value.length) {
    lines.push('| - | - | 暂未勾选知识点 | - | - | - | - |')
  }
  lines.push('', '## 二、脱敏典型错误评语案例（供投屏讲评）', '')
  if (chosenCases.value.length) {
    chosenCases.value.forEach((c, idx) => {
      lines.push(`### 案例 ${idx + 1}：${c.record_id}（${c.module} · ${c.assignment} · 匿名学生 ${c.student}）`)
      if (c.knowledges?.length) lines.push(`- **涉及知识点**：${c.knowledges.join('、')}`)
      if (c.deduction) lines.push(`- **扣分线索**：${c.deduction}`)
      lines.push(`> ${c.text.replace(/\n/g, '\n> ')}`, '')
    })
  } else {
    lines.push('（尚未勾选收藏案例，可在「教学诊断看板」或「抽取核验台」点击星标收藏典型评语。）', '')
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
  const header = ['序号', '模块', '薄弱知识点', '出错学生数', '出错率(%)', '问题事项数']
  const rows = chosenWeak.value.map((w, i) => [i + 1, w.module, w.knowledge, w.students, w.rate, w.items])
  const csv = [header, ...rows].map(r => r.map(v => `"${String(v).replace(/"/g, '""')}"`).join(',')).join('\n')
  downloadFile(csv, '薄弱知识点讲评清单.csv', 'text/csv;charset=utf-8')
}

function printSheet() {
  const win = window.open('', '_blank', 'width=900,height=720')
  if (!win) return
  const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  const rowsHtml = chosenWeak.value.map((w, i) =>
    `<tr><td>${i + 1}</td><td>${esc(w.module)}</td><td><b>${esc(w.knowledge)}</b></td><td>${w.students} 人</td><td>${w.rate}%</td></tr>`
  ).join('')
  const casesHtml = chosenCases.value.map((c, i) =>
    `<div style="border:1px solid #dbe4f0;border-radius:8px;padding:10px 12px;margin-bottom:10px;"><b>案例 ${i + 1} · ${esc(c.record_id)}（${esc(c.assignment)}）</b><pre style="white-space:pre-wrap;font-family:inherit;margin:6px 0 0;color:#334155;">${esc(c.text)}</pre></div>`
  ).join('')
  win.document.write(`<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>${esc(title.value)}</title><style>body{font-family:"Microsoft YaHei UI",sans-serif;padding:28px;color:#0f172a;line-height:1.6}table{width:100%;border-collapse:collapse;margin:12px 0 20px}th,td{border:1px solid #cbd5e1;padding:8px 10px;text-align:left}th{background:#f1f5f9}</style></head><body><h2>${esc(title.value)}</h2><p style="color:#475569">范围：${esc(props.scopeLabel)} ｜ ${esc(teacherNote.value)}</p><h3>一、重点补讲知识点</h3><table><thead><tr><th>#</th><th>模块</th><th>知识点</th><th>出错学生数</th><th>出错率</th></tr></thead><tbody>${rowsHtml}</tbody></table><h3>二、脱敏典型评语案例</h3>${casesHtml || '<p>暂未勾选典型案例。</p>'}</body></html>`)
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
          <label class="field-label">课堂讲评提示（可编辑）</label>
          <textarea v-model="teacherNote" class="textarea" rows="2" style="width:100%"></textarea>
        </div>

        <div class="prep-sec">
          <div class="prep-sec-head">
            <strong>1. 勾选需重点补讲的薄弱知识点（已选 {{ selectedKps.length }} 项）</strong>
          </div>
          <div class="check-list">
            <button v-for="w in weakPoints.slice(0, 10)" :key="w.knowledge" type="button"
              class="check-item" :class="{ active: selectedKps.includes(w.knowledge) }"
              @click="toggleKp(w.knowledge)">
              <component :is="selectedKps.includes(w.knowledge) ? CheckSquare : Square" :size="15" />
              <span class="ci-name">{{ w.knowledge }}</span>
              <span class="pill pill-blue num">{{ w.students }}人 · {{ w.rate }}%</span>
            </button>
            <div v-if="!weakPoints.length" class="card-sub">当前筛选范围内暂无薄弱知识点数据</div>
          </div>
        </div>

        <div class="prep-sec">
          <div class="prep-sec-head">
            <strong>2. 勾选已收藏的脱敏典型案例（共 {{ bookmarks.length }} 条收藏）</strong>
          </div>
          <div v-if="loading" class="card-sub">读取收藏案例中…</div>
          <div v-else-if="!bookmarks.length" class="alert-box alert-info" style="margin-bottom:0">
            尚未收藏案例：在「教学诊断看板」或「抽取核验台」点击任意评语的星标即可加入这里。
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
      </div>
      <div class="drawer-foot">
        <button class="btn" @click="exportCsv"><FileSpreadsheet :size="15" /> 导出清单 CSV</button>
        <button class="btn" @click="printSheet"><Printer :size="15" /> 打印 / 存 PDF</button>
        <button class="btn btn-primary" @click="exportMarkdown"><Download :size="15" /> 导出 Markdown 备课单</button>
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
@media (max-width: 600px) { .check-list { grid-template-columns: 1fr; } }
</style>
