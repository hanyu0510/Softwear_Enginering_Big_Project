<script>
// Return only the view coordinates, never post payloads, across a detail visit.
let detailReturn
</script>

<script setup>
import { usePostAccess } from '../composables/usePostAccess'
import { computed, ref, reactive, watch, nextTick } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import { fetchProfilePosts } from '../api/profile'
import { loadIdentity, session } from '../api/session'
import { useRequest } from '../composables/useRequest'
import { discardPendingPostDraft, hasPendingPostDraft } from '../composables/usePendingPostDraft'
import { postLocation } from '../router/community'
import { pageNumber, profileKeyword, profileKeywordLimit, profileLocation, profilePostTitles } from '../router/profile'
import AppIcon from '../components/AppIcon.vue'
import AppButton from '../components/AppButton.vue'
import PostCard from '../components/PostCard.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const emit = defineEmits(['reaction'])
const keys = Object.keys(profilePostTitles)
const section = computed(() => keys.includes(route.query.tab) ? route.query.tab : 'posts')
const title = computed(() => profilePostTitles[section.value])
const page = computed(() => pageNumber(route.query.page))
const keyword = computed(() => profileKeyword(route.query.keyword))
const searchInput = ref()
const enabled = computed(() => session.config?.myPostListsEnabled === true)
const saved = detailReturn?.viewer === session.viewerVersion && detailReturn.path === route.fullPath
  ? detailReturn.tabs : null
detailReturn = null
const tabs = reactive(Object.fromEntries(keys.map(key => [key, {
  ...useRequest((signal, page, keyword) => {
    const request = fetchProfilePosts(key, { page, pageSize: 8, keyword }, signal)
    return request
  }),
  page: 1, keyword: '', draft: '', top: null, ...saved?.[key], dirty: true,
}])))
const current = computed(() => tabs[section.value])
const data = computed(() => current.value.data)
const busy = computed(() => current.value.busy)
const failure = computed(() => current.value.failure)
const error = computed(() => current.value.error)
const draft = computed({ get: () => current.value.draft, set: value => { current.value.draft = value } })
const tooLong = computed(() => Array.from(draft.value.trim()).length > profileKeywordLimit)
const empty = { posts: '还没有发布穿搭', likes: '还没有点赞过的帖子', favorites: '还没有收藏的帖子' }

onBeforeRouteLeave(to => {
  if (!to.meta.post) return
  current.value.top = window.scrollY
  detailReturn = {
    viewer: session.viewerVersion, path: route.fullPath,
    tabs: Object.fromEntries(keys.map(key => {
      const { page, keyword, draft, top } = tabs[key]
      return [key, { page, keyword, draft, top }]
    })),
  }
})

usePostAccess(() => {
  for (const tab of Object.values(tabs)) { tab.cancel(); tab.dirty = true }
  if (enabled.value) load()
})

function select(key) {
  if (key === section.value) return
  const tab = tabs[key]
  router.replace(profileLocation(key, tab.page, tab.keyword))
}

function navigate(number, term) {
  if (number === page.value && term === keyword.value) return load()
  return router.replace(profileLocation(section.value, number, term))
}

const setPage = (number) => navigate(number, keyword.value)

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
  if (event.isComposing || (!draft.value && !keyword.value)) return
  event.preventDefault()
  clearSearch()
}

async function load() {
  const tab = current.value
  tab.dirty = false
  const result = await tab.run(tab.page, tab.keyword)
  if (!result || route.path !== '/profile') return
  const lastPage = Math.max(1, Math.ceil(result.total / result.pageSize))
  if (tab.page > lastPage) {
    tab.dirty = true
    tab.page = lastPage
    if (tab === current.value) await setPage(lastPage)
  }
}

watch([section, page, keyword, enabled], async ([key, number, term, active], [previous]) => {
  if (route.path !== '/profile') return
  const tab = tabs[key]
  if (previous && previous !== key) {
    tabs[previous].top = window.scrollY
    tabs[previous].dirty = true
  }
  if (!active) {
    for (const item of Object.values(tabs)) { item.cancel(); item.dirty = true }
    return
  }
  if (tab.page !== number || tab.keyword !== term) {
    Object.assign(tab, { page: number, keyword: term, draft: term, dirty: true, top: null })
  }
  const top = tab.top
  if (tab.dirty) await load()
  if (top == null || previous === key && !saved) return
  await nextTick()
  requestAnimationFrame(() => {
    if (route.path === '/profile' && tab === current.value && number === page.value && term === keyword.value)
      window.scrollTo(0, top)
  })
}, { immediate: true })

function update(post, patch) {
  for (const [key, tab] of Object.entries(tabs)) {
    const match = tab.data?.list.find(item => item.id === post.id)
    if (match) Object.assign(match, patch)
    if ((key === 'likes' && 'is_liked' in patch) || (key === 'favorites' && 'is_favorited' in patch)) {
      tab.dirty = true
      if (tab === current.value) load()
    }
  }
  emit('reaction')
}
</script>

