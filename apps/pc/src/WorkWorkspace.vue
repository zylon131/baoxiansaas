<script setup lang="ts">
import { computed, defineAsyncComponent, defineComponent, h, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  ElButton, ElCheckbox, ElCheckboxGroup, ElDialog, ElDrawer, ElEmpty,
  ElForm, ElFormItem, ElInput, ElMessage, ElMessageBox, ElOption, ElPagination, ElSelect,
  ElStep, ElSteps, ElSwitch, ElTable, ElTableColumn, ElTag, ElTimeline, ElTimelineItem, ElTooltip,
} from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import TaskReports from './TaskReports.vue'
import DownloadGrants from './DownloadGrants.vue'
import RewardAdjustment from './RewardAdjustment.vue'
import ReportWorkflow from '../../shared/ReportWorkflow.vue'
import { api, apiPage, ApiError, message, type Actor } from '../../shared/api'
import { watchWhileVisible } from '../../shared/poll'
import {
  copyText, formatDateTime, historyActionLabels, shortTaskNumber,
  taskStatuses, taskStepState, taskTypeShort, taskTypes, terminal,
  type Hospital, type Task, type TaskStatus, type TaskType,
} from '../../shared/work'

const props = defineProps<{ actor: Actor, area?: Area, taskId?: string, review?: boolean }>()
const emit = defineEmits<{
  pendingCount: [count: number]
  'update:area': [area: Area]
  // 任务抽屉与审核台的开关同步到地址栏：id 为空表示关闭抽屉。
  navigate: [id: string | undefined, review: boolean]
}>()

// 日期控件体积大且只在弹窗里用，首次打开弹窗时再加载。
const LazyDatePicker = defineAsyncComponent({
  loader: () => import('element-plus/es/components/date-picker/index'),
  loadingComponent: defineComponent({
    inheritAttrs: false,
    setup: () => () => h(ElInput, { modelValue: '正在加载日期控件…', disabled: true }),
  }),
})

const platform = props.actor.roles.includes('platform_admin')
const insurer = props.actor.roles.includes('insurer_staff')
const supervisor = props.actor.roles.includes('supervisor')
const investigator = props.actor.roles.includes('investigator')

type Area = 'tasks' | 'cases' | 'hospitals' | 'coverage'
type View = 'all' | 'focus' | 'active' | 'done' | 'overdue'
type KpiStats = {
  total: number, pending_review: number, pending_dispatch: number, in_progress: number,
  rework: number, completed: number, active: number, overdue: number,
}
type CaseItem = { id: string, case_number: string, accident_date?: string | null, injured_count?: number, task_count?: number }
type Injury = { id: string, hospital_id: string, name: string, phone?: string, notes?: string }
type Member = { id: string, login: string, hospital_ids: string[], covers_hospital: boolean, rated_types?: TaskType[] }

const PAGE_SIZE = 100
const areaLabels: Record<Area, string> = {
  tasks: platform ? '全平台任务进度' : supervisor ? '受托任务中心' : '任务中心',
  cases: '案件与伤员',
  hospitals: '医院目录',
  coverage: '调查员医院覆盖',
}
const areas: Area[] = platform ? ['tasks', 'hospitals'] : insurer ? ['tasks', 'cases'] : ['tasks', 'coverage']
// 页面区域由地址栏 hash 记录（见 App.vue），刷新后回到原来的位置。
const area = ref<Area>(props.area && areas.includes(props.area) ? props.area : 'tasks')

const hospitals = ref<Hospital[]>([])
const cases = ref<CaseItem[]>([])
const allTasks = ref<Task[]>([])
const roster = ref<Member[]>([])
const partners = ref<{ id: string, name: string }[]>([])
const injuries = ref<Injury[]>([])
const caseTasks = ref<Task[]>([])

const busy = ref(false)
const detailBusy = ref(false)
const error = ref('')
const numberFilter = ref('')
const statusFilter = ref<TaskStatus | ''>('')
const kpiMode = ref<View>('all')
const stats = ref<KpiStats>()
// 自动更新：上一次读到的统计快照，以及检查失败时显示在页面上的说明。
let lastStats = ''
const autoUpdateError = ref('')
let stopAutoUpdate: (() => void) | undefined
const taskPage = ref(1)
const taskTotal = ref(0)
const casePage = ref(1)
const caseTotal = ref(0)

// Drawers & Modals
const taskDrawerOpen = ref(false)
const selectedTask = ref<Task>()
const cancelDialogOpen = ref(false)
const cancelReason = ref('')

const caseDialogOpen = ref(false)
const caseForm = ref({ id: '', case_number: '', accident_date: '' })

const caseDrawerOpen = ref(false)
const selectedCase = ref<CaseItem>()

const injuryDialogOpen = ref(false)
const injuryForm = ref({ id: '', name: '', hospital_id: '', phone: '', notes: '' })

const taskDialogOpen = ref(false)
const editingTaskId = ref('')
const taskFormRef = ref<FormInstance>()
const draftForm = ref({
  injured_id: '', hospital_id: '', investigator_org_id: '', task_type: 'initial' as TaskType,
  due_at: '', contact: '', department: '', instructions: '', notes: '',
})
const taskRules: FormRules<typeof draftForm.value> = {
  injured_id: [{ required: true, message: '请选择目标伤员', trigger: 'change' }],
  hospital_id: [{ required: true, message: '请选择调查医院', trigger: 'change' }],
  investigator_org_id: [{ required: true, message: '请选择受托调查公司', trigger: 'change' }],
  due_at: [{ required: true, message: '请选择要求截止时间', trigger: 'change' }],
  instructions: [{ required: true, message: '请填写具体调查要求', trigger: 'blur' }],
}
// 打开表单时的快照，用于判断是否有未保存的修改。
const taskBaseline = ref('')
const taskDirty = computed(() => JSON.stringify(draftForm.value) !== taskBaseline.value)

const hospitalDialogOpen = ref(false)
const hospitalForm = ref({ id: '', name: '', active: true })

// Supervisor dispatch & coverage
const chosenInvestigator = ref('')
const coverageMember = ref('')
const hospitalCoverage = ref<string[]>([])
const copiedId = ref('')

const work = '/api/work'
const availableHospitals = computed(() => hospitals.value.filter(item => item.active))
const selfDispatch = computed(() => investigator && roster.value.length === 1 && roster.value[0]?.id === props.actor.id)

const hospitalName = (id?: string) => hospitals.value.find(item => item.id === id)?.name ?? '—'
const partnerName = (id?: string) => partners.value.find(item => item.id === id)?.name ?? (id ? '其他合作机构' : '—')
const memberLogin = (id?: string) => roster.value.find(item => item.id === id)?.login ?? (id ? '已指派' : '待指派')

// 派单只允许选择已配置本任务类型标准报酬的调查员。
const dispatchType = computed(() => selectedTask.value?.task_type ?? 'initial')
const isRated = (member?: Member) => !member || !member.rated_types || member.rated_types.includes(dispatchType.value)
const hasUnratedMember = computed(() => roster.value.some(item => !isRated(item)))

const dispatchLabel = computed(() => {
  if (selectedTask.value?.status === 'pending_dispatch') return selfDispatch.value ? '自领任务' : '确认派单'
  return selfDispatch.value ? '转派给自己' : '确认转派'
})

// 待办数字：保险公司看待审核，主管看待派单与驳回重查，平台看超期。
function pendingCount(summary: KpiStats) {
  if (insurer) return summary.pending_review
  if (supervisor) return summary.pending_dispatch + summary.rework
  return platform ? summary.overdue : 0
}

// 数字比上一次增加时弹一条提示；首次加载只更新数字。
function syncBadge(before?: KpiStats) {
  const summary = stats.value
  if (!summary) return
  const count = pendingCount(summary)
  emit('pendingCount', count)
  if (!before || count <= pendingCount(before)) return
  let hint = '有任务已超出截止时间'
  if (insurer) hint = '有调查报告等待您审核'
  else if (supervisor) hint = before.rework < summary.rework ? '有任务被驳回，需要安排重新调查' : '有新的委托任务等待派单'
  ElMessage.info(hint)
}

function selectKpi(mode: View) {
  kpiMode.value = mode
  statusFilter.value = ''
  taskPage.value = 1
  void run(reload)
}

function resetTaskSearch() {
  taskPage.value = 1
  void run(reload)
}

function resetFilters() {
  numberFilter.value = ''
  statusFilter.value = ''
  kpiMode.value = 'all'
  resetTaskSearch()
}

// SLA 快捷键：记录点击时写入的截止时间，日期被手动改动后高亮自动取消，避免快捷键“说谎”。
const slaHours = ref<number>()
const slaStamp = ref('')

