<script setup>
import { computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { pageNumber, pageQuery } from '../router/profile'
import { conversations, chatPath, summary } from '../api/messages'
import { session } from '../api/session'
import { useRequest } from '../composables/useRequest'
import AppImage from '../components/AppImage.vue'
import StatusPanel from '../components/StatusPanel.vue'

defineProps({ embedded: Boolean })
const route = useRoute()
const page = computed(() => pageNumber(route.query.page))
const { data, error, busy, run, cancel } = useRequest((signal) => conversations(page.value, signal))
async function load() {
  cancel()
  const result = await run()
  if (result) session.dmUnread = result.unreadCount
}
watch(page, load, { immediate: true })
</script>
<template>
  <div :class="embedded ? 'chat-index' : 'screen inbox'">
    <section class="thread-list stack">
      <header class="spread">
        <h1 class="display">私信</h1>
        <button type="button" class="text-button" :disabled="busy" @click="load">刷新会话</button>
      </header>
      <StatusPanel v-if="busy" loading title="正在读取会话" />
      <StatusPanel v-else-if="error" retry title="无法加载会话" :message="error" @retry="load" />
      <template v-else-if="data">
        <p class="meta">{{ data.unreadCount }} 条未读 · {{ data.total }} 个会话</p>
        <StatusPanel
          v-if="!data.list.length"
          title="暂无会话"
          message="从对方公开主页发起私信。发送第一条消息后，会话会出现在这里。"
        />
        <RouterLink
          v-for="c in data.list"
          :key="c.id"
          class="thread"
          :class="{ selected: c.id === route.params.cid }"
          :to="chatPath(c.id)"
        >
          <AppImage class="avatar medium" :path="c.peer.avatar_url" />
          <div>
            <strong class="wrap">{{ c.peer.nickname }}</strong>
            <p class="muted body-small">{{ c.blocked ? '已屏蔽 · ' : '' }}{{ summary(c.latest) }}</p>
          </div>
          <span v-if="c.unreadCount" class="tag">{{ c.unreadCount }} 未读</span>
        </RouterLink>
        <nav class="spread">
          <RouterLink v-if="page > 1" class="button secondary" :to="{ query: pageQuery(page - 1) }"
            >上一页</RouterLink
          >
          <RouterLink
            v-if="page * data.pageSize < data.total"
            class="button secondary"
            :to="{ query: pageQuery(page + 1) }"
            >下一页</RouterLink
          >
        </nav>
      </template>
    </section>
    <div v-if="!embedded" class="chat-idle">
      <StatusPanel title="选择会话" message="从左侧打开一段聊天，或从公开主页发起私信。" />
    </div>
  </div>
</template>
<style scoped>
.thread {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 12px;
  align-items: center;
  padding: 14px 0;
  border-bottom: 1px solid var(--line);
}
.thread p {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
</style>
