export const audiences = [
  { value: 'public', icon: 'globe', name: '公开可见', hint: '所有用户及游客均可查看' },
  { value: 'mutual', icon: 'friends', name: '互关好友可见', hint: '仅你和互相关注的用户可查看' },
  { value: 'private', icon: 'lock', name: '仅自己可见', hint: '只有你可以查看' },
]

export const audienceOf = value => audiences.find(option => option.value === value)
export const restrictedLabel = value => value === 'public' ? '' : audienceOf(value)?.name || ''
