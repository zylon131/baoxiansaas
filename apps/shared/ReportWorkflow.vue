<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { api, ApiError, message } from './api'
import type { Task } from './work'

const props = defineProps<{ task: Task }>()
const emit = defineEmits<{ changed: [] }>()

type Outcome = 'all' | 'partial' | 'unavailable'
type Attachment = { id: string, media_type: string, byte_size: number, status: 'pending' | 'ready' | 'failed', failure?: string }
type Draft = { outcome: Outcome, description: string, attachments: Attachment[], files_enabled: boolean, sample_url?: string | null }

const outcome = ref<Outcome>('partial')
const description = ref('')
const files = ref<Attachment[]>([])
const fileNames = ref<Record<string, string>>({})
const enabled = ref(false)
const sampleUrl = ref<string>()
const loaded = ref(false)
const error = ref('')
const notice = ref('')
const busy = ref(false)
const dragging = ref(false)
const progress = ref<number>()
const uploadingLabel = ref('')

const pending = computed(() => files.value.some(file => file.status === 'pending'))
const hasFailed = computed(() => files.value.some(file => file.status === 'failed'))
const readyCount = computed(() => files.value.filter(file => file.status === 'ready').length)
const needsAttachment = computed(() => outcome.value !== 'unavailable')
const submitHint = computed(() => {
  if (pending.value) return '等待附件校验完成…'
  if (hasFailed.value) return '请先移除校验未通过的附件'
  if (!description.value.trim()) return '请填写现场调查说明'
  if (needsAttachment.value && readyCount.value === 0) return '“全部/部分取得”需先上传至少 1 份可提交附件'
  return ''
})
const canSubmit = computed(() => !busy.value && !submitHint.value)
const root = computed(() => '/api/reports/tasks/' + props.task.id)

let request: XMLHttpRequest | undefined
let poll: number | undefined
let revision = 0

function fileTypeLabel(mediaType: string) {
  if (mediaType === 'application/pdf') return 'PDF'
  if (mediaType === 'image/png') return 'PNG'
  if (mediaType === 'image/jpeg') return 'JPG'
  return 'FILE'
}

function formatSize(bytes: number) {
  if (bytes >= 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
  return Math.max(1, Math.ceil(bytes / 1024)) + ' KB'
}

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
    const data = await api<Draft>(root.value + '/draft')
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
  const data = await api<Attachment[]>(root.value + '/files')
  if (ticket === revision) files.value = data
}

function save() {
  return api(root.value + '/draft', 'PUT', { outcome: outcome.value, description: description.value })
}

function saveOnly() {
  return run(async () => {
    await save()
    notice.value = '加密草稿已保存至服务端。'
  })
}

async function uploadOne(file: File) {
  const { token } = await api<{ token: string }>('/api/auth/csrf')
  const id = crypto.randomUUID()
  fileNames.value[id] = file.name
  await new Promise<void>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    request = xhr
    xhr.open('PUT', root.value + '/files/' + id)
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
        // Proxy may reply without JSON.
      }
      reject(new ApiError(xhr.status, detail))
    }
    xhr.onerror = xhr.ontimeout = xhr.onabort = () => reject(new ApiError(0, '上传中断，请检查网络后重试。'))
    xhr.send(file)
  })
}

function handleFiles(fileList: FileList | File[]) {
  const queue = Array.from(fileList)
  if (!queue.length) return
  return run(async () => {
    for (const file of queue) {
      if (!file.size || file.size > 30 * 1024 * 1024) {
        throw new ApiError(422, `文件「${file.name}」为空或超过 30 MB 限制。`)
      }
    }
    try {
      await save()
      for (let i = 0; i < queue.length; i++) {
        const file = queue[i]!
        progress.value = 0
        uploadingLabel.value = queue.length > 1 ? `正在上传 (${i + 1}/${queue.length})：${file.name}` : `正在上传：${file.name}`
        await uploadOne(file)
      }
      await refresh()
      notice.value = queue.length > 1 ? `已上传 ${queue.length} 个文件，正在安全扫描与加密处理…` : '文件已上传，正在安全扫描与加密处理…'
    } finally {
      progress.value = undefined
      uploadingLabel.value = ''
      request = undefined
    }
  })
}

function selected(event: Event) {
  const input = event.currentTarget as HTMLInputElement
  const list = input.files ? Array.from(input.files) : []
  input.value = ''
  if (list.length) void handleFiles(list)
}

