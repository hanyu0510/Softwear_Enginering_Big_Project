<script setup>
import { computed, ref } from 'vue'
import AppIcon from './AppIcon.vue'
import ItemColorLabel from './ItemColorLabel.vue'
import TagPicker from './TagPicker.vue'

const props = defineProps({ colorEntries: { type: Array, default: () => [] } })
const colors = defineModel('colors', { type: Array, required: true })
const material = defineModel('material', { type: String, required: true })
const pattern = defineModel('pattern', { type: String, required: true })
const colorInput = ref('')
const colorLimit = 8
const extraTextFields = [
  { id: 'item-material', label: '材质', value: material, placeholder: '例如：棉麻混纺', choices: ['棉', '亚麻', '羊毛'] },
  { id: 'item-pattern', label: '图案', value: pattern, placeholder: '例如：细条纹', choices: ['纯色', '条纹', '格纹'] },
]
const colorOptions = computed(() => [
  ...props.colorEntries,
  ...colors.value.filter(value => !props.colorEntries.some(entry => entry.value === value))
    .map(value => ({ value, label: value })),
])
const hasExtras = computed(() => colors.value.length || material.value.trim() || pattern.value.trim())
const canAdd = computed(() => {
  const value = colorInput.value.trim()
  return value && !colors.value.includes(value) && colors.value.length < colorLimit
})

function addColor() {
  if (!canAdd.value) return
  colors.value = [...colors.value, colorInput.value.trim()]
  colorInput.value = ''
}
</script>

<template>
  <details class="extra-fields">
    <summary class="extra-summary">
      <span><strong>更多属性</strong><span class="meta">{{ hasExtras ? '已填写 · 辅助配色、材质和图案' : '辅助配色、材质和图案（选填）' }}</span></span>
      <AppIcon name="next" aria-hidden="true" />
    </summary>
    <div class="extra-body">
      <p class="body-small muted">辅助配色记录主色之外的颜色。</p>
      <TagPicker v-model="colors" label="辅助配色" :entries="colorOptions" :max="colorLimit">
        <template #choice="{ entry }">
          <ItemColorLabel :name="entry.value" :label="entry.label" />
        </template>
        <template #end>
          <button v-if="colors.length" type="button" class="text-button" @click="colors = []">清空辅助配色</button>
        </template>
      </TagPicker>
      <div v-if="!colorEntries.length" class="field">
        <label for="item-extra-color">添加辅助颜色</label>
        <div class="custom-color">
          <input id="item-extra-color" v-model="colorInput" class="control" maxlength="32" placeholder="例如：米白" @keydown.enter.prevent="addColor">
          <button type="button" class="button secondary" :disabled="!canAdd" @click="addColor">添加</button>
        </div>
      </div>
      <div class="fields-pair">
        <div v-for="field in extraTextFields" :key="field.id" class="field">
          <label :for="field.id">{{ field.label }}</label>
          <input :id="field.id" v-model="field.value.value" class="control" maxlength="80" :placeholder="field.placeholder">
          <div class="choice-wrap quick-choices" role="group" :aria-label="`常用${field.label}`">
            <button v-for="choice in field.choices" :key="choice" type="button" class="choice"
              :aria-pressed="field.value.value === choice" @click="field.value.value = choice"><span>{{ choice }}</span></button>
            <button v-if="field.value.value" type="button" class="text-button" :aria-label="`清空${field.label}`"
              @click="field.value.value = ''">清空</button>
          </div>
        </div>
      </div>
    </div>
  </details>
</template>

<style scoped>
.extra-fields { min-width: 0; border: 1px solid var(--line); border-radius: var(--radius-panel); background: var(--white); }
.extra-summary { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 14px; cursor: pointer; list-style: none; }
.extra-summary::-webkit-details-marker { display: none; }
.extra-summary strong, .extra-summary .meta { display: block; }
.extra-summary .meta { margin-top: 4px; }
.extra-summary svg { flex: none; }
.extra-fields[open] .extra-summary svg { transform: rotate(90deg); }
.extra-body { display: grid; gap: 8px; padding: 10px 14px 12px; border-top: 1px solid var(--line); }
.custom-color { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; }
.quick-choices { gap: 0 4px; }
.extra-body :deep(.choice[aria-pressed="true"] > .item-color-label) {
  background: var(--oat); color: var(--brand-pressed); border-color: var(--brand-pressed);
  box-shadow: inset 0 0 0 1px var(--brand-pressed);
}
.extra-body :deep(.choice:disabled) { opacity: .55; }
</style>
