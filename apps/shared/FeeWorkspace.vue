<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, download, message, type Actor } from './api'
import { copyText, formatDateTime, formatYuan, shortTaskNumber, taskTypeShort, taskTypes, type TaskType } from './work'

const props = defineProps<{ actor: Actor, mobile?: boolean }>()
type Category = TaskType
type Amount = 'insurance_cents' | 'service_cents' | 'reward_cents' | 'margin_cents'
type Amounts = Partial<Record<Amount, number>>
type Fee = Amounts & {
  task_number: string
  task_type: Category
  completed_at: string
  insurer_id?: string
  investigator_org_id?: string
}
type Result = {
  count: number
  totals: Amounts
  by_type: Partial<Record<Category, Amounts & { count: number }>>
  amount_columns: Amount[]
  can_export: boolean
  rows: Fee[]
}

const labels: Record<Amount, string> = {
  insurance_cents: '保险委托费',
  service_cents: '调查服务费',
  reward_cents: '调查员报酬',
  margin_cents: '平台服务差额',
}

const timezone = 'Asia/Shanghai'
function beijingDate(offsetDays = 0) {
  const date = new Date(Date.now() + offsetDays * 86400_000)
  const parts = new Intl.DateTimeFormat('en', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit' })
    .formatToParts(date)
  return ['year', 'month', 'day'].map(p => parts.find(i => i.type === p)?.value).join('-')
}

const today = beijingDate(0)
const start = ref(today.slice(0, 8) + '01')
const end = ref(today)
const activePreset = ref<'this_month' | 'last_30' | 'last_month' | 'this_year' | 'custom'>('this_month')
const category = ref('')
const organization = ref('')
const organizations = ref<{ id: string, name: string }[]>([])
const filterOrg = computed(() => props.actor.organization_kind === 'platform')
const result = ref<Result>()
const lastQuery = ref('')
const busy = ref(false)
const error = ref('')
const copiedId = ref('')

function applyPreset(preset: 'this_month' | 'last_30' | 'last_month' | 'this_year') {
  activePreset.value = preset
  const now = beijingDate(0)
  const [y, m] = now.split('-').map(Number)
  if (preset === 'this_month') {
    start.value = `${y}-${String(m).padStart(2, '0')}-01`
    end.value = now
  } else if (preset === 'last_30') {
    start.value = beijingDate(-29)
    end.value = now
  } else if (preset === 'last_month') {
    const prevYear = m === 1 ? y! - 1 : y!
    const prevMonth = m === 1 ? 12 : m! - 1
    const lastDay = new Date(prevYear, prevMonth, 0).getDate()
    start.value = `${prevYear}-${String(prevMonth).padStart(2, '0')}-01`
    end.value = `${prevYear}-${String(prevMonth).padStart(2, '0')}-${String(lastDay).padStart(2, '0')}`
  } else {
    start.value = `${y}-01-01`
    end.value = now
  }
  void run(query)
}

function organizationName(id?: string) {
  return organizations.value.find(item => item.id === id)?.name ?? id?.slice(0, 8) ?? '—'
}

async function copyNumber(num: string) {
  if (await copyText(num)) {
    copiedId.value = num
    window.setTimeout(() => { if (copiedId.value === num) copiedId.value = '' }, 1600)
  }
}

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
  result.value = await api<Result>('/api/billing/fees?' + params)
  lastQuery.value = params.toString()
}

function exportFees() {
  return run(() => download('/api/billing/fees/export?' + lastQuery.value, `调查费用对账-${start.value}至${end.value}.csv`))
}

onMounted(() => run(async () => {
  if (filterOrg.value) organizations.value = await api('/api/billing/fees/organizations')
  await query()
}))
</script>

