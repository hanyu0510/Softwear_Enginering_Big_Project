import { reactive, watch } from 'vue'
import { session } from '../api/session'
import { knownRecommendationConditions } from './useRecommendationOperations'

const blank = () => ({
  sceneText: '', styleText: '', scope: 'owned',
  travel: false, destination: null, travelDate: null, travelWeather: true,
  dailyCity: null, dailyDate: null, dailyWeather: true, locks: [], resultId: '',
})
export const recommendationDraft = reactive(blank())

watch(() => session.viewerVersion, () => Object.assign(recommendationDraft, blank()), { flush: 'sync' })

export function loadRecommendationConditions(operation) {
  const body = operation.body
  Object.assign(recommendationDraft, {
    sceneText: body.sceneText,
    styleText: body.styleText,
    scope: body.wardrobeScope,
    travel: !!body.destination,
    destination: body.destination ? { ...body.destination, cityName: operation.cityName } : null,
    travelDate: body.travelDate || null,
    travelWeather: true,
    locks: (body.locked_items || []).map((item, index) => ({ ...item, name: operation.lockNames[index] || '指定衣物' })),
    resultId: operation.resultId || '',
  })
}

export function adjustRecommendation(result) {
  if (result.id === recommendationDraft.resultId) return
  const operation = knownRecommendationConditions(result.id)
  if (operation) {
    loadRecommendationConditions(operation)
    return
  }
  Object.assign(recommendationDraft, {
    sceneText: result.sceneText || '',
    styleText: result.styleText || '',
    scope: 'owned', travel: false, destination: null, travelDate: null, travelWeather: true, locks: [],
    resultId: result.id,
  })
}
