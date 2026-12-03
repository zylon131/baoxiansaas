export type Hospital = { id: string, name: string, active: boolean }
export type TaskType = 'initial' | 'follow_up' | 'discharge'
export type TaskStatus =
  | 'draft'
  | 'pending_dispatch'
  | 'in_progress'
  | 'pending_review'
  | 'rework'
  | 'completed'
  | 'ended'
  | 'cancelled'

export type TaskHistoryItem = {
  action: string
  previous_status?: TaskStatus | null
  status: TaskStatus
  created_at: string
}

export type Task = {
  id: string
  task_number: string
  task_type: TaskType
  status: TaskStatus
  due_at: string
  published_at?: string | null
  overdue: boolean
  case_id?: string
  case_number?: string
  injured_id?: string
  /** 伤员全名，不脱敏：保险公司任务列表与本人在途任务列表带出，其余角色不返回。 */
  injured_name?: string
  investigator_org_id?: string
  hospital_id?: string
  assignee_id?: string
  department?: string
  contact?: string
  instructions?: string
  notes?: string
  reason?: string
  can_read_report?: boolean
  injured_contact?: { name: string, phone?: string }
  history?: TaskHistoryItem[]
}

export const taskTypes: Record<TaskType, string> = {
  initial: '首次调查',
  follow_up: '跟进调查',
  discharge: '出院调查',
}

export const taskTypeShort: Record<TaskType, string> = {
  initial: '首次',
  follow_up: '跟进',
  discharge: '出院',
}

export const taskStatuses: Record<TaskStatus, string> = {
  draft: '草稿',
  pending_dispatch: '待派单',
  in_progress: '调查中',
  pending_review: '待审核',
  rework: '待重新调查',
  completed: '已完成',
  ended: '已结束',
  cancelled: '已取消',
}

export const historyActionLabels: Record<string, string> = {
  create: '创建任务草稿',
  edit: '更新草稿内容',
  publish: '发布调查任务',
  assign: '派发调查员',
  reassign: '转派调查员',
  submit: '提交调查报告',
  resume: '恢复继续调查',
  approve: '审核认可并计费',
  reject: '审核驳回重查',
  close_unavailable: '确认无法取得并结束',
  cancel: '取消任务',
}

export const terminal: TaskStatus[] = ['completed', 'ended', 'cancelled']

const beijingDateTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
})

const cnyFormat = new Intl.NumberFormat('zh-CN', {
  style: 'currency',
  currency: 'CNY',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

export function formatDateTime(value?: string | null): string {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  const parts = beijingDateTime.formatToParts(d)
  const get = (type: string) => parts.find(p => p.type === type)?.value ?? ''
  return `${get('year')}-${get('month')}-${get('day')} ${get('hour')}:${get('minute')}`
}

export function localTime(value: string): string {
  return formatDateTime(value)
}

export function formatYuan(cents?: number | null): string {
  return cnyFormat.format((cents ?? 0) / 100)
}

export function centsToYuan(cents?: number | null): number {
  return Math.round(cents ?? 0) / 100
}

export function yuanToCents(yuan: number): number {
  return Math.round(yuan * 100)
}

export function shortTaskNumber(value?: string | null): string {
  if (!value) return '—'
  if (value.length <= 16) return value
  return `${value.slice(0, 8)}…${value.slice(-4)}`
}

export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    // Fallback below.
  }
  try {
    const el = document.createElement('textarea')
    el.value = text
    el.style.position = 'fixed'
    el.style.opacity = '0'
    document.body.appendChild(el)
    el.select()
    const ok = document.execCommand('copy')
    el.remove()
    return ok
  } catch {
    return false
  }
}

export function taskStepIndex(status: TaskStatus): number {
  switch (status) {
    case 'draft': return 0
    case 'pending_dispatch': return 1
    case 'in_progress':
    case 'rework': return 2
    case 'pending_review': return 3
    case 'completed':
    case 'ended':
    case 'cancelled': return 4
  }
}

export type TaskStepState = { reached: number, final: 'success' | 'cancelled' | 'ended' }

/** 步骤条状态：已取消的任务停在取消时所在的步骤，不再显示为全部完成。 */
export function taskStepState(task: Pick<Task, 'status' | 'history'>): TaskStepState {
  if (task.status === 'ended') return { reached: 4, final: 'ended' }
  if (task.status === 'cancelled') {
    const previous = task.history?.find(item => item.status === 'cancelled')?.previous_status
    return { reached: previous ? taskStepIndex(previous) : 2, final: 'cancelled' }
  }
  return { reached: taskStepIndex(task.status), final: 'success' }
}

// 需要调查员处理的状态排前：驳回重查 > 调查中 > 待审核（无需处理）。
const ACTION_RANK: Record<string, number> = { rework: 0, in_progress: 1, pending_review: 2 }

/** H5 任务列表排序：超期最前，其后按处理紧急度，再按截止时间从早到晚。 */
export function sortTasks<T extends Pick<Task, 'status' | 'overdue' | 'due_at'>>(tasks: T[]): T[] {
  return [...tasks].sort((a, b) =>
    Number(b.overdue) - Number(a.overdue)
    || (ACTION_RANK[a.status] ?? 3) - (ACTION_RANK[b.status] ?? 3)
    || a.due_at.localeCompare(b.due_at))
}
