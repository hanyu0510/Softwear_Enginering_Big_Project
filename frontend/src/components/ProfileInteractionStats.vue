<script setup>
import { fetchInteractionStats } from '../api/profile'
import { useRequest } from '../composables/useRequest'

const { data, busy, error, run } = useRequest(fetchInteractionStats)
const fields = [
  ['received_like_count', '收到的点赞'],
  ['received_favorite_count', '收到的收藏'],
  ['received_total_count', '互动总数'],
]
run()
</script>

<template>
  <section class="profile-interactions" aria-labelledby="received-interactions-heading">
    <h3 id="received-interactions-heading" class="section-title">收到的互动</h3>
    <p v-if="busy" class="body-small muted" role="status">正在读取互动统计…</p>
    <div v-else-if="error" class="interaction-error" role="alert">
      <p class="body-small wrap">互动统计暂不可用。{{ error }}</p>
      <button type="button" class="text-button" @click="run">重试统计</button>
    </div>
    <dl v-else-if="data" class="interaction-counts">
      <div v-for="[key, label] in fields" :key="key">
        <dt class="meta">{{ label }}</dt><dd>{{ data[key] }}</dd>
      </div>
    </dl>
  </section>
</template>

<style scoped>
.profile-interactions { display: grid; gap: 8px; padding-top: 14px; border-top: 1px solid var(--line); }
.interaction-counts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; margin: 0; }
.interaction-counts > div { display: grid; justify-items: center; align-content: start; gap: 3px; padding: 6px 4px; text-align: center; }
.interaction-counts > div + div { border-inline-start: 1px solid var(--line); }
.interaction-counts dd { grid-row: 1; margin: 0; font: clamp(1.35rem, 4vw, 1.8rem)/1.15 var(--serif); overflow-wrap: anywhere; }
.interaction-error { color: var(--error); }
</style>
