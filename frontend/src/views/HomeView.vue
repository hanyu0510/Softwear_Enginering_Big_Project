<script setup>
import { computed, onMounted, onScopeDispose, ref, watch } from 'vue'
import { isNavigationFailure, NavigationFailureType, useRoute, useRouter } from 'vue-router'
import { fetchPosts } from '../api/community'
import { courseEnabled } from '../api/capabilities'
import { useRequest } from '../composables/useRequest'
import { communityQuery, postLocation } from '../router/community'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AppSheet from '../components/AppSheet.vue'
import StatusPanel from '../components/StatusPanel.vue'
import PostCard from '../components/PostCard.vue'
import PublicUserRow from '../components/PublicUserRow.vue'

const route = useRoute()
const router = useRouter()
const location = computed(() => communityQuery(route.query))
const sort = computed(() => location.value.sort || 'hot')
const keyword = computed(() => location.value.q || '')
const scope = computed(() => location.value.scope || 'all')
const tag = computed(() => location.value.tag || '')
const searchType = computed(() => location.value.type || 'post')
const people = computed(() => !!keyword.value && searchType.value === 'user')
const rows = ref([])
const page = ref(1)
const hasMore = ref(false)
const total = ref(0)
const search = ref(false)
const searchTerm = ref('')
const typeChoice = ref('post')
const tagTerm = ref('')
const feedArea = ref()
const columns = ref(2)
const layout = new ResizeObserver(([entry]) => {
  const width = entry.contentRect.width
  columns.value = innerWidth < 768 ? 2 : innerWidth < 1024 ? 3 : Math.max(3, Math.min(7, Math.floor((width + 20) / 240)))
})
onMounted(() => layout.observe(feedArea.value))
onScopeDispose(() => layout.disconnect())
const groups = computed(() => Array.from({length:columns.value}, (_,i) => rows.value.filter((_,index) => index % columns.value === i)))
const pageSize = innerWidth >= 1024 ? 8 : 4
const { busy, error, run, cancel } = useRequest((signal, options) => fetchPosts(options, signal))
let pendingSearch
async function load(reset = false) {
  if (!reset && (busy.value || !hasMore.value)) return
  const target = reset ? 1 : page.value + 1
  if (reset) { rows.value = []; hasMore.value = false }
  const result = await run({ q: keyword.value, type: searchType.value, page: target, pageSize, sort: sort.value, scope: scope.value, tag: tag.value })
  if (!result) return
  page.value = result.page
  total.value = result.total
  hasMore.value = result.hasMore
  rows.value = reset ? result.list : [...rows.value, ...result.list.filter(post => !rows.value.some(existing => existing.id === post.id))]
}
watch([keyword, searchType, sort, scope, tag], () => {
  searchTerm.value = keyword.value
  typeChoice.value = searchType.value
  tagTerm.value = tag.value
  load(true)
}, { immediate: true })
async function submitSearch(value) {
  const q = Array.from(value.trim()).slice(0, 50).join('')
  search.value = false
  searchTerm.value = q
  if (q === keyword.value && typeChoice.value === searchType.value && !pendingSearch) { load(true); return }
  const target = { path: '/home', query: communityQuery({ ...location.value, q, type: typeChoice.value }) }
  cancel()
  pendingSearch = target
  try {
    const result = await router.replace(target)
    if (pendingSearch === target && isNavigationFailure(result, NavigationFailureType.duplicated)) load(true)
  } finally {
    if (pendingSearch === target) pendingSearch = null
  }
}
function changeSort(order) {
  router.replace({ path: '/home', query: communityQuery({ ...location.value, sort: order, scope: 'all' }) })
}
function changeScope(value) {
  router.replace({ path: '/home', query: communityQuery({ ...location.value, scope: value }) })
}
function filterTag(value) {
  router.replace({ path: '/home', query: communityQuery({ ...location.value, tag: value.trim().replace(/^#+/, '') }) })
}
function selectType(value) {
  typeChoice.value = value
  if (!search.value && keyword.value && searchType.value !== value) submitSearch(searchTerm.value || keyword.value)
}
function openSearch() {
  searchTerm.value = keyword.value
  search.value = true
}
let start = null
function touchStart(event) { start = scrollY <= 1 ? event.touches[0]?.clientY : null }
function touchEnd(event) {
  if (start !== null && scrollY <= 1 && event.changedTouches[0]?.clientY - start > 80 && !busy.value) load(true)
  start = null
}
</script>

<template>
  <section class="screen home-screen" @touchstart.passive="touchStart" @touchend.passive="touchEnd">
    <form class="desktop-search" :class="{ 'with-type': !courseEnabled }" @submit.prevent="submitSearch(searchTerm)">
      <label v-if="!courseEnabled" for="community-search-type" class="visually-hidden">搜索类型</label>
      <select v-if="!courseEnabled" id="community-search-type" class="community-type" :value="typeChoice" @change="selectType($event.target.value)">
        <option value="post">帖子</option><option value="user">用户</option>
      </select>
      <label for="community-search" class="visually-hidden">{{ typeChoice === 'user' ? '搜索用户昵称' : '搜索穿搭帖子' }}</label>
      <AppIcon name="search" /><input id="community-search" v-model="searchTerm" type="search"
        :placeholder="typeChoice === 'user' ? '搜索用户昵称' : '搜索穿搭帖子'" maxlength="50" autocomplete="off" />
      <AppButton type="submit" variant="secondary">搜索</AppButton>
    </form>
    <div class="home-lead"><div><p class="eyebrow">穿搭灵感</p><h1 class="display">发现日常风格</h1></div><p v-if="courseEnabled" class="body-small muted">课程样本帖子 · 评论、点赞和收藏实时保存</p></div>
    <div class="feed-toolbar" :class="{ 'feed-toolbar-search': keyword }">
      <div v-if="!keyword" class="underline-nav" aria-label="信息流">
        <button type="button" :aria-pressed="scope === 'all' && sort === 'hot'" @click="changeSort('hot')">推荐</button>
        <button type="button" :aria-pressed="scope === 'all' && sort === 'newest'" @click="changeSort('newest')">最新</button>
        <button v-if="!courseEnabled" type="button" :aria-pressed="scope === 'following'" @click="changeScope('following')">关注</button>
      </div>
      <div v-else class="community-search-summary">
        <h2 class="section-title wrap">「{{ keyword }}」的搜索结果</h2>
        <div v-if="!courseEnabled" class="underline-nav" aria-label="结果类型">
          <button type="button" :aria-pressed="!people" @click="selectType('post')">帖子</button>
          <button type="button" :aria-pressed="people" @click="selectType('user')">用户</button>
        </div>
        <p v-if="rows.length" class="meta" role="status">共 {{ total }} {{ people ? '位用户' : '条帖子' }}</p>
      </div>
      <div class="actions community-tools">
        <button v-if="keyword" type="button" class="text-button" @click="submitSearch('')">清除搜索</button>
        <button type="button" class="icon-button mobile-feed-search" aria-label="搜索社区" @click="openSearch"><AppIcon name="search" /></button>
        <button type="button" class="icon-button" :aria-label="keyword ? '刷新搜索结果' : '刷新信息流'" :disabled="busy" @click="load(true)"><AppIcon name="refresh" /></button>
      </div>
    </div>
    <form v-if="!keyword && !courseEnabled" class="community-tag" @submit.prevent="filterTag(tagTerm)">
      <label for="community-tag" class="visually-hidden">标签筛选</label>
      <input id="community-tag" v-model="tagTerm" class="control" placeholder="输入标签筛选" maxlength="20">
      <AppButton type="submit" variant="secondary">筛选标签</AppButton>
      <button v-if="tag" type="button" class="text-button" @click="filterTag('')">清除标签</button>
    </form>
    <div ref="feedArea" class="feed-area">
    <div v-if="busy && !rows.length" class="skeleton-grid" role="status" :aria-label="keyword ? '正在搜索社区' : '正在读取信息流'"><div class="skeleton" /><div class="skeleton" /></div>
    <StatusPanel v-else-if="error && !rows.length" error retry :title="keyword ? '搜索失败' : '信息流加载失败'" :message="error" @retry="load(true)" />
    <StatusPanel v-else-if="keyword && !rows.length" :title="people ? '没有找到匹配的用户' : '没有找到匹配的帖子'" message="可以换一个关键词再试。" />
    <StatusPanel v-else-if="!rows.length && scope === 'following'" title="关注信息流暂无内容" :message="tag ? '试试清除标签或浏览全部帖子。' : '关注的用户发布作品后，就会出现在这里。'">
      <AppButton variant="secondary" @click="changeScope('all')">浏览全部帖子</AppButton>
    </StatusPanel>
    <StatusPanel v-else-if="!rows.length" :title="tag ? '没有符合标签的帖子' : '暂时没有帖子'" />
    <template v-else>
      <div v-if="people" class="community-people">
        <PublicUserRow v-for="user in rows" :key="user.id" :user="user" />
      </div>
      <div v-else class="feed" :style="{ '--feed-columns': columns }">
        <div v-for="(group,index) in groups" :key="index" class="feed-column">
          <PostCard v-for="(post,i) in group" :key="post.id" :post="post" :to="postLocation(post.id, location)" :eager="i === 0" @update="patch => Object.assign(post,patch)" @unavailable="load(true)" />
        </div>
      </div>
      <div v-if="hasMore || error" class="feed-end"><p v-if="error" class="notice is-error" role="alert">{{ error }}</p><AppButton variant="secondary" :busy="busy" @click="load()">{{ error ? '重试加载' : '加载更多' }}</AppButton></div>
    </template>
    </div>
    <AppSheet v-model="search" title="搜索社区">
      <form class="stack" @submit.prevent="submitSearch(searchTerm)">
        <div v-if="!courseEnabled" class="underline-nav" aria-label="搜索类型">
          <button type="button" :aria-pressed="typeChoice === 'post'" @click="selectType('post')">帖子</button>
          <button type="button" :aria-pressed="typeChoice === 'user'" @click="selectType('user')">用户</button>
        </div>
        <div class="field"><label for="community-search-mobile">{{ typeChoice === 'user' ? '用户昵称' : '穿搭帖子' }}</label><input id="community-search-mobile" v-model="searchTerm" class="control" type="search" :placeholder="typeChoice === 'user' ? '输入昵称' : '标题、正文或标签'" maxlength="50" autocomplete="off" autofocus @keydown.esc.prevent="search = false"></div>
        <AppButton type="submit">搜索</AppButton>
      </form>
    </AppSheet>
  </section>
</template>

<style scoped>
.community-type { max-width: 75px; flex: none; background: var(--paper); border: 1px solid var(--line); border-radius: var(--radius); padding: 5px; }
.desktop-search.with-type { grid-template-columns: auto auto minmax(0, 1fr) auto; }
.community-tag { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-bottom: 14px; }
.community-tag .control { flex: 0 1 15rem; width: min(100%, 15rem); min-width: 0; }
.community-people { display: grid; gap: 8px; grid-template-columns: repeat(auto-fit, minmax(min(290px, 100%), 1fr)); }
@media (max-width: 539px) {
  .feed-toolbar .underline-nav { column-gap: 7px; }
  .community-tag .control { flex: 1 1 125px; }
  .feed-toolbar-search { flex-wrap: wrap; gap: .25rem; }
  .feed-toolbar-search .community-search-summary { flex-basis: 100%; }
  .feed-toolbar-search .community-tools { margin-left: auto; }
}
</style>
