<script setup>
import SavedOutfitCollage from '../components/SavedOutfitCollage.vue'
import { computed, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { describeError } from '../api/http'
import { fetchSavedOutfit, removeSavedOutfit } from '../api/savedOutfits'
import { labelFor } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import { returnToList, savedOutfitLocation, savedOutfitsBack } from '../router/wardrobe'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AppImage from '../components/AppImage.vue'
import RemoveDialog from '../components/RemoveDialog.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const id = route.params.id
const { data: outfit, busy, error, failure, run } = useRequest((signal) => fetchSavedOutfit(id, signal))
const items = computed(() => [...(outfit.value?.items || [])].sort((a, b) => a.position - b.position))
const sources = new Map([
  ['manual', '手动创建'],
  ['recommendation', '推荐保存'],
  ['try_on', '试穿保存'],
])
const showRemoval = ref(false)
const removing = ref(false)
const removeError = ref('')
let active = true
onScopeDispose(() => {
  active = false
})
watch(showRemoval, (open) => {
  if (!open) removeError.value = ''
})
run()

async function remove() {
  if (!showRemoval.value || removing.value) return
  removing.value = true
  removeError.value = ''
  try {
    await removeSavedOutfit(id)
    if (active) {
      showRemoval.value = false
      notify('穿搭已删除')
      await returnToList(router, savedOutfitsBack(route))
    }
  } catch (problem) {
    if (active && problem.kind !== 'stale') removeError.value = describeError(problem)
  } finally {
    removing.value = false
  }
}
</script>

<template>
  <section v-if="busy || error" class="screen screen-form">
    <StatusPanel v-if="busy" loading title="正在读取穿搭" />
    <StatusPanel v-else-if="failure?.status === 404" title="穿搭已不存在或不可查看">
      <RouterLink :to="savedOutfitsBack(route)" class="button secondary">返回已保存穿搭</RouterLink>
    </StatusPanel>
    <StatusPanel v-else error retry title="穿搭加载失败" :message="error" @retry="run" />
  </section>
  <article v-else-if="outfit" class="screen">
    <header class="page-lead outfit-detail-heading">
      <div>
        <h1 class="display wrap">{{ outfit.name }}</h1>
        <p class="body-small muted wrap">
          场合 · {{ outfit.sceneTags.map((tag) => labelFor('occasions', tag)).join('、') || '未设置' }}
        </p>
        <div class="outfit-meta">
          <span class="tag">{{ items.length }} 件衣物</span
          ><span class="tag">{{ sources.get(outfit.sourceType) || '来源未标明' }}</span>
        </div>
      </div>
      <RouterLink
        class="button primary"
        :to="{ ...savedOutfitLocation(route), path: savedOutfitLocation(route).path + '/edit' }"
      >
        <AppIcon name="edit" />编辑穿搭
      </RouterLink>
      <RouterLink class="button secondary" :to="{ path: '/posts/new', query: { outfit: id } }"
        >分享到社区</RouterLink
      >
    </header>
    <div class="saved-stage"><SavedOutfitCollage :items="items" /></div>
    <h2 class="section-title">搭配单品</h2>
    <ol class="wardrobe-grid saved-outfit-items" aria-label="搭配顺序">
      <li v-for="(entry, index) in items" :key="entry.itemId" class="item-card">
        <AppImage
          v-if="entry.available === true && entry.current"
          class="item-image"
          :path="entry.current.thumb_url || entry.current.image_url"
          :alt="entry.current.name"
        />
        <div v-else class="image-frame item-image">
          <span class="image-placeholder"><AppIcon name="hanger" /></span>
        </div>
        <div class="item-card-copy">
          <p class="meta">第 {{ index + 1 }} 件</p>
          <h3>{{ entry.current?.name || entry.snapshot?.name || '未命名单品' }}</h3>
          <p v-if="entry.available !== true" class="meta">衣物已不可用 · 历史快照</p>
        </div>
      </li>
    </ol>
    <div class="section"><AppButton variant="danger" @click="showRemoval = true">删除穿搭</AppButton></div>
    <RemoveDialog
      v-model="showRemoval"
      title="删除穿搭"
      :busy="removing"
      :error="removeError"
      @confirm="remove"
    >
      删除「{{ outfit.name }}」后，这套穿搭将从列表移除。搭配单品仍可在衣橱中管理。
    </RemoveDialog>
  </article>
</template>

<style scoped>
.outfit-detail-heading {
  display: flex;
  gap: 12px 20px;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
}
.outfit-detail-heading > div {
  min-width: 0;
}
.outfit-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
</style>
