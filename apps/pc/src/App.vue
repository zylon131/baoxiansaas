<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  ElButton, ElCheckbox, ElCheckboxGroup, ElConfigProvider, ElDialog, ElEmpty,
  ElForm, ElFormItem, ElInput, ElMessage, ElMessageBox, ElOption, ElPagination, ElSelect,
  ElTable, ElTableColumn, ElTag, ElTooltip,
} from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import Login from '../../shared/Login.vue'
import ScreenWatermark from '../../shared/ScreenWatermark.vue'
import WorkWorkspace from './WorkWorkspace.vue'
import { api, apiPage, ApiError, download, kindLabels, message, roleLabels, SESSION_EXPIRED, type Actor, type Kind, type Role } from '../../shared/api'
import { beijingDate } from '../../shared/fees'
import { copyText, formatDateTime, shortTaskNumber } from '../../shared/work'
import { formatHash, pageLabels, parseHash, type Page, type WorkArea } from './routing'

// 费用页与价格页带日期、表格等重组件，进入时再加载，缩小首屏包体。
const FeeWorkspace = defineAsyncComponent(() => import('./FeeWorkspace.vue'))
const PriceWorkspace = defineAsyncComponent(() => import('./PriceWorkspace.vue'))

type Org = { id: string, name: string, kind: Kind, active: boolean }
type User = Actor & { active: boolean }
type Partnership = { id: string, insurer_id: string, investigator_id: string, active: boolean }
type Audit = {
  id: string, actor_id: string, actor_login: string | null, organization_id: string, organization_name: string | null,
  resource_id: string, resource_label: string | null, action: string, result: string, request_id: string,
  details: Record<string, unknown>, occurred_at: string, source_ip: string | null, user_agent: string | null,
}
type AuditActor = { id: string, login: string, organization: string }

const allowedRoles: Record<Kind, Role[]> = {
  platform: ['finance', 'security_auditor'],
  insurer: ['insurer_staff', 'finance'],
  investigator: ['supervisor', 'investigator', 'finance'],
}

const actor = ref<Actor>()
const starting = ref(true)
const busy = ref(false)
const error = ref('')
const PAGE_SIZE = 100
// 地址栏里记录的任务与审核台状态：任务抽屉、审核台打开时写入，返回键依次关闭。
const routeTask = ref('')
const routeReview = ref(false)
const page = ref<Page>('work')
// 当前页面与工作台区域同步到地址栏 hash，刷新和前进后退都能回到原位置。
const workArea = ref<WorkArea>('tasks')
const pendingWorkCount = ref(0)
// 标签页标题带待办数：切到别的标签页也能看到有没有事要做。
const baseTitle = document.title
watch(pendingWorkCount, count => { document.title = count > 0 ? `（${count}）${baseTitle}` : baseTitle }, { immediate: true })
const reauthOpen = ref(false)
// 重新登录后递增，让自带数据加载的工作台、费用页、价格页重新挂载并取数。
const sessionEpoch = ref(0)

const organizations = ref<Org[]>([])
const users = ref<User[]>([])
const partnerships = ref<Partnership[]>([])
const events = ref<Audit[]>([])
const auditResultFilter = ref<'all' | 'success' | 'denied'>('all')
const auditActionFilter = ref('')
const auditActorFilter = ref('')
const auditActions = ref<{ action: string, label: string }[]>([])
const auditActors = ref<AuditActor[]>([])
const auditPage = ref(1)
const auditTotal = ref(0)
const auditDetail = ref<Audit>()
const auditDetailOpen = ref(false)

const formDialogOpen = ref(false)
const target = ref<User>()
const targetOrg = ref<Org>()
const organization = ref('')
const orgKind = ref<Exclude<Kind, 'platform'>>('insurer')
const orgName = ref('')
const login = ref('')
const password = ref('')
const insurer = ref('')
const investigator = ref('')
const roles = ref<Role[]>([])

const isAdmin = computed(() => actor.value?.roles.includes('platform_admin') ?? false)
const canManageUsers = computed(() => isAdmin.value || (actor.value?.roles.includes('supervisor') ?? false))
const actorOrgName = computed(() =>
  organizations.value.find(o => o.id === actor.value?.organization_id)?.name
  ?? (actor.value ? kindLabels[actor.value.organization_kind] : ''),
)