// 调查要求快捷模板：通用医疗资料清单，全部为通用写法，不含伤员姓名等身份信息。
const instructionPresets = [
  { label: '病历全套', text: '请核实并复印：入院记录、手术记录、出院小结、影像报告（CT/MRI/DR）、费用清单及病历首页，复印件加盖医院病案管理专用章。' },
  { label: '影像资料', text: '请取得本次事故相关影像报告及影像资料（CT/MRI/DR），重点核对受伤部位与事故经过是否一致。' },
  { label: '住院核实', text: '请实地核实伤员住院情况：是否在院、床位号、主管医师及预计出院时间，并记录科室联系方式。' },
  { label: '费用清单', text: '请打印住院费用清单及每日费用明细，加盖医院收费专用章。' },
  { label: '出院材料', text: '请取得出院小结、诊断证明书及病历复印件（加盖医院印章），并确认实际出院日期。' },
]

function applyInstructionPreset(text: string) {
  const current = draftForm.value.instructions?.trim() ?? ''
  draftForm.value.instructions = current ? `${current}；${text}` : text
}

function setSlaHours(hours: number) {
  const target = new Date(Date.now() + hours * 3600_000)
  const local = new Date(target.getTime() - target.getTimezoneOffset() * 60000)
  draftForm.value.due_at = local.toISOString().slice(0, 16)
  slaHours.value = hours
  slaStamp.value = draftForm.value.due_at
}

function notBeforeToday(date: Date) {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  return date.getTime() < today.getTime()
}

function rowActionLabel(item: Task) {
  if (insurer && item.status === 'pending_review') return '去审核'
  if (insurer && item.status === 'draft') return '发布 / 编辑'
  if (supervisor && item.status === 'pending_dispatch') return '去派单'
  if (investigator && item.assignee_id === props.actor.id && ['in_progress', 'rework'].includes(item.status)) return '提交报告'
  return '查看详情'
}

function isRowActionPrimary(item: Task) {
  return (insurer && item.status === 'pending_review')
    || (supervisor && item.status === 'pending_dispatch')
    || (investigator && item.assignee_id === props.actor.id && ['in_progress', 'rework'].includes(item.status))
}

// 步骤条：已取消停在取消时所在的步骤，已结束用警示色收尾。
const step = computed(() => selectedTask.value
  ? taskStepState(selectedTask.value)
  : { reached: 0, final: 'success' as const })
const stepTitles = computed(() => {
  const status = selectedTask.value?.status
  return ['委托建单', '机构派单', status === 'rework' ? '驳回重查' : '现场取证', '水印审核',
    status === 'cancelled' ? '已取消' : status === 'ended' ? '已结束' : '完成计费']
})

function stepStatus(index: number) {
  if (index === 4 && step.value.final !== 'success') return 'error'
  if (index === 2 && selectedTask.value?.status === 'rework') return 'error'
  if (step.value.final === 'cancelled' && index === step.value.reached) return 'wait'
  return undefined
}

async function copyTaskNo(num: string) {
  if (await copyText(num)) {
    copiedId.value = num
    ElMessage.success('已复制完整任务编号')
    window.setTimeout(() => { if (copiedId.value === num) copiedId.value = '' }, 1600)
  }
}

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (err) {
    error.value = message(err)
    ElMessage.error(error.value)
  } finally {
    busy.value = false
  }
}

async function loadMeta() {
  const jobs: Promise<unknown>[] = [api<Hospital[]>(work + '/hospitals').then(res => { hospitals.value = res })]
  if (insurer) jobs.push(api<{ id: string, name: string }[]>(work + '/partners').then(res => { partners.value = res }))
  if (supervisor) jobs.push(api<Member[]>(work + '/investigators').then(res => { roster.value = res }))
  await Promise.all(jobs)
}

function taskQuery() {
  const query = new URLSearchParams()
  if (numberFilter.value) query.set('number', numberFilter.value)
  if (statusFilter.value) query.set('status', statusFilter.value)
  if (kpiMode.value !== 'all') query.set('view', kpiMode.value)
  if (taskPage.value > 1) query.set('offset', String((taskPage.value - 1) * PAGE_SIZE))
  return query
}

function applyTasks(page: { items: Task[], total: number }, summary: KpiStats) {
  const before = stats.value
  allTasks.value = page.items
  taskTotal.value = page.total
  stats.value = summary
  lastStats = JSON.stringify(summary)
  syncBadge(before)
}

async function reload() {
  if (area.value === 'hospitals') {
    hospitals.value = await api<Hospital[]>(work + '/hospitals')
  } else if (area.value === 'cases') {
    const query = new URLSearchParams()
    if (numberFilter.value) query.set('number', numberFilter.value)
    if (casePage.value > 1) query.set('offset', String((casePage.value - 1) * PAGE_SIZE))
    const page = await apiPage<CaseItem>(work + '/cases?' + query)
    cases.value = page.items
    caseTotal.value = page.total
  } else if (area.value === 'tasks') {
    // 列表按筛选条件分页取数；KPI 卡片用独立的统计接口，不随搜索变化。
    const [page, summary] = await Promise.all([
      apiPage<Task>(work + '/tasks?' + taskQuery()),
      api<KpiStats>(work + '/tasks/stats'),
    ])
    applyTasks(page, summary)
  } else if (area.value === 'coverage') {
    const [members, hosps] = await Promise.all([
      api<Member[]>(work + '/investigators'),
      api<Hospital[]>(work + '/hospitals'),
    ])
    roster.value = members
    hospitals.value = hosps
    if (!coverageMember.value && members.length) {
      coverageMember.value = members[0]!.id
      hospitalCoverage.value = [...members[0]!.hospital_ids]
    }
  }
}

// 自动更新：页面可见时每分钟读一次统计，数字有变化才静默刷新列表与卡片，不碰表单、弹窗和任务抽屉。
// 有操作进行中时跳过这一次；检查失败在页面上标明，下一次成功后清除。
async function checkForUpdates() {
  if (busy.value) return
  try {
    const summary = await api<KpiStats>(work + '/tasks/stats')
    const snapshot = JSON.stringify(summary)
    if (snapshot !== lastStats) {
      if (area.value === 'tasks' && lastStats) {
        applyTasks(await apiPage<Task>(work + '/tasks?' + taskQuery()), summary)
      } else {
        const before = stats.value
        stats.value = summary
        lastStats = snapshot
        syncBadge(before)
      }
    }
    autoUpdateError.value = ''
  } catch {
    autoUpdateError.value = '自动更新暂不可用，稍后会重试'
  }
}

function changeArea(next: Area, sync = true) {
  area.value = next
  numberFilter.value = ''
  statusFilter.value = ''
  kpiMode.value = 'all'
  taskPage.value = 1
  casePage.value = 1
  if (sync) emit('update:area', next)
  void run(reload)
}

watch(() => props.area, value => {
  if (value && areas.includes(value) && value !== area.value) changeArea(value, false)
})

// 正在读取详情的任务：点击处理已发起请求时，地址变化触发的监听不再重复请求。
let openingId = ''
// 地址栏里的任务：分享链接、刷新或前进后退切换到某个任务时打开抽屉；清空时关闭。
// 关闭过的任务仍在 selectedTask 里，所以还要看抽屉是否开着。
watch(() => props.taskId, id => {
  if (id && id !== openingId && (id !== selectedTask.value?.id || !taskDrawerOpen.value)) void openTaskDrawer(id)
  else if (!id && taskDrawerOpen.value) taskDrawerOpen.value = false
}, { immediate: true })
watch(taskDrawerOpen, open => { if (!open) emit('navigate', undefined, false) })

// ─── Hospital CRUD ───
function openHospitalModal(item?: Hospital) {
  hospitalForm.value = item ? { ...item } : { id: '', name: '', active: true }
  hospitalDialogOpen.value = true
}

function saveHospital() {
  if (!hospitalForm.value.name.trim()) {
    ElMessage.warning('请输入医院名称')
    return
  }
  void run(async () => {
    const id = hospitalForm.value.id
    await api(work + '/hospitals' + (id ? '/' + id : ''), id ? 'PUT' : 'POST', {
      name: hospitalForm.value.name.trim(),
      active: hospitalForm.value.active,
    })
    hospitalDialogOpen.value = false
    await reload()
    ElMessage.success(id ? '医院信息已更新' : '医院已新增')
  })
}

// ─── Case & Injured Workflow ───
function openCaseModal(item?: CaseItem) {
  caseForm.value = item
    ? { id: item.id, case_number: item.case_number, accident_date: item.accident_date ?? '' }
    : { id: '', case_number: '', accident_date: '' }
  caseDialogOpen.value = true
}

