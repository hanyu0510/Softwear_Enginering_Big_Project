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
    const lacksAdminRole = error.code === 40301 && !options.method
    if (invalidSession(error) || lacksAdminRole) clearSession(true)
    throw error
  }
}

export async function logoutAdmin() {
  await request('/auth/logout', { method: 'POST' })
  clearSession()
}

export const listReports = (filters, signal) => request('/reports' + query(filters), { signal })
export const listActions = (filters, signal) => request('/actions' + query(filters), { signal })
export const decideReport = (id, decision, reason) => request('/reports/' + encodeURIComponent(id) + '/' + decision, {
  method: 'POST', body: { reason },
})

export const getReportedPost = (id, signal) => request('/reports/' + encodeURIComponent(id) + '/post', { signal })
export const getReportedImage = (id, imageId, signal) => request(
  '/reports/' + encodeURIComponent(id) + '/images/' + encodeURIComponent(imageId), { binary: true, signal },
)

export const getAdminProfile = signal => request('/me', { signal })
export const listAdmins = (filters, signal) => request('/accounts' + query(filters), { signal })
export const createAdmin = (username, password, role = 'admin') => request('/accounts', {
  method: 'POST', body: { username, password, role },
})
export const updateAdminStatus = (id, status) => request('/accounts/' + encodeURIComponent(id) + '/status', {
  method: 'PATCH', body: { status },
})
export const changeAdminPassword = (oldPassword, newPassword) => request('/me/change-password', {
  method: 'POST', body: { oldPassword, newPassword },
})
