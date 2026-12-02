<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, ElSwitch } from 'element-plus'
import { api, message } from '../../shared/api'

const props = defineProps<{ taskId: string, kind: 'preview' | 'download' }>()
type Candidate = { id: string, login: string, granted: boolean }
const accounts = ref<Candidate[]>([])
const busyId = ref('')
const loading = ref(false)
const error = ref('')

const endpoint = '/api/reports/tasks/' + props.taskId + '/' + props.kind + '-grants'
const permission = props.kind === 'download' ? '原件下载' : '主管查看报告'
const helper = props.kind === 'download'
  ? '保险业务人员默认仅可在线水印预览，开启后方可下载完整无水印原件并全程留痕审计。'
  : '调查主管默认无权查看医疗报告正文，开启后方可协同复核本任务报告。'

async function refresh() {
  loading.value = true
  error.value = ''
  try {
    accounts.value = await api<Candidate[]>(endpoint)
  } catch (err) {
    error.value = message(err)
  } finally {
    loading.value = false
  }
}

async function toggleGrant(account: Candidate, nextValue: boolean) {
  busyId.value = account.id
  try {
    await api(endpoint + '/' + account.id, 'PUT', { active: nextValue })
    await refresh()
    ElMessage.success(nextValue ? `已授权 ${account.login}「${permission}」` : `已撤销 ${account.login}「${permission}」`)
  } catch (err) {
    ElMessage.error(message(err))
    await refresh()
  } finally {
    busyId.value = ''
  }
}

onMounted(refresh)
</script>

<template>
  <section class="surface-card" style="margin-top: 16px;">
    <div class="card-head" style="margin-bottom: 10px;">
      <div>
        <h3>{{ permission }}独立授权</h3>
        <span class="card-head__meta">{{ helper }}</span>
      </div>
    </div>
    <div v-if="error" class="alert-box alert-box--error">{{ error }}</div>
    <p v-else-if="loading && !accounts.length" class="muted" style="font-size: 13px;">正在读取授权名单…</p>
    <p v-else-if="!accounts.length" class="muted" style="font-size: 13px;">
      暂无可授权的{{ kind === 'download' ? '保险公司业务' : '调查主管' }}账号。
    </p>
    <div v-else style="display: grid; gap: 8px;">
      <div v-for="account in accounts" :key="account.id" class="file-row">
        <div>
          <strong class="mono" style="font-size: 13px;">{{ account.login }}</strong>
          <div class="muted" style="font-size: 12px;">{{ account.granted ? '已单独授权（审计生效中）' : '默认禁止（最小权限）' }}</div>
        </div>
        <ElSwitch
          :model-value="account.granted"
          :loading="busyId === account.id"
          active-text="已授权"
          inactive-text="未授权"
          inline-prompt
          @change="val => toggleGrant(account, Boolean(val))"
        />
      </div>
    </div>
  </section>
</template>
