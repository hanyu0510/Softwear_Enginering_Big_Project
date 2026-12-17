<script setup>
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'

defineProps({ quota: Object, state: String })
defineEmits(['refresh'])
const labels = {
  loading: '正在读取额度',
  unknown: '额度暂不可获取',
  mock: '识图演示环境',
  unavailable: '智能识图暂不可用',
  exhausted: '今日识图额度已用完',
  available: '智能识图可用',
}
</script>

<template>
  <section class="recognition-quota" aria-label="识图额度">
    <div class="quota-heading">
      <span class="quota-icon"><AppIcon name="sparkle" /></span>
      <div><h2 class="section-title">识图额度</h2><p class="meta" role="status">{{ labels[state] }}</p></div>
      <AppButton variant="secondary" :busy="state === 'loading'" @click="$emit('refresh')">{{ state === 'unknown' ? '重试' : '刷新' }}</AppButton>
    </div>
    <dl class="quota-values">
      <div><dt>今日已用</dt><dd>{{ state === 'unknown' ? '—' : (quota?.usedToday ?? '—') }}</dd></div>
      <div><dt>每日额度</dt><dd>{{ state === 'unknown' ? '—' : (quota?.dailyLimit ?? '—') }}</dd></div>
      <div><dt>今日剩余</dt><dd>{{ state === 'unknown' ? '—' : (quota?.remainingToday ?? '—') }}</dd></div>
    </dl>
    <p v-if="state === 'unavailable'" class="meta">你仍可手动添加衣物。</p>
    <p v-else-if="state === 'mock'" class="meta">演示结果仅用于检查操作流程。</p>
    <p v-else class="meta">额度以服务端记录的识图调用次数为准，一张图里的候选衣物不会依件计数。</p>
  </section>
</template>

<style scoped>
.recognition-quota { display: grid; gap: 10px; min-width: 0; padding: 14px; border: 1px solid var(--line); border-radius: var(--radius-panel); background: var(--paper); }
.quota-heading { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: 8px; }
.quota-icon { display: grid; place-items: center; width: 37px; aspect-ratio: 1; border-radius: 50%; color: var(--brand-pressed); background: var(--oat); }
.quota-values { margin: 0; padding: 8px 0; border-block: 1px solid var(--line); display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); text-align: center; }
.quota-values dt { color: var(--muted); font-size: .75rem; }
.quota-values dd { margin: 1px 0 0; font: 1.4rem/1.2 var(--serif); }
.recognition-quota { container-type: inline-size; }
@container (max-width: 265px) {
  .quota-heading { grid-template-columns: minmax(0, 1fr) auto; }
  .quota-icon { display: none; }
  .quota-heading .button { padding-inline: 12px; }
  .quota-heading .meta { overflow-wrap: anywhere; }
}
</style>
