import { shallowRef, watch } from 'vue'
import { describeError } from '../api/http'
import { submitRecommendationRequest } from '../api/recommendation'
import { clearRecommendationRequestStorage, recommendationRequestStorageKey as storageKey } from '../api/recommendationRequestStorage'
import { session } from '../api/session'
import { recommendationDateRange } from '../recommendationConditions'

const operations = shallowRef([])
const attempts = new Map()
let viewerId

export const isRecommendationBusy = record => ['generating', 'recovering'].includes(record.status)
export const isRecommendationUnresolved = record => ['unknown', 'processing'].includes(record.status) || isRecommendationBusy(record)
export const recommendationOperations = (originId = '') => operations.value.filter(record => record.originId === originId)

export function knownRecommendationConditions(id) {
  const completed = operations.value.find(record => record.resultId === id)
  let initial = completed
  const seen = new Set()
  while (initial?.originId && !seen.has(initial.resultId)) {
    seen.add(initial.resultId)
    initial = operations.value.find(record => record.resultId === initial.originId)
  }
  if (!initial || initial.originId) return null
  return {
    ...initial, resultId: id,
    body: { ...initial.body, locked_items: completed.body.locked_items },
    lockNames: completed.lockNames,
    lockCategories: completed.lockCategories,
  }
}

function clearOperations() {
  for (const attempt of attempts.values()) attempt.abort()
  attempts.clear()
  viewerId = undefined
  operations.value = []
  clearRecommendationRequestStorage()
}

watch(() => session.viewerVersion, clearOperations, { flush: 'sync' })
watch(() => session.user?.id, id => {
  if (id === viewerId) return
  if (viewerId || !id) clearOperations()
  if (!id) return
  viewerId = id
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) || 'null')
    if (saved?.viewerId !== id) {
      sessionStorage.removeItem(storageKey)
      return
    }
    if (!Array.isArray(saved.operations)) return
    operations.value = saved.operations
      .filter(record => record?.key && typeof record.originId === 'string' && record.body)
      .map(record => isRecommendationBusy(record) ? { ...record, status: 'unknown' } : record)
  } catch { /* A missing or unreadable record cannot be recovered. */ }
}, { immediate: true, flush: 'sync' })

function persist() {
  if (!viewerId) return
  try { sessionStorage.setItem(storageKey, JSON.stringify({ viewerId, operations: operations.value })) }
  catch { /* The current tab can still recover from the in-memory snapshot. */ }
}

function update(record, patch) {
  const current = { ...record, ...patch }
  operations.value = operations.value.map(entry => entry.key === record.key ? current : entry)
  persist()
  return current
}

export function hasMatchingRecommendationRequest(originId, body) {
  return recommendationOperations(originId).some(record =>
    isRecommendationUnresolved(record) && !recoveryRestriction(record) && JSON.stringify(record.body) === JSON.stringify(body),
  )
}

export function recoveryRestriction(record) {
  if (!record.originId && !record.body.destination && recommendationDateRange().today !== record.day) {
    return '原日常请求已跨日，暂无法按原日期恢复。可以查看推荐历史，或按今天的条件开始新的搭配。'
  }
  return ''
}

function failureState(error) {
  if (error.code === 40902) return { status: 'processing' }
  if (error.code === 40903) return { status: 'conflict' }
  if (['uncertain', 'stale'].includes(error.kind) || error.status >= 500 && (!error.code || error.code === 50001)) {
    return { status: 'unknown' }
  }
  return { status: 'failed', message: describeError(error) }
}

async function send(record, recovering) {
  const owner = viewerId
  const controller = new AbortController()
  attempts.set(record.key, controller)
  const current = update(record, { status: recovering ? 'recovering' : 'generating', message: '' })
  try {
    const result = await submitRecommendationRequest(current, controller.signal)
    if (viewerId === owner && !controller.signal.aborted) {
      return update(current, { status: 'success', resultId: result.id })
    }
  } catch (error) {
    if (viewerId === owner && !controller.signal.aborted) update(current, failureState(error))
  } finally {
    attempts.delete(record.key)
  }
  return null
}

export function startRecommendation(body, { originId = '', cityName = '', lockNames = [], lockCategories = [] } = {}) {
  if (!viewerId || recommendationOperations(originId).some(isRecommendationBusy) ||
      hasMatchingRecommendationRequest(originId, body)) return null
  const record = {
    key: crypto.randomUUID(),
    originId,
    body: JSON.parse(JSON.stringify(body)),
    day: recommendationDateRange().today,
    cityName,
    lockNames: [...lockNames],
    lockCategories: [...lockCategories],
  }
  operations.value = [record, ...operations.value.filter(entry =>
    entry.originId !== originId || isRecommendationUnresolved(entry),
  )]
  return send(record, false)
}

export function recoverRecommendation(key) {
  const record = operations.value.find(entry => entry.key === key)
  if (!viewerId || !record || !['unknown', 'processing'].includes(record.status) || recoveryRestriction(record) ||
      recommendationOperations(record.originId).some(isRecommendationBusy)) return null
  return send(record, true)
}
