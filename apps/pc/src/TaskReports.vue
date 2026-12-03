<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElButton, ElDialog, ElInput, ElMessage, ElMessageBox, ElTag } from 'element-plus'
import { api, download, message } from '../../shared/api'
import { formatDateTime, shortTaskNumber, type Task } from '../../shared/work'

const props = defineProps<{ task: Task, canReview: boolean, review?: boolean }>()
const emit = defineEmits<{ changed: [], studio: [open: boolean] }>()

type Result = 'all' | 'partial' | 'unavailable'
type Decision = 'approve' | 'reject' | 'close_unavailable'
type Version = { id: string, version_no: number, outcome: Result, created_at: string, decision?: Decision }
type Attachment = { id: string, media_type: string, byte_size: number, page_count: number }
type Report = Version & { description: string, reason?: string, can_download: boolean, attachments: Attachment[] }

const availability: Record<Result, string> = { all: '全部取得', partial: '部分取得', unavailable: '无法取得' }
const decisions: Record<Decision, string> = { approve: '认可并计费', reject: '驳回重查', close_unavailable: '确认无法取得并结束' }
const CANVAS_PADDING = 48
const DEFAULT_RATIO = 1.4142

const versions = ref<Version[]>([])
const report = ref<Report>()
const decision = ref<Decision>('approve')
const reason = ref('')
const busy = ref(false)
const error = ref('')

const studioOpen = ref(false)
const preview = ref<Attachment>()
const page = ref(1)
const jumpPage = ref('')
const zoom = ref(100)
const rotate = ref(0)
const previewFailed = ref(false)
const attempt = ref(0)
const natural = ref<{ width: number, height: number }>()
const canvas = ref<HTMLElement>()
const canvasWidth = ref(0)
let observer: ResizeObserver | undefined

const root = () => '/api/reports/tasks/' + props.task.id
const reviewing = computed(() =>
  report.value?.id === versions.value[0]?.id
  && !report.value?.decision
  && props.task.status === 'pending_review'
  && props.canReview,
)
const canApprove = computed(() => !!report.value?.attachments.length && report.value.outcome !== 'unavailable')
const pageCount = computed(() => preview.value?.page_count ?? 1)
const fileRoot = (item: Attachment) => root() + '/versions/' + report.value?.id + '/files/' + item.id
const previewUrl = computed(() => preview.value ? fileRoot(preview.value) + '/pages/' + page.value + '?view=' + attempt.value : '')

// 100% 即适配预览区宽度（预览区左右各留 24px 内边距，再留 4px 防止出现横向滚动条）；
// 旋转 90°/270° 时按旋转后的宽高占位，保证四边都能滚动到。
const shown = computed(() => {
  const ratio = natural.value && natural.value.width ? natural.value.height / natural.value.width : DEFAULT_RATIO
  const width = Math.max(240, canvasWidth.value - CANVAS_PADDING - 4) * zoom.value / 100
  const height = width * ratio
  const sideways = rotate.value % 180 !== 0
  return { width, height, boxWidth: sideways ? height : width, boxHeight: sideways ? width : height }
})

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
  natural.value = undefined
  attempt.value++
}

function openStudio(item?: Attachment) {
  if (item) selectPreview(item)
  else if (!preview.value && report.value?.attachments.length) {
    const first = report.value.attachments.find(a => a.page_count > 0)
    if (first) selectPreview(first)
  }
  studioOpen.value = true
  // 打开后把焦点放到预览区，方向键翻页才生效。
  window.setTimeout(() => canvas.value?.focus({ preventScroll: true }), 300)
}

function changePage(next: number) {
  if (next < 1 || next > pageCount.value) return
  previewFailed.value = false
  page.value = next
}

// 页数多时直接输入页码跳转，不用逐页翻；超出范围的输入不跳，输入框一律清空。
function goToPage() {
  const target = Number(jumpPage.value)
  if (Number.isInteger(target) && target >= 1 && target <= pageCount.value) changePage(target)
  jumpPage.value = ''
}