type NavGroup = { title: string, items: Page[] }
const navGroups = computed<NavGroup[]>(() => {
  const userRoles = actor.value?.roles ?? []
  const workItems: Page[] = []
  const financeItems: Page[] = []
  const governanceItems: Page[] = []

  if (isAdmin.value || userRoles.includes('insurer_staff') || userRoles.includes('supervisor')) {
    workItems.push('work')
  }
  if (isAdmin.value || userRoles.includes('insurer_staff') || userRoles.includes('supervisor') || userRoles.includes('finance')) {
    financeItems.push('fees')
  }
  if (isAdmin.value || userRoles.includes('supervisor')) {
    financeItems.push('prices')
  }
  if (isAdmin.value) governanceItems.push('organizations', 'partnerships')
  if (canManageUsers.value) governanceItems.push('users')
  if (userRoles.includes('security_auditor')) governanceItems.push('audit')

  return [
    { title: '核心作业', items: workItems },
    { title: '财务与定价', items: financeItems },
    { title: '组织与合规治理', items: governanceItems },
  ].filter(g => g.items.length > 0)
})
const allowedPages = computed(() => new Set(navGroups.value.flatMap(group => group.items)))
// 调查公司主管只能维护本公司调查员的报酬，菜单名与之对应。
const navLabel = (tab: Page) => tab === 'prices' && !isAdmin.value ? '调查员报酬' : pageLabels[tab]

const auditLabels = computed<Record<string, string>>(() =>
  Object.fromEntries(auditActions.value.map(item => [item.action, item.label])))
const auditLabel = (action: string) => auditLabels.value[action] ?? action

const newLabel = computed(() => {
  if (page.value === 'organizations' && isAdmin.value) return '+ 新建机构'
  if (page.value === 'users' && canManageUsers.value) return '+ 新建账号'
  if (page.value === 'partnerships' && isAdmin.value) return '+ 建立合作关系'
  return ''
})

const roleOptions = computed(() => {
  if (!isAdmin.value) return ['investigator'] as Role[]
  const kind = target.value?.organization_kind ?? organizations.value.find(item => item.id === organization.value)?.kind
  return kind ? allowedRoles[kind] : []
})

function orgLabel(id: string) {
  return organizations.value.find(item => item.id === id)?.name ?? '其他机构'
}

async function loadPage() {
  organizations.value = await api<Org[]>('/api/identity/organizations')
  if (['work', 'prices', 'fees'].includes(page.value)) return
  if (page.value === 'users') users.value = await api<User[]>('/api/identity/users')
  if (page.value === 'partnerships') partnerships.value = await api<Partnership[]>('/api/identity/partnerships')
  if (page.value === 'audit') {
    if (!auditActions.value.length) {
      const facets = await api<{ actions: { action: string, label: string }[], actors: AuditActor[] }>(
        '/api/identity/audit/facets')
      auditActions.value = facets.actions
      auditActors.value = facets.actors
    }
    const result = await apiPage<Audit>('/api/identity/audit?' + auditQuery())
    events.value = result.items
    auditTotal.value = result.total
  }
}

function auditQuery() {
  const query = new URLSearchParams()
  if (auditResultFilter.value !== 'all') query.set('result', auditResultFilter.value)
  if (auditActionFilter.value) query.set('action', auditActionFilter.value)
  if (auditActorFilter.value) query.set('actor_id', auditActorFilter.value)
  if (auditPage.value > 1) query.set('offset', String((auditPage.value - 1) * PAGE_SIZE))
  return query
}

function handleError(err: unknown) {
  if (err instanceof ApiError && err.status === 401) return
  error.value = message(err)
  ElMessage.error(error.value)
}

// 任何接口返回 401 都弹出重新登录（包括工作台内部的列表请求）；未登录时的 401 属于账号密码错误，不弹。
function onSessionExpired() {
  if (actor.value) reauthOpen.value = true
}

function hashFor(next: Page, area: WorkArea = workArea.value, taskId = '', review = false) {
  return formatHash(next, area, taskId, review)
}

// 任务抽屉与审核台打开时压入历史，返回键即可关闭；关闭时只替换当前地址，避免返回键把抽屉重新打开。
function onTaskNavigate(id: string | undefined, review: boolean) {
  // 切换功能页时工作台正在卸载，抽屉随之关闭，这时不能把新页面的地址改写回工作台。
  if (page.value !== 'work') return
  const previous = { id: routeTask.value, review: routeReview.value }
  routeTask.value = id ?? ''
  routeReview.value = review && !!id
  const opening = (routeTask.value && routeTask.value !== previous.id) || (routeReview.value && !previous.review)
  window.history[opening ? 'pushState' : 'replaceState'](
    null, '', formatHash('work', workArea.value, routeTask.value, routeReview.value))
}

async function reloadPage() {
  busy.value = true
  error.value = ''
  try {
    await loadPage()
  } catch (err) {
    handleError(err)
  } finally {
    busy.value = false
  }
}

function show(next: Page) {
  page.value = next
  formDialogOpen.value = false
  void reloadPage()
}

function pick(next: Page) {
  routeTask.value = ''
  routeReview.value = false
  if (next !== page.value) window.history.pushState(null, '', hashFor(next))
  show(next)
}

function onWorkAreaChange(area: WorkArea) {
  workArea.value = area
  routeTask.value = ''
  routeReview.value = false
  window.history.pushState(null, '', hashFor('work', area))
}

