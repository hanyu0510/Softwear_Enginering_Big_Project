<script setup>
import { computed, onScopeDispose, ref } from 'vue'
import { useRoute } from 'vue-router'
import { describeError } from '../api/http'
import { addWishlistItem, fetchWishlist } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import { wishlistLocation } from '../router/wardrobe'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'

const props = defineProps({ itemId: { type: String, required: true } })
const route = useRoute()
const { data, busy, error, run } = useRequest(fetchWishlist)
const saved = computed(() => data.value?.list.some(wish => wish.source_item_id === props.itemId))
const saving = ref(false)
const problemText = ref('')
let active = true
onScopeDispose(() => { active = false })
run()

async function add() {
  if (saving.value || busy.value || !data.value || error.value || saved.value) return
  problemText.value = ''
  saving.value = true
  let problem
  try { await addWishlistItem(props.itemId) }
  catch (error) { problem = error }
  try {
    if (!active || problem?.kind === 'stale') return
    // Both an existing record and a response lost after saving are resolved against the live list.
    const result = await run()
    if (!active) return
    const included = result?.list.some(wish => wish.source_item_id === props.itemId)
    if (included) notify(problem ? '这件衣物已在心愿衣橱中' : '已加入心愿衣橱')
    else if (problem) problemText.value = describeError(problem)
    else problemText.value = '已收到加入确认，请重新读取心愿状态。'
  } finally { saving.value = false }
}
</script>

<template>
  <section class="stack" aria-label="心愿衣橱操作">
    <p class="body-small muted">这件公开衣物由其他用户分享。</p>
    <p v-if="busy && !saving" class="body-small muted" role="status">正在核对心愿状态…</p>
    <div v-else class="actions">
      <AppButton v-if="error" variant="secondary" :disabled="saving" @click="run">重试读取心愿</AppButton>
      <template v-else-if="saved">
        <span class="tag success">已加入心愿</span>
        <RouterLink :to="wishlistLocation(route.query)" class="button secondary">前往心愿衣橱</RouterLink>
      </template>
      <AppButton v-else :busy="saving" :disabled="!data" @click="add"><AppIcon name="heart" />加入心愿</AppButton>
    </div>
    <p v-if="error || problemText" class="notice is-error wrap" role="alert">{{ error || problemText }}</p>
  </section>
</template>
