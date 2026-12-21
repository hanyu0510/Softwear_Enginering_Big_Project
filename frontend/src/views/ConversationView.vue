<script setup>
import { usePostAccess } from '../composables/usePostAccess'
import AppIcon from '../components/AppIcon.vue'
import { computed, nextTick, onScopeDispose, ref, shallowRef } from 'vue'
import { onBeforeRouteLeave, useRoute } from 'vue-router'
import { postLocation } from '../router/community'
import { session } from '../api/session'
import { describeError } from '../api/http'
import {
  canShare,
  conversations,
  detail,
  messages,
  readMessages,
  sendMessage,
  setBlocked,
  uploadImage,
} from '../api/messages'
import AppImage from '../components/AppImage.vue'
import ConversationsView from './ConversationsView.vue'
import PrivateImage from '../components/PrivateImage.vue'
import AppSheet from '../components/AppSheet.vue'
import AppButton from '../components/AppButton.vue'

const route = useRoute()
const cid = route.params.cid
const controller = new AbortController()
const signal = controller.signal
const thread = ref(null)
const rows = shallowRef([])
const timeline = ref()
const newMessages = ref(false),
  failedFile = ref(null)
function jump() {
  endRestore()
  if (timeline.value) timeline.value.scrollTop = timeline.value.scrollHeight
  newMessages.value = false
}
// Keep the draft only in this signed-in session, never in the URL or browser history.
const resume = session.chatReturn?.cid === cid ? session.chatReturn : null
session.chatReturn = null
// Late-loading private images normally follow the bottom. On return they must
// instead preserve the original reading position until the user moves again.
const restoring = ref(!!resume)
function endRestore() {
  restoring.value = false
}
const text = ref(resume?.text || '')
onBeforeRouteLeave(to => {
  if (session.user && to.meta.post && to.query.returnTo === route.path) {
    session.chatReturn = { cid, text: text.value, top: timeline.value?.scrollTop ?? 0 }
  }
})
const more = ref(false)
const loading = ref(false)
const sending = ref(false)
const blocking = ref(false)
const confirming = ref(false)
const error = ref('')
const writeError = ref('')
const blockError = ref('')
const pending = ref(null)
const marked = new Set()
const locked = computed(() => sending.value || blocking.value || loading.value)
const restriction = computed(() => {
  const c = thread.value
  if (!c || !c.peerActive) return '对方账号暂不可接收私信'
  if (c.blocked && c.blockedByPeer) return '双方均已屏蔽，解除自己的屏蔽不会改变对方设置'
  if (c.blocked) return '你已屏蔽对方'
  if (c.blockedByPeer) return '对方已屏蔽你'
  return c.canSendText ? '' : '等待对方回复后才能继续发送'
})

let accessVersion = 0
usePostAccess(() => {
  accessVersion++
  rows.value = rows.value.map(row => row.post ? { ...row, post: null } : row)
  cursor = undefined
  sync()
})
function merge(list) {
  const bySeq = new Map(rows.value.map((m) => [m.seq, m]))
  for (const m of list) {
    bySeq.set(m.seq, m)
    if (pending.value && m.sender_id !== thread.value.peer.id && m.client_id === pending.value.clientId) {
      if (pending.value.kind === 'text') text.value = ''
      pending.value = null
      writeError.value = ''
    }
  }
  rows.value = [...bySeq.values()].sort((a, b) => a.seq - b.seq)
}

async function updateRead() {
  if (document.hidden || !thread.value.unreadCount) return
  const ids = rows.value
    .filter((m) => m.sender_id === thread.value.peer.id && !marked.has(m.id))
    .map((m) => m.id)
  for (let i = 0; i < ids.length && !document.hidden; i += 100) {
    const batch = ids.slice(i, i + 100)
    const result = await readMessages(cid, batch, signal)
    batch.forEach((id) => marked.add(id))
    thread.value.unreadCount = result.unreadCount
    if (session.dmUnread != null) session.dmUnread = Math.max(0, session.dmUnread - result.updatedCount)
  }
}

