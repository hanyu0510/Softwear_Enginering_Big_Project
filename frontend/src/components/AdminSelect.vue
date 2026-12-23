<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import AppIcon from './AppIcon.vue'

const props = defineProps({
  modelValue: { type: [String, Boolean, Number], default: '' },
  options: { type: Array, required: true }, // [{ value, label }]
  placeholder: { type: String, default: '请选择' },
  id: { type: String, default: '' },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue'])

const open = ref(false)
const root = ref(null)

const selectedLabel = computed(() => {
  const hit = props.options.find(opt => opt.value === props.modelValue)
  return hit ? hit.label : props.placeholder
})

function toggle() {
  if (props.disabled) return
  open.value = !open.value
}

function choose(value) {
  emit('update:modelValue', value)
  open.value = false
}

function onOutside(event) {
  if (open.value && root.value && !root.value.contains(event.target)) {
    open.value = false
  }
}

function onKeydown(event) {
  if (event.key === 'Escape') open.value = false
}

onMounted(() => {
  document.addEventListener('pointerdown', onOutside)
  document.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', onOutside)
  document.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <div ref="root" class="yida-select" :class="{ 'is-open': open, 'is-disabled': disabled }">
    <button
      :id="id || undefined"
      type="button"
      class="yida-select-trigger"
      :aria-expanded="open"
      :disabled="disabled"
      @click="toggle"
    >
      <span class="yida-select-text">{{ selectedLabel }}</span>
      <span class="yida-select-arrow" aria-hidden="true">
        <AppIcon name="down" />
      </span>
    </button>

    <Transition name="yida-pop">
      <ul v-if="open" class="yida-select-menu" role="listbox">
        <li
          v-for="opt in options"
          :key="String(opt.value)"
          class="yida-select-option"
          :class="{ 'is-active': opt.value === modelValue }"
          role="option"
          :aria-selected="opt.value === modelValue"
          @click="choose(opt.value)"
        >
          <span>{{ opt.label }}</span>
          <span v-if="opt.value === modelValue" class="yida-select-check" aria-hidden="true">
            <AppIcon name="check" />
          </span>
        </li>
      </ul>
    </Transition>
  </div>
</template>

<style scoped>
.yida-select {
  position: relative;
  width: 100%;
  min-width: 0;
}
.yida-select.is-disabled { opacity: .55; }

.yida-select-trigger {
  width: 100%;
  height: 42px;
  padding: 0 12px 0 14px;
  border-radius: 12px;
  border: 1px solid transparent;
  background: #f6f5f9;
  color: #2c1e2a;
  font-size: .86rem;
  font-weight: 500;
  letter-spacing: .01em;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  text-align: left;
  transition: background .16s ease, border-color .16s ease, box-shadow .16s ease;
}
.yida-select-trigger:hover:not(:disabled) {
  background: #f1edf5;
}
.yida-select.is-open .yida-select-trigger {
  background: #fff;
  border-color: rgba(217, 50, 122, .5);
  box-shadow: 0 0 0 3px rgba(217, 50, 122, .12);
}

.yida-select-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.yida-select-arrow {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #7a6e78;
  transition: transform .18s ease, color .18s ease;
  flex: none;
}
.yida-select-arrow .icon { width: 15px; height: 15px; }
.yida-select.is-open .yida-select-arrow {
  transform: rotate(180deg);
  color: #d9327a;
}

.yida-select-menu {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  z-index: 40;
  min-width: 100%;
  width: max-content;
  max-width: min(260px, 82vw);
  max-height: 296px;
  overflow-y: auto;
  margin: 0;
  padding: 6px;
  list-style: none;
  background: #fff;
  border: 1px solid rgba(38, 16, 34, .08);
  border-radius: 16px;
  box-shadow: 0 14px 36px rgba(38, 16, 34, .12), 0 2px 8px rgba(38, 16, 34, .05);
}

.yida-select-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 9px 12px;
  border-radius: 10px;
  font-size: .85rem;
  font-weight: 400;
  color: #3f2d3c;
  cursor: pointer;
  transition: background .12s ease, color .12s ease;
  white-space: nowrap;
}
.yida-select-option:hover {
  background: #faf3f8;
  color: #261022;
}
.yida-select-option.is-active {
  background: #f9e6f2;
  color: #9d174d;
  font-weight: 600;
}
.yida-select-check {
  display: flex;
  align-items: center;
  color: #d9327a;
  flex: none;
}
.yida-select-check .icon { width: 14px; height: 14px; stroke-width: 2.2; }

.yida-pop-enter-active,
.yida-pop-leave-active {
  transition: opacity .14s ease, transform .14s ease;
}
.yida-pop-enter-from,
.yida-pop-leave-to {
  opacity: 0;
  transform: translateY(-4px) scale(.98);
}

/* 精致细滚动条 */
.yida-select-menu::-webkit-scrollbar { width: 5px; }
.yida-select-menu::-webkit-scrollbar-thumb { background: rgba(122, 110, 120, .25); border-radius: 999px; }
.yida-select-menu::-webkit-scrollbar-track { background: transparent; }
</style>
