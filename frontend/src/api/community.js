import { query } from './http'
import { api } from './session'

export const postPath = id => '/posts/' + encodeURIComponent(id)
export const fetchPost = (id, signal) => api(postPath(id), { signal })
export const publishPost = (body, signal) => api('/posts', { method: 'POST', body, signal })
export const editPost = (id, body, signal) => api(postPath(id), { method: 'PATCH', body, signal })
export const removePost = id => api(postPath(id), { method: 'DELETE' })
export const reportContent = body => api('/reports', { method: 'POST', body })
export const fetchComments = (id, options, signal) => api(postPath(id) + '/comments' + query(options), { signal })
export const addComment = (id, body) => api(postPath(id) + '/comments', { method: 'POST', body })
export const setCommentLike = (id, liked) =>
  api('/comments/' + encodeURIComponent(id) + '/like', { method: 'POST', body: { liked } })
export const removeComment = id => api('/comments/' + encodeURIComponent(id), { method: 'DELETE' })
export const postWriteUncertain = problem => ['network', 'protocol'].includes(problem.kind) ||
  problem.status === 408 || problem.status >= 500

export function uploadPostImage(file, signal) {
  const body = new FormData()
  body.append('file', file)
  return api('/uploads/image', { method: 'POST', body, signal })
}

export const readPostUpload = (id, signal) =>
  api('/uploads/' + encodeURIComponent(id) + '?variant=thumb', { binary: true, signal })

export function fetchPosts({ q, type = 'post', page, pageSize, sort, scope, tag, authorId, featured }, signal) {
  const path = q ? '/search' + query({ q, type, page, pageSize }) : '/posts' + query({ page, pageSize, sort, scope, tag, authorId, ...(featured && { featured: true }) })
  return api(path, { signal })
}

export const fetchPublicUser = (id, signal) => api('/users/' + encodeURIComponent(id), { signal })
export const setUserFollow = (id, following) => api('/users/' + encodeURIComponent(id) + '/follow', {
  method: following ? 'POST' : 'DELETE',
})
