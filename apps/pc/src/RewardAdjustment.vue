<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElButton, ElForm, ElFormItem, ElInput, ElInputNumber, ElMessage } from 'element-plus'
import { api, message } from '../../shared/api'
import { formatYuan, taskTypes, yuanToCents, type TaskType } from '../../shared/work'

const props = defineProps<{ taskId: string }>()
const yuan = ref<number>(0)
const reason = ref('')
const busy = ref(false)
const loading = ref(false)
const open = ref(false)
const lastChange = ref('')
const loadError = ref('')
// 当前执行人本次派单的报酬：标准报酬与（如有）最新一次特殊调整。
type CurrentReward = { task_type: TaskType, assignee_id: string, base_cents: number, cents: number }
const current = ref<CurrentReward>()

const currentText = computed(() => {
  if (!current.value) return ''
  const base = formatYuan(current.value.base_cents)
  return current.value.cents === current.value.base_cents
    ? `当前报酬 ${formatYuan(current.value.cents)}（${taskTypes[current.value.task_type]}标准报酬）`
    : `当前报酬 ${formatYuan(current.value.cents)}，标准报酬 ${base}，已有特殊调整`
})

watch(open, async value => {
  if (!value || current.value || loading.value) return
  loading.value = true
  loadError.value = ''
  try {
    const latest = await api<CurrentReward>('/api/billing/prices/tasks/' + props.taskId + '/reward')
    current.value = latest
    yuan.value = latest.cents / 100
  } catch (err) {
    loadError.value = message(err)
  } finally {
    loading.value = false
  }
})

async function adjust() {
  if (busy.value || !current.value) return
  if (!reason.value.trim()) {
    ElMessage.warning('请填写特殊报酬调整原因。')
    return
  }
  busy.value = true
  try {
    const change = await api<{ previous_cents: number, cents: number }>(
      '/api/billing/prices/tasks/' + props.taskId + '/reward',
      'POST',
      { cents: yuanToCents(yuan.value), reason: reason.value.trim() },
    )
    current.value.cents = change.cents
    lastChange.value = `已从 ${formatYuan(change.previous_cents)} 调整为 ${formatYuan(change.cents)}`
    ElMessage.success(`本次派单报酬${lastChange.value}`)
    reason.value = ''
    open.value = false
  } catch (err) {
    ElMessage.error(message(err))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="surface-card" style="margin-top: 16px;">
    <div class="card-head" style="margin-bottom: 8px;">
      <div>
        <h3>特殊派单报酬调整</h3>
        <span class="card-head__meta">仅影响本次派单执行人的报酬，不改变标准价格</span>
      </div>
      <ElButton size="small" @click="open = !open">{{ open ? '收起' : '调整本次报酬' }}</ElButton>
    </div>

    <div v-if="lastChange" class="alert-box alert-box--success" style="margin-bottom: 10px;">
      <span>{{ lastChange }}（已记审计日志）</span>
    </div>

    <template v-if="open">
      <div v-if="loading" class="muted" style="margin: 12px 0;">正在读取当前报酬…</div>
      <div v-else-if="loadError" class="alert-box alert-box--warning" style="margin: 12px 0 0;">
        <span>{{ loadError }}</span>
      </div>
      <ElForm v-else label-position="top" style="margin-top: 12px;" @submit.prevent="adjust">
        <p class="reward-current">{{ currentText }}</p>
        <ElFormItem label="调整后报酬（人民币 · 元）" required>
          <ElInputNumber
            v-model="yuan"
            :min="0"
            :max="10000000"
            :precision="2"
            :step="5"
            controls-position="right"
            style="width: 240px;"
          />
        </ElFormItem>
        <ElFormItem label="授权调整原因" required>
          <ElInput v-model="reason" type="textarea" :rows="2" maxlength="500" placeholder="如：跨区偏远医院加急交通补贴" />
        </ElFormItem>
        <div style="display: flex; gap: 8px;">
          <ElButton type="primary" :loading="busy" @click="adjust">保存本次调整</ElButton>
          <ElButton @click="open = false">取消</ElButton>
        </div>
      </ElForm>
    </template>
  </section>
</template>

<style scoped>
.reward-current { margin: 0 0 12px; font-size: 13px; color: var(--ink-secondary); }
</style>
