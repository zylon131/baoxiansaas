<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { Button as VanButton, Empty as VanEmpty, Loading as VanLoading, Tag as VanTag, showToast } from 'vant'
import ReportWorkflow from '../../shared/ReportWorkflow.vue'
import { api, message } from '../../shared/api'
import { watchWhileVisible } from '../../shared/poll'
import { copyText, formatDateTime, shortTaskNumber, sortTasks, taskStatuses, taskTypes, type Hospital, type Task } from '../../shared/work'

const emit = defineEmits<{ countChange: [count: number] }>()

type Filter = 'all' | 'todo' | 'review'
const tasks = ref<Task[]>([])
const hospitals = ref<Hospital[]>([])
const current = ref<Task>()
const error = ref('')
const busy = ref(false)
const filter = ref<Filter>('all')
// 刚提交的任务在列表里短暂高亮，提示它已转为待审核。
const highlightId = ref('')
let highlightTimer: number | undefined

// 自动检查派单与状态变化：页面可见时每分钟读一次统计，数字有变化才静默刷新列表，不碰打开着的任务详情。
// 检查失败在页面上标明，下一次成功后清除。
type Stats = Record<'total' | 'pending_review' | 'pending_dispatch' | 'in_progress' | 'rework' | 'completed' | 'active' | 'overdue', number>
const autoUpdateError = ref('')
let previousStats: Stats | undefined
let stopAutoUpdate: (() => void) | undefined

const hospitalName = (id?: string) => hospitals.value.find(item => item.id === id)?.name ?? '待确认医院'
// formatDateTime 统一给 "YYYY-MM-DD HH:mm"，色带上拆成日期大字 + 时间小字。
const dueDay = (iso: string) => formatDateTime(iso).slice(5, 10)
const dueTime = (iso: string) => formatDateTime(iso).slice(11, 16)
const overdueCount = computed(() => tasks.value.filter(t => t.overdue).length)
const sortedTasks = computed(() => sortTasks(tasks.value))
const todoCount = computed(() => tasks.value.filter(t => t.status !== 'pending_review').length)
const reviewCount = computed(() => tasks.value.filter(t => t.status === 'pending_review').length)
const visibleTasks = computed(() => filter.value === 'all' ? sortedTasks.value
  : filter.value === 'todo' ? sortedTasks.value.filter(t => t.status !== 'pending_review')
    : sortedTasks.value.filter(t => t.status === 'pending_review'))

async function refresh() {
  busy.value = true
  error.value = ''
  current.value = undefined
  try {
    const [taskList, hospitalList] = await Promise.all([
      api<Task[]>('/api/work/tasks?mine=true'),
      api<Hospital[]>('/api/work/hospitals'),
    ])
    tasks.value = taskList
    hospitals.value = hospitalList
    emit('countChange', taskList.length)
  } catch (err) {
    tasks.value = []
    emit('countChange', 0)
    error.value = message(err)
  } finally {
    busy.value = false
  }
}

async function openDetail(id: string) {
  busy.value = true
  error.value = ''
  try {
    current.value = await api<Task>('/api/work/tasks/' + id)
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = false
  }
}

async function copyNo(num: string) {
  if (await copyText(num)) showToast('已复制任务编号')
}

// 提交成功后给出明确反馈，回到列表并高亮刚提交的任务。
async function onSubmitted() {
  const submitted = current.value?.id
  showToast({ type: 'success', message: '报告已提交，等待保险公司审核' })
  await refresh()
  if (!submitted) return
  highlightId.value = submitted
  window.clearTimeout(highlightTimer)
  highlightTimer = window.setTimeout(() => { highlightId.value = '' }, 3200)
  await nextTick()
  document.querySelector('.mobile-task-card--highlight')?.scrollIntoView({ block: 'center', behavior: 'smooth' })
}

