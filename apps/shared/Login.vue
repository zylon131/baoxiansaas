<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { api, ApiError, message, type Actor } from './api'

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
        <h2 id="entry-context-title">人伤调查全流程<br>合规协同工作台</h2>
        <p>面向保险公司与第三方调查机构，打通交通事故伤员医疗资料委托、现场交付、报告审核与费用对账。</p>

        <ul class="entry-features" aria-label="平台保障">
          <li class="entry-feature">
            <span class="feature-tile feature-tile--blue" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>
            </span>
            <div><strong>全程加密存储</strong><span>敏感字段与附件全程加密，仅授权可见</span></div>
          </li>
          <li class="entry-feature">
            <span class="feature-tile feature-tile--violet" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="3"/></svg>
            </span>
            <div><strong>带水印在线预览</strong><span>逐页标注查看人，下载原件需授权</span></div>
          </li>
          <li class="entry-feature">
            <span class="feature-tile feature-tile--teal" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0l-8-8a2 2 0 0 1-.6-1.4V3.6A1.6 1.6 0 0 1 3.6 2h7.6a2 2 0 0 1 1.4.6l8 8a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.5"/></svg>
            </span>
            <div><strong>价格自动锁定</strong><span>不重复计费，只生成一条费用</span></div>
          </li>
        </ul>

        <!-- 手绘风插画：加密卷宗（盾牌）+ 病历报告（文档图表）+ 外勤上传（手机），只用虚构示意图形 -->
        <div class="entry-art" aria-hidden="true">
          <svg viewBox="0 0 720 274" fill="none" xmlns="http://www.w3.org/2000/svg" role="presentation">
            <defs>
              <linearGradient id="login-shield" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5a95fa"/><stop offset="1" stop-color="#1d4ed8"/></linearGradient>
            </defs>
            <circle cx="640" cy="92" r="10" stroke="#2563eb" stroke-width="2" opacity=".35"/>
            <circle cx="248" cy="74" r="4" fill="#0d9488" opacity=".6"/>
            <circle cx="472" cy="44" r="4" fill="#2563eb" opacity=".4"/>
            <circle cx="650" cy="184" r="7" fill="#ff385c" opacity=".3"/>
            <rect x="274" y="46" width="190" height="214" rx="14" fill="#a9c4ea" opacity=".5"/>
            <rect x="268" y="40" width="190" height="214" rx="14" fill="#fff"/>
            <rect x="286" y="60" width="92" height="10" rx="5" fill="#222222"/>
            <rect x="286" y="82" width="154" height="66" rx="8" fill="#eaf1ff"/>
            <circle cx="412" cy="99" r="7" fill="#ffd166"/>
            <path d="M294 138l28-30 20 18 24-30 34 40" stroke="#2563eb" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
            <rect x="286" y="164" width="154" height="8" rx="4" fill="#ebebeb"/>
            <rect x="286" y="180" width="118" height="8" rx="4" fill="#ebebeb"/>
            <rect x="286" y="196" width="154" height="8" rx="4" fill="#ebebeb"/>
            <rect x="286" y="212" width="96" height="8" rx="4" fill="#ebebeb"/>
            <circle cx="458" cy="252" r="22" fill="#2563eb" stroke="#fff" stroke-width="5"/>
            <path d="M448 252l7 7 13-14" stroke="#fff" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>
            <path d="M150 76l56 22v44c0 36-24 64-56 78-32-14-56-42-56-78V98l56-22z" fill="url(#login-shield)"/>
            <rect x="136" y="134" width="28" height="22" rx="5" fill="#fff"/>
            <path d="M141 134v-8a9 9 0 0 1 18 0v8" stroke="#fff" stroke-width="4"/>
            <rect x="512" y="68" width="112" height="198" rx="22" fill="#a9c4ea" opacity=".5"/>
            <rect x="506" y="62" width="112" height="198" rx="22" fill="#fff"/>
            <rect x="518" y="76" width="88" height="104" rx="12" fill="#cfe0ff"/>
            <rect x="548" y="100" width="28" height="56" rx="4" fill="#fff"/>
            <path d="M562 112v18M553 121h18" stroke="#2563eb" stroke-width="4" stroke-linecap="round"/>
            <path d="M536 156v-20h12M588 156v-20h-12" stroke="#2563eb" stroke-width="3" stroke-linecap="round"/>
            <rect x="518" y="190" width="60" height="8" rx="4" fill="#ebebeb"/>
            <rect x="518" y="208" width="88" height="26" rx="13" fill="#2563eb"/>
            <rect x="92" y="32" width="132" height="34" rx="17" fill="#fff"/>
            <circle cx="114" cy="49" r="5" fill="#2563eb"/>
            <rect x="84" y="220" width="132" height="34" rx="17" fill="#fff"/>
            <circle cx="106" cy="237" r="5" fill="#0d9488"/>
            <rect x="486" y="24" width="140" height="34" rx="17" fill="#fff"/>
            <circle cx="508" cy="41" r="5" fill="#d97706"/>
          </svg>
        </div>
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

          <button class="btn-primary" style="width: 100%; height: 50px; font-size: 16px;" :disabled="busy">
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
