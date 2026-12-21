<script setup>
import { onScopeDispose, ref } from 'vue'
import { setUserFollow } from '../api/community'
import { describeError } from '../api/http'
import { loadIdentity, session } from '../api/session'
import AppButton from './AppButton.vue'

const props = defineProps({
  follower: Boolean,
  user: { type: Object, required: true },
  refresh: { type: Function, required: true },
})
const busy = ref(false)
const error = ref('')
let active = true
onScopeDispose(() => {
  active = false
})

async function toggle() {
  if (!session.user?.id || props.user.id === session.user.id || busy.value) return
  busy.value = true
  error.value = ''
  try {
    await setUserFollow(props.user.id, !props.user.is_following)
    window.dispatchEvent(new Event('post-access-change'))
    if (active) {
      await Promise.all([props.refresh(), loadIdentity()])
    }
  } catch (problem) {
    if (!active || problem.kind === 'stale') return
    if (problem.kind === 'network' || problem.status >= 500) {
      await props.refresh()
      if (active) error.value = '关注请求的响应未确认，请以重新读取的状态为准。'
    } else error.value = describeError(problem)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div
    v-if="session.user?.id && session.user.id !== user.id && typeof user.is_following === 'boolean'"
    class="follow-control"
  >
    <AppButton
      :variant="user.is_following ? 'secondary' : 'primary'"
      :busy="busy"
      :aria-pressed="user.is_following"
      :title="user.is_following ? '取消关注' : undefined"
      :aria-label="user.is_following ? '取消关注' : undefined"
      @click="toggle"
    >
      {{ follower ? (user.is_following ? '互相关注' : '回关') : user.is_following ? '取消关注' : '关注' }}
    </AppButton>
    <p v-if="error" class="meta wrap" role="alert">{{ error }}</p>
  </div>
</template>
