<script setup>
import { onMounted, onScopeDispose, ref } from 'vue'
import { loadRoom } from '../api/fittingRoom'
import { recommendationOutfit, selectable } from '../fittingRoom/catalog'
import { renderer } from '../fittingRoom/renderer'
import AppIcon from './AppIcon.vue'
import PixelOutfitExport from './PixelOutfitExport.vue'

const props = defineProps({ sample: Boolean, result: { type: Object, required: true } })
const canvas = ref()
const state = ref('loading')
const controller = new AbortController()
const painter = renderer()
let appearance

async function paint() {
  state.value = 'loading'
  try {
    const [room, catalog] = await loadRoom(controller.signal)
    if (controller.signal.aborted) return
    const { base, makeup } = catalog.defaults
    const options = selectable(room.wardrobe, catalog, base)
    const look = recommendationOutfit(props.result.items, options)
    if (!look) {
      state.value = 'unsupported'
      return
    }
    await painter.paint(canvas.value, catalog, base, look, makeup)
    appearance = { catalog, base, look, makeup }
    state.value = 'ready'
  } catch {
    if (!controller.signal.aborted) state.value = 'failed'
  }
}
async function renderPerson(target) {
  const { catalog, base, look, makeup } = appearance
  await painter.paint(target, catalog, base, look, makeup, { transparent: true })
}

onMounted(paint)
onScopeDispose(() => {
  controller.abort()
  painter.dispose()
})
</script>

<template>
  <section class="pixel-preview" aria-label="像素试穿">
    <div class="pixel-heading">
      <strong>像素试穿</strong>
      <PixelOutfitExport v-if="!sample && state === 'ready'" :render-person="renderPerson" />
    </div>
    <canvas v-show="state === 'ready'" ref="canvas" width="768" height="1024"
      :aria-label="'本次推荐试穿效果，' + result.items.map(i => i.name).join('、')" />
    <p v-if="state === 'loading'" role="status">正在加载试穿素材…</p>
    <p v-else-if="state === 'failed'" role="alert">
      素材暂时无法加载 <button class="text-button" @click="paint">重试</button>
    </p>
    <p v-else-if="state === 'unsupported'" role="status">这套搭配暂时无法完整试穿。</p>
    <RouterLink v-if="state === 'ready' || sample" class="button secondary"
      :to="{ path: '/outfit/fitting-room', query: sample ? { preset: 'mint' } : { recommendation: result.id } }">
      {{ sample ? '试试这套' : '进入试衣间' }} <AppIcon name="arrow" />
    </RouterLink>
  </section>
</template>

<style scoped>
.pixel-preview {
  min-width: 0;
  position: relative;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  justify-items: center;
  align-items: center;
  background: #e4e0dd;
  color: var(--ink);
  border-radius: 20px;
  padding: 14px;
  gap: 6px;
  text-align: center;
}
.pixel-heading {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px;
}
.pixel-preview canvas { min-height: 0; width: 100%; height: 100%; object-fit: contain }
.pixel-preview p { font-size: 14px; line-height: 1.6 }
.pixel-preview .button { gap: 8px; min-height: 40px; font-size: 14px }
.pixel-preview .icon { width: 17px; height: 17px }
</style>
