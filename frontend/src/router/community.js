export function communityQuery(values) {
  const q = typeof values.q === 'string' ? Array.from(values.q.trim()).slice(0, 50).join('') : ''
  return { ...(values.sort === 'newest' && { sort: 'newest' }), ...(q && { q }) }
}

export const communityBack = route => ({ path: '/home', query: communityQuery(route.query) })
export const postLocation = (id, values) => ({ path: '/posts/' + encodeURIComponent(id), query: communityQuery(values) })
