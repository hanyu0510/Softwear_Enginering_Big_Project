<script setup>
import { ref, watch } from 'vue'
import { canShare, conversations, sendMessage } from '../api/messages'
import { describeError } from '../api/http'
import { notify } from '../composables/useFeedback'
import { useRequest } from '../composables/useRequest'
import AppButton from './AppButton.vue'
import AppSheet from './AppSheet.vue'

const props = defineProps({ postId: String })
const open = ref(false)
const page = ref(1)
const sending = ref('')
const problem = ref('')
const attempts = new Map()
const { data, busy, run, cancel, error } = useRequest(signal => conversations(page.value, signal))
watch(open, value => {
  problem.value = ''
  if (value) load(1)
  else cancel()
})
function load(number) {
  page.value = number
  cancel()
  run()
}
async function share(c) {
  if (!canShare(c) || sending.value) return
  sending.value = c.id
  problem.value = ''
  try {
    if (!attempts.has(c.id)) attempts.set(c.id, crypto.randomUUID())
    const body = { kind: 'post', postId: props.postId, clientId: attempts.get(c.id) }
    const result = await sendMessage(c.id, body)
    if (!result?.id || result.client_id !== body.clientId) throw Error('分享结果未知，请重试')
    attempts.delete(c.id)
    open.value = false
    notify('已分享给' + c.peer.nickname)
  } catch (e) {
    problem.value = describeError(e)
    if (e.status === 403) load(page.value)
  } finally { sending.value = '' }
}
</script>
<template>
  <button class="button secondary" type="button" @click="open = true">分享给私信</button>
  <AppSheet title="分享给私信" v-model="open" :locked="!!sending">
    <div class="stack">
      <p class="meta">双方互发文字后才可分享，屏蔽或停用的会话不可用。</p>
      <p v-if="problem" class="notice is-error" role="alert">{{ problem }}</p>
      <p v-if="busy">读取会话…</p>
      <button v-else-if="error" class="text-button" @click="load(page)">{{ error }} · 重试</button>
      <template v-else-if="data">
        <p v-if="!data.list.length">暂无会话，请从公开主页发起私信。</p>
        <div class="spread" v-for="c in data.list" :key="c.id">
          <span class="wrap">{{ c.peer.nickname }}</span>
          <AppButton :busy="sending === c.id" :disabled="!!sending || !canShare(c)" @click="share(c)">
            {{ !canShare(c) ? '暂不可分享' : attempts.has(c.id) ? '重试分享' : '分享' }}
          </AppButton>
        </div>
        <nav class="spread">
          <button class="text-button" v-if="page > 1" :disabled="!!sending" @click="load(page-1)">上一页</button>
          <button class="text-button" v-if="page*data.pageSize < data.total" :disabled="!!sending" @click="load(page+1)">下一页</button>
        </nav>
      </template>
    </div>
  </AppSheet>
</template>
