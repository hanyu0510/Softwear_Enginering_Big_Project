<script setup>
import { onScopeDispose, ref } from 'vue'
import { privateImage } from '../api/messages'
import { useRequest } from '../composables/useRequest'

const props = defineProps({ id: String })
const emit = defineEmits(['ready'])
const zoom = ref()
const url = ref('')
const { run, error } = useRequest((signal) => privateImage(props.id, signal))
function release() {
  if (url.value) URL.revokeObjectURL(url.value)
  url.value = ''
}
let active = true
async function load() {
  const blob = await run()
  if (active && blob?.size) {
    release()
    url.value = URL.createObjectURL(blob)
  }
}
load()
onScopeDispose(() => {
  active = false
  release()
})
</script>
<template>
  <button type="button" class="chat-image" v-if="url" @click="zoom.showModal()">
    <img
      :src="url"
      alt="私信图片"
      @load="emit('ready', $event.target.height)"
      style="max-width: 100%; max-height: 240px"
    />
  </button>
  <button v-else-if="error" class="text-button" @click="load">{{ error }} · 重试</button>
  <span v-else>读取图片…</span>
  <dialog class="enlarged" ref="zoom" @click="zoom.close()">
    <img
      v-if="url"
      :src="url"
      alt="私信大图"
      style="max-height: 92dvh; max-width: 92vw; object-fit: contain"
    />
  </dialog>
</template>
