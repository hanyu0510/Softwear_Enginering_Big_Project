import { ApiError, query } from './http'
import { api, session } from './session'
import { fetchSavedOutfits } from './savedOutfits'

const collection = '/recommendations'
const path = id => collection + '/' + encodeURIComponent(id)

export const searchRecommendationCities = (keyword, signal) => api('/cities' + query({ keyword }), { signal })
export const fetchRecommendationWeather = (cityId, date, signal) => api('/weather' + query({ cityId, date }), { signal })
export const parseScene = (body, signal) => api('/recommend/scene-parse', { method: 'POST', body, signal })
export const fetchRecommendation = (id, signal) => api(path(id), { signal })
export const fetchRecommendationHistory = (options, signal) => api(collection + query(options), { signal })
export const fetchRecentRecommendations = signal => fetchRecommendationHistory({ page: 1, pageSize: 5 }, signal)
export const submitRecommendationFeedback = (id, body, signal) => api(path(id) + '/feedback', { method: 'PUT', body, signal })
const pendingKey = 'yida.recommendation.pending'
function requestKey(operation, body) {
  const signature = JSON.stringify([session.user?.id, operation, body])
  let pending
  try { pending = JSON.parse(sessionStorage.getItem(pendingKey) || 'null') } catch { pending = null }
  if (pending?.signature === signature && pending.key) return pending.key
  const key = crypto.randomUUID()
  sessionStorage.setItem(pendingKey, JSON.stringify({ signature, key }))
  return key
}
function clearRequestKey(key) {
  try {
    if (JSON.parse(sessionStorage.getItem(pendingKey) || 'null')?.key === key) sessionStorage.removeItem(pendingKey)
  } catch { sessionStorage.removeItem(pendingKey) }
}
async function keyedWrite(operation, body, signal) {
  const key = requestKey(operation, body)
  try {
    const result = await write(request => api(operation, { method: 'POST', body, signal: request,
      headers: { 'Idempotency-Key': key } }), signal)
    clearRequestKey(key)
    return result
  } catch (error) {
    if (!['uncertain', 'stale'].includes(error.kind)) clearRequestKey(key)
    throw error
  }
}
export const generateRecommendation = (body, signal) => keyedWrite(collection, body, signal)
export const regenerateRecommendation = (id, locked_items, signal) =>
  keyedWrite(path(id) + '/regenerate', { locked_items }, signal)

export async function write(request, signal) {
  const timeout = AbortSignal.timeout(20_000)
  try {
    const result = await request(AbortSignal.any([signal, timeout]))
    if (!result?.id) throw new ApiError('protocol', '未收到结果编号')
    return result
  } catch (problem) {
    if (!signal.aborted && (timeout.aborted || ['network', 'protocol'].includes(problem.kind)
      || [408, 502, 504].includes(problem.status) || problem.code === 40902)) {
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
