<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  LayoutDashboard, BarChart3, FolderKanban, ClipboardCheck, BookOpen,
  FlaskConical, PanelLeftClose, PanelLeftOpen, Menu,
  Sparkles, RefreshCw, ChevronDown, LogOut, Bell, UserRound, Calendar, FileText
} from 'lucide-vue-next'

import LoginView from './components/LoginView.vue'
import WorkbenchHome from './pages/WorkbenchHome.vue'
import DiagnosticsBoard from './pages/DiagnosticsBoard.vue'
import ClassesComments from './pages/ClassesComments.vue'
import ReviewWorkbench from './pages/ReviewWorkbench.vue'
import TaxonomyLibrary from './pages/TaxonomyLibrary.vue'
import MethodExperimentHub from './pages/MethodExperimentHub.vue'
import PersonalCenter from './pages/PersonalCenter.vue'
import StudentDrawer from './components/StudentDrawer.vue'
import LessonPrepDrawer from './components/LessonPrepDrawer.vue'
import { getCourseMeta } from './utils/format'

const API_BASE = import.meta.env.VITE_API_BASE || `${window.location.protocol}//${window.location.hostname}:5057/api`

const teacherNav = [
  { id: 'home', label: '教学工作台', icon: LayoutDashboard, group: '教学工作台' },
  { id: 'diagnostics', label: '教学诊断看板', icon: BarChart3, group: '教学工作台' },
  { id: 'classes', label: '班级与评语管理', icon: FolderKanban, group: '教学工作台' },
  { id: 'review', label: '抽取核验台', icon: ClipboardCheck, group: '教学工作台' },
  { id: 'taxonomy', label: '课程知识点库', icon: BookOpen, group: '教学工作台' },
]
const researchNav = [
  { id: 'lab', label: '多方法实验台', icon: FlaskConical, group: '研究与实验' },
]
const allNav = [...teacherNav, ...researchNav]

const page = ref('home')
const lastMainPage = ref('home')
const personalTab = ref('courses')
const collapsed = ref(false)
const mobileOpen = ref(false)
const apiOnline = ref(true)
const refreshKey = ref(0)
const lastSync = ref('')
const user = ref(null)
const authLoading = ref(true)
const authError = ref('')
const courses = ref([])
const courseId = ref('')
const workspaceLoading = ref(false)
const workspaceError = ref('')
const activeRequests = ref(0)
const taskStatus = ref({ pending: 0, failed: 0 })

// Topbar popovers
const userMenuOpen = ref(false)
const taskPopoverOpen = ref(false)
const topbarRightRef = ref(null)

const selectedCourse = computed(() => courses.value.find(course => String(course.id) === courseId.value) || null)
const selectedCourseMeta = computed(() => getCourseMeta(selectedCourse.value))
const teacherName = computed(() => user.value?.display_name || user.value?.username || '教师账户')
const teacherInitial = computed(() => teacherName.value.trim().slice(0, 1).toUpperCase() || '教')
const taskAlertCount = computed(() => (taskStatus.value?.failed || 0) + (taskStatus.value?.pending || 0))

// Cross-page navigation context
const diagParams = ref({})
const reviewRecordId = ref('')
const importTrigger = ref(0)

// Shared Drawers
const activeStudentId = ref('')
const prepOpen = ref(false)
const prepScope = ref('全部教学班 · 全部模块')
const prepWeakPoints = ref([])
const prepCaliber = ref('predicted')

function clearSession() {
  user.value = null
  lastSync.value = ''
  sessionStorage.removeItem('jiaoyantai_token')
  courses.value = []
  taskStatus.value = { pending: 0, failed: 0 }
  courseId.value = ''
  activeStudentId.value = ''
  prepOpen.value = false
  userMenuOpen.value = false
  taskPopoverOpen.value = false
  mobileOpen.value = false
  diagParams.value = {}
  reviewRecordId.value = ''
  importTrigger.value = 0
  page.value = 'home'
}

