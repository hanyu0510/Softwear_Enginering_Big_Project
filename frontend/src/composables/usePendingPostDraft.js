import { computed, shallowRef, watch } from 'vue'
import { session } from '../api/session'

const retained = shallowRef(null)
const belongsToViewer = () => retained.value && !!session.user?.id
  && retained.value.owner === session.user.id && retained.value.viewer === session.viewerVersion

export const hasPendingPostDraft = computed(() => !!belongsToViewer())

export function discardPendingPostDraft() {
  retained.value?.state.images.forEach(photo => URL.revokeObjectURL(photo.url))
  retained.value = null
}

export function retainPendingPostDraft(state) {
  discardPendingPostDraft()
  retained.value = { owner: session.user?.id, viewer: session.viewerVersion, state }
}

export function takePendingPostDraft() {
  if (!belongsToViewer()) return null
  const { state } = retained.value
  retained.value = null
  return state
}

watch(() => session.viewerVersion, discardPendingPostDraft, { flush: 'sync' })