function applyRoute(target: ReturnType<typeof parseHash>) {
  routeTask.value = target.page === 'work' ? target.taskId : ''
  routeReview.value = target.page === 'work' && target.review
}

function onHistory() {
  const target = parseHash(window.location.hash)
  if (!target.page) return
  if (!allowedPages.value.has(target.page)) {
    window.history.replaceState(null, '', hashFor(page.value))
    return
  }
  applyRoute(target)
  const area: WorkArea = target.page === 'work' && target.area ? target.area : 'tasks'
  if (target.page !== page.value || area !== workArea.value) {
    workArea.value = area
    show(target.page)
  }
}

function selectAuditResult(filter: typeof auditResultFilter.value) {
  auditResultFilter.value = filter
  auditPage.value = 1
  void reloadPage()
}

function selectAuditFilters() {
  auditPage.value = 1
  void reloadPage()
}

async function exportAudit() {
  busy.value = true
  try {
    await download('/api/identity/audit/export?' + auditQuery().toString(), `安全审计-${beijingDate()}.csv`)
    ElMessage.success('审计记录已导出，本次导出已记入审计。')
  } catch (err) {
    handleError(err)
  } finally {
    busy.value = false
  }
}

function openAuditDetail(row: Audit) {
  auditDetail.value = row
  auditDetailOpen.value = true
}

function reauthenticated(session: Actor) {
  if (session.id !== actor.value?.id) {
    // 换了账号登录：角色可能不同，整页刷新到默认页。
    window.location.reload()
    return
  }
  actor.value = session
  reauthOpen.value = false
  ElMessage.success('已重新登录，可以继续操作')
  sessionEpoch.value++
  void reloadPage()
}

async function signedIn(session: Actor) {
  actor.value = session
  pendingWorkCount.value = 0
  const r = session.roles
  const defaultPage: Page =
    r.includes('insurer_staff') || r.includes('supervisor') || r.includes('platform_admin')
      ? 'work'
      : r.includes('finance')
        ? 'fees'
        : r.includes('security_auditor')
          ? 'audit'
          : 'users'
  const saved = parseHash(window.location.hash)
  const next = saved.page && allowedPages.value.has(saved.page) ? saved.page : defaultPage
  const area: WorkArea = next === 'work' && saved.area ? saved.area : 'tasks'
  workArea.value = area
  applyRoute(next === 'work' ? saved : { page: next, area: '', taskId: '', review: false })
  window.history.replaceState(null, '', hashFor(next, area, routeTask.value, routeReview.value))
  show(next)
}

async function start() {
  starting.value = true
  error.value = ''
  try {
    await signedIn(await api<Actor>('/api/auth/me'))
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      actor.value = undefined
    } else {
      error.value = message(err)
    }
  } finally {
    starting.value = false
  }
}

async function signOut() {
  busy.value = true
  try {
    await api('/api/auth/logout', 'POST')
    actor.value = undefined
    formDialogOpen.value = false
    error.value = ''
    ElMessage.success('已安全退出登录')
  } catch (err) {
    handleError(err)
  } finally {
    busy.value = false
  }
}

function openForm(user?: User, org?: Org) {
  target.value = user
  targetOrg.value = org
  organization.value = user?.organization_id ?? (isAdmin.value ? '' : actor.value?.organization_id ?? '')
  orgName.value = org?.name ?? ''
  orgKind.value = org && org.kind !== 'platform' ? org.kind : 'insurer'
  login.value = ''
  password.value = ''
  insurer.value = ''
  investigator.value = ''
  roles.value = user ? [...user.roles] : isAdmin.value ? [] : ['investigator']
  formDialogOpen.value = true
}

async function save() {
  if (page.value === 'users' && !target.value) {
    // 按表单顺序逐项校验，提示指向具体字段。
    if (isAdmin.value && !organization.value) {
      ElMessage.warning('请选择所属机构')
      return
    }
    if (!login.value.trim()) {
      ElMessage.warning('请填写登录账号')
      return
    }
    if (password.value.length < 12) {
      ElMessage.warning('初始密码不能少于 12 位')
      return
    }
  }
  if (page.value === 'users' && roles.value.length === 0) {
    ElMessage.warning('请至少选择一个角色。')
    return
  }
  busy.value = true
  try {
    if (page.value === 'organizations') {
      if (targetOrg.value) {
        await api('/api/identity/organizations/' + targetOrg.value.id, 'PATCH', { name: orgName.value.trim() })
      } else {
        await api('/api/identity/organizations', 'POST', { name: orgName.value.trim(), kind: orgKind.value })
      }
    } else if (page.value === 'partnerships') {
      await api('/api/identity/partnerships', 'POST', { insurer_id: insurer.value, investigator_id: investigator.value })
    } else if (target.value) {
      await api('/api/identity/users/' + target.value.id + '/roles', 'PUT', { roles: roles.value })
    } else {
      await api('/api/identity/users', 'POST', {
        organization_id: organization.value, login: login.value.trim(), password: password.value, roles: roles.value,
      })
    }
    formDialogOpen.value = false
    await loadPage()
    ElMessage.success('已保存并记入审计日志')
  } catch (err) {
    handleError(err)
  } finally {
    password.value = ''
    busy.value = false
  }
}

