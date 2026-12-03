<script setup>
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchProfilePosts } from '../api/profile'
import { loadIdentity, session } from '../api/session'
import { useRequest } from '../composables/useRequest'
import { discardPendingPostDraft, hasPendingPostDraft } from '../composables/usePendingPostDraft'
import { postLocation } from '../router/community'
import { pageNumber, pageQuery } from '../router/profile'
import AppButton from '../components/AppButton.vue'
import PostCard from '../components/PostCard.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const section = route.meta.section
const path = route.path
const title = route.meta.title
const pageSize = 8
const page = computed(() => pageNumber(route.query.page))
const enabled = computed(() => session.config?.myPostListsEnabled === true)
const { data, error, failure, busy, run, cancel } = useRequest((signal, requested) =>
  fetchProfilePosts(section, { page: requested, pageSize }, signal),
)
const empty = {
  posts: '你发布且仍可查看的社区帖子会出现在这里。',
  likes: '在社区为帖子点赞后，可在这里找到它。',
  favorites: '这里展示你收藏的社区帖子。',
}

function setPage(number) {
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

watch([enabled, page], () => {
  if (route.path !== path) return
  if (enabled.value) load()
  else cancel()
}, { immediate: true })

function update(post, patch) {
  Object.assign(post, patch)
  if (section === 'likes' && patch.is_liked === false || section === 'favorites' && patch.is_favorited === false) load()
}
</script>

<template>
  <section class="screen profile-posts-screen">
    <header class="page-lead"><h1 class="display">{{ title }}</h1></header>
    <section v-if="section === 'posts' && hasPendingPostDraft" class="notice compose-status" aria-label="待核对的发布">
      <div class="stack">
        <p class="body-small">如果在下方找到刚才的帖子，可以结束本次编辑。</p>
        <div class="actions">
          <RouterLink to="/posts/new" class="button secondary">返回发布草稿</RouterLink>
          <AppButton variant="quiet" @click="discardPendingPostDraft">确认已发布，结束编辑</AppButton>
        </div>
      </div>
    </section>
    <StatusPanel v-if="!session.config" title="正在确认列表状态" :message="session.detailsError"
      :loading="!session.detailsError" :error="!!session.detailsError" :retry="!!session.detailsError" @retry="loadIdentity" />
    <StatusPanel v-else-if="!enabled" title="个人内容列表暂未开放" />
    <StatusPanel v-else-if="busy" loading title="正在读取列表" />
    <StatusPanel v-else-if="error" error retry :title="failure?.status === 503 ? '列表暂不可用' : '列表加载失败'"
      :message="error" @retry="load" />
    <template v-else-if="data?.list.length">
      <div class="profile-post-grid">
        <PostCard v-for="post in data.list" :key="post.id" :post="post"
          :to="postLocation(post.id, { source: section, profilePage: page })"
          @update="patch => update(post, patch)" @unavailable="load" />
      </div>
      <nav v-if="data.total > data.pageSize" class="section spread" aria-label="个人内容分页">
        <AppButton variant="secondary" :disabled="page <= 1" @click="setPage(page - 1)">上一页</AppButton>
        <p class="meta" aria-live="polite">第 {{ page }} 页 · 共 {{ data.total }} 条</p>
        <AppButton variant="secondary" :disabled="page * data.pageSize >= data.total" @click="setPage(page + 1)">下一页</AppButton>
      </nav>
    </template>
    <StatusPanel v-else-if="data?.total === 0" title="暂无记录" :message="empty[section]">
      <RouterLink to="/home" class="button secondary">浏览社区</RouterLink>
    </StatusPanel>
  </section>
</template>
