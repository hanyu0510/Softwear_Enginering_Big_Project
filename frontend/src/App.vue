<script setup>
import { computed, provide, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { adminSession } from './api/admin'
import { fetchNotifications } from './api/profile'
import { conversations } from './api/messages'
import { session } from './api/session'
import { warmWardrobe } from './api/wardrobeWarmup'
import { feedback } from './composables/useFeedback'
import StatusPanel from './components/StatusPanel.vue'

import UserNavigation from './components/UserNavigation.vue'
import { defineAsyncComponent } from 'vue'
import './community.css'
import './studio.css'
import './members.css'
import './closet.css'
import './stylist.css'
const HomeView = defineAsyncComponent(() => import('./views/HomeView.vue'))
import './user.css'
const router = useRouter()
const route = useRoute()
watch([() => session.user?.id, () => session.user?.email, () => session.epoch], warmWardrobe, { immediate: true })
const main = ref()
const folded = ref(false)
try {
  folded.value = localStorage.getItem('yida.rail') === 'folded'
} catch {}
watch(folded, (value) => {
  try {
    localStorage.setItem('yida.rail', value ? 'folded' : 'open')
  } catch {}
})
const overlay = computed(() => route.meta.account || route.meta.post)
const home = computed(() => route.path === '/home')
const feedQuery = ref({})
const feed = ref()
const resumeFeed = ref()
provide('updateFeed', (id, patch) => feed.value?.updatePost(id, patch))
watch(
  () => route.fullPath,
  () => {
    if (home.value) feedQuery.value = route.query
    else if (
      route.meta.account &&
      typeof route.query.next === 'string' &&
      route.query.next.startsWith('/home?')
    ) {
      const next = router.resolve(route.query.next)
      if (next.query.scope !== 'following' || session.token) feedQuery.value = next.query
    }
  },
  { immediate: true },
)
watch(
  () => session.viewerVersion,
  () => {
    resumeFeed.value = session.token && route.meta.account ? feed.value?.snapshot() : null
    if (!session.token) feedQuery.value = {}
  },
)
const back = computed(() =>
  typeof route.meta.back === 'function' ? route.meta.back(route) : route.meta.back,
)
// The inbox and profile pages also refresh these counts on entry.
watch(
  () => [session.viewerVersion, session.user?.id, route.meta.admin],
  async ([version, id], _, onCleanup) => {
    if (!id || route.meta.admin) return
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    const { signal } = controller
    const counts = await Promise.allSettled([
      fetchNotifications({ page: 1, pageSize: 1 }, signal),
      conversations(1, signal, 1),
    ])
    if (signal.aborted || version !== session.viewerVersion) return
    session.interactionUnread ??= counts[0].value?.unreadCount ?? null
    session.dmUnread ??= counts[1].value?.unreadCount ?? null
  },
  { immediate: true },
)
watch(
  () => adminSession.expired,
  (expired) => {
    if (expired && route.meta.adminOnly) router.replace({ path: '/admin/login', query: { expired: '1' } })
  },
)
watch(
  () => session.expired,
  (expired) => {
    if (expired && route.meta.private)
      router.replace({ path: '/login', query: { next: route.fullPath, expired: '1' } })
  },
)
watch(
  () => route.path,
  async () => {
    await nextTick()
    if (!overlay.value) main.value?.focus({ preventScroll: true })
  },
  { flush: 'post' },
)

function previous(event) {
  if (!route.meta.returnScroll) return
  const prior = history.state?.back
  const target = router.resolve(back.value).fullPath
  if (prior === target || prior?.startsWith(target + '?')) {
    event.preventDefault()
    router.back()
  }
}
</script>

<template>
  <div v-if="route.meta.admin">
    <a class="skip-link" href="#main-content" @click.prevent="main?.focus()">跳到主要内容</a>
    <main id="main-content" ref="main" tabindex="-1"><RouterView :key="'admin:' + route.path" /></main>
    <div class="toast" role="status" aria-live="polite">{{ feedback }}</div>
  </div>
  <div
    v-else
    class="yida"
    :class="{
      folded,
      'in-layer': overlay,
      'full-mode': route.path === '/outfit/fitting-room' || route.params.cid || route.path.startsWith('/posts/'),
    }"
  >
    <a class="skip-link" href="#main-content" @click.prevent="main?.focus()">跳到主要内容</a>
    <UserNavigation v-model="folded" :inert="!!overlay" />
    <main id="main-content" ref="main" tabindex="-1">
      <div v-if="!session.ready" class="screen"><StatusPanel loading title="正在读取会话" /></div>
      <template v-else>
        <HomeView
          ref="feed"
          :resume="resumeFeed"
          @resumed="resumeFeed = null"
          v-if="home || overlay"
          :key="'feed:' + session.viewerVersion"
          :query="feedQuery"
          :inert="!!overlay"
        />
        <div
          v-if="
            back &&
            !overlay &&
            !['/outfit/fitting-room', '/messages', '/profile/notifications'].includes(route.path) &&
            !route.params.cid
          "
          class="return-bar"
        >
          <RouterLink :to="back" custom v-slot="{ href, navigate }"
            ><a
              :href="href"
              aria-label="返回"
              @click="
                (event) => {
                  previous(event)
                  if (!event.defaultPrevented) navigate(event)
                }
              "
              ><span aria-hidden="true">‹</span>{{ route.meta.title }}</a
            ></RouterLink
          >
        </div>
        <RouterView
          v-if="!home"
          :key="route.meta.account ? 'account' : session.viewerVersion + ':' + (route.path === '/outfit/fitting-room' ? route.fullPath : route.path)"
        />
      </template>
    </main>
    <div class="toast" role="status" aria-live="polite">{{ feedback }}</div>
  </div>
</template>
