import { api } from './session'
import { fetchWardrobeItems, itemPath } from './wardrobe'

const batchPath = id => '/ai/recognize/batch/' + encodeURIComponent(id)

export const fetchRecognitionQuota = signal => api('/ai/quota', { signal })
export const recognizeGarment = (fileId, batch, signal) => api(batch ? '/ai/recognize/batch' : '/ai/recognize', {
  method: 'POST', body: { imageFileId: fileId }, signal,
})
export const retryGarmentRecognition = (id, signal) =>
  api('/ai/retry/' + encodeURIComponent(id), { method: 'POST', signal })
export const fetchRecognitionBatch = (id, signal) => api(batchPath(id), { signal })
export const confirmRecognitionBatch = (id, candidates, signal) =>
  api(batchPath(id) + '/confirm', { method: 'POST', body: { candidates }, signal })
export const confirmRecognizedItem = (id, signal) => api(itemPath(id) + '/confirm', { method: 'POST', signal })
export const recognitionResponseUnknown = error => ['network', 'protocol', 'stale'].includes(error.kind) ||
  [408, 502, 504].includes(error.status) || (error.status >= 500 && !error.code)

// Single recognition creates an item before the model runs. The upload ID uniquely ties that record to this attempt.
export async function findRecognizedItem(fileId, signal) {
  const pageSize = 100
  for (let page = 1; ; page++) {
    const data = await fetchWardrobeItems({ page, pageSize }, signal)
    const match = data.list.find(item => item.imageFileId === fileId)
    if (match || !data.list.length || page * pageSize >= data.total) return match || null
  }
}
