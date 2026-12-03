<script setup>
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchSavedOutfits } from '../api/savedOutfits'
import { labelFor } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { savedOutfitsBack } from '../router/wardrobe'
import AppButton from '../components/AppButton.vue'
import AppImage from '../components/AppImage.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const location = computed(() => savedOutfitsBack(route))
const page = computed(() => Number(location.value.query.outfitPage || 1))
const pageSize = 8
const { data, busy, error, run } = useRequest((signal, requestedPage) =>
  fetchSavedOutfits({ page: requestedPage, pageSize }, signal),
)

watch(page, load, { immediate: true })

async function load() {
  const requestedPage = page.value
  const result = await run(requestedPage)
  if (!result || page.value !== requestedPage || route.path !== location.value.path) return
  const lastPage = Math.max(1, Math.ceil(result.total / pageSize))
  if (requestedPage > lastPage) await router.replace(savedOutfitsBack(route, lastPage))
}

function cover(outfit) {
  const item = outfit.items.find(entry => entry.available === true && entry.current)
  return item?.current.thumb_url || item?.current.image_url
}
</script>

<template>
  <section class="screen">
    <header class="page-lead"><h1 class="display">已保存穿搭</h1></header>
    <StatusPanel v-if="busy" loading title="正在读取已保存穿搭" />
    <StatusPanel v-else-if="error" error retry title="已保存穿搭加载失败" :message="error" @retry="load" />
    <template v-else-if="data?.list.length">
      <div class="wardrobe-grid">
        <article v-for="outfit in data.list" :key="outfit.id" class="item-card">
          <RouterLink :to="{ path: '/wardrobe/outfits/' + outfit.id, query: location.query }">
            <AppImage class="item-image" :path="cover(outfit)" />
            <div class="item-card-copy">
              <h2>{{ outfit.name }}</h2>
              <p class="meta wrap">{{ outfit.sceneTags.map(tag => labelFor('occasions', tag)).join('、') || '未设置场合' }}</p>
            </div>
          </RouterLink>
        </article>
      </div>
      <nav v-if="data.total > pageSize" class="spread section" aria-label="已保存穿搭分页">
        <AppButton variant="secondary" :disabled="page <= 1" @click="router.replace(savedOutfitsBack(route, page - 1))">上一页</AppButton>
        <span class="meta" aria-live="polite">第 {{ page }} 页 · 共 {{ data.total }} 套</span>
        <AppButton variant="secondary" :disabled="page * pageSize >= data.total" @click="router.replace(savedOutfitsBack(route, page + 1))">下一页</AppButton>
      </nav>
    </template>
    <StatusPanel v-else-if="data?.total === 0" title="还没有已保存的穿搭" message="从推荐结果保存一套搭配，之后可以在这里查看。">
      <RouterLink to="/outfit" class="button secondary">前往穿搭推荐</RouterLink>
    </StatusPanel>
  </section>
</template>
