import { computed, reactive, shallowRef } from 'vue'
import { api, session } from './session'
import { stale } from './http'

const demos = new Set(['test@test.com', 'demo@yida.com'])
export const demoWardrobe = computed(() => demos.has(session.user?.email?.toLowerCase()))
export const ready = reactive({ single: '', batch: '', video: '' })
const reports = new Map()
let current
export const preparedFilm = shallowRef(null)
let loading

export function report(path, signal, force = false) {
  if (!demoWardrobe.value || !current || path.includes('?')) return api(path, { signal })
  const last = reports.get(path)
  if (!force && last?.revision === session.wardrobeRevision && last.until > Date.now()) return last.promise
  const entry = { revision: session.wardrobeRevision, until: Date.now() + 90000 }
  entry.promise = api(path, { signal: current.signal }).catch(error => {
    if (reports.get(path) === entry) reports.delete(path)
    throw error
  })
  reports.set(path, entry)
  return entry.promise
}

async function fetchFilm(signal, cache) {
  const info = await api('/wardrobe/recap?versioned=true', { method: 'POST', signal })
  if (info?.url !== '/api/v1/wardrobe/recap/video') throw Error('暂时无法打开短片，请稍后再试。')
  if (cache && info.version && preparedFilm.value?.version === info.version) return preparedFilm.value.blob
  const suffix = info.version ? '?version=' + encodeURIComponent(info.version) : ''
  const blob = await api('/wardrobe/recap/video' + suffix, { binary: 'video', signal })
  if (cache && !signal.aborted && info.version) preparedFilm.value = { ...info, blob }
  return blob
}

// Keep the Blob in memory only. Revalidate the current wardrobe before every replay.
export function wardrobeRecap(signal) {
  if (!demoWardrobe.value || !current) return fetchFilm(signal, false)
  if (loading && loading.revision === session.wardrobeRevision) return loading.promise
  const owner = current
  const job = { revision: session.wardrobeRevision }
  ready.video = 'pending'
  job.promise = fetchFilm(owner.signal, true).then(blob => {
    if (owner !== current || job !== loading) throw stale()
    ready.video = 'ready'
    return blob
  }).finally(() => {
    if (loading === job) {
      loading = null
      if (ready.video === 'pending') ready.video = ''
    }
  })
  loading = job
  return job.promise
}

export function warmWardrobe() {
  current?.abort()
  current = preparedFilm.value = loading = null
  reports.clear()
  ready.single = ready.batch = ready.video = ''
  if (!demoWardrobe.value || !session.token) return
  const controller = (current = new AbortController())
  const { signal } = controller
  // Run after login has finished updating the session. Never queue paid providers.
  setTimeout(async () => {
    if (signal.aborted) return
    for (const path of ['/wardrobe/insights', '/wardrobe/audit']) report(path, signal).catch(() => {})
    for (const kind of ['single', 'batch']) {
      ready[kind] = 'pending'
      const image = new Image()
      image.src = '/api/v1/wardrobe/examples/' + kind
    }
    for (const kind of ['single', 'batch']) {
      try {
        await api('/wardrobe/examples/' + kind + '/prepare', { method: 'POST', signal })
        if (signal.aborted) return
        ready[kind] = 'ready'
      } catch {
        if (signal.aborted) return
        ready[kind] = 'failed'
      }
    }
    // Do not run model loading and the first video render together on a laptop.
    if (!signal.aborted) wardrobeRecap(signal).catch(() => {})
  }, 300)
}
