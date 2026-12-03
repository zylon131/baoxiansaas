<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  ElButton, ElCheckbox, ElCheckboxGroup, ElConfigProvider, ElDialog, ElEmpty,
  ElForm, ElFormItem, ElInput, ElMessage, ElMessageBox, ElOption, ElPagination, ElSelect,
  ElTable, ElTableColumn, ElTag, ElTooltip,
} from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import Login from '../../shared/Login.vue'
import WorkWorkspace from './WorkWorkspace.vue'
import FeeWorkspace from './FeeWorkspace.vue'
import PriceWorkspace from './PriceWorkspace.vue'
import { api, apiPage, ApiError, kindLabels, message, roleLabels, SESSION_EXPIRED, type Actor, type Kind, type Role } from '../../shared/api'
import { copyText, formatDateTime, shortTaskNumber } from '../../shared/work'

type Org = { id: string, name: string, kind: Kind, active: boolean }
type User = Actor & { active: boolean }
type Partnership = { id: string, insurer_id: string, investigator_id: string, active: boolean }
type Audit = { id: string, action: string, result: string, resource_id: string, request_id: string, occurred_at: string }
type Page = 'work' | 'fees' | 'prices' | 'organizations' | 'partnerships' | 'users' | 'audit'

const pageLabels: Record<Page, string> = {
  work: '案件与任务',
  fees: '费用汇总与对账',
  prices: '标准价格矩阵',
  organizations: '合作机构',
  partnerships: '合作关系',
  users: '账号与权限',
  audit: '安全操作审计',
}

const actionLabels: Record<string, string> = {
  'organization.create': '创建机构',
  'organization.update': '更新机构信息',
  'organization.status': '变更机构状态',
  'user.create': '创建账号',
  'user.status': '变更账号状态',
  'user.roles': '变更账号角色',
  'user.bootstrap': '初始化管理员',
  'user.mfa.enroll': '登记验证器',
  'partnership.create': '建立合作关系',
  'partnership.status': '变更合作状态',
  'hospital.create': '新增医院',
  'hospital.update': '更新医院信息',
  'investigator.coverage': '维护调查员医院覆盖',
  'case.create': '新建案件',
  'case.update': '编辑案件',
  'injury.create': '录入伤员信息',
  'injury.update': '更新伤员信息',
  'injury.read': '查看伤员敏感详情',
  'injury.list': '查看案件伤员列表',
  'task.create': '新建任务草稿',
  'task.edit': '编辑任务草稿',
  'task.publish': '发布调查任务',
  'task.assign': '派发调查员',
  'task.reassign': '转派调查员',
  'task.cancel': '取消调查任务',
  'task.read_sensitive': '读取任务敏感字段',
  'task.submit': '提交调查报告',
  'task.resume': '驳回后继续调查',
  'task.approve': '审核认可并计费',
  'task.reject': '审核驳回重查',
  'task.close_unavailable': '确认无法取得并结束',
  'report.read': '读取调查报告详情',
  'billing.organization_price': '设置机构标准价格',
  'billing.investigator_rate': '设置调查员标准报酬',
  'billing.adjust_reward': '特殊调整派单报酬',
  'billing.export': '导出费用对账报表',
  'file.preview': '在线预览附件',
  'file.download': '下载报告原件',
  'file.change_download_grant': '变更原件下载授权',
  'file.change_preview_grant': '变更主管查看报告授权',
}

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
type WorkArea = 'tasks' | 'cases' | 'hospitals' | 'coverage'
const WORK_AREAS: readonly string[] = ['tasks', 'cases', 'hospitals', 'coverage']
const page = ref<Page>('work')
// 当前页面与工作台区域同步到地址栏 hash，刷新和前进后退都能回到原位置。
const workArea = ref<WorkArea>('tasks')
const pendingWorkCount = ref(0)
const reauthOpen = ref(false)
// 重新登录后递增，让自带数据加载的工作台、费用页、价格页重新挂载并取数。
const sessionEpoch = ref(0)

const organizations = ref<Org[]>([])
const users = ref<User[]>([])
const partnerships = ref<Partnership[]>([])
const events = ref<Audit[]>([])
const auditResultFilter = ref<'all' | 'success' | 'denied'>('all')
const auditPage = ref(1)
const auditTotal = ref(0)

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
  if (isAdmin.value) {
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

const filteredAuditEvents = computed(() => {
  if (auditResultFilter.value === 'all') return events.value
  return events.value.filter(e => e.result === auditResultFilter.value)
})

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
    const query = new URLSearchParams()
    if (auditResultFilter.value !== 'all') query.set('result', auditResultFilter.value)
    if (auditPage.value > 1) query.set('offset', String((auditPage.value - 1) * PAGE_SIZE))
    const result = await apiPage<Audit>('/api/identity/audit?' + query)
    events.value = result.items
    auditTotal.value = result.total
  }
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

