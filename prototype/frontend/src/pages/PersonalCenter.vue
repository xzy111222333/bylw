<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import {
  BookOpen, Calendar, Clock, Plus, Edit3, CheckCircle2, Archive, ArrowLeft,
  FileText, Download, Printer, ShieldCheck, KeyRound, UserRound, LogOut,
  Search, Layers, Sparkles, Check, X
} from 'lucide-vue-next'
import {
  formatDateTime, getCourseMeta, saveCourseMeta, getUserPrefs, saveUserPrefs
} from '../utils/format'

const props = defineProps({
  api: { type: Function, required: true },
  user: { type: Object, required: true },
  courses: { type: Array, default: () => [] },
  activeCourseId: { type: String, default: '' },
  apiOnline: { type: Boolean, default: true },
  initialTab: { type: String, default: 'courses' },
})
const emit = defineEmits(['select-course', 'courses-updated', 'user-updated', 'logout', 'back'])

const activeTab = ref(props.initialTab || 'courses')
const notice = ref('')
const error = ref('')

// ==================== COURSES & SCHEDULE ====================
const showArchived = ref(false)
const showCourseForm = ref(false)
const editingCourseId = ref('')
const courseBusy = ref(false)
const courseForm = ref({
  name: '',
  semester: '2026秋季学期',
  start_date: '2026-09-07',
  end_date: '2026-12-27',
  total_weeks: 16,
  schedule_note: '',
  description: '',
})

const enrichedCourses = computed(() =>
  (props.courses || []).map(c => ({
    ...c,
    meta: getCourseMeta(c),
  }))
)

const visibleCourses = computed(() =>
  enrichedCourses.value.filter(c => showArchived.value || !c.meta.archived)
)

const activeCourse = computed(() =>
  enrichedCourses.value.find(c => String(c.id) === String(props.activeCourseId)) || enrichedCourses.value[0] || null
)

function openCreateCourse() {
  editingCourseId.value = ''
  courseForm.value = {
    name: '',
    semester: activeCourse.value?.semester || '2026秋季学期',
    start_date: activeCourse.value?.meta?.start_date || '2026-09-07',
    end_date: activeCourse.value?.meta?.end_date || '2026-12-27',
    total_weeks: activeCourse.value?.meta?.total_weeks || 16,
    schedule_note: '',
    description: '',
  }
  showCourseForm.value = true
  error.value = ''
}

function openEditCourse(course) {
  editingCourseId.value = String(course.id)
  courseForm.value = {
    name: course.name || '',
    semester: course.semester || '',
    start_date: course.meta.start_date || '',
    end_date: course.meta.end_date || '',
    total_weeks: course.meta.total_weeks || 16,
    schedule_note: course.meta.schedule_note || '',
    description: course.description || '',
  }
  showCourseForm.value = true
  error.value = ''
}

async function submitCourse() {
  if (!courseForm.value.name.trim() || !courseForm.value.semester.trim()) {
    error.value = '请填写课程名称和所属学期。'
    return
  }
  courseBusy.value = true
  error.value = ''
  notice.value = ''
  try {
    const payload = {
      name: courseForm.value.name.trim(),
      semester: courseForm.value.semester.trim(),
      description: courseForm.value.description.trim(),
      start_date: courseForm.value.start_date || '',
      end_date: courseForm.value.end_date || '',
      total_weeks: Number(courseForm.value.total_weeks) || 16,
      schedule_note: courseForm.value.schedule_note.trim(),
    }
    let savedId = editingCourseId.value
    if (editingCourseId.value) {
      await props.api(`/workspace/courses/${encodeURIComponent(editingCourseId.value)}`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      })
      notice.value = `已更新课程「${payload.name}」与教学周期设置。`
    } else {
      const res = await props.api('/workspace/courses', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
      savedId = res.id
      notice.value = `已创建新课程「${payload.name}」。`
    }
    if (savedId) {
      saveCourseMeta(savedId, {
        start_date: payload.start_date,
        end_date: payload.end_date,
        total_weeks: payload.total_weeks,
        schedule_note: payload.schedule_note,
      })
    }
    showCourseForm.value = false
    emit('courses-updated', savedId)
  } catch (e) {
    error.value = e.message || '保存课程失败'
  } finally {
    courseBusy.value = false
  }
}

