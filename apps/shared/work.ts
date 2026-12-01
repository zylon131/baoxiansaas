export type Hospital = { id: string, name: string, active: boolean }
export type TaskType = 'initial' | 'follow_up' | 'discharge'
export type TaskStatus = 'draft' | 'pending_dispatch' | 'in_progress' | 'pending_review' | 'rework' | 'completed' | 'ended' | 'cancelled'
export type Task = {
  id: string
  task_number: string
  task_type: TaskType
  status: TaskStatus
  due_at: string
  overdue: boolean
  case_id?: string
  injured_id?: string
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
}
export const taskTypes: Record<TaskType, string> = { initial: '首次', follow_up: '跟进', discharge: '出院' }
export const taskStatuses: Record<TaskStatus, string> = {
  draft: '草稿', pending_dispatch: '待派单', in_progress: '调查中', pending_review: '待审核',
  rework: '待重新调查', completed: '已完成', ended: '已结束', cancelled: '已取消',
}
export const terminal: TaskStatus[] = ['completed', 'ended', 'cancelled']

export function localTime(value: string) {
  return new Date(value).toLocaleString('zh-CN', { dateStyle: 'short', timeStyle: 'short' })
}
