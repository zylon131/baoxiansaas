import { expect, test } from 'vitest'
import { formatHash, parseHash, type Page, WORK_AREAS } from './routing'

test('地址可解析出页面、区域、任务与审核台，并原样写回', () => {
  const full = '#/work/cases/abc123/review'
  const route = parseHash(full)
  expect(route).toEqual({ page: 'work', area: 'cases', taskId: 'abc123', review: true })
  expect(formatHash('work', 'cases', 'abc123', true)).toBe(full)
  expect(parseHash(formatHash('work', 'tasks', 'abc123', false)))
    .toEqual({ page: 'work', area: 'tasks', taskId: 'abc123', review: false })
})

test('默认工作台与各功能页地址最短，且每个页面都能回到自己', () => {
  expect(formatHash('work')).toBe('#/work')
  expect(parseHash('#/work')).toEqual({ page: 'work', area: '', taskId: '', review: false })
  const pages: Page[] = ['fees', 'prices', 'organizations', 'partnerships', 'users', 'audit']
  for (const page of pages) {
    expect(formatHash(page)).toBe('#/' + page)
    expect(parseHash('#/' + page).page).toBe(page)
  }
  // 默认区域用最短地址；显式写出区域也能解析。
  for (const area of WORK_AREAS) {
    expect(parseHash(formatHash('work', area)).area || 'tasks').toBe(area)
    expect(parseHash('#/work/' + area).area).toBe(area)
  }
})

test('未知页面、未知区域与多余片段不会解析出错误的位置', () => {
  expect(parseHash('').page).toBeUndefined()
  expect(parseHash('#/no-such-page').page).toBeUndefined()
  expect(parseHash('#/work/no-such-area').area).toBe('')
  expect(parseHash('#/work/tasks/abc/whatever')).toMatchObject({ taskId: 'abc', review: false })
  expect(parseHash('#/work/tasks/abc/review/extra').review).toBe(true)
  expect(parseHash('#/audit/anything')).toMatchObject({ page: 'audit', area: '' })
})
