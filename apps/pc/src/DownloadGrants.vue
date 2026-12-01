<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, message } from '../../shared/api'

const props = defineProps<{ taskId: string }>()
type Candidate = { id: string, login: string, granted: boolean }
const accounts = ref<Candidate[]>([])
const busy = ref(false)
const error = ref('')
const endpoint = '/api/reports/tasks/' + props.taskId + '/download-grants'

async function refresh() {
  accounts.value = await api<Candidate[]>(endpoint)
}

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
    await refresh()
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = false
  }
}

function change(account: Candidate) {
  return run(async () => {
    await api(endpoint + '/' + account.id, 'PUT', { active: !account.granted })
  })
}

onMounted(() => void run(async () => {}))
</script>

<template>
  <section class="panel">
    <h2>原件下载授权</h2>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-else-if="busy" class="muted" role="status">正在更新授权。</p>
    <p v-else-if="!accounts.length" class="muted">没有可管理的保险账号。</p>
    <ul v-if="accounts.length" class="work-task-list">
      <li v-for="account in accounts" :key="account.id">
        <span>{{ account.login }}</span>
        <button class="secondary" :disabled="busy" @click="change(account)">
          {{ account.granted ? '撤销原件下载' : '授权原件下载' }}
        </button>
      </li>
    </ul>
  </section>
</template>
