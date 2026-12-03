<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  Button as VanButton, Calendar as VanCalendar, DropdownItem as VanDropdownItem, DropdownMenu as VanDropdownMenu,
  Field as VanField,
} from 'vant'
import type { Actor } from '../../shared/api'
import { feeLabels, feePresets, feeTypeOptions, useFees } from '../../shared/fees'
import { formatDateTime, formatYuan, shortTaskNumber, taskTypes } from '../../shared/work'

const props = defineProps<{ actor: Actor }>()
const {
  start, end, activePreset, category, organization, organizations, filterOrg, result, busy, error,
  applyPreset, query, exportFees,
} = useFees(props.actor)
const isOwnReward = computed(() => props.actor.roles.includes('investigator') && !props.actor.roles.includes('supervisor'))

const calendarOpen = ref(false)
const thisYear = new Date().getFullYear()
const minDate = new Date(thisYear - 2, 0, 1)
const maxDate = new Date(thisYear, 11, 31)
// 卡片宽度有限：同一年只显示“月-日 至 月-日”。
const dateRangeText = computed(() => start.value.slice(0, 4) === end.value.slice(0, 4)
  ? `${start.value.slice(5)} 至 ${end.value.slice(5)}`
  : `${start.value} 至 ${end.value}`)
const orgOptions = computed(() => [{ text: '全部机构', value: '' }].concat(
  organizations.value.map(item => ({ text: item.name, value: item.id })),
))

function localDate(date: Date) {
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function onRangeConfirm(value: Date | Date[]) {
  if (Array.isArray(value)) {
    start.value = localDate(value[0]!)
    end.value = localDate(value[1]!)
  }
  activePreset.value = 'custom'
  void query()
}

function onFilterChange() {
  activePreset.value = 'custom'
  void query()
}
</script>

<template>
  <div>
    <div v-if="result" class="kpi-grid mobile-kpi">
      <div class="kpi-card">
        <div class="kpi-label">已计费完成单量</div>
        <div class="kpi-value">{{ result.count }}</div>
        <div class="kpi-sub kpi-sub--nowrap">{{ dateRangeText }}</div>
      </div>
      <div v-for="col in result.amount_columns" :key="col" class="kpi-card">
        <div class="kpi-label">{{ feeLabels[col] }}</div>
        <div
          class="kpi-value"
          :class="{
            'kpi-value--primary': col === 'insurance_cents',
            'kpi-value--success': col === 'service_cents' || col === 'margin_cents',
          }"
        >
          {{ formatYuan(result.totals[col]) }}
        </div>
        <div class="kpi-sub">{{ col === 'margin_cents' ? '委托价减服务价' : '按委托时的价格计费' }}</div>
      </div>
    </div>

    <section class="mobile-card">
      <div class="card-head">
        <h3>{{ isOwnReward ? '本人报酬明细' : '费用明细' }}</h3>
        <VanButton v-if="result?.can_export" size="small" plain :disabled="busy || !result?.count" @click="exportFees">
          导出 CSV
        </VanButton>
      </div>

      <VanField
        :model-value="dateRangeText"
        label="审核日期"
        is-link
        readonly
        placeholder="选择日期范围"
        @click="calendarOpen = true"
      />
      <VanDropdownMenu>
        <VanDropdownItem v-model="category" :options="feeTypeOptions" @change="onFilterChange" />
        <VanDropdownItem v-if="filterOrg" v-model="organization" :options="orgOptions" @change="onFilterChange" />
      </VanDropdownMenu>
      <div class="chip-row" style="margin-top: 10px;">
        <button
          v-for="preset in feePresets"
          :key="preset.value"
          type="button"
          class="quick-chip"
          :class="{ 'quick-chip--active': activePreset === preset.value }"
          @click="applyPreset(preset.value)"
        >
          {{ preset.label }}
        </button>
      </div>

      <div v-if="error" class="alert-box alert-box--error" role="alert" style="margin-top: 12px;">{{ error }}</div>
      <div v-if="result && !result.amount_columns.length" class="alert-box alert-box--info" role="status" style="margin-top: 12px;">
        <span>当前账号仅可查看单量；金额明细需由财务角色账号登录查看。</span>
      </div>

      <template v-if="result">
        <div v-if="!result.count" class="empty-block">
          <p class="empty-block__title">当前筛选范围内暂无计费记录</p>
          <p class="muted">仅审核“认可并计费”的任务会生成费用记录，可切换“今年”查看。</p>
        </div>

        <template v-else>
          <div class="fee-table-wrap" style="margin-top: 14px;">
            <table class="fin-table">
              <thead>
                <tr>
                  <th>类型</th>
                  <th class="num-col">单量</th>
                  <th v-for="col in result.amount_columns" :key="col" class="num-col">{{ feeLabels[col] }}</th>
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

          <div v-if="result.rows.length" class="mobile-fee-list">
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
                  {{ feeLabels[col] }}：<strong>{{ formatYuan(row[col]) }}</strong>
                </span>
              </div>
            </div>
          </div>
        </template>
      </template>
    </section>

    <VanCalendar
      v-model:show="calendarOpen"
      type="range"
      :min-date="minDate"
      :max-date="maxDate"
      allow-same-day
      @confirm="onRangeConfirm"
    />
  </div>
</template>

<style scoped>
.mobile-kpi { grid-template-columns: repeat(2, 1fr); gap: 10px; margin-bottom: 12px; }
.mobile-kpi .kpi-value { font-size: 22px; line-height: 28px; }
.fee-table-wrap { overflow-x: auto; border: 1px solid var(--border); border-radius: 10px; }
.fin-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.fin-table th, .fin-table td { padding: 8px 10px; text-align: left; border-bottom: 1px solid var(--border); }
.fin-table thead th { background: var(--surface-tint); color: var(--ink-muted); font-size: 12px; font-weight: 600; white-space: nowrap; }
.fin-table tbody tr:last-child td { border-bottom: 0; }
.fin-table .num-col { text-align: right; white-space: nowrap; }
.fin-table .total-row td { background: #f8fbff; color: var(--ink); border-top: 1px solid var(--primary-border); }
.empty-block { padding: 32px 12px; text-align: center; }
.empty-block__title { font-size: 15px; font-weight: 600; color: var(--ink); margin-bottom: 6px; }
.mobile-fee-list { display: grid; gap: 10px; margin-top: 14px; }
.mobile-fee-item {
  padding: 12px 14px; border-radius: 10px; border: 1px solid var(--border); background: var(--surface-tint);
  display: grid; gap: 6px;
}
.mobile-fee-extra { display: flex; flex-wrap: wrap; gap: 12px; font-size: 12px; color: var(--ink-secondary); padding-top: 4px; border-top: 1px dashed var(--border); }
</style>