function saveCase() {
  if (!caseForm.value.case_number.trim()) {
    ElMessage.warning('请输入保险案件编号')
    return
  }
  void run(async () => {
    const data = caseForm.value
    const saved = await api<CaseItem>(work + '/cases' + (data.id ? '/' + data.id : ''), data.id ? 'PUT' : 'POST', {
      case_number: data.case_number.trim(),
      accident_date: data.accident_date || null,
    })
    caseDialogOpen.value = false
    await reload()
    ElMessage.success(data.id ? '案件信息已更新' : '案件已创建，请继续录入伤员并发起任务')
    if (!data.id) {
      await openCaseDrawer(saved)
    } else if (selectedCase.value?.id === saved.id) {
      selectedCase.value = { ...selectedCase.value, ...saved }
    }
  })
}

async function loadCaseTasks(caseId: string) {
  caseTasks.value = await api<Task[]>(work + '/tasks?case_id=' + encodeURIComponent(caseId))
}

const tasksOf = (injuredId: string) => caseTasks.value.filter(task => task.injured_id === injuredId)

async function openCaseDrawer(item: CaseItem) {
  selectedCase.value = item
  caseDrawerOpen.value = true
  detailBusy.value = true
  try {
    const [hosps, partnerList, injuryList] = await Promise.all([
      api<Hospital[]>(work + '/hospitals'),
      api<{ id: string, name: string }[]>(work + '/partners'),
      api<Injury[]>(work + '/cases/' + item.id + '/injured'),
      loadCaseTasks(item.id),
    ])
    hospitals.value = hosps
    partners.value = partnerList
    injuries.value = injuryList
  } catch (err) {
    ElMessage.error(message(err))
  } finally {
    detailBusy.value = false
  }
}

function openTaskFromCase(task: Task) {
  caseDrawerOpen.value = false
  void openTaskDrawer(task.id)
}

function openInjuryModal(existing?: Injury) {
  if (!existing) {
    injuryForm.value = { id: '', name: '', hospital_id: availableHospitals.value[0]?.id ?? '', phone: '', notes: '' }
    injuryDialogOpen.value = true
    return
  }
  void run(async () => {
    const data = await api<Injury>(work + '/injured/' + existing.id)
    injuryForm.value = {
      id: existing.id,
      name: data.name ?? '',
      hospital_id: data.hospital_id,
      phone: data.phone ?? '',
      notes: data.notes ?? '',
    }
    injuryDialogOpen.value = true
  })
}

function saveInjury() {
  if (!selectedCase.value || !injuryForm.value.name.trim() || !injuryForm.value.hospital_id) {
    ElMessage.warning('请填写伤员姓名并选择就诊医院')
    return
  }
  void run(async () => {
    const current = selectedCase.value!
    const { id, ...payload } = injuryForm.value
    await api(id ? work + '/injured/' + id : work + '/cases/' + current.id + '/injured', id ? 'PUT' : 'POST', {
      ...payload,
      name: payload.name.trim(),
      phone: payload.phone.trim() || null,
      notes: payload.notes.trim() || null,
    })
    injuryDialogOpen.value = false
    injuries.value = await api<Injury[]>(work + '/cases/' + current.id + '/injured')
    await reload()
    ElMessage.success(id ? '伤员信息已更新' : '伤员已录入，可直接发起调查任务')
  })
}

function openNewTaskModal(preselectInjury?: Injury) {
  editingTaskId.value = ''
  const chosenInjury = preselectInjury ?? injuries.value[0]
  draftForm.value = {
    injured_id: chosenInjury?.id ?? '',
    hospital_id: chosenInjury?.hospital_id ?? availableHospitals.value[0]?.id ?? '',
    investigator_org_id: partners.value[0]?.id ?? '',
    task_type: 'initial',
    due_at: '',
    contact: '',
    department: '',
    instructions: '',
    notes: '',
  }
  setSlaHours(48)
  taskBaseline.value = JSON.stringify(draftForm.value)
  taskDialogOpen.value = true
}

function onInjuryChange() {
  const item = injuries.value.find(entry => entry.id === draftForm.value.injured_id)
  if (item) draftForm.value.hospital_id = item.hospital_id
}

// 表单有未保存修改时，关闭前先确认。
function closeTaskDialog() {
  if (!taskDirty.value) {
    taskDialogOpen.value = false
    return
  }
  ElMessageBox.confirm('表单里有尚未保存的内容，关闭后将丢失。', '未保存的修改', {
    confirmButtonText: '放弃修改', cancelButtonText: '继续编辑', type: 'warning',
  }).then(() => { taskDialogOpen.value = false }).catch(() => { /* 继续编辑 */ })
}

async function publishTaskById(taskId: string, confirmDuplicate = false): Promise<Task> {
  try {
    return await api<Task>(work + '/tasks/' + taskId + '/publish', 'POST', { confirm_duplicate: confirmDuplicate })
  } catch (err) {
    if (err instanceof ApiError && err.code === 'duplicate_task' && !confirmDuplicate) {
      await ElMessageBox.confirm(
        err.message + ' 如确需并行开展调查，请点击「确认另行发布」。',
        '重复调查委托提醒',
        { confirmButtonText: '确认另行发布', cancelButtonText: '保留为草稿', type: 'warning' },
      )
      return await api<Task>(work + '/tasks/' + taskId + '/publish', 'POST', { confirm_duplicate: true })
    }
    throw err
  }
}

async function submitTaskForm(publishImmediately: boolean) {
  if (!selectedCase.value || busy.value) return
  // 字段级错误直接显示在对应输入项下方。
  if (!await taskFormRef.value?.validate().then(() => true, () => false)) return
  void run(async () => {
    const key = editingTaskId.value
    const created = await api<Task>(work + '/tasks' + (key ? '/' + key : ''), key ? 'PUT' : 'POST', {
      ...draftForm.value,
      case_id: selectedCase.value!.id,
      due_at: new Date(draftForm.value.due_at).toISOString(),
      department: draftForm.value.department.trim() || null,
      contact: draftForm.value.contact.trim() || null,
      instructions: draftForm.value.instructions.trim(),
      notes: draftForm.value.notes.trim() || null,
    })

    let finalTask = created
    let published = false
    if (publishImmediately) {
      try {
        finalTask = await publishTaskById(created.id)
        published = true
      } catch (err) {
        if (err === 'cancel') {
          ElMessage.info('已保留为草稿任务，可在任务中心随时发布。')
        } else {
          ElMessage.warning(`草稿已保存，但发布未完成：${message(err)}`)
        }
      }
    }

    taskBaseline.value = JSON.stringify(draftForm.value)
    taskDialogOpen.value = false
    caseDrawerOpen.value = false
    if (area.value !== 'tasks') changeArea('tasks')
    else await reload()
    await loadCaseTasks(created.case_id!)
    await openTaskDrawer(finalTask.id)
    if (published) ElMessage.success('调查任务已发布，已按当前委托价与服务价计费。')
    else if (!publishImmediately) ElMessage.success(key ? '任务草稿已更新' : '任务草稿已保存')
  })
}

// ─── Task Detail Drawer & Actions ───
async function openTaskDrawer(id: string, refreshList = false) {
  if (id !== props.taskId) emit('navigate', id, false)
  openingId = id
  taskDrawerOpen.value = true
  detailBusy.value = true
  chosenInvestigator.value = ''
  cancelReason.value = ''
  try {
    const detail = await api<Task>(work + '/tasks/' + id)
    selectedTask.value = detail
    if (refreshList) await reload()
    if (supervisor) {
      const h = detail.hospital_id ?? ''
      roster.value = await api<Member[]>(work + '/investigators?hospital_id=' + encodeURIComponent(h))
    }
  } catch (err) {
    // 链接指向的任务当前账号看不到时，不留一个空抽屉。
    if (selectedTask.value?.id !== id) taskDrawerOpen.value = false
    ElMessage.error(message(err))
  } finally {
    detailBusy.value = false
    openingId = ''
  }
}

function editCurrentDraft() {
  if (!selectedTask.value) return
  void run(async () => {
    const task = await api<Task>(work + '/tasks/' + selectedTask.value!.id)
    if (!task.case_id || !task.injured_id || !task.investigator_org_id || task.status !== 'draft') {
      throw new ApiError(409, '仅草稿状态支持编辑，请刷新任务。')
    }
    const casePath = work + '/cases/' + task.case_id
    const [caseData, hosps, partnerList, injuryList] = await Promise.all([
      api<CaseItem>(casePath),
      api<Hospital[]>(work + '/hospitals'),
      api<{ id: string, name: string }[]>(work + '/partners'),
      api<Injury[]>(casePath + '/injured'),
    ])
    selectedCase.value = caseData
    hospitals.value = hosps
    partners.value = partnerList
    injuries.value = injuryList
    const date = new Date(task.due_at)
    editingTaskId.value = task.id
    draftForm.value = {
      injured_id: task.injured_id,
      investigator_org_id: task.investigator_org_id,
      hospital_id: task.hospital_id ?? '',
      task_type: task.task_type,
      due_at: new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16),
      contact: task.contact ?? '',
      department: task.department ?? '',
      instructions: task.instructions ?? '',
      notes: task.notes ?? '',
    }
    taskBaseline.value = JSON.stringify(draftForm.value)
    taskDialogOpen.value = true
  })
}

