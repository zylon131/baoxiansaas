<script setup lang="ts">
import { Button as VanButton } from 'vant'
import { onMounted, ref } from 'vue'
import Login from '../../shared/Login.vue'
import MyTasks from './MyTasks.vue'
import FeeWorkspace from '../../shared/FeeWorkspace.vue'
import { api, ApiError, message, type Actor } from '../../shared/api'

const actor = ref<Actor>()
const pending = ref(true)
const loggingOut = ref(false)
const error = ref('')
const page = ref<'tasks' | 'fees'>('tasks')

async function load() {
  pending.value = true
  error.value = ''
  try {
    const session = await api<Actor>('/api/auth/me')
    if (session.roles.includes('investigator')) actor.value = session
  } catch (err) {
    if (!(err instanceof ApiError && err.status === 401)) error.value = message(err)
  } finally {
    pending.value = false
  }
}

async function signOut() {
  loggingOut.value = true
  error.value = ''
  try {
    await api('/api/auth/logout', 'POST')
    actor.value = undefined
    page.value = 'tasks'
  } catch (err) {
    error.value = message(err)
  } finally {
    loggingOut.value = false
  }
}

onMounted(load)
</script>

<template>
  <main v-if="pending" class="workspace" aria-live="polite">正在检查登录状态</main>
  <main v-else-if="error && !actor" class="workspace">
    <p class="error" role="alert">{{ error }}</p>
    <VanButton @click="load">重试</VanButton>
  </main>
  <Login v-else-if="!actor" mobile @signed-in="actor = $event" />
  <div v-else class="mobile-shell">
    <header class="topbar">
      <div class="brand-lockup">
        <div class="brand-mark" aria-hidden="true"><span></span></div>
        <div><h1>调查员工作台</h1><p>{{ actor.login }}</p></div>
      </div>
      <VanButton :loading="loggingOut" @click="signOut">退出登录</VanButton>
    </header>
    <main class="workspace">
      <nav class="mobile-tabs" aria-label="调查员工作台">
        <button class="nav-button" :aria-current="page === 'tasks' ? 'page' : undefined" @click="page = 'tasks'">我的任务</button>
        <button class="nav-button" :aria-current="page === 'fees' ? 'page' : undefined" @click="page = 'fees'">{{ actor.roles.includes('supervisor') ? '调查费用' : '本人费用' }}</button>
      </nav>
      <MyTasks v-if="page === 'tasks'" />
      <FeeWorkspace v-else :actor="actor" mobile />
      <p v-if="error" class="error" role="alert">{{ error }}</p>
    </main>
  </div>
</template>
