<script setup>
const props = defineProps({ label: String, entries: { type: Array, default: () => [] }, max: Number })
const model = defineModel({ type: Array, default: () => [] })
function toggle(value) {
  if (model.value.includes(value)) model.value = model.value.filter(item => item !== value)
  else if (props.max == null || model.value.length < props.max) model.value = [...model.value, value]
}
</script>
<template>
  <fieldset class="picker-field">
    <legend class="field-label">{{ label }} <span class="meta">{{ max == null ? '可多选' : `已选 ${model.length}/${max}` }}</span></legend>
    <div class="choice-wrap">
      <button v-for="entry in entries" :key="entry.value" type="button" class="choice" :aria-pressed="model.includes(entry.value)"
        :disabled="max != null && model.length >= max && !model.includes(entry.value)"
        @click="toggle(entry.value)"><slot name="choice" :entry="entry"><span>{{ entry.label }}</span></slot></button>
      <slot name="end" />
    </div>
  </fieldset>
</template>
