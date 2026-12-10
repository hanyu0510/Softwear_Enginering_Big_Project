export const recommendationRequestStorageKey = 'yida.recommendation.operations'

export function clearRecommendationRequestStorage() {
  try {
    sessionStorage.removeItem(recommendationRequestStorageKey)
    sessionStorage.removeItem('yida.recommendation.pending')
  } catch { /* The active tab's recovery state is cleared independently. */ }
}
