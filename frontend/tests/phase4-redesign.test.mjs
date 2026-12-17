import { test } from 'node:test'
import assert from 'node:assert/strict'
import { outfitSlots, gridPosition } from '../src/outfitSlots.js'

test('the grid accommodates one to twelve garments without collisions or overflow', () => {
  for (let n = 1; n <= 12; n++) {
    const occupied = new Set()
    for (let i = 0; i < n; i++) {
      const { gridColumn, gridRow } = gridPosition(i, n)
      const x = parseInt(gridColumn),
        y = parseInt(gridRow)
      assert(x >= 1 && x <= (n > 6 ? 3 : 2))
      assert(y >= 1 && y <= Math.ceil(n / (n > 6 ? 3 : 2)))
      const cells = [[x, y]]
      if (typeof gridRow === 'string') cells.push([x, y + 1])
      if (typeof gridColumn === 'string') cells.push([x + 1, y])
      for (const coord of cells) {
        assert(!occupied.has(coord.join()))
        occupied.add(coord.join())
      }
    }
  }
})
test('regeneration reserves locked slots independently of order, source and same-id pairs', () => {
  const keys = Object.freeze(['owned:1', 'wish:1', 'owned:2', 'owned:3'])
  const old = new Map([
    ['owned:1', 2],
    ['wish:1', 0],
    ['owned:2', 3],
  ])
  const slots = outfitSlots(keys, ['owned:1', 'wish:1'], old)
  assert.deepEqual(
    keys.map((k) => slots.get(k)),
    [2, 0, 1, 3],
  )
  assert.equal(old.get('owned:2'), 3)
})
test('shorter or stale results drop invalid, duplicate and absent slots', () => {
  const keys = ['w', 'x', 'y', 'z']
  const slots = outfitSlots(
    keys,
    keys,
    new Map([
      ['w', 1],
      ['x', 1],
      ['y', 999],
      ['z', -1],
      ['gone', 0],
    ]),
  )
  assert.deepEqual(
    keys.map((k) => slots.get(k)),
    [1, 0, 2, 3],
  )
  assert(!slots.has('gone'))
})
