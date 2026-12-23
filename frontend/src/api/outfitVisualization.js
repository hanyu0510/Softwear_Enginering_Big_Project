import { creationStyles } from '../visualization'
import { api } from './session'
import { query } from './http'

const collection = '/outfit/visualizations'
const detail = id => collection + '/' + encodeURIComponent(id)

export const createVisualization = (body, key, signal) => {
  if (!creationStyles.includes(body.style)) throw Error('此风格不能新建任务')
  return api(collection, {
    method: 'POST', body, headers: { 'Idempotency-Key': key }, signal,
  })
}
export const fetchVisualization = (id, signal) => api(detail(id), { signal })
export const fetchCurrentVisualizations = (plan, signal) =>
  api(collection + '/current' + query({
    recommendationId: plan.id, recommendationVersion: plan.recommendationVersion,
  }), { signal })
export const fetchVisualizationHistory = (page, pageSize, signal) =>
  api(collection + query({ page, pageSize }), { signal })
export const composeVisualization = (id, signal) =>
  api(detail(id) + '/compose', { method: 'POST', signal })
