// @vitest-environment happy-dom
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { api, apiPage, ApiError, download, message, SESSION_EXPIRED } from './api'

const json = (status: number, body: unknown, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } })

let expired: number
const onExpired = () => { expired += 1 }

beforeEach(() => {
  expired = 0
  window.addEventListener(SESSION_EXPIRED, onExpired)
})

afterEach(() => {
  window.removeEventListener(SESSION_EXPIRED, onExpired)
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

test('分页列表从 X-Total-Count 读取筛选后的总数', async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(json(200, [{ id: 'a' }, { id: 'b' }], { 'X-Total-Count': '37' }))
    .mockResolvedValueOnce(json(200, [{ id: 'a' }]))
    .mockResolvedValueOnce(json(200, [{ id: 'a' }], { 'X-Total-Count': 'abc' }))
  vi.stubGlobal('fetch', fetchMock)
  expect(await apiPage<{ id: string }>('/api/work/tasks?offset=20')).toEqual({ items: [{ id: 'a' }, { id: 'b' }], total: 37 })
  expect(await apiPage<{ id: string }>('/api/work/tasks')).toEqual({ items: [{ id: 'a' }], total: 0 })
  expect(await apiPage<{ id: string }>('/api/work/tasks')).toEqual({ items: [{ id: 'a' }], total: 0 })
})

test('401 时发出会话失效事件，其他错误不发', async () => {
  vi.stubGlobal('fetch', vi.fn()
    .mockResolvedValueOnce(json(401, { detail: '登录已失效' }))
    .mockResolvedValueOnce(json(404, { detail: { message: '任务不存在', code: 'task.missing' } }))
    .mockResolvedValueOnce(json(500, 'oops')))
  await expect(api('/api/work/tasks')).rejects.toMatchObject({ status: 401, message: '登录已失效' })
  await expect(apiPage('/api/work/tasks')).rejects.toMatchObject({ status: 404, message: '任务不存在', code: 'task.missing' })
  await expect(api('/api/work/tasks')).rejects.toMatchObject({ status: 500, message: '操作暂未完成，请稍后重试。' })
  expect(expired).toBe(1)
  expect(message(new ApiError(422, '原因不能为空'))).toBe('原因不能为空')
  expect(message(new TypeError('Failed to fetch'))).toBe('连接未完成，请检查网络后重试。')
})

test('写操作先取 CSRF 令牌；204 按无内容处理', async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(json(200, { token: 'csrf-token' }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }))
  vi.stubGlobal('fetch', fetchMock)
  expect(await api('/api/work/tasks/abc/cancel', 'POST', { reason: '虚构原因' })).toBeUndefined()
  expect(fetchMock.mock.calls[0][0]).toBe('/api/auth/csrf')
  const [path, init] = fetchMock.mock.calls[1] as [string, RequestInit]
  expect(path).toBe('/api/work/tasks/abc/cancel')
  expect(init.method).toBe('POST')
  expect((init.headers as Headers).get('X-CSRF-Token')).toBe('csrf-token')
  expect((init.headers as Headers).get('Content-Type')).toBe('application/json')
  expect(init.body).toBe(JSON.stringify({ reason: '虚构原因' }))
  expect(expired).toBe(0)
})

test('下载以 POST 携带令牌并使用给定文件名；401 同样发出会话失效事件', async () => {
  let clicked: { href: string, download: string } | undefined
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    clicked = { href: this.href, download: this.download }
  })
  Object.defineProperty(URL, 'createObjectURL', { configurable: true, writable: true, value: vi.fn(() => 'blob:test') })
  vi.stubGlobal('URL.revokeObjectURL', vi.fn())
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(json(200, { token: 'csrf-token' }))
    .mockResolvedValueOnce(new Response('a,b\n1,2\n', { status: 200 }))
    .mockResolvedValueOnce(json(200, { token: 'csrf-token' }))
    .mockResolvedValueOnce(json(401, { detail: '登录已失效' }))
  vi.stubGlobal('fetch', fetchMock)
  await download('/api/billing/fees/export?start=2026-12-01', '对账.csv')
  expect(clicked).toEqual({ href: 'blob:test', download: '对账.csv' })
  const [path, init] = fetchMock.mock.calls[1] as [string, RequestInit]
  expect(path).toBe('/api/billing/fees/export?start=2026-12-01')
  expect(init.method).toBe('POST')
  expect((init.headers as Record<string, string>)['X-CSRF-Token']).toBe('csrf-token')
  await expect(download('/api/identity/audit/export', '审计.csv')).rejects.toMatchObject({ status: 401 })
  expect(expired).toBe(1)
})
