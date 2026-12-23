<script setup>
import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppSheet from './AppSheet.vue'
import { exportHeight, exportWidth, outfitBackgrounds, paintOutfitBackground, paintOutfitExport } from '../fittingRoom/exportImage'

const props = defineProps({ renderPerson: { type: Function, required: true } })
const open = ref(false)
const preview = ref()
const person = shallowRef(null)
const selected = ref(outfitBackgrounds[0])
const preparing = ref(false)
const saving = ref(false)
const error = ref('')
const saved = ref(false)
let active = true

const empty = computed(() => preparing.value || !person.value)

function paintSwatch(canvas, theme) {
  if (canvas) paintOutfitBackground(canvas, theme)
}

async function prepare() {
  if (person.value || preparing.value) return
  preparing.value = true
  error.value = ''
  const layer = document.createElement('canvas')
  layer.width = exportWidth / 2
  layer.height = exportHeight / 2
  try {
    await props.renderPerson(layer)
    if (active) person.value = layer
  } catch {
    if (active) error.value = '暂时无法准备穿搭图片，请重试。'
  } finally {
    preparing.value = false
  }
}

watch(open, (value) => {
  if (!value) return
  saved.value = false
  error.value = ''
  prepare()
})
watch([person, selected, preview], () => {
  if (!person.value || !preview.value) return
  paintOutfitExport(preview.value, person.value, selected.value)
}, { flush: 'post' })
watch(selected, () => {
  saved.value = false
  error.value = ''
})
onScopeDispose(() => {
  active = false
})

async function download() {
  if (empty.value || !preview.value || saving.value) return
  saving.value = true
  error.value = ''
  saved.value = false
  const filename = 'YIDA-像素穿搭-' + selected.value.name + '.png'
  try {
    const file = await new Promise((resolve) => preview.value.toBlob(resolve, 'image/png'))
    if (!file) throw new Error('PNG encoding failed')
    if (!active) return
    const url = URL.createObjectURL(file)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.append(link)
    link.click()
    link.remove()
    // Keep the URL alive long enough for the browser's download to read it.
    setTimeout(() => URL.revokeObjectURL(url), 60_000)
    saved.value = true
  } catch {
    if (active) error.value = '暂时无法导出图片，请再试一次。'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <button type="button" class="pixel-save" aria-haspopup="dialog" @click="open = true">
    <AppIcon name="download" /> 保存图片
  </button>
  <AppSheet v-model="open" title="保存像素穿搭" :locked="saving">
    <section v-if="open" class="export-options">
      <div class="export-stage">
        <canvas v-show="!empty" ref="preview" :width="exportWidth" :height="exportHeight"
          role="img" :aria-label="selected.name + '像素穿搭预览'" />
        <p v-if="preparing" role="status">正在准备预览…</p>
        <button v-else-if="!person" type="button" class="text-button" @click="prepare">重新加载预览</button>
      </div>

      <div class="export-themes" role="group" aria-label="背景款式">
        <button v-for="theme in outfitBackgrounds" :key="theme.id" type="button"
          :aria-pressed="theme.id === selected.id" :disabled="saving" @click="selected = theme">
          <canvas :ref="(element) => paintSwatch(element, theme)" width="120" height="62" aria-hidden="true" />
          <span>{{ theme.name }}</span>
        </button>
      </div>
      <AppButton class="export-download" :busy="saving" :disabled="empty" @click="download">
        <AppIcon name="download" /> 导出 PNG
      </AppButton>
      <p class="export-note" aria-live="polite">
        {{ saved ? '已开始下载，可从设备分享图片' : '1536 × 2048 · 3:4' }}
      </p>
      <p v-if="error" class="notice is-error" role="alert">{{ error }}</p>
    </section>
  </AppSheet>
</template>

<style scoped>
.pixel-save {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 0 9px;
  min-height: 36px;
  border: 1px solid #cfc6c3;
  border-radius: 16px;
  background: #fffcf9;
  color: var(--ink);
  font-size: 14px;
  white-space: nowrap;
}
.pixel-save .icon { width: 15px; height: 15px }
.export-options { display: grid; gap: 12px }
.export-stage {
  display: grid;
  place-items: center;
  width: min(100%, 270px, 39dvh);
  aspect-ratio: 3 / 4;
  margin-inline: auto;
  overflow: hidden;
  border-radius: 15px;
  background: var(--paper);
}
.export-stage canvas { display: block; width: 100%; height: auto }
.export-themes { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px }
.export-themes button {
  display: grid;
  gap: 6px;
  min-width: 0;
  align-content: start;
  padding: 5px 5px 7px;
  border: 2px solid var(--line);
  border-radius: 12px;
  background: white;
  color: var(--ink);
  font-size: 14px;
}
.export-themes button[aria-pressed='true'] { border-color: var(--brand-pressed); background: var(--oat) }
.export-themes canvas { width: 100%; height: 38px; border-radius: 7px }
.export-download { width: 100%; min-height: 44px; gap: 6px }
.export-download .icon { width: 18px; height: 18px }
.export-note { text-align: center; color: var(--muted); font-size: 13px; margin: 0 }
@media (max-width: 360px) {
  .export-themes { gap: 5px }
  .export-themes button { font-size: 13px }
}
</style>
