<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import TaskReports from './TaskReports.vue'
import DownloadGrants from './DownloadGrants.vue'
import RewardAdjustment from './RewardAdjustment.vue'
import ReportWorkflow from '../../shared/ReportWorkflow.vue'
import { api, ApiError, message, type Actor } from '../../shared/api'
import { localTime, taskStatuses, taskTypes, terminal, type Hospital, type Task, type TaskStatus, type TaskType } from '../../shared/work'

const props = defineProps<{ actor: Actor }>()
const platform = props.actor.roles.includes('platform_admin')
const insurer = props.actor.roles.includes('insurer_staff')
const supervisor = props.actor.roles.includes('supervisor')
const investigator = props.actor.roles.includes('investigator')
type Area = 'hospitals' | 'cases' | 'tasks' | 'coverage'
type Case = { id: string, case_number: string, accident_date?: string }
type Injury = { id: string, hospital_id: string, name?: string, phone?: string, notes?: string }
type Member = { id: string, login: string, hospital_ids: string[], covers_hospital: boolean }
const areaLabels: Record<Area, string> = { hospitals: '医院目录', cases: '案件', tasks: '任务', coverage: '医院覆盖' }
const areas: Area[] = platform ? ['hospitals', 'tasks'] : insurer ? ['cases', 'tasks'] : ['tasks', 'coverage']
const area = ref<Area>(areas[0]!)
const hospitals = ref<Hospital[]>([])
const cases = ref<Case[]>([])
const tasks = ref<Task[]>([])
const roster = ref<Member[]>([])
const partners = ref<{ id: string, name: string }[]>([])
const injuries = ref<Injury[]>([])
const selectedCase = ref<Case>()
const selectedTask = ref<Task>()
const busy = ref(false)
const error = ref('')
const errorNotice = ref<HTMLElement>()
const success = ref('')
const number = ref('')
const status = ref<TaskStatus | ''>('')
const hospital = ref({ id: '', name: '', active: true })
const caseForm = ref({ id: '', case_number: '', accident_date: '' })
const injury = ref({ id: '', name: '', hospital_id: '', phone: '', notes: '' })
const editingTask = ref('')
const draft = ref({ injured_id: '', hospital_id: '', investigator_org_id: '', task_type: 'initial' as TaskType,
                   due_at: '', contact: '', department: '', instructions: '', notes: '' })
const member = ref('')
const hospitalCoverage = ref<string[]>([])
const chosen = ref('')
const cancelReason = ref('')
const confirmDuplicate = ref(false)
const availableHospitals = computed(() => hospitals.value.filter(item => item.active))
const selfDispatch = computed(() => investigator && roster.value.length === 1 && roster.value[0]?.id === props.actor.id)
const dispatchLabel = computed(() => {
  if (selectedTask.value?.status === 'pending_dispatch') return selfDispatch.value ? '派给自己' : '派单'
  return selfDispatch.value ? '转派给自己' : '转派'
})

const work = '/api/work'
const nameByHospital = (id?: string) => hospitals.value.find(item => item.id === id)?.name ?? '—'

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  success.value = ''
  try {
    await action()
  } catch (err) {
    error.value = message(err)
    await nextTick()
    errorNotice.value?.focus()
  } finally {
    busy.value = false
  }
}

async function reload() {
  if (area.value === 'hospitals') hospitals.value = await api<Hospital[]>(work + '/hospitals')
  if (area.value === 'cases') {
    const query = number.value ? '?number=' + encodeURIComponent(number.value) : ''
    cases.value = await api<Case[]>(work + '/cases' + query)
  }
  if (area.value === 'tasks') {
    const query = new URLSearchParams()
    if (number.value) query.set('number', number.value)
    if (status.value) query.set('status', status.value)
    tasks.value = await api<Task[]>(work + '/tasks?' + query)
  }
  if (area.value === 'coverage') roster.value = await api<Member[]>(work + '/investigators')
  if (area.value === 'coverage' || area.value === 'tasks' && !platform) {
    hospitals.value = await api<Hospital[]>(work + '/hospitals')
  }
}

