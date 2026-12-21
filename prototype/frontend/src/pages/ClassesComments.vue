<script setup>
import InfoTip from '../components/InfoTip.vue'
import { computed, onMounted, ref, watch } from 'vue'
import {
  FolderOpen, FolderPlus, FilePlus2, Upload, Download, Search, Trash2,
  CheckCircle2, Clock, ShieldCheck, Plus, X, ExternalLink, UserCheck,
  FileSpreadsheet, Save, RefreshCw, Edit3, Calendar, ChevronRight, Users
} from 'lucide-vue-next'
import {
  analysisStatusMeta,
  formatDateTime,
  formatDeductionTag,
  getClassSchedule,
  saveClassSchedule,
} from '../utils/format'

const props = defineProps({
  api: { type: Function, required: true },
  courses: { type: Array, default: () => [] },
  activeCourse: { type: Object, default: null },
  openImportTrigger: { type: Number, default: 0 },
})
const emit = defineEmits(['open-student', 'open-review', 'data-changed'])

const classes = ref([])
const selectedClass = ref('')
const selectedAssignment = ref('')
const moduleFilter = ref('')
const statusFilter = ref('')
const reviewFilter = ref('')
const searchQuery = ref('')
const page = ref(1)
const pageSize = 20

const tableLoading = ref(false)
const comments = ref([])
const total = ref(0)
const totalPages = ref(1)
const error = ref('')
const notice = ref('')

const classTab = ref('assignments') // 'assignments' | 'students' | 'settings'
const assignmentTab = ref('comments') // 'comments' | 'analysis' | 'overview'

// Roster management
const roster = ref([])
const rosterText = ref('')
const singleStudent = ref({ student_id: '', anon_code: '', display_alias: '', name: '' })
const rosterLoading = ref(false)
const rosterBusy = ref(false)

// Class settings
const classSettings = ref({
  name: '',
  semester: '',
  note: '',
  course_id: '',
  schedule_time: '',
  archived: false,
})
const settingsBusy = ref(false)

// Assignment batch analysis & metadata
const jobs = ref([])
const jobsLoading = ref(false)
const analysisMethod = ref('keyword-rules')
const analysisScope = ref('unanalyzed')
const analysisConsented = ref(false)
const analysisBusy = ref(false)
const assignMetaForm = ref({ due_date: '', shared_task_key: '' })
const assignMetaBusy = ref(false)

const selectedClassRecord = computed(() => classes.value.find(c => c.id === selectedClass.value) || null)
const selectedAssignmentRecord = computed(() => selectedClassRecord.value?.assignments?.find(a => a.name === selectedAssignment.value) || null)
const assignmentId = computed(() => selectedAssignmentRecord.value?.id || '')

// Create class / assignment inline state
const showNewClass = ref(false)
const newClassForm = ref({ name: '', semester: props.activeCourse?.semester || '2026秋季学期', schedule_time: '', note: '' })
const showNewAssign = ref(false)
const newAssignForm = ref({ class_id: 'CLS-THU', name: '', module: 'Word' })

// Manual single comment modal
const showManualDrawer = ref(false)
const manualForm = ref({
  class_id: 'CLS-THU',
  assignment: '',
  module: 'Word',
  student_id: '',
  raw_name: '',
  raw_sid: '',
  score: '',
  comment: '',
})
const manualBusy = ref(false)

// Edit single custom comment drawer
const editingComment = ref(null)
const editCommentForm = ref({ comment: '', reason: '教师修订评语表述' })
const editCommentBusy = ref(false)

// 3-Step Excel/CSV Import & Live Anonymization Wizard Drawer
const showImport = ref(false)
const importStep = ref(1)
const importFile = ref(null)
const importClassId = ref('CLS-THU')
const importModule = ref('Word')
const importAssignment = ref('')
const importSheet = ref('')
const importAutoExtract = ref(true)
const importBusy = ref(false)
const importError = ref('')
const previewData = ref(null)
const mapping = ref({
  student_id_col: '',
  name_col: '',
  comment_col: '',
  score_col: '',
  deduction_col: '',
})
const importResult = ref(null)

async function loadClasses() {
  try {
    const res = await props.api('/workspace/classes')
    classes.value = res.classes || []
    if (classes.value.length && !classes.value.some(c => c.id === importClassId.value)) {
      importClassId.value = classes.value[0].id
      manualForm.value.class_id = classes.value[0].id
      newAssignForm.value.class_id = classes.value[0].id
    }
    if (selectedClass.value) syncClassSettings()
    if (selectedAssignment.value) syncAssignMeta()
  } catch (e) {
    error.value = e.message || '加载班级目录失败'
  }
}

async function loadComments() {
  tableLoading.value = true
  error.value = ''
  try {
    const qs = new URLSearchParams()
    if (selectedClass.value) qs.set('class_id', selectedClass.value)
    if (selectedAssignment.value) qs.set('assignment', selectedAssignment.value)
    if (moduleFilter.value) qs.set('module', moduleFilter.value)
    if (statusFilter.value) qs.set('status', statusFilter.value)
    if (reviewFilter.value) qs.set('review_state', reviewFilter.value)
    if (searchQuery.value.trim()) qs.set('q', searchQuery.value.trim())
    qs.set('page', String(page.value))
    qs.set('page_size', String(pageSize))
    const res = await props.api(`/workspace/comments?${qs.toString()}`)
    comments.value = res.items || []
    total.value = res.total || 0
    totalPages.value = Math.max(1, res.pages || 1)
  } catch (e) {
    error.value = e.message || '加载评语列表失败'
  } finally {
    tableLoading.value = false
  }
}

async function loadRoster() {
  if (!selectedClass.value) return
  rosterLoading.value = true
  try {
    const res = await props.api(`/workspace/classes/${encodeURIComponent(selectedClass.value)}/roster`)
    roster.value = res.items || []
  } catch (e) {
    error.value = e.message || '加载学生名单失败'
  } finally {
    rosterLoading.value = false
  }
}

function parseRosterInput(rawText) {
  const text = String(rawText || '').trim()
  if (!text) return []
  if (text.startsWith('[')) {
    try {
      const parsed = JSON.parse(text)
      return Array.isArray(parsed) ? parsed : []
    } catch {
      // fallback to delimited rows
    }
  }
  const lines = text.split(/\r?\n/).map(l => l.trim()).filter(Boolean)
  const out = []
  for (let i = 0; i < lines.length; i += 1) {
    const cols = lines[i].split(/[,，\t;；]/).map(v => v.trim())
    if (i === 0 && /学号|student|编号/i.test(cols[0] || '')) continue
    const [student_id, anon_code, name, display_alias] = cols
    if (!student_id && !anon_code) continue
    out.push({
      student_id: student_id || '',
      anon_code: anon_code || '',
      name: name || '',
      display_alias: display_alias || anon_code || student_id,
    })
  }
  return out
}

async function addSingleStudent() {
  const s = singleStudent.value
  if (!selectedClass.value) return
  if (!s.student_id.trim() && !s.anon_code.trim()) {
    error.value = '请至少填写学号或匿名编号'
    return
  }
  rosterBusy.value = true
  error.value = ''
  try {
    await props.api(`/workspace/classes/${encodeURIComponent(selectedClass.value)}/roster`, {
      method: 'POST',
      body: JSON.stringify({
        students: [{
          student_id: s.student_id.trim(),
          anon_code: s.anon_code.trim(),
          display_alias: s.display_alias.trim() || s.anon_code.trim() || s.student_id.trim(),
          name: s.name.trim(),
        }],
      }),
    })
    singleStudent.value = { student_id: '', anon_code: '', display_alias: '', name: '' }
    notice.value = '已登记 1 名学生至当前教学班。'
    await Promise.all([loadRoster(), loadClasses()])
  } catch (e) {
    error.value = e.message || '新增学生失败'
  } finally {
    rosterBusy.value = false
  }
}

