<script setup>
import { computed, nextTick, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { describeError } from '../api/http'
import { fetchNotifications, readNotification } from '../api/profile'
import { labelFor } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { postLocation } from '../router/community'
import { pageNumber, pageQuery } from '../router/profile'
import AppButton from '../components/AppButton.vue'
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
          <div>
            <div class="actions">
              <h2 class="section-title">{{ labelFor('notificationTypes', row.type) }}</h2>
              <span class="tag" :class="{ 'notification-unread': !row.is_read }">{{ row.is_read ? '已读' : '未读' }}</span>
            </div>
            <p class="body-small muted wrap">{{ row.from_user?.nickname || '未知发送者' }}</p>
            <time v-if="row.created_at" class="meta" :datetime="row.created_at">{{ localTime(row.created_at) }}</time>
          </div>
          <div class="actions notification-actions">
            <RouterLink v-if="row.target_type === 'post' && row.target_id" class="button secondary"
              :to="postLocation(row.target_id, { source: 'notifications', profilePage: page })">查看帖子</RouterLink>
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