function dropped(event: DragEvent) {
  dragging.value = false
  if (busy.value || !enabled.value) return
  const list = event.dataTransfer?.files ? Array.from(event.dataTransfer.files) : []
  if (list.length) void handleFiles(list)
}

function remove(id: string) {
  return run(async () => {
    await api(root.value + '/files/' + id, 'DELETE')
    delete fileNames.value[id]
    await refresh()
  })
}

function submit() {
  return run(async () => {
    const attachment_ids = files.value.filter(file => file.status === 'ready').map(file => file.id)
    await api(root.value + '/submit', 'POST', { outcome: outcome.value, description: description.value, attachment_ids })
    loaded.value = false
    files.value = []
    emit('changed')
  })
}

function resume() {
  return run(async () => {
    await api(root.value + '/continue', 'POST')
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
  }, 2200)
})

onUnmounted(() => {
  revision++
  window.clearInterval(poll)
  request?.abort()
})
</script>

<template>
  <section v-if="task.status === 'in_progress' || task.status === 'rework'" class="report-box">
    <div class="report-box__head">
      <div>
        <h3>提交调查报告</h3>
        <p class="muted" style="font-size: 12px;">草稿与附件均经服务端加密保存，提交后版本不可覆盖。</p>
      </div>
    </div>

    <div v-if="error" class="alert-box alert-box--error" role="alert" style="margin-bottom: 12px;">{{ error }}</div>
    <div v-if="notice" class="alert-box alert-box--success" role="status" style="margin-bottom: 12px;">{{ notice }}</div>

    <form v-if="task.status === 'in_progress' && loaded" class="report-form" @submit.prevent="submit">
      <div class="report-field">
        <label>资料获取情况</label>
        <div class="outcome-grid" role="radiogroup" aria-label="获取情况">
          <button
            type="button"
            class="outcome-chip"
            :class="{ 'outcome-chip--active': outcome === 'all' }"
            :disabled="busy || !enabled"
            @click="outcome = 'all'"
          >
            全部取得
          </button>
          <button
            type="button"
            class="outcome-chip"
            :class="{ 'outcome-chip--active': outcome === 'partial' }"
            :disabled="busy || !enabled"
            @click="outcome = 'partial'"
          >
            部分取得
          </button>
          <button
            type="button"
            class="outcome-chip"
            :class="{ 'outcome-chip--active': outcome === 'unavailable' }"
            :disabled="busy"
            @click="outcome = 'unavailable'"
          >
            无法取得
          </button>
        </div>
      </div>

      <div class="report-field">
        <label for="report-description">现场调查说明 <span class="text-danger">*</span></label>
        <textarea
          id="report-description"
          v-model.trim="description"
          class="field-textarea"
          placeholder="请简要说明医院核实情况、所取资料范围或无法取得的具体原因…"
          :disabled="busy"
          required
          maxlength="2000"
          rows="4"
        />
      </div>

      <template v-if="enabled">
        <div class="report-field">
          <label>病历与证明附件 {{ needsAttachment ? '（至少需 1 份就绪文件）' : '（选填）' }}</label>

          <div v-if="sampleUrl" class="alert-box alert-box--info" style="margin-bottom: 8px;">
            <span>演练环境提示：附件将经样本安全校验，请先下载并使用 <a :href="sampleUrl" download style="font-weight: 600;">配套虚构 PDF 样本</a> 上传。</span>
          </div>

          <div
            class="upload-dropzone"
            :class="{ 'upload-dropzone--drag': dragging }"
            @dragover.prevent="dragging = true"
            @dragleave.prevent="dragging = false"
            @drop.prevent="dropped"
          >
            <input
              id="report-file"
              type="file"
              multiple
              :accept="sampleUrl ? 'application/pdf' : 'image/jpeg,image/png,application/pdf'"
              :disabled="busy"
              @change="selected"
            >
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="var(--primary)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" style="margin-bottom: 6px;" aria-hidden="true">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>
            </svg>
            <div style="font-size: 13px; font-weight: 600; color: var(--ink);">点击选择或拖拽文件至此处（支持多选）</div>
            <div class="muted" style="font-size: 12px; margin-top: 2px;">支持 JPG / PNG / PDF · 单个不超过 30 MB · 合计不超过 200 MB</div>
          </div>

          <div v-if="progress !== undefined" class="upload-progress">
            <div style="display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 4px;">
              <span class="text-secondary">{{ uploadingLabel }}</span>
              <span class="tabular" style="font-weight: 600; color: var(--primary);">{{ progress }}%</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill" :style="{ width: progress + '%' }"></div>
            </div>
          </div>

          <div v-if="files.length" class="file-list" aria-live="polite">
            <div v-for="(file, index) in files" :key="file.id" class="file-row">
              <div class="file-row__meta">
                <span class="file-type-tag">{{ fileTypeLabel(file.media_type) }}</span>
                <div style="min-width: 0;">
                  <div class="file-row__name">{{ fileNames[file.id] || `调查资料附件 ${index + 1}` }}</div>
                  <div class="muted tabular" style="font-size: 11px;">{{ formatSize(file.byte_size) }}</div>
                </div>
              </div>
              <div style="display: flex; align-items: center; gap: 8px; flex: none;">
                <span v-if="file.status === 'ready'" class="status-pill" data-status="completed">可提交</span>
                <span v-else-if="file.status === 'pending'" class="status-pill" data-status="in_progress">加密校验中…</span>
                <span v-else class="status-pill" data-status="rework">{{ file.failure === 'invalid' ? '校验未通过' : '处理失败' }}</span>
                <button type="button" class="btn-secondary btn-sm" :disabled="busy" @click="remove(file.id)">移除</button>
              </div>
            </div>
          </div>
        </div>
      </template>
      <div v-else class="alert-box alert-box--warning">附件存储服务暂未启用，仅支持“无法取得”说明提交。</div>

      <div class="report-actions">
        <span v-if="submitHint && !busy" class="muted" style="font-size: 12px; margin-right: auto; align-self: center;">
          {{ submitHint }}
        </span>
        <button type="button" class="btn-secondary" :disabled="busy" @click="saveOnly">保存加密草稿</button>
        <button class="btn-primary" :disabled="!canSubmit">
          {{ pending ? '等待附件校验完成…' : '正式提交报告' }}
        </button>
      </div>
    </form>

    <div v-else-if="task.status === 'rework'" class="rework-banner">
      <p style="font-size: 13px; color: var(--ink-secondary); margin-bottom: 12px;">
        该任务已被保险公司驳回重查，请确认后点击「继续调查」进入补充取证与新版报告提交。
      </p>
      <button class="btn-primary" :disabled="busy" @click="resume">确认并继续调查</button>
    </div>

    <div v-else-if="error">
      <button class="btn-secondary" :disabled="busy" @click="load">重新加载草稿</button>
    </div>
    <p v-else class="muted" role="status" style="font-size: 13px;">正在读取服务端加密草稿…</p>
  </section>
