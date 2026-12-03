<script setup>
import { labelFor } from '../api/wardrobe'

defineProps({ parsed: { type: Object, required: true } })
</script>

<template>
  <section class="recommend-parsed stack">
    <h2 class="section-title">场景与风格解析</h2>
    <p v-if="parsed.scene" class="body-small">场合 · {{ labelFor('occasions', parsed.scene) }}</p>
    <p v-if="parsed.style_tags?.length" class="body-small wrap">风格 · {{ parsed.style_tags.map(value => labelFor('styles', value)).join('、') }}</p>
    <p v-if="parsed.color_family?.length" class="body-small wrap">配色 · {{ parsed.color_family.join('、') }}</p>
    <p v-if="parsed.style_note" class="body-small muted wrap">{{ parsed.style_note }}</p>
    <span v-if="parsed.low_confidence_fields?.length" class="tag warning">部分输入置信度较低</span>
  </section>
</template>
