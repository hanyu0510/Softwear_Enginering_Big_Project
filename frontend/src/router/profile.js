export const profilePostTitles = { posts: '我的帖子', likes: '我的点赞', favorites: '我的收藏' }

export function pageNumber(value) {
  const number = typeof value === 'string' || typeof value === 'number' ? Number(value) : 1
  return Number.isSafeInteger(number) && number > 0 ? number : 1
}

export const pageQuery = number => number > 1 ? { page: String(number) } : {}

export function postProfileQuery(values) {
  const source = values.source
  if (typeof source !== 'string' || (!Object.hasOwn(profilePostTitles, source) && source !== 'notifications')) return {}
  const page = pageNumber(values.profilePage)
  return { source, ...(page > 1 && { profilePage: String(page) }) }
}

export function profilePostBack(values) {
  const { source, profilePage } = postProfileQuery(values)
  if (source) return { path: '/profile/' + source, query: pageQuery(pageNumber(profilePage)) }
}
