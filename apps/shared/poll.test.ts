// @vitest-environment happy-dom
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { watchWhileVisible } from './poll'

const setVisibility = (state: 'visible' | 'hidden') => {
  Object.defineProperty(document, 'visibilityState', { value: state, configurable: true })
}

beforeEach(() => {
  vi.useFakeTimers()
  setVisibility('visible')
})

afterEach(() => {
  vi.useRealTimers()
})

test('页面可见时按间隔检查，页面在后台时不检查', () => {
  const check = vi.fn()
  const stop = watchWhileVisible(check, 60_000)
  vi.advanceTimersByTime(60_000)
  expect(check).toHaveBeenCalledTimes(1)
  setVisibility('hidden')
  vi.advanceTimersByTime(180_000)
  expect(check).toHaveBeenCalledTimes(1)
  stop()
})

test('从后台切回页面时立即检查一次，切到后台不检查', () => {
  const check = vi.fn()
  const stop = watchWhileVisible(check, 60_000)
  setVisibility('hidden')
  document.dispatchEvent(new Event('visibilitychange'))
  expect(check).not.toHaveBeenCalled()
  setVisibility('visible')
  document.dispatchEvent(new Event('visibilitychange'))
  expect(check).toHaveBeenCalledTimes(1)
  stop()
})

test('停止后不再检查，也不再响应页面可见性变化', () => {
  const check = vi.fn()
  watchWhileVisible(check, 60_000)()
  vi.advanceTimersByTime(180_000)
  document.dispatchEvent(new Event('visibilitychange'))
  expect(check).not.toHaveBeenCalled()
})
