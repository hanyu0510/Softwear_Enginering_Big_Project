<script setup>
import { computed, ref } from 'vue'
import { submitRecommendationFeedback } from '../api/recommendation'
import { useRequest } from '../composables/useRequest'
import AppButton from './AppButton.vue'

const props = defineProps({ id: { type: String, required: true } })
const options = { like: '喜欢', dislike: '不喜欢' }
const preference = ref('')
const reason = ref('')
const confirmed = ref(null)
const failed = ref(null)
const { busy, error, run } = useRequest((signal, body) => submitRecommendationFeedback(props.id, body, signal))
const unchanged = computed(() => confirmed.value?.preference === preference.value && confirmed.value?.reason === reason.value.trim())

function edit() {
  failed.value = null
  error.value = ''
}

async function submit(body) {
  if (!body.preference || busy.value) return
  if (confirmed.value?.preference === body.preference && confirmed.value?.reason === body.reason) return
  const value = await run(body)
  if (value) {
    confirmed.value = { preference: value.preference, reason: body.reason }
    preference.value = value.preference
    reason.value = body.reason
    failed.value = null
  } else if (error.value) {
    failed.value = body
    preference.value = confirmed.value?.preference || ''
    reason.value = confirmed.value?.reason || ''
  }
}
</script>

<template>
  <form class="recommendation-feedback" @submit.prevent="submit({ preference, reason: reason.trim() })">
    <h2 class="section-title">搭配反馈</h2>
    <fieldset :disabled="busy">
      <legend class="body-small">你喜欢这套搭配吗？</legend>
      <div class="actions">
        <label v-for="(label, value) in options" :key="value" class="feedback-choice">
          <input v-model="preference" class="visually-hidden" type="radio" name="recommendation-preference" :value="value" @change="edit">
          <span class="button secondary">{{ label }}</span>
        </label>
      </div>
      <div class="field">
        <label for="feedback-reason">原因（选填）</label>
        <textarea id="feedback-reason" v-model="reason" maxlength="300" class="control" @input="edit" />
      </div>
    </fieldset>
    <p v-if="error" class="notice is-error wrap" role="alert">{{ error }}</p>
    <p v-else-if="confirmed && unchanged && !busy" class="meta" role="status">反馈已提交</p>
    <AppButton v-if="failed" variant="secondary" :busy="busy" @click="submit(failed)">重试提交</AppButton>
    <AppButton v-else type="submit" variant="secondary" :busy="busy" :disabled="!preference || unchanged">提交反馈</AppButton>
  </form>
</template>

<style scoped>
.recommendation-feedback { display: grid; gap: 10px; padding-top: 16px; border-top: 1px solid var(--line); }
.recommendation-feedback > .button { justify-self: start; }
.recommendation-feedback fieldset { min-width: 0; margin: 0; padding: 0; border: 0; }
.recommendation-feedback legend { margin-bottom: 6px; padding: 0; }
.recommendation-feedback .field { margin-top: 10px; }
.recommendation-feedback textarea { min-height: 70px; }
.feedback-choice { cursor: pointer; }
.feedback-choice input:checked + span { color: var(--white); background: var(--brand); }
.feedback-choice input:focus-visible + span { outline: 2px solid var(--focus); outline-offset: 3px; }
.feedback-choice input:disabled + span { opacity: .7; cursor: default; }
</style>
