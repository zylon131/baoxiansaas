import { expect, test } from 'vitest'
import { sortTasks, taskStepState, type Task, type TaskStatus } from './work'

function task(status: TaskStatus, overrides: Partial<Task> = {}): Task {
  return { id: Math.random().toString(36).slice(2), task_number: 'T-TEST', task_type: 'initial', status,
    due_at: '2026-12-31T02:00:00Z', overdue: false, ...overrides }
}

test('步骤条：已取消的任务停在取消时所在步骤', () => {
  expect(taskStepState(task('cancelled'))).toEqual({ reached: 2, final: 'cancelled' })
  expect(taskStepState(task('cancelled', { history: [{ action: 'cancel', status: 'cancelled', previous_status: 'pending_dispatch', created_at: '' }] })))
    .toEqual({ reached: 1, final: 'cancelled' })
  expect(taskStepState(task('cancelled', { history: [{ action: 'submit', status: 'pending_review', created_at: '' }] })))
    .toEqual({ reached: 2, final: 'cancelled' })
})

test('步骤条：正常流转与已结束', () => {
  expect(taskStepState(task('draft'))).toEqual({ reached: 0, final: 'success' })
  expect(taskStepState(task('in_progress'))).toEqual({ reached: 2, final: 'success' })
  expect(taskStepState(task('rework'))).toEqual({ reached: 2, final: 'success' })
  expect(taskStepState(task('pending_review'))).toEqual({ reached: 3, final: 'success' })
  expect(taskStepState(task('completed'))).toEqual({ reached: 4, final: 'success' })
  expect(taskStepState(task('ended'))).toEqual({ reached: 4, final: 'ended' })
})

test('H5 排序：超期最前，其后按处理紧急度，再按截止时间，且不改动原数组', () => {
  const later = task('in_progress', { id: 'later', due_at: '2026-12-20T02:00:00Z' })
  const waiting = task('pending_review', { id: 'waiting', due_at: '2026-12-01T02:00:00Z' })
  const rework = task('rework', { id: 'rework', due_at: '2026-12-25T02:00:00Z' })
  const sooner = task('in_progress', { id: 'sooner', due_at: '2026-12-10T02:00:00Z' })
  const overdue = task('in_progress', { id: 'overdue', due_at: '2026-11-01T02:00:00Z', overdue: true })
  const settled = task('completed', { id: 'settled', due_at: '2026-01-01T02:00:00Z' })
  const source = [later, waiting, rework, sooner, overdue, settled]
  const snapshot = source.map(item => item.id)
  expect(sortTasks(source).map(item => item.id)).toEqual(['overdue', 'rework', 'sooner', 'later', 'waiting', 'settled'])
  expect(source.map(item => item.id)).toEqual(snapshot)
  expect(sortTasks([])).toEqual([])
})
