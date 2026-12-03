import { defineConfig } from 'vitest/config'

// 前端单元测试：只测抽出来的纯逻辑与接口封装，页面交互由无头浏览器走查覆盖。
export default defineConfig({
  test: { include: ['apps/**/*.test.ts'] },
})
