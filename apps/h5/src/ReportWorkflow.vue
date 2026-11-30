<script setup lang="ts">
import { ref } from 'vue'
import { api, message } from '../../shared/api'
import type { Task } from '../../shared/work'

const props = defineProps<{ task: Task }>()
const emit = defineEmits<{ changed: [] }>()
const description = ref('')
const error = ref('')
const busy = ref(false)

async function action(name: 'submit' | 'continue') {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await api('/api/reports/tasks/' + props.task.id + '/' + name, 'POST',
              name === 'submit' ? { outcome: 'unavailable', description: description.value } : {})
    description.value = ''
    emit('changed')
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section v-if="task.status === 'in_progress' || task.status === 'rework'" class="report-workflow">
    <h2>调查报告</h2>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <form v-if="task.status === 'in_progress'" class="inline-form" @submit.prevent="action('submit')">
      <label for="report-unavailable">无法取得资料的调查说明</label>
      <textarea id="report-unavailable" v-model.trim="description" required maxlength="2000" rows="3"/>
      <button class="primary" :disabled="busy">{{ busy ? '正在提交' : '提交无法取得' }}</button>
    </form>
    <button v-else class="primary" :disabled="busy" @click="action('continue')">继续调查</button>
  </section>
</template>
