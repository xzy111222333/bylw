<script setup>
import { ref } from 'vue'
import { ArrowRight, ShieldCheck } from 'lucide-vue-next'

const props = defineProps({
  api: { type: Function, required: true },
  initialError: { type: String, default: '' },
})
const emit = defineEmits(['authenticated'])
const mode = ref('login')
const username = ref('')
const password = ref('')
const displayName = ref('')
const busy = ref(false)
const error = ref(props.initialError)

function switchMode(next) {
  mode.value = next
  password.value = ''
  error.value = ''
}

async function submit() {
  busy.value = true
  error.value = ''
  try {
    const payload = { username: username.value, password: password.value }
    if (mode.value === 'register') payload.display_name = displayName.value
    const result = await props.api(`/auth/${mode.value}`, { method: 'POST', body: JSON.stringify(payload) })
    password.value = ''
    emit('authenticated', result)
  } catch (e) {
    error.value = e.message || '暂时无法登录，请稍后重试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="auth-screen">
    <section class="auth-intro">
      <div class="auth-brand">
        <img class="auth-logo" src="/brand/jiaoyantai-128.png" alt="教研台" width="44" height="44" />
        <div class="auth-brand-text">
          <strong>教研台</strong>
          <span>作业评语智能分析与教学诊断</span>
        </div>
      </div>
      <span class="pill pill-blue">教师专属教学工作空间</span>
      <h1>从作业评语中<br />看见下一课的方向</h1>
      <p>汇集教学评语、核验预测结果、整理讲评备课。每位教师拥有独立的课程、教学周期与班级数据。</p>
      <div class="auth-privacy"><ShieldCheck :size="18" />脱敏教研 · 人工核验 · 留痕可追溯</div>
    </section>
    <section class="card auth-card" aria-labelledby="auth-title">
      <div class="seg-tabs auth-tabs">
        <button type="button" class="seg-tab" :class="{ active: mode === 'login' }" :disabled="busy" @click="switchMode('login')">教师登录</button>
        <button type="button" class="seg-tab" :class="{ active: mode === 'register' }" :disabled="busy" @click="switchMode('register')">注册账户</button>
      </div>
      <h2 id="auth-title">{{ mode === 'login' ? '欢迎回到教研台' : '开启你的教学工作空间' }}</h2>
      <p class="card-sub">{{ mode === 'login' ? '登录后继续课程诊断与讲评备课。' : '新账户从空白空间开始，可在登录后建立课程、班级并导入评语。' }}</p>
      <form class="account-form" @submit.prevent="submit">
        <label v-if="mode === 'register'">教师姓名<input v-model.trim="displayName" class="input" autocomplete="name" required maxlength="80" :disabled="busy" /></label>
        <label>用户名<input v-model.trim="username" class="input" autocomplete="username" required maxlength="80" :disabled="busy" /></label>
        <label>密码<input v-model="password" class="input" type="password" :autocomplete="mode === 'login' ? 'current-password' : 'new-password'" :minlength="mode === 'register' ? 8 : undefined" required :disabled="busy" /></label>
        <span v-if="mode === 'register'" class="card-sub">请设置至少 8 位密码。</span>
        <div v-if="error" class="alert-box alert-error" role="alert">{{ error }}</div>
        <button class="btn btn-primary auth-submit" :disabled="busy">{{ busy ? '正在提交…' : mode === 'login' ? '登录工作台' : '注册并进入' }}<ArrowRight :size="16" /></button>
      </form>
    </section>
  </main>
</template>
