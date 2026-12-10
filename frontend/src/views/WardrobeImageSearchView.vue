<script setup>
import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { describeError } from '../api/http'
import { fetchItem, labelFor, prepareImage, searchWardrobeByImage, uploadItemImage } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { imageSearchLocation, itemQuery, wardrobeBack } from '../router/wardrobe'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AppImage from '../components/AppImage.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const itemId = computed(() => typeof route.query.referenceItem === 'string' ? route.query.referenceItem : '')
const fileId = computed(() => typeof route.query.referenceImage === 'string' && !itemId.value ? route.query.referenceImage : '')
const file = shallowRef()
const preview = ref('')
const stage = ref('')
const uploadError = ref('')
const lifetime = new AbortController()
const { data, busy, error, failure, run, cancel } = useRequest((signal, reference) => searchWardrobeByImage(reference, signal))
const { data: item, run: loadItem, cancel: clearItem } = useRequest((signal, id) => fetchItem(id, signal))
const inProgress = computed(() => busy.value || !!stage.value)
const media = computed(() => {
  const id = fileId.value || data.value?.reference?.imageFileId
  return id ? '/api/v1/uploads/' + encodeURIComponent(id) : ''
})

function release() {
  if (preview.value) URL.revokeObjectURL(preview.value)
  preview.value = ''
}
onScopeDispose(() => { lifetime.abort(); release() })

async function load() {
  const id = itemId.value
  const image = fileId.value
  if (!id && !image) return
  const result = await run(id ? { itemId: id } : { imageFileId: image })
  if (result && id && id === itemId.value) loadItem(id)
}

watch([itemId, fileId], () => {
  if (route.path !== '/wardrobe/image-search') return
  clearItem()
  cancel()
  load()
}, { immediate: true })

async function choose(event) {
  const selected = event.target.files?.[0]
  event.target.value = ''
  if (!selected || inProgress.value) return
  uploadError.value = ''
  stage.value = 'preparing'
  try {
    const prepared = await prepareImage(selected)
    if (lifetime.signal.aborted) return
    release()
    file.value = prepared
    preview.value = URL.createObjectURL(prepared)
    if (fileId.value) await router.replace(imageSearchLocation(route))
  } catch (problem) {
    uploadError.value = describeError(problem)
  } finally { stage.value = '' }
}

async function submit() {
  if (inProgress.value) return
  if (fileId.value) { await load(); return }
  if (!file.value) return
  uploadError.value = ''
  stage.value = 'uploading'
  try {
    const uploaded = await uploadItemImage(file.value, lifetime.signal)
    if (!lifetime.signal.aborted) {
      await router.replace(imageSearchLocation(route, { referenceImage: uploaded.fileId }))
    }
  } catch (problem) {
    if (problem.kind !== 'stale') uploadError.value = describeError(problem)
  } finally { stage.value = '' }
}

function clearSelection() {
  file.value = null
  uploadError.value = ''
  release()
}

function resultLocation(id) {
  return { path: '/wardrobe/items/' + encodeURIComponent(id), query: itemQuery({ ...route.query, from: 'image-search' }) }
}
</script>

