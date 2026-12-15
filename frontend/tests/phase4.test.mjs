import test from 'node:test'
import assert from 'node:assert/strict'
import { passwordError } from '../src/api/validation.js'
import { query, send } from '../src/api/http.js'
import { canMergeDuplicate, canCleanupUpload } from '../src/wardrobeAuditAvailability.js'

test('新密码按 Unicode 码点计数，不规范化输入', () => {
  const unit = 'Zz2'
  for (const n of [8, 128]) assert.equal(passwordError(unit + '😀'.repeat(n-3)), '')
  for (const n of [7, 129]) assert.ok(passwordError(unit + '😀'.repeat(n-3)))
})
test('新密码排除全部空白和 FEFF，英文大小写与数字限 ASCII', () => {
  for (const space of [' ', '\t', '\n', '\u0085', '\u001c', '\ufeff', '\u3000', '\u00a0']) {
    assert.ok(passwordError('A1bcdefg' + space))
  }
  for (const value of ['Ａbcdefg1', 'Abcdefg１', 'ABCDEＦ1ｂ']) assert.ok(passwordError(value))
})
test('私信游标和收藏检索不会携带空参数', () => {
  assert.equal(query({ beforeSeq: undefined, afterSeq: 0 }), '?afterSeq=0')
  assert.equal(query({ keyword: 'A&B', page: 1 }), '?keyword=A%26B&page=1')
})
test('视频请求保留鉴权、拒绝重定向，且不能把 JSON 或图片当作 MP4', async t => {
  const token = crypto.randomUUID()
  let type = 'video/mp4'
  t.mock.method(globalThis, 'fetch', async (_, init) => {
    assert.equal(init.headers.get('Authorization'), 'Bearer ' + token)
    assert.equal(init.headers.get('Accept'), 'video/mp4')
    assert.equal(init.redirect, 'error')
    return new Response('test', { headers: { 'content-type': type } })
  })
  const get = () => send('/api/v1/wardrobe/recap/video', { token, binary:'video' })
  assert.equal((await get()).type, 'video/mp4')
  for (type of ['image/webp', 'application/json', 'text/html']) await assert.rejects(get(), { kind:'protocol' })
})
test('受保护图片拒绝空内容及未授权响应', async t => {
  let status = 200
  t.mock.method(globalThis, 'fetch', async () => new Response(null, { status, headers: { 'content-type':'image/webp' } }))
  const get = () => send('/api/v1/messages/images/example', { binary:true })
  await assert.rejects(get(), { kind:'protocol' })
  status = 403
  await assert.rejects(get(), { status:403 })
})
test('FE11 两个危险写入门控保持关闭', () => {
  assert.equal(canMergeDuplicate(), false)
  assert.equal(canCleanupUpload(), false)
})