async function toggleArchiveCourse(course) {
  const next = !course.meta.archived
  saveCourseMeta(course.id, { archived: next })
  try {
    await props.api(`/workspace/courses/${encodeURIComponent(course.id)}`, {
      method: 'PUT',
      body: JSON.stringify({
        name: course.name,
        semester: course.semester,
        description: course.description || '',
        archived: next,
      }),
    })
  } catch {
    // Kept locally until backend adds archived column
  }
  notice.value = next ? `已将「${course.name}」移入归档课程。` : `已恢复课程「${course.name}」。`
  emit('courses-updated')
}

// ==================== SAVED LESSON PREP ARCHIVE ====================
const preps = ref([])
const prepsLoading = ref(false)
const prepSearch = ref('')
const prepScopeCourse = ref('all')
const expandedPrepId = ref('')

async function loadPreps() {
  prepsLoading.value = true
  try {
    const qs = prepScopeCourse.value === 'current' && props.activeCourseId
      ? `?course_id=${encodeURIComponent(props.activeCourseId)}`
      : '?course_id='
    const res = await props.api(`/workspace/lesson-preps${qs}`)
    preps.value = res.items || []
  } catch (e) {
    error.value = e.message || '加载讲评备课单档案失败'
  } finally {
    prepsLoading.value = false
  }
}

const filteredPreps = computed(() => {
  const q = prepSearch.value.trim().toLowerCase()
  if (!q) return preps.value
  return preps.value.filter(p =>
    `${p.title} ${p.scope_label} ${p.teacher_note} ${p.caliber_label}`.toLowerCase().includes(q)
  )
})

function buildSnapshotMarkdown(snap) {
  const pts = snap.snapshot?.weak_points || []
  const cases = snap.snapshot?.cases || []
  const lines = [
    `# ${snap.title}`,
    '',
    `- **诊断范围**：${snap.scope_label || '当前范围'}`,
    `- **统计口径**：${snap.caliber_label || '模型预测'}`,
    `- **存档时间**：${formatDateTime(snap.created_at)}`,
    snap.teacher_note ? `- **备课说明**：${snap.teacher_note}` : '',
    '',
    '## 一、重点补讲知识点',
    '',
    '| 序号 | 模块 | 知识点 | 涉及学生 | 涉及比例 |',
    '| --- | --- | --- | ---: | ---: |',
  ].filter(Boolean)
  pts.forEach((p, idx) => {
    lines.push(`| ${idx + 1} | ${p.module || '—'} | ${p.knowledge} | ${p.students} 人 | ${p.rate}% |`)
  })
  if (!pts.length) lines.push('| - | - | 无记录 | - | - |')
  if (cases.length) {
    lines.push('', '## 二、脱敏典型案例', '')
    cases.forEach((c, idx) => {
      lines.push(`### 案例 ${idx + 1}：${c.record_id || ''}`, `> ${String(c.text || '').replace(/\n/g, '\n> ')}`, '')
    })
  }
  return lines.join('\n')
}

