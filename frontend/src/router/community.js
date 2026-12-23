import { profilePostBack, postProfileQuery } from './profile'

export function communityQuery(values) {
  const q = typeof values.q === 'string' ? Array.from(values.q.trim()).slice(0, 50).join('') : ''
  const tag = typeof values.tag === 'string' ? Array.from(values.tag.trim()).slice(0, 20).join('') : ''
  return {
    ...(values.sort === 'newest' && { sort: 'newest' }),
    ...(['featured', 'following'].includes(values.scope) && { scope: values.scope }),
    ...(tag && { tag }),
    ...(q && { q, ...(values.type === 'user' && { type: 'user' }) }),
  }
}

function localReturn(value) {
  return typeof value === 'string' && /^\/(home|messages\/[\w-]+|posts\/[\w-]+|users\/[\w-]+|profile(?:\/(following|followers|notifications|posts|likes|favorites))?)(?:\?|$)/.test(value)
    ? value : undefined
}

export const publicUserBack = route => localReturn(route.query.returnTo) || '/home'
export const publicUserLocation = (id, route) => ({
  path: '/users/' + encodeURIComponent(id),
  query: { returnTo: localReturn(route.fullPath) },
})
export const communityBack = route => ({ path: '/home', query: communityQuery(route.query) })
export const postBack = route => localReturn(route.query.returnTo) || profilePostBack(route.query) || communityBack(route)
export const postQuery = values => ({
  ...communityQuery(values), ...postProfileQuery(values),
  ...(localReturn(values.returnTo) && { returnTo: localReturn(values.returnTo) }),
  ...(values.discussion === '1' && { discussion: '1' }),
})
export const postLocation = (id, values) => ({ path: '/posts/' + encodeURIComponent(id), query: postQuery(values) })
