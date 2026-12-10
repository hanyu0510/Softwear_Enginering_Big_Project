<script setup>
import { useRoute } from 'vue-router'
import { session } from '../api/session'
import { publicUserLocation } from '../router/community'
import AppIcon from './AppIcon.vue'
import AppImage from './AppImage.vue'
import FollowUserButton from './FollowUserButton.vue'

defineProps({ user: { type: Object, required: true }, refresh: Function })
const route = useRoute()
</script>

<template>
  <article class="public-user-row">
    <RouterLink :to="publicUserLocation(user.id, route)" class="public-user-link">
      <AppImage v-if="user.avatar_url" class="avatar medium" :path="user.avatar_url" />
      <span v-else class="public-user-icon"><AppIcon name="user" /></span>
      <div class="public-user-copy">
        <h2 class="section-title wrap">{{ user.nickname }}</h2>
        <p v-if="user.bio" class="body-small muted wrap">{{ user.bio }}</p>
        <p v-if="typeof user.post_count === 'number'" class="meta">{{ user.post_count }} 篇公开作品</p>
        <p v-if="user.id === session.user?.id" class="meta">本人</p>
      </div>
    </RouterLink>
    <FollowUserButton v-if="refresh" :user="user" :refresh="refresh" />
    <p v-else-if="typeof user.is_following === 'boolean' && user.id !== session.user?.id" class="tag">{{ user.is_following ? '已关注' : '未关注' }}</p>
  </article>
</template>

<style scoped>
.public-user-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 8px; padding: 12px; border: 1px solid var(--line); border-radius: var(--radius-panel); background: var(--white); }
.public-user-link { display: flex; align-items: center; gap: 10px; min-width: 0; min-height: var(--touch); }
.public-user-link .avatar, .public-user-icon { width: 44px; height: 44px; flex: none; }
.public-user-icon { display: grid; place-items: center; color: var(--brand-pressed); border-radius: 50%; background: var(--oat); }
.public-user-copy { min-width: 0; }
.public-user-copy p { margin-top: 3px; }
@media (max-width: 420px) {
  .public-user-row:has(.follow-control) { grid-template-columns: minmax(0, 1fr); }
}
</style>