// Only advance this cursor from a server page. A send receipt can skip incoming messages.
let cursor
async function sync(older = false) {
  if (older) endRestore()
  if (locked.value || signal.aborted) return
  const version = accessVersion
  loading.value = true
  error.value = ''
  const box = timeline.value
  const stick = !box || box.scrollHeight - box.scrollTop - box.clientHeight < 48
  const height = box?.scrollHeight || 0
  try {
    thread.value = await detail(cid, signal)
    const first = cursor == null
    const query = older ? { beforeSeq: rows.value[0].seq } : first ? {} : { afterSeq: cursor }
    const result = await messages(cid, query, signal)
    if (signal.aborted || version !== accessVersion) return
    // Revalidate older shared cards by message page, never one post request per row.
    if (first && rows.value.length) {
      const earliest = rows.value[0].seq
      while (result.hasMore && result.list[0]?.seq > earliest) {
        const beforeSeq = result.list[0].seq
        const earlier = await messages(cid, { beforeSeq }, signal)
        if (signal.aborted || version !== accessVersion) return
        if (!earlier.list.length || earlier.list[0].seq >= beforeSeq) break
        result.list.unshift(...earlier.list)
        result.hasMore = earlier.hasMore
      }
    }
    if (first || older) more.value = result.hasMore
    if (!older) cursor = result.list.at(-1)?.seq ?? cursor ?? 0
    if (!first && !older && !stick && result.list.length) newMessages.value = true
    merge(result.list)
    await nextTick()
    if (signal.aborted) return
    if (first && restoring.value && timeline.value) timeline.value.scrollTop = resume.top
    else if (older && box) box.scrollTop += box.scrollHeight - height
    else if (stick && timeline.value) timeline.value.scrollTop = timeline.value.scrollHeight
    const before = thread.value.unreadCount
    await updateRead()
    if (before > 0 && !document.hidden) session.dmUnread = (await conversations(1, signal, 1)).unreadCount
  } catch (e) {
    if (!signal.aborted) error.value = describeError(e)
  } finally {
    loading.value = false
    if (version !== accessVersion && !signal.aborted) sync()
  }
}
async function submit(file) {
  endRestore()
  if (locked.value || restriction.value || (pending.value?.kind === 'image' && !canShare(thread.value)))
    return
  writeError.value = ''
  if (!pending.value && !file && (!text.value.trim() || Array.from(text.value.trim()).length > 2000)) {
    writeError.value = '请填写 1–2000 字的消息'
    return
  }
  if (file && (!canShare(thread.value) || file.size > 5 * 1024 * 1024)) {
    writeError.value = '请在双方互发文字后选择 5 MB 以内图片'
    return
  }
  failedFile.value = file || null
  sending.value = true
  try {
    if (!pending.value) {
      const body = file
        ? { kind: 'image', imageId: (await uploadImage(cid, file, signal)).imageId }
        : { kind: 'text', text: text.value.trim() }
      if (file && !body.imageId) throw Error('图片未上传成功，请重新选择')
      failedFile.value = null
      pending.value = { ...body, clientId: crypto.randomUUID() }
    }
    const result = await sendMessage(cid, pending.value, signal)
    if (!result?.id || result.client_id !== pending.value.clientId) throw Error('发送结果未知')
    if (!thread.value.accepted) thread.value.canSendText = false
    merge([result])
    await nextTick()
    if (timeline.value) timeline.value.scrollTop = timeline.value.scrollHeight
  } catch (e) {
    writeError.value = describeError(e)
  } finally {
    sending.value = false
  }
  await sync()
}
function followImage(height) {
  const box = timeline.value
  if (box && restoring.value) {
    box.scrollTop = resume.top
    return
  }
  if (box && box.scrollHeight - box.scrollTop - box.clientHeight < height + 48)
    box.scrollTop = box.scrollHeight
}
function choose(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (file) submit(file)
}
async function toggleBlock() {
  if (locked.value) return
  blocking.value = true
  blockError.value = ''
  try {
    await setBlocked(thread.value.peer.id, !thread.value.blocked, signal)
    thread.value.blocked = !thread.value.blocked
    confirming.value = false
    session.dmUnread = (await conversations(1, signal)).unreadCount
  } catch (e) {
    if (confirming.value) blockError.value = describeError(e)
    else writeError.value = '屏蔽设置已更新，会话列表刷新失败，请返回列表重试'
  } finally {
    blocking.value = false
  }
  await sync()
}
sync()
const timer = setInterval(() => {
  if (!document.hidden && !confirming.value) sync()
}, 10000)
onScopeDispose(() => {
  clearInterval(timer)
  controller.abort()
})
</script>
<template>
  <div class="screen inbox has-chat">
    <ConversationsView embedded />
    <section class="chat-pane">
      <header class="spread">
        <RouterLink class="text-button" to="/messages">返回私信</RouterLink>
        <button class="text-button" :disabled="locked" @click="sync()">
          {{ loading ? '同步中…' : '刷新' }}
        </button>
      </header>
      <p v-if="error" role="alert" class="notice is-error">
        {{ error }} <button class="text-button" @click="sync()">重试</button>
      </p>
      <template v-if="thread">
        <div class="spread">
          <div class="byline">
            <AppImage class="avatar medium" :path="thread.peer.avatar_url" />
            <strong class="wrap">{{ thread.peer.nickname }}</strong>
            <span class="meta">{{ thread.unreadCount }} 未读</span>
          </div>
          <button
            class="text-button"
            :disabled="locked"
            @click="$event => { blockError = ''; confirming = true }"
          >
            {{ thread.blocked ? '解除屏蔽' : '屏蔽对方' }}
          </button>
        </div>
        <p v-if="restriction" class="notice">{{ restriction }}</p>
        <p v-else-if="!thread.accepted" class="meta">双方互发文字后可继续聊天、发送图片及分享帖子。</p>
        <div ref="timeline" class="timeline" role="log" aria-label="聊天记录"
          :style="restoring ? { overflowAnchor: 'none' } : undefined"
          @wheel.passive="endRestore" @pointerdown="endRestore" @keydown="endRestore">
          <button v-if="more" class="text-button" :disabled="locked" @click="sync(true)">加载更早消息</button>
          <p v-if="!rows.length && !loading && !error" class="meta">发送第一条文字消息吧。</p>
          <article v-for="m in rows" :key="m.id" :class="{ mine: m.sender_id !== thread.peer.id }">
            <p v-if="m.kind === 'text'" class="wrap">{{ m.text }}</p>
            <PrivateImage v-else-if="m.kind === 'image'" :id="m.image_id" @ready="followImage" />
            <RouterLink
              v-else-if="m.post"
              class="text-button wrap"
              :to="postLocation(m.post.id, { returnTo: route.path })"
              >帖子 · {{ m.post.title }}</RouterLink
            >
            <p v-else>帖子不可见或暂时不可用</p>
            <time class="meta">{{ new Date(m.created_at).toLocaleString('zh-CN') }}</time>
          </article>
        </div>
        <p v-if="writeError" role="alert" class="notice is-error wrap">{{ writeError }}</p>
        <div v-if="pending && !sending" class="stack">
          <p class="meta">
            上次{{ pending.kind === 'image' ? '图片' : '文字' }}尚未确认。放弃重试不会撤回可能已送达的消息。
          </p>
          <div class="actions">
            <AppButton :disabled="locked || !!restriction" @click="submit()">重试发送</AppButton>
            <AppButton
              :disabled="locked"
              variant="quiet"
              @click="$event => { pending = null; writeError = '' }"
              >放弃重试</AppButton
            >
          </div>
        </div>
        <button v-if="newMessages" class="text-button" @click="jump">查看新消息 ↓</button>
        <p v-if="failedFile && sending" role="status">正在上传图片…</p>
        <button v-else-if="failedFile" class="text-button" :disabled="locked" @click="submit(failedFile)">
          重新上传图片
        </button>
        <form class="chat-input" @submit.prevent="submit()">
          <textarea
            class="control"
            v-model="text"
            rows="2"
            placeholder="输入私信"
            aria-label="输入私信"
            :disabled="!!restriction || !!pending || sending"
          ></textarea>
          <div class="spread">
            <label class="text-button" title="发送图片"
              ><AppIcon name="image" /><input
                class="file-input"
                aria-label="发送图片"
                type="file"
                accept="image/*"
                :disabled="locked || !!pending || !canShare(thread) || !!text"
                @change="choose"
            /></label>
            <AppButton
              type="submit"
              :busy="sending"
              :disabled="locked || !!restriction || !!pending || !text.trim()"
              >发送</AppButton
            >
          </div>
        </form>
        <AppSheet v-model="confirming" title="私信设置" :locked="blocking">
          <p>
            {{
              thread.blocked
                ? '解除后仍需遵守对方的屏蔽设置。'
                : '屏蔽后双方均无法新增消息，历史消息仍可查看。'
            }}
          </p>
          <p class="form-error">{{ blockError }}</p>
          <AppButton :busy="blocking" @click="toggleBlock">{{
            thread.blocked ? '确认解除屏蔽' : '确认屏蔽'
          }}</AppButton>
        </AppSheet>
      </template>
    </section>
  </div>
</template>
<style scoped>
.timeline {
  height: clamp(240px, 45dvh, 580px);
  overflow: auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px;
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
}
article {
  align-self: flex-start;
  max-width: 80%;
  background: white;
  padding: 10px 14px;
  border-radius: 15px 15px 15px 2px;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  flex: none;
}
.mine {
  align-self: flex-end;
  background: var(--oat);
  border-radius: 15px 15px 2px 15px;
}
time {
  display: block;
  margin-top: 5px;
  font-size: 11px;
}
</style>