function changeArea(next: Area) {
  area.value = next
  number.value = ''
  status.value = ''
  selectedCase.value = undefined
  selectedTask.value = undefined
  editingTask.value = ''
  run(reload)
}

function saveHospital() {
  run(async () => {
    await api(work + '/hospitals' + (hospital.value.id ? '/' + hospital.value.id : ''),
              hospital.value.id ? 'PUT' : 'POST', { name: hospital.value.name, active: hospital.value.active })
    hospital.value = { id: '', name: '', active: true }
    await reload()
    success.value = '医院信息已保存。'
  })
}

function saveCase() {
  run(async () => {
    const data = caseForm.value
    const saved = await api<Case>(work + '/cases' + (data.id ? '/' + data.id : ''), data.id ? 'PUT' : 'POST',
                                   { case_number: data.case_number, accident_date: data.accident_date || null })
    if (saved.id === selectedCase.value?.id) selectedCase.value = saved
    caseForm.value = { id: '', case_number: '', accident_date: '' }
    await reload()
    success.value = '案件已保存。'
  })
}

function openCase(item: Case) {
  run(async () => {
    selectedCase.value = item
    editingTask.value = ''
    injuries.value = []
    injury.value = { id: '', name: '', hospital_id: '', phone: '', notes: '' }
    draft.value = { injured_id: '', hospital_id: '', investigator_org_id: '', task_type: 'initial',
                    due_at: '', contact: '', department: '', instructions: '', notes: '' }
    const [hospitalOptions, partnerOptions, injuryRecords] = await Promise.all([
      api<Hospital[]>(work + '/hospitals'), api<typeof partners.value>(work + '/partners'),
      api<Injury[]>(work + '/cases/' + item.id + '/injured'),
    ])
    hospitals.value = hospitalOptions
    partners.value = partnerOptions
    injuries.value = injuryRecords
  })
}

function saveInjury() {
  run(async () => {
    const current = selectedCase.value
    if (!current) return
    const { id, ...data } = injury.value
    await api(id ? work + '/injured/' + id : work + '/cases/' + current.id + '/injured', id ? 'PUT' : 'POST', data)
    injury.value = { id: '', name: '', hospital_id: '', phone: '', notes: '' }
    injuries.value = await api<Injury[]>(work + '/cases/' + current.id + '/injured')
    success.value = '伤员记录已保存。'
  })
}

function editInjury(id: string) {
  run(async () => {
    const data = await api<Injury>(work + '/injured/' + id)
    injury.value = { id, name: data.name ?? '', phone: data.phone ?? '', notes: data.notes ?? '', hospital_id: data.hospital_id }
  })
}

function selectInjury() {
  const item = injuries.value.find(entry => entry.id === draft.value.injured_id)
  draft.value.hospital_id = item?.hospital_id ?? ''
}

function saveDraft() {
  run(async () => {
    const current = selectedCase.value
    if (!current) return
    const key = editingTask.value
    const created = await api<Task>(work + '/tasks' + (key ? '/' + key : ''), key ? 'PUT' : 'POST',
      { ...draft.value, case_id: current.id, due_at: new Date(draft.value.due_at).toISOString() })
    area.value = 'tasks'
    number.value = ''
    selectedCase.value = undefined
    editingTask.value = ''
    await reload()
    selectedTask.value = created
    success.value = '任务草稿已保存。'
  })
}

