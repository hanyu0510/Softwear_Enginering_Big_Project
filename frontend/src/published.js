const pad = n => String(n).padStart(2, '0')

// ISO timestamps with offsets are converted to the viewer's local calendar.
// Treat unzoned date-times as local, without inventing a server offset.
export function publicationTime(value, now = new Date()) {
  if (typeof value !== 'string') return ''
  const parts = /^(\d{4})-(\d{2})-(\d{2})[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?$/.exec(value)
  if (!parts) return ''
  const [, year, month, day] = parts
  const date = new Date(value.replace(' ', 'T'))
  if (!Number.isFinite(+date) || +day > new Date(+year, +month, 0).getDate()) return ''
  const minutes = Math.floor((now - date) / 60000)
  if (minutes >= -1 && minutes < 1) return '刚刚'
  if (minutes >= 1 && minutes < 60) return minutes + '分钟前'
  if (minutes >= 60 && date.toDateString() === now.toDateString()) return Math.floor(minutes / 60) + '小时前'
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  if (date.toDateString() === yesterday.toDateString()) return '昨天 ' + pad(date.getHours()) + ':' + pad(date.getMinutes())
  return (date.getFullYear() === now.getFullYear() ? '' : date.getFullYear() + '年') +
    pad(date.getMonth() + 1) + '月' + pad(date.getDate()) + '日'
}
