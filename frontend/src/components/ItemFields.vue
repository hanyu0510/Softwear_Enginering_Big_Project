<script setup>
import { computed } from 'vue'
import { session } from '../api/session'
import { labelFor } from '../api/wardrobe'
import { itemWarmthLabel } from '../itemWarmth'
import ItemExtraFields from './ItemExtraFields.vue'
import TagPicker from './TagPicker.vue'

defineProps({ disabled: Boolean, badName: Boolean, badCategory: Boolean, optionalCategory: Boolean })
defineEmits(['change'])
const fields = defineModel({ type: Object, required: true })
const colorText = computed(() => !session.dictionary?.colors?.length)
const customPrimaryColor = computed(() => {
  const value = fields.value.color
  return value && !session.dictionary?.colors?.some(entry => entry.value === value) ? value : ''
})
</script>

<template>
  <fieldset class="stack item-fieldset" :disabled="disabled" aria-label="衣物属性">
    <div class="field">
      <label for="item-name">衣物名称</label>
      <input id="item-name" v-model="fields.name" class="control" maxlength="120" required
        :aria-invalid="badName" :aria-describedby="badName ? 'item-name-error' : undefined">
      <p v-if="badName" id="item-name-error" class="form-error">请输入衣物名称</p>
    </div>
    <div class="fields-pair">
      <div class="field">
        <label for="item-category">{{ optionalCategory ? '分类（选填）' : '分类' }}</label>
        <select id="item-category" v-model="fields.category" class="control" :required="!optionalCategory"
          :aria-invalid="badCategory" :aria-describedby="badCategory ? 'item-category-error' : undefined">
          <option value="">选择分类</option>
          <option v-for="entry in session.dictionary.categories" :key="entry.value" :value="entry.value">{{ entry.label }}</option>
        </select>
        <p v-if="badCategory" id="item-category-error" class="form-error">请选择分类</p>
      </div>
      <div class="field">
        <label for="item-color">主色</label>
        <input v-if="colorText" id="item-color" v-model="fields.color" class="control" maxlength="32" placeholder="可选，输入主要颜色">
        <select v-else id="item-color" v-model="fields.color" class="control">
          <option value="">未设置</option>
          <option v-if="customPrimaryColor" :value="customPrimaryColor">{{ labelFor('colors', customPrimaryColor) }}</option>
          <option v-for="entry in session.dictionary.colors" :key="entry.value" :value="entry.value">{{ entry.label }}</option>
        </select>
      </div>
      <div class="field">
        <label for="item-warmth">保暖度</label>
        <select id="item-warmth" v-model="fields.warmth" class="control">
          <option value="">未设置</option>
          <option v-for="entry in session.dictionary.warmthLevels" :key="entry.value" :value="entry.value">{{ itemWarmthLabel(entry.value, entry.label) }}</option>
        </select>
      </div>
      <div class="field">
        <label for="item-visibility">可见性</label>
        <select id="item-visibility" v-model="fields.visibility" class="control">
          <option v-for="entry in session.dictionary.visibilities" :key="entry.value" :value="entry.value">{{ entry.label }}</option>
        </select>
      </div>
    </div>
    <TagPicker v-model="fields.season" label="季节" :entries="session.dictionary.seasons" @update:model-value="$emit('change')" />
    <TagPicker v-model="fields.occasion" label="场合" :entries="session.dictionary.occasions" @update:model-value="$emit('change')" />
    <TagPicker v-model="fields.style" label="风格" :entries="session.dictionary.styles" @update:model-value="$emit('change')" />
    <ItemExtraFields v-model:colors="fields.colors" v-model:material="fields.material" v-model:pattern="fields.pattern"
      :color-entries="session.dictionary.colors" @update:colors="$emit('change')"
      @update:material="$emit('change')" @update:pattern="$emit('change')" />
  </fieldset>
</template>

<style scoped>
.item-fieldset { min-width: 0; border: 0; margin: 0; padding: 0; }
</style>
