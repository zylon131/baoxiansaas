<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, download, message, type Actor } from './api'
import { taskTypes } from './work'

const props = defineProps<{ actor: Actor, mobile?: boolean }>()
type Category = keyof typeof taskTypes
type Amount = 'insurance_cents' | 'service_cents' | 'reward_cents' | 'margin_cents'
type Amounts = Partial<Record<Amount, number>>
type Fee = Amounts & { task_number: string, task_type: Category, completed_at: string, insurer_id?: string, investigator_org_id?: string }
type Result = {
  count: number, totals: Amounts, by_type: Partial<Record<Category, Amounts & { count: number }>>,
  amount_columns: Amount[], can_export: boolean, rows: Fee[],
}
const labels: Record<Amount, string> = {
  insurance_cents: '委托费', service_cents: '服务费', reward_cents: '调查员报酬', margin_cents: '服务差额',
}
const timezone = 'Asia/Shanghai'
const parts = new Intl.DateTimeFormat('en', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit' })
  .formatToParts(new Date())
const today = ['year', 'month', 'day'].map(part => parts.find(item => item.type === part)?.value).join('-')
const formatTime = new Intl.DateTimeFormat('zh-CN', { timeZone: timezone, dateStyle: 'medium', timeStyle: 'short' })
const formatYuan = new Intl.NumberFormat('zh-CN', { style: 'currency', currency: 'CNY' })
const yuan = (value?: number) => formatYuan.format((value ?? 0) / 100)
const start = ref(today.slice(0, 8) + '01')
const end = ref(today)
const category = ref('')
const organization = ref('')
const organizations = ref<{ id: string, name: string }[]>([])
const filterOrg = props.actor.organization_kind === 'platform'
const result = ref<Result>()
const lastQuery = ref('')
const busy = ref(false)
const error = ref('')

function organizationName(id?: string) {
  return organizations.value.find(item => item.id === id)?.name ?? id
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
  return run(() => download('/api/billing/fees/export?' + lastQuery.value, 'investigation-fees.csv'))
}

onMounted(() => run(async () => {
  if (filterOrg) organizations.value = await api('/api/billing/fees/organizations')
  await query()
}))
</script>

<template>
  <section class="panel">
    <h2>{{ mobile && !actor.roles.includes('supervisor') ? '本人费用' : '费用查询' }}</h2>
    <form class="work-actions" @submit.prevent="run(query)">
      <label for="fee-start">审核开始日</label><input id="fee-start" v-model="start" type="date" required>
      <label for="fee-end">审核结束日</label><input id="fee-end" v-model="end" type="date" :min="start" required>
      <label for="fee-category">调查类型</label>
      <select id="fee-category" v-model="category">
        <option value="">全部</option>
        <option v-for="(label, type) in taskTypes" :key="type" :value="type">{{ label }}</option>
      </select>
      <template v-if="filterOrg">
        <label for="fee-organization">机构</label>
        <select id="fee-organization" v-model="organization">
          <option value="">全部</option>
          <option v-for="item in organizations" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </template>
      <button class="primary" :disabled="busy">查询费用</button>
      <button v-if="result?.can_export" class="secondary" type="button" :disabled="busy" @click="exportFees">导出当前结果</button>
    </form>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="busy" class="muted" role="status">正在处理费用。</p>
    <template v-if="result">
      <p v-if="!result.count" class="muted">此范围内暂无费用。</p>
      <div v-else class="table-wrap">
        <table>
          <thead><tr>
            <th scope="col">调查类型</th><th scope="col">任务数</th>
            <th v-for="column in result.amount_columns" :key="column" scope="col">{{ labels[column] }}</th>
          </tr></thead>
          <tbody>
            <tr v-for="(summary, type) in result.by_type" :key="type">
              <th scope="row">{{ taskTypes[type] }}</th><td class="mono amount">{{ summary?.count }}</td>
              <td v-for="column in result.amount_columns" :key="column" class="mono amount">{{ yuan(summary?.[column]) }}</td>
            </tr>
            <tr>
              <th scope="row">合计</th><td class="mono amount">{{ result.count }}</td>
              <td v-for="column in result.amount_columns" :key="column" class="mono amount">{{ yuan(result.totals[column]) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="result.rows.length" class="table-wrap fee-details">
        <table>
          <thead><tr>
            <th scope="col">任务编号</th><th scope="col">调查类型</th><th scope="col">审核完成（北京时间）</th>
            <template v-if="filterOrg"><th scope="col">保险机构</th><th scope="col">调查机构</th></template>
            <th v-for="column in result.amount_columns" :key="column" scope="col">{{ labels[column] }}</th>
          </tr></thead>
          <tbody><tr v-for="row in result.rows" :key="row.task_number">
            <td class="mono">{{ row.task_number }}</td><td>{{ taskTypes[row.task_type] }}</td>
            <td class="mono">{{ formatTime.format(new Date(row.completed_at)) }}</td>
            <template v-if="filterOrg"><td>{{ organizationName(row.insurer_id) }}</td><td>{{ organizationName(row.investigator_org_id) }}</td></template>
            <td v-for="column in result.amount_columns" :key="column" class="mono amount">{{ yuan(row[column]) }}</td>
          </tr></tbody>
        </table>
      </div>
    </template>
  </section>
</template>

<style scoped>
.amount { text-align: right; }
.fee-details { margin-block-start: 16px; }
</style>
