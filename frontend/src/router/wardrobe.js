import { pageNumber } from './profile'
import { historyResultQuery } from './recommendation'

export const wardrobeFilters = ['category', 'keyword', 'season', 'color']

export function wardrobeQuery(values) {
  const keys = values.mode === 'natural' ? ['mode', 'q', 'page'] : [...wardrobeFilters, 'page']
  return Object.fromEntries(keys.flatMap(key =>
    typeof values[key] === 'string' && values[key] ? [[key, values[key]]] : [],
  ))
}

export const wardrobeBack = route => ({ path: '/wardrobe', query: wardrobeQuery(route.query) })

export function wardrobeIntakeLocation(route, suffix = '', query = {}) {
  return { path: '/wardrobe/new' + suffix, query: { ...itemQuery(route.query), ...query } }
}

export function recognitionItemLocation(route, id) {
  return { path: '/wardrobe/recognition/' + encodeURIComponent(id), query: itemQuery(route.query) }
}

export const wishlistLocation = values => ({ path: '/wardrobe/wishlist', query: wardrobeQuery(values) })

export function wishlistItemLocation(values, id) {
  return {
    path: '/wardrobe/items/' + encodeURIComponent(id),
    query: { ...wardrobeQuery(values), from: 'wishlist' },
  }
}

export function imageSearchLocation(route, reference = {}) {
  return { path: '/wardrobe/image-search', query: { ...wardrobeQuery(route.query), ...reference } }
}

export function itemQuery(values) {
  if (values.from === 'image-search') {
    const { referenceItem, referenceImage } = values
    return { ...wardrobeQuery(values), from: 'image-search', referenceItem, referenceImage }
  }
  if (values.from === 'insights') return { ...insightsLocation(values, values.audit).query, from: 'insights' }
  if (values.from === 'wishlist') return { ...wardrobeQuery(values), from: 'wishlist' }
  if (values.from === 'recommendation' && typeof values.recommendationId === 'string' && values.recommendationId) {
    return { from: 'recommendation', recommendationId: values.recommendationId, historyPage: values.historyPage }
  }
  return wardrobeQuery(values)
}

export function insightsLocation(values, audit) {
  const query = wardrobeQuery(values)
  if (typeof audit === 'string' && audit) query.audit = audit
  return { path: '/wardrobe/insights', query }
}

export function insightItemLocation(values, id, edit = false) {
  return {
    path: '/wardrobe/items/' + encodeURIComponent(id) + (edit ? '/edit' : ''),
    query: { ...insightsLocation(values, values.audit).query, from: 'insights' },
  }
}

export function itemBack(route) {
  if (route.query.from === 'image-search') {
    const { referenceItem, referenceImage } = route.query
    return imageSearchLocation(route, { referenceItem, referenceImage })
  }
  if (route.query.from === 'insights') return insightsLocation(route.query, route.query.audit)
  if (route.query.from === 'wishlist') return wishlistLocation(route.query)
  if (route.query.from === 'recommendation' && typeof route.query.recommendationId === 'string' && route.query.recommendationId) {
    return {
      path: '/outfit/results/' + encodeURIComponent(route.query.recommendationId),
      query: route.query.historyPage ? historyResultQuery(pageNumber(route.query.historyPage)) : {},
    }
  }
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
