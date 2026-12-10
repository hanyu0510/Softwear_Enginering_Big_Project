<script setup>
import { computed, onScopeDispose, ref } from 'vue'
import { patchProfile, uploadAvatarImage } from '../api/profile'
import { describeError } from '../api/http'
import { session } from '../api/session'
import { prepareImage } from '../api/wardrobe'
import { notify } from '../composables/useFeedback'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppImage from './AppImage.vue'

defineProps({ disabled: Boolean })
const busy = defineModel('busy', { type: Boolean, default: false })
const preview = ref('')
const uploadInput = ref()
const fileId = ref('')
const stage = ref('')
const error = ref('')
const buttonText = computed(() => ({
  preparing: '正在读取图片', uploading: '正在上传', binding: '正在绑定头像',
})[stage.value] || (fileId.value ? '重试绑定' : '保存头像'))
let file
let controller
let active = true

function clearSelection() {
  if (preview.value) URL.revokeObjectURL(preview.value)
  preview.value = ''
  fileId.value = ''
  error.value = ''
  file = null
}

onScopeDispose(() => {
  active = false
  controller?.abort()
  clearSelection()
})

async function choose(event) {
  const selected = event.target.files?.[0]
  event.target.value = ''
  if (!selected || busy.value) return
  busy.value = true
  stage.value = 'preparing'
  error.value = ''
  try {
    const prepared = await prepareImage(selected)
    if (!active) return
    clearSelection()
    file = prepared
    preview.value = URL.createObjectURL(prepared)
  } catch (problem) {
    if (active) error.value = describeError(problem)
  } finally {
    stage.value = ''
    busy.value = false
  }
}

async function save() {
  if (!file || busy.value || !session.config?.avatarUpdateEnabled) return
  busy.value = true
  error.value = ''
  try {
    if (!fileId.value) {
      stage.value = 'uploading'
      controller = new AbortController()
      const result = await uploadAvatarImage(file, controller.signal)
      if (!active) return
      fileId.value = result.fileId
    }
    stage.value = 'binding'
    const user = await patchProfile({ avatarFileId: fileId.value })
    session.user = user
    if (active) {
      clearSelection()
      notify('头像已更新')
    }
  } catch (problem) {
    if (active && problem.kind !== 'stale') error.value = describeError(problem)
  } finally {
    stage.value = ''
    busy.value = false
  }
}
</script>

<template>
  <section class="account-avatar stack" aria-labelledby="avatar-heading">
    <h2 id="avatar-heading" class="section-title">个人头像</h2>
    <div class="avatar-edit-row">
      <AppImage v-if="preview || session.user?.avatar_url" class="avatar large" :preview="preview"
        :path="session.user?.avatar_url" :alt="preview ? '新头像预览' : '当前头像'" eager />
      <span v-else class="avatar-default"><AppIcon name="user" /></span>
      <div class="field">
        <input id="account-avatar-image" ref="uploadInput" type="file" accept="image/jpeg,image/png,image/webp"
          :disabled="busy || disabled" hidden @change="choose">
        <div>
          <AppButton variant="secondary" :disabled="busy || disabled" aria-describedby="account-avatar-hint"
            @click="uploadInput?.click()"><AppIcon name="image" />{{ preview ? '换一张图片' : '更换头像' }}</AppButton>
        </div>
        <p id="account-avatar-hint" class="meta">JPEG、PNG 或 WebP，原图不超过 30 MB。</p>
      </div>
    </div>
    <p v-if="preview && !fileId" class="meta">这是本地预览。保存后会更新你的头像。</p>
    <p v-if="fileId && !busy" class="meta">图片已上传，可以重试绑定头像。</p>
    <p v-if="error" class="notice is-error wrap" role="alert">{{ error }}</p>
    <div v-if="preview" class="actions">
      <AppButton :busy="busy" :disabled="disabled" @click="save">{{ buttonText }}</AppButton>
      <AppButton variant="secondary" :disabled="busy || disabled" @click="clearSelection">取消预览</AppButton>
    </div>
    <p v-else-if="stage === 'preparing'" class="meta" role="status">正在读取图片</p>
  </section>
</template>