async function checkForUpdates() {
  if (busy.value) return
  try {
    const summary = await api<Stats>('/api/work/tasks/stats')
    if (!previousStats) {
      previousStats = summary
    } else if (JSON.stringify(summary) !== JSON.stringify(previousStats)) {
      const seen = new Set(tasks.value.map(task => task.id))
      const [taskList, hospitalList] = await Promise.all([
        api<Task[]>('/api/work/tasks?mine=true'),
        api<Hospital[]>('/api/work/hospitals'),
      ])
      tasks.value = taskList
      hospitals.value = hospitalList
      emit('countChange', taskList.length)
      const added = taskList.filter(task => !seen.has(task.id)).length
      if (added) showToast(`新派给您 ${added} 个调查任务`)
      else if (summary.rework > previousStats.rework) showToast('有任务被驳回，需要重新调查')
      previousStats = summary
    }
    autoUpdateError.value = ''
  } catch {
    autoUpdateError.value = '自动更新暂不可用，稍后会重试'
  }
}

onMounted(() => {
  void refresh()
  stopAutoUpdate = watchWhileVisible(() => void checkForUpdates())
})
onBeforeUnmount(() => stopAutoUpdate?.())
</script>

<template>
  <div>
    <!-- Task Detail View -->
    <template v-if="current">
      <div class="mobile-card">
        <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px;">
          <VanButton plain @click="refresh">‹ 返回列表</VanButton>
          <VanButton plain :loading="busy" @click="openDetail(current.id)">刷新状态</VanButton>
        </div>

        <div v-if="error" class="alert-box alert-box--error" style="margin-bottom: 12px;">{{ error }}</div>

        <div class="mobile-detail-hero">
          <div style="display: flex; align-items: flex-start; justify-content: space-between; gap: 8px;">
            <div>
              <div style="font-size: 17px; font-weight: 600; color: var(--ink); line-height: 24px;">
                {{ hospitalName(current.hospital_id) }}
              </div>
              <div style="display: flex; align-items: center; gap: 6px; margin-top: 6px; flex-wrap: wrap;">
                <VanTag type="primary" plain>{{ taskTypes[current.task_type] }}</VanTag>
                <button type="button" class="task-id-code" style="cursor: pointer;" @click="copyNo(current.task_number)">
                  {{ shortTaskNumber(current.task_number) }} · 复制
                </button>
              </div>
            </div>
            <span class="status-pill" :data-status="current.status">{{ taskStatuses[current.status] }}</span>
          </div>
        </div>

        <div class="info-grid" style="margin-top: 14px;">
          <div>
            <div class="info-item__label">要求截止时间</div>
            <div class="info-item__value tabular" :class="current.overdue ? 'text-danger' : ''">
              {{ formatDateTime(current.due_at) }}
              <span v-if="current.overdue" class="overdue-badge">已超期</span>
            </div>
          </div>
          <div v-if="current.department">
            <div class="info-item__label">科室 / 病区</div>
            <div class="info-item__value">{{ current.department }}</div>
          </div>
          <div v-if="current.injured_contact">
            <div class="info-item__label">伤员姓名</div>
            <div class="info-item__value">{{ current.injured_contact.name }}</div>
          </div>
          <div v-if="current.contact || current.injured_contact?.phone">
            <div class="info-item__label">联系途径</div>
            <div class="info-item__value">{{ current.contact || current.injured_contact?.phone }}</div>
          </div>
          <div class="info-item--full">
            <div class="info-item__label">保险委托调查要求</div>
            <div class="info-item__value">{{ current.instructions || '—' }}</div>
          </div>
        </div>

        <ReportWorkflow :key="current.id" :task="current" @changed="openDetail(current.id)" @submitted="onSubmitted" />
      </div>
    </template>

    <!-- Task List View -->
    <template v-else>
      <div class="mobile-summary-bar">
        <div>
          <div style="font-size: 15px; font-weight: 600; color: var(--ink);">我的在途任务（{{ tasks.length }}）</div>
          <div class="muted" style="font-size: 12px; margin-top: 2px;">
            {{ overdueCount > 0 ? `其中 ${overdueCount} 单已超期，已排在最前` : '点击任务卡片进入现场报告上传' }}
          </div>
          <div v-if="autoUpdateError" class="text-danger" style="font-size: 12px; margin-top: 2px;" role="status">{{ autoUpdateError }}</div>
        </div>
        <VanButton plain :loading="busy" @click="refresh">刷新</VanButton>
      </div>

      <div v-if="error" class="alert-box alert-box--error" style="margin-bottom: 12px;">{{ error }}</div>

      <div v-if="busy && !tasks.length" style="padding: 48px 0; text-align: center;">
        <VanLoading size="24px" vertical>正在读取在途任务…</VanLoading>
      </div>

      <div v-else-if="!tasks.length" class="mobile-card">
        <VanEmpty description="当前暂无分配给您的在途调查任务">
          <VanButton type="primary" plain @click="refresh">重新检查派单</VanButton>
        </VanEmpty>
      </div>

      <div v-else style="display: grid; gap: 10px;">
        <div v-if="tasks.length > 1" class="mobile-filter-chips">
          <button type="button" class="quick-chip" :class="{ 'quick-chip--active': filter === 'all' }" @click="filter = 'all'">全部（{{ tasks.length }}）</button>
          <button type="button" class="quick-chip" :class="{ 'quick-chip--active': filter === 'todo' }" @click="filter = 'todo'">待我处理（{{ todoCount }}）</button>
          <button type="button" class="quick-chip" :class="{ 'quick-chip--active': filter === 'review' }" @click="filter = 'review'">待审核（{{ reviewCount }}）</button>
        </div>

        <div v-if="!visibleTasks.length" class="mobile-card">
          <VanEmpty description="该筛选下暂无任务" />
        </div>

        <button
          v-for="task in visibleTasks"
          :key="task.id"
          type="button"
          class="mobile-task-card"
          :class="{ 'mobile-task-card--highlight': task.id === highlightId }"
          @click="openDetail(task.id)"
        >
          <!-- 顶部状态色带：超期显珊瑚色，先办哪单一眼可见 -->
          <div class="task-cover" :class="{ 'task-cover--over': task.overdue }">
            <div class="task-cover__date">
              <b class="tabular">{{ dueDay(task.due_at) }}</b>
              <span>{{ dueTime(task.due_at) }} 前截止</span>
            </div>
            <div class="task-cover__tags">
              <span v-if="task.overdue" class="status-pill" data-status="rework">已超期</span>
              <span class="status-pill" :data-status="task.status">{{ taskStatuses[task.status] }}</span>
            </div>
          </div>

          <div class="mobile-task-body">
            <div class="mobile-task-top">
              <span class="mobile-task-hospital">{{ hospitalName(task.hospital_id) }}</span>
            </div>

            <!-- 伤员全名：列表里都是派给本人的在途任务，直接显示，便于同一家医院的多单分辨。 -->
            <div v-if="task.injured_name" class="mobile-task-person">伤员：{{ task.injured_name }}</div>

            <div class="mobile-task-meta">
              <VanTag type="primary" plain>{{ taskTypes[task.task_type] }}</VanTag>
            </div>

            <div class="mobile-task-foot">
              <span class="mono muted">{{ shortTaskNumber(task.task_number) }}</span>
              <span class="mobile-task-go">
                {{ task.status === 'in_progress' ? '去上传报告' : task.status === 'rework' ? '去处理驳回' : '查看详情' }}
                <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 8h10M9 4l4 4-4 4"/></svg>
              </span>
            </div>
          </div>
        </button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.mobile-summary-bar {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 14px 16px; border-radius: 12px; margin-bottom: 12px;
  background: var(--surface); border: 1px solid var(--border); box-shadow: var(--shadow-sm);
}
.mobile-task-person {
  margin-top: 4px; font-size: 14px; font-weight: 600; color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.mobile-task-card--highlight {
  border-color: var(--primary);
  box-shadow: 0 0 0 3px var(--primary-soft);
  animation: card-flash 3s ease-out;
}
@keyframes card-flash {
  0% { background: var(--primary-soft); }
  100% { background: var(--surface); }
}
.task-cover__tags { display: grid; gap: 6px; justify-items: end; }
.mobile-task-foot {
  display: flex; align-items: center; justify-content: space-between;
  padding-top: 10px; border-top: 1px solid var(--border); font-size: 12px;
}
.mobile-task-go {
  display: inline-flex; align-items: center; gap: 4px; min-height: 44px;
  color: var(--primary); font-weight: 700; font-size: 14px;
}
.mobile-detail-hero {
  padding: 14px; border-radius: 10px;
  background: linear-gradient(180deg, #f8fbff 0%, #ffffff 100%);
  border: 1px solid var(--primary-border);
}
</style>
