import { ApiError, query } from './http'
import { api } from './session'
import { fetchSavedOutfits } from './savedOutfits'

const collection = '/recommendations'
const path = id => collection + '/' + encodeURIComponent(id)

export const searchRecommendationCities = (keyword, signal) => api('/cities' + query({ keyword }), { signal })
export const fetchRecommendationWeather = (cityId, date, signal) => api('/weather' + query({ cityId, date }), { signal })
export const parseScene = (body, signal) => api('/recommend/scene-parse', { method: 'POST', body, signal })
export const fetchRecommendation = (id, signal) => api(path(id), { signal })
export const fetchRecommendationHistory = (options, signal) => api(collection + query(options), { signal })
export const submitRecommendationFeedback = (id, body, signal) => api(path(id) + '/feedback', { method: 'PUT', body, signal })
export function submitRecommendationRequest({ originId, body, key }, signal) {
  const destination = originId ? path(originId) + '/regenerate' : collection
  return write(request => api(destination, {
    method: 'POST', body, signal: request, headers: { 'Idempotency-Key': key },
  }), signal)
}

export async function write(request, signal) {
  const timeout = AbortSignal.timeout(20_000)
  try {
    const result = await request(AbortSignal.any([signal, timeout]))
    if (!result?.id) throw new ApiError('protocol', '未收到结果编号')
    return result
  } catch (problem) {
    if (!signal.aborted && (timeout.aborted || ['network', 'protocol'].includes(problem.kind)
      || [408, 502, 504].includes(problem.status) || problem.code === 40902
      || problem.status >= 500 && (!problem.code || problem.code === 50001))) {
      throw new ApiError('uncertain', '暂时无法确认提交结果', problem)
    }
    throw problem
  }
}

export async function fetchRecommendationInventory(items, signal) {
  const wanted = new Set(items.filter(item => item.source === 'owned' && item.available !== false).map(item => item.id))
  const byId = new Map()
  let hasConfirmed = false
  const pageSize = 100
  for (let page = 1; ; page++) {
    const data = await api('/items' + query({ page, pageSize }), { signal })
    for (const item of data.list) {
      if (item.verify_status !== 'confirmed') continue
      hasConfirmed = true
      if (wanted.delete(item.id)) byId.set(item.id, item)
    }
    if ((!wanted.size && hasConfirmed) || !data.list.length || page * pageSize >= data.total) {
      return { byId, hasConfirmed }
    }
  }
}

export async function findSavedRecommendation(id, signal) {
  const pageSize = 100
  for (let page = 1; ; page++) {
    const data = await fetchSavedOutfits({ page, pageSize }, signal)
    const match = data.list.find(outfit => outfit.sourceType === 'recommendation' && outfit.sourceId === id)
    if (match || !data.list.length || data.page * data.pageSize >= data.total) return match || null
  }
}
