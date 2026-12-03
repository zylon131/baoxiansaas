/** 页面可见时每隔 interval 毫秒调用一次 check，从后台切回页面时立即调用；返回停止函数。 */
export function watchWhileVisible(check: () => void, interval = 60_000): () => void {
  const run = () => { if (document.visibilityState === 'visible') check() }
  const timer = window.setInterval(run, interval)
  document.addEventListener('visibilitychange', run)
  return () => {
    window.clearInterval(timer)
    document.removeEventListener('visibilitychange', run)
  }
}
