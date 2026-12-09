<script setup>
import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { describeError } from '../api/http'
import { fetchItem, prepareImage, replaceItemImage, uploadItemImage } from '../api/wardrobe'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppImage from './AppImage.vue'
import AppSheet from './AppSheet.vue'

const props = defineProps({ item: { type: Object, required: true } })
const emit = defineEmits(['replaced'])
const open = defineModel({ type: Boolean, required: true })
const selected = shallowRef()
const uploaded = shallowRef()
const preview = ref('')
const step = ref('')
const needsCheck = ref('')
const blocked = ref(false)
const message = ref('')
const notice = ref('')
const controller = new AbortController()
const busy = computed(() => Boolean(step.value))
const stepLabels = {
  preparing: '正在处理照片', uploading: '正在上传照片', binding: '正在更换照片', checking: '正在核对衣物详情',
}

function releasePreview() {
  if (preview.value) URL.revokeObjectURL(preview.value)
  preview.value = ''
}
function reset() {
  releasePreview()
  selected.value = null
  uploaded.value = null
  needsCheck.value = ''
  blocked.value = false
  message.value = ''
  notice.value = ''
}
watch(open, value => { if (!value) reset() })
onScopeDispose(() => { controller.abort(); releasePreview() })

async function choose(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || busy.value || needsCheck.value) return
  message.value = ''
  notice.value = ''
  step.value = 'preparing'
  try {
    const image = await prepareImage(file)
    if (controller.signal.aborted) return
    reset()
    selected.value = image
    preview.value = URL.createObjectURL(image)
  } catch (problem) {
    message.value = describeError(problem)
  } finally { step.value = '' }
}

function unknown(problem) {
  return ['network', 'protocol'].includes(problem.kind) || problem.status === 408 || problem.status >= 500
}

async function checkCurrent() {
  step.value = 'checking'
  message.value = ''
  notice.value = ''
  try {
    const current = await fetchItem(props.item.id, controller.signal)
    if (uploaded.value && current.imageFileId === uploaded.value.fileId) {
      emit('replaced', current)
      open.value = false
      return
    }
    notice.value = current.imageFileId === props.item.imageFileId
      ? '已核对，衣物仍使用原照片。可以手动重试。'
      : '当前照片与本次选择不一致。请关闭面板并刷新详情后再决定是否更换。'
    blocked.value = current.imageFileId !== props.item.imageFileId
    needsCheck.value = ''
  } catch (problem) {
    if (problem.kind === 'stale') return
    message.value = problem.status === 404 || problem.status === 403
      ? '衣物已不存在或不可访问，暂时无法确认更换结果。'
      : '暂时无法核对当前照片。' + describeError(problem)
  } finally { step.value = '' }
}

async function replace() {
  if (busy.value || !selected.value || blocked.value || needsCheck.value) return
  message.value = ''
  notice.value = ''
  try {
    if (!uploaded.value) {
      step.value = 'uploading'
      uploaded.value = await uploadItemImage(selected.value, controller.signal)
    }
    step.value = 'binding'
    await replaceItemImage(props.item.id, uploaded.value.fileId, controller.signal)
    needsCheck.value = 'binding'
    await checkCurrent()
  } catch (problem) {
    if (problem.kind === 'stale') return
    if (unknown(problem)) {
      needsCheck.value = step.value
      await checkCurrent()
    } else if (step.value === 'uploading') {
      message.value = '照片上传失败。' + describeError(problem)
    } else if (problem.status === 409) {
      blocked.value = true
      message.value = '新照片已被关联，请重新选择一张照片。' + describeError(problem)
    } else if (problem.status === 404 || problem.status === 403) {
      blocked.value = true
      message.value = '衣物或已上传照片不存在，或当前账号无法访问。请核对详情后重新选择。'
    } else {
      message.value = '照片已上传，更换失败。可使用这张照片重试。' + describeError(problem)
    }
  } finally { step.value = '' }
}
</script>

<template>
  <AppSheet v-model="open" title="更换照片" :locked="busy">
    <div class="photo-comparison">
      <figure>
        <figcaption>当前照片</figcaption>
        <AppImage class="comparison-image" :path="item.image_url || item.thumb_url" alt="当前衣物照片" eager />
      </figure>
      <figure>
        <figcaption>新照片</figcaption>
        <AppImage v-if="preview" class="comparison-image" :preview="preview" alt="新照片预览" eager />
        <div v-else class="comparison-image photo-empty"><AppIcon name="image" /><span>尚未选择</span></div>
      </figure>
    </div>
    <p v-if="step" class="body-small muted photo-message" role="status">{{ stepLabels[step] }}</p>
    <p v-if="notice" class="notice photo-message" role="status">{{ notice }}</p>
    <p v-if="message" class="notice is-error photo-message wrap" role="alert">{{ message }}</p>
    <div class="photo-actions">
      <div>
        <input id="replace-item-photo" type="file" class="file-input" accept="image/jpeg,image/png,image/webp"
          :disabled="busy || !!needsCheck" @change="choose">
        <label for="replace-item-photo" class="button secondary" :class="{ 'photo-disabled': busy || needsCheck }">
          {{ preview ? '重新选择' : '选择照片' }}
        </label>
      </div>
      <AppButton v-if="needsCheck" :busy="step === 'checking'" @click="checkCurrent">核对当前照片</AppButton>
      <AppButton v-else :disabled="!preview || blocked || busy" :busy="step === 'uploading' || step === 'binding'" @click="replace">确认更换</AppButton>
    </div>
    <p class="body-small muted photo-hint">更换照片不会修改衣物名称、分类及其他属性。支持 JPEG、PNG、WebP。</p>
  </AppSheet>
</template>

<style scoped>
.photo-comparison { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.photo-comparison figure { margin: 0; min-width: 0; }
.photo-comparison figcaption { margin-bottom: 6px; color: var(--muted); font-size: .875rem; }
.comparison-image { width: 100%; aspect-ratio: 1; border-radius: var(--radius); overflow: hidden; background: var(--oat); }
.comparison-image :deep(img) { object-fit: contain; }
.photo-empty { border: 1px dashed var(--control); display: grid; align-content: center; justify-items: center; gap: 5px; color: var(--muted); font-size: .875rem; }
.photo-message, .photo-actions, .photo-hint { margin-top: 12px; }
.photo-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.photo-actions .button { width: 100%; }
.photo-disabled { opacity: .5; pointer-events: none; }
</style>
