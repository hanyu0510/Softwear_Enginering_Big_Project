<script setup>
import AppButton from './AppButton.vue'
import AppSheet from './AppSheet.vue'

defineProps({
  title: { type: String, required: true },
  busy: Boolean,
  error: String,
})
defineEmits(['confirm'])
const open = defineModel({ type: Boolean, default: false })
</script>

<template>
  <AppSheet v-model="open" :title="title" :locked="busy">
    <div class="stack">
      <p class="body-small wrap"><slot /></p>
      <p v-if="error" class="notice is-error wrap" role="alert">{{ error }}</p>
      <div class="actions">
        <AppButton variant="secondary" autofocus :disabled="busy" @click="open = false">取消</AppButton>
        <AppButton variant="danger" :busy="busy" @click="$emit('confirm')">确认删除</AppButton>
      </div>
    </div>
  </AppSheet>
</template>
