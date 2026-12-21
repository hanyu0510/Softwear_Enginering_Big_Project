const base = '/outfit-demo/'
export const enabled = import.meta.env.DEV && import.meta.env.VITE_FITTING_FREE === '1'
async function request(path, signal, data) {
  const controller = new AbortController()
  const abort = () => controller.abort()
  if (signal.aborted) abort()
  signal.addEventListener('abort', abort)
  const timer = setTimeout(abort, 18000)
  try {
    const r = await fetch(base + path, {
      signal: controller.signal, credentials:'omit', referrerPolicy:'no-referrer', redirect:'error', cache:'no-store',
      ...(data && { method:'POST', headers:{ 'Content-Type':'application/json' }, body:JSON.stringify(data) }),
    })
    if (!r.ok) throw Error(String(r.status))
    return await r.json()
  } finally {
    clearTimeout(timer)
    signal.removeEventListener('abort', abort)
  }
}
const safe = d => d?.llmEnabled === false && d?.realisticEnabled === false
export const loadRoom = signal => Promise.all([
  request('api/demo/bootstrap', signal), request('pixel-catalog.json', signal),
])
export async function canRecommend(info, signal) {
  return enabled && safe(info) && safe(await request('api/demo/health', signal))
}
export async function recommend(info, signal, {sceneText, styleText, city, date, locks, includeAccessories}) {
  if (!await canRecommend(info, signal)) throw Error()
  return request('api/demo/recommend',signal,{sceneText, styleText, city, date, locks, includeAccessories})
}
