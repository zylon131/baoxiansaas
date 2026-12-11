<script setup lang="ts">
import { defineAsyncComponent, onMounted, ref } from 'vue'
import { Button as VanButton, Tabbar as VanTabbar, TabbarItem as VanTabbarItem, showConfirmDialog, showToast } from 'vant'
import Login from '../../shared/Login.vue'
import MyTasks from './MyTasks.vue'
import ScreenWatermark from '../../shared/ScreenWatermark.vue'
import { api, ApiError, message, type Actor } from '../../shared/api'

// 费用页带日历等重组件，切到该页时再加载，缩小首屏包体。
const FeeWorkspace = defineAsyncComponent(() => import('./FeeWorkspace.vue'))

const actor = ref<Actor>()
const orgName = ref('')
const pending = ref(true)
const loggingOut = ref(false)
const error = ref('')
const page = ref<'tasks' | 'fees'>('tasks')
const taskCount = ref(0)

async function loadOrg(session: Actor) {
  try {
    const orgs = await api<{ id: string, name: string }[]>('/api/identity/organizations')
    orgName.value = orgs.find(o => o.id === session.organization_id)?.name ?? ''
  } catch {
    orgName.value = ''
  }
}

async function onSignedIn(session: Actor) {
  actor.value = session
  await loadOrg(session)
}

async function load() {
  pending.value = true
  error.value = ''
  try {
    const session = await api<Actor>('/api/auth/me')
    if (session.roles.includes('investigator')) {
      actor.value = session
      await loadOrg(session)
    }
  } catch (err) {
    if (!(err instanceof ApiError && err.status === 401)) error.value = message(err)
  } finally {
    pending.value = false
  }
}

async function signOut() {
  try {
    await showConfirmDialog({
      title: '退出登录',
      message: '确认退出当前调查员账号吗？',
      confirmButtonText: '确认退出',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  loggingOut.value = true
  error.value = ''
  try {
    await api('/api/auth/logout', 'POST')
    actor.value = undefined
    orgName.value = ''
    taskCount.value = 0
    page.value = 'tasks'
    showToast('已安全退出')
  } catch (err) {
    error.value = message(err)
  } finally {
    loggingOut.value = false
  }
}

onMounted(load)
</script>

<template>
  <main v-if="pending" style="min-height: 100svh; display: grid; place-items: center; color: var(--ink-muted);">
    正在校验会话…
  </main>

  <main v-else-if="error && !actor" class="mobile-body" style="max-width: 440px; margin: 40px auto;">
    <div class="mobile-card" style="display: grid; gap: 14px;">
      <div class="alert-box alert-box--error" role="alert">{{ error }}</div>
      <VanButton type="primary" block @click="load">重试连接</VanButton>
    </div>
  </main>

  <Login v-else-if="!actor" mobile @signed-in="onSignedIn" />

  <div v-else class="mobile-shell">
    <header class="mobile-header">
      <div class="brand-lockup">
        <div class="brand-mark" aria-hidden="true">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
            <path d="m9 12 2 2 4-4"/>
          </svg>
        </div>
        <div style="min-width: 0;">
          <div class="brand-title">调查员工作台</div>
          <div class="brand-sub" style="display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
            {{ orgName ? `${orgName} · ` : '' }}{{ actor.login }}
          </div>
        </div>
      </div>
      <VanButton plain :loading="loggingOut" @click="signOut">退出</VanButton>
    </header>

    <main class="mobile-body">
      <div v-if="error" class="alert-box alert-box--error" role="alert" style="margin-bottom: 12px;">{{ error }}</div>
      <MyTasks v-if="page === 'tasks'" @count-change="taskCount = $event" />
      <FeeWorkspace v-else :actor="actor" />
    </main>

    <!-- 待办角标跟随信任蓝（V3.0 设计规范：角标不做警示红，异常只用珊瑚色胶囊表达） -->
    <VanTabbar v-model="page" fixed safe-area-inset-bottom :border="true" style="max-width: 540px; left: 50%; transform: translateX(-50%); --van-badge-background: var(--primary);">
      <VanTabbarItem name="tasks" :badge="taskCount > 0 ? taskCount : undefined">
        <template #icon>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <rect width="8" height="4" x="8" y="2" rx="1"/>
            <path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/>
            <path d="M12 11h4"/><path d="M12 16h4"/><path d="M8 11h.01"/><path d="M8 16h.01"/>
          </svg>
        </template>
        我的任务
      </VanTabbarItem>
      <VanTabbarItem name="fees">
        <template #icon>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <rect width="20" height="14" x="2" y="5" rx="2"/>
            <line x1="2" x2="22" y1="10" y2="10"/>
          </svg>
        </template>
        {{ actor.roles.includes('supervisor') ? '调查费用' : '本人报酬' }}
      </VanTabbarItem>
    </VanTabbar>
  </div>
  <!-- 登录后全屏水印：覆盖列表与弹层，不拦截点击。 -->
  <ScreenWatermark v-if="actor" :login="actor.login" mobile />
</template>
