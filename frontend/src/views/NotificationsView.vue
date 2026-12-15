<script setup>
import { computed, nextTick, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { describeError } from '../api/http'
import { fetchNotifications, readPage, readAll } from '../api/profile'
import { session } from '../api/session'
import { conversations } from '../api/messages'
import { labelFor } from '../api/wardrobe'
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
const pageSize = 8
const groups = { likes: '赞和收藏', follows: '新增关注', comments: '评论和回复' }
const group = computed(() => typeof route.query.group === 'string' && Object.hasOwn(groups, route.query.group) ? route.query.group : 'likes')
const markingId = ref('')
const { run: countDM, error: dmError } = useRequest(signal => conversations(1, signal, 1))
countDM().then(result => { if (result) session.dmUnread = result.unreadCount })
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
onScopeDispose(() => { active = false })

function localTime(value) {
  const date = new Date(value)
  return Number.isFinite(date.getTime()) ? timeFormat.format(date) : ''
}

function setPage(number, key = group.value) {
  if (number === page.value && key === group.value) return
  return router.replace({ path, query: { group: key, ...pageQuery(number) } })
}

async function load(autoRead = true) {
  const result = await run(page.value)
  if (!result || !active || route.path !== path) return
  session.interactionUnread = result.unreadCount
  const last = Math.max(1, Math.ceil(result.total / result.pageSize))
  if (page.value > last) return setPage(last)
  if (group.value === 'comments' || !autoRead) return
  await nextTick()
  if (!active || data.value !== result || document.hidden) return
  const ids = result.list.filter(row => !row.is_read).map(row => row.id)
  if (ids.length) await mark(ids)
}
watch([page, group], () => {
  if (route.path !== path) return
  cancel()
  mutationError.value = ''
  load()
}, { immediate: true })

async function mark(ids) {
  if (markingId.value) return
  markingId.value = ids ? 'page' : 'all'
  mutationError.value = ''
  try {
    const result = ids ? await readPage(ids) : await readAll()
    session.interactionUnread = result.unreadCount
    if (active) await load(false)
  } catch (problem) {
    if (active && problem.kind !== 'stale') mutationError.value = describeError(problem)
  } finally { markingId.value = '' }
}

function location(row) {
  const target = postLocation(row.target_id, { returnTo: route.fullPath, source: 'notifications',
    profilePage: page.value, discussion: group.value === 'comments' ? '1' : undefined })
  if (group.value === 'comments') {
    target.query.notice = row.id
    if (row.comment_id) target.query.commentId = row.comment_id
  }
  return target
}
function remember(row) {
  session.notificationTarget = group.value === 'comments' && !row.is_read
    ? { id: row.id, post: row.target_id, comment: row.comment_id || '' } : null
}
</script>

<template>
  <section class="screen narrow">
    <header class="page-lead">
      <h1 class="display">消息通知</h1>
      <p v-if="data && !error" class="body-small muted" aria-live="polite">共 {{ data.unreadCount }} 条未读</p>
      <div class="section spread">
        <RouterLink class="button secondary" to="/messages">私信 {{ session.dmUnread ?? '' }}</RouterLink>
        <AppButton variant="quiet" :busy="markingId === 'all'" :disabled="busy || !!markingId || !data?.unreadCount" @click="mark()">互动通知全部已读</AppButton>
      </div>
      <p v-if="dmError" class="meta">私信未读数暂不可用</p>
      <nav class="actions section" aria-label="互动分类">
        <button v-for="(label,key) in groups" :key="key" type="button" :class="['button',group === key ? 'primary' : 'secondary']"
          :aria-pressed="group === key" :disabled="!!markingId" @click="setPage(1,key)">{{ label }} {{ data?.unreadCounts?.[key] ?? '' }}</button>
      </nav>
    </header>
    <p v-if="mutationError" role="alert" class="notice is-error">{{ mutationError }} <button class="text-button" @click="load()">重新读取</button></p>
    <StatusPanel v-if="busy && !data" title="正在读取通知" loading />
    <StatusPanel v-else-if="error" title="通知加载失败" :message="error" error retry @retry="load()" />
    <template v-else-if="data?.list.length">
      <ul class="notification-list" :aria-busy="busy || undefined">
        <li v-for="row in data.list" :key="row.id" class="notification-row" tabindex="-1">
          <div class="notification-copy">
            <div class="actions">
              <span class="notification-icon"><AppIcon :name="notificationKinds[row.type]?.icon || 'bell'" /></span>
              <h2 class="section-title">{{ labelFor('notificationTypes', row.type) }}</h2>
              <span class="tag" :class="{ 'notification-unread': !row.is_read }">{{ row.is_read ? '已读' : '未读' }}</span>
            </div>
            <div class="body-small wrap notification-sender">
              <RouterLink v-if="row.from_user?.id" :to="publicUserLocation(row.from_user.id, route)" class="byline">
                <AppImage v-if="row.from_user.avatar_url" class="avatar" :path="row.from_user.avatar_url" />
                <span>{{ row.from_user.nickname }}</span>
              </RouterLink>
              <span v-else>发送者暂不可用</span>
              <span v-if="notificationKinds[row.type]">{{ notificationKinds[row.type].text }}</span>
            </div>
            <time v-if="row.created_at" class="meta" :datetime="row.created_at">{{ localTime(row.created_at) }}</time>
          </div>
          <div class="actions notification-actions">
            <RouterLink v-if="row.target_type === 'post' && row.target_id" class="button secondary"
              :to="location(row)" @click="remember(row)">查看帖子</RouterLink>
            <RouterLink v-else-if="row.target_type === 'user' && row.target_id" :to="publicUserLocation(row.target_id, route)" class="button secondary">查看主页</RouterLink>
          </div>
        </li>
      </ul>
      <nav v-if="data.total > data.pageSize" class="section spread" aria-label="通知分页">
        <AppButton variant="secondary" :disabled="page <= 1 || busy || !!markingId" @click="setPage(page - 1)">上一页</AppButton>
        <p class="meta">第 {{ page }} 页 · 共 {{ data.total }} 条</p>
        <AppButton variant="secondary" :disabled="page * data.pageSize >= data.total || busy || !!markingId" @click="setPage(page + 1)">下一页</AppButton>
      </nav>
    </template>
    <StatusPanel v-else-if="data?.total === 0" title="暂无消息通知" />
  </section>
</template>

<style scoped>
.notification-copy { min-width: 0; }
.notification-icon { display: grid; place-items: center; height: 34px; width: 34px; border-radius: 50%; color: var(--brand-pressed); background: var(--oat); }
.notification-sender { display: flex; align-items: center; flex-wrap: wrap; column-gap: 7px; margin: 5px 0; }
.notification-sender a { color: var(--brand-pressed); font-weight: 600; min-height: var(--touch); }
@media (max-width: 420px) {
  .notification-copy, .notification-actions { flex-basis: 100%; }
  .notification-actions > .button { flex: 1 1 auto; }
}
</style>
