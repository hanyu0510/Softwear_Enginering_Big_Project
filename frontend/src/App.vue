<script setup>
import InboxBadge from './components/InboxBadge.vue'
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { adminSession } from './api/admin'
import { fetchNotifications } from './api/profile'
import { conversations } from './api/messages'
import { session } from './api/session'
import { feedback } from './composables/useFeedback'
import { tabs } from './router'
import AppIcon from './components/AppIcon.vue'
import BrandLink from './components/BrandLink.vue'
import DesktopSidebar from './components/DesktopSidebar.vue'
import StatusPanel from './components/StatusPanel.vue'

const router = useRouter()
const route = useRoute()
const main = ref()
const back = computed(() => typeof route.meta.back === 'function' ? route.meta.back(route) : route.meta.back)
// The inbox and profile pages also refresh these counts on entry.
watch(() => [session.viewerVersion, session.user?.id], async ([version, id], _, onCleanup) => {
  if (!id || route.meta.admin) return
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  const { signal } = controller
  const counts = await Promise.allSettled([
    fetchNotifications({ page: 1, pageSize: 1 }, signal), conversations(1, signal, 1),
  ])
  if (signal.aborted || version !== session.viewerVersion) return
  session.interactionUnread ??= counts[0].value?.unreadCount ?? null
  session.dmUnread ??= counts[1].value?.unreadCount ?? null
}, { immediate: true })
watch(() => adminSession.expired, expired => {
  if (expired && route.meta.adminOnly) router.replace({ path: '/admin/login', query: { expired: '1' } })
})
watch(() => session.expired, expired => {
  if (expired && route.meta.private) router.replace({ path: '/login', query: { next: route.fullPath, expired: '1' } })
})
watch(() => route.path, async () => {
  await nextTick()
  main.value?.focus({ preventScroll: true })
}, { flush: 'post' })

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
  <div :class="{ 'has-tabs': route.meta.showTabBar, 'app-shell': route.meta.private }">
    <a class="skip-link" href="#main-content" @click.prevent="main?.focus()">跳到主要内容</a>
    <DesktopSidebar v-if="route.meta.private && session.token" :tabs="tabs" />
    <header v-if="!route.meta.admin" class="site-header" :class="{ 'shell-header': route.meta.private, 'root-header': route.meta.showTabBar }">
      <div v-if="back" class="header-inner section-header">
        <RouterLink :to="back" custom v-slot="{ href, navigate }"><a :href="href" class="icon-button back-link" aria-label="返回" @click="event => { previous(event); if (!event.defaultPrevented) navigate(event) }"><AppIcon name="back" /></a></RouterLink>
        <span class="subhead">{{ route.meta.title }}</span><span />
      </div>
      <div v-else class="header-inner">
        <BrandLink :to="route.meta.admin ? '/admin' : session.token ? '/home' : '/login'" />
        <span v-if="route.meta.admin" class="subhead">管理端</span>
        <RouterLink v-if="route.path === '/home'" to="/posts/new" class="button primary publish-mobile"><AppIcon name="plus" />发布</RouterLink>
      </div>
    </header>
    <main id="main-content" ref="main" tabindex="-1">
      <div v-if="!route.meta.admin && !session.ready" class="screen"><StatusPanel loading title="正在读取会话" /></div>
      <RouterView v-else :key="(route.meta.admin ? 'admin' : session.viewerVersion) + ':' + route.path" />
    </main>
    <nav v-if="route.meta.showTabBar" class="tab-bar" aria-label="主要导航">
      <RouterLink v-for="tab in tabs" :key="tab.path" :to="tab.path" class="tab"
        :aria-current="route.path === tab.path || tab.path === '/wardrobe' && route.path === '/wardrobe/wishlist' ? 'page' : undefined">
        <AppIcon :name="tab.icon" /><span>{{ tab.label }}</span>
        <InboxBadge v-if="tab.path === '/profile'" />
      </RouterLink>
    </nav>
    <div class="toast" role="status" aria-live="polite">{{ feedback }}</div>
  </div>
</template>
<style scoped>
.tab-bar .tab { position:relative }
</style>
