import { watch } from 'vue'
import { session } from '../api/session'

const key = 'yida.wardrobe.recognition'
const drafts = new Map()

watch(
  () => session.viewerVersion,
  () => {
    drafts.clear()
    try {
      sessionStorage.removeItem(key)
    } catch {
      /* The current tab can still use memory. */
    }
  },
  { flush: 'sync' },
)

function stored() {
  try {
    const data = JSON.parse(sessionStorage.getItem(key) || 'null')
    return data?.viewer === session.user?.id ? data.entries : {}
  } catch {
    return {}
  }
}

export function recognitionDraft(mode) {
  const viewer = session.user?.id
  if (!viewer) return null
  const memory = drafts.get(mode)
  return memory?.viewer === viewer ? memory.entry : stored()[mode] || null
}

export function rememberRecognitionDraft(mode, entry, viewer = session.user?.id) {
  if (!viewer || viewer !== session.user?.id) return
  drafts.set(mode, { viewer, entry })
  try {
    const entries = stored()
    if (mode === 'photo-queue') {
      // Files stay in memory. Keep issued upload and batch IDs for same-tab recovery.
      const jobs = entry?.jobs?.filter((job) => job.upload).map(({ file, ...job }) => job) || []
      if (jobs.length) entries[mode] = { jobs }
      else delete entries[mode]
    } else if (entry?.upload || entry?.confirming) {
      const { file, ...record } = entry
      entries[mode] = record
    } else delete entries[mode]
    sessionStorage.setItem(key, JSON.stringify({ viewer, entries }))
  } catch {
    /* The current tab can still use memory. */
  }
}
