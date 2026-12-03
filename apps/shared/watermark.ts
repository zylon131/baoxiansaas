type Tile = { width: number, height: number, size: number, color: string }

const MOBILE: Tile = { width: 200, height: 140, size: 11, color: 'rgba(71, 85, 105, 0.13)' }
const DESKTOP: Tile = { width: 300, height: 180, size: 13, color: 'rgba(71, 85, 105, 0.15)' }

/** 平铺水印背景图：内联 SVG，不产生网络请求；文字按 XML 规则转义。返回值直接用作 background-image。 */
export function watermarkImage(lines: string[], mobile = false): string {
  const { width, height, size, color } = mobile ? MOBILE : DESKTOP
  const angle = -22
  const escape = (text: string) =>
    text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
  const text = lines.map((line, index) =>
    `<text x="${width / 2}" y="${height / 2 + (index - (lines.length - 1) / 2) * (size + 6)}" text-anchor="middle" dominant-baseline="middle" font-size="${size}" font-family="'PingFang SC', 'Microsoft YaHei', sans-serif" fill="${color}">${escape(line)}</text>`,
  ).join('')
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><g transform="rotate(${angle} ${width / 2} ${height / 2})">${text}</g></svg>`
  return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`
}
