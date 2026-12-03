import { profilePostBack, postProfileQuery } from './profile'

export function communityQuery(values) {
  const q = typeof values.q === 'string' ? Array.from(values.q.trim()).slice(0, 50).join('') : ''
  return { ...(values.sort === 'newest' && { sort: 'newest' }), ...(q && { q }) }
}

export const communityBack = route => ({ path: '/home', query: communityQuery(route.query) })
export const postBack = route => profilePostBack(route.query) || communityBack(route)
export const postQuery = values => ({ ...communityQuery(values), ...postProfileQuery(values) })
export const postLocation = (id, values) => ({ path: '/posts/' + encodeURIComponent(id), query: postQuery(values) })
