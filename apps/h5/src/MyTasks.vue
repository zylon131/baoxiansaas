<script setup lang="ts">
import { onMounted, ref } from 'vue'
import ReportWorkflow from '../../shared/ReportWorkflow.vue'
import { api, message } from '../../shared/api'
import { localTime, taskStatuses, taskTypes, type Hospital, type Task } from '../../shared/work'

const tasks = ref<Task[]>([])
const hospitals = ref<Hospital[]>([])
const current = ref<Task>()
const error = ref('')
const busy = ref(false)

async function refresh() {
  busy.value = true
  error.value = ''
  current.value = undefined
  try {
    [tasks.value, hospitals.value] = await Promise.all([
      api<Task[]>('/api/work/tasks?mine=true'), api<Hospital[]>('/api/work/hospitals'),
    ])
  } catch (err) {
    tasks.value = []
    error.value = message(err)
  } finally {
    busy.value = false
  }
}

async function detail(id: string) {
  busy.value = true
  error.value = ''
  current.value = undefined
  try {
    current.value = await api<Task>('/api/work/tasks/' + id)
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = false
  }
}

onMounted(refresh)
</script>

<template>
  <section class="panel">
    <div class="toolbar">
      <h2>{{ current ? '任务详情' : '我的任务' }}</h2>
      <button class="secondary" :disabled="busy" @click="refresh">{{ current ? '返回任务列表' : '刷新' }}</button>
    </div>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="busy" aria-live="polite">正在读取任务</p>
    <div v-else-if="current" class="task-detail">
      <p class="mono">{{ current.task_number }}</p>
      <dl class="work-definition">
        <dt>状态</dt><dd><span class="status-pill" :data-status="current.status">{{ taskStatuses[current.status] }}</span></dd>
        <dt>医院</dt><dd>{{ hospitals.find(item => item.id === current?.hospital_id)?.name ?? '—' }}</dd>
        <dt>截止时间</dt><dd>{{ localTime(current.due_at) }} {{ current.overdue ? '已超期' : '' }}</dd>
        <template v-if="current.department"><dt>科室或病区</dt><dd>{{ current.department }}</dd></template>
        <template v-if="current.injured_contact"><dt>伤员</dt><dd>{{ current.injured_contact.name }}</dd></template>
        <template v-if="current.injured_contact?.phone || current.contact">
          <dt>联系方式</dt><dd>{{ current.contact || current.injured_contact?.phone }}</dd>
        </template>
        <dt>调查要求</dt><dd>{{ current.instructions }}</dd>
      </dl>
      <ReportWorkflow :key="current.id" :task="current" @changed="detail(current.id)" />
      <button class="secondary" @click="detail(current.id)">刷新详情</button>
    </div>
    <p v-else-if="!tasks.length && !error" class="muted">当前没有分配给您的任务。</p>
    <ul v-else class="work-task-list">
      <li v-for="task in tasks" :key="task.id">
        <button class="secondary" @click="detail(task.id)">
          <span class="mobile-task-heading">
            <strong>{{ taskTypes[task.task_type] }}调查</strong>
            <span class="status-pill" :data-status="task.status">{{ taskStatuses[task.status] }}</span>
          </span>
          <span class="mono muted">{{ task.task_number }}</span>
          <span class="muted">{{ localTime(task.due_at) }} {{ task.overdue ? '已超期' : '' }}</span>
        </button>
      </li>
    </ul>
  </section>
</template>