function downloadPrepMarkdown(snap) {
  const blob = new Blob(['\uFEFF' + buildSnapshotMarkdown(snap)], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${snap.title || '讲评备课单'}.md`
  a.click()
  URL.revokeObjectURL(url)
}

function printPrepSnapshot(snap) {
  const win = window.open('', '_blank', 'width=900,height=720')
  if (!win) return
  const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  const pts = snap.snapshot?.weak_points || []
  const cases = snap.snapshot?.cases || []
  const rowsHtml = pts.map((w, i) =>
    `<tr><td>${i + 1}</td><td>${esc(w.module)}</td><td><b>${esc(w.knowledge)}</b></td><td>${w.students} 人</td><td>${w.rate}%</td></tr>`
  ).join('')
  const casesHtml = cases.map((c, i) =>
    `<div style="border:1px solid #dbe4f0;border-radius:8px;padding:10px 12px;margin-bottom:10px;"><b>案例 ${i + 1} · ${esc(c.record_id)}</b><pre style="white-space:pre-wrap;font-family:inherit;margin:6px 0 0;color:#334155;">${esc(c.text)}</pre></div>`
  ).join('')
  win.document.write(`<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>${esc(snap.title)}</title><style>body{font-family:"Microsoft YaHei UI",sans-serif;padding:28px;color:#0f172a;line-height:1.6}table{width:100%;border-collapse:collapse;margin:12px 0 20px}th,td{border:1px solid #cbd5e1;padding:8px 10px;text-align:left}th{background:#f1f5f9}</style></head><body><h2>${esc(snap.title)}</h2><p style="color:#475569">${esc(snap.scope_label)} ｜ ${esc(snap.caliber_label)} ｜ ${esc(formatDateTime(snap.created_at))}</p><p>${esc(snap.teacher_note)}</p><h3>一、重点补讲知识点</h3><table><thead><tr><th>#</th><th>模块</th><th>知识点</th><th>涉及学生</th><th>涉及比例</th></tr></thead><tbody>${rowsHtml || '<tr><td colspan="5">暂无记录</td></tr>'}</tbody></table><h3>二、脱敏典型评语案例</h3>${casesHtml || '<p>暂无收藏案例。</p>'}</body></html>`)
  win.document.close()
  win.focus()
  win.print()
}

// ==================== PROFILE & PASSWORD ====================
const prefs = getUserPrefs(props.user?.username)
const profileForm = ref({
  display_name: props.user?.display_name || '',
  email: props.user?.email || '',
  department: props.user?.department || prefs.department,
  default_caliber: props.user?.default_caliber || prefs.default_caliber,
})
const passwordForm = ref({ current_password: '', new_password: '' })
const profileBusy = ref(false)
const passwordBusy = ref(false)

watch(() => props.user, u => {
  if (!u) return
  const p = getUserPrefs(u.username)
  profileForm.value = {
    display_name: u.display_name || '',
    email: u.email || '',
    department: u.department || p.department,
    default_caliber: u.default_caliber || p.default_caliber,
  }
})

async function saveProfile() {
  profileBusy.value = true
  error.value = ''
  notice.value = ''
  try {
    const res = await props.api('/auth/profile', {
      method: 'PUT',
      body: JSON.stringify({
        display_name: profileForm.value.display_name,
        email: profileForm.value.email,
        department: profileForm.value.department,
        default_caliber: profileForm.value.default_caliber,
      }),
    })
    saveUserPrefs(props.user?.username, {
      department: profileForm.value.department,
      default_caliber: profileForm.value.default_caliber,
    })
    emit('user-updated', res.user || res)
    notice.value = '个人资料与教学偏好已保存。'
  } catch (e) {
    error.value = e.message || '保存资料失败'
  } finally {
    profileBusy.value = false
  }
}

async function savePassword() {
  passwordBusy.value = true
  error.value = ''
  notice.value = ''
  try {
    await props.api('/auth/password', {
      method: 'PUT',
      body: JSON.stringify(passwordForm.value),
    })
    passwordForm.value = { current_password: '', new_password: '' }
    notice.value = '登录密码已更新。'
  } catch (e) {
    error.value = e.message || '更新密码失败'
  } finally {
    passwordBusy.value = false
  }
}

const avatarInitial = computed(() => {
  const n = (props.user?.display_name || props.user?.username || '教').trim()
  return n.slice(0, 1).toUpperCase()
})

onMounted(() => {
  loadPreps()
})
</script>

<template>
  <div class="pc-page">
    <section class="card pc-hero">
      <div class="pc-hero-left">
        <div class="pc-avatar">{{ avatarInitial }}</div>
        <div class="pc-identity">
          <div class="pc-name-row">
            <h1>{{ user.display_name || user.username }}</h1>
            <span class="pill pill-blue">{{ profileForm.department || '教师工作空间' }}</span>
            <span class="pill pill-slate num">@{{ user.username }}</span>
          </div>
          <p class="card-sub">
            当前生效课程：<b>{{ activeCourse?.name || '尚未创建课程' }}</b>
            <template v-if="activeCourse">
              · {{ activeCourse.semester }}
              <template v-if="activeCourse.meta.weekLabel"> · {{ activeCourse.meta.weekLabel }}</template>
            </template>
          </p>
        </div>
      </div>

      <div class="pc-hero-actions">
        <button type="button" class="btn btn-sm" @click="emit('back')">
          <ArrowLeft :size="14" /> 返回工作台
        </button>
        <button type="button" class="btn btn-primary btn-sm" @click="activeTab = 'courses'; openCreateCourse()">
          <Plus :size="14" /> 新建课程
        </button>
        <button type="button" class="btn btn-danger-soft btn-sm" @click="emit('logout')">
          <LogOut :size="14" /> 退出登录
        </button>
      </div>
    </section>

    <div class="pc-nav-row">
      <div class="seg-tabs">
        <button type="button" class="seg-tab" :class="{ active: activeTab === 'courses' }" @click="activeTab = 'courses'">
          我的课程与教学周期（{{ visibleCourses.length }}）
        </button>
        <button type="button" class="seg-tab" :class="{ active: activeTab === 'preps' }" @click="activeTab = 'preps'; loadPreps()">
          讲评备课档案（{{ preps.length }}）
        </button>
        <button type="button" class="seg-tab" :class="{ active: activeTab === 'profile' }" @click="activeTab = 'profile'">
          个人资料与账号安全
        </button>
      </div>
      <span class="card-sub">所有课程、班级与核验记录均按教师账户隔离保存</span>
    </div>

    <div v-if="error" class="alert-box alert-error">
      <span>{{ error }}</span>
      <button class="btn btn-sm" @click="error = ''">关闭</button>
    </div>
    <div v-if="notice" class="alert-box alert-success">
      <span>{{ notice }}</span>
      <button class="btn btn-sm" @click="notice = ''">好的</button>
    </div>

    <div v-if="activeTab === 'courses'" class="pc-section">
      <section v-if="activeCourse" class="card card-pad timeline-card">
        <div class="card-head">
          <h2 class="card-title"><Calendar :size="16" color="#2563eb" /> 当前学期教学周期</h2>
          <button type="button" class="btn btn-soft btn-sm" @click="openEditCourse(activeCourse)">
            <Edit3 :size="13" /> 调整起止时间与周次
          </button>
        </div>
        <div class="tl-grid">
          <div class="tl-stat">
            <span class="card-sub">当前课程</span>
            <strong>{{ activeCourse.name }}</strong>
          </div>
          <div class="tl-stat">
            <span class="card-sub">所属学期</span>
            <strong>{{ activeCourse.semester || '未设置' }}</strong>
          </div>
          <div class="tl-stat">
            <span class="card-sub">起止日期</span>
            <strong class="num">
              {{ activeCourse.meta.start_date || '待设置' }} ~ {{ activeCourse.meta.end_date || '待设置' }}
            </strong>
          </div>
          <div class="tl-stat">
            <span class="card-sub">上课时间备注</span>
            <strong>{{ activeCourse.meta.schedule_note || '未填写' }}</strong>
          </div>
        </div>
        <div v-if="activeCourse.meta.weekLabel" class="tl-prog-wrap">
          <div class="tl-prog-top">
            <span class="card-sub">教学周进度</span>
            <b class="num" style="color:var(--primary)">{{ activeCourse.meta.weekLabel }}</b>
          </div>
          <div class="tl-bar"><div class="tl-fill" :style="{ width: `${activeCourse.meta.progressPct}%` }"></div></div>
        </div>
      </section>

      <div class="section-bar">
        <h2 class="card-title"><BookOpen :size="16" color="#2563eb" /> 全部课程列表</h2>
        <div class="sb-right">
          <label class="chk-inline">
            <input v-model="showArchived" type="checkbox" /> 显示已归档课程
          </label>
          <button type="button" class="btn btn-primary btn-sm" @click="openCreateCourse">
            <Plus :size="14" /> 新建课程
          </button>
        </div>
      </div>

      <div class="course-grid">
        <article
          v-for="course in visibleCourses"
          :key="course.id"
          class="card card-pad course-card"
          :class="{ current: String(course.id) === String(activeCourseId), archived: course.meta.archived }"
        >
          <div class="cc-top">
            <div class="cc-badges">
              <span class="pill pill-blue">{{ course.semester || '学期待定' }}</span>
              <span v-if="String(course.id) === String(activeCourseId)" class="pill pill-green">
                <CheckCircle2 :size="11" /> 当前使用中
              </span>
              <span v-if="course.is_demo" class="pill pill-slate">示范基线</span>
              <span v-if="course.meta.archived" class="pill pill-amber">已归档</span>
            </div>
            <span class="card-sub num">{{ course.id }}</span>
          </div>

          <h3 class="cc-name">{{ course.name }}</h3>
          <p class="cc-desc">{{ course.description || '用于汇集该课程各教学班作业评语与共性错题诊断。' }}</p>

          <div class="cc-meta-rows">
            <div class="cm-row">
              <Calendar :size="13" />
              <span class="num">
                {{ course.meta.start_date && course.meta.end_date ? `${course.meta.start_date} 至 ${course.meta.end_date}（${course.meta.total_weeks} 周）` : `总计 ${course.meta.total_weeks} 教学周（起止日期待设置）` }}
              </span>
            </div>
            <div class="cm-row">
              <Clock :size="13" />
              <span>{{ course.meta.schedule_note || '未填写固定上课时间' }}</span>
            </div>
          </div>

          <div class="cc-foot">
            <button
              v-if="String(course.id) !== String(activeCourseId)"
              type="button"
              class="btn btn-soft btn-sm"
              @click="emit('select-course', String(course.id))"
            >
              <Check :size="13" /> 切换到此课程
            </button>
            <span v-else class="card-sub" style="color:var(--green);font-weight:600">已在工作台生效</span>
            <div class="cc-foot-ops">
              <button type="button" class="btn btn-sm" @click="openEditCourse(course)">
                <Edit3 :size="13" /> 编辑
              </button>
              <button
                v-if="!course.is_demo"
                type="button"
                class="btn btn-sm"
                @click="toggleArchiveCourse(course)"
              >
                <Archive :size="13" /> {{ course.meta.archived ? '恢复' : '归档' }}
              </button>
            </div>
          </div>
        </article>

        <button type="button" class="course-add-tile" @click="openCreateCourse">
          <Plus :size="24" />
          <strong>新建一门课程</strong>
          <span>配置新学期、教学周次与专属班级评语空间</span>
        </button>
      </div>
    </div>

    <div v-else-if="activeTab === 'preps'" class="pc-section">
      <section class="card card-pad">
        <div class="card-head">
          <div>
            <h2 class="card-title"><Sparkles :size="16" color="#2563eb" /> 已保存讲评备课单档案</h2>
            <div class="card-sub">每次从诊断看板或工作台保存的讲评快照都会留存在这里，支持随时回看与再导出</div>
          </div>
          <div class="prep-toolbar">
            <div class="seg-tabs">
              <button type="button" class="seg-tab" :class="{ active: prepScopeCourse === 'all' }" @click="prepScopeCourse = 'all'; loadPreps()">全部课程</button>
              <button type="button" class="seg-tab" :class="{ active: prepScopeCourse === 'current' }" @click="prepScopeCourse = 'current'; loadPreps()">仅当前课程</button>
            </div>
            <div class="search-wrap">
              <Search :size="13" class="search-ico" />
              <input v-model="prepSearch" class="input input-sm search-input" placeholder="搜索备课单标题、范围或备注…" />
            </div>
          </div>
        </div>

        <div v-if="prepsLoading" class="empty-box">正在加载讲评备课单档案…</div>
        <div v-else-if="!filteredPreps.length" class="empty-box">
          暂无已保存的讲评备课单。点击顶部「讲评备课单」并点击「保存快照」后即可归档到这里。
        </div>
        <div v-else class="prep-archive-list">
          <article v-for="snap in filteredPreps" :key="snap.id" class="prep-arc-card">
            <div class="pa-head">
              <div class="pa-title-wrap">
                <span class="pill pill-blue num">{{ snap.id }}</span>
                <h3>{{ snap.title }}</h3>
                <span class="pill" :class="snap.contains_unverified ? 'pill-amber' : 'pill-green'">
                  {{ snap.caliber_label || (snap.contains_unverified ? '含未核验预测' : '仅已核验') }}
                </span>
              </div>
              <div class="pa-ops">
                <span class="card-sub num">{{ formatDateTime(snap.created_at) }}</span>
                <button type="button" class="btn btn-sm" @click="expandedPrepId = expandedPrepId === snap.id ? '' : snap.id">
                  <FileText :size="13" /> {{ expandedPrepId === snap.id ? '收起内容' : '查看详情' }}
                </button>
                <button type="button" class="btn btn-sm" @click="printPrepSnapshot(snap)">
                  <Printer :size="13" /> 打印
                </button>
                <button type="button" class="btn btn-soft btn-sm" @click="downloadPrepMarkdown(snap)">
                  <Download :size="13" /> Markdown
                </button>
              </div>
            </div>
            <div class="pa-meta">
              <span><Layers :size="12" /> 范围：{{ snap.scope_label }}</span>
              <span class="num">包含 {{ snap.snapshot?.weak_points?.length || 0 }} 个重点知识点 · {{ snap.snapshot?.cases?.length || 0 }} 条脱敏案例</span>
            </div>
            <p v-if="snap.teacher_note" class="pa-note">{{ snap.teacher_note }}</p>

            <div v-if="expandedPrepId === snap.id" class="pa-detail">
              <div class="pa-kp-tags">
                <span
                  v-for="pt in snap.snapshot?.weak_points || []"
                  :key="`${pt.module}-${pt.knowledge}`"
                  class="pill pill-slate num"
                >
                  {{ pt.module }} · {{ pt.knowledge }}（{{ pt.students }}人 / {{ pt.rate }}%）
                </span>
              </div>
              <div v-if="snap.snapshot?.cases?.length" class="pa-cases">
                <div v-for="c in snap.snapshot.cases" :key="c.record_id" class="pa-case-quote">
                  <b>{{ c.record_id }}</b>：{{ c.text }}
                </div>
              </div>
            </div>
          </article>
        </div>
      </section>
    </div>

    <div v-else class="pc-profile-grid">
      <section class="card card-pad">
        <div class="card-head">
          <h2 class="card-title"><UserRound :size="16" color="#2563eb" /> 教师基本资料与教研偏好</h2>
        </div>
        <form class="pc-form" @submit.prevent="saveProfile">
          <div class="form-grid-2">
            <label class="f-field">
              <span>教师姓名 *</span>
              <input v-model.trim="profileForm.display_name" class="input" required maxlength="80" />
            </label>
            <label class="f-field">
              <span>所属教研室 / 院系</span>
              <input v-model.trim="profileForm.department" class="input" placeholder="如：计算机基础教研室" />
            </label>
          </div>
          <div class="form-grid-2">
            <label class="f-field">
              <span>联系邮箱</span>
              <input v-model.trim="profileForm.email" class="input" type="email" placeholder="teacher@university.edu.cn" />
            </label>
            <label class="f-field">
              <span>默认诊断统计口径</span>
              <select v-model="profileForm.default_caliber" class="select">
                <option value="predicted">当前采用结果预测（含未核验辅助参考）</option>
                <option value="verified_only">仅已完成人工核验（严谨统计口径）</option>
              </select>
            </label>
          </div>
          <div class="pc-form-foot">
            <button type="submit" class="btn btn-primary" :disabled="profileBusy">
              {{ profileBusy ? '保存中…' : '保存资料与偏好' }}
            </button>
          </div>
        </form>
      </section>

      <div class="pc-side-col">
        <section class="card card-pad">
          <div class="card-head">
            <h2 class="card-title"><KeyRound :size="16" color="#2563eb" /> 修改登录密码</h2>
          </div>
          <form class="pc-form" @submit.prevent="savePassword">
            <label class="f-field">
              <span>当前密码</span>
              <input v-model="passwordForm.current_password" class="input" type="password" autocomplete="current-password" required />
            </label>
            <label class="f-field">
              <span>新密码（至少 8 位）</span>
              <input v-model="passwordForm.new_password" class="input" type="password" autocomplete="new-password" minlength="8" required />
            </label>
            <div class="pc-form-foot">
              <button type="submit" class="btn btn-soft" :disabled="passwordBusy">
                {{ passwordBusy ? '更新中…' : '更新密码' }}
              </button>
            </div>
          </form>
        </section>

        <section class="card card-pad">
          <div class="card-head">
            <h2 class="card-title"><ShieldCheck :size="16" color="#059669" /> 环境与隐私安全说明</h2>
          </div>
          <div class="env-rows">
            <div class="env-row">
              <span>本地分析服务</span>
              <span class="pill" :class="apiOnline ? 'pill-green' : 'pill-red'">{{ apiOnline ? '连接正常' : '未连接' }}</span>
            </div>
            <div class="env-row">
              <span>大模型 API 密钥托管</span>
              <span class="pill pill-slate">仅服务端环境变量读取</span>
            </div>
            <div class="env-row">
              <span>评语脱敏与数据隔离</span>
              <span class="pill pill-blue">按教师账号独立隔离</span>
            </div>
          </div>
        </section>
      </div>
    </div>

    <div v-if="showCourseForm" class="drawer-backdrop" @click.self="showCourseForm = false">
      <aside class="drawer-panel" style="width:min(540px, 95vw)" role="dialog" aria-label="课程与教学周期设置">
        <div class="drawer-head">
          <h2>{{ editingCourseId ? '编辑课程与教学周期' : '新建课程' }}</h2>
          <button type="button" class="btn btn-icon" @click="showCourseForm = false"><X :size="16" /></button>
        </div>
        <form class="drawer-body pc-form" @submit.prevent="submitCourse">
          <div class="form-grid-2">
            <label class="f-field">
              <span>课程名称 *</span>
              <input v-model.trim="courseForm.name" class="input" placeholder="如：大学计算机基础" required />
            </label>
            <label class="f-field">
              <span>所属学期 *</span>
              <input v-model.trim="courseForm.semester" class="input" placeholder="如：2026秋季学期" required />
            </label>
          </div>
          <div class="form-grid-3">
            <label class="f-field">
              <span>开课日期</span>
              <input v-model="courseForm.start_date" class="input" type="date" />
            </label>
            <label class="f-field">
              <span>结课日期</span>
              <input v-model="courseForm.end_date" class="input" type="date" />
            </label>
            <label class="f-field">
              <span>总教学周数</span>
              <input v-model.number="courseForm.total_weeks" class="input num" type="number" min="1" max="30" />
            </label>
          </div>
          <label class="f-field">
            <span>常规上课时间 / 机房节次（可选）</span>
            <input v-model.trim="courseForm.schedule_note" class="input" placeholder="如：周四 3–4 节 · 公共机房 B204" />
          </label>
          <label class="f-field">
            <span>课程简介与教学目标（可选）</span>
            <textarea v-model.trim="courseForm.description" class="textarea" rows="3" placeholder="记录本学期重点模块、考核安排或实验说明…"></textarea>
          </label>
          <div class="drawer-foot" style="margin:12px -20px -18px">
            <button type="button" class="btn" @click="showCourseForm = false">取消</button>
            <button type="submit" class="btn btn-primary" :disabled="courseBusy">
              {{ courseBusy ? '保存中…' : editingCourseId ? '保存课程更改' : '创建课程' }}
            </button>
          </div>
        </form>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.pc-page { display: flex; flex-direction: column; gap: 16px; }

.pc-hero {
  padding: 18px 20px; display: flex; align-items: center; justify-content: space-between;
  gap: 16px; flex-wrap: wrap;
  background: linear-gradient(125deg, #ffffff 0%, #eff6ff 65%, #ecfeff 100%);
  border-color: #d5e4f8;
}
.pc-hero-left { display: flex; align-items: center; gap: 14px; min-width: 0; }
.pc-avatar {
  width: 52px; height: 52px; border-radius: 14px; flex: none;
  background: linear-gradient(135deg, #2563eb, #0ea5e9); color: #fff;
  display: grid; place-items: center; font-size: 20px; font-weight: 800;
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.22);
}
.pc-identity { min-width: 0; }
.pc-name-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 4px; }
.pc-name-row h1 { margin: 0; font-size: 19px; font-weight: 800; color: var(--ink); }
.pc-hero-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

.pc-nav-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.pc-section { display: flex; flex-direction: column; gap: 14px; }

.timeline-card { border-left: 3px solid var(--primary); }
.tl-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.tl-stat { background: var(--surface-subtle); border: 1px solid #edf2f8; border-radius: 8px; padding: 10px 12px; }
.tl-stat strong { display: block; margin-top: 3px; font-size: 14px; color: var(--ink); }
.tl-prog-wrap { margin-top: 12px; }
.tl-prog-top { display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 5px; }
.tl-bar { height: 7px; border-radius: 999px; background: #e8eff8; overflow: hidden; }
.tl-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, #2563eb, #14b8a6); transition: width 0.3s ease; }

.section-bar { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.sb-right { display: flex; align-items: center; gap: 12px; }
.chk-inline { display: inline-flex; align-items: center; gap: 6px; font-size: 12.5px; color: var(--ink-2); cursor: pointer; }

.course-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.course-card { display: flex; flex-direction: column; gap: 10px; transition: border-color 0.15s, box-shadow 0.15s; }
.course-card.current { border-color: #93c5fd; box-shadow: 0 4px 16px rgba(37, 99, 235, 0.08); }
.course-card.archived { opacity: 0.72; }
.cc-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.cc-badges { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; }
.cc-name { margin: 0; font-size: 16px; font-weight: 700; color: var(--ink); }
.cc-desc { margin: 0; font-size: 12.5px; color: var(--muted); line-height: 1.55; min-height: 38px; }
.cc-meta-rows { display: flex; flex-direction: column; gap: 5px; padding: 9px 10px; background: var(--surface-subtle); border-radius: 7px; font-size: 12px; color: var(--ink-2); }
.cm-row { display: flex; align-items: center; gap: 6px; }
.cm-row svg { flex: none; color: var(--muted); }
.cc-foot { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding-top: 8px; border-top: 1px solid var(--border); margin-top: auto; }
.cc-foot-ops { display: flex; gap: 6px; }

.course-add-tile {
  border: 1.5px dashed #bfd5f5; border-radius: var(--radius); background: #f8fbff;
  color: var(--primary); padding: 28px 18px; display: flex; flex-direction: column;
  align-items: center; justify-content: center; gap: 6px; text-align: center;
  transition: background 0.15s, border-color 0.15s;
}
.course-add-tile:hover { background: #eff6ff; border-color: var(--primary); }
.course-add-tile strong { font-size: 14.5px; }
.course-add-tile span { font-size: 12px; color: var(--muted); }

.prep-toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.search-wrap { position: relative; min-width: 210px; }
.search-ico { position: absolute; left: 9px; top: 50%; transform: translateY(-50%); color: var(--muted); pointer-events: none; }
.search-input { width: 100%; padding-left: 28px; }
.prep-archive-list { display: flex; flex-direction: column; gap: 10px; }
.prep-arc-card { border: 1px solid var(--border); border-radius: 9px; padding: 13px 15px; background: #fff; display: flex; flex-direction: column; gap: 8px; }
.pa-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.pa-title-wrap { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.pa-title-wrap h3 { margin: 0; font-size: 14.5px; font-weight: 700; color: var(--ink); }
.pa-ops { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.pa-meta { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; font-size: 12px; color: var(--muted); }
.pa-meta span { display: inline-flex; align-items: center; gap: 4px; }
.pa-note { margin: 0; font-size: 12.5px; color: var(--ink-2); background: var(--surface-subtle); padding: 7px 10px; border-radius: 6px; }
.pa-detail { padding-top: 8px; border-top: 1px dashed var(--border); display: flex; flex-direction: column; gap: 8px; }
.pa-kp-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.pa-cases { display: flex; flex-direction: column; gap: 6px; }
.pa-case-quote { font-size: 12px; color: var(--ink-2); padding: 7px 10px; border-left: 3px solid var(--primary); background: #f8fbff; border-radius: 0 6px 6px 0; }

.pc-profile-grid { display: grid; grid-template-columns: 1.25fr 1fr; gap: 16px; align-items: start; }
.pc-side-col { display: flex; flex-direction: column; gap: 16px; }
.pc-form { display: flex; flex-direction: column; gap: 14px; }
.form-grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.form-grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.f-field { display: flex; flex-direction: column; gap: 5px; font-size: 12px; font-weight: 600; color: var(--ink-2); }
.f-field .input, .f-field .select, .f-field .textarea { width: 100%; }
.pc-form-foot { display: flex; justify-content: flex-end; }
.env-rows { display: flex; flex-direction: column; gap: 10px; }
.env-row { display: flex; align-items: center; justify-content: space-between; font-size: 13px; color: var(--ink-2); padding: 6px 0; border-bottom: 1px solid #eef2f8; }
.env-row:last-child { border-bottom: none; }

@media (max-width: 1120px) {
  .course-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .tl-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pc-profile-grid { grid-template-columns: 1fr; }
}
@media (max-width: 640px) {
  .course-grid, .tl-grid, .form-grid-2, .form-grid-3 { grid-template-columns: 1fr; }
}
</style>
