<script setup>
import { computed } from 'vue'
import { publicationTime } from '../published'

const props = defineProps({ value: String })
const label = computed(() => publicationTime(props.value))
</script>

<template>
  <time v-if="label" class="meta published" :datetime="value" :title="new Date(value).toLocaleString('zh-CN')">{{ label }}</time>
</template>

<style scoped>
.published {
  display: block;
  font-size: 12px;
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}
.post-card-content > .published { grid-column: 1 / -1; }
.comment-list .published { flex: none; }
</style>
