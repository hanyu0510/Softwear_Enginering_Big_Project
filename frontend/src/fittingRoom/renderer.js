import { asset, sequence } from './catalog.js'
import { clearStudioBackdrop } from './exportImage.js'

// Same mask calculation and canonical coordinates as outfit_demo/static/app.js.
  function applyMakeupInPlace(ctx, active, weightsList) {
    if (!active.length) return
    const picture = ctx.getImageData(0, 0, 768, 1024)
    const data = picture.data
    for (let index = 0; index < active.length; index++) {
      const { option } = active[index]
      const weights = weightsList[index]
      if (option.mode === 'darken') {
        const keep = option.factor
        for (let i = 0; i < weights.length; i++) {
          const w = weights[i]
          if (w <= 0.002) continue
          const factor = 1 - (1 - keep) * w
          const p = i * 4
          data[p] *= factor
          data[p + 1] *= factor
          data[p + 2] *= factor
        }
      } else {
        const [r, g, b] = option.color
        const strength = option.strength
        for (let i = 0; i < weights.length; i++) {
          const a = weights[i] * strength
          if (a <= 0.001) continue
          const p = i * 4
          data[p] = data[p] * (1 - a) + r * a
          data[p + 1] = data[p + 1] * (1 - a) + g * a
          data[p + 2] = data[p + 2] * (1 - a) + b * a
        }
      }
    }
    ctx.putImageData(picture, 0, 0)
  }

export function renderer() {
  const cache = new Map(), masks = new Map()
  const controller = new AbortController()
  let revision = 0
  function cached(map, key, read) {
    if (!map.has(key)) map.set(key, read().catch(error => { map.delete(key); throw error }))
    return map.get(key)
  }
  function image(url) {
    return cached(cache, url, async () => {
      const response = await fetch(url, { credentials:'omit', referrerPolicy:'no-referrer', redirect:'error', signal:controller.signal })
      if (!response.ok) throw Error()
      return createImageBitmap(await response.blob())
    })
  }
  function weights(base, module) {
    const url = asset('assets/makeup_masks/' + base + '_' + module.id + '.png', true)
    return cached(masks, url, async () => {
      const ctx = surface()
      ctx.drawImage(await image(url), 0, 0)
      const data = ctx.getImageData(0,0,768,1024).data
      const mask = new Float32Array(768*1024)
      for (let i=0;i<mask.length;i++) mask[i] = data[i*4]/255
      return mask
    })
  }
  function surface() {
    const c = document.createElement('canvas')
    c.width = 768
    c.height = 1024
    return c.getContext('2d')
  }
  return {
    dispose() {
      revision++
      controller.abort()
      for (const pending of cache.values()) pending.then(img => img.close(), () => {})
      cache.clear()
      masks.clear()
    },
    async paint(canvas, catalog, base, outfit, makeup, { transparent = false } = {}) {
      const key = ++revision
      const active = catalog.makeupModules.flatMap(module => {
        if (module.availableBases && !module.availableBases.includes(base)) return []
        const option = module.options.find(o => o.id === makeup[module.id])
        return option && (option.color || option.mode === 'darken') ? [{ module, option }] : []
      })
      const [layers, values] = await Promise.all([
        Promise.all(sequence(catalog,base,outfit).map(image)),
        Promise.all(active.map(x => weights(base,x.module))),
      ])
      if (revision !== key) return
      const ctx = surface()
      layers.forEach((img,i) => {
        ctx.drawImage(img,0,0,768,1024)
        if (!i) {
          if (transparent) {
            const picture = ctx.getImageData(0, 0, 768, 1024)
            clearStudioBackdrop(picture)
            ctx.putImageData(picture, 0, 0)
          }
          applyMakeupInPlace(ctx,active,values)
        }
      })
      const destination = canvas.getContext('2d')
      destination.clearRect(0,0,canvas.width,canvas.height)
      destination.drawImage(ctx.canvas,0,0)
    },
  }
}
