<script setup>
import { computed, ref, watch } from 'vue'
import { reportContent } from '../api/community'
import { describeError } from '../api/http'
import { notify } from '../composables/useFeedback'
import AppButton from './AppButton.vue'
import AppSheet from './AppSheet.vue'

const target = defineModel({ type: Object, default: null })
const emit = defineEmits(['unavailable'])
const title = computed(() => target.value?.type === 'user' ? '举报用户' : target.value?.type === 'comment' ? '举报评论' : '举报帖子')
const reason = ref('')
const error = ref('')
const sending = ref(false)
let unavailable = false

watch(target, () => { reason.value = ''; error.value = ''; unavailable = false })

function close() {
  const current = target.value
  target.value = null
  if (unavailable && current) emit('unavailable', current)
}

async function submit() {
  if (sending.value || !target.value) return
  const text = reason.value.trim()
  if (!text || Array.from(text).length > 200) {
    error.value = '请填写 1–200 字的举报原因。'
    return
  }
  sending.value = true
  error.value = ''
  try {
    const { type, id } = target.value
    const result = await reportContent({ target_type: type, target_id: id, reason: text })
    close()
    notify(result.duplicate ? '你已经提交过举报' : '举报已提交')
  } catch (problem) {
    if (problem.kind !== 'stale') {
      unavailable = problem.status === 404
      error.value = describeError(problem)
    }
  } finally { sending.value = false }
}
</script>

<template>
  <AppSheet :model-value="!!target" :title="title" :locked="sending" @update:model-value="open => { if (!open) close() }">
    <form class="stack" novalidate @submit.prevent="submit">
      <div class="field">
        <label for="report-reason">举报原因</label>
        <textarea id="report-reason" v-model="reason" class="control" rows="4" placeholder="请简要说明原因"
          :disabled="sending" :aria-describedby="error ? 'report-hint report-error' : 'report-hint'" autofocus />
        <p id="report-hint" class="meta">1–200 字。举报提交后由管理员审核。</p>
      </div>
      <p v-if="error" id="report-error" class="notice is-error wrap" role="alert">{{ error }}</p>
      <div class="actions">
        <AppButton variant="secondary" :disabled="sending" @click="close">取消</AppButton>
        <AppButton type="submit" :busy="sending">提交举报</AppButton>
      </div>
    </form>
  </AppSheet>
</template>
