<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { api, ApiError, message, type Actor } from './api'
import claimsWorkspace from './assets/claims-workspace.webp'

const props = defineProps<{ mobile?: boolean, entry?: 'pc' | 'h5', compact?: boolean }>()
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
      entry: props.entry ?? (props.mobile ? 'h5' : 'pc'),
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

watch(otp, value => {
  const digits = value.replace(/\D/g, '').slice(0, 6)
  if (digits !== value) otp.value = digits
  if (showOtp.value && digits.length === 6 && !busy.value) {
    void signIn()
  }
})
</script>

<template>
  <div class="login-page" :class="{ 'login-page--mobile': mobile || compact, 'login-page--compact': compact }">
    <header class="entry-header">
      <div class="brand-lockup">
        <div class="brand-mark" aria-hidden="true">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
            <path d="m9 12 2 2 4-4"/>
          </svg>
        </div>
        <div>
          <div class="brand-title">保险伤情调查服务平台</div>
          <div class="brand-sub">机构合规协同 · 加密病历交付</div>
        </div>
      </div>
      <a class="entry-switch" :href="mobile ? '/pc/' : '/h5/'">
        <span>{{ mobile ? '电脑工作台' : '调查员手机端' }}</span>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M7 17 17 7"/><path d="M7 7h10v10"/>
        </svg>
      </a>
    </header>

    <main class="entry-layout">
      <section class="entry-context" aria-labelledby="entry-context-title">
        <div class="entry-eyebrow">
          <span class="entry-eyebrow__dot" aria-hidden="true"></span>
          <span>多机构数据隔离 · 医疗数据合规托管</span>
        </div>
        <h2 id="entry-context-title">人伤调查全流程合规协同工作台</h2>
        <p>面向保险公司与第三方调查机构，打通交通事故伤员医疗资料委托、现场交付、报告审核与费用对账。</p>

        <div class="entry-media-frame">
          <img :src="claimsWorkspace" width="1320" height="826" alt="伤情调查卷宗协同场景" fetchpriority="high">
          <div class="entry-trust-strip">
            <div class="entry-trust-item">
              <strong>全程加密存储</strong>
              <span>伤员信息与附件加密保存，仅在授权范围内可见</span>
            </div>
            <div class="entry-trust-item">
              <strong>带水印的在线预览</strong>
              <span>逐页标注查看人，下载原件需单独授权并留痕</span>
            </div>
            <div class="entry-trust-item">
              <strong>价格自动锁定 · 不重复计费</strong>
              <span>发布与派单时确定价格，审核通过后只生成一笔费用</span>
            </div>
          </div>
        </div>

        <ol class="entry-steps" aria-label="调查业务流程">
          <li class="entry-step-card">
            <span class="entry-step-num">STEP 01</span>
            <strong>精准调查委托</strong>
            <span>建案录伤员，自动校验合作关系与重复委托提醒</span>
          </li>
          <li class="entry-step-card">
            <span class="entry-step-num">STEP 02</span>
            <strong>外勤加密交付</strong>
            <span>按医院覆盖派单，手机端加密上传、扫描校验后提交</span>
          </li>
          <li class="entry-step-card">
            <span class="entry-step-num">STEP 03</span>
            <strong>水印审核计费</strong>
            <span>分栏审阅病历，认可后按约定价格生成清晰对账明细</span>
          </li>
        </ol>
      </section>

      <section class="login-panel" aria-labelledby="entry-title">
        <div v-if="mobile && !compact" class="mobile-login-banner">
          <h2>外勤调查员专属入口</h2>
          <p>实时接收派单、医院现场上传病历报告、随时核对本人报酬。</p>
        </div>
        <h1 id="entry-title">{{ compact ? '重新登录' : mobile ? '账号登录' : '登录工作台' }}</h1>
        <p class="login-intro">{{ compact ? '登录后可继续当前操作，已填写的内容不会丢失。' : mobile ? '请使用机构分配的调查员账号进入任务。' : '请使用所属机构分配的受控账号进入系统。' }}</p>

        <form class="form-grid" @submit.prevent="signIn" :aria-busy="busy">
          <div class="entry-field">
            <label for="login">机构账号</label>
            <input
              id="login"
              v-model.trim="login"
              class="field-input"
              name="username"
              placeholder="请输入账号名"
              required
              maxlength="64"
              autocomplete="username"
              spellcheck="false"
              autocapitalize="none"
              autocorrect="off"
              @input="showOtp = false; otp = ''; error = ''"
            >
          </div>
          <div class="entry-field">
            <label for="password">登录密码</label>
            <div class="password-field">
              <input
                id="password"
                v-model="password"
                class="field-input"
                name="password"
                placeholder="请输入密码"
                required
                maxlength="128"
                :type="revealPassword ? 'text' : 'password'"
                autocomplete="current-password"
              >
              <button type="button" class="password-toggle" aria-controls="password" @click="revealPassword = !revealPassword">
                {{ revealPassword ? '隐藏' : '显示' }}
              </button>
            </div>
          </div>

          <div v-if="showOtp" class="entry-verification">
            <label for="otp">验证器 6 位动态码（MFA）</label>
            <p id="otp-help">打开已绑定的手机验证器，输入当前 6 位数字（输满 6 位自动提交）。首次绑定请向管理员领取二维码。</p>
            <input
              id="otp"
              ref="otpInput"
              v-model="otp"
              class="field-input"
              name="otp"
              type="text"
              placeholder="000000"
              required
              inputmode="numeric"
              autocomplete="one-time-code"
              pattern="[0-9]{6}"
              maxlength="6"
              aria-describedby="otp-help"
            >
          </div>

          <div v-if="error" class="alert-box alert-box--error" role="alert">
            <span>{{ error }}</span>
          </div>

          <button class="btn-primary" style="width: 100%; height: 44px; font-size: 15px;" :disabled="busy">
            {{ busy ? '正在校验身份…' : showOtp ? '验证并继续' : compact ? '重新登录' : '登录工作台' }}
          </button>
        </form>

        <div class="login-footnote">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>
          </svg>
          <span>加密连接 · 敏感操作全程留痕</span>
        </div>
      </section>
    </main>
  </div>
</template>
