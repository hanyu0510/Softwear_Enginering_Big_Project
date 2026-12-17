<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { loadIdentity, logout, session } from '../api/session'
import { describeError } from '../api/http'
import { conversations } from '../api/messages'
import { fetchNotifications } from '../api/profile'
import { useRequest } from '../composables/useRequest'
import ProfilePostsView from './ProfilePostsView.vue'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AppImage from '../components/AppImage.vue'
import AppSheet from '../components/AppSheet.vue'
import ProfileInteractionStats from '../components/ProfileInteractionStats.vue'
import StatusPanel from '../components/StatusPanel.vue'
import { publicUserLocation } from '../router/community'

const router = useRouter()
const route = useRoute()
const statsVersion = ref(0)
const ask = ref(false)
const busy = ref(false)
const message = ref('')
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
async function exit() {
  if (busy.value) return
  busy.value = true
  message.value = ''
  try {
    await logout()
    ask.value = false
    await router.replace('/login')
  } catch (error) {
    if (error.kind !== 'stale') message.value = describeError(error)
  } finally {
    busy.value = false
  }
}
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
        <RouterLink to="/profile/account" class="button primary"><AppIcon name="edit" />编辑资料</RouterLink>
        <RouterLink to="/profile/account" class="icon-button" aria-label="账号设置"
          ><AppIcon name="settings"
        /></RouterLink>
        <RouterLink to="/profile/preferences" class="text-button">穿搭偏好</RouterLink>
        <button class="text-button" @click="ask = true">退出登录</button>
      </div>
    </div>
    <p v-if="inboxError" class="meta">
      未读数暂不可用 <button class="text-button" @click="refreshInbox()">重试</button>
    </p>
    <ProfilePostsView @reaction="statsVersion++" />
    <AppSheet v-model="ask" title="退出登录？">
      <p class="body-small muted">当前登录会话将结束。</p>
      <p v-if="message" class="notice is-error" role="alert">{{ message }}</p>
      <div class="actions">
        <AppButton variant="secondary" :disabled="busy" @click="ask = false">继续使用</AppButton
        ><AppButton :busy="busy" @click="exit">退出</AppButton>
      </div>
    </AppSheet>
  </section>
</template>
