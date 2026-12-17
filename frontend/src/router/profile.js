export const profilePostTitles = { posts: '我的帖子', likes: '我的点赞', favorites: '我的收藏' }
export const profileKeywordLimit = 100

export function pageNumber(value) {
  const number = typeof value === 'string' || typeof value === 'number' ? Number(value) : 1
  return Number.isSafeInteger(number) && number > 0 ? number : 1
}

export const pageQuery = number => number > 1 ? { page: String(number) } : {}

export function profileKeyword(value) {
  return typeof value === 'string' ? Array.from(value.trim()).slice(0, profileKeywordLimit).join('') : ''
}

export function profileListQuery(page, value) {
  const keyword = profileKeyword(value)
  return { ...pageQuery(page), ...(keyword && { keyword }) }
}

export function postProfileQuery(values) {
  const source = values.source
  if (typeof source !== 'string' || (!Object.hasOwn(profilePostTitles, source) && source !== 'notifications')) return {}
  const page = pageNumber(values.profilePage)
  const keyword = source === 'notifications' ? '' : profileKeyword(values.profileKeyword)
  return { source, ...(page > 1 && { profilePage: String(page) }), ...(keyword && { profileKeyword: keyword }) }
}

export function profileLocation(section, page = 1, keyword = '') {
  const tab = Object.hasOwn(profilePostTitles, section) ? section : 'posts'
  return { path: '/profile', query: { ...(tab !== 'posts' && { tab }), ...profileListQuery(pageNumber(page), keyword) } }
}

export function profilePostBack(values) {
  const { source, profilePage, profileKeyword: keyword } = postProfileQuery(values)
  if (source === 'notifications') return { path: '/profile/notifications', query: pageQuery(pageNumber(profilePage)) }
  if (source) return profileLocation(source, profilePage, keyword)
}