// 回车跳页后把焦点还给预览区，方向键可以继续翻页。
function jumpOnEnter() {
  goToPage()
  canvas.value?.focus({ preventScroll: true })
}

// 地址栏带 review 时直接进入审核台；返回键撤掉 review 时关闭审核台，抽屉保留。
watch(() => props.review, value => {
  if (value && !studioOpen.value) openStudio()
  else if (!value && studioOpen.value) studioOpen.value = false
}, { immediate: true })
watch(studioOpen, open => emit('studio', open))

// 预览区随全屏弹窗创建和销毁，尺寸监听必须在元素出现时挂上，否则“适合宽度”拿不到宽度。
function attachCanvas(el: unknown) {
  observer?.disconnect()
  canvas.value = el instanceof HTMLElement ? el : undefined
  if (!canvas.value) return
  observer ??= new ResizeObserver(entries => {
    const width = (entries[0]?.target as HTMLElement | undefined)?.clientWidth ?? 0
    // 下一帧再更新尺寸，避免在同一帧内改布局触发浏览器的 ResizeObserver 循环告警。
    window.requestAnimationFrame(() => { canvasWidth.value = width })
  })
  observer.observe(canvas.value)
  canvasWidth.value = canvas.value.clientWidth
}

function onImageLoad(event: Event) {
  const img = event.target as HTMLImageElement
  natural.value = { width: img.naturalWidth, height: img.naturalHeight }
}

function downloadOriginal(item: Attachment) {
  const extension = ({ 'image/png': 'png', 'image/jpeg': 'jpg', 'application/pdf': 'pdf' } as Record<string, string>)[item.media_type] ?? 'bin'
  return run(async () => {
    await download(fileRoot(item) + '/download', `调查报告原件-${props.task.task_number.slice(0, 10)}.${extension}`)
    ElMessage.success('原件已下载，本次访问已记入安全审计日志。')
  })
}

