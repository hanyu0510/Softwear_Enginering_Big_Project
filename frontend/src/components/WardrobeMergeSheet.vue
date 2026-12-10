<script setup>
import { computed, ref, watch } from 'vue'
import AppButton from './AppButton.vue'
import AppSheet from './AppSheet.vue'
import WardrobeAuditGarments from './WardrobeAuditGarments.vue'

const props = defineProps({ pair: Object, available: Boolean, busy: Boolean, error: String })
const emit = defineEmits(['confirm'])
const open = defineModel({ type: Boolean, default: false })
const keepId = ref('')
watch(open, value => { if (!value) keepId.value = '' })

const choice = computed(() => {
  if (!props.pair || !keepId.value) return null
  const { left, right } = props.pair
  return keepId.value === left.id ? { keep: left, remove: right } : { keep: right, remove: left }
})
</script>

<template>
  <AppSheet v-model="open" title="合并疑似重复衣物" :locked="busy">
    <div v-if="pair" class="stack">
      <p class="body-small muted">先选择要保留的衣物。另一件会从衣橱中移除，相关的已保存穿搭和心愿引用可能随合并更新。</p>
      <fieldset class="merge-options">
        <legend class="body-small">选择保留的衣物</legend>
        <WardrobeAuditGarments :pair="pair" show-selection-details>
          <template #default="{ item }">
            <label class="merge-radio">
              <input v-model="keepId" type="radio" name="wardrobe-merge-keep" :value="item.id" :disabled="busy">
              <span>保留<span class="visually-hidden">{{ item.name }}</span>这件</span>
            </label>
          </template>
        </WardrobeAuditGarments>
      </fieldset>
      <dl v-if="choice" class="merge-choice" aria-label="合并影响">
        <div><dt>保留</dt><dd>{{ choice.keep.name }}</dd></div>
        <div><dt>合并移除</dt><dd>{{ choice.remove.name }}</dd></div>
      </dl>
      <p v-if="!available" class="notice body-small">合并暂未开放，当前可查看合并方案。</p>
      <p v-if="error" class="notice is-error wrap" role="alert">{{ error }}</p>
      <div class="actions audit-confirm-actions">
        <AppButton variant="secondary" :disabled="busy" @click="open = false">取消</AppButton>
        <AppButton variant="danger" :busy="busy" :disabled="!available || !choice"
          @click="choice && emit('confirm', choice.keep.id, choice.remove.id)">确认合并</AppButton>
      </div>
    </div>
  </AppSheet>
</template>

<style scoped>
.merge-options { min-width: 0; margin: 0; padding: 0; border: 0; }
.merge-options legend { padding: 0 0 8px; font-weight: 650; }
.merge-radio { display: flex; align-items: center; gap: 6px; min-height: var(--touch); font-size: .875rem; }
.merge-radio input { accent-color: var(--brand); }
.merge-choice { margin: 0; padding: 10px 12px; background: var(--paper); border-radius: var(--radius); font-size: .875rem; }
.merge-choice div { display: grid; grid-template-columns: 4.5em minmax(0, 1fr); gap: 8px; }
.merge-choice dt { color: var(--muted); }
.merge-choice dd { margin: 0; overflow-wrap: anywhere; }
</style>
