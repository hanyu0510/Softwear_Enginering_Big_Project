<script setup>
import { computed, ref, watch } from 'vue'
import { canCleanupUpload } from '../wardrobeAuditAvailability'
import AppButton from './AppButton.vue'
import AppImage from './AppImage.vue'
import AppSheet from './AppSheet.vue'

const props = defineProps({ files: { type: Array, required: true }, busy: Boolean, unavailable: Boolean, error: String })
const emit = defineEmits(['confirm'])
const open = defineModel({ type: Boolean, default: false })
const limit = 100
const selected = ref([])
const selectionNote = ref('')
const eligible = computed(() => props.files.filter(canCleanupUpload))
const eligibleIds = computed(() => new Set(eligible.value.map(file => file.fileId)))
const selectedFiles = computed(() => props.files.filter(file => selected.value.includes(file.fileId)))
const canSelect = computed(() => !props.busy && !props.unavailable)

watch(eligibleIds, ids => { selected.value = selected.value.filter(id => ids.has(id)) })

function toggle(id, checked) {
  if (!canSelect.value || !eligibleIds.value.has(id)) return
  selectionNote.value = ''
  selected.value = checked ? [...new Set([...selected.value, id])] : selected.value.filter(value => value !== id)
}

function selectAll() {
  selected.value = eligible.value.slice(0, limit).map(file => file.fileId)
  selectionNote.value = eligible.value.length > limit ? '每批最多 100 张，已选择列表前 100 张。' : ''
}

function clear() {
  selected.value = []
  selectionNote.value = ''
}

function confirm() {
  if (!canSelect.value || !selected.value.length || selected.value.length > limit) return
  if (selected.value.some(id => !eligibleIds.value.has(id))) return
  emit('confirm', [...selected.value])
}

const sizeLabel = size => typeof size === 'number'
  ? size < 1024 ? size + ' B' : (size / 1024).toLocaleString(undefined, { maximumFractionDigits: 1 }) + ' KB'
  : ''
</script>

<template>
  <div class="stack">
    <p class="body-small muted">这里是检查时未关联的上传图片。清理仅处理你选中的上传文件，衣橱中的衣物会保留。服务端会在提交时再次核对可清理范围。</p>
    <p v-if="!eligible.length" class="notice body-small">清理暂未开放，当前可查看图片及文件信息。</p>
    <div v-else class="orphan-toolbar">
      <div>
        <p class="body-small" role="status">已选 {{ selected.length }} 张</p>
        <p class="meta">每批最多 {{ limit }} 张</p>
      </div>
      <div class="actions">
        <AppButton variant="secondary" :disabled="!canSelect" @click="selectAll">全选当前可清理图片</AppButton>
        <AppButton variant="secondary" :disabled="!canSelect || !selected.length" @click="clear">清空</AppButton>
        <AppButton :disabled="!canSelect || !selected.length" @click="open = true">清理所选</AppButton>
      </div>
      <p v-if="selectionNote" class="meta" role="status">{{ selectionNote }}</p>
    </div>
    <ul class="orphan-grid">
      <li v-for="file in files" :key="file.fileId">
        <label class="orphan-tile" :class="{ 'orphan-selected': selected.includes(file.fileId) }">
          <AppImage :path="file.thumbUrl" />
          <span class="orphan-info">
            <span class="orphan-name body-small" :title="file.originalName || file.fileId">{{ file.originalName || file.fileId }}</span>
            <span v-if="sizeLabel(file.size)" class="meta">{{ sizeLabel(file.size) }}</span>
          </span>
          <input v-if="eligibleIds.has(file.fileId)" type="checkbox" :checked="selected.includes(file.fileId)"
            :disabled="!canSelect || (!selected.includes(file.fileId) && selected.length >= limit)"
            @change="toggle(file.fileId, $event.target.checked)">
        </label>
      </li>
    </ul>
    <AppSheet v-model="open" title="确认清理未使用的上传图片" :locked="busy">
      <div class="stack">
        <p class="body-small">将清理以下 {{ selectedFiles.length }} 张图片。衣橱中的衣物会保留，清理后的上传文件无法恢复。</p>
        <ul class="cleanup-files">
          <li v-for="file in selectedFiles" :key="file.fileId" class="body-small wrap">{{ file.originalName || file.fileId }}</li>
        </ul>
        <p v-if="error" class="notice is-error wrap" role="alert">{{ error }}</p>
        <div class="actions audit-confirm-actions">
          <AppButton variant="secondary" :disabled="busy" @click="open = false">取消</AppButton>
          <AppButton variant="danger" :busy="busy" :disabled="!canSelect || !selected.length"
            @click="confirm">确认清理 {{ selected.length }} 张</AppButton>
        </div>
      </div>
    </AppSheet>
  </div>
</template>

<style scoped>
.orphan-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 16px; }
.orphan-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 260px), 1fr)); gap: 10px; padding: 0; margin: 0; list-style: none; }
.orphan-tile { display: grid; grid-template-columns: 56px minmax(0, 1fr) auto; gap: 10px; align-items: center; padding: 8px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--white); }
.orphan-tile:has(input) { cursor: pointer; }
.orphan-selected { border-color: var(--brand); background: var(--paper); }
.orphan-tile .image-frame { height: 56px; }
.orphan-tile :deep(img) { object-fit: contain; }
.orphan-info { display: grid; min-width: 0; gap: 2px; }
.orphan-name { overflow-wrap: anywhere; }
.orphan-tile input { margin: 0 6px 0 0; accent-color: var(--brand); }
.cleanup-files { max-height: 26dvh; overflow: auto; padding-left: 20px; margin: 0; }
</style>
