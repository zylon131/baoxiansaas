<script setup lang="ts">
import { ref } from 'vue'
import { ElButton, ElForm, ElFormItem, ElInput, ElInputNumber, ElMessage } from 'element-plus'
import { api, message } from '../../shared/api'
import { formatYuan, yuanToCents } from '../../shared/work'

const props = defineProps<{ taskId: string }>()
const yuan = ref<number>(0)
const reason = ref('')
const busy = ref(false)
const open = ref(false)
const lastChange = ref('')

async function adjust() {
  if (busy.value) return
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
        <span class="card-head__meta">仅影响当前派单执行人结算，不影响机构标准价与历史快照</span>
      </div>
      <ElButton size="small" @click="open = !open">{{ open ? '收起' : '调整本次报酬' }}</ElButton>
    </div>

    <div v-if="lastChange" class="alert-box alert-box--success" style="margin-bottom: 10px;">
      <span>{{ lastChange }}（已记审计日志）</span>
    </div>

    <ElForm v-if="open" label-position="top" style="margin-top: 12px;" @submit.prevent="adjust">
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
  </section>
</template>
