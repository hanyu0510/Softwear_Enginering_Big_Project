<script setup>
import { computed, nextTick, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchRecommendationHistory } from '../api/recommendation'
import { labelFor } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { pageNumber, pageQuery } from '../router/profile'
import { historyResultQuery } from '../router/recommendation'
import AppButton from '../components/AppButton.vue'
import AppImage from '../components/AppImage.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const page = computed(() => pageNumber(route.query.page))
const pageSize = 8
const { data, busy, error, run } = useRequest((signal, page) => fetchRecommendationHistory({ page, pageSize }, signal))
const dateFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })
// Browser back can restore scroll before the list has finished loading and laid out.
let savedScroll = history.state?.current === route.fullPath && history.state?.forward?.startsWith('/outfit/results/')
  ? history.state.scroll
  : null

function pageLocation(number) { return { path: '/outfit/history', query: pageQuery(number) } }
function resultLink(entry) {
  return { path: '/outfit/results/' + encodeURIComponent(entry.id), query: historyResultQuery(page.value) }
}
function summary(entry) {
  return entry.sceneText?.trim() || (entry.parsed?.scene && labelFor('occasions', entry.parsed.scene)) || '穿搭推荐'
}
function dateText(value) {
  const timestamp = Date.parse(value)
  return Number.isFinite(timestamp) ? dateFormat.format(timestamp) : '生成时间未提供'
}
function covers(entry) { return entry.items.filter(item => item.available === true && item.imageUrl).slice(0, 3) }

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
      <h1 class="display">推荐历史</h1>
      <p class="body-small muted">查看之前生成的搭配，继续保存或重新推荐。</p>
    </header>
    <StatusPanel v-if="busy" loading title="正在读取推荐历史" />
    <StatusPanel v-else-if="error" error retry title="推荐历史加载失败" :message="error" @retry="load" />
    <StatusPanel v-else-if="data?.total === 0" title="还没有推荐记录" message="生成一次穿搭推荐后，就能在这里回看。">
      <RouterLink to="/outfit" class="button secondary">前往穿搭推荐</RouterLink>
    </StatusPanel>
    <template v-else-if="data">
      <ul class="history-list">
        <li v-for="entry in data.list" :key="entry.id">
          <article>
            <RouterLink :to="resultLink(entry)" class="history-card">
              <div v-if="covers(entry).length" class="history-covers">
                <AppImage v-for="(item, index) in covers(entry)" :key="index" :path="item.imageUrl" />
              </div>
              <div class="history-copy">
                <time class="meta" :datetime="entry.createdAt">{{ dateText(entry.createdAt) }}</time>
                <h2 class="section-title wrap">{{ summary(entry) }}</h2>
                <p v-if="entry.styleText" class="body-small wrap">{{ entry.styleText }}</p>
                <p v-if="entry.items.length" class="meta wrap">
                  {{ entry.items.map(item => (item.name || '未命名单品') + (item.available === false ? '（已失效）' : '')).join('、') }}
                </p>
                <p v-else class="meta">这次未生成搭配单品。</p>
              </div>
            </RouterLink>
          </article>
        </li>
      </ul>
      <nav v-if="data.total > pageSize" class="spread section" aria-label="推荐历史分页">
        <AppButton variant="secondary" :disabled="page <= 1" @click="router.replace(pageLocation(page - 1))">上一页</AppButton>
        <span class="meta" aria-live="polite">第 {{ page }} 页 · 共 {{ data.total }} 条</span>
        <AppButton variant="secondary" :disabled="page * pageSize >= data.total" @click="router.replace(pageLocation(page + 1))">下一页</AppButton>
      </nav>
    </template>
  </section>
</template>

<style scoped>
.history-list { list-style: none; margin: 0; display: grid; gap: 14px; }
.history-card { display: grid; align-content: start; background: var(--white); border: 1px solid var(--line); border-radius: var(--radius-panel); height: 100%; }
.history-card:hover { border-color: var(--control); }
.history-covers { display: flex; background: var(--oat); height: clamp(96px, 15vw, 160px); border-radius: var(--radius-panel) var(--radius-panel) 0 0; overflow: hidden; }
.history-covers :deep(.image-frame) { flex: 1; min-width: 0; height: 100%; border-radius: 0; }
.history-copy { padding: 14px 16px 16px; display: grid; align-content: start; gap: 4px; min-width: 0; }
@media (min-width: 650px) {
  .history-list { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
