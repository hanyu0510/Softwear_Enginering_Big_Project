import { query } from './http'
import { api } from './session'

export const postPath = id => '/posts/' + encodeURIComponent(id)
export const fetchPost = (id, signal) => api(postPath(id), { signal })
export const publishPost = (body, signal) => api('/posts', { method: 'POST', body, signal })
export const editPost = (id, body) => api(postPath(id), { method: 'PATCH', body })
export const removePost = id => api(postPath(id), { method: 'DELETE' })
export const reportContent = body => api('/reports', { method: 'POST', body })
export const fetchComments = (id, options, signal) => api(postPath(id) + '/comments' + query(options), { signal })
export const addComment = (id, body) => api(postPath(id) + '/comments', { method: 'POST', body })
export const removeComment = id => api('/comments/' + encodeURIComponent(id), { method: 'DELETE' })

export function uploadPostImage(file, signal) {
  const body = new FormData()
  body.append('file', file)
  return api('/uploads/image', { method: 'POST', body, signal })
}

export const readPostUpload = (id, signal) =>
  api('/uploads/' + encodeURIComponent(id) + '?variant=thumb', { binary: true, signal })

export function fetchPosts({ q, page, pageSize, sort }, signal) {
  const path = q ? '/search' + query({ q, type: 'post', page, pageSize }) : '/posts' + query({ page, pageSize, sort })
  return api(path, { signal })
}
