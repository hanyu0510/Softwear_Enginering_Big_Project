<script setup>
import { usePostAccess } from '../composables/usePostAccess'
import { computed, nextTick, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { describeError } from '../api/http'
import { fetchProfileConnections, fetchNotifications, readPage, readAll } from '../api/profile'
import { applyRead, pageUnread } from '../noticeRead'
import { session } from '../api/session'
import { conversations } from '../api/messages'
import { fetchPost, fetchComments, fetchPublicUser } from '../api/community'
import FollowUserButton from '../components/FollowUserButton.vue'
import { useRequest } from '../composables/useRequest'
import { postLocation, publicUserLocation } from '../router/community'
import { pageNumber, pageQuery } from '../router/profile'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AppImage from '../components/AppImage.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const path = route.path
const page = computed(() => pageNumber(route.query.page))
const pageSize = 10
const saved = {}
const extra = ref({})
const counts = ref({})
let controller
const unread = computed(() => pageUnread(data.value?.list))
function switchTo(key) {
  saved[group.value] = { page: page.value, top: scrollY }
  setPage(saved[key]?.page || 1, key)
}
function noticePost(row) {
  if (row.target_type === 'post') return row.target_id
  return row.target_type === 'comment' && row.comment_id === row.target_id && row.post_id
}
async function enrich(rows) {
  controller?.abort()
  controller = new AbortController()
  const { signal } = controller,
    cache = new Map(),
    queue = [...rows]
  function once(key, fetcher) {
    if (!cache.has(key)) cache.set(key, fetcher())
    return cache.get(key)
  }
  extra.value = {}
  async function worker() {
    while (queue.length && !signal.aborted) {
      const r = queue.shift(),
        id = noticePost(r),
        info = {}
      try {
        if (r.type === 'follow' && r.from_user?.id) {
          // A past notification cannot prove a current follow. Only use a live match.
          const followers = await once('followers', () =>
            fetchProfileConnections('followers', { page: 1, pageSize: 20 }, signal).catch(() => null),
          )
          const match = followers?.list.find((person) => person.id === r.from_user.id)
          info.follower = !!match
          if (signal.aborted) return
          info.user = match || (await once(r.from_user.id, () => fetchPublicUser(r.from_user.id, signal)))
        }
        if (id) {
          const p = await once('post' + id, () => fetchPost(id, signal))
          info.thumb = p.images?.[0]?.thumb_url || p.image_urls?.[0]
          info.title = p.title
          if (r.comment_id) {
            const comments = await once('comment' + r.comment_id, () =>
              fetchComments(id, { page: 1, pageSize: 10, commentId: r.comment_id }, signal),
            )
            info.text = comments.list.find((c) => c.id === r.comment_id)?.text || '评论已不可用'
          }
        }
      } catch (e) {
        info.error = e.status === 404 ? '内容已失效' : '暂时无法读取'
      }
      if (!signal.aborted) extra.value[r.id] = info
    }
  }
  await Promise.all(Array.from({ length: 3 }, worker))
}
onScopeDispose(() => controller?.abort())
const groups = { comments: '评论和回复', likes: '赞和收藏', follows: '新增关注' }
const group = computed(() =>
  typeof route.query.group === 'string' && Object.hasOwn(groups, route.query.group)
    ? route.query.group
    : 'comments',
)
const markingId = ref('')
const { run: countDM, error: dmError } = useRequest((signal) => conversations(1, signal, 1))
countDM().then((result) => {
  if (result) session.dmUnread = result.unreadCount
})
const mutationError = ref('')
const { data, busy, error, run, cancel } = useRequest((signal, requested) =>
  fetchNotifications({ group: group.value, page: requested, pageSize }, signal),
)
const timeFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })
const notificationKinds = {
  like: { icon: 'heart', text: '赞了你的帖子' },
  bookmark: { icon: 'bookmark', text: '收藏了你的帖子' },
  comment: { icon: 'comment', text: '评论了你的帖子' },
  reply: { icon: 'reply', text: '回复了你的评论' },
  follow: { icon: 'user', text: '关注了你' },
}
let active = true
onScopeDispose(() => {
  active = false
})

function localTime(value) {
  const date = new Date(value)
  return Number.isFinite(date.getTime()) ? timeFormat.format(date) : ''
}

function setPage(number, key = group.value) {
  if (number === page.value && key === group.value) return
  return router.replace({ path, query: { group: key, ...pageQuery(number) } })
}

let revision = 0
let pendingRead
usePostAccess(() => { if (data.value) enrich(data.value.list) })
async function load(autoRead = true) {
  const current = ++revision
  if (pendingRead) await pendingRead
  if (!active || current !== revision || route.path !== path) return
  const result = await run(page.value)
  if (!result || !active || current !== revision || route.path !== path) return
  session.interactionUnread = result.unreadCount
  const last = Math.max(1, Math.ceil(result.total / result.pageSize))
  if (page.value > last) return setPage(last)
  counts.value = result.unreadCounts
  enrich(result.list)
  await nextTick()
  if (!autoRead || !active || current !== revision || result !== data.value) return
  window.scrollTo(0, saved[group.value]?.page === page.value ? saved[group.value].top : 0)
  if (group.value === 'comments') return
  // Wait for a paint. Never mark a page replaced before it could be seen.
  await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))
  if (!active || document.hidden || current !== revision || route.path !== path || result !== data.value) return
  const ids = pageUnread(result.list, group.value)
  if (ids.length) mark(ids, true)
}
watch(
  [page, group],
  () => {
    if (route.path !== path) return
    cancel()
    controller?.abort()
    mutationError.value = ''
    load()
  },
  { immediate: true },
)