async function toggle(id: string, active: boolean, label: string) {
  if (active) {
    try {
      await ElMessageBox.confirm(
        `确定要停用「${label}」吗？停用后关联会话将立即撤销，无法继续发起或处理业务。`,
        '确认停用操作',
        { confirmButtonText: '确认停用', cancelButtonText: '取消', type: 'warning' },
      )
    } catch {
      return
    }
  }
  busy.value = true
  try {
    await api('/api/identity/' + page.value + '/' + id, 'PATCH', { active: !active })
    await loadPage()
    ElMessage.success(active ? `已停用「${label}」` : `已启用「${label}」`)
  } catch (err) {
    handleError(err)
  } finally {
    busy.value = false
  }
}

function canChangeUser(user: User) {
  return user.id !== actor.value?.id && !user.roles.includes('platform_admin')
    && (isAdmin.value || (user.roles.length === 1 && user.roles[0] === 'investigator'))
}

async function copyRequestId(id: string) {
  if (await copyText(id)) ElMessage.success('已复制请求追踪编号')
}

onMounted(() => {
  window.addEventListener('popstate', onHistory)
  window.addEventListener('hashchange', onHistory)
  window.addEventListener(SESSION_EXPIRED, onSessionExpired)
  void start()
})
onBeforeUnmount(() => {
  window.removeEventListener('popstate', onHistory)
  window.removeEventListener('hashchange', onHistory)
  window.removeEventListener(SESSION_EXPIRED, onSessionExpired)
})
</script>