<template>
  <div>
    <div v-if="!mobile" class="page-header">
      <div>
        <h2>费用汇总与对账</h2>
        <p>按审核认可完成日期（北京时间）统计，仅展示本机构授权可见的费用口径，导出 CSV 单位统一为“元”。</p>
      </div>
      <button
        v-if="result?.can_export"
        type="button"
        class="btn-soft"
        :disabled="busy || !result?.count"
        @click="exportFees"
      >
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>
        </svg>
        <span>导出对账表（CSV · 元）</span>
      </button>
    </div>

    <!-- KPI Summary Strip -->
    <div v-if="result" class="kpi-grid" :style="mobile ? 'grid-template-columns: repeat(2, 1fr); gap: 10px; margin-bottom: 14px;' : ''">
      <div class="kpi-card">
        <div class="kpi-label">已计费完成单量</div>
        <div class="kpi-value">{{ result.count }}</div>
        <div class="kpi-sub">{{ start }} 至 {{ end }}</div>
      </div>
      <div v-for="col in result.amount_columns" :key="col" class="kpi-card">
        <div class="kpi-label">{{ labels[col] }}</div>
        <div
          class="kpi-value"
          :class="{
            'kpi-value--primary': col === 'insurance_cents',
            'kpi-value--success': col === 'service_cents' || col === 'margin_cents',
          }"
          :style="mobile ? 'font-size: 22px; line-height: 28px;' : ''"
        >
          {{ formatYuan(result.totals[col]) }}
        </div>
        <div class="kpi-sub">{{ col === 'margin_cents' ? '委托费减服务费（非净利润）' : '已按锁价快照入账' }}</div>
      </div>
    </div>

    <section :class="mobile ? 'mobile-card' : 'surface-card'">
      <div class="card-head">
        <h3>{{ mobile && !actor.roles.includes('supervisor') ? '本人报酬明细' : '筛选与明细' }}</h3>
        <div class="chip-row">
          <button type="button" class="quick-chip" :class="{ 'quick-chip--active': activePreset === 'this_month' }" @click="applyPreset('this_month')">本月</button>
          <button type="button" class="quick-chip" :class="{ 'quick-chip--active': activePreset === 'last_30' }" @click="applyPreset('last_30')">近30天</button>
          <button type="button" class="quick-chip" :class="{ 'quick-chip--active': activePreset === 'last_month' }" @click="applyPreset('last_month')">上月</button>
          <button type="button" class="quick-chip" :class="{ 'quick-chip--active': activePreset === 'this_year' }" @click="applyPreset('this_year')">今年</button>
        </div>
      </div>

      <form class="filter-bar" @submit.prevent="run(query)">
        <label class="fee-filter-item">
          <span>审核开始日</span>
          <input v-model="start" class="field-input fee-input" type="date" required @change="activePreset = 'custom'">
        </label>
        <label class="fee-filter-item">
          <span>审核结束日</span>
          <input v-model="end" class="field-input fee-input" type="date" :min="start" required @change="activePreset = 'custom'">
        </label>
        <label class="fee-filter-item">
          <span>调查类型</span>
          <select v-model="category" class="field-input fee-input">
            <option value="">全部类型</option>
            <option v-for="(label, type) in taskTypes" :key="type" :value="type">{{ label }}</option>
          </select>
        </label>
        <label v-if="filterOrg" class="fee-filter-item">
          <span>合作机构</span>
          <select v-model="organization" class="field-input fee-input">
            <option value="">全部机构</option>
            <option v-for="item in organizations" :key="item.id" :value="item.id">{{ item.name }}</option>
          </select>
        </label>
        <div class="fee-filter-actions">
          <button class="btn-primary btn-sm" :disabled="busy">{{ busy ? '查询中…' : '查询' }}</button>
          <button
            v-if="mobile && result?.can_export"
            type="button"
            class="btn-secondary btn-sm"
            :disabled="busy || !result?.count"
            @click="exportFees"
          >
            导出 CSV
          </button>
        </div>
      </form>

      <div v-if="error" class="alert-box alert-box--error" role="alert" style="margin-bottom: 14px;">{{ error }}</div>

      <template v-if="result">
        <div v-if="!result.count" class="empty-block">
          <p class="empty-block__title">当前筛选范围内暂无计费记录</p>
          <p class="muted">仅保险公司审核“认可并计费”的任务会生成正常费用记录；可尝试切换“今年”或更宽的审核日期范围。</p>
        </div>

        <template v-else>
          <!-- Summary by investigation type -->
          <div class="fee-table-wrap">
            <table class="fin-table">
              <thead>
                <tr>
                  <th>按调查类型小计</th>
                  <th class="num-col">单量</th>
                  <th v-for="col in result.amount_columns" :key="col" class="num-col">{{ labels[col] }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(summary, type) in result.by_type" :key="type">
                  <td><strong>{{ taskTypes[type] }}</strong></td>
                  <td class="num-col tabular">{{ summary?.count }}</td>
                  <td v-for="col in result.amount_columns" :key="col" class="num-col tabular">{{ formatYuan(summary?.[col]) }}</td>
                </tr>
                <tr class="total-row">
                  <td><strong>合计</strong></td>
                  <td class="num-col tabular"><strong>{{ result.count }}</strong></td>
                  <td v-for="col in result.amount_columns" :key="col" class="num-col tabular"><strong>{{ formatYuan(result.totals[col]) }}</strong></td>
                </tr>
              </tbody>
            </table>
          </div>

          <!-- Detailed Rows: Table on PC, Cards on Mobile -->
          <template v-if="result.rows.length">
            <div v-if="!mobile" class="fee-table-wrap" style="margin-top: 20px;">
              <table class="fin-table">
                <thead>
                  <tr>
                    <th>任务编号</th>
                    <th>调查类型</th>
                    <th>审核完成（北京时间）</th>
                    <template v-if="filterOrg">
                      <th>保险机构</th>
                      <th>调查机构</th>
                    </template>
                    <th v-for="col in result.amount_columns" :key="col" class="num-col">{{ labels[col] }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in result.rows" :key="row.task_number">
                    <td>
                      <div class="task-id-cell">
                        <span class="task-id-code" :title="row.task_number">{{ shortTaskNumber(row.task_number) }}</span>
                        <button type="button" class="copy-icon-btn" :title="copiedId === row.task_number ? '已复制' : '复制完整编号'" @click="copyNumber(row.task_number)">
                          <span v-if="copiedId === row.task_number" style="font-size: 11px; color: var(--success);">✓</span>
                          <svg v-else width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>
                        </button>
                      </div>
                    </td>
                    <td>{{ taskTypeShort[row.task_type] }}</td>
                    <td class="tabular text-secondary">{{ formatDateTime(row.completed_at) }}</td>
                    <template v-if="filterOrg">
                      <td>{{ organizationName(row.insurer_id) }}</td>
                      <td>{{ organizationName(row.investigator_org_id) }}</td>
                    </template>
                    <td v-for="col in result.amount_columns" :key="col" class="num-col tabular" style="font-weight: 600;">
                      {{ formatYuan(row[col]) }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div v-else class="mobile-fee-list">
              <div v-for="row in result.rows" :key="row.task_number" class="mobile-fee-item">
                <div class="mobile-task-top">
                  <strong>{{ taskTypes[row.task_type] }}</strong>
                  <span class="tabular" style="font-size: 16px; font-weight: 600; color: var(--primary);">
                    {{ formatYuan(row[result.amount_columns[0]!]) }}
                  </span>
                </div>
                <div class="mobile-task-meta">
                  <span class="mono">{{ shortTaskNumber(row.task_number) }}</span>
                  <span>·</span>
                  <span class="tabular">{{ formatDateTime(row.completed_at) }}</span>
                </div>
                <div v-if="result.amount_columns.length > 1" class="mobile-fee-extra">
                  <span v-for="col in result.amount_columns" :key="col" class="tabular">
                    {{ labels[col] }}：<strong>{{ formatYuan(row[col]) }}</strong>
                  </span>
                </div>
              </div>
            </div>
          </template>
        </template>
      </template>
    </section>
  </div>
</template>

<style scoped>
.fee-filter-item { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--ink-muted); font-weight: 500; }
.fee-input { height: 34px; padding: 4px 10px; font-size: 13px; min-width: 140px; }
.fee-filter-actions { display: flex; align-items: flex-end; gap: 8px; padding-top: 18px; }
.fee-table-wrap { overflow-x: auto; border: 1px solid var(--border); border-radius: 10px; }
.fin-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.fin-table th, .fin-table td { padding: 10px 14px; text-align: left; border-bottom: 1px solid var(--border); }
.fin-table thead th { background: var(--surface-tint); color: var(--ink-muted); font-size: 12px; font-weight: 600; white-space: nowrap; }
.fin-table tbody tr:last-child td { border-bottom: 0; }
.fin-table tbody tr:hover { background: var(--surface-tint); }
.fin-table .num-col { text-align: right; white-space: nowrap; }
.fin-table .total-row td { background: #f8fbff; color: var(--ink); border-top: 1px solid var(--primary-border); }
.empty-block { padding: 36px 20px; text-align: center; }
.empty-block__title { font-size: 15px; font-weight: 600; color: var(--ink); margin-bottom: 6px; }
.mobile-fee-list { display: grid; gap: 10px; margin-top: 14px; }
.mobile-fee-item {
  padding: 12px 14px; border-radius: 10px; border: 1px solid var(--border); background: var(--surface-tint);
  display: grid; gap: 6px;
}
.mobile-fee-extra { display: flex; flex-wrap: wrap; gap: 12px; font-size: 12px; color: var(--ink-secondary); padding-top: 4px; border-top: 1px dashed var(--border); }
@media (max-width: 600px) {
  .fee-filter-item { flex: 1 1 130px; }
  .fee-input { min-width: 0; }
  .fee-filter-actions { padding-top: 4px; width: 100%; }
}
</style>
