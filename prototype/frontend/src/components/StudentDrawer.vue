<script setup>
import InfoTip from './InfoTip.vue'
import { ref, watch } from 'vue'
import { X, UserCheck, BookOpen, ExternalLink } from 'lucide-vue-next'

const props = defineProps({
  studentId: { type: String, default: '' },
  api: { type: Function, required: true },
})
const emit = defineEmits(['close', 'open-review'])

const loading = ref(false)
const error = ref('')
const data = ref(null)

watch(() => props.studentId, async id => {
  if (!id) {
    data.value = null
    return
  }
  loading.value = true
  error.value = ''
  try {
    data.value = await props.api(`/workspace/students/${encodeURIComponent(id)}`)
  } catch (e) {
    error.value = e.message || '加载学生轨迹失败'
  } finally {
    loading.value = false
  }
}, { immediate: true })

function modClass(m) {
  return m === 'Word' ? 'pill-blue' : m === 'Excel' ? 'pill-green' : 'pill-orange'
}
</script>

<template>
  <div v-if="studentId" class="drawer-backdrop" @click.self="emit('close')">
    <aside class="drawer-panel" role="dialog" aria-label="学生历次作业错误轨迹">
      <div class="drawer-head">
        <div class="stu-head">
          <span class="stu-avatar"><UserCheck :size="18" /></span>
          <div>
            <h2>匿名学生 {{ studentId }} · 历次错误轨迹</h2>
            <div v-if="data" class="card-sub">已跟踪 {{ data.record_count }} 次作业 · 累计识别 {{ data.total_issues }} 项问题<InfoTip label="轨迹统计口径">按当前采用的分析结果汇总，含未核验预测。</InfoTip></div>
          </div>
        </div>
        <button class="btn btn-icon" @click="emit('close')" aria-label="关闭"><X :size="16" /></button>
      </div>
      <div class="drawer-body">
        <div v-if="loading" class="empty-box">正在加载该生历次作业记录…</div>
        <div v-else-if="error" class="alert-box alert-error">{{ error }}</div>
        <template v-else-if="data">
          <div class="recur-box">
            <div class="recur-title">高频反复出错知识点</div>
            <div class="recur-tags">
              <span v-for="kp in data.recurring_kps" :key="kp.knowledge" class="pill pill-amber">
                {{ kp.knowledge }} × {{ kp.count }}
              </span>
              <span v-if="!data.recurring_kps.length" class="card-sub">暂无重复出错知识点</span>
            </div>
          </div>

          <div class="timeline">
            <article v-for="row in data.timeline" :key="row.record_id" class="tl-item">
              <div class="tl-head">
                <div class="tl-meta">
                  <span class="pill" :class="modClass(row.module)">{{ row.module }}</span>
                  <strong>{{ row.assignment }}</strong>
                  <span class="card-sub">{{ row.class_name }} · {{ row.record_id }}</span>
                </div>
                <div class="tl-actions">
                  <span v-if="row.score" class="pill pill-slate num">分数 {{ row.score }}</span>
                  <span v-if="row.deduction" class="pill pill-red">{{ row.deduction }}</span>
                  <button class="btn btn-sm" @click="emit('open-review', row.record_id); emit('close')">
                    <ExternalLink :size="13" /> 核验原文
                  </button>
                </div>
              </div>
              <div class="tl-text">{{ row.text }}</div>
              <div v-if="row.items.length" class="tl-issues">
                <div v-for="it in row.items" :key="it.id" class="tl-issue-chip">
                  <BookOpen :size="12" />
                  <b>{{ it.knowledge }}</b>
                  <span>{{ it.behavior }}</span>
                </div>
              </div>
              <div v-else class="card-sub">暂无问题记录</div>
            </article>
          </div>
        </template>
      </div>
      <div class="drawer-foot">
        <button class="btn" @click="emit('close')">关闭</button>
      </div>
    </aside>
  </div>
</template>

<style scoped>
.stu-head { display: flex; align-items: center; gap: 10px; }
.stu-avatar { width: 36px; height: 36px; border-radius: 9px; background: var(--primary-soft); color: var(--primary); display: grid; place-items: center; }
.recur-box { background: var(--surface-subtle); border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; margin-bottom: 16px; }
.recur-title { font-size: 12.5px; font-weight: 600; color: var(--ink-2); margin-bottom: 8px; }
.recur-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.timeline { display: flex; flex-direction: column; gap: 12px; }
.tl-item { border: 1px solid var(--border); border-radius: 9px; padding: 13px 14px; background: #fff; }
.tl-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }
.tl-meta, .tl-actions { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.tl-text { font-size: 13px; color: var(--ink-2); background: #f8fafd; padding: 9px 11px; border-radius: 6px; white-space: pre-wrap; line-height: 1.65; margin-bottom: 9px; }
.tl-issues { display: flex; flex-direction: column; gap: 5px; }
.tl-issue-chip { display: flex; align-items: baseline; gap: 6px; font-size: 12.5px; color: var(--ink-2); padding: 4px 8px; background: #fffbeb; border-left: 3px solid #f59e0b; border-radius: 4px; }
.tl-issue-chip b { color: var(--ink); flex: none; }
</style>
