<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { api, ApiError, message } from '../../shared/api'
import type { Task } from '../../shared/work'

const props = defineProps<{ task: Task }>()
const emit = defineEmits<{ changed: [] }>()
type Outcome = 'all' | 'partial' | 'unavailable'
type Attachment = { id: string, media_type: string, byte_size: number, status: 'pending' | 'ready' | 'failed', failure?: string }
type Draft = { outcome: Outcome, description: string, attachments: Attachment[], files_enabled: boolean, sample_url?: string | null }
const outcome = ref<Outcome>('unavailable')
const description = ref('')
const files = ref<Attachment[]>([])
const enabled = ref(false)
const sampleUrl = ref<string>()
const loaded = ref(false)
const error = ref('')
const notice = ref('')
const busy = ref(false)
const progress = ref<number>()
const pending = computed(() => files.value.some(file => file.status === 'pending'))
const root = '/api/reports/tasks/' + props.task.id
let request: XMLHttpRequest | undefined
let poll: number | undefined
let revision = 0

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await action()
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = false
  }
}

async function load() {
  const ticket = ++revision
  await run(async () => {
    const data = await api<Draft>(root + '/draft')
    if (ticket !== revision) return
    description.value = data.description
    outcome.value = data.outcome
    files.value = data.attachments
    enabled.value = data.files_enabled
    sampleUrl.value = data.sample_url || undefined
    loaded.value = true
  })
}

async function refresh() {
  const ticket = revision
  const data = await api<Attachment[]>(root + '/files')
  if (ticket === revision) files.value = data
}

function save() {
  return api(root + '/draft', 'PUT', { outcome: outcome.value, description: description.value })
}

function saveOnly() {
  return run(async () => {
    await save()
    notice.value = '草稿已保存。'
  })
}

async function upload(file: File) {
  const { token } = await api<{ token: string }>('/api/auth/csrf')
  const id = crypto.randomUUID()
  await new Promise<void>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    request = xhr
    xhr.open('PUT', root + '/files/' + id)
    xhr.setRequestHeader('X-CSRF-Token', token)
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.timeout = 125_000
    xhr.upload.onprogress = event => {
      if (event.lengthComputable) progress.value = Math.round(event.loaded * 100 / event.total)
    }
    xhr.onload = () => {
      if (xhr.status === 202) return resolve()
      let detail = xhr.status === 413 ? '单个文件不能超过 30 MB。' : '上传失败，请重新选择文件。'
      try {
        const server = JSON.parse(xhr.responseText).detail
        if (typeof server === 'string') detail = server
      } catch {
        // The proxy may reply without a JSON body.
      }
      reject(new ApiError(xhr.status, detail))
    }
    xhr.onerror = xhr.ontimeout = xhr.onabort = () => reject(new ApiError(0, '上传中断，请检查网络后重新选择文件。'))
    xhr.send(file)
  })
}

function selected(event: Event) {
  const input = event.currentTarget as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  return run(async () => {
    if (!file.size || file.size > 30 * 1024 * 1024) throw new ApiError(422, '请选择不超过 30 MB 的非空文件。')
    progress.value = 0
    try {
      await save()
      await upload(file)
      await refresh()
    } finally {
      progress.value = undefined
      request = undefined
    }
  })
}

function remove(id: string) {
  return run(async () => {
    await api(root + '/files/' + id, 'DELETE')
    await refresh()
  })
}

function submit() {
  return run(async () => {
    const attachment_ids = files.value.filter(file => file.status === 'ready').map(file => file.id)
    await api(root + '/submit', 'POST', { outcome: outcome.value, description: description.value, attachment_ids })
    loaded.value = false
    files.value = []
    emit('changed')
  })
}

function resume() {
  return run(async () => {
    await api(root + '/continue', 'POST')
    emit('changed')
  })
}

watch(() => props.task.status, status => {
  if (status === 'in_progress') void load()
}, { immediate: true })

watch(pending, waiting => {
  window.clearInterval(poll)
  if (waiting) poll = window.setInterval(() => {
    if (!busy.value) void run(refresh)
  }, 2500)
})

onUnmounted(() => {
  revision++
  window.clearInterval(poll)
  request?.abort()
})
</script>

<template>
  <section v-if="task.status === 'in_progress' || task.status === 'rework'" class="report-workflow">
    <h2>调查报告</h2>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="notice" class="muted" role="status">{{ notice }}</p>
    <form v-if="task.status === 'in_progress' && loaded" class="inline-form" @submit.prevent="submit">
      <label for="report-outcome">获取情况</label>
      <select id="report-outcome" v-model="outcome" :disabled="busy">
        <option value="all" :disabled="!enabled">全部取得</option>
        <option value="partial" :disabled="!enabled">部分取得</option>
        <option value="unavailable">无法取得</option>
      </select>
      <label for="report-description">调查说明</label>
      <textarea id="report-description" v-model.trim="description" :disabled="busy" required maxlength="2000" rows="3"/>
      <template v-if="enabled">
        <label for="report-file">添加附件</label>
        <input id="report-file" type="file" :accept="sampleUrl ? 'application/pdf' : 'image/jpeg,image/png,application/pdf'"
               :disabled="busy" @change="selected">
        <p v-if="sampleUrl" class="muted">请上传 <a :href="sampleUrl" download>虚构 PDF 样本</a>。</p>
        <p v-else class="muted">支持 JPG、PNG、PDF，单个最多 30 MB，合计最多 200 MB。</p>
        <progress v-if="progress !== undefined" :value="progress" max="100" aria-label="附件上传进度"/>
        <ul v-if="files.length" class="work-task-list" aria-live="polite">
          <li v-for="(file, index) in files" :key="file.id">
            <span>附件 {{ index + 1 }} · {{ Math.max(1, Math.ceil(file.byte_size / 1024)) }} KB</span>
            <span v-if="file.status === 'ready'">可提交</span>
            <span v-else-if="file.status === 'pending'">处理中</span>
            <span v-else class="error">{{ file.failure === 'invalid' ? '文件未通过校验，请更换文件。' : '处理未完成，请移除后重新上传。' }}</span>
            <button type="button" class="secondary" :disabled="busy" @click="remove(file.id)">移除</button>
          </li>
        </ul>
      </template>
      <p v-else class="muted">附件服务暂不可用。</p>
      <div class="work-actions">
        <button type="button" class="secondary" :disabled="busy" @click="saveOnly">保存草稿</button>
        <button class="primary" :disabled="busy || pending || files.some(file => file.status === 'failed')">提交报告</button>
      </div>
    </form>
    <button v-else-if="task.status === 'rework'" class="primary" :disabled="busy" @click="resume">继续调查</button>
    <button v-else-if="error" class="secondary" :disabled="busy" @click="load">重新加载草稿</button>
    <p v-else class="muted" role="status">正在加载草稿。</p>
  </section>
</template>
