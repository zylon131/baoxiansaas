<script setup lang="ts">
import { ref } from 'vue'
import { api, message } from '../../shared/api'

const props = defineProps<{ taskId: string }>()
const cents = ref<number | ''>('')
const reason = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')

async function adjust() {
  if (busy.value || cents.value === '') return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const change = await api<{ previous_cents: number, cents: number }>(
      '/api/billing/prices/tasks/' + props.taskId + '/reward', 'POST', { cents: cents.value, reason: reason.value },
    )
    notice.value = '本次派单报酬已从 ' + change.previous_cents + ' 分调整为 ' + change.cents + ' 分。'
    cents.value = ''
    reason.value = ''
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <details>
    <summary>调整本次派单报酬</summary>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="notice" class="muted" role="status">{{ notice }}</p>
    <form class="inline-form" @submit.prevent="adjust">
      <label for="adjust-cents">调整后的报酬（分）</label>
      <input id="adjust-cents" v-model.number="cents" type="number" min="0" max="1000000000" step="1" required :disabled="busy">
      <label for="adjust-reason">调整原因</label>
      <textarea id="adjust-reason" v-model.trim="reason" rows="2" maxlength="500" required :disabled="busy"/>
      <button class="secondary" :disabled="busy">保存本次调整</button>
    </form>
  </details>
</template>
