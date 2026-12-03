import { expect, test } from 'vitest'
import { beijingDate, presetRange } from './fees'

// 固定时刻：北京时间 2026-12-03 10:30。
const decThird = Date.UTC(2026, 11, 3, 2, 30)

test('日期按北京时间计算，不受运行机器时区影响', () => {
  expect(beijingDate(0, decThird)).toBe('2026-12-03')
  expect(beijingDate(-29, decThird)).toBe('2026-11-04')
  // UTC 仍是前一天晚上，北京时间已次日。
  expect(beijingDate(0, Date.UTC(2026, 11, 31, 16, 30))).toBe('2027-01-01')
})

test('快捷区间含首尾两天，结束于今天', () => {
  expect(presetRange('this_month', decThird)).toEqual({ start: '2026-12-01', end: '2026-12-03' })
  expect(presetRange('last_30', decThird)).toEqual({ start: '2026-11-04', end: '2026-12-03' })
  expect(presetRange('last_month', decThird)).toEqual({ start: '2026-11-01', end: '2026-11-30' })
  expect(presetRange('this_year', decThird)).toEqual({ start: '2026-01-01', end: '2026-12-03' })
})

test('跨年与闰月的上月区间', () => {
  const newYearEveUtc = Date.UTC(2026, 11, 31, 16, 30)
  expect(presetRange('last_month', newYearEveUtc)).toEqual({ start: '2026-12-01', end: '2026-12-31' })
  expect(presetRange('this_year', newYearEveUtc)).toEqual({ start: '2027-01-01', end: '2027-01-01' })
  expect(presetRange('last_month', Date.UTC(2026, 0, 15, 4))).toEqual({ start: '2025-12-01', end: '2025-12-31' })
  expect(presetRange('last_month', Date.UTC(2024, 2, 10, 4))).toEqual({ start: '2024-02-01', end: '2024-02-29' })
  expect(presetRange('last_month', Date.UTC(2026, 2, 10, 4))).toEqual({ start: '2026-02-01', end: '2026-02-28' })
})