function publishCurrentTask() {
  if (!selectedTask.value) return
  void run(async () => {
    try {
      await publishTaskById(selectedTask.value!.id)
      await reload()
      await openTaskDrawer(selectedTask.value!.id)
      ElMessage.success('任务已发布，已按当前委托价与服务价计费。')
    } catch (err) {
      if (err !== 'cancel') throw err
    }
  })
}

function dispatchCurrentTask() {
  if (!selectedTask.value) return
  const targetId = selfDispatch.value ? props.actor.id : chosenInvestigator.value
  const target = selfDispatch.value ? roster.value[0] : roster.value.find(item => item.id === targetId)
  if (!targetId) {
    ElMessage.warning('请选择执行调查员')
    return
  }
  if (!isRated(target)) {
    ElMessage.warning('该调查员缺少本任务类型的标准报酬，请先在「调查员报酬」中配置后再派单。')
    return
  }
  void run(async () => {
    const id = selectedTask.value!.id
    await api<Task>(work + '/tasks/' + id + '/assign', 'POST', { investigator_id: targetId })
    chosenInvestigator.value = ''
    await reload()
    await openTaskDrawer(id)
    ElMessage.success('派单已生效，已按当前标准报酬计入本次任务。')
  })
}

function confirmCancelTask() {
  if (!selectedTask.value || !cancelReason.value.trim()) {
    ElMessage.warning('请填写取消原因')
    return
  }
  void run(async () => {
    const id = selectedTask.value!.id
    await api<Task>(work + '/tasks/' + id + '/cancel', 'POST', { reason: cancelReason.value.trim() })
    cancelDialogOpen.value = false
    cancelReason.value = ''
    await reload()
    await openTaskDrawer(id)
    ElMessage.success('任务已取消（不产生正常费用）。')
  })
}

// ─── Supervisor Coverage ───
function onCoverageMemberChange(id: string) {
  coverageMember.value = id
  hospitalCoverage.value = [...(roster.value.find(item => item.id === id)?.hospital_ids ?? [])]
}

function saveCoverage() {
  if (!coverageMember.value) return
  void run(async () => {
    await api(work + '/investigators/' + coverageMember.value + '/coverage', 'PUT', { hospital_ids: hospitalCoverage.value })
    await reload()
    ElMessage.success('调查员医院覆盖配置已更新')
  })
}

onMounted(() => {
  void run(async () => {
    await loadMeta()
    await reload()
  })
  stopAutoUpdate = watchWhileVisible(() => void checkForUpdates())
})
onBeforeUnmount(() => stopAutoUpdate?.())
</script>

