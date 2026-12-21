<script setup>
import { ref } from 'vue'
import { ArrowRight } from 'lucide-vue-next'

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
        </div>
      </div>
      <h1>作业评语分析与教学诊断</h1>
    </section>
    <section class="card auth-card" aria-labelledby="auth-title">
      <div class="seg-tabs auth-tabs">
        <button type="button" class="seg-tab" :class="{ active: mode === 'login' }" :disabled="busy" @click="switchMode('login')">教师登录</button>
        <button type="button" class="seg-tab" :class="{ active: mode === 'register' }" :disabled="busy" @click="switchMode('register')">注册账户</button>
      </div>
      <h2 id="auth-title" class="sr-only">教研台账户</h2>
      <form class="account-form" @submit.prevent="submit">
        <label v-if="mode === 'register'">教师姓名<input v-model.trim="displayName" class="input" autocomplete="name" required maxlength="80" :disabled="busy" /></label>
        <label>用户名<input v-model.trim="username" class="input" autocomplete="username" required maxlength="80" :disabled="busy" /></label>
        <label>密码{{ mode === 'register' ? '（至少 8 位）' : '' }}<input v-model="password" class="input" type="password" :autocomplete="mode === 'login' ? 'current-password' : 'new-password'" :minlength="mode === 'register' ? 8 : undefined" required :disabled="busy" /></label>
        <div v-if="error" class="alert-box alert-error" role="alert">{{ error }}</div>
        <button class="btn btn-primary auth-submit" :disabled="busy">{{ busy ? '正在提交…' : mode === 'login' ? '登录工作台' : '注册并进入' }}<ArrowRight :size="16" /></button>
      </form>
    </section>
  </main>
</template>
