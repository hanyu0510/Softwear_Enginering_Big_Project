const WIDTH = 768
const HEIGHT = 1024
export const exportWidth = WIDTH * 2
export const exportHeight = HEIGHT * 2

export const outfitBackgrounds = [
  { id: 'oat-dots', name: '燕麦波点', base: '#E8DDCB', pattern: '#C8BAA6' },
  { id: 'stone-grid', name: '岩灰细格', base: '#E2E3DF', pattern: '#B9BDB8' },
  { id: 'mist-waves', name: '雾蓝波纹', base: '#E1EBF1', pattern: '#BDCEDA' },
]

// The three shipped base avatars share the same opaque warm-gray studio backdrop.
// Flood from the canvas edges through those colors, preserving the original RGB
// of the avatar. Do this on the base alone so pale and gray clothes remain intact.
export function clearStudioBackdrop(picture) {
  const { data, width, height } = picture
  const count = width * height
  const queue = new Int32Array(count)
  let read = 0
  let write = 0

  function visit(index) {
    const pixel = index * 4
    const red = data[pixel]
    const green = data[pixel + 1]
    const blue = data[pixel + 2]
    if (!data[pixel + 3] || red < 174 || red > 244 || red - blue > 13 ||
        green - blue < -2 || green - blue > 8 || red < green) return
    data[pixel + 3] = 0
    queue[write++] = index
  }

  for (let x = 0; x < width; x++) {
    visit(x)
    visit((height - 1) * width + x)
  }
  for (let y = 1; y < height - 1; y++) {
    visit(y * width)
    visit(y * width + width - 1)
  }
  while (read < write) {
    const index = queue[read++]
    const x = index % width
    if (x > 0) visit(index - 1)
    if (x < width - 1) visit(index + 1)
    if (index >= width) visit(index - width)
    if (index < count - width) visit(index + width)
  }
}

export function paintOutfitBackground(canvas, theme) {
  const ctx = canvas.getContext('2d')
  ctx.save()
  ctx.scale(canvas.width / WIDTH, canvas.height / HEIGHT)
  ctx.fillStyle = theme.base
  ctx.fillRect(0, 0, WIDTH, HEIGHT)
  ctx.fillStyle = theme.pattern

  if (theme.id === 'oat-dots') {
    const spacing = 110
    ctx.beginPath()
    for (let y = 54; y < HEIGHT; y += spacing) {
      const offset = (Math.round((y - 54) / spacing) % 2) * 46
      for (let x = 43 + offset; x < WIDTH; x += spacing) {
        ctx.moveTo(x + 15, y)
        ctx.arc(x, y, 15, 0, Math.PI * 2)
      }
    }
    ctx.fill()
  } else if (theme.id === 'stone-grid') {
    for (let x = 0; x < WIDTH; x += 94) ctx.fillRect(x, 0, 2, HEIGHT)
    for (let y = 0; y < HEIGHT; y += 94) ctx.fillRect(0, y, WIDTH, 2)
  } else if (theme.id === 'mist-waves') {
    for (let y = 56; y < HEIGHT + 34; y += 180) {
      ctx.beginPath()
      ctx.moveTo(0, y)
      ctx.bezierCurveTo(240, y - 82, 338, y + 90, 560, y + 16)
      ctx.bezierCurveTo(640, y - 12, 710, y - 38, WIDTH, y - 16)
      ctx.lineTo(WIDTH, y + 58)
      ctx.bezierCurveTo(710, y + 36, 640, y + 62, 560, y + 90)
      ctx.bezierCurveTo(338, y + 164, 240, y - 8, 0, y + 74)
      ctx.closePath()
      ctx.fill()
    }
  }
  ctx.restore()
}

export function paintOutfitExport(canvas, person, theme) {
  paintOutfitBackground(canvas, theme)
  const ctx = canvas.getContext('2d')
  ctx.imageSmoothingEnabled = false
  ctx.drawImage(person, 0, 0, canvas.width, canvas.height)
}