async function api(path, opts = {}) {
  const headers = new Headers(opts.headers || {})
  const token = sessionStorage.getItem('jiaoyantai_token')
  if (token && !headers.has('Authorization')) headers.set('Authorization', `Bearer ${token}`)
  if (opts.body && !(opts.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const url = new URL(`${API_BASE}${path}`, window.location.origin)
  if ((!opts.method || opts.method.toUpperCase() === 'GET') && courseId.value && !path.startsWith('/auth/') && path !== '/health' && path !== '/workspace/courses') {
    if (!url.searchParams.has('course_id')) url.searchParams.set('course_id', courseId.value)
  }
  activeRequests.value += 1
  try {
    let res
    try {
      res = await fetch(url, { ...opts, headers, credentials: 'include' })
      apiOnline.value = true
    } catch {
      apiOnline.value = false
      throw new Error('无法连接分析服务，请确认后端已启动。')
    }
    if (res.status === 401) clearSession()
    if (res.ok && opts.responseType === 'blob') return await res.blob()
    const ct = res.headers.get('content-type') || ''
    const data = ct.includes('application/json') ? await res.json() : await res.text()
    if (!res.ok) {
      throw new Error(typeof data === 'object' && data ? (data.error || data.message || `请求失败 (${res.status})`) : `请求失败 (${res.status})`)
    }
    if (path.startsWith('/auth/') && data?.token) sessionStorage.setItem('jiaoyantai_token', data.token)
    if (path !== '/health' && !path.startsWith('/auth/')) {
      lastSync.value = new Date().toLocaleString('zh-CN', { hour12: false })
    }
    return data
  } finally {
    activeRequests.value -= 1
  }
}

async function loadCourses(preferId = '') {
  workspaceLoading.value = true
  workspaceError.value = ''
  try {
    const result = await api('/workspace/courses')
    courses.value = Array.isArray(result) ? result : (result.courses || [])
    if (preferId && courses.value.some(c => String(c.id) === String(preferId))) {
      courseId.value = String(preferId)
    } else if (!courses.value.some(course => String(course.id) === courseId.value)) {
      courseId.value = courses.value.length ? String(courses.value[0].id) : ''
    }
  } catch (e) {
    workspaceError.value = e.message
  } finally {
    workspaceLoading.value = false
  }
}

async function startSession(result) {
  user.value = result.user || result
  authError.value = ''
  await loadCourses()
  refreshKey.value += 1
}

async function restoreSession() {
  authLoading.value = true
  authError.value = ''
  try {
    const result = await api('/auth/me')
    if (result.user === null || result.authenticated === false) clearSession()
    else await startSession(result)
  } catch (e) {
    authError.value = e.message
  } finally {
    authLoading.value = false
  }
}

function changeCourse(nextId = null) {
  if (typeof nextId === 'string') courseId.value = nextId
  taskStatus.value = { pending: 0, failed: 0 }
  diagParams.value = {}
  reviewRecordId.value = ''
  activeStudentId.value = ''
  prepOpen.value = false
  refreshKey.value += 1
}

function openPersonal(tab = 'courses') {
  if (page.value !== 'personal') lastMainPage.value = page.value
  personalTab.value = tab
  page.value = 'personal'
  userMenuOpen.value = false
  taskPopoverOpen.value = false
  mobileOpen.value = false
}

async function handleCoursesUpdated(newCourseId = '') {
  await loadCourses(newCourseId)
  refreshKey.value += 1
}

async function logout() {
  userMenuOpen.value = false
  try {
    await api('/auth/logout', { method: 'POST' })
  } catch {
    // Ignore logout errors and clear local session
  } finally {
    clearSession()
  }
}

function handleDocumentClick(e) {
  if (!topbarRightRef.value?.contains(e.target)) {
    userMenuOpen.value = false
    taskPopoverOpen.value = false
  }
}

onMounted(() => {
  restoreSession()
  document.addEventListener('click', handleDocumentClick)
})
onBeforeUnmount(() => {
  document.removeEventListener('click', handleDocumentClick)
})

const activeMeta = computed(() => {
  if (page.value === 'personal') return { id: 'personal', label: '个人与课程中心', group: '我的工作空间' }
  return allNav.find(x => x.id === page.value) || teacherNav[0]
})

function goPage(id) {
  if (id !== 'personal') lastMainPage.value = id
  page.value = id
  mobileOpen.value = false
  userMenuOpen.value = false
  taskPopoverOpen.value = false
}

function handleNavigate(payload) {
  if (!payload?.page) return
  if (payload.page === 'diagnostics') {
    diagParams.value = { ...(payload.params || {}), _t: Date.now() }
  } else if (payload.page === 'review' && payload.params?.record_id) {
    reviewRecordId.value = payload.params.record_id
  } else if (payload.page === 'personal') {
    openPersonal(payload.params?.tab || 'courses')
    return
  }
  goPage(payload.page)
}

function openReview(recordId) {
  reviewRecordId.value = recordId
  goPage('review')
}

function openImportFromHome() {
  goPage('classes')
  importTrigger.value += 1
}

async function openPrepSheet(payload = null) {
  prepCaliber.value = payload?.caliber || 'predicted'
  if (Array.isArray(payload?.weakPoints)) {
    prepScope.value = payload.scopeLabel || '当前诊断范围'
    prepWeakPoints.value = payload.weakPoints
  } else {
    prepScope.value = `${selectedCourse.value?.name || '当前课程'} · 全部模块`
    try {
      const home = await api('/workspace/home')
      prepWeakPoints.value = home.rankings?.ALL || []
    } catch {
      prepWeakPoints.value = []
    }
  }
  prepOpen.value = true
}

async function forceRefresh() {
  await loadCourses()
  refreshKey.value += 1
}
</script>

<template>
  <div v-if="authLoading" class="auth-screen" role="status">
    <div class="card card-pad auth-loading">正在确认教师账户…</div>
  </div>
  <LoginView v-else-if="!user" :api="api" :initial-error="authError" @authenticated="startSession" />
  <div v-else class="app-shell">
    <div class="mobile-backdrop" :class="{ show: mobileOpen }" @click="mobileOpen = false"></div>

    <!-- Collapsible Light-Blue Academic Sidebar (6 core entries preserved) -->
    <aside class="sidebar" :class="{ collapsed, 'mobile-open': mobileOpen }">
      <div class="sidebar-brand">
        <img class="brand-logo" src="/brand/jiaoyantai-128.png" alt="" width="36" height="36" />
        <div class="brand-text">
          <strong>教研台</strong>
          <span>作业评语 · 教学分析</span>
        </div>
      </div>

      <nav class="sidebar-nav" aria-label="主导航">
        <div class="nav-group-label">教学工作台</div>
        <button
          v-for="item in teacherNav"
          :key="item.id"
          type="button"
          class="nav-btn"
          :class="{ active: page === item.id }"
          :title="collapsed ? item.label : ''"
          @click="goPage(item.id)"
        >
          <component :is="item.icon" :size="18" />
          <span class="nav-label">{{ item.label }}</span>
        </button>

        <div class="nav-divider"></div>
        <div class="nav-group-label">研究与实验</div>
        <button
          v-for="item in researchNav"
          :key="item.id"
          type="button"
          class="nav-btn"
          :class="{ active: page === item.id }"
          :title="collapsed ? item.label : ''"
          @click="goPage(item.id)"
        >
          <component :is="item.icon" :size="18" />
          <span class="nav-label">{{ item.label }}</span>
        </button>
      </nav>

      <div class="sidebar-footer">
        <div class="sidebar-meta">
          <div>本地脱敏教研环境</div>
          <div>隐私保护 · 留痕可追溯</div>
        </div>
        <button
          type="button"
          class="collapse-btn"
          :title="collapsed ? '展开侧栏' : '收起侧栏'"
          @click="collapsed = !collapsed"
        >
          <component :is="collapsed ? PanelLeftOpen : PanelLeftClose" :size="16" />
        </button>
      </div>
    </aside>

    <!-- Main Area -->
    <div class="main-area" :class="{ collapsed }">
      <header class="topbar">
        <div class="topbar-left">
          <button type="button" class="mobile-menu-btn" aria-label="打开导航" @click="mobileOpen = !mobileOpen">
            <Menu :size="18" />
          </button>
          <div class="breadcrumb">
            <span class="hide-xs">{{ activeMeta.group }} /</span>
            <strong>{{ activeMeta.label }}</strong>
          </div>
          <div class="topbar-course-pill hide-sm">
            <label class="course-picker">
              <span class="sr-only">当前课程</span>
              <select v-model="courseId" class="course-select-bare" :disabled="workspaceLoading || !courses.length" @change="changeCourse()">
                <option v-if="!courses.length" value="">{{ workspaceLoading ? '加载课程中…' : '暂无课程' }}</option>
                <option v-for="course in courses" :key="course.id" :value="String(course.id)">
                  {{ course.name || course.course_name }}{{ course.semester ? ` · ${course.semester}` : '' }}
                </option>
              </select>
            </label>
            <span v-if="selectedCourseMeta.weekLabel" class="week-tag num">{{ selectedCourseMeta.weekLabel }}</span>
          </div>
        </div>

        <div ref="topbarRightRef" class="topbar-right">
          <button type="button" class="btn btn-soft btn-sm hide-xs" @click="openPrepSheet()">
            <Sparkles :size="14" /> 讲评备课单
          </button>

          <!-- Compact Task Notification Bell -->
          <div class="topbar-pop-wrap">
            <button
              type="button"
              class="btn btn-icon btn-sm topbar-icon-btn"
              title="分析任务与服务状态"
              aria-label="分析任务与服务状态"
              @click="taskPopoverOpen = !taskPopoverOpen; userMenuOpen = false"
            >
              <Bell :size="15" />
              <span v-if="taskStatus.failed" class="badge-dot red"></span>
              <span v-else-if="taskStatus.pending || activeRequests" class="badge-dot blue"></span>
            </button>
            <div v-if="taskPopoverOpen" class="card topbar-popover">
              <div class="tp-head">
                <strong>任务与运行状态</strong>
                <span class="pill" :class="apiOnline ? 'pill-green' : 'pill-red'">{{ apiOnline ? '服务正常' : '服务离线' }}</span>
              </div>
              <div class="tp-rows">
                <div class="tp-row">
                  <span>进行中请求</span>
                  <b class="num">{{ activeRequests }} 项</b>
                </div>
                <div class="tp-row">
                  <span>待分析评语</span>
                  <b class="num">{{ taskStatus.pending || 0 }} 条</b>
                </div>
                <div class="tp-row">
                  <span>分析失败</span>
                  <b class="num" :style="{ color: taskStatus.failed ? 'var(--red)' : 'inherit' }">{{ taskStatus.failed || 0 }} 条</b>
                </div>
              </div>
              <div class="tp-foot">
                <button type="button" class="btn btn-sm" @click="forceRefresh(); taskPopoverOpen = false">
                  <RefreshCw :size="12" /> 刷新数据
                </button>
                <button type="button" class="btn btn-soft btn-sm" @click="goPage('classes')">
                  查看班级与评语
                </button>
              </div>
            </div>
          </div>

          <!-- Plan A Teacher Profile Entry + Quick Dropdown -->
          <div class="topbar-pop-wrap">
            <button
              type="button"
              class="account-pill"
              :class="{ active: page === 'personal' || userMenuOpen }"
              aria-haspopup="menu"
              :aria-expanded="userMenuOpen"
              @click="userMenuOpen = !userMenuOpen; taskPopoverOpen = false"
            >
              <span class="avatar-mini">{{ teacherInitial }}</span>
              <span class="account-name">{{ teacherName }}</span>
              <ChevronDown :size="13" class="account-caret" />
            </button>
            <div v-if="userMenuOpen" class="card user-dropdown" role="menu">
              <div class="ud-head">
                <strong>{{ teacherName }}</strong>
                <span class="card-sub">@{{ user.username }}</span>
              </div>
              <button type="button" class="ud-item" role="menuitem" @click="openPersonal('courses')">
                <Calendar :size="14" /> 我的课程与教学周期
              </button>
              <button type="button" class="ud-item" role="menuitem" @click="openPersonal('preps')">
                <FileText :size="14" /> 讲评备课单档案
              </button>
              <button type="button" class="ud-item" role="menuitem" @click="openPersonal('profile')">
                <UserRound :size="14" /> 个人资料与账号安全
              </button>
              <div class="ud-divider"></div>
              <button type="button" class="ud-item danger" role="menuitem" @click="logout">
                <LogOut :size="14" /> 退出登录
              </button>
            </div>
          </div>
        </div>
      </header>

      <main class="page-body">
        <div v-if="!apiOnline" class="alert-box alert-error" role="alert">
          <span>本地分析服务未连接，请确认后端服务已启动后再试。</span>
          <button class="btn btn-sm" @click="forceRefresh">重新连接</button>
        </div>
        <div v-if="workspaceError" class="alert-box alert-error" role="alert">
          <span>{{ workspaceError }}</span><button class="btn btn-sm" @click="loadCourses()">重新加载课程</button>
        </div>
        <div v-if="workspaceLoading && !courses.length" class="card card-pad empty-box" role="status">正在加载课程范围…</div>
        <template v-else>
          <PersonalCenter
            v-if="page === 'personal'"
            :key="`pc-${personalTab}-${refreshKey}`"
            :api="api"
            :user="user"
            :courses="courses"
            :active-course-id="courseId"
            :api-online="apiOnline"
            :initial-tab="personalTab"
            @select-course="id => { changeCourse(id); goPage('home') }"
            @courses-updated="handleCoursesUpdated"
            @user-updated="u => user = u"
            @logout="logout"
            @open-prep="openPrepSheet()"
            @back="goPage(lastMainPage)"
          />
          <WorkbenchHome
            v-else-if="page === 'home'"
            :key="`home-${refreshKey}`"
            :api="api"
            :course="selectedCourse"
            @navigate="handleNavigate"
            @open-prep="openPrepSheet"
            @open-import="openImportFromHome"
            @task-status="taskStatus = $event"
          />
          <DiagnosticsBoard
            v-else-if="page === 'diagnostics'"
            :key="`diag-${refreshKey}`"
            :api="api"
            :initial-params="diagParams"
            @manage="goPage('classes')"
            @open-student="id => activeStudentId = id"
            @open-review="openReview"
            @open-prep="openPrepSheet"
          />
          <ClassesComments
            v-else-if="page === 'classes'"
            :key="`cls-${refreshKey}`"
            :api="api"
            :courses="courses"
            :active-course="selectedCourse"
            :open-import-trigger="importTrigger"
            @open-student="id => activeStudentId = id"
            @open-review="openReview"
          />
          <ReviewWorkbench
            v-else-if="page === 'review'"
            :key="`rev-${refreshKey}`"
            :api="api"
            :initial-record-id="reviewRecordId"
            @manage="goPage('classes')"
            @open-student="id => activeStudentId = id"
          />
          <TaxonomyLibrary
            v-else-if="page === 'taxonomy'"
            :key="`tax-${refreshKey}`"
            :api="api"
            @open-review="openReview"
          />
          <MethodExperimentHub
            v-else-if="page === 'lab'"
            :key="`lab-${refreshKey}`"
            :api="api"
          />
        </template>
        <footer class="workspace-foot">
          <span v-if="['home', 'diagnostics', 'classes', 'review'].includes(page)">仅统计已导入的评语，预测结果以人工核验为准。</span>
          <span v-if="lastSync" class="num">最近同步 {{ lastSync }}</span>
        </footer>
      </main>
    </div>

    <!-- Global Shared Drawers -->
    <StudentDrawer
      :student-id="activeStudentId"
      :api="api"
      @close="activeStudentId = ''"
      @open-review="openReview"
    />
    <LessonPrepDrawer
      :open="prepOpen"
      :scope-label="prepScope"
      :weak-points="prepWeakPoints"
      :caliber="prepCaliber"
      :course-id="courseId"
      :api="api"
      @browse-cases="prepOpen = false; goPage('review')"
      @close="prepOpen = false"
    />
  </div>
</template>
