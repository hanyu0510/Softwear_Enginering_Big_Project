import { query } from './http'
import { api } from './session'

export const fetchProfile = signal => api('/me', { signal })
export const fetchInteractionStats = signal => api('/me/interaction-stats', { signal })
export const fetchProfilePosts = (section, options, signal) => api('/me/' + section + query(options), { signal })
export const fetchProfileConnections = (section, options, signal) => api('/me/' + section + query(options), { signal })
export const fetchNotifications = (options, signal) => api('/notifications' + query(options), { signal })
export const readNotification = id => api('/notifications/' + encodeURIComponent(id) + '/read', { method: 'PUT' })
export const patchProfile = body => api('/me', { method: 'PATCH', body })

export function uploadAvatarImage(file, signal) {
  const body = new FormData()
  body.append('file', file)
  return api('/uploads/image', { method: 'POST', body, signal })
}

export const privacyFields = { following_public: '关注', followers_public: '粉丝', favorites_public: '收藏', likes_public: '点赞' }
export const fetchPrivacy = signal => api('/me/privacy-settings', { signal })
export const savePrivacy = body => api('/me/privacy-settings', { method: 'PUT', body })
export const publicList = (id, section, options, signal) =>
  api('/users/' + encodeURIComponent(id) + '/' + section + query(options), { signal })
export const readPage = ids => api('/notifications/read', { method: 'PUT', body: { ids } })
export const readAll = () => api('/notifications/read-all', { method: 'PUT' })
