<script setup>
import { computed } from 'vue'
import { isRecommendationBusy, recoveryRestriction } from '../composables/useRecommendationOperations'
import { recommendationItemKey, recommendationSourceLabel } from '../recommendationConditions'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'

const props = defineProps({ operation: { type: Object, required: true }, resultLink: [String, Object], recoveryBusy: Boolean, compact: Boolean })
defineEmits(['recover', 'view'])
const waiting = computed(() => isRecommendationBusy(props.operation))
const recovering = computed(() => ['unknown', 'processing'].includes(props.operation.status))
const restriction = computed(() => recovering.value ? recoveryRestriction(props.operation) : '')
const title = computed(() => ({
  generating: props.operation.originId ? '正在重新推荐' : '正在生成搭配',
  recovering: '正在恢复推荐结果',
  unknown: '暂时无法确认推荐结果',
  processing: '推荐仍在处理中',
  conflict: '原请求标识发生冲突',
  failed: '本次推荐未完成',
  success: '搭配已生成',
})[props.operation.status])
const message = computed(() => ({
  generating: '搭配生成需要一点时间。离开页面不会取消服务端已收到的请求。',
  recovering: '正在按原条件和原请求标识核对结果。',
  unknown: '原请求可能仍在处理。恢复时会沿用当时的条件和请求标识。',
  processing: '服务端仍在处理。可以稍后再次恢复。',
  conflict: '服务端拒绝了原请求标识。可以查看推荐历史，或按当前条件开始新的推荐。',
  failed: props.operation.message,
})[props.operation.status])
const details = computed(() => {
  const { body, cityName, day, originId } = props.operation
  if (originId) return [['搭配条件', '沿用原推荐条件']]
  return [
    ['场景', body.sceneText],
    ['风格', body.styleText],
    ['天气', body.manualWeather],
    ['城市', cityName],
    ['日期', body.travelDate || day],
    ['衣物来源', body.wardrobeScope === 'owned_and_wish' ? '我的衣橱与心愿衣橱' : '仅我的衣橱'],
  ].filter(([, value]) => value)
})
</script>

<template>
  <RouterLink v-if="operation.status === 'success' && resultLink" :to="resultLink" class="button secondary" @click="$emit('view', operation)">
    {{ operation.originId ? '查看重新推荐的搭配' : '查看上次推荐' }}
  </RouterLink>
  <section v-else-if="operation.status !== 'success'" class="recommend-operation" :aria-busy="waiting || undefined">
    <div class="recommend-operation-heading">
      <span class="recommend-operation-icon" aria-hidden="true"><AppIcon name="hanger" /></span>
      <div :role="operation.status === 'failed' || operation.status === 'conflict' ? 'alert' : 'status'">
        <h3 class="section-title">{{ title }} <span v-if="waiting" class="spinner" aria-hidden="true" /></h3>
        <p v-if="message" class="body-small muted wrap">{{ message }}</p>
      </div>
    </div>
    <dl v-if="!compact" class="recommend-operation-details">
      <div v-for="[label, value] in details" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></div>
      <div v-if="operation.body.locked_items?.length">
        <dt>{{ operation.originId ? '保留单品' : '指定衣物' }}</dt>
        <dd>
          <ul class="recommend-operation-items">
            <li v-for="(item, index) in operation.body.locked_items" :key="recommendationItemKey(item)">
              {{ operation.lockNames[index] || '单品 ' + (index + 1) }} <small class="meta">{{ recommendationSourceLabel(item.source) }}</small>
            </li>
          </ul>
        </dd>
      </div>
    </dl>
    <p v-if="restriction" class="body-small muted wrap">{{ restriction }}</p>
    <AppButton v-else-if="recovering" variant="secondary" :disabled="recoveryBusy" @click="$emit('recover', operation.key)">恢复推荐结果</AppButton>
  </section>
</template>

<style scoped>
.recommend-operation { display: grid; gap: 10px; min-width: 0; padding: 10px 12px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--paper); }
.recommend-operation-heading { display: grid; grid-template-columns: 36px minmax(0, 1fr); align-items: start; gap: 8px; }
.recommend-operation-heading h3 { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.recommend-operation-icon { display: grid; place-items: center; width: 36px; aspect-ratio: 1; background: var(--oat); border-radius: 50%; color: var(--brand-pressed); }
.recommend-operation-details { display: grid; gap: 4px; padding-top: 6px; margin: 0; border-top: 1px solid var(--line); }
.recommend-operation-details div { display: grid; grid-template-columns: 4.5em minmax(0, 1fr); gap: 6px; font-size: .8125rem; }
.recommend-operation-details dt { color: var(--muted); }
.recommend-operation-details dd { margin: 0; overflow-wrap: anywhere; }
.recommend-operation-items { display: grid; gap: 2px; margin: 0; padding: 0; list-style: none; }
.recommend-operation > .button { justify-self: start; }
</style>