function editDraft() {
  run(async () => {
    if (!selectedTask.value) return
    const task = await api<Task>(work + '/tasks/' + selectedTask.value.id)
    if (!task.case_id || !task.injured_id || !task.investigator_org_id || task.status !== 'draft') {
      throw new ApiError(409, '草稿已不可编辑，请刷新任务。')
    }
    const casePath = work + '/cases/' + task.case_id
    const [item, hospitalOptions, partnerOptions, injuryRecords] = await Promise.all([
      api<Case>(casePath), api<Hospital[]>(work + '/hospitals'),
      api<typeof partners.value>(work + '/partners'), api<Injury[]>(casePath + '/injured'),
    ])
    selectedCase.value = item
    hospitals.value = hospitalOptions
    partners.value = partnerOptions
    injuries.value = injuryRecords
    const date = new Date(task.due_at)
    editingTask.value = task.id
    draft.value = {
      injured_id: task.injured_id, investigator_org_id: task.investigator_org_id,
      hospital_id: task.hospital_id ?? '', task_type: task.task_type,
      due_at: new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16),
      contact: task.contact ?? '', department: task.department ?? '',
      instructions: task.instructions ?? '', notes: task.notes ?? '',
    }
    area.value = 'cases'
  })
}

function openTask(id: string, refreshList = false) {
  selectedTask.value = undefined
  if (supervisor) roster.value = []
  chosen.value = ''
  cancelReason.value = ''
  confirmDuplicate.value = false
  run(async () => {
    selectedTask.value = await api<Task>(work + '/tasks/' + id)
    if (refreshList) await reload()
    if (supervisor) {
      const h = selectedTask.value.hospital_id ?? ''
      roster.value = await api<Member[]>(work + '/investigators?hospital_id=' + encodeURIComponent(h))
    }
  })
}

function taskAction(action: 'publish' | 'assign' | 'cancel') {
  run(async () => {
    if (!selectedTask.value) return
    const payload = action === 'assign' ? { investigator_id: selfDispatch.value ? props.actor.id : chosen.value }
      : action === 'cancel' ? { reason: cancelReason.value } : { confirm_duplicate: confirmDuplicate.value }
    try {
      const updated = await api<Task>(work + '/tasks/' + selectedTask.value.id + '/' + action, 'POST', payload)
      selectedTask.value = { ...selectedTask.value, ...updated }
      if (action === 'assign' && investigator && updated.assignee_id === props.actor.id) {
        selectedTask.value = await api<Task>(work + '/tasks/' + updated.id)
      }
      confirmDuplicate.value = false
      cancelReason.value = ''
      chosen.value = ''
    } catch (err) {
      if (err instanceof ApiError && err.code === 'duplicate_task') confirmDuplicate.value = true
      throw err
    }
    await reload()
    success.value = action === 'publish' ? '任务已发布。' : action === 'assign' ? '派单已保存。' : '任务已取消。'
  })
}

function saveCoverage() {
  run(async () => {
    await api(work + '/investigators/' + member.value + '/coverage', 'PUT', { hospital_ids: hospitalCoverage.value })
    await reload()
    success.value = '覆盖医院已更新。'
  })
}

onMounted(() => run(reload))
</script>

