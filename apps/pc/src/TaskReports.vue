<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, ApiError, message } from '../../shared/api'
import { localTime, type Task } from '../../shared/work'

const props = defineProps<{ task: Task }>()
const emit = defineEmits<{ changed: [] }>()
type Result = 'all' | 'partial' | 'unavailable'
type Decision = 'approve' | 'reject' | 'close_unavailable'
type Version = { id: string, version_no: number, outcome: Result, created_at: string, decision?: Decision }
type Attachment = { id: string, media_type: string, byte_size: number, page_count: number }
type Report = Version & { description: string, reason?: string, can_download: boolean, attachments: Attachment[] }
const availability: Record<Result, string> = { all: '全部取得', partial: '部分取得', unavailable: '无法取得' }
const decisions: Record<Decision, string> = { approve: '认可', reject: '驳回重查', close_unavailable: '确认无法取得并结束' }
const state = ref<Version[]>([])
const report = ref<Report>()
const decision = ref<Decision>('reject')
const reason = ref('')
const busy = ref(false)
const error = ref('')
const preview = ref<Attachment>()
const page = ref(1)
const previewFailed = ref(false)
const attempt = ref(0)
const root = () => '/api/reports/tasks/' + props.task.id
const reviewing = computed(() => report.value?.id === state.value[0]?.id
  && !report.value?.decision && props.task.status === 'pending_review')
const canApprove = computed(() => !!report.value?.attachments.length && report.value.outcome !== 'unavailable')
const fileRoot = (item: Attachment) => root() + '/versions/' + report.value?.id + '/files/' + item.id
const previewUrl = computed(() => preview.value ? fileRoot(preview.value) + '/pages/' + page.value + '?view=' + attempt.value : '')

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
  if (busy.value) return
  report.value = undefined
  preview.value = undefined
  reason.value = ''
  decision.value = 'reject'
  run(async () => { report.value = await api<Report>(root() + '/versions/' + id) })
}

function openPreview(item: Attachment) {
  preview.value = item
  page.value = 1
  previewFailed.value = false
  attempt.value++
}

function changePage(next: number) {
  previewFailed.value = false
  page.value = next
}

function download(item: Attachment) {
  return run(async () => {
    const { token } = await api<{ token: string }>('/api/auth/csrf')
    const response = await fetch(fileRoot(item) + '/download', {
      method: 'POST', headers: { 'X-CSRF-Token': token }, credentials: 'same-origin', cache: 'no-store',
    })
    if (!response.ok) {
      const { detail } = await response.json().catch(() => ({}))
      throw new ApiError(response.status, detail ?? '原件下载失败。')
    }
    const link = document.createElement('a')
    const url = URL.createObjectURL(await response.blob())
    const extension = ({ 'image/png': 'png', 'image/jpeg': 'jpg', 'application/pdf': 'pdf' } as Record<string, string>)[item.media_type]
    link.href = url
    link.download = 'report-' + item.id + '.' + extension
    document.body.append(link)
    link.click()
    link.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  })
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
        <template v-if="report.reason"><dt>审核原因</dt><dd>{{ report.reason }}</dd></template>
      </dl>
      <ul v-if="report.attachments.length" class="work-task-list">
        <li v-for="(item, index) in report.attachments" :key="item.id">
          <span>附件 {{ index + 1 }} · {{ Math.max(1, Math.ceil(item.byte_size / 1024)) }} KB</span>
          <div v-if="item.page_count" class="work-actions">
            <button class="secondary" :disabled="busy" @click="openPreview(item)">预览</button>
            <button v-if="report.can_download" class="secondary" :disabled="busy" @click="download(item)">下载原件</button>
          </div>
          <span v-else class="muted">预览暂不可用</span>
        </li>
      </ul>
      <section v-if="preview" class="panel report-preview">
        <div class="work-actions">
          <button class="secondary" :disabled="page === 1" @click="changePage(page - 1)">上一页</button>
          <span aria-live="polite">{{ page }} / {{ preview.page_count }} 页</span>
          <button class="secondary" :disabled="page === preview.page_count" @click="changePage(page + 1)">下一页</button>
          <button class="secondary" @click="preview = undefined">关闭预览</button>
        </div>
        <p v-if="previewFailed" class="error" role="alert">预览加载失败，请重新打开附件。</p>
        <img v-else :key="previewUrl" :src="previewUrl" :alt="'报告附件预览，第 ' + page + ' 页'" @error="previewFailed = true">
      </section>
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

<style scoped>
.report-preview img {
  display: block;
  max-inline-size: 100%;
  margin-block-start: 12px;
}
</style>
