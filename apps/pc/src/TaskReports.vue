<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElButton, ElDialog, ElInput, ElMessage, ElTag } from 'element-plus'
import { api, download, message } from '../../shared/api'
import { formatDateTime, type Task } from '../../shared/work'

const props = defineProps<{ task: Task, canReview: boolean }>()
const emit = defineEmits<{ changed: [] }>()

type Result = 'all' | 'partial' | 'unavailable'
type Decision = 'approve' | 'reject' | 'close_unavailable'
type Version = { id: string, version_no: number, outcome: Result, created_at: string, decision?: Decision }
type Attachment = { id: string, media_type: string, byte_size: number, page_count: number }
type Report = Version & { description: string, reason?: string, can_download: boolean, attachments: Attachment[] }

const availability: Record<Result, string> = { all: '全部取得', partial: '部分取得', unavailable: '无法取得' }
const decisions: Record<Decision, string> = { approve: '认可并计费', reject: '驳回重查', close_unavailable: '确认无法取得并结束' }

const versions = ref<Version[]>([])
const report = ref<Report>()
const decision = ref<Decision>('approve')
const reason = ref('')
const busy = ref(false)
const error = ref('')

const studioOpen = ref(false)
const preview = ref<Attachment>()
const page = ref(1)
const zoom = ref(100)
const rotate = ref(0)
const previewFailed = ref(false)
const attempt = ref(0)

const root = () => '/api/reports/tasks/' + props.task.id
const reviewing = computed(() =>
  report.value?.id === versions.value[0]?.id
  && !report.value?.decision
  && props.task.status === 'pending_review'
  && props.canReview,
)
const canApprove = computed(() => !!report.value?.attachments.length && report.value.outcome !== 'unavailable')
const fileRoot = (item: Attachment) => root() + '/versions/' + report.value?.id + '/files/' + item.id
const previewUrl = computed(() => preview.value ? fileRoot(preview.value) + '/pages/' + page.value + '?view=' + attempt.value : '')

