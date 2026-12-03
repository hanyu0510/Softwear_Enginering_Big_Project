import { pageNumber, pageQuery } from './profile'

export function historyResultQuery(page) {
  return { from: 'history', ...(page > 1 && { historyPage: String(page) }) }
}

export function recommendationBack(route) {
  if (route.query.from !== 'history') return '/outfit'
  return { path: '/outfit/history', query: pageQuery(pageNumber(route.query.historyPage)) }
}
