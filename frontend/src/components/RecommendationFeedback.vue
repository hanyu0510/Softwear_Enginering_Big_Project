<script setup>
import { computed, ref } from 'vue'
import { submitRecommendationFeedback } from '../api/recommendation'
import { useRequest } from '../composables/useRequest'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'

const props = defineProps({ id: { type: String, required: true } })
const options = { like: '喜欢这套', dislike: '不太适合' }
const reasons = { like: ['配色合适', '符合场景', '喜欢这个风格'], dislike: ['配色不合适', '不符合场景', '风格不适合'] }
const preference = ref('')
const reason = ref('')
const confirmed = ref(null)
const { busy, error, run } = useRequest((signal, body) => submitRecommendationFeedback(props.id, body, signal))
const unchanged = computed(() => confirmed.value?.preference === preference.value && confirmed.value?.reason === reason.value.trim())

function selectReason(value) {
  reason.value = reason.value === value ? '' : value
  error.value = ''
}

async function submit() {
  if (!preference.value || busy.value || unchanged.value) return
  const body = { preference: preference.value, reason: reason.value.trim() }
  const saved = await run(body)
  if (saved) confirmed.value = { preference: saved.preference, reason: body.reason }
}
</script>

<template>
  <form class="recommendation-feedback" @submit.prevent="submit">
    <h2 class="section-title">搭配反馈</h2>
    <fieldset :disabled="busy">
      <legend class="body-small muted">这套搭配适合你吗？</legend>
      <div class="feedback-options">
        <label v-for="(label, value) in options" :key="value" class="feedback-choice">
          <input v-model="preference" class="visually-hidden" type="radio" name="recommendation-preference" :value="value" @change="error = ''">
          <span class="button secondary">
            {{ label }}
            <AppIcon v-if="preference === value" name="check" />
          </span>
        </label>
      </div>
      <div class="field">
        <label for="feedback-reason">原因（选填）</label>
        <div v-if="preference" class="choice-wrap" role="group" aria-label="快捷原因">
          <button v-for="option in reasons[preference]" :key="option" type="button" class="choice"
            :aria-pressed="reason === option" @click="selectReason(option)"><span>{{ option }}</span></button>
        </div>
        <textarea id="feedback-reason" v-model="reason" maxlength="300" class="control"
          placeholder="例如，你会在哪些场合穿这套搭配？" @input="error = ''" />
      </div>
    </fieldset>
    <p v-if="error" class="notice is-error wrap" role="alert">{{ error }} 你的选择和原因已保留，可以重试。</p>
    <p v-else-if="confirmed && !busy" class="feedback-status body-small" role="status">
      {{ unchanged ? '反馈已提交。你可以修改后重新提交。' : '上一版反馈已提交，本次修改尚未提交。' }}
    </p>
    <AppButton type="submit" variant="secondary" :busy="busy" :disabled="!preference || unchanged">
      {{ busy ? '正在提交反馈' : error ? '重试提交' : confirmed && !unchanged ? '重新提交反馈' : '提交反馈' }}
    </AppButton>
    <p class="meta">重新打开结果时，页面暂时无法显示上次提交的反馈。</p>
  </form>
</template>

<style scoped>
.recommendation-feedback { display: grid; gap: 10px; min-width: 0; padding: 14px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--paper); }
.recommendation-feedback > .button { justify-self: start; }
.recommendation-feedback fieldset { min-width: 0; margin: 0; padding: 0; border: 0; }
.recommendation-feedback legend { margin-bottom: 8px; padding: 0; }
.feedback-options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.recommendation-feedback .field { margin-top: 10px; }
.recommendation-feedback textarea { min-height: 70px; }
.feedback-choice { cursor: pointer; }
.feedback-choice > span { width: 100%; }
.feedback-choice input:checked + span { color: var(--white); background: var(--brand-pressed); border-color: var(--brand-pressed); }
.feedback-choice input:focus-visible + span { outline: 2px solid var(--focus); outline-offset: 3px; }
.feedback-choice input:disabled + span { opacity: .7; cursor: default; }
.feedback-status { color: var(--brand-pressed); }
@media (max-width: 550px) {
  .recommendation-feedback > .button { justify-self: stretch; }
}
</style>