async function saveRosterBatch() {
  const students = parseRosterInput(rosterText.value)
  if (!selectedClass.value || !students.length) {
    error.value = '请粘贴至少一行有效学生名单（格式：学号,匿名编号,姓名）'
    return
  }
  rosterBusy.value = true
  error.value = ''
  try {
    const res = await props.api(`/workspace/classes/${encodeURIComponent(selectedClass.value)}/roster`, {
      method: 'POST',
      body: JSON.stringify({ students }),
    })
    rosterText.value = ''
    notice.value = `已批量导入 ${res.imported ?? students.length} 名学生（学号已脱敏哈希，不按姓名合并）。`
    await Promise.all([loadRoster(), loadClasses()])
  } catch (e) {
    error.value = e.message || '保存学生名单失败'
  } finally {
    rosterBusy.value = false
  }
}

async function onRosterCsvUpload(e) {
  const file = e.target.files?.[0]
  if (!file) return
  try {
    rosterText.value = await file.text()
    notice.value = `已读取「${file.name}」`
  } catch {
    error.value = '读取名单文件失败，请确认文件为 UTF-8 编码的 CSV / TXT。'
  } finally {
    e.target.value = ''
  }
}

function syncClassSettings() {
  const c = selectedClassRecord.value || {}
  classSettings.value = {
    name: c.name || '',
    semester: c.semester || '',
    note: c.note || '',
    course_id: c.course_id || props.activeCourse?.id || '',
    schedule_time: getClassSchedule(c),
    archived: Boolean(c.archived),
  }
}

function syncAssignMeta() {
  const a = selectedAssignmentRecord.value || {}
  assignMetaForm.value = {
    due_date: a.due_date || '',
    shared_task_key: a.shared_task_key || '',
  }
}

async function saveClassSettings() {
  if (!selectedClass.value) return
  settingsBusy.value = true
  error.value = ''
  try {
    await props.api(`/workspace/classes/${encodeURIComponent(selectedClass.value)}`, {
      method: 'PUT',
      body: JSON.stringify(classSettings.value),
    })
    saveClassSchedule(selectedClass.value, classSettings.value.schedule_time)
    notice.value = '班级设置与上课时间已保存。'
    await loadClasses()
  } catch (e) {
    error.value = e.message || '保存班级设置失败'
  } finally {
    settingsBusy.value = false
  }
}

async function saveAssignmentMeta() {
  if (!assignmentId.value) return
  assignMetaBusy.value = true
  error.value = ''
  try {
    await props.api(`/workspace/assignments/${encodeURIComponent(assignmentId.value)}`, {
      method: 'PUT',
      body: JSON.stringify(assignMetaForm.value),
    })
    notice.value = '作业批次属性已更新。'
    await loadClasses()
  } catch (e) {
    error.value = e.message || '保存作业属性失败'
  } finally {
    assignMetaBusy.value = false
  }
}

async function loadJobs() {
  jobsLoading.value = true
  try {
    const res = await props.api(`/workspace/analysis/jobs${assignmentId.value ? `?assignment_id=${encodeURIComponent(assignmentId.value)}` : ''}`)
    jobs.value = res.items || []
  } catch (e) {
    error.value = e.message || '加载分析任务失败'
  } finally {
    jobsLoading.value = false
  }
}

function methodLabel(method) {
  return {
    'keyword-rules': '关键词规则（本地）',
    'tfidf-linear-svc': 'TF-IDF + Linear SVC（本地）',
    'tfidf-logistic-regression': 'TF-IDF + 逻辑回归（本地）',
    'llm-direct': '大模型直连（远程 API）',
    'llm-module': '课程知识约束大模型（远程 API）',
  }[method] || method
}
function methodCost(method) {
  return method?.startsWith('llm-') ? '远程调用，按量计费' : '本地运行，零调用费'
}
function jobStatusLabel(status) {
  return { queued: '排队中', running: '运行中', completed: '已完成', failed: '失败' }[status] || status
}

async function startAnalysis() {
  if (!assignmentId.value || (analysisMethod.value.startsWith('llm-') && !analysisConsented.value)) return
  analysisBusy.value = true
  error.value = ''
  try {
    await props.api(`/workspace/assignments/${encodeURIComponent(assignmentId.value)}/analysis`, {
      method: 'POST',
      body: JSON.stringify({
        method: analysisMethod.value,
        taxonomy_version: 'current',
        scope: analysisScope.value,
        consented: analysisConsented.value,
      }),
    })
    notice.value = '批量分析任务已提交执行。'
    await Promise.all([loadJobs(), loadComments(), loadClasses()])
  } catch (e) {
    error.value = e.message || '创建分析任务失败'
  } finally {
    analysisBusy.value = false
  }
}

async function retryJob(job) {
  try {
    await props.api(`/workspace/analysis/jobs/${encodeURIComponent(job.id)}/retry`, { method: 'POST' })
    notice.value = `已重试任务 ${job.id}。`
    await loadJobs()
  } catch (e) {
    error.value = e.message || '重试分析任务失败'
  }
}

onMounted(async () => {
  await loadClasses()
  await loadComments()
})

watch(() => props.openImportTrigger, val => {
  if (val > 0) openImportWizard()
})

function pickScope(cid, assign = '') {
  selectedClass.value = cid
  selectedAssignment.value = assign
  classTab.value = 'assignments'
  assignmentTab.value = 'comments'
  page.value = 1
  if (cid) syncClassSettings()
  if (assign) syncAssignMeta()
  loadComments()
  if (cid && !assign) loadRoster()
  if (assign) loadJobs()
}

function onFilterChange() {
  page.value = 1
  loadComments()
}

const activeScopeTitle = computed(() => {
  if (selectedAssignment.value) return selectedAssignment.value
  if (selectedClass.value) {
    return selectedClassRecord.value?.name || selectedClass.value
  }
  return '全部教学班与作业批次'
})

async function createClass() {
  if (!newClassForm.value.name.trim()) return
  try {
    const res = await props.api('/workspace/classes', {
      method: 'POST',
      body: JSON.stringify({
        ...newClassForm.value,
        course_id: props.activeCourse?.id || '',
      }),
    })
    if (res?.id && newClassForm.value.schedule_time.trim()) {
      saveClassSchedule(res.id, newClassForm.value.schedule_time)
    }
    newClassForm.value = { name: '', semester: props.activeCourse?.semester || '2026秋季学期', schedule_time: '', note: '' }
    showNewClass.value = false
    notice.value = '已创建新教学班。'
    await loadClasses()
  } catch (e) {
    error.value = e.message
  }
}

async function createAssignment() {
  if (!newAssignForm.value.name.trim()) return
  try {
    await props.api('/workspace/assignments', {
      method: 'POST',
      body: JSON.stringify(newAssignForm.value),
    })
    newAssignForm.value.name = ''
    showNewAssign.value = false
    notice.value = '已创建新作业批次。'
    await loadClasses()
  } catch (e) {
    error.value = e.message
  }
}

async function submitManual() {
  manualBusy.value = true
  error.value = ''
  try {
    const res = await props.api('/workspace/comments', {
      method: 'POST',
      body: JSON.stringify(manualForm.value),
    })
    showManualDrawer.value = false
    manualForm.value.comment = ''
    manualForm.value.raw_name = ''
    manualForm.value.raw_sid = ''
    manualForm.value.score = ''
    notice.value = `已录入脱敏评语 ${res.id}（匿名编号 ${res.student}）。`
    await Promise.all([loadClasses(), loadComments()])
    emit('data-changed')
  } catch (e) {
    error.value = e.message
  } finally {
    manualBusy.value = false
  }
}

