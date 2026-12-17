import { test } from 'node:test'
import assert from 'node:assert/strict'
import { publicationTime } from '../src/published.js'
import { pageUnread, applyRead } from '../src/noticeRead.js'
import { taskFailure } from '../src/visualization.js'

test('publication time follows local calendar and exact minute boundaries', () => {
  const now = new Date(2026, 11, 17, 12, 30)
  const ago = seconds => new Date(+now - seconds * 1000).toISOString()
  assert.equal(publicationTime(ago(59), now), '刚刚')
  assert.equal(publicationTime(ago(60), now), '1分钟前')
  assert.equal(publicationTime(ago(3599), now), '59分钟前')
  assert.equal(publicationTime(ago(3600), now), '1小时前')
  assert.equal(publicationTime('2026-12-16T16:03:00', now), '昨天 16:03')
  assert.equal(publicationTime('2026-01-02T15:10:00', now), '01月02日')
  assert.equal(publicationTime('2025-12-01T13:10:00', now), '2025年12月01日')
})

test('offsets, fractional ISO seconds, midnight and invalid data', () => {
  const now = new Date('2026-01-01T00:01:00+08:00')
  assert.equal(publicationTime('2025-12-31T15:59:00.000000Z', now), '2分钟前')
  assert.equal(publicationTime('2025-12-31T23:59:00+08:00', now), '2分钟前')
  assert.equal(publicationTime('2025-12-31T21:10:00', new Date(2026, 0, 1, 1)), '昨天 21:10')
  for (const value of [null, undefined, '', 0, 'not a date', '2026-02-30T09:00:00Z', '2026-14-01T05:31:00']) {
    assert.equal(publicationTime(value, now), '')
  }
})

const rows = ['like', 'bookmark', 'follow', 'reply', 'comment', 'like'].map((type, id) => ({
  id: String(id), type, is_read: id === 5,
}))
test('automatic read is limited to unread IDs of the visible non-comment group', () => {
  assert.deepEqual(pageUnread(rows, 'likes'), ['0', '1'])
  assert.deepEqual(pageUnread(rows.slice(0, 1), 'likes'), ['0'])
  assert.deepEqual(pageUnread(rows, 'follows'), ['2'])
  assert.deepEqual(pageUnread(rows, 'comments'), [])
  assert.deepEqual(pageUnread(rows), ['0', '1', '2', '3', '4'])
})
test('read receipt preserves other groups, other pages and prior read state', () => {
  const counts = { likes: 3, follows: 1, comments: 2 }
  const first = applyRead(rows, counts, 'likes', ['0', '1', '5'])
  assert.deepEqual(first.counts, { likes: 1, follows: 1, comments: 2 })
  assert.deepEqual(pageUnread(first.list), ['2', '3', '4'])
  assert.deepEqual(applyRead(first.list, first.counts, 'likes', ['0']).counts, first.counts)
  assert.equal(rows[0].is_read, false)
  assert.deepEqual(pageUnread(applyRead(rows, counts, 'likes').list), [])
})
test('provider configuration and uncertain outcomes give distinct guidance', () => {
  const failure = code => taskFailure({ error: { code } })
  assert.match(failure('PROVIDER_NOT_CONFIGURED'), /单品拼贴/)
  for (const code of ['PROVIDER_TIMEOUT', 'INTERRUPTED']) assert.match(failure(code), /不会自动重试/)
})
