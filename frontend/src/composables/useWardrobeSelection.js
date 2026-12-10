import { computed, ref, shallowRef } from 'vue'

export function useWardrobeSelection() {
  const limit = 100
  const selected = shallowRef(new Set())
  const ids = computed(() => [...selected.value])
  const selectionNotice = ref('')

  function add(items) {
    const next = new Set(selected.value)
    const candidates = items.filter(id => !next.has(id))
    const remaining = limit - next.size
    for (const id of candidates.slice(0, remaining)) next.add(id)
    selected.value = next
    selectionNotice.value = candidates.length > remaining ? '已达到每批 100 件上限。' : ''
  }

  function toggle(id) {
    if (!selected.value.has(id)) return add([id])
    const next = new Set(selected.value)
    next.delete(id)
    selected.value = next
    selectionNotice.value = ''
  }

  function clear() {
    selected.value = new Set()
    selectionNotice.value = ''
  }

  return { selected, ids, limit, selectionNotice, add, toggle, clear }
}
