<script setup>
import WardrobeRecap from '../components/WardrobeRecap.vue'
import { computed, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { api, loadIdentity, session } from '../api/session'
import { describeError, query } from '../api/http'
import { labelFor, searchWardrobe } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { useWardrobeSelection } from '../composables/useWardrobeSelection'
import { notify } from '../composables/useFeedback'
import { savedOutfitsBack, wardrobeFilters, wardrobeQuery } from '../router/wardrobe'
import AppIcon from '../components/AppIcon.vue'
import AppButton from '../components/AppButton.vue'
import AppImage from '../components/AppImage.vue'
import AppSheet from '../components/AppSheet.vue'
import StatusPanel from '../components/StatusPanel.vue'
import WardrobeBatchSheet from '../components/WardrobeBatchSheet.vue'
import WardrobeSectionNav from '../components/WardrobeSectionNav.vue'

const route = useRoute()
const router = useRouter()
const locationQuery = computed(() => wardrobeQuery(route.query))
const filters = computed(() =>
  Object.fromEntries(wardrobeFilters.map((key) => [key, locationQuery.value[key] || ''])),
)
const natural = computed(() => locationQuery.value.mode === 'natural')
const naturalTerm = computed(() => locationQuery.value.q || '')
const labels = { category: '分类', keyword: '关键词', season: '季节', color: '颜色' }
const filterTags = computed(() =>
  wardrobeFilters
    .filter((key) => filters.value[key])
    .map((key) => {
      const value = filters.value[key]
      const label =
        key === 'category'
          ? labelFor('categories', value)
          : key === 'season'
            ? labelFor('seasons', value)
            : value
      return { key, label: labels[key], value: label }
    }),
)
const page = computed(() => {
  const value = Number(route.query.page)
  return Number.isSafeInteger(value) && value > 0 ? value : 1
})
const pageSize = 20
const toolsOpen = ref(false)
const previousItems = ref([])
const favBusy = reactive(new Set())
async function favorite(item) {
  if (favBusy.has(item.id) || busy.value) return
  favBusy.add(item.id)
  try {
    const saved = await api('/items/' + encodeURIComponent(item.id), {
      method: 'PATCH',
      body: { is_favorite: !item.is_favorite },
    })
    if (data.value)
      data.value = { ...data.value, list: data.value.list.map((x) => (x.id === saved.id ? saved : x)) }
  } catch (e) {
    if (e.kind !== 'stale') notify(describeError(e))
  } finally {
    favBusy.delete(item.id)
  }
}
const text = ref('')
const showFilters = ref(false)
const batch = ref(false)
const editBatch = ref(false)
const { selected, ids, limit, selectionNotice, add, toggle, clear } = useWardrobeSelection()
const draft = reactive({ season: '', color: '' })
const { data, error, busy, run, cancel } = useRequest((signal, options, term) =>
  term
    ? searchWardrobe({ query: term, page: options.page, pageSize: options.pageSize }, signal)
    : api('/items' + query(options), { signal }),
)
const { data: inventory, run: totalCount } = useRequest((signal) =>
  api('/items?page=1&pageSize=1', { signal }),
)
const intentTerms = computed(() => {
  if (!natural.value) return []
  const terms = data.value?.intent?.recognizedTerms
  return Array.isArray(terms)
    ? [...new Set(terms.filter((term) => typeof term === 'string' && term.trim()))]
    : []
})
let pendingQuery
totalCount()
watch(
  () => route.query,
  () => {
    if (route.path !== '/wardrobe') return
    text.value = natural.value ? naturalTerm.value : filters.value.keyword
    load()
  },
  { immediate: true },
)

async function load() {
  if (natural.value && !naturalTerm.value) {
    previousItems.value = []
    cancel()
    return
  }
  const requestedPage = page.value
  const result = await run({ ...filters.value, page: requestedPage, pageSize }, naturalTerm.value)
  if (!result || route.path !== '/wardrobe') return
  previousItems.value = []
  const lastPage = Math.max(1, Math.ceil(result.total / pageSize))
  if (requestedPage > lastPage) setPage(lastPage)
}

async function navigate(values) {
  const next = wardrobeQuery(values)
  const location = { path: '/wardrobe', query: next }
  if (router.resolve(location).fullPath === route.fullPath && !pendingQuery) return
  previousItems.value = data.value?.list || previousItems.value
  cancel()
  pendingQuery = next
  try {
    await router.replace(location)
    // Returning to the current URL can cancel a still-pending navigation.
    if (pendingQuery === next && !busy.value && !data.value && !error.value) load()
  } finally {
    if (pendingQuery === next) pendingQuery = null
  }
}

function update(patch) {
  navigate({ ...(pendingQuery || filters.value), ...patch, page: '' })
}
function setPage(value) {
  navigate({ ...locationQuery.value, page: value === 1 ? '' : String(value) })
}
function clearFilters() {
  text.value = ''
  navigate({})
}
function withContext(path) {
  return { path, query: wardrobeQuery(route.query) }
}
function changeMode(useNatural) {
  if ((pendingQuery?.mode === 'natural' || (!pendingQuery && natural.value)) === useNatural) return
  text.value = ''
  navigate(useNatural ? { mode: 'natural' } : {})
}
function submitSearch() {
  const value = text.value.trim()
  text.value = value
  if (!natural.value) update({ keyword: value })
  else if (value && value === naturalTerm.value && !busy.value) load()
  else if (value) navigate({ mode: 'natural', q: value })
  else clearFilters()
}
function matchSummary(item) {
  return Array.isArray(item.matchReasons)
    ? item.matchReasons
        .filter((reason) => typeof reason === 'string' && reason.trim())
        .slice(0, 2)
        .join(' · ')
    : ''
}
function openFilters() {
  Object.assign(draft, { season: filters.value.season, color: filters.value.color })
  showFilters.value = true
}
function applyFilters() {
  update({ ...draft, color: draft.color.trim() })
  showFilters.value = false
}
function toggleBatch() {
  batch.value = !batch.value
  if (!batch.value) clear()
}
function batchSaved(count) {
  clear()
  notify(`已更新 ${count} 件衣物`)
  load()
}
const retry = () => {
  totalCount()
  load()
}
</script>

<template>
  <section class="screen wardrobe-screen">
    <header class="wardrobe-banner compact-banner">
      <div>
        <h1 class="display">我的衣橱</h1>
        <p class="body-small muted" v-if="inventory">{{ inventory.total }} 件衣物</p>
      </div>
      <div class="actions wardrobe-banner-actions">
        <WardrobeRecap />
        <RouterLink :to="withContext('/wardrobe/new')" class="button primary"
          ><AppIcon name="plus" />添加衣物</RouterLink
        >
        <button
          class="icon-button"
          aria-label="衣橱管理"
          :aria-expanded="toolsOpen"
          @click="toolsOpen = !toolsOpen"
        >
          <AppIcon name="more" />
        </button>
      </div>
    </header>
    <div v-show="toolsOpen" class="closet-menu actions">
      <RouterLink :to="withContext('/wardrobe/insights')" class="button secondary">衣橱体检</RouterLink>
      <AppButton
        v-if="!batch"
        variant="secondary"
        @click="$event => { toggleBatch(); toolsOpen = false }"
        >批量管理</AppButton
      >
    </div>
    <WardrobeSectionNav />
    <div class="wardrobe-modes actions" role="group" aria-label="衣橱搜索模式">
      <button class="text-button" type="button" :aria-pressed="!natural" @click="changeMode(false)">
        普通搜索
      </button>
      <button class="text-button" type="button" :aria-pressed="natural" @click="changeMode(true)">
        自然语言搜索
      </button>
    </div>
    <div class="wardrobe-controls">
      <div v-if="!natural && session.dictionary" class="underline-nav" aria-label="衣物分类">
        <button
          v-for="entry in [{ value: '', label: '全部' }, ...session.dictionary.categories]"
          :key="entry.value"
          type="button"
          :aria-pressed="filters.category === entry.value"
          @click="update({ category: entry.value })"
        >
          {{ entry.label }}
        </button>
      </div>
      <p v-else-if="!natural && session.detailsError" class="notice is-error" role="alert">
        {{ session.detailsError }} <button class="text-button" @click="loadIdentity">重试字典</button>
      </p>
      <form
        class="search-row wardrobe-search"
        :class="{ 'natural-search': natural }"
        @submit.prevent="submitSearch"
      >
        <label class="visually-hidden" for="wardrobe-search">{{
          natural ? '自然语言查询' : '搜索衣物'
        }}</label>
        <input
          id="wardrobe-search"
          v-model="text"
          class="control"
          type="search"
          :placeholder="natural ? '例如：秋季通勤的浅色上衣' : '搜索名称或颜色'"
          :maxlength="natural ? 200 : 120"
        />
        <AppButton type="submit" variant="secondary">搜索</AppButton>
        <AppButton v-if="!natural" variant="secondary" @click="openFilters"
          ><AppIcon name="filter" />筛选{{ filters.season || filters.color ? ' · 已选' : '' }}</AppButton
        >
      </form>
    </div>
    <div v-if="natural && naturalTerm" class="wardrobe-filter-bar spread">
      <h2 class="section-title">自然语言搜索结果</h2>
      <button class="text-button" type="button" @click="clearFilters">清空搜索</button>
    </div>
    <div v-if="natural && !busy && !error && data" class="wardrobe-filter-bar" aria-label="搜索条件">
      <p v-if="intentTerms.length" class="meta">已识别</p>
      <span v-for="term in intentTerms" :key="term" class="tag wrap">{{ term }}</span>
      <span v-if="data.intent?.keyword" class="tag wrap">关键词 · {{ data.intent.keyword }}</span>
    </div>
    <p v-if="natural && !busy && !error && data?.intent?.notice" class="meta" role="status">
      {{ data.intent.notice }}
    </p>
    <div v-if="filterTags.length" class="wardrobe-filter-bar" role="group" aria-label="已生效筛选">
      <button
        v-for="tag in filterTags"
        :key="tag.key"
        class="wardrobe-filter-chip"
        type="button"
        :aria-label="'移除' + tag.label + '：' + tag.value"
        @click="update({ [tag.key]: '' })"
      >
        <span>{{ tag.label }} · {{ tag.value }}</span
        ><AppIcon name="close" />
      </button>
      <button class="text-button" type="button" @click="clearFilters">清空全部</button>
    </div>
    <section v-if="batch" class="batch-toolbar" aria-label="批量衣物选择">
      <div class="batch-count">
        <p class="body-small" aria-live="polite">
          <strong>已选择 {{ ids.length }} 件衣物</strong>
        </p>
        <p class="meta">最多选 {{ limit }} 件。翻页或筛选不会取消选择。</p>
      </div>
      <div class="actions batch-actions">
        <button
          class="text-button"
          type="button"
          :disabled="busy || !!error || !data?.list.length"
          @click="add(data.list.map((item) => item.id))"
        >
          全选当前页
        </button>
        <button class="text-button" type="button" :disabled="!ids.length" @click="clear">清空选择</button>
        <button class="text-button" type="button" @click="toggleBatch">退出管理</button>
        <AppButton :disabled="!ids.length" @click="editBatch = true">编辑所选</AppButton>
      </div>
      <p v-if="selectionNotice" class="meta" role="status">{{ selectionNotice }}</p>
    </section>
    <StatusPanel v-if="busy && natural" loading title="正在查找衣物…" />
    <StatusPanel v-else-if="busy && !previousItems.length && !data" loading title="正在加载衣橱" />
    <StatusPanel v-else-if="error" error retry title="衣橱加载失败" :message="error" @retry="retry" />
    <template v-else-if="data?.list.length || previousItems.length">
      <TransitionGroup tag="div" class="wardrobe-grid" name="reorder" :aria-busy="busy" :inert="busy">
        <article
          v-for="item in data?.list || previousItems"
          :key="item.id"
          class="item-card"
          :class="{ 'batch-selected': batch && selected.has(item.id) }"
        >
          <component
            :is="batch ? 'button' : RouterLink"
            v-bind="
              batch
                ? {
                    type: 'button',
                    class: 'batch-card',
                    'aria-pressed': selected.has(item.id),
                    'aria-label': item.name,
                  }
                : { to: withContext('/wardrobe/items/' + item.id) }
            "
            @click="batch && toggle(item.id)"
          >
            <AppImage
              class="item-image"
              :path="item.thumb_url || item.image_url"
              :alt="batch ? '' : item.name"
            />
            <span v-if="batch" class="batch-marker" aria-hidden="true"
              ><AppIcon v-if="selected.has(item.id)" name="check"
            /></span>
            <div class="item-card-copy">
              <h2 :title="item.name">{{ item.name }}</h2>
              <p class="meta">
                {{ labelFor('categories', item.category) }}
                {{
                  item.season?.length ? '· ' + item.season.map((x) => labelFor('seasons', x)).join('、') : ''
                }}
              </p>
              <span v-if="item.verify_status !== 'confirmed'" class="tag warning">{{
                labelFor('verifyStatuses', item.verify_status)
              }}</span>
              <p v-if="natural && matchSummary(item)" class="meta wrap">匹配 · {{ matchSummary(item) }}</p>
            </div>
          </component>
          <button
            v-if="!batch && item.verify_status === 'confirmed'"
            class="icon-button fav-item"
            :aria-label="'收藏衣物 ' + item.name"
            :aria-pressed="!!item.is_favorite"
            :disabled="favBusy.has(item.id)"
            @click="favorite(item)"
          >
            <AppIcon name="heart" />
          </button>
        </article>
      </TransitionGroup>
      <div v-if="data && (data.total > pageSize || page > 1)" class="spread section" aria-label="衣橱分页">
        <AppButton variant="secondary" :disabled="page <= 1" @click="setPage(page - 1)">上一页</AppButton>
        <span class="meta">第 {{ page }} 页 · 共 {{ data.total }} 件</span>
        <AppButton variant="secondary" :disabled="page * pageSize >= data.total" @click="setPage(page + 1)"
          >下一页</AppButton
        >
      </div>
    </template>
    <StatusPanel
      v-else-if="natural && !naturalTerm"
      title="用一句话搜索衣物"
      message="试试「保暖的外套」或「我收藏的衣物」。"
    />
    <StatusPanel v-else-if="natural" title="没有找到匹配的衣物" message="可以换一种描述再试。" />
    <StatusPanel
      v-else-if="filterTags.length"
      title="暂时没有符合条件的衣物"
      message="可以移除部分条件，或清空筛选。"
    >
      <AppButton variant="secondary" @click="clearFilters">清除筛选</AppButton>
    </StatusPanel>
    <StatusPanel v-else title="衣橱里还没有衣物" message="上传一张照片，添加你的第一件衣物。">
      <RouterLink :to="withContext('/wardrobe/new')" class="button secondary">添加衣物</RouterLink>
    </StatusPanel>
    <AppSheet v-model="showFilters" title="筛选衣物">
      <form class="stack" @submit.prevent="applyFilters">
        <div class="field">
          <label for="filter-season">季节</label
          ><select id="filter-season" v-model="draft.season" class="control">
            <option value="">全部</option>
            <option v-for="entry in session.dictionary?.seasons" :key="entry.value" :value="entry.value">
              {{ entry.label }}
            </option>
          </select>
        </div>
        <div class="field">
          <label for="filter-color">衣物颜色</label
          ><input
            id="filter-color"
            v-model="draft.color"
            class="control"
            placeholder="例如：米白色"
            maxlength="32"
          />
        </div>
        <AppButton type="submit" class="full">应用筛选</AppButton>
      </form>
    </AppSheet>
    <WardrobeBatchSheet v-model="editBatch" :item-ids="ids" @saved="batchSaved" />
  </section>
</template>

<style scoped>
.wardrobe-banner-actions .button {
  min-width: 0;
  margin: 0;
}
@media (max-width: 560px) {
  .wardrobe-banner.compact-banner {
    flex-direction: column;
    align-items: stretch;
  }
  .wardrobe-banner-actions.actions {
    display: grid;
    grid-template-columns: 1fr 1fr auto;
    gap: 6px;
    width: 100%;
  }
}
.wardrobe-tools {
  margin-top: 8px;
}
.batch-toolbar {
  position: sticky;
  top: var(--top);
  z-index: 3;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 12px;
  margin: 12px 0;
  padding: 8px 12px;
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: var(--radius);
}
.batch-toolbar > [role='status'] {
  flex-basis: 100%;
}
.batch-toolbar .text-button:disabled {
  opacity: 0.55;
}
.batch-card {
  display: block;
  position: relative;
  width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  text-align: start;
}
.batch-card:focus-visible {
  outline-offset: -3px;
}
.batch-selected {
  box-shadow: 0 0 0 2px var(--brand);
}
.batch-marker {
  display: grid;
  place-items: center;
  position: absolute;
  inset: 8px 8px auto auto;
  width: 25px;
  height: 25px;
  border: 1px solid var(--control);
  border-radius: 50%;
  background: var(--white);
}
.batch-selected .batch-marker {
  background: var(--brand-pressed);
  color: var(--white);
  border-color: var(--brand-pressed);
}
.batch-marker .icon {
  width: 16px;
  height: 16px;
}
@media (max-width: 560px) {
  .batch-actions {
    width: 100%;
    justify-content: space-between;
    gap: 0 3px;
  }
  .batch-actions .text-button {
    padding-inline: 2px;
    font-size: 0.8125rem;
  }
  .batch-actions .brand-button {
    padding-inline: 8px;
    font-size: 0.8125rem;
  }
}
</style>
