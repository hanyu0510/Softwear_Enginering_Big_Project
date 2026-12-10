<script setup>
import { labelFor } from '../api/wardrobe'
import ItemColorLabel from './ItemColorLabel.vue'

defineProps({ parsed: { type: Object, required: true } })
const colorLabels = {
  米: '米色', 深灰: '炭灰', 咖: '咖啡色',
  白: '白色', 黑: '黑色', 灰: '灰色', 棕: '棕色', 黄: '黄色', 橙: '橙色',
  红: '红色', 粉: '粉色', 紫: '紫色', 蓝: '蓝色', 绿: '绿色', 银: '银色', 金: '金色',
  焦糖: '焦糖色', 巧克力: '巧克力色',
}
function colorLabel(value) {
  const label = labelFor('colors', value)
  return colorLabels[label] || label
}
</script>

<template>
  <section class="recommend-parsed stack">
    <h2 class="section-title">场景与风格解析</h2>
    <p v-if="parsed.scene" class="body-small">场合 · {{ labelFor('occasions', parsed.scene) }}</p>
    <p v-if="parsed.style_tags?.length" class="body-small wrap">风格 · {{ parsed.style_tags.map(value => labelFor('styles', value)).join('、') }}</p>
    <div v-if="parsed.color_family?.length" class="parsed-colors body-small">
      <span>配色</span>
      <ul>
        <li v-for="(color, index) in parsed.color_family" :key="index"><ItemColorLabel :name="color" :label="colorLabel(color)" /></li>
      </ul>
    </div>
    <p v-if="parsed.style_note" class="body-small muted wrap">{{ parsed.style_note }}</p>
    <span v-if="parsed.low_confidence_fields?.length" class="tag warning">部分输入置信度较低</span>
  </section>
</template>

<style scoped>
.parsed-colors { display: flex; flex-wrap: wrap; align-items: baseline; gap: 5px 10px; }
.parsed-colors ul { display: flex; flex-wrap: wrap; gap: 4px 10px; list-style: none; margin: 0; padding: 0; }
</style>