<template>
  <nav class="menu" aria-label="案件任务菜单">
    <button v-for="option in areas" :key="option" class="nav-button" :disabled="busy"
            :aria-current="option === area ? 'page' : undefined" @click="changeArea(option)">{{ areaLabels[option] }}</button>
  </nav>
  <p v-if="error" ref="errorNotice" class="error" role="alert" tabindex="-1">{{ error }}</p>
  <p v-if="success" role="status">{{ success }}</p>
  <p v-if="busy" class="muted" aria-live="polite">正在处理</p>

  <section v-if="area === 'hospitals'" class="panel">
    <h2>医院目录</h2>
    <form class="inline-form" @submit.prevent="saveHospital">
      <label>医院名称<input v-model.trim="hospital.name" required maxlength="120"></label>
      <label class="role-option"><input v-model="hospital.active" type="checkbox">启用</label>
      <div class="work-actions">
        <button class="primary" :disabled="busy">{{ hospital.id ? '保存医院' : '新增医院' }}</button>
        <button v-if="hospital.id" type="button" class="secondary" @click="hospital = { id: '', name: '', active: true }">取消编辑</button>
      </div>
    </form>
    <p v-if="!hospitals.length" class="muted">暂无医院。可在上方新增医院。</p>
    <div v-else class="table-wrap">
      <table>
        <thead><tr><th scope="col">医院名称</th><th scope="col">状态</th><th scope="col">操作</th></tr></thead>
        <tbody><tr v-for="item in hospitals" :key="item.id">
          <td>{{ item.name }}</td><td>{{ item.active ? '启用' : '停用' }}</td>
          <td><button class="secondary" :disabled="busy" @click="hospital = { ...item }">编辑医院</button></td>
        </tr></tbody>
      </table>
    </div>
  </section>

  <template v-else-if="area === 'cases'">
    <section class="panel">
      <div class="toolbar"><h2>案件</h2></div>
      <form class="work-actions" @submit.prevent="run(reload)">
        <label for="case-filter">按案件编号查询</label><input id="case-filter" v-model.trim="number">
        <button class="secondary" :disabled="busy">查询</button>
      </form>
      <form class="inline-form" @submit.prevent="saveCase">
        <label>案件编号<input v-model.trim="caseForm.case_number" required maxlength="80"></label>
        <label>事故日期<input v-model="caseForm.accident_date" type="date"></label>
        <button class="primary" :disabled="busy">{{ caseForm.id ? '保存案件' : '新建案件' }}</button>
      </form>
      <p v-if="!cases.length" class="muted">暂无匹配案件。</p>
      <div v-else class="table-wrap">
        <table>
          <thead><tr><th scope="col">案件编号</th><th scope="col">事故日期</th><th scope="col">操作</th></tr></thead>
          <tbody><tr v-for="item in cases" :key="item.id">
            <td class="mono">{{ item.case_number }}</td><td>{{ item.accident_date ?? '—' }}</td>
            <td class="work-actions">
              <button class="secondary" :disabled="busy" @click="openCase(item)">查看伤员</button>
              <button class="secondary" :disabled="busy" @click="caseForm = { id: item.id, case_number: item.case_number, accident_date: item.accident_date ?? '' }">编辑案件</button>
            </td>
          </tr></tbody>
        </table>
      </div>
    </section>
    <section v-if="selectedCase" class="panel">
      <h2>{{ selectedCase.case_number }} 的伤员</h2>
      <p v-if="!injuries.length" class="muted">暂无伤员记录。</p>
      <ul v-else class="work-task-list">
        <li v-for="(item, index) in injuries" :key="item.id">
          <button class="secondary" :disabled="busy" @click="editInjury(item.id)">伤员 {{ index + 1 }} · {{ nameByHospital(item.hospital_id) }} · 查看和编辑</button>
        </li>
      </ul>
      <form class="inline-form" @submit.prevent="saveInjury">
        <label>姓名<input v-model.trim="injury.name" required maxlength="120"></label>
        <label for="injury-hospital">医院</label>
        <select id="injury-hospital" v-model="injury.hospital_id" required>
          <option value="" disabled>选择医院</option>
          <option v-for="item in availableHospitals" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
        <label>联系电话<input v-model.trim="injury.phone" maxlength="40"></label>
        <label for="injury-notes">备注</label><textarea id="injury-notes" v-model.trim="injury.notes" maxlength="1000" rows="2"/>
        <button class="primary" :disabled="busy">{{ injury.id ? '保存伤员' : '新增伤员' }}</button>
      </form>
    </section>
    <section v-if="selectedCase && injuries.length" class="panel">
      <h2>{{ editingTask ? '编辑任务草稿' : '新建调查任务' }}</h2>
      <form class="inline-form" @submit.prevent="saveDraft">
        <label for="draft-injury">伤员</label>
        <select id="draft-injury" v-model="draft.injured_id" required :disabled="Boolean(editingTask)" @change="selectInjury">
          <option value="" disabled>选择伤员</option>
          <option v-for="(item, index) in injuries" :key="item.id" :value="item.id">伤员 {{ index + 1 }} · {{ nameByHospital(item.hospital_id) }}</option>
        </select>
        <label for="draft-hospital">调查医院</label>
        <select id="draft-hospital" v-model="draft.hospital_id" required>
          <option value="" disabled>选择医院</option>
          <option v-for="item in availableHospitals" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
        <label for="draft-partner">调查公司</label>
        <select id="draft-partner" v-model="draft.investigator_org_id" required>
          <option value="" disabled>选择合作公司</option>
          <option v-for="item in partners" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
        <label for="draft-type">调查类型</label>
        <select id="draft-type" v-model="draft.task_type">
          <option v-for="(label, value) in taskTypes" :key="value" :value="value">{{ label }}</option>
        </select>
        <label>截止时间<input v-model="draft.due_at" type="datetime-local" required></label>
        <label>科室或病区<input v-model.trim="draft.department" maxlength="100"></label>
        <label>联系方式<input v-model.trim="draft.contact" maxlength="200"></label>
        <label for="draft-instructions">调查要求</label>
        <textarea id="draft-instructions" v-model.trim="draft.instructions" required maxlength="2000" rows="3"/>
        <label for="draft-notes">任务备注</label>
        <textarea id="draft-notes" v-model.trim="draft.notes" maxlength="1000" rows="2"/>
        <button class="primary" :disabled="busy">保存为草稿</button>
      </form>
    </section>
  </template>

  <template v-else-if="area === 'tasks'">
    <section class="panel">
      <h2>{{ platform ? '任务进度' : '任务列表' }}</h2>
      <form class="work-actions" @submit.prevent="run(reload)">
        <label for="task-filter">任务编号</label><input id="task-filter" v-model.trim="number">
        <label for="status-filter">状态</label>
        <select id="status-filter" v-model="status">
          <option value="">全部状态</option>
          <option v-for="(label, value) in taskStatuses" :key="value" :value="value">{{ label }}</option>
        </select>
        <button class="secondary" :disabled="busy">查询</button>
      </form>
      <p v-if="!tasks.length" class="muted">暂无匹配任务。</p>
      <div v-else class="table-wrap">
        <table>
          <thead><tr><th scope="col">任务编号</th><th scope="col">类型</th><th scope="col">状态</th><th scope="col">截止时间</th><th scope="col">操作</th></tr></thead>
          <tbody><tr v-for="item in tasks" :key="item.id">
            <td class="mono">{{ item.task_number }}</td><td>{{ taskTypes[item.task_type] }}</td>
            <td><span class="status-pill" :data-status="item.status">{{ taskStatuses[item.status] }}</span> {{ item.overdue ? ' · 已超期' : '' }}</td>
            <td>{{ localTime(item.due_at) }}</td>
            <td><button class="secondary" :disabled="busy" @click="openTask(item.id)">查看任务</button></td>
          </tr></tbody>
        </table>
      </div>
    </section>
    <section v-if="selectedTask" class="panel">
      <h2>任务详情</h2>
      <p class="mono">{{ selectedTask.task_number }}</p>
      <dl class="work-definition">
        <dt>状态</dt><dd><span class="status-pill" :data-status="selectedTask.status">{{ taskStatuses[selectedTask.status] }}</span></dd>
        <template v-if="selectedTask.hospital_id"><dt>医院</dt><dd>{{ nameByHospital(selectedTask.hospital_id) }}</dd></template>
        <template v-if="selectedTask.injured_contact"><dt>伤员</dt><dd>{{ selectedTask.injured_contact.name }}</dd></template>
        <template v-if="selectedTask.contact || selectedTask.injured_contact?.phone">
          <dt>联系方式</dt><dd>{{ selectedTask.contact || selectedTask.injured_contact?.phone }}</dd>
        </template>
        <template v-if="selectedTask.instructions"><dt>调查要求</dt><dd>{{ selectedTask.instructions }}</dd></template>
        <template v-if="selectedTask.reason"><dt>取消原因</dt><dd>{{ selectedTask.reason }}</dd></template>
      </dl>
      <div v-if="insurer && selectedTask.status === 'draft'" class="work-actions">
        <button class="primary" :disabled="busy" @click="taskAction('publish')">
          {{ confirmDuplicate ? '确认另行发布' : '发布任务' }}
        </button>
        <button class="secondary" :disabled="busy" @click="editDraft">编辑草稿</button>
      </div>
      <form v-if="insurer && !terminal.includes(selectedTask.status)" class="inline-form" @submit.prevent="taskAction('cancel')">
        <label for="cancel-reason">取消原因</label>
        <textarea id="cancel-reason" v-model.trim="cancelReason" maxlength="500" required rows="2"/>
        <button class="secondary" :disabled="busy">取消任务</button>
      </form>
      <form v-if="supervisor && ['pending_dispatch','in_progress','rework'].includes(selectedTask.status)
                  && (!selfDispatch || selectedTask.assignee_id !== actor.id)"
            class="inline-form" @submit.prevent="taskAction('assign')">
        <template v-if="!selfDispatch">
          <label for="assign-user">调查员</label>
          <select id="assign-user" v-model="chosen" required>
            <option value="" disabled>选择调查员</option>
            <option v-for="item in roster" :key="item.id" :value="item.id">
              {{ item.login }}{{ item.covers_hospital ? ' · 覆盖该医院' : '' }}{{ item.id === selectedTask.assignee_id ? ' · 当前调查员' : '' }}
            </option>
          </select>
        </template>
        <button class="primary" :disabled="busy">{{ dispatchLabel }}</button>
      </form>
      <ReportWorkflow v-if="investigator && selectedTask.assignee_id === actor.id" :key="selectedTask.id"
                      :task="selectedTask" @changed="openTask(selectedTask.id, true)" />
      <RewardAdjustment v-if="platform && ['in_progress','rework','pending_review'].includes(selectedTask.status)"
                        :key="selectedTask.id" :task-id="selectedTask.id" />
    </section>
    <TaskReports v-if="selectedTask && (insurer || selectedTask.can_read_report) && ['pending_review','rework','completed','ended','cancelled'].includes(selectedTask.status)"
                 :key="selectedTask.id" :task="selectedTask" :can-review="insurer" @changed="openTask(selectedTask.id, true)" />
    <DownloadGrants v-if="platform && selectedTask && selectedTask.status !== 'draft'"
                    :key="'download-' + selectedTask.id" :task-id="selectedTask.id" kind="download" />
    <DownloadGrants v-if="platform && selectedTask && selectedTask.status !== 'draft'"
                    :key="'preview-' + selectedTask.id" :task-id="selectedTask.id" kind="preview" />
  </template>

  <section v-else class="panel">
    <h2>调查员医院覆盖</h2>
    <p v-if="!roster.length && !busy" class="muted">当前没有有效调查员。可在账号菜单维护。</p>
    <form v-else class="inline-form" @submit.prevent="saveCoverage">
      <label for="coverage-member">调查员</label>
      <select id="coverage-member" v-model="member" required
              @change="hospitalCoverage = [...(roster.find(item => item.id === member)?.hospital_ids ?? [])]">
        <option value="" disabled>选择调查员</option>
        <option v-for="item in roster" :key="item.id" :value="item.id">{{ item.login }}</option>
      </select>
      <fieldset v-if="member">
        <legend>覆盖医院</legend>
        <label v-for="item in availableHospitals" :key="item.id" class="role-option">
          <input v-model="hospitalCoverage" type="checkbox" :value="item.id">{{ item.name }}
        </label>
      </fieldset>
      <button class="primary" :disabled="!member || busy">保存覆盖医院</button>
    </form>
  </section>
</template>
