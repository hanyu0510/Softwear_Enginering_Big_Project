<script setup>
import { computed, nextTick, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { describeError } from '../api/http'
import { fetchNotifications, readNotification } from '../api/profile'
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
const markingId = ref('')
const mutationError = ref('')
const { data, busy, error, run, cancel } = useRequest((signal, requested) =>
  fetchNotifications({ page: requested, pageSize }, signal),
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

function setPage(number) {
  mutationError.value = ''
  cancel()
  return router.replace({ path, query: pageQuery(number) })
}

async function load() {
  const requested = page.value
  const result = await run(requested)
  if (!result || route.path !== path || page.value !== requested) return
  const lastPage = Math.max(1, Math.ceil(result.total / result.pageSize))
  if (requested > lastPage) await setPage(lastPage)
}

watch(page, () => { if (route.path === path) load() }, { immediate: true })

async function mark(row, event) {
  if (row.is_read || markingId.value) return
  const item = event?.currentTarget?.closest('li')
  markingId.value = row.id
  mutationError.value = ''
  try {
    await readNotification(row.id)
    if (active) {
      await load()
      await nextTick()
      if (item?.isConnected) item.focus({ preventScroll: true })
    }
  } catch (problem) {
    if (active && problem.kind !== 'stale') mutationError.value = describeError(problem)
  } finally { markingId.value = '' }
}
</script>

<template>
  <section class="screen narrow">
    <header class="page-lead">
      <h1 class="display">消息通知</h1>
      <p v-if="data && !error" class="body-small muted" aria-live="polite">共 {{ data.unreadCount }} 条未读</p>
    </header>
    <StatusPanel v-if="busy && !data" title="正在读取通知" loading />
    <StatusPanel v-else-if="error" title="通知加载失败" :message="error" error retry @retry="load" />
    <template v-else-if="data?.list.length">
      <p v-if="mutationError" class="notice is-error wrap" role="alert">{{ mutationError }}。可以再次标记已读。</p>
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
              :to="postLocation(row.target_id, { source: 'notifications', profilePage: page, discussion: ['comment', 'reply'].includes(row.type) ? '1' : undefined })">查看帖子</RouterLink>
            <RouterLink v-else-if="row.target_type === 'user' && row.target_id" :to="publicUserLocation(row.target_id, route)" class="button secondary">查看主页</RouterLink>
            <AppButton v-if="!row.is_read" variant="quiet" :busy="markingId === row.id"
              :disabled="!!markingId || busy" @click="mark(row, $event)">标记已读</AppButton>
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
