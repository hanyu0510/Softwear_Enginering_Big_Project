import { reactive, watch } from 'vue'
import { session } from '../api/session'

const blank = () => ({
  sceneText: '', styleText: '', uncertain: false, scope: 'owned',
  travel: false, destination: null, travelDate: '', locks: [], resultId: '',
})
export const recommendationDraft = reactive(blank())

watch(() => session.viewerVersion, () => Object.assign(recommendationDraft, blank()), { flush: 'sync' })

export function adjustRecommendation(result) {
  if (result.id === recommendationDraft.resultId) return
  Object.assign(recommendationDraft, blank(), {
    sceneText: result.sceneText || '',
    styleText: result.styleText || '',
    uncertain: recommendationDraft.uncertain,
    resultId: result.id,
  })
}
