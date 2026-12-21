<script setup>
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import { loadIdentity, session } from '../api/session'
import { conversations } from '../api/messages'
import { fetchNotifications } from '../api/profile'
import { useRequest } from '../composables/useRequest'
import ProfilePostsView from './ProfilePostsView.vue'
import AppIcon from '../components/AppIcon.vue'
import AppImage from '../components/AppImage.vue'
import ProfileInteractionStats from '../components/ProfileInteractionStats.vue'
import StatusPanel from '../components/StatusPanel.vue'
import { publicUserLocation } from '../router/community'

const route = useRoute()
const statsVersion = ref(0)
const { error: inboxError, run: loadInbox } = useRequest((signal) =>
  fetchNotifications({ page: 1, pageSize: 1 }, signal),
)
async function refreshInbox() {
  const result = await loadInbox()
  if (result) session.interactionUnread = result.unreadCount
}
refreshInbox()
const { run: refreshDM } = useRequest((signal) => conversations(1, signal, 1))
refreshDM().then((data) => {
  if (data) session.dmUnread = data.unreadCount
})
</script>

<template>
  <section class="screen member">
    <StatusPanel
      v-if="!session.user"
      title="暂未读取个人资料"
      retry
      :message="session.detailsError"
      @retry="loadIdentity"
    />
    <div v-else class="member-hero">
      <AppImage
        v-if="session.user.avatar_url"
        class="avatar"
        :path="session.user.avatar_url"
        :alt="session.user.nickname"
        eager
      /><AppIcon v-else name="user" />
      <div class="member-copy">
        <h1 class="display">{{ session.user.nickname }}</h1>
        <p>{{ session.user.bio || '还没有填写简介。' }}</p>
        <div class="member-stats">
          <RouterLink to="/profile/following"
            ><strong>{{ session.user.following_count }}</strong> 关注</RouterLink
          >
          <RouterLink to="/profile/followers"
            ><strong>{{ session.user.follower_count }}</strong> 粉丝</RouterLink
          >
          <RouterLink :to="publicUserLocation(session.user.id, route)">公开主页 ↗</RouterLink>
        </div>
        <ProfileInteractionStats :key="statsVersion" />
      </div>
      <div class="member-actions">
        <RouterLink to="/profile/edit" class="button secondary"><AppIcon name="edit" />编辑资料</RouterLink>
        <RouterLink to="/profile/account" class="icon-button" aria-label="账号设置"
          ><AppIcon name="settings"
        /></RouterLink>
      </div>
    </div>
    <p v-if="inboxError" class="meta">
      未读数暂不可用 <button class="text-button" @click="refreshInbox()">重试</button>
    </p>
    <ProfilePostsView @reaction="statsVersion++" />
  </section>
</template>
<style scoped>
@media(max-width:700px){
 .member .member-hero { display:grid;grid-template-columns:60px minmax(0,1fr);gap:10px;padding:16px;background:white;border-radius:22px }
 .member-hero .member-copy h1 {grid-area:1/2;font-size:19px;overflow-wrap:anywhere}
 .member-hero .member-copy p {overflow-wrap:anywhere}
 .member .member-hero>.avatar {width:58px;height:58px}
 .member .member-hero .member-actions { display:none }
 .member-hero .member-stats {display:flex;flex-wrap:wrap;align-items:center;gap:18px}
 .member-hero .member-stats a:last-child {margin-left:auto;color:var(--muted)}
 .member-hero :deep(.interaction-counts) { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:4px }
 .member-hero :deep(.interaction-counts > div) { flex-direction:column-reverse; align-items:center; gap:3px }
 .member-hero :deep(.interaction-counts dd) { font-size:17px; font-variant-numeric:tabular-nums; max-width:100% }
 .member-hero :deep(.interaction-counts dt) { font-size:12px }
 .member :deep(.profile-post-grid:not(.profile-single-result)){columns:2;column-gap:12px}
}
</style>