function hashFor(next: Page, area: WorkArea = workArea.value) {
  return '#/' + next + (next === 'work' && area !== 'tasks' ? '/' + area : '')
}

function readHash() {
  const [name = '', area = ''] = window.location.hash.replace(/^#\/?/, '').split('/')
  return { page: Object.keys(pageLabels).includes(name) ? name as Page : undefined, area }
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
  if (next !== page.value) window.history.pushState(null, '', hashFor(next))
  show(next)
}

function onWorkAreaChange(area: WorkArea) {
  workArea.value = area
  window.history.pushState(null, '', hashFor('work', area))
}

function onHistory() {
  const target = readHash()
  if (!target.page) return
  if (!allowedPages.value.has(target.page)) {
    window.history.replaceState(null, '', hashFor(page.value))
    return
  }
  const area: WorkArea = target.page === 'work' && WORK_AREAS.includes(target.area) ? target.area as WorkArea : 'tasks'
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
  const saved = readHash()
  const next = saved.page && allowedPages.value.has(saved.page) ? saved.page : defaultPage
  const area: WorkArea = next === 'work' && WORK_AREAS.includes(saved.area ?? '') ? saved.area as WorkArea : 'tasks'
  workArea.value = area
  window.history.replaceState(null, '', hashFor(next, area))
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
          <span class="topbar-module">{{ pageLabels[page] }}</span>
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
                  <!-- Crisp 16px inline SVG icons -->
                  <svg v-if="tab === 'work'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect width="8" height="4" x="8" y="2" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="M12 11h4"/><path d="M12 16h4"/><path d="M8 11h.01"/><path d="M8 16h.01"/></svg>
                  <svg v-else-if="tab === 'fees'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect width="20" height="14" x="2" y="5" rx="2"/><line x1="2" x2="22" y1="10" y2="10"/></svg>
                  <svg v-else-if="tab === 'prices'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg>
                  <svg v-else-if="tab === 'organizations'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M6 22V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18Z"/><path d="M6 12H4a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h2"/><path d="M18 9h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-2"/></svg>
                  <svg v-else-if="tab === 'partnerships'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="m11 17 2 2a1 1 0 1 0 3-3"/><path d="m14 14 2.5 2.5a1 1 0 1 0 3-3l-3.88-3.88a3 3 0 0 0-4.24 0l-.88.88a1 1 0 1 1-3-3l2.81-2.81a5.79 5.79 0 0 1 7.06-.87l.47.28a2 2 0 0 0 1.42.25L21 4"/><path d="m21 3 1 11h-2"/><path d="M3 3 2 14l6.5 6.5a1 1 0 1 0 3-3"/><path d="M3 4h8"/></svg>
                  <svg v-else-if="tab === 'users'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>
                  <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="M12 8v4"/><path d="M12 16h.01"/></svg>
                  <span>{{ pageLabels[tab] }}</span>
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
          @pending-count="pendingWorkCount = $event"
          @update:area="onWorkAreaChange"
        />
        <PriceWorkspace v-else-if="page === 'prices'" :key="sessionEpoch" />
        <FeeWorkspace v-else-if="page === 'fees'" :key="sessionEpoch" :actor="actor" />

        <!-- Organizations / Users / Partnerships / Audit -->
        <div v-else>
          <div class="page-header">
            <div>
              <h2>{{ pageLabels[page] }}</h2>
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
              <div class="filter-bar__spacer" />
              <ElButton size="small" :loading="busy" @click="pick('audit')">刷新审计</ElButton>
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
              <ElTable v-if="filteredAuditEvents.length" :data="filteredAuditEvents" v-loading="busy" stripe>
                <ElTableColumn label="发生时间（北京时间）" width="165">
                  <template #default="{ row }"><span class="tabular text-secondary">{{ formatDateTime(row.occurred_at) }}</span></template>
                </ElTableColumn>
                <ElTableColumn label="审计动作" min-width="200">
                  <template #default="{ row }"><strong>{{ actionLabels[row.action] ?? row.action }}</strong></template>
                </ElTableColumn>
                <ElTableColumn label="执行结果" width="120">
                  <template #default="{ row }">
                    <span class="status-pill" :data-status="row.result === 'success' ? 'completed' : 'rework'">
                      {{ row.result === 'success' ? '已执行' : '拒绝拦截' }}
                    </span>
                  </template>
                </ElTableColumn>
                <ElTableColumn label="请求追踪 ID" width="210">
                  <template #default="{ row }">
                    <div class="task-id-cell">
                      <ElTooltip :content="row.request_id" placement="top">
                        <span class="task-id-code">{{ shortTaskNumber(row.request_id) }}</span>
                      </ElTooltip>
                      <button type="button" class="copy-icon-btn" title="复制请求 ID" @click="copyRequestId(row.request_id)">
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
  </ElConfigProvider>
</template>

<style scoped>
.form-hint { width: 100%; margin: 0; font-size: 12px; line-height: 18px; color: var(--ink-muted); }
</style>
