const browseTypes = { likes: ['like', 'bookmark'], follows: ['follow'] }

export function pageUnread(rows = [], group) {
  return rows.filter(row => !row.is_read && row.id &&
    (!group || browseTypes[group]?.includes(row.type))).map(row => row.id)
}

// Apply a successful receipt only to the page that initiated it.
export function applyRead(rows, counts, group, ids) {
  const selected = ids && new Set(ids)
  let changed = 0
  const list = rows.map(row => {
    if (row.is_read || (selected && !selected.has(row.id))) return row
    changed++
    return { ...row, is_read: true }
  })
  return {
    list,
    counts: ids ? { ...counts, [group]: Math.max(0, (counts[group] || 0) - changed) } : {},
  }
}
