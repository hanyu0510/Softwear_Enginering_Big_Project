<script setup>
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { session } from '../api/session'
import { tabs } from '../router'
import BrandLink from './BrandLink.vue'
import AppIcon from './AppIcon.vue'
import AppImage from './AppImage.vue'
const route = useRoute(),
  fold = defineModel(Boolean),
  more = ref(false)
const menu = computed(() => [
  tabs[0],
  { ...tabs[1], icon: 'look' },
  tabs[2],
  { path: '/posts/new', icon: 'add', label: '发布' },
  { path: '/profile/notifications', label: '通知', icon: 'bell', count: session.interactionUnread },
  { path: '/messages', icon: 'dms', label: '私信', count: session.dmUnread },
  { ...tabs[3], label: '我' },
])
const active = computed(() =>
  route.path.startsWith('/posts/') && !route.meta.post
    ? 3
    : menu.value.findIndex((x) => route.path.startsWith(x.path)),
)
const login = computed(() => ({ path: '/login', query: { next: route.fullPath } }))
const badge = (n) => (n > 99 ? '99+' : n)
</script>
<template>
  <div class="user-navigation" @keydown.esc="more = false">
    <aside class="rail">
      <BrandLink />
      <nav class="rail-links" aria-label="主要导航">
        <span v-if="active >= 0" class="cursor" :style="{ transform: 'translateY(' + 100 * active + '%)' }" />
        <RouterLink
          v-for="(t, i) in menu"
          :key="t.path"
          :to="t.path"
          :title="t.desktopLabel || t.label"
          :aria-current="i === active ? 'page' : undefined"
          :class="{ current: i === active }"
        >
          <span class="navmark"
            ><AppImage
              v-if="i === 6 && session.user?.avatar_url"
              class="avatar"
              :path="session.user.avatar_url"
            /><AppIcon v-else :name="t.icon" /><b v-if="t.count">{{ badge(t.count) }}</b></span
          ><span class="navlabel">{{ t.desktopLabel || t.label }}</span>
        </RouterLink>
      </nav>
      <RouterLink v-if="!session.token" class="button primary" :to="login">登录</RouterLink>
      <div class="rail-foot">
        <button :aria-label="fold ? '展开侧栏' : '收起侧栏'" @click="fold = !fold">
          <AppIcon name="fold" /><span class="navlabel">收起侧栏</span>
        </button>
        <button aria-label="更多" @click="more = !more">
          <AppIcon name="more" /><span class="navlabel">更多</span>
        </button>
      </div>
    </aside>
    <template v-if="more"
      ><button class="menu-scrim" aria-label="关闭菜单" @click="more = false" />
      <nav class="rail-pop" @click="more = false">
        <RouterLink to="/profile/account">账号管理</RouterLink
        ><RouterLink to="/wardrobe/outfits">已保存穿搭</RouterLink
        ><RouterLink to="/wardrobe/wishlist">心愿衣橱</RouterLink>
      </nav></template
    >
    <header class="mobile-top">
      <BrandLink />
      <RouterLink v-if="route.path === '/profile' && session.user" to="/profile/edit"
        class="navmark" aria-label="编辑资料" title="编辑资料"><AppIcon name="edit" /></RouterLink>
      <RouterLink v-if="route.path === '/profile' && session.user" to="/profile/account" class="navmark" aria-label="设置"><AppIcon name="settings" /></RouterLink>
      <RouterLink v-if="!session.token" :to="login" class="text-button">登录</RouterLink>
      <RouterLink
        v-for="t in menu.slice(4, 6)"
        :key="t.path"
        :to="t.path"
        class="navmark"
        :aria-label="t.label"
        ><AppIcon :name="t.icon" /><b v-if="t.count">{{ badge(t.count) }}</b></RouterLink
      >
    </header>
    <nav class="mobile-tabs" aria-label="底部导航">
      <RouterLink
        v-for="i in [0, 1, 3, 2, 6]"
        :key="i"
        :to="menu[i].path"
        :class="{ publish: i === 3, current: i === active }"
        :aria-label="menu[i].label"
        ><AppIcon :name="menu[i].icon" /><span v-if="i !== 3">{{ menu[i].label }}</span></RouterLink
      >
    </nav>
  </div>
</template>
