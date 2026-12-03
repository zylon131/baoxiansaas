import { onMounted, ref } from 'vue'
import { api, download, message, type Actor } from './api'
import { taskTypes, type TaskType } from './work'

export type FeeAmount = 'insurance_cents' | 'service_cents' | 'reward_cents' | 'margin_cents'
export type FeeAmounts = Partial<Record<FeeAmount, number>>
export type FeeRow = FeeAmounts & {
  task_number: string
  task_type: TaskType
  completed_at: string
  insurer_id?: string
  investigator_org_id?: string
}
export type FeeResult = {
  count: number
  totals: FeeAmounts
  by_type: Partial<Record<TaskType, FeeAmounts & { count: number }>>
  amount_columns: FeeAmount[]
  can_export: boolean
  rows: FeeRow[]
}
export type FeePreset = 'this_month' | 'last_30' | 'last_month' | 'this_year' | 'custom'

export const feeLabels: Record<FeeAmount, string> = {
  insurance_cents: '保险委托费',
  service_cents: '调查服务费',
  reward_cents: '调查员报酬',
  margin_cents: '平台服务差额',
}
export const feePresets: { value: Exclude<FeePreset, 'custom'>, label: string }[] = [
  { value: 'this_month', label: '本月' },
  { value: 'last_30', label: '近30天' },
  { value: 'last_month', label: '上月' },
  { value: 'this_year', label: '今年' },
]
export const feeTypeOptions = [{ text: '全部类型', value: '' as TaskType | '' }].concat(
  Object.entries(taskTypes).map(([value, text]) => ({ text, value: value as TaskType })),
)

const timezone = 'Asia/Shanghai'
export function beijingDate(offsetDays = 0, now = Date.now()) {
  const date = new Date(now + offsetDays * 86400_000)
  const parts = new Intl.DateTimeFormat('en', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit' })
    .formatToParts(date)
  return ['year', 'month', 'day'].map(p => parts.find(i => i.type === p)?.value).join('-')
}

/** 快捷区间对应的北京时间日期范围（含首尾）。 */
export function presetRange(preset: Exclude<FeePreset, 'custom'>, now = Date.now()): { start: string, end: string } {
  const today = beijingDate(0, now)
  const [year, month] = today.split('-').map(Number)
  const pad = (value: number) => String(value).padStart(2, '0')
  if (preset === 'this_month') return { start: `${year}-${pad(month!)}-01`, end: today }
  if (preset === 'last_30') return { start: beijingDate(-29, now), end: today }
  if (preset === 'last_month') {
    const prevYear = month === 1 ? year! - 1 : year!
    const prevMonth = month === 1 ? 12 : month! - 1
    const lastDay = new Date(prevYear, prevMonth, 0).getDate()
    return { start: `${prevYear}-${pad(prevMonth)}-01`, end: `${prevYear}-${pad(prevMonth)}-${pad(lastDay)}` }
  }
  return { start: `${year}-01-01`, end: today }
}

/** 费用页的共用逻辑：电脑端与手机端只差控件与布局。 */
export function useFees(actor: Actor) {
  const today = beijingDate(0)
  const start = ref(today.slice(0, 8) + '01')
  const end = ref(today)
  const activePreset = ref<FeePreset>('this_month')
  const category = ref<TaskType | ''>('')
  const organization = ref('')
  const organizations = ref<{ id: string, name: string }[]>([])
  const filterOrg = actor.organization_kind === 'platform'
  const result = ref<FeeResult>()
  const lastQuery = ref('')
  const busy = ref(false)
  const error = ref('')

  async function run(action: () => Promise<void>) {
    if (busy.value) return
    busy.value = true
    error.value = ''
    try { await action() }
    catch (err) { error.value = message(err) }
    finally { busy.value = false }
  }

  async function query() {
    const params = new URLSearchParams({ start: start.value, end: end.value })
    if (category.value) params.set('task_type', category.value)
    if (organization.value) params.set('organization_id', organization.value)
    result.value = await api<FeeResult>('/api/billing/fees?' + params)
    lastQuery.value = params.toString()
  }

  function applyPreset(preset: Exclude<FeePreset, 'custom'>) {
    activePreset.value = preset
    const range = presetRange(preset)
    start.value = range.start
    end.value = range.end
    void run(query)
  }

  function exportFees() {
    return run(() => download('/api/billing/fees/export?' + lastQuery.value, `调查费用对账-${start.value}至${end.value}.csv`))
  }

  function organizationName(id?: string) {
    return organizations.value.find(item => item.id === id)?.name ?? '—'
  }

  onMounted(() => run(async () => {
    if (filterOrg) organizations.value = await api('/api/billing/fees/organizations')
    await query()
  }))

  return {
    start, end, activePreset, category, organization, organizations, filterOrg, result, busy, error,
    applyPreset, query: () => run(query), exportFees, organizationName,
  }
}
