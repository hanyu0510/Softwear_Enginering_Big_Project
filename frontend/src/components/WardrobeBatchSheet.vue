<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { describeError } from '../api/http'
import { session } from '../api/session'
import { patchWardrobeItems } from '../api/wardrobe'
import { itemWarmthLabel } from '../itemWarmth'
import AppButton from './AppButton.vue'
import AppSheet from './AppSheet.vue'
import TagPicker from './TagPicker.vue'

const props = defineProps({ itemIds: { type: Array, required: true } })
const emit = defineEmits(['saved'])
const open = defineModel({ type: Boolean, required: true })
const fields = [
  { key: 'category', label: '分类', dictionary: 'categories' },
  { key: 'color', label: '主色', dictionary: 'colors', max: 32 },
  { key: 'colors', label: '辅助配色', dictionary: 'colors', count: 8 },
  { key: 'season', label: '季节', dictionary: 'seasons', count: 4 },
  { key: 'occasion', label: '场合', dictionary: 'occasions', count: 7 },
  { key: 'style', label: '风格', dictionary: 'styles', count: 7 },
  { key: 'warmth', label: '保暖度', dictionary: 'warmthLevels' },
  { key: 'material', label: '材质', max: 80 },
  { key: 'pattern', label: '图案', max: 80 },
]
const emptyDraft = () => Object.fromEntries(fields.map(field => [field.key, {
  enabled: false, mode: 'set', value: field.count ? [] : '', text: '',
}]))
const draft = reactive(emptyDraft())
const saving = ref(false)
const saveError = ref('')
watch(open, value => {
  if (value) { Object.assign(draft, emptyDraft()); saveError.value = '' }
})

const entries = field => session.dictionary?.[field.dictionary] || []
const chosen = computed(() => fields.filter(field => draft[field.key].enabled))

function valueFor(field) {
  const input = draft[field.key]
  if (input.mode === 'clear') return field.count ? [] : null
  if (field.key === 'colors' && !entries(field).length) {
    return [...new Set(input.text.split(/[、，,]/).map(value => value.trim()).filter(Boolean))]
  }
  return typeof input.value === 'string' ? input.value.trim() : input.value
}

const problems = computed(() => chosen.value.flatMap(field => {
  if (draft[field.key].mode === 'clear') return []
  const value = valueFor(field)
  if (value === '' || (field.count && (value.length === 0 || value.length > field.count))) return [field.label]
  return []
}))
const summary = computed(() => chosen.value.map(field => {
  if (draft[field.key].mode === 'clear') return { label: field.label, action: '清空', text: '移除原有值' }
  const value = valueFor(field)
  const label = entry => entries(field).find(option => option.value === entry)?.label ?? entry
  const text = field.count ? value.map(label).join('、')
    : field.key === 'warmth' && value !== '' ? itemWarmthLabel(value, label(value)) : label(value)
  return { label: field.label, action: field.count ? '替换为' : '设置为', text: text || '待填写' }
}))
const canSave = computed(() => props.itemIds.length && chosen.value.length && !problems.value.length && !saving.value)

async function save() {
  if (!canSave.value) return
  const patch = Object.fromEntries(chosen.value.map(field => [field.key, valueFor(field)]))
  const items = props.itemIds.map(itemId => ({ itemId, ...patch }))
  saving.value = true
  saveError.value = ''
  try {
    const result = await patchWardrobeItems(items)
    const returned = new Set(result?.list?.map(item => item.id))
    if (!items.every(item => returned.has(item.itemId))) {
      saveError.value = '无法从响应确认整批结果。请先返回衣橱核对，再决定是否重试。'
      return
    }
    open.value = false
    emit('saved', result.list.length)
  } catch (error) {
    if (error.kind === 'stale') return
    saveError.value = ['network', 'protocol'].includes(error.kind) || error.status >= 500
      ? `未能确认整批结果，请先核对衣橱。 ${describeError(error)}`
      : `本批未保存。 ${describeError(error)}`
  } finally { saving.value = false }
}
</script>

