<script setup>
import { computed, nextTick, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchRecommendationHistory } from '../api/recommendation'
import { fetchSavedOutfits } from '../api/savedOutfits'
import { labelFor } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { pageNumber, pageQuery } from '../router/profile'
import { historyResultQuery } from '../router/recommendation'
import {
  recommendationCreatedAt,
  recommendationModeLabel,
  recommendationPreviewItems,
} from '../recommendationConditions'
import AppButton from '../components/AppButton.vue'
import SavedOutfitCollage from '../components/SavedOutfitCollage.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const page = computed(() => pageNumber(route.query.page))
const pageSize = 8
// One read per saved-outfit page, shared by all history cards. Only show verified matches.
const saved = useRequest(async (signal) => {
  const ids = new Set()
  for (let page = 1; !signal.aborted; page++) {
    const data = await fetchSavedOutfits({ page, pageSize: 100 }, signal)
    for (const row of data.list) if (row.sourceType === 'recommendation') ids.add(row.sourceId)
    if (!data.list.length || page * data.pageSize >= data.total) break
  }
  return ids
})
saved.run()
const { data, busy, error, run } = useRequest((signal, page) =>
  fetchRecommendationHistory({ page, pageSize }, signal),
)
// Browser back can restore scroll before the list has finished loading and laid out.
let savedScroll =
  history.state?.current === route.fullPath && history.state?.forward?.startsWith('/outfit/results/')
    ? history.state.scroll
    : null

function pageLocation(number) {
  return { path: '/outfit/history', query: pageQuery(number) }
}
function resultLink(entry) {
  return { path: '/outfit/results/' + encodeURIComponent(entry.id), query: historyResultQuery(page.value) }
}
function summary(entry) {
  return (
    entry.sceneText?.trim() ||
    (entry.parsed?.scene && labelFor('occasions', entry.parsed.scene)) ||
    '穿搭推荐'
  )
}
const entries = computed(() =>
  (data.value?.list || []).map((entry) => ({
    ...entry,
    cover: recommendationPreviewItems(entry.items.slice(0, 3)),
    created: recommendationCreatedAt(entry.createdAt),
    mode: recommendationModeLabel(entry.modelStatus),
    wish: entry.items.some((item) => item.source === 'wish'),
    unavailable: entry.items.filter((item) => item.available === false).length,
  })),
)

async function load() {
  const requestedPage = page.value
  const result = await run(requestedPage)
  if (!result || page.value !== requestedPage || route.path !== '/outfit/history') return
  const last = Math.max(1, Math.ceil(result.total / pageSize))
  if (requestedPage > last) {
    savedScroll = null
    await router.replace(pageLocation(last))
  } else if (savedScroll) {
    const position = savedScroll
    savedScroll = null
    await nextTick()
    if (route.path === '/outfit/history' && page.value === requestedPage) window.scrollTo(position)
  }
}

watch(page, load, { immediate: true })
</script>

<template>
  <section class="screen history-screen">
    <header class="page-lead">
      <h1 class="visually-hidden">推荐历史</h1>
      <p class="body-small muted">按时间查看搭配方案。生成的图片请到效果图历史查看。</p>
      <button v-if="saved.error.value" class="text-button" @click="saved.run()">
        已保存状态暂不可用，重试
      </button>
    </header>
    <StatusPanel v-if="busy" loading title="正在读取推荐历史" />
    <StatusPanel v-else-if="error" error retry title="推荐历史加载失败" :message="error" @retry="load" />
    <StatusPanel
      v-else-if="data?.total === 0"
      title="还没有推荐记录"
      message="生成一次穿搭推荐后，就能在这里回看。"
    >
      <RouterLink to="/outfit" class="button secondary">前往穿搭推荐</RouterLink>
    </StatusPanel>
    <template v-else-if="data">
      <ul class="history-list" aria-label="按时间查看搭配">
        <li v-for="entry in entries" :key="entry.id">
          <article>
            <RouterLink :to="resultLink(entry)" class="history-card">
              <SavedOutfitCollage class="history-cover" :items="entry.cover" cover aria-hidden="true" />
              <div class="history-copy">
                <time v-if="entry.created" class="meta" :datetime="entry.createdAt">{{ entry.created }}</time>
                <h2 class="section-title wrap">{{ summary(entry) }}</h2>
                <span class="history-open">查看搭配详情 ↗</span>
                <p v-if="entry.styleText" class="body-small wrap">{{ entry.styleText }}</p>
                <div class="history-tags">
                  <span v-if="saved.data.value?.has(entry.id)" class="tag">已保存</span>
                  <span v-if="entry.mode" class="tag">{{ entry.mode }}</span>
                  <span class="meta">{{
                    entry.items.length ? entry.items.length + ' 件单品' : '未生成单品'
                  }}</span>
                  <span v-if="entry.wish" class="meta">含心愿衣物</span>
                  <span v-if="entry.unavailable" class="tag warning">{{ entry.unavailable }} 件已失效</span>
                </div>
              </div>
            </RouterLink>
          </article>
        </li>
      </ul>
      <nav v-if="data.total > pageSize" class="spread section" aria-label="推荐历史分页">
        <AppButton variant="secondary" :disabled="page <= 1" @click="router.replace(pageLocation(page - 1))"
          >上一页</AppButton
        >
        <span class="meta" aria-live="polite">第 {{ page }} 页 · 共 {{ data.total }} 条</span>
        <AppButton
          variant="secondary"
          :disabled="page * pageSize >= data.total"
          @click="router.replace(pageLocation(page + 1))"
          >下一页</AppButton
        >
      </nav>
    </template>
  </section>
</template>

<style scoped>
.history-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 14px;
}
.history-list article {
  height: 100%;
}
.history-card {
  display: grid;
  grid-template-columns: minmax(0, 0.9fr) minmax(0, 1.1fr);
  background: var(--white);
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  height: 100%;
  overflow: hidden;
}
.history-card:hover {
  border-color: var(--control);
}
.history-cover {
  width: 100%;
  min-width: 0;
  height: 100%;
  min-height: 135px;
  max-height: 160px;
  padding: 5px;
}
.history-copy {
  padding: 12px 14px;
  display: grid;
  align-content: center;
  gap: 4px;
  min-width: 0;
}
.history-tags {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px 8px;
  margin-top: 4px;
}
.history-copy h2 {
  font-size: 0.96rem;
}
@media (max-width: 420px) {
  .history-copy {
    padding-inline: 9px;
  }
}
@media (min-width: 650px) {
  .history-list {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
.history-open { order:5; font-size:13px; font-weight:600; color:var(--brand-pressed) }
.history-card .history-copy h2 { display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden }

</style>
