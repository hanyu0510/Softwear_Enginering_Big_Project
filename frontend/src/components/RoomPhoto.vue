<script setup>
import { ref, watch } from 'vue'
const props = defineProps({path:String})
const src = ref('')
const failed = ref(false)
const retry = ref(0)
const frame = ref()
watch([frame, () => props.path, retry], ([el, path], _, cleanup) => {
  if (!el) return
  const controller = new AbortController()
  let url
  failed.value = false
  src.value = ''
  const observer = new IntersectionObserver(async entries => {
    if (!entries.some(e => e.isIntersecting)) return
    observer.disconnect()
    try {
      if (!path) throw Error()
      const r = await fetch(path, {credentials:'omit', referrerPolicy:'no-referrer', redirect:'error', signal:controller.signal})
      if (!r.ok) throw Error()
      const blob = await r.blob()
      if (!controller.signal.aborted) src.value = url = URL.createObjectURL(blob)
    } catch {
      if (!controller.signal.aborted) failed.value = true
    }
  })
  observer.observe(el)
  cleanup(() => {
    observer.disconnect()
    controller.abort()
    if (url) URL.revokeObjectURL(url)
  })
}, {flush:'post'})
</script>
<template>
  <span class="photo" ref="frame">
    <span v-if="failed" @click.stop="retry++">重试图片</span>
    <img v-else-if="src" :src="src" alt="" @error="failed=true">
  </span>
</template>
<style scoped>
.photo { display:block; width:100%; height:100% }
img { width:100%; height:100%; display:block; object-fit:contain }
</style>