<template>
  <ElConfigProvider :locale="zhCn">
    <main v-if="starting" style="min-height: 100vh; display: grid; place-items: center; color: var(--ink-muted);">
      <div style="text-align: center;">
        <div style="font-weight: 600; color: var(--ink); margin-bottom: 4px;">保险伤情调查服务平台</div>
        <div style="font-size: 13px;">正在安全校验当前会话…</div>
      </div>
    </main>

    <main v-else-if="error && !actor" style="max-width: 480px; margin: 80px auto; padding: 24px;">
      <div class="surface-card" style="display: grid; gap: 16px;">
        <div class="alert-box alert-box--error" role="alert">{{ error }}</div>
        <div><ElButton type="primary" @click="start">重新连接</ElButton></div>
      </div>
    </main>

    <Login v-else-if="!actor" @signed-in="signedIn" />

    <div v-else class="desktop-shell">
      <!-- Top Navigation Bar with Institution Identity Badge -->
      <header class="desktop-topbar">
        <div class="topbar-left">
          <div class="brand-lockup">
            <div class="brand-mark" aria-hidden="true">
              <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
                <path d="m9 12 2 2 4-4"/>
              </svg>
            </div>
            <div>
              <div class="brand-title">保险伤情调查服务平台</div>
            </div>
          </div>
          <span class="topbar-divider" aria-hidden="true"></span>
          <span class="topbar-module">{{ navLabel(page) }}</span>
        </div>

        <div class="topbar-right">
          <div class="org-badge" :data-kind="actor.organization_kind" :title="`当前所属机构：${actorOrgName}`">
            <span class="org-badge__kind">{{ kindLabels[actor.organization_kind] }}</span>
            <span>{{ actorOrgName }}</span>
          </div>
          <div class="account-meta">
            <strong class="mono">{{ actor.login }}</strong>
            <span>{{ actor.roles.map(role => roleLabels[role]).join(' · ') }}</span>
          </div>
          <ElButton size="small" :disabled="busy" @click="signOut">退出</ElButton>
        </div>
      </header>

      <!-- Grouped Left Sidebar -->
      <aside class="desktop-sidebar">
        <div class="sidebar-inner">
          <nav v-for="group in navGroups" :key="group.title" :aria-label="group.title">
            <div class="nav-group__label">{{ group.title }}</div>
            <div class="nav-group__list">
              <button
                v-for="tab in group.items"
                :key="tab"
                type="button"
                class="sidebar-item"
                :disabled="busy"
                :aria-current="tab === page ? 'page' : undefined"
                @click="pick(tab)"
              >
                <span class="sidebar-item__main">
                  <!-- 彩色图标底：每项一个底色，选中项变实心蓝（样式见 style.css 的 .nav-tile） -->
                  <span v-if="tab === 'work'" class="nav-tile nav-tile--blue"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect width="8" height="4" x="8" y="2" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="M12 11h4"/><path d="M12 16h4"/><path d="M8 11h.01"/><path d="M8 16h.01"/></svg></span>
                  <span v-else-if="tab === 'fees'" class="nav-tile nav-tile--teal"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect width="20" height="14" x="2" y="5" rx="2"/><line x1="2" x2="22" y1="10" y2="10"/></svg></span>
                  <span v-else-if="tab === 'prices'" class="nav-tile nav-tile--amber"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg></span>
                  <span v-else-if="tab === 'organizations'" class="nav-tile nav-tile--violet"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M6 22V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18Z"/><path d="M6 12H4a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h2"/><path d="M18 9h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-2"/></svg></span>
                  <span v-else-if="tab === 'partnerships'" class="nav-tile nav-tile--green"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="m11 17 2 2a1 1 0 1 0 3-3"/><path d="m14 14 2.5 2.5a1 1 0 1 0 3-3l-3.88-3.88a3 3 0 0 0-4.24 0l-.88.88a1 1 0 1 1-3-3l2.81-2.81a5.79 5.79 0 0 1 7.06-.87l.47.28a2 2 0 0 0 1.42.25L21 4"/><path d="m21 3 1 11h-2"/><path d="M3 3 2 14l6.5 6.5a1 1 0 1 0 3-3"/><path d="M3 4h8"/></svg></span>
                  <span v-else-if="tab === 'users'" class="nav-tile nav-tile--teal"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg></span>
                  <span v-else class="nav-tile nav-tile--coral"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="M12 8v4"/><path d="M12 16h.01"/></svg></span>
                  <span>{{ navLabel(tab) }}</span>
                </span>
                <span v-if="tab === 'work' && pendingWorkCount > 0" class="sidebar-badge">{{ pendingWorkCount }}</span>
              </button>
            </div>
          </nav>

          <div class="sidebar-footer">
            <strong>数据安全隔离生效</strong>
            当前仅可访问「{{ actorOrgName }}」授权范围内的业务与费用数据。
          </div>
        </div>
      </aside>

      <!-- Main Workspace -->
      <main class="desktop-main">
        <WorkWorkspace
          v-if="page === 'work'"
          :key="sessionEpoch"
          :actor="actor"
          :area="workArea"
          :task-id="routeTask"
          :review="routeReview"
          @pending-count="pendingWorkCount = $event"
          @update:area="onWorkAreaChange"
          @navigate="onTaskNavigate"
        />
        <PriceWorkspace v-else-if="page === 'prices'" :key="sessionEpoch" :actor="actor" />
        <FeeWorkspace v-else-if="page === 'fees'" :key="sessionEpoch" :actor="actor" />

        <!-- Organizations / Users / Partnerships / Audit -->
        <div v-else>
          <div class="page-header">
            <div>
              <h2>{{ navLabel(page) }}</h2>
              <p v-if="page === 'organizations'">查看当前权限可见的机构信息；平台管理员可新建并启停合作机构。</p>
              <p v-else-if="page === 'users'">按角色与机构授权；停用账号后立即失效。</p>
              <p v-else-if="page === 'partnerships'">仅存在有效合作关系的保险公司与调查公司之间可互相委托调查任务。</p>
              <p v-else>敏感数据读取、授权变更、审核与导出均有记录，任何管理员都无法删除或修改。</p>
            </div>
            <ElButton v-if="newLabel" type="primary" :disabled="busy" @click="openForm()">{{ newLabel }}</ElButton>
          </div>

          <section class="surface-card">
            <div v-if="page === 'audit'" class="filter-bar">
              <div class="chip-row">
                <button type="button" class="quick-chip" :class="{ 'quick-chip--active': auditResultFilter === 'all' }" @click="selectAuditResult('all')">全部记录（{{ auditTotal }}）</button>
                <button type="button" class="quick-chip" :class="{ 'quick-chip--active': auditResultFilter === 'success' }" @click="selectAuditResult('success')">正常完成</button>
                <button type="button" class="quick-chip" :class="{ 'quick-chip--active': auditResultFilter === 'denied' }" @click="selectAuditResult('denied')">越权拒绝拦截</button>
              </div>
              <ElSelect v-model="auditActionFilter" placeholder="全部动作" clearable filterable style="width: 190px;" @change="selectAuditFilters">
                <ElOption v-for="item in auditActions" :key="item.action" :label="item.label" :value="item.action" />
              </ElSelect>
              <ElSelect v-model="auditActorFilter" placeholder="全部操作者" clearable filterable style="width: 210px;" @change="selectAuditFilters">
                <ElOption v-for="item in auditActors" :key="item.id" :label="`${item.login}（${item.organization}）`" :value="item.id" />
              </ElSelect>
              <div class="filter-bar__spacer" />
              <ElButton size="small" :loading="busy" :disabled="!auditTotal" @click="exportAudit">导出 CSV</ElButton>
              <ElButton size="small" :loading="busy" @click="reloadPage">刷新审计</ElButton>
            </div>

            <!-- Organizations Table -->
            <template v-if="page === 'organizations'">
              <ElTable v-if="organizations.length" :data="organizations" v-loading="busy" stripe>
                <ElTableColumn prop="name" label="机构名称" min-width="220">
                  <template #default="{ row }"><strong>{{ row.name }}</strong></template>
                </ElTableColumn>
                <ElTableColumn label="机构类型" width="140">
                  <template #default="{ row }">
                    <ElTag :type="row.kind === 'insurer' ? 'primary' : row.kind === 'investigator' ? 'success' : 'info'" size="small" effect="light">
                      {{ kindLabels[row.kind as Kind] }}
                    </ElTag>
                  </template>
                </ElTableColumn>
                <ElTableColumn label="状态" width="120">
                  <template #default="{ row }">
                    <span class="status-pill" :data-status="row.active ? 'completed' : 'cancelled'">{{ row.active ? '启用中' : '已停用' }}</span>
                  </template>
                </ElTableColumn>
                <ElTableColumn v-if="isAdmin" label="操作" width="160" align="right">
                  <template #default="{ row }">
                    <template v-if="row.kind !== 'platform'">
                      <ElButton type="primary" link @click="openForm(undefined, row as Org)">编辑名称</ElButton>
                      <ElButton
                        :type="row.active ? 'danger' : 'primary'"
                        link
                        @click="toggle(row.id, row.active, row.name)"
                      >
                        {{ row.active ? '停用' : '启用' }}
                      </ElButton>
                    </template>
                  </template>
                </ElTableColumn>
              </ElTable>
              <ElEmpty v-else description="当前没有可查看的机构记录" />
            </template>

            <!-- Users Table -->
            <template v-else-if="page === 'users'">
              <ElTable v-if="users.length" :data="users" v-loading="busy" stripe>
                <ElTableColumn prop="login" label="登录账号" min-width="160">
                  <template #default="{ row }"><strong class="mono">{{ row.login }}</strong></template>
                </ElTableColumn>
                <ElTableColumn label="所属机构" min-width="180">
                  <template #default="{ row }">{{ orgLabel(row.organization_id) }}</template>
                </ElTableColumn>
                <ElTableColumn label="角色权限" min-width="200">
                  <template #default="{ row }">
                    <div style="display: flex; gap: 6px; flex-wrap: wrap;">
                      <ElTag v-for="r in row.roles" :key="r" size="small" effect="plain">{{ roleLabels[r as Role] }}</ElTag>
                    </div>
                  </template>
                </ElTableColumn>
                <ElTableColumn label="状态" width="110">
                  <template #default="{ row }">
                    <span class="status-pill" :data-status="row.active ? 'completed' : 'cancelled'">{{ row.active ? '启用' : '停用' }}</span>
                  </template>
                </ElTableColumn>
                <ElTableColumn label="操作" width="170" align="right">
                  <template #default="{ row }">
                    <template v-if="canChangeUser(row as User)">
                      <ElButton v-if="isAdmin" type="primary" link @click="openForm(row as User)">编辑角色</ElButton>
                      <ElButton :type="row.active ? 'danger' : 'primary'" link @click="toggle(row.id, row.active, row.login)">
                        {{ row.active ? '停用' : '启用' }}
                      </ElButton>
                    </template>
                  </template>
                </ElTableColumn>
              </ElTable>
              <ElEmpty v-else description="暂无账号记录" />
            </template>

            <!-- Partnerships Table -->
            <template v-else-if="page === 'partnerships'">
              <ElTable v-if="partnerships.length" :data="partnerships" v-loading="busy" stripe>
                <ElTableColumn label="委托保险公司" min-width="200">
                  <template #default="{ row }"><strong>{{ orgLabel(row.insurer_id) }}</strong></template>
                </ElTableColumn>
                <ElTableColumn label="受托调查公司" min-width="200">
                  <template #default="{ row }"><strong>{{ orgLabel(row.investigator_id) }}</strong></template>
                </ElTableColumn>
                <ElTableColumn label="合作状态" width="120">
                  <template #default="{ row }">
                    <span class="status-pill" :data-status="row.active ? 'completed' : 'cancelled'">{{ row.active ? '有效合作' : '已停用' }}</span>
                  </template>
                </ElTableColumn>
                <ElTableColumn v-if="isAdmin" label="操作" width="120" align="right">
                  <template #default="{ row }">
                    <ElButton :type="row.active ? 'danger' : 'primary'" link @click="toggle(row.id, row.active, `${orgLabel(row.insurer_id)} ↔ ${orgLabel(row.investigator_id)}`)">
                      {{ row.active ? '停用' : '启用' }}
                    </ElButton>
                  </template>
                </ElTableColumn>
              </ElTable>
              <ElEmpty v-else description="暂无合作关系记录" />
            </template>

            <!-- Audit Log Table -->
            <template v-else>
              <!-- 点击任意一行查看完整详情 -->
              <ElTable v-if="events.length" :data="events" v-loading="busy" stripe class="audit-table" @row-click="openAuditDetail">
                <ElTableColumn label="发生时间（北京时间）" width="150">
                  <template #default="{ row }"><span class="tabular text-secondary">{{ formatDateTime(row.occurred_at) }}</span></template>
                </ElTableColumn>
                <ElTableColumn label="操作者" min-width="170">
                  <template #default="{ row }">
                    <strong>{{ row.actor_login || '已删除账号' }}</strong>
                    <div class="cell-sub">{{ row.organization_name || '—' }}</div>
                  </template>
                </ElTableColumn>
                <ElTableColumn label="审计动作" min-width="170">
                  <template #default="{ row }">
                    <strong>{{ auditLabel(row.action) }}</strong>
                    <div class="cell-sub mono">{{ row.action }}</div>
                  </template>
                </ElTableColumn>
                <ElTableColumn label="操作对象" min-width="160" show-overflow-tooltip>
                  <template #default="{ row }">{{ row.resource_label || '—' }}</template>
                </ElTableColumn>
                <ElTableColumn label="执行结果" width="100">
                  <template #default="{ row }">
                    <span class="status-pill" :data-status="row.result === 'success' ? 'completed' : 'rework'">
                      {{ row.result === 'success' ? '已执行' : '拒绝拦截' }}
                    </span>
                  </template>
                </ElTableColumn>
                <ElTableColumn label="来源 IP" width="130" class-name="cell-nowrap">
                  <template #default="{ row }"><span class="tabular text-secondary">{{ row.source_ip || '—' }}</span></template>
                </ElTableColumn>
                <ElTableColumn label="请求追踪 ID" width="140">
                  <template #default="{ row }">
                    <div class="task-id-cell">
                      <ElTooltip :content="row.request_id" placement="top">
                        <span class="task-id-code">{{ shortTaskNumber(row.request_id) }}</span>
                      </ElTooltip>
                      <button type="button" class="copy-icon-btn" title="复制请求 ID" @click.stop="copyRequestId(row.request_id)">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>
                      </button>
                    </div>
                  </template>
                </ElTableColumn>
              </ElTable>
              <ElEmpty v-else description="当前筛选下暂无安全审计记录" />
              <ElPagination
                v-if="auditTotal > PAGE_SIZE"
                v-model:current-page="auditPage"
                :page-size="PAGE_SIZE"
                :total="auditTotal"
                layout="total, prev, pager, next"
                @current-change="reloadPage"
              />
              <ElDialog v-model="auditDetailOpen" title="审计记录详情" width="600px">
                <dl v-if="auditDetail" class="audit-detail">
                  <dt>发生时间</dt><dd>{{ formatDateTime(auditDetail.occurred_at) }}（北京时间）</dd>
                  <dt>操作者</dt><dd>{{ auditDetail.actor_login || '已删除账号' }} · {{ auditDetail.organization_name || '—' }}</dd>
                  <dt>审计动作</dt><dd>{{ auditLabel(auditDetail.action) }} <span class="mono muted">({{ auditDetail.action }})</span></dd>
                  <dt>操作对象</dt><dd class="mono">{{ auditDetail.resource_label || auditDetail.resource_id }}</dd>
                  <dt>执行结果</dt><dd>{{ auditDetail.result === 'success' ? '已执行' : '拒绝拦截' }}</dd>
                  <dt>来源 IP</dt><dd class="mono">{{ auditDetail.source_ip || '未记录' }}</dd>
                  <dt>浏览器与设备</dt><dd class="mono">{{ auditDetail.user_agent || '未记录' }}</dd>
                  <dt>请求追踪 ID</dt><dd class="mono">{{ auditDetail.request_id }}</dd>
                  <dt>详情</dt><dd><pre class="audit-detail__json">{{ JSON.stringify(auditDetail.details, null, 2) }}</pre></dd>
                </dl>
                <template #footer>
                  <ElButton type="primary" @click="auditDetailOpen = false">关闭</ElButton>
                </template>
              </ElDialog>
            </template>
          </section>

          <!-- Create / Edit Dialog for Organizations, Users, Partnerships -->
          <ElDialog
            v-model="formDialogOpen"
            :title="target ? `编辑 ${target.login} 的角色` : targetOrg ? `编辑机构名称 · ${targetOrg.name}` : newLabel.replace(/^\+\s*/, '')"
            width="480px"
            destroy-on-close
          >
            <ElForm label-position="top" @submit.prevent="save">
              <template v-if="page === 'organizations'">
                <ElFormItem label="机构全称" required>
                  <ElInput v-model="orgName" maxlength="120" placeholder="请输入机构名称" />
                </ElFormItem>
                <ElFormItem v-if="!targetOrg" label="机构类型" required>
                  <ElSelect v-model="orgKind" style="width: 100%;">
                    <ElOption label="保险公司" value="insurer" />
                    <ElOption label="调查公司" value="investigator" />
                  </ElSelect>
                </ElFormItem>
              </template>

              <template v-else-if="page === 'users'">
                <template v-if="!target">
                  <ElFormItem v-if="isAdmin" label="所属机构" required>
                    <ElSelect v-model="organization" placeholder="选择所属机构" style="width: 100%;" @change="roles = []">
                      <ElOption v-for="item in organizations.filter(org => org.active)" :key="item.id" :label="item.name" :value="item.id" />
                    </ElSelect>
                  </ElFormItem>
                  <ElFormItem v-if="isAdmin" label="分配角色" required>
                    <ElCheckboxGroup v-if="roleOptions.length" v-model="roles">
                      <ElCheckbox v-for="role in roleOptions" :key="role" :value="role">
                        {{ roleLabels[role] }}
                      </ElCheckbox>
                    </ElCheckboxGroup>
                    <p v-else class="form-hint">请先选择所属机构，再勾选该机构可用的角色。</p>
                  </ElFormItem>
                  <ElFormItem label="登录账号（小写字母/数字/._-，3-64 位）" required>
                    <ElInput v-model="login" maxlength="64" autocomplete="off" placeholder="例如：insurer-ops-01" />
                  </ElFormItem>
                  <ElFormItem label="初始密码（不少于 12 位）" required>
                    <ElInput v-model="password" type="password" show-password autocomplete="new-password" maxlength="128" placeholder="至少 12 位高强度初始密码" />
                  </ElFormItem>
                </template>
                <ElFormItem v-if="target && roleOptions.length" label="分配角色" required>
                  <ElCheckboxGroup v-model="roles">
                    <ElCheckbox v-for="role in roleOptions" :key="role" :value="role" :disabled="!isAdmin">
                      {{ roleLabels[role] }}
                    </ElCheckbox>
                  </ElCheckboxGroup>
                </ElFormItem>
              </template>

              <template v-else>
                <ElFormItem label="保险公司" required>
                  <ElSelect v-model="insurer" placeholder="选择启用中的保险公司" style="width: 100%;">
                    <ElOption v-for="item in organizations.filter(org => org.active && org.kind === 'insurer')" :key="item.id" :label="item.name" :value="item.id" />
                  </ElSelect>
                </ElFormItem>
                <ElFormItem label="调查公司" required>
                  <ElSelect v-model="investigator" placeholder="选择启用中的调查公司" style="width: 100%;">
                    <ElOption v-for="item in organizations.filter(org => org.active && org.kind === 'investigator')" :key="item.id" :label="item.name" :value="item.id" />
                  </ElSelect>
                </ElFormItem>
              </template>
            </ElForm>
            <template #footer>
              <ElButton @click="formDialogOpen = false; password = ''">取消</ElButton>
              <ElButton type="primary" :loading="busy" @click="save">{{ target ? '保存角色变更' : '确认保存' }}</ElButton>
            </template>
          </ElDialog>
        </div>

        <!-- 会话过期：在弹窗内重新登录，不丢失当前页面内容（任何页面都可能触发） -->
        <ElDialog
          v-model="reauthOpen"
          title="登录已过期"
          width="440px"
          align-center
          :close-on-click-modal="false"
          :close-on-press-escape="false"
          :show-close="false"
        >
          <Login compact entry="pc" @signed-in="reauthenticated" />
          <template #footer>
            <ElButton @click="reauthOpen = false; actor = undefined">退出并返回登录页</ElButton>
          </template>
        </ElDialog>
      </main>
    </div>
    <!-- 登录后全屏水印：覆盖列表、抽屉与弹窗，不拦截点击。 -->
    <ScreenWatermark v-if="actor" :login="actor.login" />
  </ElConfigProvider>
</template>

<style scoped>
.form-hint { width: 100%; margin: 0; font-size: 12px; line-height: 18px; color: var(--ink-muted); }
.cell-sub { font-size: 12px; line-height: 18px; color: var(--ink-muted); }
.audit-table :deep(.el-table__row) { cursor: pointer; }
.audit-detail { display: grid; grid-template-columns: 110px minmax(0, 1fr); gap: 10px 14px; margin: 0; font-size: 13px; }
.audit-detail dt { color: var(--ink-muted); }
.audit-detail dd { margin: 0; color: var(--ink); overflow-wrap: anywhere; }
.audit-detail__json { margin: 0; padding: 10px 12px; border-radius: 8px; background: var(--surface-tint); font-size: 12px; line-height: 18px; white-space: pre-wrap; overflow-wrap: anywhere; max-height: 240px; overflow: auto; }
</style>
