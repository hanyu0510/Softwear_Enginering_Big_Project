<script setup>
import { computed } from 'vue'
import AppButton from './AppButton.vue'
import AppImage from './AppImage.vue'
import AppSheet from './AppSheet.vue'

const props = defineProps({ wish: Object, mode: String, busy: Boolean, error: String })
defineEmits(['confirm'])
const open = defineModel({ type: Boolean, default: false })
const copying = computed(() => props.mode === 'copy')
const title = computed(() => ({ copy: '复制到我的衣橱', remove: '移出心愿', review: '核对复制结果' })[props.mode] || '心愿衣橱')
const confirmLabel = computed(() => ({ copy: '确认复制', remove: '确认移出', review: '已查看衣橱' })[props.mode])
const snapshot = computed(() => props.wish?.snapshot)
</script>

<template>
  <AppSheet v-model="open" :title="title" :locked="busy">
    <div v-if="wish" class="stack">
      <div class="wish-sheet-item">
        <AppImage v-if="copying" :path="wish.available ? snapshot?.thumb_url || snapshot?.image_url : undefined" :alt="snapshot?.name || ''" />
        <p class="body-small wrap"><strong>{{ snapshot?.name || '衣物名称不可用' }}</strong></p>
      </div>
      <p v-if="copying" class="body-small muted">复制的衣物仅自己可见，原来的心愿会保留。</p>
      <p v-else-if="mode === 'remove'" class="body-small muted">只移除这条心愿，不影响原作者的衣物和你已复制的衣物。</p>
      <p v-else class="body-small muted">请先回衣橱查看，避免重复复制。</p>
      <p v-if="copying && !wish.available" class="notice body-small">原衣物暂时无法查看，不能复制。</p>
      <p v-if="error" class="notice is-error wrap" role="alert">{{ error }}</p>
      <div class="wish-confirm-actions">
        <AppButton variant="secondary" :disabled="busy" @click="open = false">取消</AppButton>
        <AppButton :variant="mode === 'remove' ? 'danger' : 'primary'" :busy="busy" :disabled="copying && !wish.available"
          @click="$emit('confirm')">{{ confirmLabel }}</AppButton>
      </div>
    </div>
  </AppSheet>
</template>

<style scoped>
.wish-sheet-item { display: flex; gap: 12px; align-items: center; }
.wish-sheet-item .image-frame { flex: 0 0 78px; height: 78px; }
.wish-sheet-item :deep(img) { object-fit: contain; }
.wish-confirm-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.wish-confirm-actions > .button { width: 100%; min-width: 0; }
@media (min-width: 600px) {
  .wish-confirm-actions { width: min(100%, 280px); margin-inline-start: auto; }
}
</style>
