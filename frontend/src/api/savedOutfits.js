import { query } from './http'
import { api } from './session'

const collection = '/saved-outfits'
const detail = id => collection + '/' + encodeURIComponent(id)

export const fetchSavedOutfits = (options, signal) => api(collection + query(options), { signal })
export const fetchSavedOutfit = (id, signal) => api(detail(id), { signal })
export const removeSavedOutfit = id => api(detail(id), { method: 'DELETE' })
export const updateSavedOutfit = (id, body, signal) => api(detail(id), { method: 'PATCH', body, signal })

export function saveOutfit({ name, itemIds, sceneTags, sourceType, sourceId }, signal) {
  return api(collection, { method: 'POST', body: { name, itemIds, sceneTags, sourceType, sourceId }, signal })
}
