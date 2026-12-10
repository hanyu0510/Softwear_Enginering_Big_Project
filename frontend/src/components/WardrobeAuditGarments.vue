<script setup>
import { computed } from 'vue'
import { labelFor } from '../api/wardrobe'
import { itemWarmthLabel } from '../itemWarmth'
import AppImage from './AppImage.vue'
import ItemColorLabel from './ItemColorLabel.vue'

const props = defineProps({ pair: { type: Object, required: true }, showSelectionDetails: Boolean })
const items = computed(() => [props.pair.left, props.pair.right])
const colorNames = {
  white: '白色', black: '黑色', gray: '灰色', grey: '灰色', beige: '米色', brown: '棕色',
  blue: '蓝色', red: '红色', pink: '粉色', green: '绿色', yellow: '黄色', orange: '橙色', purple: '紫色',
}
const fields = [
  ['colors', '辅助配色', 'colors'],
  ['season', '季节', 'seasons'],
  ['occasion', '场合', 'occasions'],
  ['style', '风格', 'styles'],
  ['warmth', '保暖度', 'warmthLevels'],
  ['material', '材质'],
  ['pattern', '图案'],
]
const selectionFields = new Set(['season', 'warmth', 'material'])

function colorName(name) {
  const label = labelFor('colors', name.trim())
  const key = label.toLowerCase()
  return Object.hasOwn(colorNames, key) ? colorNames[key] : label
}

function values(item, key, dictionary) {
  const value = item[key]
  if (key === 'colors') return [...new Set((value ?? []).map(colorName))]
  if (Array.isArray(value)) return value.map(entry => labelFor(dictionary, entry))
  if (key === 'warmth' && value != null) return [itemWarmthLabel(value, labelFor(dictionary, value))]
  return value?.trim() ? [value.trim()] : []
}

const attributes = computed(() => fields.flatMap(([key, label, dictionary]) => {
  const entries = items.value.map(item => values(item, key, dictionary))
  const differs = JSON.stringify([...entries[0]].sort()) !== JSON.stringify([...entries[1]].sort())
  const usefulForSelection = props.showSelectionDetails && selectionFields.has(key) && entries[0].length > 0
  return differs || usefulForSelection ? [{ key, label, entries, differs }] : []
}))
</script>

<template>
  <div class="compare-grid">
    <div v-for="(item, index) in items" :key="item.id" class="compare-garment">
      <AppImage :path="item.thumb_url || item.image_url" :alt="item.name" />
      <div class="compare-copy">
        <h4 class="body-small wrap">{{ item.name }}</h4>
        <p class="compare-category meta wrap">
          <span>{{ labelFor('categories', item.category) }}</span>
          <ItemColorLabel v-if="item.color?.trim()" :name="colorName(item.color)" />
          <span v-else>主色未设置</span>
        </p>
        <dl v-if="attributes.length" class="compare-attributes">
          <div v-for="{ key, label, entries, differs } in attributes" :key="key" :class="{ 'is-different': differs }">
            <dt>{{ label }}<span v-if="differs" class="visually-hidden">有差异</span></dt>
            <dd v-if="key === 'colors' && entries[index].length" class="compare-colors">
              <ItemColorLabel v-for="name in entries[index]" :key="name" :name="name" />
            </dd>
            <dd v-else>{{ entries[index].join('、') || '未设置' }}</dd>
          </div>
        </dl>
        <slot :item="item" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.compare-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: clamp(6px, 1.5vw, 12px); }
.compare-garment { min-width: 0; border: 1px solid var(--line); border-radius: var(--radius); overflow: hidden; background: var(--white); }
.compare-garment .image-frame { height: clamp(86px, 22vw, 128px); border-radius: 0; }
.compare-garment :deep(img) { object-fit: contain; }
.compare-copy { padding: clamp(6px, 1.4vw, 10px); display: grid; gap: 3px; }
.compare-copy h4 { margin: 0; line-height: 1.45; }
.compare-category, .compare-colors { display: flex; flex-wrap: wrap; column-gap: 8px; }
.compare-attributes { display: grid; gap: 2px; margin: 2px 0 0; font-size: .8125rem; overflow-wrap: anywhere; }
.compare-attributes div { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 5px; padding: 1px 4px; border-radius: 4px; }
.compare-attributes .is-different { background: var(--paper); }
.compare-attributes dt { color: var(--muted); }
.compare-attributes .is-different dt { font-weight: 650; color: var(--brand-pressed); }
.compare-attributes dd { margin: 0; }
</style>