<template>
  <section class="screen image-search-screen">
    <header class="page-lead spread">
      <div><h1 class="display">以图搜衣</h1><p class="body-small muted">在我的衣橱中找相似衣物。</p></div>
      <RouterLink :to="wardrobeBack(route)" class="button secondary">返回衣橱</RouterLink>
    </header>
    <div class="search-reference">
      <AppImage v-if="preview || media" :path="media" :preview="preview" alt="搜索参考图" class="reference-photo" eager />
      <div v-else class="reference-photo reference-empty"><AppIcon :name="itemId ? 'hanger' : 'image'" /></div>
      <div class="reference-body">
        <h2 class="section-title">{{ itemId ? '参考衣物' : '参考图片' }}</h2>
        <p v-if="itemId && item" class="body-small wrap">{{ item.name }}</p>
        <p v-if="!itemId" class="body-small muted">支持 JPEG、PNG 和 WebP。确认后才会上传并搜索。</p>
        <div v-if="!itemId" class="actions image-search-actions">
          <input id="image-search-photo" type="file" class="file-input" accept="image/jpeg,image/png,image/webp" :disabled="inProgress" @change="choose">
          <label for="image-search-photo" class="button secondary" :class="{ 'photo-disabled': inProgress }">{{ preview || media ? '重新选择' : '选择图片' }}</label>
          <AppButton :busy="stage === 'uploading'" :disabled="(!file && !fileId) || inProgress" @click="submit">搜索相似衣物</AppButton>
          <button v-if="file && !fileId" type="button" class="text-button" :disabled="inProgress" @click="clearSelection">取消选择</button>
        </div>
        <p v-if="stage" class="meta" role="status">{{ stage === 'preparing' ? '正在处理图片' : '正在上传参考图' }}</p>
        <p v-if="uploadError" class="notice is-error wrap" role="alert">{{ uploadError }}</p>
      </div>
    </div>

    <section class="section" aria-label="相似衣物搜索结果">
      <StatusPanel v-if="busy" loading title="正在查找相似衣物" />
      <StatusPanel v-else-if="error" error retry :title="failure?.status === 404 ? '参考衣物或图片已不可用' : '相似衣物搜索失败'"
        :message="error" @retry="load">
        <RouterLink v-if="itemId" :to="imageSearchLocation(route)" class="button secondary">改用图片搜索</RouterLink>
      </StatusPanel>
      <template v-else-if="data?.list.length">
        <div class="result-heading spread">
          <div>
            <h2 class="section-title">本次显示 {{ data.list.length }} 件相似衣物</h2>
            <p v-if="data.total > data.list.length" class="meta">本次匹配 {{ data.total }} 件，显示前 {{ data.list.length }} 件</p>
          </div>
          <p class="meta">按相似程度排序</p>
        </div>
        <div class="wardrobe-grid">
          <article v-for="match in data.list" :key="match.id" class="item-card">
            <RouterLink :to="resultLocation(match.id)">
              <AppImage class="item-image" :path="match.thumb_url || match.image_url" :alt="match.name" />
              <div class="item-card-copy">
                <h3 class="wrap">{{ match.name }}</h3>
                <p class="meta">{{ labelFor('categories', match.category) }}</p>
                <ul v-if="match.matchReasons?.length" class="match-reasons" aria-label="匹配理由">
                  <li v-for="(reason, index) in match.matchReasons" :key="index" class="tag match-reason">{{ reason }}</li>
                </ul>
              </div>
            </RouterLink>
          </article>
        </div>
      </template>
      <StatusPanel v-else-if="data" title="没有找到相似衣物" message="衣橱里暂无可匹配的单品，可以试试另一张图片。" />
    </section>
  </section>
</template>

<style scoped>
.search-reference { display: grid; align-items: start; gap: 14px; padding: 14px; background: var(--white); border: 1px solid var(--line); border-radius: var(--radius-panel); }
.reference-photo { width: 100%; aspect-ratio: 1.55; max-height: 225px; background: var(--oat); border-radius: var(--radius); }
.reference-photo :deep(img) { object-fit: contain; }
.reference-empty { display: grid; min-height: 92px; place-items: center; color: var(--muted); }
.reference-body { display: grid; gap: 8px; min-width: 0; align-self: center; }
.photo-disabled { pointer-events: none; opacity: .55; }
.result-heading { margin-bottom: 12px; }
.item-card-copy h3 { font-size: .9375rem; }
.match-reasons { display: flex; flex-wrap: wrap; gap: 4px; padding: 0; margin: 2px 0 0; list-style: none; }
.match-reason { background: var(--paper); color: var(--muted); border: 1px solid var(--line); height: auto; overflow-wrap: anywhere; }
@media (max-width: 480px) {
  .image-search-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .image-search-actions .button { min-width: 0; padding-inline: 5px; }
  .image-search-actions .text-button { grid-column: 1 / -1; justify-self: start; }
}
@media (min-width: 700px) {
  .search-reference { grid-template-columns: minmax(0, 230px) minmax(0, 1fr); gap: 20px; }
}
</style>
