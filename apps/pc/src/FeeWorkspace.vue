<script setup lang="ts">
import { ref } from 'vue'
import { ElButton, ElDatePicker, ElOption, ElSelect } from 'element-plus'
import type { Actor } from '../../shared/api'
import { feeLabels, feePresets, feeTypeOptions, useFees } from '../../shared/fees'
import { copyText, formatDateTime, formatYuan, shortTaskNumber, taskTypeShort, taskTypes } from '../../shared/work'

const props = defineProps<{ actor: Actor }>()
const {
  start, end, activePreset, category, organization, organizations, filterOrg, result, busy, error,
  applyPreset, query, exportFees, organizationName,
} = useFees(props.actor)
const copiedId = ref('')

async function copyNumber(num: string) {
  if (await copyText(num)) {
    copiedId.value = num
    window.setTimeout(() => { if (copiedId.value === num) copiedId.value = '' }, 1600)
  }
}
</script>

<template>
  <div>
    <div class="page-header">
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
    <div v-if="result" class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">已计费完成单量</div>
        <div class="kpi-value">{{ result.count }}</div>
        <div class="kpi-sub kpi-sub--nowrap">{{ start }} 至 {{ end }}</div>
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
        <div class="kpi-sub">{{ col === 'margin_cents' ? '委托价减服务价（非净利润）' : '按任务委托时的价格计费' }}</div>
      </div>
    </div>

    <section class="surface-card">
      <div class="card-head">
        <h3>筛选与明细</h3>
        <div class="chip-row">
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
      </div>

      <form class="filter-bar" @submit.prevent="query">
        <div class="fee-filter-item">
          <span>审核开始日</span>
          <ElDatePicker v-model="start" type="date" value-format="YYYY-MM-DD" :clearable="false" style="width: 160px;" @change="activePreset = 'custom'" />
        </div>
        <div class="fee-filter-item">
          <span>审核结束日</span>
          <ElDatePicker v-model="end" type="date" value-format="YYYY-MM-DD" :clearable="false" style="width: 160px;" @change="activePreset = 'custom'" />
        </div>
        <div class="fee-filter-item">
          <span>调查类型</span>
          <ElSelect v-model="category" style="width: 150px;">
            <ElOption v-for="option in feeTypeOptions" :key="option.value" :label="option.text" :value="option.value" />
          </ElSelect>
        </div>
        <div v-if="filterOrg" class="fee-filter-item">
          <span>合作机构</span>
          <ElSelect v-model="organization" clearable placeholder="全部机构" style="width: 220px;">
            <ElOption v-for="item in organizations" :key="item.id" :label="item.name" :value="item.id" />
          </ElSelect>
        </div>
        <div class="fee-filter-actions">
          <ElButton type="primary" :loading="busy" native-type="submit">查询</ElButton>
        </div>
      </form>

      <div v-if="error" class="alert-box alert-box--error" role="alert" style="margin-bottom: 14px;">{{ error }}</div>
      <div v-if="result && !result.amount_columns.length" class="alert-box alert-box--info" role="status" style="margin-bottom: 14px;">
        <span>当前账号仅可查看单量；金额明细需由财务角色账号登录查看。</span>
      </div>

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

          <!-- Detailed Rows -->
          <div v-if="result.rows.length" class="fee-table-wrap" style="margin-top: 20px;">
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
                  <th v-for="col in result.amount_columns" :key="col" class="num-col">{{ feeLabels[col] }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in result.rows" :key="row.task_number">
                  <td>
                    <div class="task-id-cell">
                      <span class="task-id-code" :title="row.task_number">{{ shortTaskNumber(row.task_number) }}</span>
                      <button type="button" class="copy-icon-btn" :title="copiedId === row.task_number ? '已复制' : '复制完整编号'" @click="copyNumber(row.task_number)">
                        <span v-if="copiedId === row.task_number" style="font-size: 12px; color: var(--success);">✓</span>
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
        </template>
      </template>
    </section>
  </div>
</template>

<style scoped>
.fee-filter-item { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--ink-muted); font-weight: 500; }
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
</style>