<template>
  <div>
    <!-- Page Header -->
    <div class="page-header">
      <div>
        <h2>{{ areaLabels[area] }}</h2>
        <p v-if="insurer">发起人伤医疗调查委托、跟踪医院现场取证进度并完成报告审核与计费。</p>
        <p v-else-if="supervisor">按医院覆盖指派外勤调查员，跟进在途任务交付进度与驳回重查。</p>
        <p v-else>监控已发布调查任务进度、维护医院基础目录与报告查看授权。</p>
      </div>
      <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap;">
        <div class="chip-row">
          <button
            v-for="option in areas"
            :key="option"
            type="button"
            class="quick-chip"
            :class="{ 'quick-chip--active': area === option }"
            @click="changeArea(option)"
          >
            {{ areaLabels[option] }}
          </button>
        </div>
        <!-- 自动更新失败时在每个区域都能看到，下一次检查成功后消失。 -->
        <span v-if="autoUpdateError" class="text-danger" style="font-size: 12px;" role="status">{{ autoUpdateError }}</span>
        <ElButton v-if="insurer" type="primary" @click="openCaseModal()">+ 新建案件 / 发单</ElButton>
        <ElButton v-if="platform && area === 'hospitals'" type="primary" @click="openHospitalModal()">+ 新增医院</ElButton>
      </div>
    </div>

    <!-- ═══ AREA 1: TASKS ═══ -->
    <template v-if="area === 'tasks'">
      <!-- Role-specific KPI Summary Strip：数字来自统计接口，点击后按对应口径筛选列表 -->
      <div class="kpi-grid">
        <button type="button" class="kpi-card kpi-card--clickable" :class="{ 'kpi-card--active': kpiMode === 'all' && !statusFilter }" @click="selectKpi('all')">
          <span class="kpi-label">
            <span class="kpi-icon kpi-icon--blue" aria-hidden="true"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 6h16M4 12h16M4 18h10"/></svg></span>
            {{ platform ? '全平台已发布任务' : '全部任务' }}
          </span>
          <span class="kpi-value">{{ stats?.total ?? 0 }}</span>
          <span class="kpi-sub">点击查看全部记录</span>
        </button>

        <button
          v-if="insurer"
          type="button"
          class="kpi-card kpi-card--clickable"
          :class="{ 'kpi-card--active': kpiMode === 'focus' }"
          @click="selectKpi('focus')"
        >
          <span class="kpi-label">
            <span class="kpi-icon kpi-icon--amber" aria-hidden="true"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="3"/></svg></span>
            待我审核 <span v-if="stats?.pending_review" class="status-pill" data-status="pending_review">需处理</span>
          </span>
          <span class="kpi-value kpi-value--warning">{{ stats?.pending_review ?? 0 }}</span>
          <span class="kpi-sub">已提交报告，等待审核计费</span>
        </button>

        <button
          v-else-if="supervisor"
          type="button"
          class="kpi-card kpi-card--clickable"
          :class="{ 'kpi-card--active': kpiMode === 'focus' }"
          @click="selectKpi('focus')"
        >
          <span class="kpi-label">
            <span class="kpi-icon kpi-icon--amber" aria-hidden="true"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4z"/></svg></span>
            待派单 <span v-if="stats?.pending_dispatch" class="status-pill" data-status="pending_dispatch">待指派</span>
          </span>
          <span class="kpi-value kpi-value--warning">{{ stats?.pending_dispatch ?? 0 }}</span>
          <span class="kpi-sub">保险公司已委托，等待分配调查员</span>
        </button>

        <button
          v-else
          type="button"
          class="kpi-card kpi-card--clickable"
          :class="{ 'kpi-card--active': kpiMode === 'focus' }"
          @click="selectKpi('focus')"
        >
          <span class="kpi-label">
            <span class="kpi-icon kpi-icon--blue" aria-hidden="true"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l2-6 4 12 2-6h6"/></svg></span>
            在途执行中
          </span>
          <span class="kpi-value kpi-value--primary">{{ stats?.active ?? 0 }}</span>
          <span class="kpi-sub">含待派单、调查中、待审核与重查</span>
        </button>

        <button
          type="button"
          class="kpi-card kpi-card--clickable"
          :class="{ 'kpi-card--active': kpiMode === (platform ? 'overdue' : 'active') }"
          @click="selectKpi(platform ? 'overdue' : 'active')"
        >
          <span class="kpi-label">
            <span class="kpi-icon" :class="platform ? 'kpi-icon--coral' : 'kpi-icon--blue'" aria-hidden="true">
              <svg v-if="platform" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 1.8 20.2a1.2 1.2 0 0 0 1 1.8h18.4a1.2 1.2 0 0 0 1-1.8z"/><path d="M12 9v5"/><path d="M12 17.5h.01"/></svg>
              <svg v-else width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/></svg>
            </span>
            {{ supervisor ? '调查进行中' : insurer ? '在途 / 草稿' : '已超期预警' }}
          </span>
          <span class="kpi-value" :class="platform && stats?.overdue ? 'kpi-value--danger' : 'kpi-value--primary'">
            {{ supervisor ? stats?.in_progress ?? 0 : insurer ? (stats?.active ?? 0) - (stats?.pending_review ?? 0) : stats?.overdue ?? 0 }}
          </span>
          <span class="kpi-sub">{{ supervisor ? '外勤正在医院现场取证' : insurer ? '含草稿、待派单、调查中与重查' : '超出截止时间仍未终结的任务' }}</span>
        </button>

        <button
          type="button"
          class="kpi-card kpi-card--clickable"
          :class="{ 'kpi-card--active': kpiMode === 'done' }"
          @click="selectKpi('done')"
        >
          <span class="kpi-label">
            <span class="kpi-icon" :class="supervisor ? 'kpi-icon--coral' : 'kpi-icon--green'" aria-hidden="true"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m8.5 12 2.5 2.5 4.5-5"/></svg></span>
            {{ supervisor ? '驳回待重查' : '已完成计费' }}
          </span>
          <span class="kpi-value" :class="supervisor && stats?.rework ? 'kpi-value--danger' : 'kpi-value--success'">
            {{ supervisor ? stats?.rework ?? 0 : stats?.completed ?? 0 }}
          </span>
          <span class="kpi-sub">{{ supervisor ? '保险侧驳回需补充取证' : '审核认可且已生成费用' }}</span>
        </button>
      </div>

      <section class="surface-card">
        <div class="filter-bar">
          <ElInput
            v-model="numberFilter"
            :placeholder="insurer ? '输入案件编号、伤员姓名或任务编号模糊查询' : '支持输入任务编号前缀或尾号模糊搜索…'"
            clearable
            style="width: 280px;"
            @keyup.enter="resetTaskSearch"
            @clear="resetTaskSearch"
          />
          <ElSelect v-model="statusFilter" placeholder="按状态筛选" clearable style="width: 160px;" @change="kpiMode = 'all'; resetTaskSearch()">
            <ElOption v-for="(label, key) in taskStatuses" :key="key" :label="label" :value="key" />
          </ElSelect>
          <ElButton :loading="busy" @click="resetTaskSearch">查询</ElButton>
          <div class="filter-bar__spacer" />
          <span class="muted tabular" style="font-size: 12px;">共 {{ taskTotal }} 条任务</span>
        </div>

        <ElTable v-if="allTasks.length" :data="allTasks" v-loading="busy" stripe @row-click="(row: Task) => openTaskDrawer(row.id)">
          <ElTableColumn label="任务编号" :width="platform ? undefined : 146" :min-width="platform ? 220 : undefined">
            <template #default="{ row }">
              <div class="task-id-cell" @click.stop>
                <ElTooltip :content="row.task_number" placement="top">
                  <span class="task-id-code">{{ shortTaskNumber(row.task_number) }}</span>
                </ElTooltip>
                <button type="button" class="copy-icon-btn" :title="copiedId === row.task_number ? '已复制' : '复制编号'" @click.stop="copyTaskNo(row.task_number)">
                  <span v-if="copiedId === row.task_number" style="font-size: 12px; color: var(--success);">✓</span>
                  <svg v-else width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>
                </button>
              </div>
            </template>
          </ElTableColumn>

          <ElTableColumn v-if="insurer" label="案件 / 伤员" width="150">
            <template #default="{ row }">
              <div class="case-cell">
                <span class="mono" style="font-weight: 500;">{{ row.case_number || '—' }}</span>
                <span class="text-secondary">{{ row.injured_name || '—' }}</span>
              </div>
            </template>
          </ElTableColumn>

          <ElTableColumn v-if="!platform" label="调查医院" min-width="132" show-overflow-tooltip>
            <template #default="{ row }">
              <strong>{{ hospitalName(row.hospital_id) }}</strong>
            </template>
          </ElTableColumn>

          <ElTableColumn v-if="insurer" label="受托调查机构" min-width="130" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="text-secondary">{{ partnerName(row.investigator_org_id) }}</span>
            </template>
          </ElTableColumn>

          <ElTableColumn v-if="supervisor" label="执行调查员" min-width="130" show-overflow-tooltip>
            <template #default="{ row }">
              <span :class="row.assignee_id ? 'mono' : 'muted'">{{ memberLogin(row.assignee_id) }}</span>
            </template>
          </ElTableColumn>

          <ElTableColumn label="类型" :width="platform ? 90 : 66">
            <template #default="{ row }">
              <ElTag size="small" effect="plain" type="info">{{ taskTypeShort[row.task_type as TaskType] }}</ElTag>
            </template>
          </ElTableColumn>

          <ElTableColumn label="状态" width="168" class-name="cell-nowrap">
            <template #default="{ row }">
              <span class="status-pill" :data-status="row.status">{{ taskStatuses[row.status as TaskStatus] }}</span>
              <span v-if="row.overdue" class="overdue-badge">已超期</span>
            </template>
          </ElTableColumn>

          <ElTableColumn label="截止时间" :width="platform ? undefined : 136" :min-width="platform ? 170 : undefined" class-name="cell-nowrap">
            <template #default="{ row }">
              <span class="tabular" :class="row.overdue ? 'text-danger' : 'text-secondary'">{{ formatDateTime(row.due_at) }}</span>
            </template>
          </ElTableColumn>

          <ElTableColumn label="操作" :width="platform ? undefined : 96" :min-width="platform ? 120 : undefined" align="right">
            <template #default="{ row }">
              <ElButton
                :type="isRowActionPrimary(row as Task) ? 'primary' : 'default'"
                :link="!isRowActionPrimary(row as Task)"
                size="small"
                @click.stop="openTaskDrawer(row.id)"
              >
                {{ rowActionLabel(row as Task) }}
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>

        <ElEmpty v-else description="当前筛选条件下暂无任务">
          <ElButton v-if="insurer" type="primary" @click="openCaseModal()">新建案件并发起任务</ElButton>
          <ElButton v-else @click="resetFilters">重置筛选</ElButton>
        </ElEmpty>

        <ElPagination
          v-if="taskTotal > PAGE_SIZE"
          v-model:current-page="taskPage"
          :page-size="PAGE_SIZE"
          :total="taskTotal"
          layout="total, prev, pager, next"
          @current-change="run(reload)"
        />
      </section>
    </template>

    <!-- ═══ AREA 2: CASES (Insurer Only) ═══ -->
    <template v-else-if="area === 'cases'">
      <section class="surface-card">
        <div class="filter-bar">
          <ElInput
            v-model="numberFilter"
            placeholder="输入案件编号关键字模糊搜索…"
            clearable
            style="width: 280px;"
            @keyup.enter="casePage = 1; run(reload)"
            @clear="casePage = 1; run(reload)"
          />
          <ElButton :loading="busy" @click="casePage = 1; run(reload)">查询案件</ElButton>
          <div class="filter-bar__spacer" />
          <span class="muted tabular" style="font-size: 12px;">共 {{ caseTotal }} 件案件</span>
        </div>

        <ElTable v-if="cases.length" :data="cases" v-loading="busy" stripe @row-click="(row: CaseItem) => openCaseDrawer(row)">
          <ElTableColumn label="案件编号" min-width="200">
            <template #default="{ row }"><strong class="mono">{{ row.case_number }}</strong></template>
          </ElTableColumn>
          <ElTableColumn label="事故日期" width="140">
            <template #default="{ row }"><span class="tabular text-secondary">{{ row.accident_date || '—' }}</span></template>
          </ElTableColumn>
          <ElTableColumn label="已录伤员" width="110" align="right">
            <template #default="{ row }"><span class="tabular">{{ row.injured_count ?? 0 }} 人</span></template>
          </ElTableColumn>
          <ElTableColumn label="已发任务" width="110" align="right">
            <template #default="{ row }"><span class="tabular">{{ row.task_count ?? 0 }} 单</span></template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="210" align="right">
            <template #default="{ row }">
              <ElButton type="primary" link @click.stop="openCaseDrawer(row as CaseItem)">管理伤员与发单</ElButton>
              <ElButton link @click.stop="openCaseModal(row as CaseItem)">编辑</ElButton>
            </template>
          </ElTableColumn>
        </ElTable>

        <ElEmpty v-else description="暂无案件记录">
          <ElButton type="primary" @click="openCaseModal()">+ 新建第一个案件</ElButton>
        </ElEmpty>

        <ElPagination
          v-if="caseTotal > PAGE_SIZE"
          v-model:current-page="casePage"
          :page-size="PAGE_SIZE"
          :total="caseTotal"
          layout="total, prev, pager, next"
          @current-change="run(reload)"
        />
      </section>
    </template>

    <!-- ═══ AREA 3: HOSPITALS (Platform Admin) ═══ -->
    <template v-else-if="area === 'hospitals'">
      <section class="surface-card">
        <div class="card-head">
          <h3>平台合作医院目录</h3>
          <span class="card-head__meta">共 {{ hospitals.length }} 家医院（停用医院不可用于新委托）</span>
        </div>
        <ElTable v-if="hospitals.length" :data="hospitals" v-loading="busy" stripe>
          <ElTableColumn prop="name" label="医院名称" min-width="260">
            <template #default="{ row }"><strong>{{ row.name }}</strong></template>
          </ElTableColumn>
          <ElTableColumn label="状态" width="120">
            <template #default="{ row }">
              <span class="status-pill" :data-status="row.active ? 'completed' : 'cancelled'">{{ row.active ? '启用' : '停用' }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="120" align="right">
            <template #default="{ row }">
              <ElButton type="primary" link @click="openHospitalModal(row as Hospital)">编辑</ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
        <ElEmpty v-else description="暂无医院目录">
          <ElButton type="primary" @click="openHospitalModal()">新增医院</ElButton>
        </ElEmpty>
      </section>
    </template>

    <!-- ═══ AREA 4: HOSPITAL COVERAGE (Supervisor) ═══ -->
    <template v-else-if="area === 'coverage'">
      <section class="surface-card">
        <div class="card-head">
          <div>
            <h3>调查员常驻/覆盖医院配置</h3>
            <span class="card-head__meta">派单时会置顶并标注覆盖目标医院的外勤调查员</span>
          </div>
        </div>
        <ElEmpty v-if="!roster.length && !busy" description="当前暂无启用中的调查员账号，可在「账号与权限」菜单创建。" />
        <div v-else style="display: grid; gap: 18px; max-width: 680px;">
          <div>
            <label style="display: block; font-size: 13px; font-weight: 600; color: var(--ink-secondary); margin-bottom: 8px;">选择调查员</label>
            <ElSelect :model-value="coverageMember" style="width: 320px;" @change="onCoverageMemberChange">
              <ElOption v-for="m in roster" :key="m.id" :label="`${m.login}（已覆盖 ${m.hospital_ids.length} 家医院）`" :value="m.id" />
            </ElSelect>
          </div>
          <div v-if="coverageMember" style="padding: 16px; border-radius: 10px; background: var(--surface-tint); border: 1px solid var(--border);">
            <div style="font-size: 13px; font-weight: 600; color: var(--ink); margin-bottom: 12px;">勾选覆盖医院</div>
            <ElCheckboxGroup v-model="hospitalCoverage" style="display: flex; flex-wrap: wrap; gap: 12px 20px;">
              <ElCheckbox v-for="h in availableHospitals" :key="h.id" :value="h.id">{{ h.name }}</ElCheckbox>
            </ElCheckboxGroup>
          </div>
          <div>
            <ElButton type="primary" :loading="busy" :disabled="!coverageMember" @click="saveCoverage">保存覆盖配置</ElButton>
          </div>
        </div>
      </section>
    </template>

    <!-- ═══ DRAWER: TASK DETAIL + PROGRESS + TIMELINE ═══ -->
    <ElDrawer v-model="taskDrawerOpen" size="min(860px, 94vw)" destroy-on-close>
      <template #header>
        <div v-if="selectedTask" style="display: flex; align-items: center; justify-content: space-between; width: 100%; padding-right: 16px; gap: 12px; flex-wrap: wrap;">
          <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap;">
            <span style="font-size: 17px; font-weight: 600; color: var(--ink);">任务详情</span>
            <ElTooltip :content="selectedTask.task_number" placement="bottom">
              <span class="task-id-code">{{ shortTaskNumber(selectedTask.task_number) }}</span>
            </ElTooltip>
            <button type="button" class="copy-icon-btn" title="复制完整任务编号" @click="copyTaskNo(selectedTask.task_number)">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>
            </button>
            <span class="status-pill" :data-status="selectedTask.status">{{ taskStatuses[selectedTask.status] }}</span>
            <span v-if="selectedTask.overdue" class="overdue-badge">已超期</span>
          </div>
          <ElButton
            v-if="insurer && !terminal.includes(selectedTask.status)"
            type="danger"
            plain
            size="small"
            @click="cancelReason = ''; cancelDialogOpen = true"
          >
            取消任务
          </ElButton>
        </div>
        <span v-else style="font-size: 16px; font-weight: 600;">加载任务详情…</span>
      </template>

      <div v-if="detailBusy && !selectedTask" class="muted" style="padding: 40px 0; text-align: center;">正在读取任务详情…</div>

      <template v-else-if="selectedTask">
        <!-- 5-Step Business Lifecycle Stepper -->
        <div style="margin-bottom: 20px; padding: 14px 16px; border-radius: 10px; background: var(--surface-tint); border: 1px solid var(--border);">
          <ElSteps
            :active="step.reached"
            align-center
            finish-status="success"
            :class="{ 'task-steps--ended': step.final === 'ended', 'task-steps--cancelled': step.final === 'cancelled' }"
          >
            <ElStep v-for="(title, index) in stepTitles" :key="title" :title="title" :status="stepStatus(index)" />
          </ElSteps>
        </div>

        <!-- Core Task Metadata -->
        <div class="info-grid">
          <div v-if="selectedTask.case_number">
            <div class="info-item__label">所属保险案件</div>
            <div class="info-item__value mono">{{ selectedTask.case_number }}</div>
          </div>
          <div>
            <div class="info-item__label">调查类型</div>
            <div class="info-item__value">{{ taskTypes[selectedTask.task_type] }}</div>
          </div>
          <div v-if="selectedTask.hospital_id">
            <div class="info-item__label">调查医院</div>
            <div class="info-item__value">{{ hospitalName(selectedTask.hospital_id) }}</div>
          </div>
          <div>
            <div class="info-item__label">要求截止时间（北京时间）</div>
            <div class="info-item__value tabular" :class="selectedTask.overdue ? 'text-danger' : ''">{{ formatDateTime(selectedTask.due_at) }}</div>
          </div>
          <div v-if="insurer && selectedTask.investigator_org_id">
            <div class="info-item__label">受托调查公司</div>
            <div class="info-item__value">{{ partnerName(selectedTask.investigator_org_id) }}</div>
          </div>
          <div v-if="supervisor && selectedTask.assignee_id">
            <div class="info-item__label">当前执行调查员</div>
            <div class="info-item__value mono">{{ memberLogin(selectedTask.assignee_id) }}</div>
          </div>
          <div v-if="selectedTask.department">
            <div class="info-item__label">科室 / 病区</div>
            <div class="info-item__value">{{ selectedTask.department }}</div>
          </div>
          <div v-if="selectedTask.injured_contact">
            <div class="info-item__label">伤员姓名</div>
            <div class="info-item__value">{{ selectedTask.injured_contact.name }}</div>
          </div>
          <div v-if="selectedTask.contact || selectedTask.injured_contact?.phone">
            <div class="info-item__label">联系途径</div>
            <div class="info-item__value">{{ selectedTask.contact || selectedTask.injured_contact?.phone }}</div>
          </div>
          <div v-if="selectedTask.instructions" class="info-item--full">
            <div class="info-item__label">保险委托调查要求</div>
            <div class="info-item__value">{{ selectedTask.instructions }}</div>
          </div>
          <div v-if="selectedTask.notes" class="info-item--full">
            <div class="info-item__label">保险内部备注（调查侧不可见）</div>
            <div class="info-item__value">{{ selectedTask.notes }}</div>
          </div>
          <div v-if="selectedTask.reason" class="info-item--full">
            <div class="info-item__label">取消原因</div>
            <div class="info-item__value text-danger">{{ selectedTask.reason }}</div>
          </div>
        </div>

        <!-- Draft Primary Actions (Insurer) -->
        <div v-if="insurer && selectedTask.status === 'draft'" class="surface-card" style="margin-top: 16px; display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;">
          <div>
            <strong style="font-size: 14px;">草稿待发布</strong>
            <p class="muted" style="font-size: 12px; margin-top: 2px;">发布后受托调查公司即可看到任务，并按当前委托价与服务价计费。</p>
          </div>
          <div style="display: flex; gap: 10px;">
            <ElButton @click="editCurrentDraft">编辑草稿</ElButton>
            <ElButton type="primary" :loading="busy" @click="publishCurrentTask">立即发布任务</ElButton>
          </div>
        </div>

        <!-- Dispatch / Reassign Card (Supervisor) -->
        <div
          v-if="supervisor && ['pending_dispatch', 'in_progress', 'rework'].includes(selectedTask.status) && (!selfDispatch || selectedTask.assignee_id !== actor.id)"
          class="surface-card"
          style="margin-top: 16px;"
        >
          <div class="card-head" style="margin-bottom: 12px;">
            <div>
              <h3>{{ selectedTask.status === 'pending_dispatch' ? '指派外勤调查员' : '转派执行调查员' }}</h3>
              <span class="card-head__meta">派单前伤员信息对调查员不可见；转派后原调查员立即失去访问权限</span>
            </div>
          </div>
          <div style="display: flex; gap: 10px; flex-wrap: wrap; align-items: center;">
            <ElSelect v-if="!selfDispatch" v-model="chosenInvestigator" placeholder="选择执行调查员（优先展示覆盖该医院人员）" style="flex: 1; min-width: 260px;">
              <ElOption
                v-for="item in roster"
                :key="item.id"
                :label="`${item.login}${item.covers_hospital ? ' · 覆盖该医院' : ''}${item.id === selectedTask.assignee_id ? '（当前执行人）' : ''}${isRated(item) ? '' : '（未配置报酬）'}`"
                :value="item.id"
                :disabled="!isRated(item)"
              >
                <div style="display: flex; justify-content: space-between; align-items: center; gap: 12px;">
                  <span class="mono">{{ item.login }}</span>
                  <div style="display: flex; gap: 6px;">
                    <ElTag v-if="!isRated(item)" type="danger" size="small" effect="light">未配置该类型报酬</ElTag>
                    <ElTag v-if="item.covers_hospital" type="success" size="small" effect="light">覆盖该医院</ElTag>
                    <ElTag v-if="item.id === selectedTask.assignee_id" type="info" size="small">当前执行</ElTag>
                  </div>
                </div>
              </ElOption>
            </ElSelect>
            <ElButton type="primary" :loading="busy" :disabled="selfDispatch && !isRated(roster[0])" @click="dispatchCurrentTask">{{ dispatchLabel }}</ElButton>
          </div>
          <p v-if="hasUnratedMember" class="field-hint">
            标注「未配置该类型报酬」的调查员暂不能接本类任务，请先在左侧「调查员报酬」中为其配置后再派单。
          </p>
        </div>

        <!-- Investigator Report Submission (when assigned to current user) -->
        <ReportWorkflow
          v-if="investigator && selectedTask.assignee_id === actor.id"
          :key="selectedTask.id"
          :task="selectedTask"
          @changed="openTaskDrawer(selectedTask.id, true)"
          @submitted="ElMessage.success('调查报告已提交，等待保险公司审核')"
        />

        <!-- Report Versions & Split-Pane Watermark Review Studio -->
        <TaskReports
          v-if="(insurer || selectedTask.can_read_report) && ['pending_review', 'rework', 'completed', 'ended', 'cancelled'].includes(selectedTask.status)"
          :key="selectedTask.id + '-' + selectedTask.status"
          :task="selectedTask"
          :can-review="insurer"
          :review="!!props.review && props.taskId === selectedTask.id"
          @studio="open => emit('navigate', selectedTask!.id, open)"
          @changed="openTaskDrawer(selectedTask.id, true)"
        />

        <!-- Platform Admin Controls -->
        <RewardAdjustment
          v-if="platform && ['in_progress', 'rework', 'pending_review'].includes(selectedTask.status)"
          :key="'reward-' + selectedTask.id"
          :task-id="selectedTask.id"
        />
        <DownloadGrants
          v-if="platform && selectedTask.status !== 'draft'"
          :key="'download-' + selectedTask.id"
          :task-id="selectedTask.id"
          kind="download"
        />
        <DownloadGrants
          v-if="platform && selectedTask.status !== 'draft'"
          :key="'preview-' + selectedTask.id"
          :task-id="selectedTask.id"
          kind="preview"
        />

        <!-- Full Process Audit Timeline -->
        <section v-if="selectedTask.history?.length" class="surface-card" style="margin-top: 16px;">
          <div class="card-head" style="margin-bottom: 14px;">
            <h3>任务流转记录</h3>
            <span class="card-head__meta">状态变更全程留痕</span>
          </div>
          <ElTimeline>
            <ElTimelineItem
              v-for="(item, idx) in selectedTask.history"
              :key="idx"
              :timestamp="formatDateTime(item.created_at)"
              :type="item.status === 'completed' ? 'success' : item.status === 'rework' || item.status === 'cancelled' ? 'danger' : 'primary'"
              placement="top"
            >
              <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap;">
                <strong style="font-size: 13px;">{{ historyActionLabels[item.action] ?? item.action }}</strong>
                <span class="status-pill" :data-status="item.status">{{ taskStatuses[item.status] }}</span>
              </div>
            </ElTimelineItem>
          </ElTimeline>
        </section>
      </template>
    </ElDrawer>

    <!-- ═══ DRAWER: CASE DETAIL + INJURED MANAGEMENT ═══ -->
    <ElDrawer v-model="caseDrawerOpen" size="min(720px, 94vw)" destroy-on-close>
      <template #header>
        <div v-if="selectedCase" style="display: flex; align-items: center; gap: 10px;">
          <span style="font-size: 17px; font-weight: 600;">案件详情</span>
          <span class="task-id-code">{{ selectedCase.case_number }}</span>
        </div>
      </template>

      <template v-if="selectedCase">
        <div class="info-grid" style="margin-bottom: 18px;">
          <div>
            <div class="info-item__label">保险案件编号</div>
            <div class="info-item__value mono">{{ selectedCase.case_number }}</div>
          </div>
          <div>
            <div class="info-item__label">事故日期</div>
            <div class="info-item__value tabular">{{ selectedCase.accident_date || '未填写' }}</div>
          </div>
        </div>

        <div class="surface-card">
          <div class="card-head">
            <div>
              <h3>关联伤员列表（{{ injuries.length }} 人）</h3>
              <span class="card-head__meta">伤员信息加密存储，页面带账号水印</span>
            </div>
            <ElButton type="primary" size="small" @click="openInjuryModal()">+ 新增伤员</ElButton>
          </div>

          <ElEmpty v-if="!injuries.length && !detailBusy" description="该案件尚未录入伤员信息，请先添加伤员再发起调查任务。">
            <ElButton type="primary" @click="openInjuryModal()">立即录入伤员</ElButton>
          </ElEmpty>

          <div v-else style="display: grid; gap: 12px;">
            <div v-for="(item, idx) in injuries" :key="item.id" class="case-injury">
              <div class="file-row" style="padding: 14px 16px;">
                <div>
                  <div style="display: flex; align-items: center; gap: 8px;">
                    <strong style="font-size: 14px; color: var(--ink);">
                      {{ item.name }}（伤员 #{{ idx + 1 }}）
                    </strong>
                    <ElTag size="small" effect="light">{{ hospitalName(item.hospital_id) }}</ElTag>
                  </div>
                  <div class="muted" style="font-size: 12px; margin-top: 4px;">点击右侧可直接为该伤员发起首次、跟进或出院医疗调查任务</div>
                </div>
                <div style="display: flex; gap: 8px; flex: none;">
                  <ElButton size="small" @click="openInjuryModal(item)">查看 / 编辑</ElButton>
                  <ElButton type="primary" size="small" @click="openNewTaskModal(item)">发起调查任务</ElButton>
                </div>
              </div>
              <div v-if="tasksOf(item.id).length" class="case-task-list">
                <button v-for="task in tasksOf(item.id)" :key="task.id" type="button" class="case-task-row" @click="openTaskFromCase(task)">
                  <span class="status-pill" :data-status="task.status">{{ taskStatuses[task.status] }}</span>
                  <span>{{ taskTypes[task.task_type] }}</span>
                  <span class="muted tabular">截止 {{ formatDateTime(task.due_at) }}</span>
                  <span v-if="task.overdue" class="overdue-badge">已超期</span>
                  <span class="case-task-row__id mono">{{ shortTaskNumber(task.task_number) }}</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </template>
    </ElDrawer>

    <!-- ═══ DIALOG: CREATE / EDIT CASE ═══ -->
    <ElDialog v-model="caseDialogOpen" :title="caseForm.id ? '编辑案件信息' : '新建理赔案件'" width="460px" destroy-on-close>
      <ElForm label-position="top" @submit.prevent="saveCase">
        <ElFormItem label="保险公司内部案件编号（机构内唯一）" required>
          <ElInput v-model="caseForm.case_number" maxlength="80" placeholder="例如：CLM-20261202-008" />
        </ElFormItem>
        <ElFormItem label="交通事故日期（选填）">
          <LazyDatePicker v-model="caseForm.accident_date" type="date" value-format="YYYY-MM-DD" placeholder="选择日期" style="width: 100%;" />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="caseDialogOpen = false">取消</ElButton>
        <ElButton type="primary" :loading="busy" @click="saveCase">{{ caseForm.id ? '保存修改' : '创建案件并录伤员' }}</ElButton>
      </template>
    </ElDialog>

    <!-- ═══ DIALOG: CREATE / EDIT INJURED ═══ -->
    <ElDialog v-model="injuryDialogOpen" :title="injuryForm.id ? '查看与编辑伤员信息' : '录入伤员信息'" width="500px" destroy-on-close>
      <ElForm label-position="top" @submit.prevent="saveInjury">
        <ElFormItem label="伤员姓名" required>
          <ElInput v-model="injuryForm.name" maxlength="120" placeholder="请输入伤员姓名（演练请用虚构姓名）" />
        </ElFormItem>
        <ElFormItem label="就诊医院" required>
          <ElSelect v-model="injuryForm.hospital_id" placeholder="选择合作目录医院" filterable style="width: 100%;">
            <ElOption v-for="h in availableHospitals" :key="h.id" :label="h.name" :value="h.id" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="联系电话（按需选填）">
          <ElInput v-model="injuryForm.phone" maxlength="40" placeholder="选填" />
        </ElFormItem>
        <ElFormItem label="伤情及医院备注（选填）">
          <ElInput v-model="injuryForm.notes" type="textarea" :rows="2" maxlength="1000" placeholder="选填：如初步受伤部位、门诊/住院情况" />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="injuryDialogOpen = false">取消</ElButton>
        <ElButton type="primary" :loading="busy" @click="saveInjury">{{ injuryForm.id ? '保存伤员' : '保存并继续' }}</ElButton>
      </template>
    </ElDialog>

    <!-- ═══ DIALOG: CREATE / EDIT TASK (With 1-Click Publish + Quick SLA) ═══ -->
    <ElDialog
      v-model="taskDialogOpen"
      :title="editingTaskId ? '编辑任务草稿' : '发起伤情调查任务'"
      width="620px"
      destroy-on-close
      :before-close="closeTaskDialog"
    >
      <ElForm ref="taskFormRef" :model="draftForm" :rules="taskRules" label-position="top">
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 0 16px;">
          <ElFormItem label="目标伤员" prop="injured_id" required>
            <ElSelect v-model="draftForm.injured_id" :disabled="Boolean(editingTaskId)" style="width: 100%;" @change="onInjuryChange">
              <ElOption
                v-for="(item, idx) in injuries"
                :key="item.id"
                :label="`${item.name} · ${hospitalName(item.hospital_id)}`"
                :value="item.id"
              />
            </ElSelect>
          </ElFormItem>
          <ElFormItem label="调查类型" required>
            <ElSelect v-model="draftForm.task_type" style="width: 100%;">
              <ElOption v-for="(label, key) in taskTypes" :key="key" :label="label" :value="key" />
            </ElSelect>
          </ElFormItem>
          <ElFormItem label="调查医院" prop="hospital_id" required>
            <ElSelect v-model="draftForm.hospital_id" filterable style="width: 100%;">
              <ElOption v-for="h in availableHospitals" :key="h.id" :label="h.name" :value="h.id" />
            </ElSelect>
          </ElFormItem>
          <ElFormItem label="受托调查公司（仅有效合作机构）" prop="investigator_org_id" required>
            <ElSelect v-model="draftForm.investigator_org_id" style="width: 100%;">
              <ElOption v-for="p in partners" :key="p.id" :label="p.name" :value="p.id" />
            </ElSelect>
          </ElFormItem>
        </div>

        <ElFormItem label="要求截止时间（SLA）" prop="due_at" required>
          <div style="width: 100%; display: grid; gap: 8px;">
            <div class="chip-row">
              <button type="button" class="quick-chip" :class="{ 'quick-chip--active': slaHours === 24 && draftForm.due_at === slaStamp }" @click="setSlaHours(24)">24 小时加急</button>
              <button type="button" class="quick-chip" :class="{ 'quick-chip--active': slaHours === 48 && draftForm.due_at === slaStamp }" @click="setSlaHours(48)">48 小时标准</button>
              <button type="button" class="quick-chip" :class="{ 'quick-chip--active': slaHours === 72 && draftForm.due_at === slaStamp }" @click="setSlaHours(72)">72 小时常规</button>
              <button type="button" class="quick-chip" :class="{ 'quick-chip--active': slaHours === 168 && draftForm.due_at === slaStamp }" @click="setSlaHours(168)">7 天内</button>
            </div>
            <LazyDatePicker
              v-model="draftForm.due_at"
              type="datetime"
              value-format="YYYY-MM-DDTHH:mm"
              format="YYYY-MM-DD HH:mm"
              placeholder="选择日期与时间"
              :disabled-date="notBeforeToday"
              style="width: 100%;"
            />
          </div>
        </ElFormItem>

        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 0 16px;">
          <ElFormItem label="科室 / 病区（选填）">
            <ElInput v-model="draftForm.department" maxlength="100" placeholder="例如：骨科二病区 15 床" />
          </ElFormItem>
          <ElFormItem label="可用联系途径（选填）">
            <ElInput v-model="draftForm.contact" maxlength="200" placeholder="如家属或院方对接方式" />
          </ElFormItem>
        </div>

        <ElFormItem label="具体调查要求" prop="instructions" required>
          <div style="width: 100%; display: grid; gap: 8px;">
            <div class="chip-row preset-row">
              <button
                v-for="preset in instructionPresets"
                :key="preset.label"
                type="button"
                class="quick-chip"
                @click="applyInstructionPreset(preset.text)"
              >
                {{ preset.label }}
              </button>
            </div>
            <ElInput
              v-model="draftForm.instructions"
              type="textarea"
              :rows="3"
              maxlength="2000"
              placeholder="请明确需核查的医疗资料清单（如入院记录、影像报告、手术记录、费用清单等），或点上方快捷模板"
            />
            <p class="field-hint">调查公司的派单主管能看到这项要求，请勿填写伤员姓名、证件号等身份信息。</p>
          </div>
        </ElFormItem>

        <ElFormItem label="保险公司内部备注（选填，调查侧不可见）">
          <ElInput v-model="draftForm.notes" type="textarea" :rows="2" maxlength="1000" placeholder="仅本保险公司业务人员可见" />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="closeTaskDialog">取消</ElButton>
        <ElButton :loading="busy" @click="submitTaskForm(false)">仅保存草稿</ElButton>
        <ElButton type="primary" :loading="busy" @click="submitTaskForm(true)">保存并立即发布</ElButton>
      </template>
    </ElDialog>

    <!-- ═══ DIALOG: CANCEL TASK CONFIRMATION ═══ -->
    <ElDialog v-model="cancelDialogOpen" title="确认取消调查任务" width="460px" destroy-on-close>
      <div class="alert-box alert-box--warning" style="margin-bottom: 14px;">
        <span>取消后任务立即变为「已取消」，调查侧将无法继续访问，且不产生正常费用（取消后不能恢复）。</span>
      </div>
      <ElForm label-position="top" @submit.prevent="confirmCancelTask">
        <ElFormItem label="取消原因（必填）" required>
          <ElInput v-model="cancelReason" type="textarea" :rows="3" maxlength="500" placeholder="请说明取消委托的具体原因…" />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="cancelDialogOpen = false">暂不取消</ElButton>
        <ElButton type="danger" :loading="busy" @click="confirmCancelTask">确认取消任务</ElButton>
      </template>
    </ElDialog>

    <!-- ═══ DIALOG: ADD / EDIT HOSPITAL ═══ -->
    <ElDialog v-model="hospitalDialogOpen" :title="hospitalForm.id ? '编辑医院目录' : '新增合作医院'" width="440px" destroy-on-close>
      <ElForm label-position="top" @submit.prevent="saveHospital">
        <ElFormItem label="医院名称" required>
          <ElInput v-model="hospitalForm.name" maxlength="120" placeholder="请输入医院全称" />
        </ElFormItem>
        <ElFormItem label="启用状态">
          <ElSwitch v-model="hospitalForm.active" active-text="启用" inactive-text="停用" />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="hospitalDialogOpen = false">取消</ElButton>
        <ElButton type="primary" :loading="busy" @click="saveHospital">保存</ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<style scoped>
.field-hint { font-size: 12px; color: var(--ink-muted); margin-top: 8px; }
/* 案件号与伤员全名上下两行：姓名直接可辨，又不多占一列的宽度。 */
.case-cell { display: flex; flex-direction: column; gap: 2px; line-height: 18px; }
.case-cell > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.case-injury { display: grid; gap: 8px; }
.case-task-list { display: grid; gap: 6px; margin-left: 12px; }
.case-task-row {
  display: flex; align-items: center; gap: 10px; width: 100%; text-align: left; cursor: pointer;
  padding: 8px 12px; border-radius: 8px; border: 1px dashed var(--border-strong); background: var(--surface);
  font-size: 13px; color: var(--ink);
}
.case-task-row:hover { border-color: var(--primary); background: var(--primary-soft); }
.case-task-row__id { margin-left: auto; color: var(--ink-muted); font-size: 12px; }
</style>
