<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchProfilePosts } from '../api/profile'
import { loadIdentity, session } from '../api/session'
import { useRequest } from '../composables/useRequest'
import { discardPendingPostDraft, hasPendingPostDraft } from '../composables/usePendingPostDraft'
import { postLocation } from '../router/community'
import { pageNumber, profileKeyword, profileKeywordLimit, profileListQuery } from '../router/profile'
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
const keyword = computed(() => profileKeyword(route.query.keyword))
const draft = ref(keyword.value)
const searchInput = ref()
const tooLong = computed(() => Array.from(draft.value.trim()).length > profileKeywordLimit)
const enabled = computed(() => session.config?.myPostListsEnabled === true)
const { data, error, failure, busy, run, cancel } = useRequest((signal, requested, term) =>
  fetchProfilePosts(section, { page: requested, pageSize, keyword: term }, signal),
)
const empty = {
  posts: '你发布且仍可查看的社区帖子会出现在这里。',
  likes: '在社区为帖子点赞后，可在这里找到它。',
  favorites: '这里展示你收藏的社区帖子。',
}

async function navigate(number, term) {
  const location = { path, query: profileListQuery(number, term) }
  const target = router.resolve(location).fullPath
  const same = target === route.fullPath
  if (!same) cancel()
  await router.replace(location)
  if (same && route.fullPath === target) await load()
}

const setPage = number => navigate(number, keyword.value)

function search() {
  if (tooLong.value) return
  draft.value = profileKeyword(draft.value)
  return navigate(1, draft.value)
}

function clearSearch() {
  draft.value = ''
  searchInput.value?.focus()
  return navigate(1, '')
}

function clearOnEscape(event) {
  if (event.isComposing || !draft.value && !keyword.value) return
  event.preventDefault()
  clearSearch()
}

async function load() {
  const requested = page.value
  const term = keyword.value
  const result = await run(requested, term)
  if (!result || route.path !== path || page.value !== requested || keyword.value !== term) return
  const lastPage = Math.max(1, Math.ceil(result.total / result.pageSize))
  if (requested > lastPage) await setPage(lastPage)
}

watch(keyword, value => { if (route.path === path) draft.value = value })
watch([enabled, page, keyword], () => {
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
    <div v-if="enabled" class="profile-search-area">
      <form class="profile-search" role="search" aria-label="搜索个人内容" @submit.prevent="search">
        <label for="profile-keyword" class="visually-hidden">搜索{{ title }}</label>
        <input id="profile-keyword" ref="searchInput" v-model="draft" type="text" role="searchbox" inputmode="search"
          enterkeyhint="search" class="control" @keydown.esc="clearOnEscape"
          placeholder="搜索帖子标题或正文" :maxlength="profileKeywordLimit * 2"
          :aria-invalid="tooLong || undefined" :aria-describedby="tooLong ? 'profile-keyword-limit' : undefined">
        <AppButton v-if="draft || keyword" variant="secondary" @click="clearSearch">清除搜索</AppButton>
        <AppButton type="submit" :disabled="tooLong">搜索</AppButton>
      </form>
      <p v-if="tooLong" id="profile-keyword-limit" class="meta search-limit">关键词最多 {{ profileKeywordLimit }} 字符。</p>
      <p v-if="keyword || data && !busy && !error" class="meta wrap" role="status">
        <template v-if="keyword">「{{ keyword }}」</template><template v-if="data && !busy && !error">{{ keyword ? ' · ' : '' }}共 {{ data.total }} 条</template>
      </p>
    </div>
    <StatusPanel v-if="!session.config" title="正在确认列表状态" :message="session.detailsError"
      :loading="!session.detailsError" :error="!!session.detailsError" :retry="!!session.detailsError" @retry="loadIdentity" />
    <StatusPanel v-else-if="!enabled" title="个人内容列表暂未开放" />
    <StatusPanel v-else-if="busy" loading title="正在读取列表" />
    <StatusPanel v-else-if="error" error retry :title="failure?.status === 503 ? '列表暂不可用' : '列表加载失败'"
      :message="error" @retry="load" />
    <template v-else-if="data?.list.length">
      <div class="profile-post-grid" :class="{ 'profile-single-result': keyword && data.total === 1 }">
        <PostCard v-for="post in data.list" :key="post.id" :post="post"
          :to="postLocation(post.id, { source: section, profilePage: page, profileKeyword: keyword })"
          @update="patch => update(post, patch)" @unavailable="load" />
      </div>
      <nav v-if="data.total > data.pageSize" class="section spread" aria-label="个人内容分页">
        <AppButton variant="secondary" :disabled="page <= 1" @click="setPage(page - 1)">上一页</AppButton>
        <p class="meta" aria-live="polite">第 {{ page }} / {{ Math.ceil(data.total / data.pageSize) }} 页</p>
        <AppButton variant="secondary" :disabled="page * data.pageSize >= data.total" @click="setPage(page + 1)">下一页</AppButton>
      </nav>
    </template>
    <StatusPanel v-else-if="data?.total === 0" :title="keyword ? '没有匹配的帖子' : '暂无记录'"
      :message="keyword ? '可以更换关键词，或清除搜索查看全部记录。' : empty[section]">
      <RouterLink v-if="!keyword" to="/home" class="button secondary">浏览社区</RouterLink>
    </StatusPanel>
  </section>
</template>

<style scoped>
.profile-search-area { display: grid; gap: 6px; margin-bottom: 14px; }
.profile-search { display: flex; flex-wrap: wrap; gap: 6px; }
.profile-search input { flex: 1 1 128px; min-width: 0; }
.profile-search .button { padding-inline: clamp(8px, 2vw, 16px); }
.search-limit { color: var(--error); }
@media (max-width: 767px) {
  .profile-single-result :deep(.post-card:not(:has(> .post-photo))) { grid-column: 1 / -1; }
}
</style>
