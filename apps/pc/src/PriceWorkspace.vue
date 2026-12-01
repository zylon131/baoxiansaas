<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { api, message, type Actor, type Kind } from '../../shared/api'
import { taskTypes } from '../../shared/work'

type Category = keyof typeof taskTypes
type Org = { id: string, kind: Kind, name: string, active: boolean }
type User = Actor & { active: boolean }
type Prices = {
  organizations: { organization_id: string, task_type: Category, cents: number }[],
  investigators: { investigator_id: string, task_type: Category, cents: number }[],
}
const organizations = ref<Org[]>([])
const users = ref<User[]>([])
const prices = ref<Prices>()
const scope = ref<'organizations' | 'investigators'>('organizations')
const subject = ref('')
const category = ref<Category>('initial')
const cents = ref<number | ''>('')
const reason = ref('')
const error = ref('')
const notice = ref('')
const busy = ref(false)
const current = computed(() => scope.value === 'organizations'
  ? prices.value?.organizations.find(item => item.organization_id === subject.value && item.task_type === category.value)
  : prices.value?.investigators.find(item => item.investigator_id === subject.value && item.task_type === category.value))
const choices = computed(() => scope.value === 'organizations'
  ? organizations.value.filter(item => item.active && item.kind !== 'platform').map(item => ({ id: item.id, name: item.name }))
  : users.value.filter(item => item.active && item.roles.includes('investigator')).map(item => ({ id: item.id, name: item.login })))

watch(scope, () => { subject.value = '' })
watch([current, subject, category], () => {
  cents.value = current.value?.cents ?? ''
  reason.value = ''
})

async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try { await action() }
  catch (err) { error.value = message(err) }
  finally { busy.value = false }
}

function save() {
  return run(async () => {
    if (!subject.value || cents.value === '') return
    await api('/api/billing/prices/' + scope.value + '/' + subject.value + '/' + category.value,
      'PUT', { cents: cents.value, reason: reason.value })
    prices.value = await api('/api/billing/prices')
    notice.value = '标准价格已保存。'
  })
}

onMounted(() => run(async () => {
  const [directory, accounts, configured] = await Promise.all([
    api<Org[]>('/api/identity/organizations'), api<User[]>('/api/identity/users'), api<Prices>('/api/billing/prices'),
  ])
  organizations.value = directory
  users.value = accounts
  prices.value = configured
}))
</script>

<template>
  <section class="panel">
    <h2>标准价格</h2>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="notice" class="muted" role="status">{{ notice }}</p>
    <form class="inline-form" @submit.prevent="save">
      <label for="price-scope">价格对象</label>
      <select id="price-scope" v-model="scope" :disabled="busy">
        <option value="organizations">机构委托价或服务价</option>
        <option value="investigators">调查员标准报酬</option>
      </select>
      <label for="price-subject">{{ scope === 'organizations' ? '选择机构' : '选择调查员' }}</label>
      <select id="price-subject" v-model="subject" required :disabled="busy">
        <option value="" disabled>请选择</option>
        <option v-for="item in choices" :key="item.id" :value="item.id">{{ item.name }}</option>
      </select>
      <label for="price-category">调查类型</label>
      <select id="price-category" v-model="category" :disabled="busy">
        <option v-for="(label, type) in taskTypes" :key="type" :value="type">{{ label }}</option>
      </select>
      <label for="price-cents">金额（分）</label>
      <input id="price-cents" v-model.number="cents" type="number" min="0" max="1000000000" step="1" required :disabled="busy">
      <label for="price-reason">设置原因</label>
      <textarea id="price-reason" v-model.trim="reason" rows="2" maxlength="500" required :disabled="busy"/>
      <button class="primary" :disabled="busy || !subject">保存标准价格</button>
    </form>
  </section>
</template>