async function submitReview() {
  if (decision.value !== 'approve' && !reason.value.trim()) {
    ElMessage.warning('驳回重查或确认无法取得结束时，请填写审核原因。')
    return
  }
  if (decision.value === 'approve') {
    const label = props.task.case_number || shortTaskNumber(props.task.task_number)
    try {
      await ElMessageBox.confirm(
        `认可后任务立即完成并生成费用记录，不可撤销。确认认可「${label}」的调查报告吗？`,
        '确认认可并计费',
        { confirmButtonText: '确认认可', cancelButtonText: '再看看', type: 'warning' },
      )
    } catch {
      return
    }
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

onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <section class="surface-card" style="margin-top: 16px;">
    <div class="card-head">
      <div>
        <h3>{{ canReview ? '调查报告审核' : '已提交调查报告' }}</h3>
        <span class="card-head__meta">附件逐页加水印预览，历史版本保留可查</span>
      </div>
      <ElButton
        v-if="report"
        :type="reviewing ? 'primary' : 'default'"
        size="small"
        @click="openStudio()"
      >
        {{ reviewing ? '打开审核台' : '预览报告' }}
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
            <span style="font-size: 13px; font-weight: 600; color: var(--ink-secondary);">调查资料附件（{{ report.attachments.length }} 份）</span>
            <span class="muted" style="font-size: 12px;">{{ report.can_download ? '当前账号已获原件下载授权' : '仅限在线预览，如需原件请联系管理员授权' }}</span>
          </div>
          <div v-for="(item, index) in report.attachments" :key="item.id" class="file-row">
            <div class="file-row__meta">
              <span class="file-type-tag">{{ mediaTag(item.media_type) }}</span>
              <div>
                <div class="file-row__name">调查资料附件 {{ index + 1 }}</div>
                <div class="muted tabular" style="font-size: 12px;">{{ formatSize(item.byte_size) }} · {{ item.page_count }} 页</div>
              </div>
            </div>
            <div style="display: flex; gap: 8px; flex: none;">
              <ElButton v-if="item.page_count" type="primary" plain size="small" @click="openStudio(item)">
                预览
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
            <p class="muted" style="font-size: 12px; margin-top: 2px;">左侧看报告、右侧看委托要求，核对后做出审核结论。</p>
          </div>
          <ElButton type="primary" @click="openStudio()">进入审核台</ElButton>
        </div>
      </div>
    </template>

    <!-- Full-screen Watermarked Review Studio -->
    <ElDialog
      v-model="studioOpen"
      fullscreen
      :title="`调查报告审核台 · 第 ${report?.version_no ?? 1} 版`"
      destroy-on-close
      class="review-studio-dialog"
      :close-on-click-modal="false"
    >
      <div v-if="report" class="review-studio">
        <!-- Left Pane: Watermarked Document Viewer -->
        <div class="review-viewer">
          <div class="review-viewer__bar">
            <div class="watermark-shield">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
              </svg>
              <span>{{ report.can_download ? '预览页带查看人水印 · 原件下载已授权，每次下载均有记录' : '预览页带查看人水印 · 原件下载需单独授权' }}</span>
            </div>

            <div v-if="preview" class="viewer-controls">
              <button type="button" class="viewer-btn" :disabled="page <= 1" @click="changePage(page - 1)">上一页</button>
              <span class="tabular viewer-page-indicator">{{ page }} / {{ pageCount }} 页</span>
              <button type="button" class="viewer-btn" :disabled="page >= pageCount" @click="changePage(page + 1)">下一页</button>
              <label v-if="pageCount > 1" class="viewer-jump">跳至
                <input v-model="jumpPage" type="number" inputmode="numeric" min="1" :max="pageCount" aria-label="跳转到指定页" @keydown.enter.prevent="jumpOnEnter" @blur="goToPage">
                页
              </label>
              <span style="opacity: 0.3; padding: 0 2px;">|</span>
              <button type="button" class="viewer-btn" :disabled="zoom <= 60" @click="zoom -= 20">缩小</button>
              <span class="tabular viewer-page-indicator">{{ zoom }}%</span>
              <button type="button" class="viewer-btn" :disabled="zoom >= 200" @click="zoom += 20">放大</button>
              <button type="button" class="viewer-btn" :disabled="zoom === 100" @click="zoom = 100">适合宽度</button>
              <button type="button" class="viewer-btn" @click="rotate = (rotate + 90) % 360">旋转</button>
              <button v-if="report.can_download" type="button" class="viewer-btn viewer-btn--accent" @click="downloadOriginal(preview)">
                下载原件
              </button>
            </div>
          </div>

          <!-- Attachment Switcher Bar inside Viewer when >1 file -->
          <div v-if="report.attachments.length > 1" class="viewer-files">
            <button
              v-for="(att, idx) in report.attachments"
              :key="att.id"
              type="button"
              class="viewer-btn"
              :class="{ 'viewer-btn--active': preview?.id === att.id }"
              @click="selectPreview(att)"
            >
              附件 {{ idx + 1 }}（{{ mediaTag(att.media_type) }} · {{ att.page_count }} 页）
            </button>
          </div>

          <div
            :ref="attachCanvas"
            class="viewer-canvas"
            tabindex="0"
            aria-label="报告预览区，按左右方向键翻页"
            @keydown.left.prevent="changePage(page - 1)"
            @keydown.right.prevent="changePage(page + 1)"
          >
            <div v-if="!preview" class="viewer-placeholder">
              <p style="font-size: 15px; color: #e2e8f0; margin-bottom: 6px;">本版报告无附带可预览影像文件</p>
              <p style="font-size: 13px;">获取情况：{{ availability[report.outcome] }}，请核对右侧调查说明。</p>
            </div>
            <div v-else-if="previewFailed" class="viewer-placeholder viewer-placeholder--error">
              <p style="margin-bottom: 12px;">当前水印页加载失败，请重试。</p>
              <button type="button" class="viewer-btn" @click="attempt++; previewFailed = false">重新加载本页</button>
            </div>
            <div
              v-else
              class="viewer-page"
              :style="{ width: shown.boxWidth + 'px', height: shown.boxHeight + 'px' }"
            >
              <img
                :key="previewUrl"
                :src="previewUrl"
                :alt="`报告附件水印预览第 ${page} 页`"
                :style="{ width: shown.width + 'px', height: shown.height + 'px', transform: `translate(-50%, -50%) rotate(${rotate}deg)` }"
                @load="onImageLoad"
                @error="previewFailed = true"
              >
            </div>
          </div>
        </div>

        <!-- Right Pane: Requirements Reference + Decision Panel -->
        <div class="review-inspector">
          <div class="surface-card inspector-card">
            <div class="card-head" style="margin-bottom: 10px;">
              <h3>任务要求对照</h3>
              <span class="mono muted" style="font-size: 12px;">{{ task.case_number || shortTaskNumber(task.task_number) }}</span>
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

          <div v-if="reviewing" class="surface-card inspector-card">
            <div class="card-head" style="margin-bottom: 12px;">
              <h3>审核决策</h3>
              <span class="card-head__meta">确认后立即生成费用记录</span>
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

            <div class="decision-actions">
              <ElButton @click="studioOpen = false">暂不提交</ElButton>
              <ElButton type="primary" :loading="busy" @click="submitReview">
                {{ decision === 'approve' ? '确认认可并计费' : '提交审核结论' }}
              </ElButton>
            </div>
          </div>

          <div v-else class="surface-card inspector-card">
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
.inspector-card { padding: 14px 18px; flex: none; }
/* 操作条吸底：始终完整落在右侧滚动区内；用负外边距盖住卡片底部内边距，视觉上与卡片连成一体。 */
.decision-actions {
  position: sticky; bottom: 0; display: flex; justify-content: flex-end; gap: 10px;
  margin: 16px -18px -14px; padding: 12px 18px 14px;
  border-top: 1px solid var(--border); border-radius: 0 0 var(--radius-lg) var(--radius-lg); background: var(--surface);
}
.viewer-page-indicator { font-size: 12px; padding: 0 4px; color: #e2e8f0; min-width: 44px; text-align: center; }
.viewer-jump { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: #cbd5e1; white-space: nowrap; }
.viewer-jump input {
  width: 54px; padding: 3px 6px; border-radius: 6px; text-align: center; font-size: 12px;
  border: 1px solid rgba(255, 255, 255, 0.2); background: rgba(255, 255, 255, 0.08); color: #f8fafc;
}
.viewer-jump input::-webkit-outer-spin-button, .viewer-jump input::-webkit-inner-spin-button { -webkit-appearance: none; margin: 0; }
.viewer-jump input[type=number] { -moz-appearance: textfield; appearance: textfield; }
.viewer-files { padding: 8px 14px; background: #1e293b; display: flex; gap: 6px; flex-wrap: wrap; }
.viewer-btn--active { background: var(--primary); border-color: var(--primary); }
.viewer-btn--accent { border-color: #60a5fa; color: #bfdbfe; }
.viewer-page { position: relative; flex: none; margin: 0 auto; }
.viewer-page img {
  position: absolute; left: 50%; top: 50%; max-width: none; display: block;
  border-radius: 6px; background: #fff; box-shadow: 0 12px 32px rgba(0, 0, 0, 0.45);
  transition: width 160ms ease, height 160ms ease;
}
.viewer-placeholder { color: #94a3b8; text-align: center; padding: 80px 24px; margin: auto; }
.viewer-placeholder--error { color: #fca5a5; }
</style>