<template>
  <section class="screen profile-posts-screen">
    <nav class="profile-sections" aria-label="我的内容">
      <button v-for="key in keys" :key="key" type="button"
        :aria-pressed="section === key" @click="select(key)">{{ profilePostTitles[key] }}</button>
      <span aria-hidden="true" :style="{ transform: 'translateX(' + keys.indexOf(section) * 100 + '%)' }" />
    </nav>
    <section
      v-if="section === 'posts' && hasPendingPostDraft"
      class="notice compose-status"
      aria-label="待核对的发布"
    >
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
        <input
          id="profile-keyword"
          ref="searchInput"
          v-model="draft"
          type="text"
          role="searchbox"
          inputmode="search"
          enterkeyhint="search"
          class="control"
          @keydown.esc="clearOnEscape"
          placeholder="搜索帖子标题或正文"
          :maxlength="profileKeywordLimit * 2"
          :aria-invalid="tooLong || undefined"
          :aria-describedby="tooLong ? 'profile-keyword-limit' : undefined"
        />
        <AppButton v-if="draft || keyword" class="wide-action" variant="secondary" @click="clearSearch">清除搜索</AppButton>
        <AppButton class="wide-action" type="submit" :disabled="tooLong">搜索</AppButton>
        <button v-if="draft || keyword" class="search-clear" type="button" aria-label="清除搜索" @click="clearSearch">
          <AppIcon name="close" />
        </button>
        <button class="search-submit" type="submit" aria-label="搜索" :disabled="tooLong">
          <AppIcon name="search" />
        </button>
      </form>
      <p v-if="tooLong" id="profile-keyword-limit" class="meta search-limit">
        关键词最多 {{ profileKeywordLimit }} 字符。
      </p>
      <p v-if="keyword || (data && !busy && !error)" class="meta wrap" role="status">
        <template v-if="keyword">「{{ keyword }}」</template
        ><template v-if="data && !busy && !error">{{ keyword ? ' · ' : '' }}共 {{ data.total }} 条</template>
      </p>
    </div>
    <StatusPanel
      v-if="!session.config"
      title="正在确认列表状态"
      :message="session.detailsError"
      :loading="!session.detailsError"
      :error="!!session.detailsError"
      :retry="!!session.detailsError"
      @retry="loadIdentity"
    />
    <StatusPanel v-else-if="!enabled" title="个人内容列表暂未开放" />
    <StatusPanel v-else-if="busy" loading title="正在读取列表" />
    <StatusPanel
      v-else-if="error"
      error
      retry
      :title="failure?.status === 503 ? '列表暂不可用' : '列表加载失败'"
      :message="error"
      @retry="load"
    />
    <template v-else-if="data?.list.length">
      <div class="profile-post-grid" :key="section" :class="{ 'own-posts': section === 'posts', 'profile-single-result': keyword && data.total === 1 }">
        <PostCard
          v-for="post in data.list"
          :key="post.id"
          :post="post"
          :to="postLocation(post.id, { source: section, profilePage: page, profileKeyword: keyword })"
          @update="(patch) => update(post, patch)"
          @unavailable="load"
        />
      </div>
      <nav v-if="data.total > data.pageSize" class="section spread" aria-label="个人内容分页">
        <AppButton variant="secondary" :disabled="page <= 1" @click="setPage(page - 1)">上一页</AppButton>
        <p class="meta" aria-live="polite">第 {{ page }} / {{ Math.ceil(data.total / data.pageSize) }} 页</p>
        <AppButton
          variant="secondary"
          :disabled="page * data.pageSize >= data.total"
          @click="setPage(page + 1)"
          >下一页</AppButton
        >
      </nav>
    </template>
    <StatusPanel
      v-else-if="data?.total === 0"
      :title="keyword ? '没有匹配的帖子' : empty[section]"
      :message="keyword ? '可以更换关键词，或清除搜索查看全部记录。' : ''"
    >
      <RouterLink v-if="!keyword && section === 'posts'" to="/posts/new" class="button primary">发布穿搭</RouterLink>
      <RouterLink v-else-if="!keyword" to="/home" class="button secondary">浏览社区</RouterLink>
    </StatusPanel>
  </section>
</template>

<style scoped>
.profile-search-area {
  display: grid;
  gap: 6px;
  margin-bottom: 14px;
}
@media (min-width:768px) {
  .profile-search { display:flex; flex-wrap:wrap; gap:6px }
  .profile-search input { flex:1 1 128px; min-width:0 }
  .profile-search .button { padding-inline:clamp(8px,2vw,16px) }
  .search-clear, .search-submit { display:none }
}
@media (max-width:767px) {
  .profile-search .wide-action { display:none }
  .profile-search {
    display:flex;
    align-items:center;
    gap:2px;
    background:white;
    border-radius:24px;
    padding:2px 4px 2px 14px;
  }
  .profile-search:focus-within { box-shadow:0 0 0 2px var(--brand) }
  .yida .profile-search input.control {
    flex:1;
    min-width:0;
    min-height:40px;
    background:transparent;
    border:none;
    box-shadow:none;
    outline:0;
    padding:0;
  }
  .profile-search button {
    display:grid;
    place-items:center;
    flex:none;
    width:40px;
    height:40px;
    border-radius:50%;
    border:none;
    background:transparent;
    cursor:pointer;
  }
  .search-clear { color:var(--muted) }
  .search-submit { color:var(--brand-pressed) }
  .search-submit:disabled { opacity:.5 }
  .profile-search button:hover { background:var(--oat) }
}
.search-limit {
  color: var(--error);
}
@media (max-width: 767px) {
  .own-posts :deep(.post-card-content > .byline) { display:none }
  .own-posts :deep(.post-card-content > .published) { grid-column:1; grid-row:3 }
  .own-posts :deep(.post-card-content > .reaction-bar) { grid-column:2; grid-row:3 }
  .profile-single-result :deep(.post-card:not(:has(> .post-photo))) {
    grid-column: 1 / -1;
  }
}
</style>
