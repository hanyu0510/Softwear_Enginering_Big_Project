// Preserve server rank by first encounter, nesting only within a page.
export function commentThreads(list, expanded, focus) {
  const index = new Map(list.map(row => [row.id, row]))
  const groups = new Map()
  for (const entry of index.values()) {
    let root = entry
    const seen = new Set([root.id])
    while (index.has(root.parent_id) && !seen.has(root.parent_id)) {
      root = index.get(root.parent_id)
      seen.add(root.id)
    }
    if (!groups.has(root.id)) groups.set(root.id, { root, replies: [] })
    const group = groups.get(root.id)
    if (entry !== root) group.replies.push(entry)
    if (entry.id === focus) group.focused = true
  }
  const rows = []
  for (const { root, replies, focused } of groups.values()) {
    const open = expanded.has(root.id) || focused
    rows.push({ ...root, context: !!root.parent_id })
    const visible = open ? replies : replies.slice(0, 2)
    for (const entry of visible) rows.push({ ...entry, nested: true })
    if (replies.length > 2) {
      Object.assign(rows[rows.length - 1], {
        thread: root.id, focused, toggle: open ? '收起回复' : '展开另外 ' + (replies.length - 2) + ' 条回复',
      })
    }
  }
  return rows
}
