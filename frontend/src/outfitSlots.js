// Positions describe presentation only. Never reorder the server items used by save or feedback.
export function outfitSlots(keys, locked, previous = new Map()) {
  const slots = new Map()
  const used = new Set()
  for (const key of keys) {
    const slot = previous.get(key)
    if (
      locked.includes(key) &&
      Number.isInteger(slot) &&
      slot >= 0 &&
      slot < keys.length &&
      !used.has(slot)
    ) {
      slots.set(key, slot)
      used.add(slot)
    }
  }
  let next = 0
  for (const key of keys) {
    if (slots.has(key)) continue
    while (used.has(next)) next++
    slots.set(key, next++)
  }
  return slots
}
export function gridPosition(slot, count) {
  if (count === 1) return { gridColumn: '1 / span 2', gridRow: 1 }
  if (count === 3 || count === 5) {
    if (slot === 0) return { gridColumn: 1, gridRow: '1 / span 2' }
    if (slot <= 2) return { gridColumn: 2, gridRow: slot }
    return { gridColumn: slot - 2, gridRow: 3 }
  }
  const cols = count > 6 ? 3 : 2
  return { gridColumn: (slot % cols) + 1, gridRow: Math.floor(slot / cols) + 1 }
}

// Reserve the largest visual slots for clothing, never change the request order.
export function pieceRank(category) {
  const key = String(category || '').toLowerCase()
  if (/dress|outer|连衣|外套/.test(key)) return 0
  if (/top|bottom|上装|下装|裤|裙/.test(key)) return 1
  if (/shoe|bag|鞋|包/.test(key)) return 3
  if (/accessor|配饰/.test(key)) return 4
  return 2
}
