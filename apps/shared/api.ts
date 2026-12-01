export type Role = 'platform_admin' | 'security_auditor' | 'finance' | 'insurer_staff' | 'supervisor' | 'investigator'
export type Kind = 'platform' | 'insurer' | 'investigator'
export type Actor = {
  id: string
  organization_id: string
  organization_kind: Kind
  login: string
  roles: Role[]
}
export const roleLabels: Record<Role, string> = {
  platform_admin: '平台运营管理员',
  security_auditor: '安全审计人员',
  finance: '财务人员',
  insurer_staff: '保险公司业务人员',
  supervisor: '调查主管',
  investigator: '调查员',
}
export const kindLabels: Record<Kind, string> = {
  platform: '平台',
  insurer: '保险公司',
  investigator: '调查公司',
}

export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string) {
    super(message)
  }
}

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const headers = new Headers()
  if (method !== 'GET') {
    const { token } = await api<{ token: string }>('/api/auth/csrf')
    headers.set('X-CSRF-Token', token)
  }
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  const response = await fetch(path, {
    method, headers, credentials: 'same-origin', cache: 'no-store',
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}))
    throw new ApiError(
      response.status, typeof detail === 'string' ? detail : detail?.message ?? '操作暂未完成，请稍后重试。',
      detail?.code,
    )
  }
  return response.status === 204 ? undefined as T : response.json()
}

export function message(error: unknown) {
  return error instanceof ApiError ? error.message : '连接未完成，请检查网络后重试。'
}

export async function download(path: string, filename: string) {
  const { token } = await api<{ token: string }>('/api/auth/csrf')
  const response = await fetch(path, {
    method: 'POST', headers: { 'X-CSRF-Token': token }, credentials: 'same-origin', cache: 'no-store',
  })
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}))
    throw new ApiError(response.status, typeof detail === 'string' ? detail : '下载失败，请稍后重试。')
  }
  const link = document.createElement('a')
  const url = URL.createObjectURL(await response.blob())
  link.href = url
  link.download = filename
  document.body.append(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
