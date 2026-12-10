import { computed } from 'vue'
import { fetchRecognitionQuota } from '../api/wardrobeRecognition'
import { useRequest } from './useRequest'

export function useRecognitionQuota() {
  const request = useRequest(fetchRecognitionQuota)
  const state = computed(() => {
    if (request.busy.value) return 'loading'
    if (request.error.value || !request.data.value) return 'unknown'
    if (request.data.value.provider === 'mock') return 'mock'
    if (!request.data.value.liveEnabled) return 'unavailable'
    return request.data.value.remainingToday > 0 ? 'available' : 'exhausted'
  })
  const canRecognize = computed(() => ['mock', 'available'].includes(state.value))
  request.run()
  return { ...request, state, canRecognize }
}
