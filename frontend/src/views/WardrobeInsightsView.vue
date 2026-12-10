<script setup>
import { computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { fetchWardrobeInsights, labelFor } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { insightItemLocation, insightsLocation, wardrobeQuery } from '../router/wardrobe'
import AppImage from '../components/AppImage.vue'
import StatusPanel from '../components/StatusPanel.vue'
import WardrobeAuditPanel from '../components/WardrobeAuditPanel.vue'

const route = useRoute()
const { data, busy, error, run, cancel } = useRequest(fetchWardrobeInsights)
const organizing = computed(() => typeof route.query.audit === 'string')
watch(organizing, value => value ? cancel() : run(), { immediate: true })

const colorGroups = {
  white: ['白色', '#faf6eb'], black: ['黑色', '#383431'], gray: ['灰色', '#96918d'],
  beige: ['米色', '#d6c2a2'], brown: ['棕色', '#93745c'], blue: ['蓝色', '#70889d'],
  red: ['红色', '#a8564d'], pink: ['粉色', '#c59097'], green: ['绿色', '#76886e'],
  yellow: ['黄色', '#cba445'], purple: ['紫色', '#a185a1'],
}

const distributions = computed(() => [
  { title: '类别分布', rows: data.value.categoryDistribution, label: key => key === 'uncategorized' ? '未分类' : labelFor('categories', key) },
  { title: '颜色分布', rows: data.value.colorDistribution, label: key => colorGroups[key]?.[0] || '其他／未分类', swatches: true },
  { title: '季节分布', rows: data.value.seasonDistribution, label: key => labelFor('seasons', key) },
])

const usage = computed(() => [
  { title: '使用较多的衣物', items: data.value.topUsedItems, empty: '当前没有可用衣物出现在已保存穿搭中。', top: true },
  { title: '尚未加入已保存穿搭', items: data.value.unusedItemList, empty: '所有已确认衣物都参与了已保存穿搭。' },
])

</script>

<template>
  <section class="screen insights-screen">
    <header class="page-lead">
      <h1 class="display">衣橱体检</h1>
      <p class="body-small muted">{{ organizing ? '查看检查结果，逐类整理你的衣橱。' : '统计你已确认的衣物，以及它们在已保存穿搭中的参与情况。' }}</p>
    </header>
    <nav class="insights-switch" aria-label="衣橱体检区域">
      <RouterLink :to="insightsLocation(route.query)" :aria-current="!organizing ? 'page' : undefined" exact-active-class="">衣橱概览</RouterLink>
      <RouterLink :to="insightsLocation(route.query, 'duplicates')" :aria-current="organizing ? 'page' : undefined" exact-active-class="">待整理</RouterLink>
    </nav>
    <WardrobeAuditPanel v-if="organizing" />
    <StatusPanel v-else-if="busy" loading title="正在读取衣橱统计" />
    <StatusPanel v-else-if="error" error retry title="衣橱统计加载失败" :message="error" @retry="run" />
    <template v-else-if="data">
      <dl class="insights-totals" aria-label="衣橱概况">
        <div><dt>已确认衣物</dt><dd>{{ data.summary.totalItems }}<small> 件</small></dd></div>
        <div><dt>收藏衣物</dt><dd>{{ data.summary.favoriteItems }}<small> 件</small></dd></div>
        <div><dt>已保存穿搭</dt><dd>{{ data.summary.savedOutfits }}<small> 套</small></dd></div>
      </dl>
      <StatusPanel v-if="!data.summary.totalItems" class="section" title="还没有可统计的衣物" message="添加并确认衣物后，这里会显示你的衣橱分布。">
        <RouterLink :to="{ path: '/wardrobe/new', query: wardrobeQuery(route.query) }" class="button secondary">添加衣物</RouterLink>
      </StatusPanel>
      <p v-if="data.summary.totalItems" class="meta insights-denominator">比例以 {{ data.summary.totalItems }} 件已确认衣物为分母。同一件衣物可以计入多个季节。</p>
      <div v-if="data.summary.totalItems" class="insights-distributions">
        <section v-for="group in distributions" :key="group.title" class="insights-panel">
          <h2 class="section-title">{{ group.title }}</h2>
          <ul v-if="group.rows.length" class="distribution-list">
            <li v-for="row in group.rows" :key="row.key">
              <div class="spread body-small">
                <span class="distribution-label wrap">
                  <i v-if="group.swatches" class="color-swatch" :style="{ backgroundColor: colorGroups[row.key]?.[1] || 'var(--oat)' }" aria-hidden="true" />
                  {{ group.label(row.key) }}
                </span>
                <span class="meta">{{ row.count }} 件 · {{ row.ratio }}%</span>
              </div>
              <div class="distribution-track" aria-hidden="true"><span :style="{ width: row.ratio + '%' }" /></div>
            </li>
          </ul>
          <p v-else class="body-small muted">暂无分布数据。</p>
        </section>
      </div>
      <section v-if="data.summary.totalItems || data.summary.hasOutfitData" class="insights-panel insight-usage">
        <h2 class="section-title">已保存穿搭中的单品使用</h2>
        <p class="body-small muted">{{ data.note }}</p>
        <template v-if="data.summary.hasOutfitData && data.summary.totalItems">
          <p class="body-small">已参与 {{ data.summary.usedItems }} 件（{{ data.summary.participationRate }}%），尚未参与 {{ data.summary.unusedItems }} 件。</p>
          <p class="meta">使用次数按衣物出现在已保存穿搭中的次数计算。</p>
          <div class="insights-usage-groups">
            <section v-for="group in usage" :key="group.title">
              <h3 class="body-small">{{ group.title }}</h3>
              <ul v-if="group.items.length" class="insight-items">
                <li v-for="item in group.items" :key="item.id">
                  <RouterLink :to="insightItemLocation(route.query, item.id)">
                    <AppImage :path="item.thumb_url || item.image_url" />
                    <span class="wrap">{{ item.name }}<small v-if="group.top" class="meta">参与 {{ item.usageCount }} 套</small></span>
                  </RouterLink>
                </li>
              </ul>
              <p v-else class="meta">{{ group.empty }}</p>
            </section>
          </div>
        </template>
        <p v-else-if="data.summary.hasOutfitData" class="body-small muted">现有已保存穿搭没有仍可统计的衣物。</p>
        <RouterLink v-else to="/outfit" class="button secondary">前往穿搭推荐</RouterLink>
      </section>
    </template>
  </section>
</template>

<style scoped>
.insights-switch { display: flex; gap: 8px; margin-bottom: 20px; border-bottom: 1px solid var(--line); }
.insights-switch a { display: grid; place-items: center; min-height: var(--touch); padding: 0 16px; color: var(--muted); border-bottom: 2px solid transparent; }
.insights-switch a[aria-current="page"] { border-color: var(--brand); color: var(--brand-pressed); font-weight: 650; }
.insights-totals, .insights-distributions, .insights-usage-groups { display: grid; gap: 12px; }
.insights-totals { grid-template-columns: repeat(3, minmax(0, 1fr)); margin: 0; }
.insights-totals div, .insights-panel { padding: clamp(12px, 2vw, 22px); background: var(--white); border: 1px solid var(--line); border-radius: var(--radius-panel); }
.insights-totals dt { color: var(--muted); font-size: .8125rem; }
.insights-totals dd { margin: 0; font: 1.65rem/1.2 var(--serif); overflow-wrap: anywhere; }
.insights-totals small { font: .75rem var(--sans); }
.insights-denominator { margin: 14px 0; }
.insights-panel { display: grid; align-content: start; gap: 10px; }
.distribution-list, .insight-items { display: grid; gap: 10px; list-style: none; margin: 0; }
.distribution-label { display: flex; align-items: center; gap: 8px; }
.color-swatch { flex: 0 0 12px; height: 12px; border: 1px solid var(--control); border-radius: 50%; }
.distribution-track { height: 6px; margin-top: 4px; background: var(--oat); border-radius: 3px; overflow: hidden; }
.distribution-track span { display: block; height: 100%; background: var(--brand); }
.insight-usage { margin-top: 16px; }
.insight-usage > .button { justify-self: start; }
.insight-items { margin-top: 8px; }
.insight-items a { display: grid; grid-template-columns: 44px minmax(0, 1fr); gap: 10px; align-items: center; min-height: var(--touch); font-size: .875rem; color: var(--brand-pressed); }
.insight-items :deep(.image-frame) { height: 44px; border-radius: var(--radius); }
.insight-items small { display: block; }
@media (min-width: 700px) {
  .insights-distributions { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .insights-usage-groups { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 24px; }
}
</style>
