import { api, session } from './session'
import { ApiError, query } from './http'

export const itemPath = id => '/items/' + encodeURIComponent(id)
export const fetchItem = (id, signal) => api(itemPath(id), { signal })
export const fetchWardrobeItems = (filters, signal) => api('/items' + query(filters), { signal })
export const patchWardrobeItems = (items, signal) => api('/items/batch', { method: 'PATCH', body: { items }, signal })
export const searchWardrobeByImage = (reference, signal) =>
  api('/wardrobe/search/image', { method: 'POST', body: { ...reference, limit: 20 }, signal })
export const replaceItemImage = (id, imageFileId, signal) =>
  api(itemPath(id) + '/replace-image', { method: 'POST', body: { imageFileId }, signal })
export const searchWardrobe = (body, signal) => api('/wardrobe/search/natural', { method: 'POST', body, signal })
export const fetchWardrobeInsights = signal => api('/wardrobe/insights', { signal })
export const fetchWardrobeAudit = signal => api('/wardrobe/audit', { signal })
export const ignoreWardrobeDuplicate = (leftItemId, rightItemId) =>
  api('/wardrobe/duplicates/ignore', { method: 'POST', body: { leftItemId, rightItemId } })
export const mergeWardrobeDuplicate = (keepItemId, removeItemId) =>
  api('/wardrobe/duplicates/merge', { method: 'POST', body: { keepItemId, removeItemId } })
export const cleanupWardrobeUploads = fileIds =>
  api('/wardrobe/orphans/cleanup', { method: 'POST', body: { fileIds } })

const wishPath = id => '/wish-items/' + encodeURIComponent(id)
export const fetchWishlist = signal => api('/wish-items', { signal })
export const addWishlistItem = sourceItemId =>
  api('/wish-items', { method: 'POST', body: { source_item_id: sourceItemId } })
export const removeWishlistItem = id => api(wishPath(id), { method: 'DELETE' })
export const copyWishlistItem = id => api(wishPath(id) + '/copy-to-wardrobe', { method: 'POST' })

export async function uploadItemImage(file, signal) {
  const body = new FormData()
  body.append('file', file)
  const result = await api('/uploads/image', { method: 'POST', body, signal })
  if (!result?.fileId) throw new ApiError('protocol', '未收到照片上传编号')
  return result
}

export async function ownsItem(item, signal) {
  // Only the owner can read non-public or unconfirmed items.
  if (item.visibility === 'private' || (item.verify_status && item.verify_status !== 'confirmed')) return true

  // Public details omit the owner ID. Only /items is scoped to the viewer.
  const pageSize = 100
  for (let page = 1; ; page++) {
    const inventory = await api('/items' + query({ category: item.category, page, pageSize }), { signal })
    if (inventory.list.some(entry => entry.id === item.id)) return true
    if (!inventory.list.length || page * pageSize >= inventory.total) return false
  }
}

const colorGroupLabels = new Map([
  ['white', '白色'], ['black', '黑色'], ['gray', '灰色'], ['beige', '米色'],
  ['brown', '棕色'], ['blue', '蓝色'], ['red', '红色'], ['pink', '粉色'],
  ['green', '绿色'], ['yellow', '黄色'], ['purple', '紫色'],
])

export function labelFor(key, value) {
  const label = session.dictionary?.[key]?.find(entry => entry.value === value)?.label
  return label || (key === 'colors' && colorGroupLabels.get(value)) || value || '未设置'
}

export async function prepareImage(file) {
  const formats = ['image/jpeg', 'image/png', 'image/webp']
  if (!formats.includes(file.type)) throw new Error('请选择 JPEG、PNG 或 WebP 图片')
  if (file.size > 30 * 1024 * 1024) throw new Error('请选择 30 MB 以内的原图')
  const bitmap = await createImageBitmap(file).catch(() => { throw new Error('无法读取这张图片，请重新选择') })
  try {
    const scale = Math.min(1, 1400 / Math.max(bitmap.width, bitmap.height))
    if (scale === 1 && file.size < 700 * 1024) return file
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(bitmap.width * scale))
    canvas.height = Math.max(1, Math.round(bitmap.height * scale))
    const drawing = canvas.getContext('2d', { alpha: false })
    drawing.fillStyle = '#fff'
    drawing.fillRect(0, 0, canvas.width, canvas.height)
    drawing.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.85))
    if (!blob || blob.size > 10 * 1024 * 1024) throw new Error('压缩后图片仍过大，请换一张照片')
    return new File([blob], 'garment.jpg', { type: 'image/jpeg' })
  } finally { bitmap.close() }
}

export async function wardrobeRecap(signal) {
  const result = await api('/wardrobe/recap', { method: 'POST', signal })
  if (result?.url !== '/api/v1/wardrobe/recap/video') throw Error('未收到有效的衣橱短片地址')
  return api('/wardrobe/recap/video', { binary: 'video', signal })
}
