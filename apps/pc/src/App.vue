<script setup lang="ts">
import { ElButton } from 'element-plus'
import { computed, onMounted, ref } from 'vue'
import Login from '../../shared/Login.vue'
import WorkWorkspace from './WorkWorkspace.vue'
import FeeWorkspace from '../../shared/FeeWorkspace.vue'
import PriceWorkspace from './PriceWorkspace.vue'
import { api, ApiError, kindLabels, message, roleLabels, type Actor, type Kind, type Role } from '../../shared/api'

type Org = { id: string, name: string, kind: Kind, active: boolean }
type User = Actor & { active: boolean }
type Partnership = { id: string, insurer_id: string, investigator_id: string, active: boolean }
type Audit = { id: string, action: string, result: string, resource_id: string, request_id: string, occurred_at: string }
type Page = 'organizations' | 'users' | 'partnerships' | 'audit' | 'work' | 'prices' | 'fees'
const pageLabels: Record<Page, string> = {
  organizations: '机构', users: '账号', partnerships: '合作关系', audit: '操作审计', work: '案件与任务',
  prices: '标准价格', fees: '费用',
}
const actionLabels: Record<string, string> = {
  'organization.create': '创建机构', 'organization.status': '变更机构状态',
  'user.create': '创建账号', 'user.status': '变更账号状态', 'user.roles': '变更账号角色',
  'user.bootstrap': '初始化管理员', 'user.mfa.enroll': '登记验证器',
  'partnership.create': '建立合作关系', 'partnership.status': '变更合作状态',
  'billing.organization_price': '设置机构价格', 'billing.investigator_rate': '设置调查员标准报酬',
  'billing.adjust_reward': '调整派单报酬', 'billing.export': '导出费用',
  'file.preview': '预览报告附件', 'file.download': '下载报告原件', 'file.change_download_grant': '变更原件下载授权',
  'file.change_preview_grant': '变更主管报告授权',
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
const result = ref('')
const page = ref<Page>('organizations')
const organizations = ref<Org[]>([])
const users = ref<User[]>([])
const partnerships = ref<Partnership[]>([])
const events = ref<Audit[]>([])

const editing = ref(false)
const target = ref<User>()
const organization = ref('')
const orgKind = ref<Exclude<Kind, 'platform'>>('insurer')
const orgName = ref('')
const login = ref('')
const password = ref('')
const insurer = ref('')
const investigator = ref('')
const roles = ref<Role[]>([])

const isAdmin = computed(() => actor.value?.roles.includes('platform_admin') ?? false)
const canManageUsers = computed(() => isAdmin.value || actor.value?.roles.includes('supervisor'))
const visiblePages = computed<Page[]>(() => {
  if (isAdmin.value) return ['organizations', 'users', 'partnerships', 'work', 'prices', 'fees']
  const roles = actor.value?.roles ?? []
  if (canManageUsers.value) return ['organizations', 'users', 'partnerships', 'work', 'fees']
  if (roles.includes('insurer_staff')) return ['organizations', 'partnerships', 'work', 'fees']
  const pages: Page[] = ['organizations', 'partnerships']
  if (roles.includes('security_auditor')) pages.push('audit')
  if (roles.includes('finance')) pages.push('fees')
  return pages
})
const newLabel = computed(() => {
  if (page.value === 'organizations' && isAdmin.value) return '新建机构'
  if (page.value === 'users' && canManageUsers.value) return '新建账号'
  if (page.value === 'partnerships' && isAdmin.value) return '建立合作关系'
  return ''
})
const roleOptions = computed(() => {
  if (!isAdmin.value) return ['investigator'] as Role[]
  const kind = target.value?.organization_kind ?? organizations.value.find(item => item.id === organization.value)?.kind
  return kind ? allowedRoles[kind] : []
})
const empty = computed(() => {
  if (page.value === 'users') return users.value.length === 0
  if (page.value === 'partnerships') return partnerships.value.length === 0
  if (page.value === 'audit') return events.value.length === 0
  return organizations.value.length === 0
})

function orgLabel(id: string) {
  return organizations.value.find(item => item.id === id)?.name ?? id.slice(0, 8)
}

async function loadPage() {
  if (['work', 'prices', 'fees'].includes(page.value)) return
  organizations.value = await api<Org[]>('/api/identity/organizations')
  if (page.value === 'users') users.value = await api<User[]>('/api/identity/users')
  if (page.value === 'partnerships') partnerships.value = await api<Partnership[]>('/api/identity/partnerships')
  if (page.value === 'audit') events.value = await api<Audit[]>('/api/identity/audit')
}

function handleError(err: unknown) {
  if (err instanceof ApiError && err.status === 401) {
    actor.value = undefined
    return
  }
  error.value = message(err)
}

async function pick(next: Page) {
  page.value = next
  editing.value = false
  busy.value = true
  error.value = ''
  result.value = ''
  try {
    await loadPage()
  } catch (err) {
    handleError(err)
  } finally {
    busy.value = false
  }
}

async function signedIn(session: Actor) {
  actor.value = session
  const roles = session.roles
  if (roles.includes('insurer_staff') || (roles.includes('supervisor') && roles.includes('investigator'))) await pick('work')
  else await pick(roles.includes('security_auditor') ? 'audit' : 'organizations')
}

async function start() {
  starting.value = true
  error.value = ''
  try {
    await signedIn(await api<Actor>('/api/auth/me'))
  } catch (err) {
    handleError(err)
  } finally {
    starting.value = false
  }
}

async function signOut() {
  busy.value = true
  try {
    await api('/api/auth/logout', 'POST')
    actor.value = undefined
    editing.value = false
    result.value = ''
    error.value = ''
  } catch (err) {
    handleError(err)
  } finally {
    busy.value = false
  }
}

function openForm(user?: User) {
  result.value = ''
  error.value = ''
  target.value = user
  organization.value = user?.organization_id ?? (isAdmin.value ? '' : actor.value?.organization_id ?? '')
  login.value = ''
  password.value = ''
  roles.value = user ? [...user.roles] : isAdmin.value ? [] : ['investigator']
  editing.value = true
}

async function save() {
  if (page.value === 'users' && roles.value.length === 0) {
    error.value = '请至少选择一个角色。'
    return
  }
  busy.value = true
  error.value = ''
  result.value = ''
  try {
    if (page.value === 'organizations') {
      await api('/api/identity/organizations', 'POST', { name: orgName.value, kind: orgKind.value })
      orgName.value = ''
    } else if (page.value === 'partnerships') {
      await api('/api/identity/partnerships', 'POST', { insurer_id: insurer.value, investigator_id: investigator.value })
      insurer.value = ''
      investigator.value = ''
    } else if (target.value) {
      await api('/api/identity/users/' + target.value.id + '/roles', 'PUT', { roles: roles.value })
    } else {
      await api('/api/identity/users', 'POST', {
        organization_id: organization.value, login: login.value, password: password.value, roles: roles.value,
      })
    }
    editing.value = false
    result.value = '已保存。'
    await loadPage()
  } catch (err) {
    handleError(err)
  } finally {
    password.value = ''
    busy.value = false
  }
}

async function toggle(id: string, active: boolean) {
  busy.value = true
  error.value = ''
  result.value = ''
  try {
    await api('/api/identity/' + page.value + '/' + id, 'PATCH', { active: !active })
    result.value = active ? '已停用。' : '已启用。'
    await loadPage()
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

onMounted(start)
</script>

<template>
  <main v-if="starting" class="workspace" aria-live="polite">正在检查登录状态</main>
  <main v-else-if="error && !actor" class="workspace">
    <p role="alert" class="error">{{ error }}</p>
    <ElButton @click="start">重试</ElButton>
  </main>
  <Login v-else-if="!actor" @signed-in="signedIn" />
  <div v-else class="desktop-shell">
    <header class="topbar">
      <div class="brand-lockup">
        <div class="brand-mark" aria-hidden="true"><span></span></div>
        <h1>保险伤情调查</h1>
      </div>
      <div class="account-strip">
        <div><strong>{{ actor.login }}</strong><p>{{ actor.roles.map(role => roleLabels[role]).join('、') }}</p></div>
        <ElButton :disabled="busy" @click="signOut">退出登录</ElButton>
      </div>
    </header>
    <aside class="desktop-sidebar">
      <nav aria-label="工作台菜单">
        <button v-for="tab in visiblePages" :key="tab" class="nav-button" :disabled="busy"
                :aria-current="tab === page ? 'page' : undefined" @click="pick(tab)">{{ pageLabels[tab] }}</button>
      </nav>
    </aside>
    <main class="workspace">
      <WorkWorkspace v-if="page === 'work'" :actor="actor" />
      <PriceWorkspace v-else-if="page === 'prices'" />
      <FeeWorkspace v-else-if="page === 'fees'" :actor="actor" />
      <section v-else class="panel">
        <div class="toolbar">
          <h2>{{ pageLabels[page] }}</h2>
          <button v-if="newLabel && !editing" class="primary" :disabled="busy" @click="openForm()">{{ newLabel }}</button>
        </div>

        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="result" role="status">{{ result }}</p>

        <form v-if="editing" class="inline-form" @submit.prevent="save">
          <template v-if="page === 'organizations'">
            <label>机构名称<input v-model.trim="orgName" required maxlength="120"></label>
            <div class="form-field">
              <label for="org-kind">机构类型</label>
              <select id="org-kind" v-model="orgKind"><option value="insurer">保险公司</option><option value="investigator">调查公司</option></select>
            </div>
          </template>
          <template v-else-if="page === 'users'">
            <template v-if="!target">
              <div v-if="isAdmin" class="form-field">
                <label for="user-org">所属机构</label>
                <select id="user-org" v-model="organization" required @change="roles = []">
                  <option disabled value="">选择机构</option>
                  <option v-for="item in organizations.filter(org => org.active)" :key="item.id" :value="item.id">{{ item.name }}</option>
                </select>
              </div>
              <label>账号<input v-model.trim="login" autocomplete="off" pattern="[a-z0-9][a-z0-9_.\-]{2,63}" required></label>
              <label>初始密码<input v-model="password" autocomplete="new-password" type="password" minlength="12" maxlength="128" required></label>
            </template>
            <p v-else>正在编辑 {{ target.login }} 的角色</p>
            <fieldset v-if="roleOptions.length">
              <legend>角色</legend>
              <label v-for="role in roleOptions" :key="role" class="role-option">
                <input v-model="roles" type="checkbox" :value="role" :disabled="!isAdmin">{{ roleLabels[role] }}
              </label>
            </fieldset>
          </template>
          <template v-else>
            <div class="form-field">
              <label for="partner-insurer">保险公司</label>
              <select id="partner-insurer" v-model="insurer" required><option disabled value="">选择保险公司</option>
                <option v-for="item in organizations.filter(org => org.active && org.kind === 'insurer')" :key="item.id" :value="item.id">{{ item.name }}</option>
              </select>
            </div>
            <div class="form-field">
              <label for="partner-investigator">调查公司</label>
              <select id="partner-investigator" v-model="investigator" required><option disabled value="">选择调查公司</option>
                <option v-for="item in organizations.filter(org => org.active && org.kind === 'investigator')" :key="item.id" :value="item.id">{{ item.name }}</option>
              </select>
            </div>
          </template>
          <div class="actions">
            <button class="primary" :disabled="busy">{{ target ? '保存角色' : '保存' }}</button>
            <ElButton :disabled="busy" @click="editing = false; password = ''">取消</ElButton>
          </div>
        </form>

        <p v-if="busy" class="muted" aria-live="polite">正在处理</p>
        <p v-else-if="empty" class="muted">当前没有可查看的记录。</p>
        <div v-else class="table-wrap">
          <table v-if="page === 'organizations'">
            <thead><tr><th scope="col">机构名称</th><th scope="col">机构类型</th><th scope="col">状态</th><th v-if="isAdmin" scope="col">操作</th></tr></thead>
            <tbody><tr v-for="item in organizations" :key="item.id">
              <td>{{ item.name }}</td><td>{{ kindLabels[item.kind] }}</td><td>{{ item.active ? '启用' : '停用' }}</td>
              <td v-if="isAdmin"><ElButton v-if="item.kind !== 'platform'" text @click="toggle(item.id, item.active)">{{ item.active ? '停用' : '启用' }}</ElButton></td>
            </tr></tbody>
          </table>
          <table v-else-if="page === 'users'">
            <thead><tr><th scope="col">账号</th><th scope="col">机构</th><th scope="col">角色</th><th scope="col">状态</th><th scope="col">操作</th></tr></thead>
            <tbody><tr v-for="item in users" :key="item.id">
              <td>{{ item.login }}</td><td>{{ orgLabel(item.organization_id) }}</td><td>{{ item.roles.map(role => roleLabels[role]).join('、') }}</td>
              <td>{{ item.active ? '启用' : '停用' }}</td>
              <td class="actions"><template v-if="canChangeUser(item)">
                <ElButton v-if="isAdmin" text @click="openForm(item)">编辑角色</ElButton>
                <ElButton text @click="toggle(item.id, item.active)">{{ item.active ? '停用' : '启用' }}</ElButton>
              </template></td>
            </tr></tbody>
          </table>
          <table v-else-if="page === 'partnerships'">
            <thead><tr><th scope="col">保险公司</th><th scope="col">调查公司</th><th scope="col">状态</th><th v-if="isAdmin" scope="col">操作</th></tr></thead>
            <tbody><tr v-for="item in partnerships" :key="item.id">
              <td>{{ orgLabel(item.insurer_id) }}</td><td>{{ orgLabel(item.investigator_id) }}</td><td>{{ item.active ? '启用' : '停用' }}</td>
              <td v-if="isAdmin"><ElButton text @click="toggle(item.id, item.active)">{{ item.active ? '停用' : '启用' }}</ElButton></td>
            </tr></tbody>
          </table>
          <table v-else>
            <thead><tr><th scope="col">时间</th><th scope="col">操作</th><th scope="col">结果</th><th scope="col">请求编号</th></tr></thead>
            <tbody><tr v-for="item in events" :key="item.id">
              <td>{{ new Date(item.occurred_at).toLocaleString('zh-CN') }}</td><td>{{ actionLabels[item.action] ?? item.action }}</td>
              <td>{{ item.result === 'success' ? '完成' : '拒绝' }}</td><td class="mono">{{ item.request_id }}</td>
            </tr></tbody>
          </table>
        </div>
      </section>
    </main>
  </div>
</template>
