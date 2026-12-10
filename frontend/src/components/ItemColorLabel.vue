<script setup>
import { computed } from 'vue'

const props = defineProps({ name: { type: String, required: true }, label: String })
const palette = {
  白色: '#f8f6f0', 米白: '#f2e7d4', 奶白: '#f5ece0', 米色: '#e1d2b8', 杏色: '#dfbd9d', 卡其: '#b69a73',
  暖棕: '#8c624b', 棕色: '#805742', 栗色: '#754a3b', 咖啡色: '#594236',
  黑色: '#2e2c2c', 墨黑: '#28282c', 灰色: '#96949a', 浅灰: '#c6c6ca', 炭灰: '#52545b',
  浅蓝: '#a6bfd2', 蓝色: '#5f83a1', 深蓝: '#344e73', 藏青: '#343e54', 牛仔蓝: '#4b6680',
  绿色: '#64856c', 橄榄绿: '#777951', 墨绿: '#3f5949', 米黄: '#e9d495', 黄色: '#d4ab52',
  藕粉: '#bc909c', 粉色: '#d9a4b4', 酒红: '#7e414a', 红色: '#a54b48', 橙色: '#c6814d', 紫色: '#816c99',
  焦糖色: '#a86438', 巧克力色: '#634332', 银色: '#b2b4bc', 金色: '#bc9d52',
}
const swatch = computed(() => {
  const name = props.name.trim()
  const label = props.label?.trim()
  if (Object.hasOwn(palette, name)) return palette[name]
  return Object.hasOwn(palette, label) ? palette[label] : null
})
</script>

<template>
  <span class="item-color-label">
    <i class="item-color-dot" :class="{ 'is-neutral': !swatch }" :style="{ '--item-color': swatch }" aria-hidden="true" />
    {{ label || name }}
  </span>
</template>

<style scoped>
.item-color-label { display: inline-flex; align-items: center; gap: 6px; }
.item-color-dot { box-sizing: border-box; width: 10px; height: 10px; flex: none; border-radius: 50%; border: 1px solid rgb(41 39 36 / 32%); background: var(--item-color, var(--oat)); }
.item-color-dot.is-neutral { border-style: dashed; border-color: var(--control); }
</style>