function formatSize(bytes: number) {
  if (bytes >= 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
  return Math.max(1, Math.ceil(bytes / 1024)) + ' KB'
}

function mediaTag(type: string) {
  if (type === 'application/pdf') return 'PDF'
  if (type === 'image/png') return 'PNG'
  if (type === 'image/jpeg') return 'JPG'
  return 'FILE'
}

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

async function loadVersion(id: string, openFirstAttachment = true) {
  const data = await api<Report>(root() + '/versions/' + id)
  report.value = data
  reason.value = ''
  const approvable = !!data.attachments.length && data.outcome !== 'unavailable'
  decision.value = approvable ? 'approve' : 'reject'
  const firstPreviewable = data.attachments.find(a => a.page_count > 0)
  if (openFirstAttachment && firstPreviewable) {
    selectPreview(firstPreviewable)
  } else {
    preview.value = undefined
  }
}

function showVersion(id: string) {
  void run(() => loadVersion(id, true))
}

function selectPreview(item: Attachment) {
  preview.value = item
  page.value = 1
  zoom.value = 100
  rotate.value = 0
  previewFailed.value = false
  attempt.value++
}

function openStudio(item?: Attachment) {
  if (item) selectPreview(item)
  else if (!preview.value && report.value?.attachments.length) {
    const first = report.value.attachments.find(a => a.page_count > 0)
    if (first) selectPreview(first)
  }
  studioOpen.value = true
}

function changePage(next: number) {
  previewFailed.value = false
  page.value = next
}

function downloadOriginal(item: Attachment) {
  const extension = ({ 'image/png': 'png', 'image/jpeg': 'jpg', 'application/pdf': 'pdf' } as Record<string, string>)[item.media_type] ?? 'bin'
  return run(async () => {
    await download(fileRoot(item) + '/download', `调查报告原件-${props.task.task_number.slice(0, 10)}.${extension}`)
    ElMessage.success('原件已下载，本次访问已记入安全审计日志。')
  })
}

function submitReview() {
  if (decision.value !== 'approve' && !reason.value.trim()) {
    ElMessage.warning('驳回重查或确认无法取得结束时，请填写审核原因。')
    return
  }
  void run(async () => {
    if (!report.value) return
    await api(root() + '/review', 'POST', {
      version_id: report.value.id,
      decision: decision.value,
      reason: reason.value.trim() || undefined,
    })
    const successText = decision.value === 'approve'
      ? '审核已认可！任务已完成并自动生成唯一费用记录。'
      : decision.value === 'reject'
        ? '已驳回调查员重新调查。'
        : '已确认无法取得并结束任务（零正常费用）。'
    ElMessage.success(successText)
    studioOpen.value = false
    reason.value = ''
    emit('changed')
  })
}

onMounted(() => void run(async () => {
  versions.value = await api<Version[]>(root())
  if (versions.value.length) {
    await loadVersion(versions.value[0]!.id, true)
  }
}))
</script>

<template>
  <section class="surface-card" style="margin-top: 16px;">
    <div class="card-head">
      <div>
        <h3>{{ canReview ? '调查报告与水印审核' : '已提交调查报告' }}</h3>
        <span class="card-head__meta">所有附件逐页动态水印防泄密，历史版本不可覆盖</span>
      </div>
      <ElButton
        v-if="report"
        :type="reviewing ? 'primary' : 'default'"
        size="small"
        @click="openStudio()"
      >
        {{ reviewing ? '打开全屏水印审核台' : '全屏水印预览' }}
      </ElButton>
    </div>

    <div v-if="error" class="alert-box alert-box--error" role="alert" style="margin-bottom: 12px;">{{ error }}</div>
    <p v-if="busy && !versions.length" class="muted" style="font-size: 13px;">正在读取报告版本…</p>
    <p v-else-if="!versions.length && !error" class="muted" style="font-size: 13px;">暂无已提交的调查报告。</p>

    <template v-if="versions.length">
      <!-- Version Switcher Pills -->
      <div class="chip-row" style="margin-bottom: 14px;">
        <button
          v-for="v in versions"
          :key="v.id"
          type="button"
          class="quick-chip"
          :class="{ 'quick-chip--active': report?.id === v.id }"
          :disabled="busy"
          @click="showVersion(v.id)"
        >
          第 {{ v.version_no }} 版 · {{ availability[v.outcome] }}
          <span v-if="v.decision">（{{ decisions[v.decision] }}）</span>
        </button>
      </div>

      <!-- Current Version Summary -->
      <div v-if="report" style="display: grid; gap: 14px;">
        <div class="info-grid">
          <div>
            <div class="info-item__label">获取情况</div>
            <div class="info-item__value">
              <ElTag :type="report.outcome === 'unavailable' ? 'warning' : 'success'" size="small" effect="light">
                {{ availability[report.outcome] }}
              </ElTag>
            </div>
          </div>
          <div>
            <div class="info-item__label">提交时间（北京时间）</div>
            <div class="info-item__value tabular">{{ formatDateTime(report.created_at) }}</div>
          </div>
          <div class="info-item--full">
            <div class="info-item__label">现场调查说明</div>
            <div class="info-item__value">{{ report.description }}</div>
          </div>
          <div v-if="report.decision" class="info-item--full">
            <div class="info-item__label">审核结论与原因</div>
            <div class="info-item__value">
              <strong>{{ decisions[report.decision] }}</strong>
              <span v-if="report.reason"> · {{ report.reason }}</span>
            </div>
          </div>
        </div>

        <!-- Attachment List -->
        <div v-if="report.attachments.length" style="display: grid; gap: 8px;">
          <div style="display: flex; align-items: center; justify-content: space-between;">
            <span style="font-size: 13px; font-weight: 600; color: var(--ink-secondary);">加密医疗资料附件（{{ report.attachments.length }} 份）</span>
            <span class="muted" style="font-size: 12px;">{{ report.can_download ? '当前账号已获原件下载独立授权' : '受控模式：仅限动态水印在线预览' }}</span>
          </div>
          <div v-for="(item, index) in report.attachments" :key="item.id" class="file-row">
            <div class="file-row__meta">
              <span class="file-type-tag">{{ mediaTag(item.media_type) }}</span>
              <div>
                <div class="file-row__name">病历资料附件 {{ index + 1 }}</div>
                <div class="muted tabular" style="font-size: 11px;">{{ formatSize(item.byte_size) }} · {{ item.page_count }} 页水印预览</div>
              </div>
            </div>
            <div style="display: flex; gap: 8px; flex: none;">
              <ElButton v-if="item.page_count" type="primary" plain size="small" @click="openStudio(item)">
                水印预览
              </ElButton>
              <ElButton v-if="report.can_download" size="small" :disabled="busy" @click="downloadOriginal(item)">
                下载原件
              </ElButton>
              <span v-else-if="!item.page_count" class="muted" style="font-size: 12px;">预览生成中</span>
            </div>
          </div>
        </div>

        <!-- Quick Inline Review Callout when pending_review -->
        <div v-if="reviewing" class="review-callout">
          <div>
            <strong>当前报告等待审核确认</strong>
            <p class="muted" style="font-size: 12px; margin-top: 2px;">建议打开左右分栏水印审核台，边核对病历页边做出审核与计费决策。</p>
          </div>
          <ElButton type="primary" @click="openStudio()">进入左右分栏审核台</ElButton>
        </div>
      </div>
    </template>

    <!-- Full Split-Pane Watermarked Review Studio -->
    <ElDialog
      v-model="studioOpen"
      :title="`水印病历审阅与审核台 · 第 ${report?.version_no ?? 1} 版`"
      width="94vw"
      top="3vh"
      destroy-on-close
      class="review-studio-dialog"
    >
      <div v-if="report" class="review-studio">
        <!-- Left Pane: Watermarked High-Res Document Viewer -->
        <div class="review-viewer">
          <div class="review-viewer__bar">
            <div class="watermark-shield">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
              </svg>
              <span>动态访问者水印保护 · {{ report.can_download ? '原件下载已授权并审计' : '原件下载默认禁用' }}</span>
            </div>

            <div v-if="preview" class="viewer-controls">
              <button type="button" class="viewer-btn" :disabled="page <= 1" @click="changePage(page - 1)">上一页</button>
              <span class="tabular" style="font-size: 12px; padding: 0 6px; color: #e2e8f0;">{{ page }} / {{ preview.page_count }} 页</span>
              <button type="button" class="viewer-btn" :disabled="page >= preview.page_count" @click="changePage(page + 1)">下一页</button>
              <span style="opacity: 0.3; padding: 0 2px;">|</span>
              <button type="button" class="viewer-btn" :disabled="zoom <= 60" @click="zoom -= 20">缩小</button>
              <span class="tabular" style="font-size: 12px; min-width: 40px; text-align: center;">{{ zoom }}%</span>
              <button type="button" class="viewer-btn" :disabled="zoom >= 180" @click="zoom += 20">放大</button>
              <button type="button" class="viewer-btn" @click="rotate = (rotate + 90) % 360">旋转</button>
              <button v-if="report.can_download" type="button" class="viewer-btn" style="border-color: #60a5fa; color: #bfdbfe;" @click="downloadOriginal(preview)">
                下载原件
              </button>
            </div>
          </div>

          <!-- Attachment Switcher Bar inside Viewer when >1 file -->
          <div v-if="report.attachments.length > 1" style="padding: 8px 14px; background: #1e293b; display: flex; gap: 6px; flex-wrap: wrap;">
            <button
              v-for="(att, idx) in report.attachments"
              :key="att.id"
              type="button"
              class="viewer-btn"
              :style="preview?.id === att.id ? 'background: var(--primary); border-color: var(--primary);' : ''"
              @click="selectPreview(att)"
            >
              附件 {{ idx + 1 }}（{{ mediaTag(att.media_type) }} · {{ att.page_count }} 页）
            </button>
          </div>

          <div class="viewer-canvas">
            <div v-if="!preview" style="color: #94a3b8; text-align: center; padding: 80px 24px;">
              <p style="font-size: 15px; color: #e2e8f0; margin-bottom: 6px;">本版报告无附带可预览影像文件</p>
              <p style="font-size: 13px;">获取情况：{{ availability[report.outcome] }}，请核对右侧调查说明。</p>
            </div>
            <div v-else-if="previewFailed" style="color: #fca5a5; text-align: center; padding: 60px 24px;">
              <p style="margin-bottom: 12px;">当前水印页加载失败，请重试。</p>
              <button type="button" class="viewer-btn" @click="attempt++; previewFailed = false">重新加载本页</button>
            </div>
            <img
              v-else
              :key="previewUrl"
              :src="previewUrl"
              :alt="`报告附件水印预览第 ${page} 页`"
              :style="{ width: zoom + '%', transform: rotate ? `rotate(${rotate}deg)` : undefined }"
              @error="previewFailed = true"
            >
          </div>
        </div>

        <!-- Right Pane: Requirements Reference + Decision Panel -->
        <div class="review-inspector">
          <div class="surface-card" style="padding: 16px 18px;">
            <div class="card-head" style="margin-bottom: 10px;">
              <h3>任务要求对照</h3>
              <span class="mono muted" style="font-size: 12px;">{{ task.case_number || task.task_number.slice(0, 10) }}</span>
            </div>
            <div style="display: grid; gap: 10px; font-size: 13px;">
              <div>
                <div class="info-item__label">保险委托调查要求</div>
                <div class="info-item__value">{{ task.instructions || '—' }}</div>
              </div>
              <div style="padding-top: 10px; border-top: 1px solid var(--border);">
                <div class="info-item__label">调查员交付说明（{{ availability[report.outcome] }}）</div>
                <div class="info-item__value">{{ report.description }}</div>
              </div>
            </div>
          </div>

          <div v-if="reviewing" class="surface-card" style="padding: 16px 18px;">
            <div class="card-head" style="margin-bottom: 12px;">
              <h3>审核决策</h3>
              <span class="card-head__meta">审核结果与费用写入同一数据库事务</span>
            </div>

            <div class="decision-grid">
              <button
                type="button"
                class="decision-card decision-card--approve"
                :class="{ 'decision-card--active': decision === 'approve' }"
                :disabled="!canApprove || busy"
                @click="decision = 'approve'"
              >
                <strong>认可并自动计费</strong>
                <span>{{ canApprove ? '资料有效满足要求（含部分取得），任务完结并生成唯一费用记录' : '本报告无有效附件或为无法取得，不可认可计费' }}</span>
              </button>

              <button
                type="button"
                class="decision-card decision-card--reject"
                :class="{ 'decision-card--active': decision === 'reject' }"
                :disabled="busy"
                @click="decision = 'reject'"
              >
                <strong>驳回重新调查</strong>
                <span>不产生费用，退回调查员补充取证并提交新版本（须填写原因）</span>
              </button>

              <button
                type="button"
                class="decision-card decision-card--close"
                :class="{ 'decision-card--active': decision === 'close_unavailable' }"
                :disabled="busy"
                @click="decision = 'close_unavailable'"
              >
                <strong>确认无法取得并结束</strong>
                <span>认可客观无法获取资料，任务终结且零正常费用（须填写原因）</span>
              </button>
            </div>

            <div style="margin-top: 14px;">
              <label style="display: block; font-size: 13px; font-weight: 600; color: var(--ink-secondary); margin-bottom: 6px;">
                审核意见 / 原因 <span v-if="decision !== 'approve'" class="text-danger">*</span>
              </label>
              <ElInput
                v-model="reason"
                type="textarea"
                :rows="3"
                maxlength="1000"
                :placeholder="decision === 'approve' ? '选填：可记录核验备注' : '必填：请说明退回补充事项或结束确认依据'"
              />
            </div>

            <div v-if="error" class="alert-box alert-box--error" style="margin-top: 12px;">{{ error }}</div>

            <div style="display: flex; justify-content: flex-end; gap: 10px; margin-top: 16px;">
              <ElButton @click="studioOpen = false">暂不提交</ElButton>
              <ElButton type="primary" :loading="busy" @click="submitReview">
                {{ decision === 'approve' ? '确认认可并计费' : '提交审核结论' }}
              </ElButton>
            </div>
          </div>

          <div v-else class="surface-card" style="padding: 16px 18px;">
            <h3 style="font-size: 14px; margin-bottom: 8px;">审核状态</h3>
            <p v-if="report.decision" style="font-size: 13px; color: var(--ink-secondary);">
              已由保险侧审核：<strong>{{ decisions[report.decision] }}</strong>
              <span v-if="report.reason">（{{ report.reason }}）</span>
            </p>
            <p v-else class="muted" style="font-size: 13px;">当前账号为只读查看模式，或该版本为历史留档版本。</p>
          </div>
        </div>
      </div>
    </ElDialog>
  </section>
</template>

<style scoped>
.review-callout {
  display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;
  padding: 14px 16px; border-radius: 10px; background: #f8fbff; border: 1px solid var(--primary-border);
}
</style>
