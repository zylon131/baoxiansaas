// 地址栏 hash 的读写：页面、工作台区域、打开的任务与审核台都记在地址里，刷新、前进后退和分享链接都能回到原位。
// 格式：#/<页面>[/<区域>[/<任务编号>[/review]]]

export type Page = 'work' | 'fees' | 'prices' | 'organizations' | 'partnerships' | 'users' | 'audit'
export type WorkArea = 'tasks' | 'cases' | 'hospitals' | 'coverage'
export type Route = { page: Page | undefined, area: WorkArea | '', taskId: string, review: boolean }

export const pageLabels: Record<Page, string> = {
  work: '案件与任务',
  fees: '费用汇总与对账',
  prices: '标准价格矩阵',
  organizations: '合作机构',
  partnerships: '合作关系',
  users: '账号与权限',
  audit: '安全操作审计',
}

export const WORK_AREAS: readonly WorkArea[] = ['tasks', 'cases', 'hospitals', 'coverage']

function isWorkArea(value: string): value is WorkArea {
  return (WORK_AREAS as readonly string[]).includes(value)
}

export function parseHash(hash: string): Route {
  const [name = '', area = '', taskId = '', tail = ''] = hash.replace(/^#\/?/, '').split('/')
  return {
    page: Object.keys(pageLabels).includes(name) ? name as Page : undefined,
    area: area && isWorkArea(area) ? area : '',
    taskId,
    review: tail === 'review',
  }
}

export function formatHash(page: Page, area: WorkArea = 'tasks', taskId = '', review = false): string {
  if (page !== 'work') return '#/' + page
  let path = '/work'
  if (area !== 'tasks' || taskId) path += '/' + area
  if (taskId) path += '/' + taskId + (review ? '/review' : '')
  return '#' + path
}