function openEditComment(row) {
  editingComment.value = row
  editCommentForm.value = {
    comment: row.text || '',
    reason: '教师修订评语内容',
  }
}

async function saveCommentEdit() {
  if (!editingComment.value) return
  const text = editCommentForm.value.comment.trim()
  if (!text) {
    error.value = '评语正文不能为空'
    return
  }
  editCommentBusy.value = true
  error.value = ''
  try {
    await props.api(`/workspace/comments/${encodeURIComponent(editingComment.value.id)}`, {
      method: 'PUT',
      body: JSON.stringify({
        comment: text,
        text_version: editingComment.value.text_version,
        reason: editCommentForm.value.reason.trim() || '教师修订',
      }),
    })
    notice.value = `已更新评语 ${editingComment.value.id}（旧分析结果已标记为「待重分析」并保留修订留痕）。`
    editingComment.value = null
    await loadComments()
    emit('data-changed')
  } catch (e) {
    error.value = e.message || '修改评语失败'
  } finally {
    editCommentBusy.value = false
  }
}

async function removeCustom(row) {
  if (!row.is_custom) return
  try {
    await props.api(`/workspace/comments/${encodeURIComponent(row.id)}`, { method: 'DELETE' })
    notice.value = `已删除自定义评语 ${row.id}。`
    await Promise.all([loadClasses(), loadComments()])
    emit('data-changed')
  } catch (e) {
    error.value = e.message
  }
}

function openImportWizard() {
  showImport.value = true
  importStep.value = 1
  importFile.value = null
  importError.value = ''
  previewData.value = null
  importResult.value = null
  importSheet.value = ''
  importAssignment.value = ''
}

function onFileSelected(e) {
  const f = e.target.files?.[0]
  if (!f) return
  importFile.value = f
  importError.value = ''
  if (!importAssignment.value) {
    importAssignment.value = f.name.replace(/\.(xlsx|xls|csv)$/i, '')
  }
  const low = f.name.toLowerCase()
  if (low.includes('excel')) importModule.value = 'Excel'
  else if (low.includes('ppt') || low.includes('演示')) importModule.value = 'PPT'
  else importModule.value = 'Word'
}

async function runImportPreview(keepMapping = false) {
  if (!importFile.value) {
    importError.value = '请先选择 .xlsx、.xls 或 .csv 表格文件'
    return
  }
  importBusy.value = true
  importError.value = ''
  try {
    const fd = new FormData()
    fd.append('file', importFile.value)
    if (importSheet.value) fd.append('sheet', importSheet.value)
    if (keepMapping) {
      for (const [k, v] of Object.entries(mapping.value)) {
        if (v) fd.append(k, v)
      }
    }
    const res = await props.api('/workspace/import/preview', { method: 'POST', body: fd })
    previewData.value = res
    importSheet.value = res.active_sheet
    mapping.value = { ...res.mapping }
    importStep.value = 2
  } catch (e) {
    importError.value = e.message || '解析表格失败'
  } finally {
    importBusy.value = false
  }
}

async function commitImport() {
  if (!importFile.value) return
  importBusy.value = true
  importError.value = ''
  try {
    const fd = new FormData()
    fd.append('file', importFile.value)
    fd.append('class_id', importClassId.value)
    fd.append('assignment', importAssignment.value.trim() || importFile.value.name)
    fd.append('module', importModule.value)
    if (importSheet.value) fd.append('sheet', importSheet.value)
    fd.append('auto_extract', importAutoExtract.value ? 'true' : 'false')
    for (const [k, v] of Object.entries(mapping.value)) {
      fd.append(k, v || '')
    }
    const res = await props.api('/workspace/import/commit', { method: 'POST', body: fd })
    importResult.value = res
    notice.value = `成功导入 ${res.imported} 条已脱敏评语至「${res.assignment}」，自动预抽取 ${res.extracted_issues} 项问题。`
    selectedClass.value = res.class_id
    selectedAssignment.value = res.assignment
    page.value = 1
    await Promise.all([loadClasses(), loadComments()])
    importStep.value = 3
    emit('data-changed')
  } catch (e) {
    importError.value = e.message || '入库失败'
  } finally {
    importBusy.value = false
  }
}

