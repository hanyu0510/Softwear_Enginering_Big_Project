import { reactive, watch } from 'vue'
import { session } from '../api/session'
import { knownRecommendationConditions } from './useRecommendationOperations'

const blank = () => ({
  sceneText: '', styleText: '', scope: 'owned',
  destination: null, travelDate: null, manualWeather: '',
  locks: [], resultId: '', includeAccessories: true,
})
export const recommendationDraft = reactive(blank())

watch(() => session.viewerVersion, () => Object.assign(recommendationDraft, blank()), { flush: 'sync' })

export function loadRecommendationConditions(operation) {
  const body = operation.body
  Object.assign(recommendationDraft, {
    sceneText: body.sceneText,
    styleText: body.styleText,
    scope: body.wardrobeScope,
    includeAccessories: body.include_accessories !== false,
    destination: body.destination ? { ...body.destination, cityName: operation.cityName } : null,
    travelDate: body.travelDate || null,
    manualWeather: body.manualWeather || '',
    locks: (body.locked_items || []).map((item, index) => ({
      ...item, name: operation.lockNames[index] || '指定衣物', category: operation.lockCategories?.[index],
    })),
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
    scope: 'owned',
    destination: result.destinationCity?.cityId ? result.destinationCity : null,
    travelDate: result.destinationCity?.date || null,
    locks: [],
    manualWeather: result.weather?.source === 'manual' ? result.weather.condition : '',
    includeAccessories: result.includeAccessories !== false,
    resultId: result.id,
  })
}
