<script setup>
import { computed, onMounted, ref } from 'vue'
import {
  FileText, Table2, Presentation, ClipboardCheck, Upload, Sparkles,
  BarChart3, GitCompare, BookOpen, FlaskConical, ArrowRight, ChevronRight,
  Layers, Users, CheckCircle2, AlertTriangle, Calendar, Info
} from 'lucide-vue-next'
import EChartBox from '../components/EChartBox.vue'
import { aggregateNatureDonut, getCourseMeta } from '../utils/format'

const props = defineProps({
  api: { type: Function, required: true },
  course: { type: Object, default: null },
})
const emit = defineEmits(['navigate', 'open-prep', 'open-import', 'task-status'])

const loading = ref(true)
const error = ref('')
const data = ref(null)
const rankTab = ref('ALL')

async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await props.api('/workspace/home')
    if (data.value.task_queue) {
      emit('task-status', {
        pending: data.value.task_queue.pending?.length || 0,
        failed: data.value.task_queue.failed?.length || 0,
      })
    }
  } catch (e) {
    error.value = e.message || '加载教学工作台数据失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)

const kpis = computed(() => data.value?.kpis || {})
const courseMeta = computed(() => getCourseMeta(props.course))
const emptyWorkspace = computed(() => data.value?.empty === true || data.value?.kpis?.comments === 0)
const pendingTasks = computed(() => data.value?.task_queue?.pending || [])
const failedTasks = computed(() => data.value?.task_queue?.failed || [])

const modStyles = {
  Word: { icon: FileText, cls: 'mod-word', label: 'Word 诊断' },
  Excel: { icon: Table2, cls: 'mod-excel', label: 'Excel 诊断' },
  PPT: { icon: Presentation, cls: 'mod-ppt', label: 'PPT 诊断' },
}

const moduleCards = computed(() => (data.value?.module_cards || []).filter(card => modStyles[card.module]))

function modBatches(mod) {
  const found = (data.value?.module_cards || []).find(c => c.module === mod)
  return found ? Number(found.batches || 0) : 0
}

const wordBatches = computed(() => kpis.value.word_batches ?? modBatches('Word'))
const excelBatches = computed(() => kpis.value.excel_batches ?? modBatches('Excel'))
const pptBatches = computed(() => kpis.value.ppt_batches ?? modBatches('PPT'))
const analyzedRecords = computed(() => kpis.value.analyzed_records ?? kpis.value.comments ?? 0)
const verifiedRecords = computed(() => kpis.value.verified_records ?? 0)
const avgIssuesPerComment = computed(() => {
  const c = Number(kpis.value.comments || 0)
  const i = Number(kpis.value.issues || 0)
  return c ? (i / c).toFixed(1) : '0.0'
})
const pendingReviewRecords = computed(() => Math.max(0, Number(kpis.value.comments || 0) - Number(verifiedRecords.value || 0)))
const reviewCardMeta = computed(() => {
  if (kpis.value.high_disagree_count != null && kpis.value.bookmarked_count != null) {
    return `${kpis.value.high_disagree_count} 条高分歧 · ${kpis.value.bookmarked_count} 条收藏`
  }
  return `${pendingReviewRecords.value} 条待核验 · ${analyzedRecords.value} 条已分析`
})

const activeRanking = computed(() => data.value?.rankings?.[rankTab.value] || [])

const donutColors = ['#2563eb', '#0ea5e9', '#14b8a6', '#f59e0b', '#f97316', '#8b5cf6']
const compactDonut = computed(() => aggregateNatureDonut(data.value?.nature_donut || []))
const donutTotal = computed(() => compactDonut.value.reduce((s, x) => s + x.value, 0))

const donutOption = computed(() => {
  const list = compactDonut.value
  const total = donutTotal.value
  return {
    color: donutColors,
    tooltip: { trigger: 'item', formatter: '{b}<br/>问题事项：{c} 项（{d}%）' },
    series: [{
      type: 'pie',
      radius: ['58%', '82%'],
      center: ['50%', '50%'],
      avoidLabelOverlap: true,
      itemStyle: { borderColor: '#fff', borderWidth: 2, borderRadius: 4 },
      label: {
        show: true,
        position: 'center',
        formatter: `{val|${total}}\n{lbl|问题事项总计}`,
        rich: {
          val: { fontSize: 20, fontWeight: 800, color: '#0f172a', lineHeight: 26 },
          lbl: { fontSize: 11, color: '#64748b', lineHeight: 16 },
        },
      },
      emphasis: { scaleSize: 4 },
      data: list.map(x => ({ name: x.name, value: x.value })),
    }],
  }
})

const maxBatchItems = computed(() => {
  const list = data.value?.batch_density || []
  return Math.max(1, ...list.map(b => b.items))
})

const quickTools = [
  { label: '导入表格', icon: Upload, tone: 't-blue', action: () => emit('open-import') },
  { label: '抽取核验', icon: ClipboardCheck, tone: 't-violet', action: () => emit('navigate', { page: 'review' }) },
  { label: '讲评备课单', icon: Sparkles, tone: 't-amber', action: () => emit('open-prep', { scopeLabel: `${data.value?.course_name || '当前课程'} · 全部模块`, weakPoints: data.value?.rankings?.ALL || [] }) },
  { label: '跨班对比', icon: GitCompare, tone: 't-cyan', action: () => emit('navigate', { page: 'diagnostics' }) },
  { label: '知识点库', icon: BookOpen, tone: 't-green', action: () => emit('navigate', { page: 'taxonomy' }) },
  { label: '方法实验台', icon: FlaskConical, tone: 't-orange', action: () => emit('navigate', { page: 'lab' }) },
]

function jumpModule(mod) {
  emit('navigate', { page: 'diagnostics', params: { module: mod } })
}
function jumpKnowledge(item) {
  emit('navigate', { page: 'diagnostics', params: { module: rankTab.value === 'ALL' ? '' : rankTab.value, knowledge: item.knowledge } })
}
function jumpBatch(b) {
  emit('navigate', { page: 'diagnostics', params: { class_id: b.class_id, assignment: b.assignment } })
}
function modBarColor(m) {
  return m === 'Word' ? '#2563eb' : m === 'Excel' ? '#059669' : '#ea580c'
}
</script>

<template>
  <div class="home-page">
    <div v-if="error" class="alert-box alert-error">
      <span>{{ error }}</span>
      <button class="btn btn-sm" @click="load">重试</button>
    </div>
    <div v-else-if="loading && !data" class="card card-pad empty-box">正在加载课程教学态势数据…</div>

    <div v-else-if="data" class="home-grid">
      <!-- Left Main Column -->
      <div class="home-main">
        <!-- Clean Course Status Banner -->
        <section class="course-banner">
          <div class="banner-left">
            <div class="banner-kicker">
              <Layers :size="14" />
              <span class="bk-course">{{ data.course_name || '我的教学工作空间' }} · {{ data.semester || '学期待设置' }}</span>
              <span class="pill pill-blue num">{{ data.class_count ?? 0 }} 个教学班 · {{ data.assignment_count ?? 0 }} 个作业批次</span>
              <button
                v-if="courseMeta.weekLabel"
                type="button"
                class="pill pill-slate num bk-week-btn"
                title="前往个人与课程中心调整教学周期"
                @click="emit('navigate', { page: 'personal', params: { tab: 'courses' } })"
              >
                <Calendar :size="11" /> {{ courseMeta.weekLabel }}
              </button>
            </div>
            <h1 class="banner-title">作业评语智能诊断与讲评备课工作台</h1>
            <p class="banner-desc">
              已聚合 <b class="num">{{ kpis.comments ?? 0 }}</b> 条脱敏评语与 <b class="num">{{ kpis.issues ?? 0 }}</b> 项预测问题，支持按知识点下钻细项、跨班同题对比、追踪反复出错学生并一键生成下节课讲评单。
              <span class="scope-hint" title="预测结果仅覆盖当前课程已导入评语，用于辅助教学分析，需结合人工核验，不推断未提交作业或全体掌握情况。">
                <Info :size="12" /> 口径说明
              </span>
            </p>
          </div>
          <div class="banner-actions">
            <button class="btn btn-primary" @click="emit('open-import')">
              <Upload :size="15" /> 导入评语表格
            </button>
            <button class="btn btn-soft" :disabled="emptyWorkspace" @click="emit('open-prep', { scopeLabel: `${data.course_name || '当前课程'} · 全部模块`, weakPoints: data.rankings?.ALL || [] })">
              <Sparkles :size="15" /> 生成讲评备课单
            </button>
            <button class="btn" @click="emit('navigate', { page: 'diagnostics' })">
              <BarChart3 :size="15" /> 进入诊断看板
            </button>
          </div>
        </section>

        <section v-if="emptyWorkspace" class="card card-pad workspace-empty">
          <Upload :size="26" />
          <h2>从第一批教学评语开始</h2>
          <p>当前课程尚无已导入的评语。先到「班级与评语管理」建立教学班，再上传 Excel / CSV 评语表格自动脱敏入库。</p>
          <button class="btn btn-primary" @click="emit('open-import')">管理班级并导入评语 <ArrowRight :size="15" /></button>
        </section>

        <section v-if="pendingTasks.length || failedTasks.length" class="home-dual" aria-label="任务队列">
          <div v-if="pendingTasks.length" class="card card-pad">
            <h2 class="card-title"><span class="title-dot amber"></span>待分析评语 · {{ pendingTasks.length }} 条</h2>
            <ul class="task-list"><li v-for="task in pendingTasks.slice(0, 4)" :key="task.id"><strong>{{ task.assignment || task.id }}</strong><span>{{ task.status === 'stale' ? '评语已修改，待重分析' : '待执行抽取分析' }}</span></li></ul>
            <button class="btn btn-sm" @click="emit('navigate', { page: 'classes' })">前往批量分析</button>
          </div>
          <div v-if="failedTasks.length" class="card card-pad">
            <h2 class="card-title"><span class="title-dot orange"></span>处理失败 · {{ failedTasks.length }} 条</h2>
            <ul class="task-list"><li v-for="task in failedTasks.slice(0, 4)" :key="task.id"><strong>{{ task.assignment || task.id }}</strong><span>{{ task.error || '请查看失败详情并重试' }}</span></li></ul>
            <button class="btn btn-danger-soft btn-sm" @click="emit('navigate', { page: 'classes' })">查看失败原因</button>
          </div>
        </section>

        <!-- 4 Core Business Module Cards -->
        <section class="module-cards">
          <button
            v-for="mc in moduleCards"
            :key="mc.module"
            type="button"
            class="mod-card"
            :class="modStyles[mc.module].cls"
            @click="jumpModule(mc.module)"
          >
            <div class="mod-top">
              <span class="mod-icon">
                <component :is="modStyles[mc.module].icon" :size="19" />
              </span>
              <span class="mod-arrow"><ChevronRight :size="16" /></span>
            </div>
            <div class="mod-name">{{ modStyles[mc.module].label }}</div>
            <div class="mod-meta num">{{ mc.comments }} 条评语 · {{ mc.batches }} 个批次</div>
            <div class="mod-top-kp">
              <span>高频：</span>
              <b :title="mc.top_knowledge">{{ mc.top_knowledge }}</b>
              <em class="num">({{ mc.top_students }}人)</em>
            </div>
          </button>

          <button type="button" class="mod-card mod-review" @click="emit('navigate', { page: 'review' })">
            <div class="mod-top">
              <span class="mod-icon"><ClipboardCheck :size="19" /></span>
              <span class="mod-arrow"><ChevronRight :size="16" /></span>
            </div>
            <div class="mod-name">待核验审阅队列</div>
            <div class="mod-meta num">{{ reviewCardMeta }}</div>
            <div class="mod-top-kp">
              <span>已核验：</span>
              <b class="num" style="flex:none">{{ kpis.verified_rate ?? 0 }}%</b>
              <em style="margin-left:auto">点击审阅</em>
            </div>
          </button>
        </section>

        <!-- Two-Tier Course KPI Summary (Zero placeholder dashes) -->
        <section class="card card-pad">
          <div class="card-head">
            <h2 class="card-title"><span class="title-dot"></span> 课程批改数据统计</h2>
            <span class="card-sub">统计范围：当前课程已导入脱敏评语 · 预测与人工核验口径独立展示</span>
          </div>
          <div class="kpi-tier-1">
            <div class="kpi-box">
              <div class="kpi-label"><Users :size="13" /> 覆盖匿名学生</div>
              <div class="kpi-val-row">
                <strong class="kpi-val num">{{ kpis.students ?? 0 }}</strong>
                <span class="kpi-unit">人</span>
                <span class="pill pill-blue">{{ data.class_count ?? 0 }} 班</span>
              </div>
            </div>
            <div class="kpi-box">
              <div class="kpi-label"><FileText :size="13" /> 已导入评语</div>
              <div class="kpi-val-row">
                <strong class="kpi-val num">{{ kpis.comments ?? 0 }}</strong>
                <span class="kpi-unit">条</span>
                <span class="pill pill-slate">{{ data.assignment_count ?? 0 }} 批次</span>
              </div>
            </div>
            <div class="kpi-box">
              <div class="kpi-label"><AlertTriangle :size="13" /> 预测问题事项</div>
              <div class="kpi-val-row">
                <strong class="kpi-val num">{{ kpis.issues ?? 0 }}</strong>
                <span class="kpi-unit">项</span>
                <span class="pill pill-amber num">均 {{ avgIssuesPerComment }}/份</span>
              </div>
            </div>
            <div class="kpi-box">
              <div class="kpi-label"><CheckCircle2 :size="13" /> 人工核验覆盖率</div>
              <div class="kpi-val-row">
                <strong class="kpi-val num">{{ kpis.verified_rate ?? 0 }}%</strong>
                <span class="pill pill-green num">{{ kpis.verified_items ?? 0 }} 项已确认</span>
              </div>
            </div>
          </div>
          <div class="kpi-divider"></div>
          <div class="kpi-tier-2">
            <div class="kpi-mini">
              <span>Word 作业批次</span>
              <b class="num">{{ wordBatches }} <small>次</small></b>
            </div>
            <div class="kpi-mini">
              <span>Excel 作业批次</span>
              <b class="num">{{ excelBatches }} <small>次</small></b>
            </div>
            <div class="kpi-mini">
              <span>PPT 作业批次</span>
              <b class="num">{{ pptBatches }} <small>次</small></b>
            </div>
            <div class="kpi-mini">
              <span>已分析覆盖评语</span>
              <b class="num">{{ analyzedRecords }} <small>条</small></b>
            </div>
            <div class="kpi-mini">
              <span>已完成核验评语</span>
              <b class="num">{{ verifiedRecords }} <small>条</small></b>
            </div>
            <div class="kpi-mini">
              <span>稳定身份学生</span>
              <b class="num">{{ kpis.stable_analyzed_students ?? kpis.students ?? 0 }} <small>人</small></b>
            </div>
          </div>
        </section>

        <!-- Bottom Dual Charts: Compact 6-Category Donut + Batch Density -->
        <section class="home-dual">
          <div class="card card-pad">
            <div class="card-head">
              <h2 class="card-title"><span class="title-dot cyan"></span> 错误表现构成总览</h2>
              <span class="card-sub">按可观察偏差类型归类（共 {{ compactDonut.length }} 类）</span>
            </div>
            <div v-if="compactDonut.length" class="donut-layout">
              <div class="donut-chart">
                <EChartBox :option="donutOption" height="210px" />
              </div>
              <div class="donut-legend">
                <div v-for="(item, idx) in compactDonut" :key="item.id" class="legend-row">
                  <span class="lg-dot" :style="{ background: donutColors[idx % donutColors.length] }"></span>
                  <span class="lg-name" :title="item.name">{{ item.name }}</span>
                  <strong class="lg-val num">{{ item.value }}</strong>
                  <span class="lg-pct num">{{ donutTotal ? Math.round((item.value / donutTotal) * 100) : 0 }}%</span>
                </div>
              </div>
            </div>
            <div v-else class="empty-box">暂无预测问题分布</div>
          </div>

          <div class="card card-pad">
            <div class="card-head">
              <h2 class="card-title"><span class="title-dot teal"></span> 各作业批次问题密度</h2>
              <span class="card-sub">点击批次直达诊断看板</span>
            </div>
            <div class="batch-bars">
              <button
                v-for="b in (data.batch_density || []).slice(0, 6)"
                :key="b.assignment"
                type="button"
                class="batch-row"
                @click="jumpBatch(b)"
              >
                <div class="batch-top">
                  <span class="batch-name">
                    <span class="pill" :class="b.module === 'Word' ? 'pill-blue' : b.module === 'Excel' ? 'pill-green' : 'pill-orange'">{{ b.module }}</span>
                    <b>{{ b.assignment }}</b>
                  </span>
                  <span class="batch-nums num">{{ b.items }} 项 · 均 {{ b.avg_items }}/份</span>
                </div>
                <div class="bar-track">
                  <div
                    class="bar-fill"
                    :style="{ width: `${Math.max(8, Math.round((b.items / maxBatchItems) * 100))}%`, background: modBarColor(b.module) }"
                  ></div>
                </div>
              </button>
              <div v-if="!data.batch_density?.length" class="empty-box">导入评语后可查看批次问题密度</div>
            </div>
          </div>
        </section>
      </div>

      <!-- Right Auxiliary Rail -->
      <aside class="home-rail">
        <!-- Quick Teaching Tools Grid -->
        <section class="card card-pad">
          <div class="card-head">
            <h2 class="card-title"><span class="title-dot"></span> 常用教学工具</h2>
          </div>
          <div class="tools-grid">
            <button v-for="t in quickTools" :key="t.label" type="button" class="tool-item" @click="t.action()">
              <span class="tool-tile" :class="t.tone">
                <component :is="t.icon" :size="18" />
              </span>
              <span class="tool-label">{{ t.label }}</span>
            </button>
          </div>
        </section>

        <!-- Top 10 Weak Knowledge Points Ranking -->
        <section class="card card-pad rank-card">
          <div class="card-head">
            <h2 class="card-title"><span class="title-dot amber"></span> 预测薄弱知识点 Top 10</h2>
            <button class="link-btn" @click="emit('navigate', { page: 'diagnostics' })">
              完整诊断 <ArrowRight :size="13" />
            </button>
          </div>
          <div class="seg-tabs rank-tabs">
            <button
              v-for="tab in [['ALL', '全部'], ['Word', 'Word'], ['Excel', 'Excel'], ['PPT', 'PPT']]"
              :key="tab[0]"
              type="button"
              class="seg-tab"
              :class="{ active: rankTab === tab[0] }"
              @click="rankTab = tab[0]"
            >
              {{ tab[1] }}
            </button>
          </div>
          <div class="rank-list">
            <button
              v-for="(item, idx) in activeRanking"
              :key="`${item.module}-${item.knowledge}`"
              type="button"
              class="rank-row"
              @click="jumpKnowledge(item)"
            >
              <span class="rank-no num" :class="idx < 3 ? `top-${idx + 1}` : ''">{{ idx + 1 }}</span>
              <div class="rank-info">
                <div class="rank-name" :title="item.knowledge">{{ item.knowledge }}</div>
                <div class="rank-sub">{{ item.module }} · {{ item.group }}</div>
              </div>
              <div class="rank-stat num">
                <strong>{{ item.students }}人</strong>
                <span>{{ item.rate }}%</span>
              </div>
            </button>
            <div v-if="!activeRanking.length" class="empty-box">该模块暂无统计记录</div>
          </div>
        </section>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.workspace-empty { background: var(--primary-soft); border-color: #bfdbfe; }
.workspace-empty > svg { color: var(--primary); }
.workspace-empty h2 { margin: 8px 0; font-size: 17px; }
.workspace-empty p { max-width: 640px; color: var(--ink-2); }
.task-list { padding-left: 18px; font-size: 12px; }
.task-list li { margin: 8px 0; overflow-wrap: anywhere; }
.task-list strong, .task-list span { display: block; }
.task-list span { color: var(--muted); }

.home-grid { display: grid; grid-template-columns: minmax(0, 1fr) 332px; gap: 16px; align-items: start; }
.home-main { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.home-rail { display: flex; flex-direction: column; gap: 16px; min-width: 0; }

/* Course Banner */
.course-banner {
  background: linear-gradient(125deg, #ffffff 0%, #eff6ff 58%, #e0f2fe 100%);
  border: 1px solid #d5e4f8; border-radius: var(--radius); padding: 18px 20px;
  display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;
  box-shadow: var(--shadow-sm);
}
.banner-left { flex: 1; min-width: 260px; }
.banner-kicker { display: flex; align-items: center; gap: 7px; font-size: 12px; font-weight: 600; color: var(--primary); margin-bottom: 6px; flex-wrap: wrap; }
.bk-course { white-space: nowrap; }
.bk-week-btn { border: none; cursor: pointer; }
.bk-week-btn:hover { background: #e2e8f0; color: var(--ink); }
.banner-title { margin: 0 0 6px; font-size: 20px; font-weight: 800; color: var(--ink); letter-spacing: -0.01em; }
.banner-desc { margin: 0; font-size: 13px; color: var(--ink-2); line-height: 1.65; max-width: 680px; }
.scope-hint {
  display: inline-flex; align-items: center; gap: 3px; margin-left: 6px; font-size: 11.5px;
  color: var(--primary); background: rgba(37, 99, 235, 0.08); padding: 1px 7px; border-radius: 999px; cursor: help;
}
.banner-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

/* 4 Module Cards */
.module-cards { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.mod-card {
  text-align: left; border-radius: var(--radius); padding: 14px 15px;
  border: 1px solid var(--border); background: #fff; transition: transform 0.15s, box-shadow 0.15s, border-color 0.15s;
  display: flex; flex-direction: column; gap: 6px; min-width: 0;
}
.mod-card:hover { transform: translateY(-2px); box-shadow: var(--shadow-md); }
.mod-word { background: linear-gradient(155deg, #ffffff 30%, #eff6ff 100%); border-color: #dbeafe; }
.mod-word .mod-icon { background: #dbeafe; color: #1d4ed8; }
.mod-excel { background: linear-gradient(155deg, #ffffff 30%, #ecfdf5 100%); border-color: #d1fae5; }
.mod-excel .mod-icon { background: #d1fae5; color: #047857; }
.mod-ppt { background: linear-gradient(155deg, #ffffff 30%, #fff7ed 100%); border-color: #ffedd5; }
.mod-ppt .mod-icon { background: #ffedd5; color: #c2410c; }
.mod-review { background: linear-gradient(155deg, #ffffff 30%, #f5f3ff 100%); border-color: #ede9fe; }
.mod-review .mod-icon { background: #ede9fe; color: #6d28d9; }
.mod-top { display: flex; align-items: center; justify-content: space-between; }
.mod-icon { width: 36px; height: 36px; border-radius: 9px; display: grid; place-items: center; }
.mod-arrow { color: var(--muted); }
.mod-name { font-size: 14.5px; font-weight: 700; color: var(--ink); margin-top: 2px; }
.mod-meta { font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.mod-top-kp { font-size: 12px; color: var(--ink-2); display: flex; align-items: baseline; gap: 3px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; padding-top: 4px; border-top: 1px dashed rgba(148, 163, 184, 0.28); }
.mod-top-kp b { overflow: hidden; text-overflow: ellipsis; color: var(--ink); }
.mod-top-kp em { font-style: normal; color: var(--muted); flex: none; }

/* Two-tier KPI */
.kpi-tier-1 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.kpi-box { min-width: 0; }
.kpi-label { font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 5px; margin-bottom: 5px; }
.kpi-val-row { display: flex; align-items: baseline; gap: 5px; flex-wrap: wrap; }
.kpi-val { font-size: 24px; font-weight: 800; color: var(--ink); line-height: 1.15; }
.kpi-unit { font-size: 12px; color: var(--muted); }
.kpi-divider { height: 1px; background: var(--border); margin: 14px 0 12px; }
.kpi-tier-2 { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; }
.kpi-mini { background: var(--surface-subtle); border: 1px solid #edf2f8; border-radius: 7px; padding: 9px 10px; min-width: 0; }
.kpi-mini span { display: block; font-size: 11.5px; color: var(--muted); margin-bottom: 3px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kpi-mini b { font-size: 16px; font-weight: 700; color: var(--ink); }
.kpi-mini small { font-size: 11px; font-weight: 500; color: var(--muted); }

/* Bottom Dual */
.home-dual { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr); gap: 16px; }
.home-dual > *, .donut-chart, .donut-legend { min-width: 0; }
.donut-layout { display: grid; grid-template-columns: 184px minmax(0, 1fr); gap: 14px; align-items: center; }
.donut-legend { display: flex; flex-direction: column; gap: 9px; }
.legend-row { display: flex; align-items: center; gap: 7px; font-size: 12.5px; }
.lg-dot { width: 8px; height: 8px; border-radius: 50%; flex: none; }
.lg-name { flex: 1; min-width: 0; color: var(--ink-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.lg-val { color: var(--ink); font-size: 12.5px; flex: none; }
.lg-pct { color: var(--muted); font-size: 11.5px; width: 32px; text-align: right; flex: none; }

.batch-bars { display: flex; flex-direction: column; gap: 10px; }
.batch-row { width: 100%; border: none; background: transparent; padding: 4px 6px; border-radius: 7px; text-align: left; transition: background 0.15s; }
.batch-row:hover { background: var(--surface-hover); }
.batch-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 5px; font-size: 12.5px; }
.batch-name { display: flex; align-items: center; gap: 6px; min-width: 0; }
.batch-name b { font-weight: 600; color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.batch-nums { font-size: 12px; color: var(--muted); flex: none; }
.bar-track { height: 7px; border-radius: 999px; background: #edf2f9; overflow: hidden; }
.bar-fill { height: 100%; border-radius: 999px; transition: width 0.3s ease; }

/* Right Rail */
.tools-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
.tool-item {
  display: flex; flex-direction: column; align-items: center; gap: 7px;
  padding: 10px 6px; border-radius: 8px; border: 1px solid transparent;
  background: var(--surface-subtle); transition: all 0.15s;
}
.tool-item:hover { background: #fff; border-color: var(--border-strong); box-shadow: var(--shadow-sm); }
.tool-tile { width: 38px; height: 38px; border-radius: 10px; display: grid; place-items: center; }
.t-blue { background: #dbeafe; color: #1d4ed8; }
.t-violet { background: #ede9fe; color: #6d28d9; }
.t-amber { background: #fef3c7; color: #b45309; }
.t-cyan { background: #e0f2fe; color: #0369a1; }
.t-green { background: #d1fae5; color: #047857; }
.t-orange { background: #ffedd5; color: #c2410c; }
.tool-label { font-size: 12px; font-weight: 500; color: var(--ink-2); }

.link-btn { border: none; background: transparent; color: var(--primary); font-size: 12px; font-weight: 600; display: inline-flex; align-items: center; gap: 3px; }
.link-btn:hover { text-decoration: underline; }
.rank-tabs { width: 100%; justify-content: space-between; margin-bottom: 10px; }
.rank-tabs .seg-tab { flex: 1; text-align: center; }
.rank-list { display: flex; flex-direction: column; gap: 4px; }
.rank-row {
  display: flex; align-items: center; gap: 9px; padding: 7px 8px; border-radius: 7px;
  border: none; background: transparent; text-align: left; transition: background 0.15s;
}
.rank-row:hover { background: var(--primary-soft); }
.rank-no {
  width: 22px; height: 22px; border-radius: 6px; flex: none; display: grid; place-items: center;
  font-size: 11.5px; font-weight: 700; background: #f1f5f9; color: #64748b;
}
.rank-no.top-1 { background: #fef3c7; color: #b45309; }
.rank-no.top-2 { background: #e2e8f0; color: #334155; }
.rank-no.top-3 { background: #ffedd5; color: #c2410c; }
.rank-info { flex: 1; min-width: 0; }
.rank-name { font-size: 13px; font-weight: 600; color: var(--ink); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.rank-sub { font-size: 11.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.rank-stat { text-align: right; flex: none; }
.rank-stat strong { display: block; font-size: 13px; color: var(--primary); }
.rank-stat span { font-size: 11px; color: var(--muted); }

@media (max-width: 1260px) {
  .home-grid { grid-template-columns: minmax(0, 1fr); }
  .home-rail { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
}
@media (max-width: 1020px) {
  .module-cards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .kpi-tier-1 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .kpi-tier-2 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .home-dual { grid-template-columns: minmax(0, 1fr); }
  .home-rail { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 560px) {
  .module-cards, .kpi-tier-1 { grid-template-columns: 1fr; }
  .kpi-tier-2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .donut-layout { grid-template-columns: minmax(0, 1fr); }
  .banner-left { min-width: 0; }
  .banner-kicker, .banner-title, .banner-desc { overflow-wrap: anywhere; }
}
</style>
