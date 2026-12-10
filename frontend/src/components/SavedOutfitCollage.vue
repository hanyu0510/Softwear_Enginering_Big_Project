<script setup>
import AppIcon from './AppIcon.vue'
import AppImage from './AppImage.vue'

defineProps({
  items: { type: Array, required: true },
  cover: Boolean,
  label: { type: String, default: '穿搭拼贴，按照保存顺序' },
})
</script>

<template>
  <ol v-if="items.length || cover" class="outfit-preview" :class="{ 'preview-cover': cover }"
    :data-count="items.length" :aria-label="label">
    <li v-for="(item, index) in items" :key="item.itemId" class="outfit-preview-tile">
      <AppImage v-if="item.available && item.current" class="preview-image"
        :path="cover ? (item.current.thumb_url || item.current.image_url) : (item.current.image_url || item.current.thumb_url)"
        :eager="!cover" />
      <div v-else class="preview-placeholder"><AppIcon name="hanger" /><span :class="{ 'visually-hidden': cover }">衣物已失效</span></div>
      <span v-if="!cover" class="preview-index" aria-hidden="true">{{ index + 1 }}</span>
      <span class="visually-hidden">{{ item.current?.name || item.snapshot?.name || '未命名单品' }}</span>
    </li>
  </ol>
  <div v-else class="preview-empty">
    <AppIcon name="hanger" />
    <p>选择衣物后，拼贴会显示在这里。</p>
  </div>
</template>

<style scoped>
.outfit-preview { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: repeat(2, minmax(0, 1fr)); gap: 6px; aspect-ratio: 1.65; max-height: 310px; list-style: none; margin: 0; padding: 0; }
.outfit-preview:is([data-count="0"], [data-count="1"], [data-count="2"]) { grid-template-rows: minmax(0, 1fr); }
.outfit-preview[data-count="1"] { grid-template-columns: minmax(0, 1fr); }
.outfit-preview[data-count="3"] { grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr); }
.outfit-preview[data-count="3"] > :first-child { grid-row: span 2; }
.outfit-preview[data-count="5"] { grid-template-columns: repeat(6, minmax(0, 1fr)); }
.outfit-preview[data-count="5"] > li { grid-column: span 2; }
.outfit-preview[data-count="5"] > :nth-child(-n+2) { grid-column: span 3; }
.outfit-preview[data-count="6"] { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.outfit-preview[data-count="7"] { grid-template-columns: repeat(12, minmax(0, 1fr)); }
.outfit-preview[data-count="7"] > li { grid-column: span 3; }
.outfit-preview[data-count="7"] > :nth-child(-n+3) { grid-column: span 4; }
.outfit-preview[data-count="8"] { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.preview-cover { gap: 3px; aspect-ratio: 1.6; max-height: none; background: var(--oat); }
.outfit-preview-tile { position: relative; min-width: 0; min-height: 0; background: var(--oat); border-radius: 6px; overflow: hidden; }
.preview-cover .outfit-preview-tile { border-radius: 0; }
.preview-image { height: 100%; }
.preview-image :deep(img) { min-width: 0; object-fit: contain; }
.preview-placeholder, .preview-empty { display: grid; justify-items: center; align-content: center; gap: 6px; padding: 8px; text-align: center; color: var(--muted); background: var(--oat); font-size: .8125rem; }
.preview-placeholder { height: 100%; }
.preview-empty { min-height: 156px; border: 1px dashed var(--control); border-radius: var(--radius); }
.preview-empty .icon { width: 32px; height: 32px; }
.preview-index { position: absolute; left: 6px; top: 6px; min-width: 22px; border-radius: 4px; padding-inline: 4px; background: var(--paper); color: var(--ink); font-size: .75rem; text-align: center; }
</style>