<template>
  <AppSheet v-model="open" :locked="saving" title="批量编辑衣物">
    <form class="batch-form" @submit.prevent="save">
      <p class="body-small muted">只会修改你勾选的属性。多选属性会替换原有值。</p>
      <fieldset class="batch-fields" :disabled="saving">
        <legend class="visually-hidden">本次要修改的属性</legend>
        <div v-for="field in fields" :key="field.key" class="batch-field">
          <label class="batch-check"><input v-model="draft[field.key].enabled" type="checkbox"> {{ field.label }}</label>
          <div v-if="draft[field.key].enabled" class="batch-inputs">
            <label class="field">操作
              <select v-model="draft[field.key].mode" class="control" :aria-label="`${field.label}操作`">
                <option value="set">{{ field.count ? '替换现有值' : '设置新值' }}</option>
                <option value="clear">清空现有值</option>
              </select>
            </label>
            <template v-if="draft[field.key].mode === 'set'">
              <TagPicker v-if="field.count && entries(field).length" v-model="draft[field.key].value"
                :entries="entries(field)" :label="field.label" :max="field.count" />
              <label v-else-if="field.key === 'colors'" class="field">辅助配色新值
                <input v-model="draft.colors.text" class="control" placeholder="用逗号分隔，最多 8 项">
              </label>
              <label v-else-if="entries(field).length" class="field">新值
                <select v-model="draft[field.key].value" class="control" :aria-label="`${field.label}新值`">
                  <option value="">请选择</option>
                  <option v-for="entry in entries(field)" :key="entry.value" :value="entry.value">
                    {{ field.key === 'warmth' ? itemWarmthLabel(entry.value, entry.label) : entry.label }}
                  </option>
                </select>
              </label>
              <label v-else-if="field.max" class="field">新值
                <input v-model="draft[field.key].value" class="control" :maxlength="field.max" :aria-label="`${field.label}新值`">
              </label>
              <p v-else class="meta">属性选项暂不可用。可以稍后重试或取消勾选。</p>
            </template>
          </div>
        </div>
      </fieldset>
      <p v-if="saveError" class="notice is-error wrap" role="alert">{{ saveError }}</p>
      <div class="batch-footer">
        <p class="body-small"><strong>本次修改 · {{ itemIds.length }} 件衣物</strong></p>
        <dl v-if="summary.length" class="batch-summary body-small" aria-label="修改摘要">
          <div v-for="entry in summary" :key="entry.label">
            <dt>{{ entry.label }}</dt>
            <dd><span class="batch-summary-action">{{ entry.action }}</span> {{ entry.text }}</dd>
          </div>
        </dl>
        <p v-else class="meta">请选择需要修改的属性。</p>
        <p v-if="problems.length" class="meta">请填写有效的{{ problems.join('、') }}。</p>
        <AppButton type="submit" class="full" :disabled="!canSave" :busy="saving">应用至 {{ itemIds.length }} 件衣物</AppButton>
      </div>
    </form>
  </AppSheet>
</template>

<style scoped>
.batch-form { display: grid; gap: 10px; }
.batch-fields { border: 0; margin: 0; padding: 0 3px; min-width: 0; max-height: min(43dvh, 330px); overflow: auto; overscroll-behavior: contain; }
.batch-field { border-top: 1px solid var(--line); }
.batch-check { display: flex; gap: 9px; align-items: center; font-weight: 600; min-height: var(--touch); }
.batch-check input { accent-color: var(--brand); width: 18px; height: 18px; }
.batch-inputs { display: grid; gap: 8px; padding: 0 0 10px 24px; }
.batch-footer { border-top: 1px solid var(--line); padding-top: 8px; display: grid; gap: 5px; }
.batch-summary { display: grid; gap: 3px; margin: 0; padding: 6px 8px; min-width: 0; max-height: min(17dvh, 120px); overflow: auto; background: var(--paper); border-radius: var(--radius); }
.batch-summary > div { display: grid; grid-template-columns: 4.6em minmax(0, 1fr); gap: 8px; }
.batch-summary dt { font-weight: 600; }
.batch-summary dd { margin: 0; overflow-wrap: anywhere; }
.batch-summary-action { color: var(--muted); }
</style>
