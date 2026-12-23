<script setup>
import { nextTick, ref } from 'vue'
import AppIcon from './AppIcon.vue'
import AppImage from './AppImage.vue'

const props = defineProps({ items: { type: Array, required: true }, disabled: Boolean })
const emit = defineEmits(['move', 'replace', 'remove'])
const dragging = ref(null)
const target = ref(null)
const announcement = ref('')

function name(item) {
  return item.current?.name || item.snapshot?.name || '未命名单品'
}

function beginDrag(event, index) {
  if (props.disabled) { event.preventDefault(); return }
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', props.items[index].itemId)
  dragging.value = index
}

function dragOver(event, index) {
  if (props.disabled || dragging.value == null) return
  event.preventDefault()
  event.dataTransfer.dropEffect = 'move'
  target.value = index
}

function clearDrag() {
  dragging.value = null
  target.value = null
}

function drop(event, index) {
  event.preventDefault()
  if (dragging.value != null) move(dragging.value, index)
  clearDrag()
}

async function move(from, to, button) {
  if (props.disabled || from === to || to < 0 || to >= props.items.length) return
  const row = button?.closest('li')
  announcement.value = `${name(props.items[from])}已移到第 ${to + 1} 件`
  emit('move', from, to)
  await nextTick()
  if (button && row?.isConnected) {
    const focus = button.disabled ? row.querySelector('button[data-move]:not(:disabled)') : button
    focus?.focus({ preventScroll: true })
  }
}
</script>

<template>
  <div v-if="items.length">
    <ol class="outfit-order" aria-label="调整衣物顺序">
      <li v-for="(item, index) in items" :key="item.itemId" class="ordered-piece"
        :class="{ 'drop-target': target === index && dragging !== index }"
        @dragover="dragOver($event, index)" @drop="drop($event, index)">
        <div class="piece-name">
          <span v-if="items.length > 1 && !disabled" class="drag-grip" aria-hidden="true" draggable="true"
            @dragstart="beginDrag($event, index)" @dragend="clearDrag" />
          <span class="piece-position">{{ index + 1 }}</span>
          <AppImage v-if="item.available && item.current" class="piece-thumb"
            :path="item.current.thumb_url || item.current.image_url" />
          <span v-else class="piece-thumb piece-thumb-placeholder" aria-hidden="true"><AppIcon name="hanger" /></span>
          <div>
            <strong>{{ name(item) }}</strong>
            <p v-if="!item.available" class="meta piece-unavailable">衣物已不可用 · 保存时的照片</p>
          </div>
        </div>
        <div class="piece-actions">
          <button type="button" class="icon-button" data-move :aria-label="`上移${name(item)}`"
            :disabled="disabled || index === 0" @click="move(index, index - 1, $event.currentTarget)"><AppIcon name="up" /></button>
          <button type="button" class="icon-button" data-move :aria-label="`下移${name(item)}`"
            :disabled="disabled || index === items.length - 1" @click="move(index, index + 1, $event.currentTarget)"><AppIcon name="down" /></button>
          <button type="button" class="text-button" :disabled="disabled" :aria-label="`替换${name(item)}`" @click="emit('replace', item.itemId)">替换</button>
          <button type="button" class="text-button" :disabled="disabled" :aria-label="`移除${name(item)}`" @click="emit('remove', item.itemId)">移除</button>
        </div>
      </li>
    </ol>
    <p class="visually-hidden" aria-live="polite">{{ announcement }}</p>
  </div>
</template>

<style scoped>
.outfit-order { list-style: none; padding: 0; margin: 0; }
.ordered-piece { display: flex; align-items: center; justify-content: space-between; gap: 4px 10px; flex-wrap: wrap; padding-block: 4px; border-bottom: 1px solid var(--line); }
.ordered-piece.drop-target { box-shadow: inset 0 -2px var(--brand); background: var(--paper); }
.piece-name { display: flex; align-items: center; gap: 8px; min-width: 0; flex: 1 1 140px; }
.piece-name strong { font-size: .875rem; overflow-wrap: anywhere; }
.piece-unavailable { color: var(--warn); }
.piece-position { font: 1.1rem var(--serif); color: var(--brand-pressed); }
.piece-position { flex: none; min-width: 18px; text-align: center; }
.piece-thumb { flex: none; width: 36px; height: 36px; border-radius: 5px; overflow: hidden; background: var(--oat); }
.piece-thumb :deep(img) { object-fit: contain; }
.piece-thumb-placeholder { display: grid; place-items: center; color: var(--muted); }
.piece-thumb-placeholder .icon { width: 18px; height: 18px; }
.piece-actions { display: flex; gap: 2px; margin-left: auto; align-items: center; }
.piece-actions .icon { width: 17px; height: 17px; }
.piece-actions button:disabled { opacity: .35; }
.drag-grip { display: none; flex: none; width: 20px; height: 36px; border-radius: 5px; cursor: grab; color: var(--control); }
.drag-grip::after { content: ''; display: block; width: 12px; height: 18px; margin: 9px auto; background: radial-gradient(circle, currentColor 1px, transparent 1.5px) 0 0 / 6px 6px; }
@media (min-width: 768px) and (pointer: fine) { .drag-grip { display: block; } }
@media (max-width: 560px) {
  .ordered-piece { gap: 0 6px; padding-block: 2px; }
  .piece-name { flex-basis: 120px; gap: 5px; }
  .piece-actions { gap: 0; }
  .piece-actions .text-button { font-size: .8125rem; }
}
</style>
