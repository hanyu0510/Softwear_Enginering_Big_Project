<script setup>
import AppIcon from './AppIcon.vue'
import { onScopeDispose, ref, watch } from 'vue'
import { wardrobeRecap } from '../api/wardrobe'
import { describeError } from '../api/http'
import AppButton from './AppButton.vue'
import AppSheet from './AppSheet.vue'

const open = ref(false)
const url = ref('')
const error = ref('')
const busy = ref(false)
let request
function clear() {
  request?.abort()
  if (url.value) URL.revokeObjectURL(url.value)
  url.value = error.value = ''
  busy.value = false
}
async function generate() {
  if (busy.value) return
  clear()
  const current = (request = new AbortController())
  busy.value = true
  try {
    const blob = await wardrobeRecap(current.signal)
    if (!current.signal.aborted) url.value = URL.createObjectURL(blob)
  } catch (e) {
    if (!current.signal.aborted)
      error.value =
        e.status === 409
          ? '短片正在制作，请稍后再试'
          : e.status === 503
            ? '短片渲染服务暂不可用，请稍后重试。'
            : describeError(e)
  } finally {
    if (request === current) busy.value = false
  }
}
watch(open, (value) => {
  if (!value) clear()
})
onScopeDispose(clear)
</script>
<template>
  <button class="button secondary recap-entry" type="button" @click="open = true">
    <AppIcon name="hanger" />衣橱映记
  </button>
  <AppSheet v-model="open" title="衣橱映记">
    <div class="stack recap">
      <div v-if="!url" class="recap-symbol" :class="{ rendering: busy }"><AppIcon name="hanger" /></div>
      <p>使用已确认入库的衣物照片生成配乐短片。成片时长随照片数量和生成方式而变化。远程制作可能需要更久，请耐心等待。</p>
      <p v-if="error" role="alert" class="notice is-error">{{ error }}</p>
      <video
        v-if="url"
        style="width: 100%; max-height: 50dvh"
        :src="url"
        controls
        playsinline
        @error="$event => { clear(); error = '视频无法播放，请重试' }"
      ></video>
      <a v-if="url" class="button secondary" :href="url" download="wardrobe-recap.mp4">下载短片</a>
      <AppButton :busy="busy" @click="generate">{{
        busy ? '正在制作…' : url ? '重新生成' : '生成短片'
      }}</AppButton>
    </div>
  </AppSheet>
</template>
<style scoped>
.wardrobe-banner-actions .recap-entry.button {
  background: var(--oat);
  color: var(--ink);
  border-radius: 24px;
  font-weight: 600;
}
</style>