function exportCurrentCsv() {
  const header = ['记录编号', '匿名学生', '教学班', '模块', '作业批次', '原始分数', '扣分线索', '抽取事项数', '核验状态', '分析状态', '评语内容']
  const rows = comments.value.map(r => [
    r.id, r.student, r.class_name, r.module, r.assignment,
    r.score, r.deduction, r.issue_count, reviewLabel(r.review_state), analysisStatusMeta(r.analysis_status).label, r.text,
  ])
  const csv = [header, ...rows]
    .map(r => r.map(v => `"${String(v ?? '').replace(/"/g, '""')}"`).join(','))
    .join('\n')
  const blob = new Blob(['\uFEFF' + csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `评语明细_${activeScopeTitle.value}.csv`
  a.click()
  URL.revokeObjectURL(url)
}

function modPill(m) {
  return m === 'Word' ? 'pill-blue' : m === 'Excel' ? 'pill-green' : 'pill-orange'
}
function reviewLabel(st) {
  return { verified: '已核验', partial: '部分核验', pending: '待核验', clean: '无错/表扬' }[st] || st
}
function reviewPill(st) {
  return { verified: 'pill-green', partial: 'pill-amber', pending: 'pill-slate', clean: 'pill-blue' }[st] || 'pill-slate'
}
</script>

<template>
  <div class="cc-page">
    <div v-if="error" class="alert-box alert-error">
      <span>{{ error }}</span>
      <button class="btn btn-sm" @click="error = ''">关闭</button>
    </div>
    <div v-if="notice" class="alert-box alert-success">
      <span>{{ notice }}</span>
      <button class="btn btn-sm" @click="notice = ''">关闭</button>
    </div>

    <div class="cc-layout">
      <!-- Left Class & Assignment Directory Tree -->
      <aside class="card cc-tree">
        <div class="tree-head">
          <h3 class="card-title"><FolderOpen :size="15" color="#2563eb" /> 班级与作业目录</h3>
          <div class="tree-head-actions">
            <button type="button" class="btn btn-icon btn-sm" title="新建教学班" @click="showNewClass = !showNewClass">
              <FolderPlus :size="14" />
            </button>
            <button type="button" class="btn btn-icon btn-sm" title="新建作业批次" @click="showNewAssign = !showNewAssign">
              <FilePlus2 :size="14" />
            </button>
          </div>
        </div>

        <!-- Inline New Class Form -->
        <div v-if="showNewClass" class="inline-form">
          <input v-model="newClassForm.name" class="input input-sm" placeholder="班级名称，如：计科2303周二班" />
          <input v-model="newClassForm.schedule_time" class="input input-sm" placeholder="上课时间，如：周二 3–4 节" />
          <div class="if-row">
            <input v-model="newClassForm.semester" class="input input-sm" placeholder="学期" style="flex:1" />
            <button type="button" class="btn btn-primary btn-sm" @click="createClass">创建</button>
          </div>
        </div>

        <!-- Inline New Assignment Form -->
        <div v-if="showNewAssign" class="inline-form">
          <select v-model="newAssignForm.class_id" class="select select-sm">
            <option v-for="c in classes" :key="c.id" :value="c.id">{{ c.name }}</option>
          </select>
          <input v-model="newAssignForm.name" class="input input-sm" placeholder="作业批次名称" />
          <div class="if-row">
            <select v-model="newAssignForm.module" class="select select-sm" style="flex:1">
              <option value="Word">Word</option>
              <option value="Excel">Excel</option>
              <option value="PPT">PPT</option>
            </select>
            <button type="button" class="btn btn-primary btn-sm" @click="createAssignment">添加</button>
          </div>
        </div>

        <div class="tree-body">
          <button
            type="button"
            class="tree-node tree-root"
            :class="{ active: !selectedClass && !selectedAssignment }"
            @click="pickScope('', '')"
          >
            <span>全部教学班</span>
            <span class="pill pill-slate num">{{ classes.reduce((s, c) => s + c.comments, 0) }}</span>
          </button>

          <div v-for="cls in classes" :key="cls.id" class="tree-group">
            <button
              type="button"
              class="tree-node tree-cls"
              :class="{ active: selectedClass === cls.id && !selectedAssignment }"
              @click="pickScope(cls.id, '')"
            >
              <div class="tn-text">
                <b>{{ cls.name }}</b>
                <small class="num">
                  {{ cls.students }}人 · {{ cls.comments }}条
                  <template v-if="getClassSchedule(cls)"> · {{ getClassSchedule(cls) }}</template>
                </small>
              </div>
            </button>
            <div class="tree-children">
              <button
                v-for="a in cls.assignments"
                :key="a.id"
                type="button"
                class="tree-node tree-asg"
                :class="{ active: selectedClass === cls.id && selectedAssignment === a.name }"
                @click="pickScope(cls.id, a.name)"
              >
                <span class="mod-dot" :class="`dot-${a.module.toLowerCase()}`"></span>
                <span class="asg-name" :title="a.name">{{ a.name }}</span>
                <span class="asg-cnt num">{{ a.comments }}</span>
              </button>
            </div>
          </div>
        </div>
      </aside>

      <!-- Right Main Workspace (Strictly Single-Level Context Tabs + Breadcrumb) -->
      <section class="card cc-main">
        <!-- Context Breadcrumb + Single-Level Tab Strip -->
        <div v-if="selectedClass" class="scope-bar">
          <div class="scope-crumbs">
            <button type="button" class="crumb-link" @click="pickScope('', '')">全部教学班</button>
            <ChevronRight :size="13" class="crumb-sep" />
            <button
              type="button"
              class="crumb-link"
              :class="{ current: !selectedAssignment }"
              @click="pickScope(selectedClass, '')"
            >{{ selectedClassRecord?.name || selectedClass }}</button>
            <template v-if="selectedAssignment">
              <ChevronRight :size="13" class="crumb-sep" />
              <span class="crumb-current">{{ selectedAssignment }}</span>
            </template>
            <span v-if="!selectedAssignment && getClassSchedule(selectedClassRecord)" class="pill pill-blue">
              <Clock :size="11" /> {{ getClassSchedule(selectedClassRecord) }}
            </span>
          </div>

          <!-- Class-level Tabs (shown ONLY when viewing a class) -->
          <div v-if="!selectedAssignment" class="seg-tabs">
            <button type="button" class="seg-tab" :class="{ active: classTab === 'assignments' }" @click="classTab = 'assignments'">作业</button>
            <button type="button" class="seg-tab" :class="{ active: classTab === 'students' }" @click="classTab = 'students'; loadRoster()">学生</button>
            <button type="button" class="seg-tab" :class="{ active: classTab === 'settings' }" @click="classTab = 'settings'; syncClassSettings()">设置</button>
          </div>

          <!-- Assignment-level Tabs (shown ONLY when viewing an assignment) -->
          <div v-else class="seg-tabs">
            <button type="button" class="seg-tab" :class="{ active: assignmentTab === 'comments' }" @click="assignmentTab = 'comments'">评语与结果</button>
            <button type="button" class="seg-tab" :class="{ active: assignmentTab === 'analysis' }" @click="assignmentTab = 'analysis'; loadJobs()">分析任务</button>
            <button type="button" class="seg-tab" :class="{ active: assignmentTab === 'overview' }" @click="assignmentTab = 'overview'; syncAssignMeta()">教学概览</button>
          </div>
        </div>

        <!-- CLASS VIEW: STUDENTS ROSTER -->
        <div v-if="selectedClass && !selectedAssignment && classTab === 'students'" class="detail-panel">
          <div class="card-head">
            <div class="cc-title-block">
              <h3 class="card-title">学生名单</h3>
              <InfoTip label="学生匹配规则">按脱敏学号匹配，不按姓名合并。</InfoTip>
            </div>
            <span class="pill pill-blue num"><Users :size="12" /> 已登记 {{ roster.length }} 人</span>
          </div>

          <!-- Quick Single Student Add -->
          <div class="quick-add-box">
            <div class="qa-title">登记学生</div>
            <div class="qa-row">
              <input v-model="singleStudent.student_id" class="input input-sm" placeholder="学号（用于稳定脱敏）" />
              <input v-model="singleStudent.anon_code" class="input input-sm" placeholder="匿名编号（如 S088，可留空）" />
              <input v-model="singleStudent.display_alias" class="input input-sm" placeholder="展示别名（可选）" />
              <input v-model="singleStudent.name" class="input input-sm" placeholder="姓名（仅作脱敏参考）" />
              <button type="button" class="btn btn-soft btn-sm" :disabled="rosterBusy" @click="addSingleStudent">
                <Plus :size="13" /> 添加学生
              </button>
            </div>
          </div>

          <div v-if="rosterLoading" class="empty-box">正在加载学生名单…</div>
          <div v-else class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>匿名编号</th>
                  <th>展示别名</th>
                  <th>脱敏学号</th>
                  <th>在班状态</th>
                  <th>登记时间</th>
                  <th style="width:100px">轨迹</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="s in roster" :key="s.student_id">
                  <td><b class="num">{{ s.anon_code || '—' }}</b></td>
                  <td>{{ s.display_alias || s.anon_code || '—' }}</td>
                  <td class="num card-sub">{{ s.sid_masked || '已哈希脱敏' }}</td>
                  <td><span class="pill pill-green">{{ s.status === 'active' || !s.status ? '在读' : s.status }}</span></td>
                  <td class="num card-sub">{{ formatDateTime(s.joined_at) }}</td>
                  <td>
                    <button type="button" class="btn btn-sm" @click="emit('open-student', s.anon_code)">
                      历次轨迹
                    </button>
                  </td>
                </tr>
                <tr v-if="!roster.length">
                  <td colspan="6" class="empty-box">暂无学生<button type="button"  class="link-btn" @click="$refs.rosterInput.focus()">粘贴名单</button></td>
                </tr>
              </tbody>
            </table>
          </div>

          <!-- Batch Chinese Paste / CSV Import -->
          <div class="detail-form" style="margin-top:14px">
            <div class="roster-batch-head">
              <div>批量导入<InfoTip label="名单格式">每行依次填写学号、匿名编号、姓名，用逗号或制表符分隔。</InfoTip></div>
              <label class="btn btn-sm" style="cursor:pointer">
                <Upload :size="13" /> 读取 CSV 文件
                <input type="file" accept=".csv,.txt" @change="onRosterCsvUpload" hidden />
              </label>
            </div>
            <textarea
              ref="rosterInput" aria-label="学生名单" v-model="rosterText"
              class="textarea"
              rows="4"
              placeholder="学号, 匿名编号, 姓名&#10;20260001, S001, 张三"
            ></textarea>
            <div>
              <button type="button" class="btn btn-primary btn-sm" :disabled="rosterBusy" @click="saveRosterBatch">
                <Users :size="13" /> {{ rosterBusy ? '导入中…' : '批量导入名单' }}
              </button>
            </div>
          </div>
        </div>

        <!-- CLASS VIEW: SETTINGS -->
        <div v-else-if="selectedClass && !selectedAssignment && classTab === 'settings'" class="detail-panel detail-form">
          <div class="card-head">
            <div>
              <h3 class="card-title">班级设置</h3>
            </div>
          </div>
          <div class="form-grid-2">
            <div>
              <label class="f-lbl">班级名称 *</label>
              <input v-model="classSettings.name" class="input" style="width:100%" />
            </div>
            <div>
              <label class="f-lbl">所属课程</label>
              <select v-model="classSettings.course_id" class="select" style="width:100%">
                <option value="">未指定课程</option>
                <option v-for="c in courses" :key="c.id" :value="String(c.id)">
                  {{ c.name || c.course_name }}{{ c.semester ? ` · ${c.semester}` : '' }}
                </option>
              </select>
            </div>
            <div>
              <label class="f-lbl">所属学期</label>
              <input v-model="classSettings.semester" class="input" style="width:100%" placeholder="如：2026秋季学期" />
            </div>
            <div>
              <label class="f-lbl">上课时间 / 节次</label>
              <input v-model="classSettings.schedule_time" class="input" style="width:100%" placeholder="如：周四 3–4 节 · 机房 A302" />
            </div>
          </div>
          <div>
            <label class="f-lbl">教学班备注</label>
            <input v-model="classSettings.note" class="input" style="width:100%" placeholder="例如：实验课对照班、重修合班说明等" />
          </div>
          <label class="auto-check">
            <input v-model="classSettings.archived" type="checkbox" />
            <span>归档此教学班（保留历史数据，默认不作为当前授课班）</span>
          </label>
          <div>
            <button type="button" class="btn btn-primary btn-sm" :disabled="settingsBusy" @click="saveClassSettings">
              <Save :size="13" /> {{ settingsBusy ? '保存中…' : '保存设置' }}
            </button>
          </div>
        </div>

        <!-- ASSIGNMENT VIEW: BATCH ANALYSIS JOBS -->
        <div v-else-if="selectedAssignment && assignmentTab === 'analysis'" class="detail-panel">
          <div class="card-head">
            <div>
              <h3 class="card-title">分析任务</h3>
              <div class="card-sub">{{ selectedAssignmentRecord?.name }} · {{ selectedAssignmentRecord?.module }}</div>
            </div>
            <button type="button" class="btn btn-sm" @click="loadJobs"><RefreshCw :size="13" /> 刷新任务</button>
          </div>
          <div class="form-grid-2">
            <div>
              <label class="f-lbl">分析方法</label>
              <select v-model="analysisMethod" class="select" style="width:100%">
                <option v-for="m in ['keyword-rules','tfidf-linear-svc','tfidf-logistic-regression','llm-direct','llm-module']" :key="m" :value="m">
                  {{ methodLabel(m) }} · {{ methodCost(m) }}
                </option>
              </select>
            </div>
            <div>
              <label class="f-lbl">处理范围</label>
              <select v-model="analysisScope" class="select" style="width:100%">
                <option value="unanalyzed">仅未分析 / 待重分析</option>
                <option value="all">全部评语记录</option>
                <option value="failed">仅失败记录</option>
              </select>
            </div>
          </div>
          <label v-if="analysisMethod.startsWith('llm-')" class="auto-check" style="margin-top:10px">
            <input v-model="analysisConsented" type="checkbox" />
            <span>我已确认将此作业批次的脱敏评语发送至远程大模型接口（按量计费）</span>
          </label>
          <div style="margin-top:12px">
            <button type="button" class="btn btn-primary btn-sm" :disabled="analysisBusy || (analysisMethod.startsWith('llm-') && !analysisConsented)" @click="startAnalysis">
              {{ analysisBusy ? '创建中…' : '开始批量分析' }}
            </button>
          </div>
          <div class="table-wrap" style="margin-top:14px">
            <table class="data-table">
              <thead>
                <tr>
                  <th>任务编号</th>
                  <th>执行方法</th>
                  <th>任务状态</th>
                  <th>处理进度</th>
                  <th>创建时间</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="j in jobs" :key="j.id">
                  <td class="num">{{ j.id }}</td>
                  <td>{{ methodLabel(j.method) }}</td>
                  <td>
                    <span class="pill" :class="j.status === 'failed' ? 'pill-red' : j.status === 'completed' ? 'pill-green' : 'pill-blue'">
                      {{ jobStatusLabel(j.status) }}
                    </span>
                  </td>
                  <td class="num">{{ j.processed ?? j.completed_count ?? 0 }} / {{ j.total ?? j.total_count ?? 0 }}</td>
                  <td class="num card-sub">{{ formatDateTime(j.created_at) }}</td>
                  <td>
                    <button v-if="j.status === 'failed'" type="button" class="btn btn-sm" @click="retryJob(j)">重试失败项</button>
                    <span v-else class="card-sub">—</span>
                  </td>
                </tr>
                <tr v-if="!jobs.length">
                  <td colspan="6" class="empty-box">暂无分析任务</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- ASSIGNMENT VIEW: TEACHING OVERVIEW & METADATA -->
        <div v-else-if="selectedAssignment && assignmentTab === 'overview'" class="detail-panel detail-form">
          <div class="card-head" style="margin-bottom:0">
            <div>
              <h3 class="card-title">教学概览</h3>
              <div class="card-sub">{{ selectedClassRecord?.name }} · {{ selectedAssignmentRecord?.name }}<InfoTip label="教学概览口径">只统计已分析的评语，不推断缺交人数或全班掌握率。</InfoTip></div>
            </div>
            <span class="pill" :class="modPill(selectedAssignmentRecord?.module)">{{ selectedAssignmentRecord?.module }}</span>
          </div>
          <div class="overview-grid">
            <div><b class="num">{{ selectedAssignmentRecord?.comments ?? total }}</b><span>批改评语记录</span></div>
            <div><b class="num">{{ selectedAssignmentRecord?.analyzed ?? 0 }}</b><span>已完成分析</span></div>
            <div><b class="num">{{ selectedAssignmentRecord?.verified ?? 0 }}</b><span>已完成人工核验</span></div>
          </div>
          <div class="form-grid-2" style="margin-top:6px">
            <div>
              <label class="f-lbl"><Calendar :size="12" /> 作业截止日期（可选）</label>
              <input v-model="assignMetaForm.due_date" type="date" class="input" style="width:100%" />
            </div>
            <div>
              <label class="f-lbl">跨班同题对比分组键（可选）</label>
              <input v-model="assignMetaForm.shared_task_key" class="input" style="width:100%" placeholder="相同分组键的作业将在诊断看板自动对比" />
            </div>
          </div>
          <div>
            <button type="button" class="btn btn-soft btn-sm" :disabled="assignMetaBusy" @click="saveAssignmentMeta">
              <Save :size="13" /> {{ assignMetaBusy ? '保存中…' : '保存作业属性' }}
            </button>
          </div>
        </div>

        <!-- DEFAULT / COMMENTS TABLE VIEW -->
        <div v-else>
          <div class="cc-toolbar">
            <div class="cc-title-block">
              <h2 class="card-title">{{ activeScopeTitle }}</h2>
              <span class="pill pill-blue num">共 {{ total }} 条评语</span>
            </div>
            <div class="cc-actions">
              <button type="button" class="btn btn-sm" @click="showManualDrawer = true">
                <Plus :size="14" /> 录入评语
              </button>
              <button type="button" class="btn btn-sm" @click="exportCurrentCsv">
                <Download :size="14" /> 导出 CSV
              </button>
              <button type="button" class="btn btn-primary btn-sm" @click="openImportWizard">
                <Upload :size="14" /> 导入 Excel / CSV 评语
              </button>
            </div>
          </div>

          <!-- Search & Filter Strip -->
          <div class="cc-filters">
            <div class="search-wrap">
              <Search :size="14" class="search-ico" />
              <input
                v-model="searchQuery"
                class="input input-sm search-input"
                placeholder="搜索记录编号、匿名学生（如 S017）或评语关键词…"
                @keyup.enter="onFilterChange"
              />
            </div>
            <select v-model="moduleFilter" class="select select-sm" @change="onFilterChange">
              <option value="">全部模块</option>
              <option value="Word">Word</option>
              <option value="Excel">Excel</option>
              <option value="PPT">PPT</option>
            </select>
            <select v-model="statusFilter" class="select select-sm" @change="onFilterChange">
              <option value="">全部类型</option>
              <option value="has_issue">含错误问题</option>
              <option value="praise">仅表扬 / 无错</option>
            </select>
            <select v-model="reviewFilter" class="select select-sm" @change="onFilterChange">
              <option value="">全部核验状态</option>
              <option value="pending">待核验</option>
              <option value="partial">部分核验</option>
              <option value="verified">已核验</option>
              <option value="clean">无错/表扬</option>
            </select>
            <button type="button" class="btn btn-soft btn-sm" @click="onFilterChange">筛选</button>
          </div>

          <!-- Data Table -->
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th style="width:96px">编号</th>
                  <th style="width:92px">匿名学生</th>
                  <th style="width:166px">模块与作业批次</th>
                  <th>脱敏评语原文摘要</th>
                  <th style="width:92px">分数/扣分</th>
                  <th style="width:72px">问题数</th>
                  <th style="width:96px">核验状态</th>
                  <th style="width:92px">分析状态</th>
                  <th style="width:138px">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="tableLoading && !comments.length">
                  <td colspan="9" class="empty-box">正在加载评语数据…</td>
                </tr>
                <tr v-else-if="!comments.length">
                  <td colspan="9" class="empty-box">
                    <template v-if="searchQuery || moduleFilter || statusFilter || reviewFilter">没有匹配的评语<button type="button"  class="link-btn" @click="searchQuery = ''; moduleFilter = ''; statusFilter = ''; reviewFilter = ''; onFilterChange()">清除筛选</button></template>
                    <template v-else>暂无评语<button type="button"  class="link-btn" @click="openImportWizard">导入评语</button></template>
                  </td>
                </tr>
                <template v-else>
                  <tr v-for="r in comments" :key="r.id">
                    <td>
                      <b class="num">{{ r.id }}</b>
                      <span v-if="r.is_custom" class="pill pill-violet" style="margin-left:4px;font-size:10px">导入</span>
                    </td>
                    <td>
                      <button type="button" class="stu-pill-btn num" @click="emit('open-student', r.student)" title="查看历次作业轨迹">
                        <UserCheck :size="12" /> {{ r.student }}
                      </button>
                    </td>
                    <td>
                      <div class="mod-cell">
                        <span class="pill" :class="modPill(r.module)">{{ r.module }}</span>
                        <span class="asg-sub" :title="r.assignment">{{ r.assignment }}</span>
                      </div>
                    </td>
                    <td>
                      <div class="text-cell" :title="r.text">{{ r.text }}</div>
                    </td>
                    <td class="num">
                      <div v-if="r.score" class="score-val">{{ r.score }} 分</div>
                      <div v-if="r.deduction" class="deduct-val">{{ formatDeductionTag(r.deduction) }}</div>
                      <span v-if="!r.score && !r.deduction" class="card-sub">—</span>
                    </td>
                    <td class="num">
                      <span class="pill" :class="r.issue_count > 0 ? 'pill-amber' : 'pill-slate'">{{ r.issue_count }} 项</span>
                    </td>
                    <td>
                      <span class="pill" :class="reviewPill(r.review_state)">{{ reviewLabel(r.review_state) }}</span>
                      <div v-if="r.adopted_source_label" class="source-sub" :title="r.adopted_source_label">{{ r.adopted_source_label }}</div>
                    </td>
                    <td>
                      <span class="pill" :class="analysisStatusMeta(r.analysis_status).cls">
                        {{ analysisStatusMeta(r.analysis_status).label }}
                      </span>
                    </td>
                    <td>
                      <div class="row-ops">
                        <button type="button" class="btn btn-sm" @click="emit('open-review', r.id)">
                          <ExternalLink :size="12" /> 核验
                        </button>
                        <button
                          v-if="r.is_custom"
                          type="button"
                          class="btn btn-icon btn-sm"
                          title="编辑自定义评语"
                          @click="openEditComment(r)"
                        >
                          <Edit3 :size="12" />
                        </button>
                        <button
                          v-if="r.is_custom"
                          type="button"
                          class="btn btn-danger-soft btn-icon btn-sm"
                          title="删除此自定义记录"
                          @click="removeCustom(r)"
                        >
                          <Trash2 :size="12" />
                        </button>
                      </div>
                    </td>
                  </tr>
                </template>
              </tbody>
            </table>
          </div>

          <!-- Pagination -->
          <div class="cc-pager">
            <span class="card-sub num">第 {{ page }} / {{ totalPages }} 页 · 共 {{ total }} 条</span>
            <div class="pager-btns">
              <button type="button" class="btn btn-sm" :disabled="page <= 1" @click="page--; loadComments()">上一页</button>
              <button type="button" class="btn btn-sm" :disabled="page >= totalPages" @click="page++; loadComments()">下一页</button>
            </div>
          </div>
        </div>
      </section>
    </div>

    <!-- 3-Step Excel / CSV Import & Live Anonymization Wizard Drawer -->
    <div v-if="showImport" class="drawer-backdrop" @click.self="showImport = false">
      <aside class="drawer-panel" style="width:min(780px, 96vw)" role="dialog" aria-label="导入评语表格与脱敏向导">
        <div class="drawer-head">
          <div class="wiz-head">
            <span class="wiz-icon"><FileSpreadsheet :size="18" /></span>
            <div>
              <h2>导入批改评语表格（Excel / CSV）</h2>
            </div>
          </div>
          <button class="btn btn-icon" @click="showImport = false"><X :size="16" /></button>
        </div>

        <div class="wiz-steps">
          <div class="ws-item" :class="{ active: importStep >= 1, done: importStep > 1 }"><b>1</b> 选择文件与归属</div>
          <div class="ws-sep"></div>
          <div class="ws-item" :class="{ active: importStep >= 2, done: importStep > 2 }"><b>2</b> 字段映射与脱敏预览</div>
          <div class="ws-sep"></div>
          <div class="ws-item" :class="{ active: importStep >= 3 }"><b>3</b> 完成入库与预抽取</div>
        </div>

        <div class="drawer-body">
          <div v-if="importError" class="alert-box alert-error">{{ importError }}</div>

          <!-- Step 1 -->
          <div v-if="importStep === 1" class="wiz-form">
            <label class="upload-drop">
              <Upload :size="24" color="#2563eb" />
              <strong>{{ importFile ? importFile.name : '选择评语表格（XLSX / XLS / CSV）' }}</strong>
              <input type="file" accept=".xlsx,.xls,.csv" @change="onFileSelected" hidden />
            </label>

            <div class="form-grid-2">
              <div>
                <label class="f-lbl">导入至教学班</label>
                <select v-model="importClassId" class="select" style="width:100%">
                  <option v-for="c in classes" :key="c.id" :value="c.id">{{ c.name }}</option>
                </select>
              </div>
              <div>
                <label class="f-lbl">课程模块</label>
                <select v-model="importModule" class="select" style="width:100%">
                  <option value="Word">Word</option>
                  <option value="Excel">Excel</option>
                  <option value="PPT">PPT</option>
                </select>
              </div>
            </div>
            <div>
              <label class="f-lbl">作业批次名称</label>
              <input v-model="importAssignment" class="input" style="width:100%" placeholder="例如：实验08 Word 综合排版" />
            </div>
          </div>

          <!-- Step 2: Column Mapping + Side-by-Side Live Anonymization Preview -->
          <div v-else-if="importStep === 2 && previewData" class="wiz-step2">
            <div class="privacy-banner">
              <ShieldCheck :size="16" />
              <span>共 {{ previewData.total_rows }} 行 · 请核对姓名和学号是否已脱敏</span>
            </div>

            <div class="map-grid">
              <div v-if="previewData.sheets.length > 1">
                <label class="f-lbl">工作表 (Sheet)</label>
                <select v-model="importSheet" class="select select-sm" style="width:100%" @change="runImportPreview(false)">
                  <option v-for="s in previewData.sheets" :key="s" :value="s">{{ s }}</option>
                </select>
              </div>
              <div>
                <label class="f-lbl">评语正文列 *</label>
                <select v-model="mapping.comment_col" class="select select-sm" style="width:100%" @change="runImportPreview(true)">
                  <option v-for="h in previewData.headers" :key="h" :value="h">{{ h }}</option>
                </select>
              </div>
              <div>
                <label class="f-lbl">学号列（将匿名化）</label>
                <select v-model="mapping.student_id_col" class="select select-sm" style="width:100%" @change="runImportPreview(true)">
                  <option value="">无 / 自动编号</option>
                  <option v-for="h in previewData.headers" :key="h" :value="h">{{ h }}</option>
                </select>
              </div>
              <div>
                <label class="f-lbl">姓名列（自动脱敏）</label>
                <select v-model="mapping.name_col" class="select select-sm" style="width:100%" @change="runImportPreview(true)">
                  <option value="">无</option>
                  <option v-for="h in previewData.headers" :key="h" :value="h">{{ h }}</option>
                </select>
              </div>
              <div>
                <label class="f-lbl">分数列（可选）</label>
                <select v-model="mapping.score_col" class="select select-sm" style="width:100%" @change="runImportPreview(true)">
                  <option value="">无</option>
                  <option v-for="h in previewData.headers" :key="h" :value="h">{{ h }}</option>
                </select>
              </div>
            </div>

            <div class="table-wrap preview-table-box">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>原始学生标识</th>
                    <th>脱敏后编号</th>
                    <th>原始评语片段</th>
                    <th>脱敏后入库评语（预览）</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="p in previewData.preview" :key="p.row_no">
                    <td class="card-sub">{{ p.raw_student }}</td>
                    <td><span class="pill pill-green num">{{ p.anon_student }}</span></td>
                    <td class="pv-txt">{{ p.raw_comment.slice(0, 56) }}{{ p.raw_comment.length > 56 ? '…' : '' }}</td>
                    <td class="pv-txt pv-safe">{{ p.anon_comment.slice(0, 56) }}{{ p.anon_comment.length > 56 ? '…' : '' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <label class="auto-check">
              <input v-model="importAutoExtract" type="checkbox" />
              <span>导入后用本地规则预抽取问题和扣分</span>
            </label>
          </div>

          <!-- Step 3: Done -->
          <div v-else-if="importStep === 3 && importResult" class="done-box">
            <CheckCircle2 :size="44" color="#059669" />
            <h3>评语表格导入完成</h3>
            <p>「{{ importResult.assignment }}」已导入 {{ importResult.imported }} 条评语，预抽取 {{ importResult.extracted_issues }} 项问题。</p>
          </div>
        </div>

        <div class="drawer-foot">
          <button v-if="importStep === 2" type="button" class="btn" @click="importStep = 1">上一步</button>
          <button type="button" class="btn" @click="showImport = false">{{ importStep === 3 ? '完成关闭' : '取消' }}</button>
          <button v-if="importStep === 1" type="button" class="btn btn-primary" :disabled="importBusy" @click="runImportPreview(false)">
            {{ importBusy ? '解析中…' : '下一步：映射与脱敏预览' }}
          </button>
          <button v-if="importStep === 2" type="button" class="btn btn-primary" :disabled="importBusy" @click="commitImport">
            {{ importBusy ? '入库与抽取中…' : '确认脱敏并入库' }}
          </button>
        </div>
      </aside>
    </div>

    <!-- Manual Single Comment Drawer -->
    <div v-if="showManualDrawer" class="drawer-backdrop" @click.self="showManualDrawer = false">
      <aside class="drawer-panel" style="width:min(520px, 95vw)" role="dialog" aria-label="手动录入评语">
        <div class="drawer-head">
          <h2>手动录入单条评语（自动脱敏）</h2>
          <button class="btn btn-icon" @click="showManualDrawer = false"><X :size="16" /></button>
        </div>
        <div class="drawer-body wiz-form">
          <div class="form-grid-2">
            <div>
              <label class="f-lbl">教学班</label>
              <select v-model="manualForm.class_id" class="select" style="width:100%">
                <option v-for="c in classes" :key="c.id" :value="c.id">{{ c.name }}</option>
              </select>
            </div>
            <div>
              <label class="f-lbl">课程模块</label>
              <select v-model="manualForm.module" class="select" style="width:100%">
                <option value="Word">Word</option>
                <option value="Excel">Excel</option>
                <option value="PPT">PPT</option>
              </select>
            </div>
          </div>
          <div class="form-grid-2">
            <div>
              <label class="f-lbl">作业批次 *</label>
              <input v-model="manualForm.assignment" class="input" style="width:100%" placeholder="例如：Word3" />
            </div>
            <div>
              <label class="f-lbl">原始分数（可选）</label>
              <input v-model="manualForm.score" class="input" style="width:100%" placeholder="如：92" />
            </div>
          </div>
          <div class="form-grid-2">
            <div>
              <label class="f-lbl">待脱敏姓名（仅用于自动屏蔽）</label>
              <input v-model="manualForm.raw_name" class="input" style="width:100%" placeholder="可选，系统不保存原名" />
            </div>
            <div>
              <label class="f-lbl">匿名编号（留空自动生成）</label>
              <input v-model="manualForm.student_id" class="input" style="width:100%" placeholder="如：S205" />
            </div>
          </div>
          <div>
            <label class="f-lbl">评语正文 *</label>
            <textarea v-model="manualForm.comment" class="textarea" rows="5" style="width:100%" placeholder="输入或粘贴教师批改评语，例如：未插入自动目录，页码未从正文第1页开始，合计扣2分。"></textarea>
          </div>
        </div>
        <div class="drawer-foot">
          <button type="button" class="btn" @click="showManualDrawer = false">取消</button>
          <button type="button" class="btn btn-primary" :disabled="manualBusy" @click="submitManual">
            {{ manualBusy ? '保存中…' : '脱敏入库并预抽取' }}
          </button>
        </div>
      </aside>
    </div>

    <!-- Edit Custom Comment Drawer -->
    <div v-if="editingComment" class="drawer-backdrop" @click.self="editingComment = null">
      <aside class="drawer-panel" style="width:min(520px, 95vw)" role="dialog" aria-label="编辑评语内容">
        <div class="drawer-head">
          <div>
            <h2>编辑评语 · {{ editingComment.id }}</h2>
            <div class="card-sub">保存后需重新分析</div>
          </div>
          <button class="btn btn-icon" @click="editingComment = null"><X :size="16" /></button>
        </div>
        <div class="drawer-body wiz-form">
          <div>
            <label class="f-lbl">评语正文 *</label>
            <textarea v-model="editCommentForm.comment" class="textarea" rows="6" style="width:100%"></textarea>
          </div>
          <div>
            <label class="f-lbl">修订原因</label>
            <input v-model="editCommentForm.reason" class="input" style="width:100%" placeholder="如：修正错别字或补充扣分说明" />
          </div>
        </div>
        <div class="drawer-foot">
          <button type="button" class="btn" @click="editingComment = null">取消</button>
          <button type="button" class="btn btn-primary" :disabled="editCommentBusy" @click="saveCommentEdit">
            <Save :size="14" /> {{ editCommentBusy ? '保存中…' : '保存评语修订' }}
          </button>
        </div>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.cc-layout { display: grid; grid-template-columns: 268px minmax(0, 1fr); gap: 14px; align-items: start; }
.scope-bar {
  display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
  padding: 10px 16px; border-bottom: 1px solid var(--border); background: var(--surface-subtle);
}
.scope-crumbs { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; font-size: 13px; }
.crumb-link {
  border: none; background: transparent; padding: 2px 4px; border-radius: 5px;
  color: var(--muted); font-size: 13px; font-weight: 500;
}
.crumb-link:hover { color: var(--primary); background: var(--primary-soft); }
.crumb-link.current { color: var(--ink); font-weight: 700; }
.crumb-sep { color: #cbd5e1; }
.crumb-current { color: var(--ink); font-weight: 700; }

.detail-panel { padding: 16px; }
.detail-form { display: flex; flex-direction: column; gap: 12px; }
.quick-add-box {
  padding: 11px 12px; border-radius: 8px; background: var(--surface-subtle);
  border: 1px solid var(--border); margin-bottom: 12px;
}
.qa-title { font-size: 12px; font-weight: 700; color: var(--ink-2); margin-bottom: 8px; }
.qa-row { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)) auto; gap: 8px; align-items: center; }
.roster-batch-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }

.overview-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.overview-grid > div { padding: 14px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface-subtle); }
.overview-grid b { display: block; font-size: 22px; color: var(--primary); line-height: 1.2; }
.overview-grid span { color: var(--muted); font-size: 12px; margin-top: 3px; display: block; }

.cc-tree { padding: 14px 12px; position: sticky; top: 70px; max-height: calc(100vh - 92px); display: flex; flex-direction: column; }
.tree-head { display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 10px; }
.tree-head-actions { display: flex; gap: 4px; }
.inline-form { display: flex; flex-direction: column; gap: 6px; padding: 9px; margin-bottom: 10px; background: var(--surface-subtle); border: 1px solid var(--border); border-radius: 7px; }
.if-row { display: flex; gap: 6px; }
.tree-body { overflow-y: auto; display: flex; flex-direction: column; gap: 6px; }
.tree-node {
  width: 100%; border: 1px solid transparent; background: transparent; border-radius: 7px;
  padding: 7px 9px; text-align: left; display: flex; align-items: center; justify-content: space-between; gap: 6px;
  font-size: 13px; color: var(--ink-2);
}
.tree-node:hover { background: var(--surface-hover); color: var(--ink); }
.tree-node.active { background: var(--primary-soft); color: var(--primary); border-color: #bfdbfe; font-weight: 600; }
.tree-group { display: flex; flex-direction: column; gap: 2px; }
.tn-text { min-width: 0; }
.tn-text b { display: block; font-size: 13px; }
.tn-text small { font-size: 11px; color: var(--muted); font-weight: 400; display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tree-children { padding-left: 10px; display: flex; flex-direction: column; gap: 2px; border-left: 1px solid var(--border); margin-left: 10px; }
.tree-asg { padding: 5px 8px; font-size: 12.5px; }
.mod-dot { width: 7px; height: 7px; border-radius: 50%; flex: none; }
.dot-word { background: var(--primary); }
.dot-excel { background: var(--green); }
.dot-ppt { background: var(--orange); }
.asg-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.asg-cnt { font-size: 11.5px; color: var(--muted); }

.cc-main { min-width: 0; overflow: hidden; }
.cc-toolbar { padding: 14px 16px; border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.cc-title-block { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.cc-actions { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.cc-filters { padding: 10px 16px; background: var(--surface-subtle); border-bottom: 1px solid var(--border); display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.search-wrap { position: relative; flex: 1; min-width: 200px; }
.search-ico { position: absolute; left: 9px; top: 50%; transform: translateY(-50%); color: var(--muted); pointer-events: none; }
.search-input { width: 100%; padding-left: 28px; }

.stu-pill-btn { display: inline-flex; align-items: center; gap: 4px; border: 1px solid #dbeafe; background: var(--primary-soft); color: var(--primary); border-radius: 6px; padding: 3px 7px; font-size: 12px; font-weight: 600; }
.stu-pill-btn:hover { background: #dbeafe; }
.mod-cell { display: flex; flex-direction: column; gap: 3px; align-items: flex-start; }
.asg-sub { font-size: 12px; color: var(--ink-2); max-width: 150px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.text-cell { font-size: 12.5px; color: var(--ink-2); line-height: 1.5; max-width: 420px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.score-val { font-size: 12.5px; font-weight: 700; color: var(--ink); }
.deduct-val { font-size: 11.5px; color: var(--red); }
.source-sub { font-size: 11px; color: var(--muted); margin-top: 2px; max-width: 96px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.row-ops { display: flex; align-items: center; gap: 5px; }
.cc-pager { padding: 11px 16px; border-top: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; }
.pager-btns { display: flex; gap: 6px; }

/* Import Wizard */
.wiz-head { display: flex; align-items: center; gap: 10px; }
.wiz-icon { width: 36px; height: 36px; border-radius: 9px; background: var(--primary-soft); color: var(--primary); display: grid; place-items: center; }
.wiz-steps { display: flex; align-items: center; gap: 10px; padding: 11px 20px; background: var(--surface-subtle); border-bottom: 1px solid var(--border); font-size: 12.5px; }
.ws-item { display: flex; align-items: center; gap: 6px; color: var(--muted); font-weight: 500; }
.ws-item b { width: 20px; height: 20px; border-radius: 50%; display: grid; place-items: center; font-size: 11px; background: #e2e8f0; color: #475569; }
.ws-item.active { color: var(--primary); font-weight: 700; }
.ws-item.active b { background: var(--primary); color: #fff; }
.ws-item.done b { background: var(--green); color: #fff; }
.ws-sep { flex: 1; height: 1px; background: var(--border-strong); }

.wiz-form { display: flex; flex-direction: column; gap: 14px; }
.upload-drop { border: 1.5px dashed #93c5fd; border-radius: 10px; background: #f8fbff; padding: 28px 16px; display: flex; flex-direction: column; align-items: center; gap: 6px; text-align: center; cursor: pointer; }
.upload-drop:hover { background: #eff6ff; border-color: var(--primary); }
.upload-drop span { font-size: 12px; color: var(--muted); }
.form-grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.f-lbl { display: flex; align-items: center; gap: 4px; font-size: 12px; font-weight: 600; color: var(--ink-2); margin-bottom: 5px; }

.wiz-step2 { display: flex; flex-direction: column; gap: 12px; }
.privacy-banner { display: flex; align-items: center; gap: 8px; padding: 10px 12px; border-radius: 8px; background: var(--green-soft); border: 1px solid #a7f3d0; color: #065f46; font-size: 12.5px; }
.map-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.preview-table-box { border: 1px solid var(--border); border-radius: 8px; max-height: 260px; overflow: auto; }
.pv-txt { font-size: 12px; max-width: 210px; }
.pv-safe { color: #047857; font-weight: 500; }
.auto-check { display: flex; align-items: center; gap: 8px; font-size: 12.5px; color: var(--ink-2); cursor: pointer; }
.done-box { text-align: center; padding: 36px 20px; display: flex; flex-direction: column; align-items: center; gap: 8px; }
.done-box h3 { margin: 4px 0 0; }
.done-box p { margin: 0; color: var(--ink-2); font-size: 13.5px; }

@media (max-width: 1024px) {
  .cc-layout { grid-template-columns: 1fr; }
  .cc-tree { position: static; max-height: 300px; }
  .qa-row { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 640px) {
  .form-grid-2, .map-grid, .overview-grid, .qa-row { grid-template-columns: 1fr; }
}
</style>
