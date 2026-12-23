<script setup>
import { computed, ref } from 'vue'
import { submitRecommendationFeedback } from '../api/recommendation'
import { useRequest } from '../composables/useRequest'

const props = defineProps({ id: { type: String, required: true } })
const options = { like: '喜欢这套', dislike: '不太适合' }
const reasons = { dislike: ['配色不合适', '不符合场景', '风格不适合','不适合天气','其他'] }
const preference = ref('')
const reason = ref('')
const confirmed = ref(null)
const { busy, error, run } = useRequest((signal, body) => submitRecommendationFeedback(props.id, body, signal))
const unchanged = computed(() => confirmed.value?.preference === preference.value && confirmed.value?.reason === reason.value.trim())

async function choose(value, detail = '') {
  if (busy.value) return
  preference.value = value
  reason.value = detail
  if (unchanged.value) return
  const saved = await run({ preference:value, reason:detail })
  if (saved) confirmed.value = { preference:value, reason:detail }
}
</script>

<template>
  <section class="quick-feedback" aria-label="搭配反馈">
    <span>这套适合你吗？</span>
    <button v-for="(label, key) in options" :key="key" type="button" :disabled="busy"
      :aria-pressed="preference === key" @click="choose(key, preference === key ? reason : '')">{{ label }}</button>
    <div v-if="preference === 'dislike'" class="why">
      <button v-for="text in reasons.dislike" :key="text" type="button" :disabled="busy"
        :aria-pressed="reason === text" @click="choose('dislike', text)">{{ text }}</button>
    </div>
    <span v-if="error" role="alert">{{ error }}<button @click="choose(preference,reason)">重试</button></span>
    <span v-else-if="unchanged" role="status">已记录</span>
  </section>
</template>

<style scoped>
.quick-feedback,.why { display:flex; gap:8px; align-items:center; flex-wrap:wrap; font-size:15px }
.why { width:100% }
.quick-feedback button { background:var(--paper); border:0; border-radius:20px; padding:10px 14px; color:var(--ink) }
.quick-feedback button[aria-pressed=true] { background:var(--oat); font-weight:600 }
.quick-feedback [role=status] { color:var(--muted); font-size:14px }
</style>
