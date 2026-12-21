<script setup>
import { computed, onMounted, ref } from 'vue'
import {
  LayoutDashboard, BarChart3, FolderKanban, ClipboardCheck, BookOpen,
  FlaskConical, GraduationCap, PanelLeftClose, PanelLeftOpen, Menu,
  Sparkles, RefreshCw
} from 'lucide-vue-next'

import WorkbenchHome from './pages/WorkbenchHome.vue'
import DiagnosticsBoard from './pages/DiagnosticsBoard.vue'
import ClassesComments from './pages/ClassesComments.vue'
import ReviewWorkbench from './pages/ReviewWorkbench.vue'
import TaxonomyLibrary from './pages/TaxonomyLibrary.vue'
import MethodExperimentHub from './pages/MethodExperimentHub.vue'
import StudentDrawer from './components/StudentDrawer.vue'
import LessonPrepDrawer from './components/LessonPrepDrawer.vue'

const API_BASE = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:5000/api'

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
const collapsed = ref(false)
const mobileOpen = ref(false)
const apiOnline = ref(true)
const refreshKey = ref(0)

// Cross-page navigation context
const diagParams = ref({})
const reviewRecordId = ref('')
const importTrigger = ref(0)

// Shared Drawers
const activeStudentId = ref('')
const prepOpen = ref(false)
const prepScope = ref('全部教学班 · 全部模块')
const prepWeakPoints = ref([])

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) }
  if (opts.body && !(opts.body instanceof FormData) && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json'
  }
  let res
  try {
    res = await fetch(`${API_BASE}${path}`, { ...opts, headers })
    apiOnline.value = true
  } catch {
    apiOnline.value = false
    throw new Error('无法连接本地分析服务，请确认后端已启动。')
  }
  const ct = res.headers.get('content-type') || ''
  const data = ct.includes('application/json') ? await res.json() : await res.text()
  if (!res.ok) {
    throw new Error(typeof data === 'object' ? (data.error || `请求失败 (${res.status})`) : `请求失败 (${res.status})`)
  }
  return data
}

async function checkHealth() {
  try {
    await api('/health')
    apiOnline.value = true
  } catch {
    apiOnline.value = false
  }
}

onMounted(checkHealth)

const activeMeta = computed(() => allNav.find(x => x.id === page.value) || teacherNav[0])

function goPage(id) {
  page.value = id
  mobileOpen.value = false
}

function handleNavigate(payload) {
  if (!payload?.page) return
  if (payload.page === 'diagnostics') {
    diagParams.value = { ...(payload.params || {}), _t: Date.now() }
  } else if (payload.page === 'review' && payload.params?.record_id) {
    reviewRecordId.value = payload.params.record_id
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
  if (payload?.weakPoints?.length) {
    prepScope.value = payload.scopeLabel || '当前诊断范围'
    prepWeakPoints.value = payload.weakPoints
  } else {
    prepScope.value = '全部教学班 · 全部模块'
    try {
      const home = await api('/workspace/home')
      prepWeakPoints.value = home.rankings?.ALL || []
    } catch {
      prepWeakPoints.value = []
    }
  }
  prepOpen.value = true
}

function forceRefresh() {
  checkHealth()
  refreshKey.value += 1
}
</script>

<template>
  <div class="app-shell">
    <div class="mobile-backdrop" :class="{ show: mobileOpen }" @click="mobileOpen = false"></div>

    <!-- Collapsible Light-Blue Academic Sidebar -->
    <aside class="sidebar" :class="{ collapsed, 'mobile-open': mobileOpen }">
      <div class="sidebar-brand">
        <div class="brand-logo"><GraduationCap :size="19" /></div>
        <div class="brand-text">
          <strong>评语智能分析</strong>
          <span>大学计算机基础 · 教研台</span>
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
        </div>
        <div class="topbar-right">
          <span class="status-dot-pill" :class="{ offline: !apiOnline }">
            <span class="dot"></span>
            <span class="hide-xs">{{ apiOnline ? '本地服务正常' : '服务未连接' }}</span>
          </span>
          <button type="button" class="btn btn-soft btn-sm hide-xs" @click="openPrepSheet()">
            <Sparkles :size="14" /> 讲评备课单
          </button>
          <button type="button" class="btn btn-icon btn-sm" title="刷新当前视图" @click="forceRefresh">
            <RefreshCw :size="14" />
          </button>
        </div>
      </header>

      <main class="page-body">
        <WorkbenchHome
          v-if="page === 'home'"
          :key="`home-${refreshKey}`"
          :api="api"
          @navigate="handleNavigate"
          @open-prep="openPrepSheet"
          @open-import="openImportFromHome"
        />
        <DiagnosticsBoard
          v-else-if="page === 'diagnostics'"
          :key="`diag-${refreshKey}`"
          :api="api"
          :initial-params="diagParams"
          @open-student="id => activeStudentId = id"
          @open-review="openReview"
          @open-prep="openPrepSheet"
        />
        <ClassesComments
          v-else-if="page === 'classes'"
          :key="`cls-${refreshKey}`"
          :api="api"
          :open-import-trigger="importTrigger"
          @open-student="id => activeStudentId = id"
          @open-review="openReview"
        />
        <ReviewWorkbench
          v-else-if="page === 'review'"
          :key="`rev-${refreshKey}`"
          :api="api"
          :initial-record-id="reviewRecordId"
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
      :api="api"
      @close="prepOpen = false"
    />
  </div>
</template>
