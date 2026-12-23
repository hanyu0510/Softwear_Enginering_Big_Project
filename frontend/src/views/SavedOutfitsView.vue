<script setup>
import WardrobeSectionNav from '../components/WardrobeSectionNav.vue'
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchSavedOutfits } from '../api/savedOutfits'
import { session } from '../api/session'
import { labelFor } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { savedOutfitLocation, savedOutfitsBack } from '../router/wardrobe'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import SavedOutfitCollage from '../components/SavedOutfitCollage.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const location = computed(() => savedOutfitsBack(route))
const page = computed(() => Number(location.value.query.outfitPage || 1))
const scene = computed(() => location.value.query.outfitScene || '')
const occasions = computed(() => session.dictionary?.occasions || [])
const createLocation = computed(() => ({ path: '/wardrobe/outfits/new', query: location.value.query }))
const pageSize = 8
const { data, busy, error, run } = useRequest((signal, requestedPage, requestedScene) =>
  fetchSavedOutfits({ page: requestedPage, pageSize, scene: requestedScene }, signal),
)

watch([page, scene], load, { immediate: true })

async function load() {
  const requestedPage = page.value
  const requestedScene = scene.value
  const result = await run(requestedPage, requestedScene)
  if (
    !result ||
    page.value !== requestedPage ||
    scene.value !== requestedScene ||
    route.path !== location.value.path
  )
    return
  const lastPage = Math.max(1, Math.ceil(result.total / result.pageSize))
  if (requestedPage > lastPage) await router.replace(savedOutfitsBack(route, lastPage))
}

function setScene(value) {
  if (value !== scene.value) router.replace(savedOutfitsBack(route, 1, value))
}

function orderedItems(items) {
  return [...items].sort((a, b) => a.position - b.position)
}
</script>

<template>
  <section class="screen saved-library">
    <header class="page-lead outfit-library-heading">
      <h1 class="display">已保存穿搭</h1>
      <RouterLink :to="createLocation" class="button primary"><AppIcon name="plus" />创建穿搭</RouterLink>
    </header>
    <WardrobeSectionNav />
    <div class="outfit-filters section">
      <div class="choice-wrap" role="group" aria-label="筛选穿搭场合">
        <button type="button" class="choice" :aria-pressed="!scene" @click="setScene('')">
          <span>全部场合</span>
        </button>
        <button
          v-for="entry in occasions"
          :key="entry.value"
          type="button"
          class="choice"
          :aria-pressed="scene === entry.value"
          @click="setScene(entry.value)"
        >
          <span>{{ entry.label }}</span>
        </button>
      </div>
      <button
        v-if="scene && data?.list.length && !busy && !error"
        type="button"
        class="text-button"
        @click="setScene('')"
      >
        清除筛选
      </button>
    </div>
    <StatusPanel v-if="busy" loading title="正在加载已保存的穿搭" />
    <StatusPanel v-else-if="error" error retry title="已保存穿搭加载失败" :message="error" @retry="load" />
    <template v-else-if="data?.list.length">
      <div class="wardrobe-grid outfit-covers">
        <article v-for="outfit in data.list" :key="outfit.id" class="item-card">
          <RouterLink :to="savedOutfitLocation(route, outfit.id)">
            <SavedOutfitCollage :items="orderedItems(outfit.items)" cover />
            <div class="item-card-copy">
              <h2>{{ outfit.name }}</h2>
              <p class="meta wrap">
                {{ outfit.items.length }} 件衣物 ·
                {{ outfit.sceneTags.map((tag) => labelFor('occasions', tag)).join('、') || '未设置场合' }}
              </p>
            </div>
          </RouterLink>
        </article>
      </div>
      <nav class="spread section" aria-label="已保存穿搭分页">
        <AppButton
          v-if="data.total > data.pageSize"
          variant="secondary"
          :disabled="data.page <= 1"
          @click="router.replace(savedOutfitsBack(route, data.page - 1))"
          >上一页</AppButton
        >
        <span class="meta" aria-live="polite"
          >第 {{ data.page }} / {{ Math.ceil(data.total / data.pageSize) }} 页 · 共 {{ data.total }} 套</span
        >
        <AppButton
          v-if="data.total > data.pageSize"
          variant="secondary"
          :disabled="data.page * data.pageSize >= data.total"
          @click="router.replace(savedOutfitsBack(route, data.page + 1))"
          >下一页</AppButton
        >
      </nav>
    </template>
    <StatusPanel
      v-else-if="data?.total === 0 && scene"
      title="这个场合还没有穿搭"
      message="换一个场合看看，或查看全部穿搭。"
    >
      <AppButton variant="secondary" @click="setScene('')">清除筛选</AppButton>
    </StatusPanel>
    <StatusPanel
      v-else-if="data?.total === 0"
      title="还没有已保存的穿搭"
      message="可以用衣橱里的单品组一套，也可以从推荐结果保存。"
    >
      <div class="actions">
        <RouterLink :to="createLocation" class="button primary">创建穿搭</RouterLink>
        <RouterLink to="/outfit" class="button secondary">前往推荐</RouterLink>
      </div>
    </StatusPanel>
  </section>
</template>

<style scoped>
.outfit-library-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px 24px;
}
.outfit-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0 12px;
}
.outfit-filters .choice[aria-pressed='true'] span {
  border-color: var(--brand-pressed);
  box-shadow: inset 0 0 0 1px var(--brand-pressed);
}
</style>
