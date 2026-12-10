export const wardrobeFilters = ['category', 'keyword', 'season', 'color']

export function wardrobeQuery(values) {
  const keys = values.mode === 'natural' ? ['mode', 'q', 'page'] : [...wardrobeFilters, 'page']
  return Object.fromEntries(keys.flatMap(key =>
    typeof values[key] === 'string' && values[key] ? [[key, values[key]]] : [],
  ))
}

export const wardrobeBack = route => ({ path: '/wardrobe', query: wardrobeQuery(route.query) })

export function imageSearchLocation(route, reference = {}) {
  return { path: '/wardrobe/image-search', query: { ...wardrobeQuery(route.query), ...reference } }
}

export function itemQuery(values) {
  if (values.from === 'image-search') {
    const { referenceItem, referenceImage } = values
    return { ...wardrobeQuery(values), from: 'image-search', referenceItem, referenceImage }
  }
  return { ...wardrobeQuery(values), ...(values.from === 'insights' && { from: 'insights' }) }
}

export function itemBack(route) {
  if (route.query.from === 'image-search') {
    const { referenceItem, referenceImage } = route.query
    return imageSearchLocation(route, { referenceItem, referenceImage })
  }
  if (route.query.from === 'insights') return { path: '/wardrobe/insights', query: wardrobeQuery(route.query) }
  return wardrobeBack(route)
}

export function savedOutfitsBack(route, page = route.query.outfitPage, scene = route.query.outfitScene) {
  const query = wardrobeQuery(route.query)
  const number = typeof page === 'string' || typeof page === 'number' ? Number(page) : 1
  if (Number.isSafeInteger(number) && number > 1) query.outfitPage = String(number)
  if (typeof scene === 'string' && scene) query.outfitScene = scene
  return { path: '/wardrobe/outfits', query }
}

export function savedOutfitLocation(route, id = route.params.id) {
  return { path: '/wardrobe/outfits/' + encodeURIComponent(id), query: savedOutfitsBack(route).query }
}

export function returnToList(router, target) {
  const path = router.resolve(target).fullPath
  if (router.options.history.state.back === path) router.back()
  else return router.replace(target)
}
