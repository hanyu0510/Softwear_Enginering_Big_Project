import { after, test } from 'node:test'
import assert from 'node:assert/strict'
import { createServer } from 'vite'
import { audienceOf, restrictedLabel } from '../src/postVisibility.js'
import { commentThreads } from '../src/commentThreads.js'

// Exercise the actual API wrappers without starting a listener or using an account.
const server = await createServer({
  configFile: false,
  envDir: false,
  server: { middlewareMode: true, hmr: false, watch: null },
  optimizeDeps: { noDiscovery: true },
})
const storage = Object.getOwnPropertyDescriptor(globalThis, 'sessionStorage')
Object.defineProperty(globalThis, 'sessionStorage', { configurable: true, value: { getItem: () => null } })
const originalFetch = globalThis.fetch
after(async () => {
  globalThis.fetch = originalFetch
  if (storage) Object.defineProperty(globalThis, 'sessionStorage', storage)
  else delete globalThis.sessionStorage
  await server.close()
})
const community = await server.ssrLoadModule('/src/api/community.js')
const profile = await server.ssrLoadModule('/src/api/profile.js')
const calls = []
globalThis.fetch = async (path, options) => {
  calls.push({ url: new URL(path, 'http://localhost'), body: JSON.parse(options.body || 'null'), method: options.method })
  return Response.json({ code: 0, data: {} })
}

test('三种排序保留服务端分页、目标和主题顺序', async () => {
  for (const sort of ['oldest', 'hot', 'newest']) {
    await community.fetchComments('a', { page: 2, sort, commentId: 'c' })
    assert.deepEqual(Object.fromEntries(calls.at(-1).url.searchParams), { page: '2', sort, commentId: 'c' })
  }
  const list = [{ id: 'c', parent_id: 'a' }, { id: 'b' }, { id: 'a' }]
  assert.deepEqual(commentThreads(list, new Set()).map(x => x.id), ['a', 'c', 'b'])
})

test('评论点赞及取消均发送布尔值', async () => {
  for (const liked of [true, false]) {
    await community.setCommentLike('r', liked)
    const { method, url, body } = calls.at(-1)
    assert.equal(method, 'POST')
    assert.equal(url.pathname, '/api/v1/comments/r/like')
    assert.deepEqual(body, { liked })
  }
})

test('仅精选传 true，作者标识按原长保留', async () => {
  const authorId = 'a'.repeat(34)
  for (const featured of [true, false, undefined]) {
    await community.fetchPosts({ featured, authorId })
    const params = calls.at(-1).url.searchParams
    assert.equal(params.get('featured'), featured ? 'true' : null)
    assert.equal(params.get('authorId'), authorId)
  }
})

test('帖子范围未知不回退公开，非公开范围有标识', async () => {
  assert.equal(audienceOf(undefined), undefined)
  assert.equal(restrictedLabel('public'), '')
  for (const visibility of ['private', 'mutual']) {
    assert.ok(restrictedLabel(visibility))
    await community.editPost('p', { visibility })
    assert.deepEqual(calls.at(-1).body, { visibility })
  }
})

test('点赞隐私独立于其余三项', async () => {
  const flags = { following_public: true, followers_public: false, favorites_public: true, likes_public: false }
  assert.deepEqual(Object.keys(profile.privacyFields).sort(), Object.keys(flags).sort())
  await profile.savePrivacy(flags)
  assert.deepEqual(calls.at(-1).body, flags)
  await profile.publicList('u', 'likes', { page: 1 })
  assert.equal(calls.at(-1).url.pathname, '/api/v1/users/u/likes')
})
