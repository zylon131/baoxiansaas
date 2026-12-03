// @vitest-environment happy-dom
import { expect, test } from 'vitest'
import { watermarkImage } from './watermark'

const svgOf = (image: string) => decodeURIComponent(image.slice('url("data:image/svg+xml,'.length, -2))

test('水印背景图是内联 SVG，文字原样出现', () => {
  const image = watermarkImage(['demo-insurer', '2026-12-03 18:00'])
  expect(image.startsWith('url("data:image/svg+xml,')).toBe(true)
  expect(image.endsWith('")')).toBe(true)
  const svg = svgOf(image)
  expect(svg).toContain('demo-insurer')
  expect(svg).toContain('2026-12-03 18:00')
})

test('文字里的 XML 特殊字符被转义，不会被当成标签', () => {
  const svg = svgOf(watermarkImage(['a<b>&"c']))
  expect(svg).toContain('a&lt;b&gt;&amp;&quot;c')
  expect(svg).not.toContain('<b>')
})

test('手机端平铺更密、字号更小', () => {
  expect(svgOf(watermarkImage(['x'], true))).toContain('width="200" height="140"')
  expect(svgOf(watermarkImage(['x']))).toContain('width="300" height="180"')
})
