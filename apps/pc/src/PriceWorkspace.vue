<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ElButton, ElDialog, ElEmpty, ElForm, ElFormItem, ElInput, ElInputNumber,
  ElMessage, ElSelect, ElOption, ElTable, ElTableColumn, ElTag,
} from 'element-plus'
import { api, kindLabels, message, type Actor, type Kind } from '../../shared/api'
import { centsToYuan, formatYuan, taskTypes, yuanToCents, type TaskType } from '../../shared/work'

type Org = { id: string, kind: Kind, name: string, active: boolean }
type User = Actor & { active: boolean }
type Prices = {
  organizations: { organization_id: string, task_type: TaskType, cents: number }[]
  investigators: { investigator_id: string, task_type: TaskType, cents: number }[]
}

const props = defineProps<{ actor: Actor }>()
// 平台管理员维护全部价格；调查公司主管只能维护本公司调查员的报酬，看不到委托价与服务价。
const managesOrganizations = computed(() => props.actor.roles.includes('platform_admin'))

const organizations = ref<Org[]>([])
const users = ref<User[]>([])
const prices = ref<Prices>()
const tab = ref<'organizations' | 'investigators'>(managesOrganizations.value ? 'organizations' : 'investigators')
const busy = ref(false)
const error = ref('')

const dialogOpen = ref(false)
const editScope = ref<'organizations' | 'investigators'>('organizations')
const editSubjectId = ref('')
const editSubjectName = ref('')
const editCategory = ref<TaskType>('initial')
const editYuan = ref<number>(0)
const editReason = ref('')

const orgRows = computed(() =>
  organizations.value
    .filter(item => item.active && item.kind !== 'platform')
    .map(org => {
      const find = (t: TaskType) => prices.value?.organizations.find(p => p.organization_id === org.id && p.task_type === t)?.cents
      return {
        id: org.id,
        name: org.name,
        kind: org.kind,
        initial: find('initial'),
        follow_up: find('follow_up'),
        discharge: find('discharge'),
      }
    }),
)

const investigatorRows = computed(() =>
  users.value
    .filter(u => u.active && u.roles.includes('investigator'))
    .map(u => {
      const find = (t: TaskType) => prices.value?.investigators.find(p => p.investigator_id === u.id && p.task_type === t)?.cents
      const orgName = organizations.value.find(o => o.id === u.organization_id)?.name ?? '—'
      return {
        id: u.id,
        name: u.login,
        orgName,
        initial: find('initial'),
        follow_up: find('follow_up'),
        discharge: find('discharge'),
      }
    }),
)

function openEdit(scope: 'organizations' | 'investigators', id: string, name: string, type: TaskType = 'initial') {
  editScope.value = scope
  editSubjectId.value = id
  editSubjectName.value = name
  editCategory.value = type
  syncCurrentAmount()
  editReason.value = ''
  dialogOpen.value = true
}

function syncCurrentAmount() {
  const existing = editScope.value === 'organizations'
    ? prices.value?.organizations.find(p => p.organization_id === editSubjectId.value && p.task_type === editCategory.value)?.cents
    : prices.value?.investigators.find(p => p.investigator_id === editSubjectId.value && p.task_type === editCategory.value)?.cents
  editYuan.value = existing !== undefined ? centsToYuan(existing) : 0
}

async function load() {
  busy.value = true
  error.value = ''
  try {
    const [directory, accounts, configured] = await Promise.all([
      api<Org[]>('/api/identity/organizations'),
      api<User[]>('/api/identity/users'),
      api<Prices>('/api/billing/prices'),
    ])
    organizations.value = directory
    users.value = accounts
    prices.value = configured
  } catch (err) {
    error.value = message(err)
  } finally {
    busy.value = false
  }
}

async function save() {
  if (!editSubjectId.value || !editReason.value.trim()) {
    ElMessage.warning('请填写调价原因。')
    return
  }
  busy.value = true
  try {
    await api(`/api/billing/prices/${editScope.value}/${editSubjectId.value}/${editCategory.value}`, 'PUT', {
      cents: yuanToCents(editYuan.value),
      reason: editReason.value.trim(),
    })
    prices.value = await api<Prices>('/api/billing/prices')
    dialogOpen.value = false
    ElMessage.success(`已保存「${editSubjectName.value}」${taskTypes[editCategory.value]}标准${editScope.value === 'organizations' ? '价' : '报酬'}：${formatYuan(yuanToCents(editYuan.value))}`)
  } catch (err) {
    ElMessage.error(message(err))
  } finally {
    busy.value = false
  }
}

onMounted(load)
</script>

