<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, message } from '../../shared/api'
import { localTime, type Task } from '../../shared/work'

const props = defineProps<{ task: Task }>()
const emit = defineEmits<{ changed: [] }>()
type Result = 'all' | 'partial' | 'unavailable'
type Decision = 'approve' | 'reject' | 'close_unavailable'
type Version = { id: string, version_no: number, outcome: Result, created_at: string, decision?: Decision }
type Report = Version & { description: string, reason?: string, attachments: {id: string, media_type: string, byte_size: number}[] }
const availability: Record<Result, string> = { all: '全部取得', partial: '部分取得', unavailable: '无法取得' }
const decisions: Record<Decision, string> = { approve: '认可', reject: '驳回重查', close_unavailable: '确认无法取得并结束' }
const state = ref<Version[]>([])
const report = ref<Report>()
const decision = ref<Decision>('reject')
const reason = ref('')
const busy = ref(false)
const error = ref('')
const root = () => '/api/reports/tasks/' + props.task.id
const reviewing = computed(() => report.value?.id === state.value[0]?.id
  && !report.value?.decision && props.task.status === 'pending_review')
const canApprove = computed(() => !!report.value?.attachments.length && report.value.outcome !== 'unavailable')

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = false
  }
}

function show(id: string) {
  report.value = undefined
  reason.value = ''
  decision.value = 'reject'
  run(async () => { report.value = await api<Report>(root() + '/versions/' + id) })
}

function save() {
  run(async () => {
    if (!report.value) return
    await api(root() + '/review', 'POST', { version_id: report.value.id, decision: decision.value, reason: reason.value })
    reason.value = ''
    emit('changed')
  })
}

onMounted(() => run(async () => { state.value = await api<Version[]>(root()) }))
</script>

<template>
  <section class="panel">
    <h2>报告版本与审核</h2>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="busy" class="muted" aria-live="polite">正在处理</p>
    <p v-else-if="!state.length && !error" class="muted">暂无已提交的报告。</p>
    <ul v-if="state.length" class="work-task-list">
      <li v-for="version in state" :key="version.id">
        <button class="secondary" :disabled="busy" @click="show(version.id)">
          <span>第 {{ version.version_no }} 版 · {{ availability[version.outcome] }}</span>
          <span class="muted">{{ localTime(version.created_at) }} {{ version.decision ? decisions[version.decision] : '' }}</span>
        </button>
      </li>
    </ul>
    <div v-if="report">
      <dl class="work-definition">
        <dt>获取情况</dt><dd>{{ availability[report.outcome] }}</dd>
        <dt>调查说明</dt><dd>{{ report.description }}</dd>
        <dt>附件数量</dt><dd>{{ report.attachments.length }}</dd>
        <template v-if="report.reason"><dt>审核原因</dt><dd>{{ report.reason }}</dd></template>
      </dl>
      <form v-if="reviewing" class="inline-form" @submit.prevent="save">
        <label for="report-decision">审核结果</label>
        <select id="report-decision" v-model="decision">
          <option v-if="canApprove" value="approve">认可并计费</option>
          <option value="reject">驳回重查</option>
          <option value="close_unavailable">确认无法取得并结束</option>
        </select>
        <label for="report-review-reason">审核原因</label>
        <textarea id="report-review-reason" v-model.trim="reason" :required="decision !== 'approve'" maxlength="1000" rows="2"/>
        <button class="primary" :disabled="busy">提交审核结果</button>
      </form>
    </div>
  </section>
</template>