</template>

<style scoped>
.report-box {
  margin-top: 20px; padding-top: 20px; border-top: 1px solid var(--border);
}
.report-box__head { margin-bottom: 14px; }
.report-box__head h3 { font-size: 15px; font-weight: 600; color: var(--ink); margin-bottom: 2px; }
.report-form { display: grid; gap: 16px; }
.report-field { display: grid; gap: 6px; }
.report-field > label { font-size: 13px; font-weight: 600; color: var(--ink-secondary); }
.field-textarea {
  width: 100%; padding: 10px 12px; border-radius: var(--radius-md);
  border: 1px solid var(--border-strong); background: var(--surface); color: var(--ink);
  resize: vertical; font-size: 14px; line-height: 22px;
}
.field-textarea:focus { outline: none; border-color: var(--primary); box-shadow: 0 0 0 3px rgba(29, 78, 216, 0.14); }
.upload-progress { margin-top: 8px; padding: 10px 12px; border-radius: 8px; background: var(--surface-tint); border: 1px solid var(--border); }
.progress-track { height: 6px; border-radius: 999px; background: var(--border); overflow: hidden; }
.progress-fill { height: 100%; background: var(--primary); transition: width 160ms ease; }
.file-list { display: grid; gap: 8px; margin-top: 8px; }
.report-actions { display: flex; justify-content: flex-end; gap: 10px; flex-wrap: wrap; padding-top: 4px; }
.rework-banner { padding: 16px; border-radius: 10px; background: #fef2f2; border: 1px solid #fecaca; }
</style>
