import { reactive } from 'vue'
import { ApiError, invalidSession, query, send, stale } from './http'

const key = 'yida.admin.access'
const base = '/api/v1/admin'
export const adminSession = reactive({ token: sessionStorage.getItem(key) || '', expired: false })

export function clearAdminSession(expired = false) {
  sessionStorage.removeItem(key)
  adminSession.expired = expired
  adminSession.token = ''
}

const clearSession = clearAdminSession

export async function loginAdmin(username, password) {
  const data = await send(base + '/auth/login', {
    method: 'POST', body: { username, password }, credentials: 'omit',
  })
  if (!data?.token) throw new ApiError('protocol', '登录响应缺少管理员凭据')
  sessionStorage.setItem(key, data.token)
  adminSession.expired = false
  adminSession.token = data.token
}

async function request(path, options) {
  const token = adminSession.token
  try {
    const data = await send(base + path, { ...options, token, credentials: 'omit' })
    if (adminSession.token !== token) throw stale()
    return data
  } catch (error) {
    if (adminSession.token !== token) throw stale()
    const lacksAdminRole = error.code === 40301
    if (invalidSession(error) || lacksAdminRole) clearSession(true)
    throw error
  }
}

export async function logoutAdmin() {
  await request('/auth/logout', { method: 'POST' })
  clearSession()
}

export const getDashboard = signal => request('/dashboard', { signal })
export const listReports = (filters, signal) => request('/reports' + query(filters), { signal })
export const listActions = (filters, signal) => request('/actions' + query(filters), { signal })
export const listAuditLogs = (filters, signal) => request('/audit-logs' + query(filters), { signal })
export const decideReport = (id, decision, reason, resolveDuplicates = false) => request(
  '/reports/' + encodeURIComponent(id) + '/' + decision,
  { method: 'POST', body: { reason, resolveDuplicates } },
)

export const getReportedPost = (id, signal) => request('/reports/' + encodeURIComponent(id) + '/post', { signal })
export const getReportedImage = (id, imageId, signal) => request(
  '/reports/' + encodeURIComponent(id) + '/images/' + encodeURIComponent(imageId), { binary: true, signal },
)

export const listAdminPosts = (filters, signal) => request('/posts' + query(filters), { signal })
export const hideAdminPost = (id, reason) => request('/posts/' + encodeURIComponent(id) + '/hide', {
  method: 'POST', body: { reason },
})
export const restoreAdminPost = (id, reason) => request('/posts/' + encodeURIComponent(id) + '/restore', {
  method: 'POST', body: { reason },
})
export const featureAdminPost = (id, featured, reason = '') => request('/posts/' + encodeURIComponent(id) + '/feature', {
  method: 'POST', body: { featured, reason },
})
export const restoreAdminComment = (id, reason) => request('/comments/' + encodeURIComponent(id) + '/restore', {
  method: 'POST', body: { reason },
})

export const listAdminUsers = (filters, signal) => request('/users' + query(filters), { signal })
export const banAdminUser = (id, reason) => request('/users/' + encodeURIComponent(id) + '/ban', {
  method: 'POST', body: { reason },
})
export const unbanAdminUser = (id, reason) => request('/users/' + encodeURIComponent(id) + '/unban', {
  method: 'POST', body: { reason },
})

export const getAdminOperations = signal => request('/operations', { signal })
export const addFeaturedTag = tag => request('/featured-tags', { method: 'POST', body: { tag } })
export const deleteFeaturedTag = tag => request('/featured-tags/' + encodeURIComponent(tag), { method: 'DELETE' })

export const getAdminProfile = signal => request('/me', { signal })
export const listAdmins = (filters, signal) => request('/accounts' + query(filters), { signal })
export const createAdmin = (username, password, role = 'admin') => request('/accounts', {
  method: 'POST', body: { username, password, role },
})
export const updateAdminStatus = (id, status) => request('/accounts/' + encodeURIComponent(id) + '/status', {
  method: 'PATCH', body: { status },
})
export const resetAdminPassword = (id, newPassword) => request('/accounts/' + encodeURIComponent(id) + '/reset-password', {
  method: 'POST', body: { newPassword },
})
export const changeAdminPassword = (oldPassword, newPassword) => request('/me/change-password', {
  method: 'POST', body: { oldPassword, newPassword },
})
