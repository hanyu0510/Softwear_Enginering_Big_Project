import { reactive, watch } from 'vue'
import { session } from '../api/session'

const blank = () => ({ sceneText: '', styleText: '', uncertain: false })
export const recommendationDraft = reactive(blank())

watch(() => session.viewerVersion, () => Object.assign(recommendationDraft, blank()), { flush: 'sync' })