<template>
  <div>
    <div class="page-header">
      <div>
        <h2>{{ managesOrganizations ? '标准价格矩阵' : '调查员报酬' }}</h2>
        <p v-if="managesOrganizations">统一按人民币“元”维护机构委托价、调查服务价与调查员标准报酬；新价格仅对之后新发、新派的任务生效，不影响已发布任务的价格。</p>
        <p v-else>维护本公司调查员各调查类型的标准报酬，派单时按此标准计入调查员报酬；新报酬仅对之后新发、新派的任务生效。委托价与服务价由平台统一制定。</p>
      </div>
      <div v-if="managesOrganizations" class="chip-row">
        <button type="button" class="quick-chip" :class="{ 'quick-chip--active': tab === 'organizations' }" @click="tab = 'organizations'">
          机构委托价 / 服务价（{{ orgRows.length }}）
        </button>
        <button type="button" class="quick-chip" :class="{ 'quick-chip--active': tab === 'investigators' }" @click="tab = 'investigators'">
          调查员标准报酬（{{ investigatorRows.length }}）
        </button>
      </div>
    </div>

    <div v-if="error" class="alert-box alert-box--error" style="margin-bottom: 16px;">{{ error }}</div>

    <section v-if="tab === 'organizations'" class="surface-card">
      <div class="card-head">
        <h3>合作机构标准价格表</h3>
        <span class="card-head__meta">保险公司配置「委托价」，调查公司配置「服务价」</span>
      </div>
      <ElTable v-if="orgRows.length" :data="orgRows" v-loading="busy" stripe>
        <ElTableColumn prop="name" label="机构名称" min-width="200">
          <template #default="{ row }"><strong>{{ row.name }}</strong></template>
        </ElTableColumn>
        <ElTableColumn label="价格角色" width="140">
          <template #default="{ row }">
            <ElTag :type="row.kind === 'insurer' ? 'primary' : 'success'" effect="light" size="small">
              {{ kindLabels[row.kind as Kind] }} · {{ row.kind === 'insurer' ? '委托价' : '服务价' }}
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn label="首次调查" align="right" width="140">
          <template #default="{ row }">
            <span class="tabular" :class="row.initial === undefined ? 'muted' : ''">{{ row.initial !== undefined ? formatYuan(row.initial) : '未配置' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="跟进调查" align="right" width="140">
          <template #default="{ row }">
            <span class="tabular" :class="row.follow_up === undefined ? 'muted' : ''">{{ row.follow_up !== undefined ? formatYuan(row.follow_up) : '未配置' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="出院调查" align="right" width="140">
          <template #default="{ row }">
            <span class="tabular" :class="row.discharge === undefined ? 'muted' : ''">{{ row.discharge !== undefined ? formatYuan(row.discharge) : '未配置' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="110" align="right">
          <template #default="{ row }">
            <ElButton type="primary" link @click="openEdit('organizations', row.id, row.name)">设置价格</ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
      <ElEmpty v-else description="暂无可配置价格的合作机构" />
    </section>

    <section v-else class="surface-card">
      <div class="card-head">
        <h3>调查员标准报酬表</h3>
        <span class="card-head__meta">派单时按此标准计入调查员报酬</span>
      </div>
      <ElTable v-if="investigatorRows.length" :data="investigatorRows" v-loading="busy" stripe>
        <ElTableColumn prop="name" label="调查员账号" min-width="170">
          <template #default="{ row }"><strong class="mono">{{ row.name }}</strong></template>
        </ElTableColumn>
        <ElTableColumn v-if="managesOrganizations" prop="orgName" label="所属调查机构" min-width="180" />
        <ElTableColumn label="首次调查" align="right" width="130">
          <template #default="{ row }">
            <span class="tabular" :class="row.initial === undefined ? 'muted' : ''">{{ row.initial !== undefined ? formatYuan(row.initial) : '未配置' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="跟进调查" align="right" width="130">
          <template #default="{ row }">
            <span class="tabular" :class="row.follow_up === undefined ? 'muted' : ''">{{ row.follow_up !== undefined ? formatYuan(row.follow_up) : '未配置' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="出院调查" align="right" width="130">
          <template #default="{ row }">
            <span class="tabular" :class="row.discharge === undefined ? 'muted' : ''">{{ row.discharge !== undefined ? formatYuan(row.discharge) : '未配置' }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="110" align="right">
          <template #default="{ row }">
            <ElButton type="primary" link @click="openEdit('investigators', row.id, row.name)">设置报酬</ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
      <ElEmpty v-else description="暂无有效调查员账号" />
    </section>

    <ElDialog v-model="dialogOpen" :title="(editScope === 'organizations' ? '配置标准价格 · ' : '配置调查员报酬 · ') + editSubjectName" width="480px" destroy-on-close>
      <ElForm label-position="top" @submit.prevent="save">
        <ElFormItem label="调查类型">
          <ElSelect v-model="editCategory" style="width: 100%;" @change="syncCurrentAmount">
            <ElOption v-for="(label, key) in taskTypes" :key="key" :label="label" :value="key" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem :label="editScope === 'organizations' ? '标准金额（人民币 · 元）' : '标准报酬（人民币 · 元）'" required>
          <ElInputNumber
            v-model="editYuan"
            :min="0"
            :max="10000000"
            :precision="2"
            :step="10"
            controls-position="right"
            style="width: 100%;"
          />
          <div class="muted" style="font-size: 12px; margin-top: 4px;">系统底层按整数分精确落库，页面与对账导出统一展示为元。</div>
        </ElFormItem>
        <ElFormItem label="调价原因（将记入不可篡改审计日志）" required>
          <ElInput v-model="editReason" type="textarea" :rows="3" maxlength="500" :placeholder="editScope === 'organizations' ? '例如：2026 年度合同框架协议标准价' : '例如：资深调查员处理复杂案件的标准报酬'" />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="dialogOpen = false">取消</ElButton>
        <ElButton type="primary" :loading="busy" @click="save">{{ editScope === 'organizations' ? '保存标准价格' : '保存报酬' }}</ElButton>
      </template>
    </ElDialog>
  </div>
</template>
