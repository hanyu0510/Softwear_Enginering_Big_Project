import { api } from './session'
import { query } from './http'

const root = '/messages/conversations'
const path = cid => root + '/' + encodeURIComponent(cid)
export const chatPath = cid => '/messages/' + encodeURIComponent(cid)
export const openConversation = userId => api(root, { method: 'POST', body: { userId } })
export const conversations = (page, signal, pageSize = 12) => api(root + query({ page, pageSize }), { signal })
export const detail = (cid, signal) => api(path(cid), { signal })
export const messages = (cid, cursor, signal) => api(path(cid) + '/messages' + query({ pageSize: 30, ...cursor }), { signal })
export const sendMessage = (cid, body, signal) => api(path(cid) + '/messages', { method: 'POST', body, signal })
export const readMessages = (cid, ids, signal) => api(path(cid) + '/read', { method: 'PUT', body: { ids }, signal })
export const setBlocked = (uid, blocked, signal) =>
  api('/messages/blocks/' + encodeURIComponent(uid), { method: blocked ? 'PUT' : 'DELETE', signal })
export function uploadImage(cid, file, signal) {
  const body = new FormData()
  body.append('file', file)
  return api(path(cid) + '/images', { method: 'POST', body, signal })
}
export const privateImage = (id, signal) => api('/messages/images/' + encodeURIComponent(id), { binary: true, signal })
export const canShare = c => c?.accepted && c.peerActive && !c.blocked && !c.blockedByPeer && c.canSendText
export function summary(message) {
  if (!message) return '尚无消息'
  if (message.kind === 'image') return '[图片]'
  if (message.kind === 'post') return message.post ? '[帖子] ' + message.post.title : '帖子已不可用'
  return message.text
}
