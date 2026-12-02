<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { api, ApiError, message, type Actor } from './api'
import claimsWorkspace from './assets/claims-workspace.webp'

const props = defineProps<{ mobile?: boolean }>()
const emit = defineEmits<{ signedIn: [actor: Actor] }>()
const login = ref('')
const password = ref('')
const otp = ref('')
const otpInput = ref<HTMLInputElement>()
const showOtp = ref(false)
const revealPassword = ref(false)
const busy = ref(false)
const error = ref('')

async function signIn() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const actor = await api<Actor>('/api/auth/login', 'POST', {
      login: login.value,
      password: password.value,
      entry: props.mobile ? 'h5' : 'pc',
      ...(showOtp.value ? { otp: otp.value } : {}),
    })
    password.value = ''
    emit('signedIn', actor)
  } catch (err) {
    if (err instanceof ApiError && err.code === 'mfa_required') {
      showOtp.value = true
      await nextTick()
      otpInput.value?.focus()
    } else {
      error.value = message(err)
    }
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="login-page" :class="{ 'login-page--mobile': mobile }">
    <header class="entry-header">
      <div class="brand-lockup">
        <div class="brand-mark" aria-hidden="true"><span></span></div>
        <strong>保险伤情调查服务平台</strong>
      </div>
      <a class="entry-switch" :href="mobile ? '/pc/' : '/h5/'">
        {{ mobile ? '电脑工作台' : '调查员手机入口' }} <span aria-hidden="true">↗</span>
      </a>
    </header>
    <main class="entry-layout">
      <section class="entry-context" aria-labelledby="entry-context-title">
        <h2 id="entry-context-title">保险伤情调查工作台</h2>
        <p>集中处理伤情调查委托、资料交付和报告审核。</p>
        <img :src="claimsWorkspace" width="1320" height="826" alt="" fetchpriority="high">
        <ol aria-label="调查业务流程">
          <li>调查委托</li>
          <li>资料提交</li>
          <li>审核计费</li>
        </ol>
      </section>
      <section class="login-panel" aria-labelledby="entry-title">
        <h1 id="entry-title">{{ mobile ? '调查员登录' : '工作台登录' }}</h1>
        <p class="login-intro">{{ mobile ? '登录后查看任务、提交报告。' : '使用机构分配的账号进入工作台。' }}</p>
        <form class="form-grid" @submit.prevent="signIn" :aria-busy="busy">
          <div class="entry-field">
            <label for="login">账号</label>
            <input id="login" v-model.trim="login" name="username" required maxlength="64"
                   autocomplete="username" spellcheck="false" autocapitalize="none" autocorrect="off"
                   @input="showOtp = false; otp = ''; error = ''">
          </div>
          <div class="entry-field">
            <label for="password">密码</label>
            <div class="password-field">
              <input id="password" v-model="password" name="password" required maxlength="128"
                     :type="revealPassword ? 'text' : 'password'" autocomplete="current-password">
              <button type="button" class="password-toggle" aria-controls="password"
                      @click="revealPassword = !revealPassword">{{ revealPassword ? '隐藏' : '显示' }}</button>
            </div>
          </div>
          <div v-if="showOtp" class="entry-verification">
            <label for="otp">验证器验证码</label>
            <p id="otp-help">打开已绑定的手机验证器，输入当前 6 位动态码。首次绑定请向管理员领取本账号的二维码。</p>
            <input id="otp" ref="otpInput" v-model="otp" name="otp" type="text" required
                   inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6"
                   aria-describedby="otp-help">
          </div>
          <div v-if="error" class="error" role="alert">{{ error }}</div>
          <button class="primary" :disabled="busy">{{ busy ? '正在登录' : showOtp ? '验证并登录' : '登录' }}</button>
        </form>
      </section>
    </main>
  </div>
</template>
