<script setup>
import { usePostAccess } from '../composables/usePostAccess'
import { computed, nextTick, onMounted, onScopeDispose, ref, watch } from 'vue'
import { isNavigationFailure, NavigationFailureType, useRoute, useRouter } from 'vue-router'
import { fetchPosts } from '../api/community'
import { courseEnabled } from '../api/capabilities'
import { useRequest } from '../composables/useRequest'
import { communityQuery, postLocation } from '../router/community'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import { session } from '../api/session'
import StatusPanel from '../components/StatusPanel.vue'
import PostCard from '../components/PostCard.vue'
import PublicUserRow from '../components/PublicUserRow.vue'

const route = useRoute()
const router = useRouter()
const props = defineProps({ query: Object, resume: Object })
const emit = defineEmits(['resumed'])
const location = computed(() => communityQuery(props.query || route.query))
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
const tags = ['日常', '通勤', '校园', '约会', '旅行', '运动']
const input = ref(),
  dense = ref(false)
const historyKey = 'yida.search.' + (session.user?.id || 'guest')
const recent = ref([])
try {
  const stored = JSON.parse(localStorage.getItem(historyKey))
  if (Array.isArray(stored)) recent.value = stored.filter((v) => typeof v === 'string').slice(0, 8)
} catch {}
function remember(value) {
  recent.value = value ? [value, ...recent.value.filter((x) => x !== value)].slice(0, 8) : []
  try {
    localStorage.setItem(historyKey, JSON.stringify(recent.value))
  } catch {}
}
const shortcutLabel = /Mac/i.test(navigator.platform) ? '⌘ K' : 'Ctrl K'
function cancelSearch() {
  searchTerm.value = keyword.value || tag.value || ''
  typeChoice.value = tag.value ? 'tag' : searchType.value
  search.value = false
  input.value?.blur()
}
function shortcut(event) {
  if (event.defaultPrevented || event.isComposing || (event.target !== input.value &&
      (event.target.isContentEditable || event.target.matches?.('input,textarea,select')))) return
  if (route.path !== '/home') return
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    input.value?.focus()
    search.value = true
  }
  if (event.key === 'Escape') {
    cancelSearch()
  }
}
onMounted(() => window.addEventListener('keydown', shortcut))
onScopeDispose(() => window.removeEventListener('keydown', shortcut))
const feedArea = ref()
const columns = ref(2)
const layout = new ResizeObserver(([entry]) => {
  const width = entry.contentRect.width
  columns.value = width < 570 ? 2 : width < 910 ? 3 : width < 1280 ? 4 : width < 1530 ? 5 : 6
})
onMounted(() => layout.observe(feedArea.value))
onScopeDispose(() => layout.disconnect())
const count = computed(() => columns.value + Number(dense.value))
const groups = computed(() => {
  const lists = Array.from({ length: count.value }, () => [])
  const heights = lists.map(() => 0)
  for (const row of rows.value) {
    const i = heights.indexOf(Math.min(...heights))
    lists[i].push(row)
    heights[i] += 1 / (row.images?.[0]?.aspect_ratio || 0.8) + 0.31
  }
  return lists
})
const pageSize = 24
const { busy, error, run, cancel } = useRequest((signal, options) => fetchPosts(options, signal))
let pendingSearch
async function load(reset = false) {
  if (!reset && (busy.value || !hasMore.value)) return
  const target = reset ? 1 : page.value + 1
  if (reset) {
    rows.value = []
    hasMore.value = false
  }
  const result = await run({
    q: keyword.value,
    type: searchType.value,
    page: target,
    pageSize,
    sort: sort.value,
    scope: scope.value === 'featured' ? 'all' : scope.value,
    featured: scope.value === 'featured',
    tag: tag.value,
  })
  if (!result) return
  page.value = result.page
  total.value = result.total
  hasMore.value = result.hasMore
  rows.value = reset
    ? result.list
    : [
        ...rows.value,
        ...result.list.filter((post) => !rows.value.some((existing) => existing.id === post.id)),
      ]
}
usePostAccess(async () => {
  const pages = page.value
  const top = window.scrollY
  const query = location.value
  await load(true)
  for (let n = 1; n < pages && query === location.value && hasMore.value && !error.value; n++) await load()
  await nextTick()
  if (query === location.value && route.path === '/home') window.scrollTo(0, top)
})
defineExpose({
  snapshot: () => ({
    top: window.scrollY,
    page: page.value,
    dense: dense.value,
    query: JSON.stringify(location.value),
  }),
  updatePost(id, patch) {
    const i = rows.value.findIndex((row) => row.id === id)
    if (i < 0) return
    if (patch) Object.assign(rows.value[i], patch)
    else rows.value.splice(i, 1)
  },
})
watch(
  [keyword, searchType, sort, scope, tag],
  async (_, __, invalidate) => {
    let cancelled = false
    invalidate(() => {
      cancelled = true
    })
    const resume = props.resume
    if (resume) {
      dense.value = resume.dense
      emit('resumed')
    }
    searchTerm.value = keyword.value
    typeChoice.value = searchType.value
    if (tag.value) {
      typeChoice.value = 'tag'
      searchTerm.value = tag.value
    }
    await load(true)
    if (!resume || resume.query !== JSON.stringify(location.value)) return
    for (let i = 1; !cancelled && i < resume.page && hasMore.value && !error.value; i++) await load()
    await nextTick()
    requestAnimationFrame(() => {
      if (!cancelled && route.path === '/home') window.scrollTo(0, resume.top)
    })
  },
  { immediate: true },
)
async function submitSearch(value) {
  const q = Array.from(value.trim()).slice(0, 50).join('')
  search.value = false
  input.value?.blur()
  searchTerm.value = q
  if (q) remember(q)
  if (typeChoice.value === 'tag' && q) return filterTag(q)
  if (q === keyword.value && typeChoice.value === searchType.value && !pendingSearch) {
    load(true)
    return
  }
  const target = { path: '/home', query: communityQuery({ q, type: typeChoice.value }) }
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
  router.replace({ path: '/home', query: communityQuery({ sort: order }) })
}
function changeScope(value) {
  router.replace({ path: '/home', query: communityQuery({ scope: value }) })
}
function filterTag(value) {
  router.replace({ path: '/home', query: communityQuery({ tag: value.trim().replace(/^#+/, '') }) })
}
function selectType(value) {
  typeChoice.value = value
  if (!search.value && keyword.value && searchType.value !== value)
    submitSearch(searchTerm.value || keyword.value)
}
let start = null
function touchStart(event) {
  start = scrollY <= 1 ? event.touches[0]?.clientY : null
}
function touchEnd(event) {
  if (start !== null && scrollY <= 1 && event.changedTouches[0]?.clientY - start > 80 && !busy.value)
    load(true)
  start = null
}
</script>

<template>
  <section class="screen home-screen" @touchstart.passive="touchStart" @touchend.passive="touchEnd">
    <div class="discovery">
      <form
        class="finder"
        @submit.prevent="submitSearch(searchTerm)"
        @focusout="!$event.currentTarget.contains($event.relatedTarget) && (search = false)"
      >
        <AppIcon name="search" /><input
          ref="input"
          type="search"
          id="community-search" enterkeyhint="search"
          v-model="searchTerm"
          @focus="search = true"
          @click="search = true"
          placeholder="搜索穿搭、风格或用户"
          maxlength="50"
          autocomplete="off"
          aria-label="搜索社区"
        />
        <button
          v-if="searchTerm"
          type="button"
          @click="$event => { submitSearch(''); typeChoice = 'post' }"
          aria-label="清空"
        >
          <AppIcon name="close" />
        </button>
        <button v-if="search" type="submit" @mousedown.prevent>搜索</button>
        <button v-else type="button" class="key-hint" @click="input.focus(); search = true">{{ shortcutLabel }}</button>
        <button v-if="search" type="button" class="cancel-search" @mousedown.prevent @click="cancelSearch">取消</button>
        <div v-if="search" class="finder-pop" @mousedown.prevent>
          <div class="choices">
            <button
              v-for="(label, key) in { post: '帖子', user: '用户', tag: '标签' }"
              type="button"
              :key="key"
              :aria-pressed="typeChoice === key"
              @click="$event => { selectType(key); input.focus() }"
            >
              {{ label }}
            </button>
          </div>
          <div v-if="recent.length" class="spread">
            <strong>最近搜索</strong><button type="button" @click="remember('')">清除记录</button>
          </div>
          <div class="choices">
            <button type="button" v-for="q in recent" :key="q" @click="submitSearch(q)">{{ q }}</button>
          </div>
        </div>
      </form>
      <button
        type="button"
        class="density icon-button"
        title="切换标准与紧凑排列"
        aria-label="切换排列密度"
        :aria-pressed="dense"
        @click="dense = !dense"
      >
        <AppIcon name="grid" />
      </button>
    </div>
    <div class="categories choices" aria-label="信息流">
      <button
        :aria-pressed="!keyword && !tag && scope === 'all' && sort === 'hot'"
        @click="changeSort('hot')"
      >
        推荐
      </button>
      <button :aria-pressed="scope === 'featured'" @click="changeScope('featured')">精选</button>
      <button :aria-pressed="scope === 'following'" @click="changeScope('following')">关注</button>
      <button :aria-pressed="sort === 'newest'" @click="changeSort('newest')">最新</button>
      <button v-for="item in tags" :key="item" :aria-pressed="tag === item" @click="filterTag(item)">
        {{ item }}
      </button>
      <button aria-label="刷新" @click="load(true)" :disabled="busy"><AppIcon name="refresh" /></button>
    </div>
    <div v-if="keyword || tag" class="spread">
      <h2 class="section-title wrap">
        {{ tag ? '#' + tag : keyword }} · {{ total }} {{ people ? '位用户' : '篇帖子' }}
      </h2>
      <button class="text-button" @click="changeSort('hot')">清除筛选</button>
    </div>
    <div ref="feedArea" class="feed-area">
      <div
        v-if="busy && !rows.length"
        class="skeleton-grid"
        role="status"
        :aria-label="keyword ? '正在搜索社区' : '正在读取信息流'"
      >
        <div class="skeleton" />
        <div class="skeleton" />
      </div>
      <StatusPanel
        v-else-if="error && !rows.length"
        error
        retry
        :title="keyword ? '搜索失败' : '信息流加载失败'"
        :message="error"
        @retry="load(true)"
      />
      <StatusPanel
        v-else-if="keyword && !rows.length"
        :title="people ? '没有找到匹配的用户' : '没有找到匹配的帖子'"
        message="可以换一个关键词再试。"
      />
      <StatusPanel
        v-else-if="!rows.length && scope === 'following'"
        title="关注信息流暂无内容"
        :message="tag ? '试试清除标签或浏览全部帖子。' : '关注的用户发布作品后，就会出现在这里。'"
      >
        <AppButton variant="secondary" @click="changeScope('all')">浏览全部帖子</AppButton>
      </StatusPanel>
      <StatusPanel v-else-if="!rows.length" :title="scope === 'featured' ? '暂无精选帖子' : tag ? '没有符合标签的帖子' : '暂时没有帖子'" />
      <template v-else>
        <div v-if="people" class="community-people">
          <PublicUserRow v-for="user in rows" :key="user.id" :user="user" />
        </div>
        <div v-else class="feed" :style="{ '--feed-columns': count }">
          <div v-for="(group, index) in groups" :key="index" class="feed-column">
            <PostCard
              v-for="(post, i) in group"
              :key="post.id"
              :post="post"
              :to="postLocation(post.id, location)"
              :eager="i === 0"
              @update="(patch) => Object.assign(post, patch)"
              @unavailable="load(true)"
            />
          </div>
        </div>
        <div v-if="hasMore || error" class="feed-end">
          <p v-if="error" class="notice is-error" role="alert">{{ error }}</p>
          <AppButton variant="secondary" :busy="busy" @click="load()">{{
            error ? '重试加载' : '加载更多'
          }}</AppButton>
        </div>
      </template>
    </div>
  </section>
</template>

<style scoped>
@media(max-width:760px),(pointer:coarse),(hover:none) {
  .yida .finder > .key-hint { display:none }
  .yida .finder > button { flex:none; padding-inline:4px; white-space:nowrap }
}
</style>
