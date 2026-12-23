const prefix = '/outfit-demo/'
export function asset(path, layer = false) {
  if (typeof path !== 'string' || /[:?#%\\\s]/.test(path) || path.startsWith('//')) return ''
  const mounted = path.startsWith(prefix)
  let key = mounted ? path.slice(prefix.length) : path.replace(/^\//, '')
  if (layer && !mounted) key = key.replace(/^generated\//, 'generated-pixel/').replace(/^assets\//, 'pixel-assets/')
  if (!/^(assets|pixel-assets|generated-pixel|static)\//.test(key) ||
      key.split('/').some(x => !x || x === '.' || x === '..')) return ''
  return prefix + key
}

export const categories = { tops:'上装', bottoms:'下装', outerwear:'外套', shoes:'鞋履', accessory:'配饰', bag:'包袋' }
export function selectable(wardrobe, catalog, base) {
  return wardrobe.flatMap(item => {
    const { id, category } = item
    if (typeof id !== 'string' || !id || item.pixel_ready !== true || item.available === false ||
        item.deleted || item.enabled === false || !Array.isArray(item.pixel_ready_bases) ||
        !item.pixel_ready_bases.includes(base) || !Object.hasOwn(categories, category)) return []
    const group = ['bag','accessory'].includes(category) ? 'accessories' : category
    const entry = catalog[group]?.find(x => x.id === id)
    if (!entry || entry.enabled === false || entry.pixel_ready === false) return []
    const layers = [entry.layers?.[base]].flat().map(x => asset(x, true))
    if (!layers.length || layers.some(x => !x)) return []
    return [{ ...entry, category, name:item.name, photo:asset(item.image_url), layers }]
  })
}

// Only render a complete, currently authorized look. Never fill a missing slot with defaults.
export function recommendationOutfit(items, options) {
  if (!items?.length) return null
  const outfit = {}
  for (const item of items) {
    if (item.source !== 'owned' || item.available !== true || !item.pixelId) return null
    const piece = options.find(o => o.id === item.pixelId && o.category === item.category)
    if (!piece || outfit[piece.category]) return null
    outfit[piece.category] = piece
  }
  if (!outfit.tops || !outfit.bottoms || !outfit.shoes) return null
  if (outfit.shoes.layerPolicy === 'above-pants-exclusive' && outfit.bottoms.garmentType === 'pants') return null
  return outfit
}

export function sequence(catalog, base, outfit) {
  const { tops, bottoms, shoes, outerwear, accessory, bag } = outfit
  const special = shoes?.layerPolicy === 'above-pants-exclusive'
  const result = [asset('generated/avatars/' + base + '.png', true)]
  function draw(item) { if (item) result.push(...item.layers) }
  if (!special) draw(shoes)
  if (!(special && bottoms?.garmentType === 'pants')) draw(bottoms)
  if (special) draw(shoes)
  draw(tops)
  draw(outerwear)
  if (['B', 'C'].includes(base)) result.push(asset('generated/hair_overlays/' + base + '_hair_foreground.png', true))
  for (const entry of catalog.accessories) {
    if (entry.group === '手链' && tops?.coversBracelet) continue
    draw([accessory, bag].find(x => x?.id === entry.id))
  }
  return result
}