function mark(ids, automatic = false) {
  if (pendingRead || busy.value) return
  const current = revision
  const key = group.value
  const viewer = session.viewerVersion
  markingId.value = automatic ? 'auto' : ids ? 'page' : 'all'
  mutationError.value = ''
  pendingRead = (ids ? readPage(ids) : readAll()).then(result => {
    if (viewer !== session.viewerVersion) return
    session.interactionUnread = result.unreadCount
    if (!active || current !== revision) return
    const updated = applyRead(data.value?.list || [], counts.value, key, ids)
    counts.value = updated.counts
    if (data.value) data.value = { ...data.value, list: updated.list }
  }).catch(problem => {
    if (active && current === revision && problem.kind !== 'stale') mutationError.value = describeError(problem)
  }).finally(() => {
    pendingRead = null
    markingId.value = ''
  })
}

function location(row) {
  const target = postLocation(noticePost(row), {
    returnTo: route.fullPath,
    source: 'notifications',
    profilePage: page.value,
    discussion: row.comment_id || group.value === 'comments' ? '1' : undefined,
  })
  if (row.comment_id || group.value === 'comments') {
    target.query.notice = row.id
    if (row.comment_id) target.query.commentId = row.comment_id
  }
  return target
}
function remember(row) {
  session.notificationTarget =
    group.value === 'comments' && !row.is_read
      ? { id: row.id, post: row.target_id, comment: row.comment_id || '' }
      : null
}
</script>

<template>
  <section class="screen notice-screen">
    <header class="spread">
      <h1 class="display">通知</h1>
      <div class="actions">
        <RouterLink to="/messages" class="text-button"><AppIcon name="dms" />私信</RouterLink>
        <button
          class="text-button"
          :disabled="busy || !!markingId || !session.interactionUnread"
          @click="mark()"
        >
          <AppIcon name="check" />全部已读
        </button>
      </div>
    </header>
    <div class="notice-paper">
      <div class="spread">
        <nav class="notice-tabs" aria-label="互动分类">
          <span :style="{ transform: 'translateX(' + 100 * Object.keys(groups).indexOf(group) + '%)' }" />
          <button
            v-for="(label, key) in groups"
            :key="key"
            :aria-pressed="key === group"
            :disabled="!!markingId && markingId !== 'auto'"
            @click="switchTo(key)"
          >
            {{ label }}<b v-if="counts[key]">{{ counts[key] > 99 ? '99+' : counts[key] }}</b>
          </button>
        </nav>
        <button class="text-button" :disabled="!unread.length || busy || !!markingId" @click="mark(unread)">
          本页已读
        </button>
      </div>
      <p v-if="mutationError" role="alert" class="notice is-error">{{ mutationError }}</p>
      <p v-if="dmError" class="meta">私信未读暂不可用</p>
      <StatusPanel v-if="busy" title="正在读取通知" loading />
      <StatusPanel v-else-if="error" title="通知加载失败" :message="error" error retry @retry="load()" />
      <template v-else-if="data?.list.length">
        <ul class="events" :key="group + page">
          <li v-for="row in data.list" :key="row.id">
            <RouterLink
              v-if="row.from_user?.id"
              class="event-face"
              :class="{ unread: !row.is_read }"
              :to="publicUserLocation(row.from_user.id, route)"
              ><AppImage
                class="avatar"
                :path="row.from_user.avatar_url"
                :alt="row.from_user.nickname" /></RouterLink
            ><AppIcon v-else name="user" />
            <div>
              <RouterLink v-if="row.from_user?.id" :to="publicUserLocation(row.from_user.id, route)"
                ><strong>{{ row.from_user.nickname }}</strong></RouterLink
              ><span v-else>发送者暂不可用</span>
              <span class="meta">
                {{ row.target_type === 'comment' && row.type === 'like' ? '赞了你的评论' : notificationKinds[row.type]?.text }} · {{ localTime(row.created_at) }}</span
              >
              <p v-if="extra[row.id]?.error" class="meta">{{ extra[row.id].error }}</p>
              <p v-else-if="extra[row.id]?.text">{{ extra[row.id].text }}</p>
              <div class="actions">
                <RouterLink
                  v-if="noticePost(row)"
                  :to="location(row)"
                  @click="remember(row)"
                  class="text-button"
                  >{{ group === 'comments' ? '查看并回复' : row.target_type === 'comment' ? '查看评论' : '查看帖子' }}</RouterLink
                >
                <button
                  v-if="!row.is_read"
                  :disabled="!!markingId"
                  class="text-button"
                  @click="mark([row.id])"
                >
                  标为已读
                </button>
              </div>
            </div>
            <FollowUserButton
              v-if="extra[row.id]?.user"
              :user="extra[row.id].user"
              :follower="extra[row.id].follower"
              :refresh="() => load(false)"
            />
            <RouterLink v-else-if="extra[row.id]?.thumb" :to="location(row)" @click="remember(row)"
              ><AppImage class="event-image" :path="extra[row.id].thumb" :alt="extra[row.id].title"
            /></RouterLink>
          </li>
        </ul>
        <nav v-if="data.total > data.pageSize" class="section spread" aria-label="通知分页">
          <AppButton
            variant="secondary"
            :disabled="page <= 1 || busy || (!!markingId && markingId !== 'auto')"
            @click="setPage(page - 1)"
            >上一页</AppButton
          >
          <p class="meta">第 {{ page }} 页 · 共 {{ data.total }} 条</p>
          <AppButton
            variant="secondary"
            :disabled="page * data.pageSize >= data.total || busy || (!!markingId && markingId !== 'auto')"
            @click="setPage(page + 1)"
            >下一页</AppButton
          >
        </nav>
      </template>
      <StatusPanel v-else-if="data?.total === 0" title="暂无消息通知" />
    </div>
  </section>
</template>
