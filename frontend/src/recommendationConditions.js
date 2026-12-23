const chinaCalendar = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Shanghai', calendar: 'gregory', year: 'numeric', month: '2-digit', day: '2-digit',
})

export const recommendationLockLimit = 5
export const manualWeatherIcons = { 晴天: 'sun', 阴天: 'cloud', 下雨: 'cloud-rain', 下雪: 'snowflake' }
export const recommendationItemKey = item => item.source + ':' + item.id
export const recommendationSourceLabel = source => ({ owned: '我的衣橱', wish: '心愿衣橱' })[source] || '来源未提供'
export const recommendationModeLabel = status => ({ rule_based: '规则推荐', generated: '智能推荐' })[status]

const dateFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })
export function recommendationCreatedAt(value) {
  const timestamp = Date.parse(value)
  return Number.isFinite(timestamp) ? dateFormat.format(timestamp) : ''
}

export function recommendationPreviewItems(items) {
  return items.map(item => ({
    itemId: recommendationItemKey(item), available: item.available === true,
    current: { image_url: item.imageUrl, name: item.name },
  }))
}

export function recommendationDateRange(now = new Date()) {
  const parts = Object.fromEntries(chinaCalendar.formatToParts(now).map(({ type, value }) => [type, value]))
  const today = [parts.year, parts.month, parts.day].join('-')
  // Add calendar days to the backend's China date, independent of the browser's local timezone.
  const end = new Date(Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day) + 14))
  return { today, latest: end.toISOString().slice(0, 10) }
}

export function recommendationRequest(draft, today = recommendationDateRange().today) {
  const body = {
    sceneText: draft.sceneText.trim(),
    styleText: draft.styleText.trim(),
    wardrobeScope: draft.scope,
  }
  if (draft.manualWeather) {
    body.manualWeather = draft.manualWeather
  } else if (draft.destination?.cityId) {
    body.destination = { cityId: draft.destination.cityId }
    body.travelDate = draft.travelDate ?? today
  }
  if (draft.locks.length) body.locked_items = draft.locks.map(({ source, id }) => ({ source, id }))
  if (draft.includeAccessories === false) body.include_accessories = false
  return body
}
