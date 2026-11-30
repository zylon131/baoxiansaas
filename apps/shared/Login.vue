<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { api, ApiError, message, type Actor } from './api'

const props = defineProps<{ mobile?: boolean }>()
const emit = defineEmits<{ signedIn: [actor: Actor] }>()
const login = ref('')
const password = ref('')
const otp = ref('')
const otpInput = ref<HTMLInputElement>()
const showOtp = ref(false)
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
    error.value = message(err)
    if (err instanceof ApiError && err.code === 'mfa_required') {
      showOtp.value = true
      await nextTick()
      otpInput.value?.focus()
    }
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="login-page">
    <section class="login-panel">
      <div class="product-name">保险伤情调查</div>
      <h1>{{ mobile ? '调查员登录' : '工作台登录' }}</h1>
      <form class="form-grid" @submit.prevent="signIn">
        <label for="login">账号</label>
        <input id="login" v-model.trim="login" name="username" required maxlength="64"
               autocomplete="username" spellcheck="false" autocapitalize="none" autocorrect="off"
               @input="showOtp = false; otp = ''; error = ''">
        <label for="password">密码</label>
        <input id="password" v-model="password" name="password" required maxlength="128"
               type="password" autocomplete="current-password">
        <template v-if="showOtp">
          <label for="otp">验证器验证码</label>
          <input id="otp" ref="otpInput" v-model="otp" name="otp" required
                 inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6">
        </template>
        <div v-if="error" class="error" role="alert">{{ error }}</div>
        <button class="primary" :disabled="busy">{{ busy ? '正在登录' : '登录' }}</button>
      </form>
    </section>
  </main>
</template>
