<script setup>
import { computed, ref, watch } from 'vue'
import { fetchSavedOutfit, fetchSavedOutfits } from '../api/savedOutfits'
import { useRequest } from '../composables/useRequest'
import AppButton from './AppButton.vue'
import AppSheet from './AppSheet.vue'
import StatusPanel from './StatusPanel.vue'

const open = defineModel({ type: Boolean, default: false })
const emit = defineEmits(['pick'])
const page = ref(1)
const pageSize = 8
const list = useRequest((signal, page) => fetchSavedOutfits({ page, pageSize }, signal))
const detail = useRequest((signal, id) => fetchSavedOutfit(id, signal))
const rows = list.data
const problem = ref('')
const applying = ref('')
const last = computed(() => Math.max(1, Math.ceil((rows.value?.total || 0) / pageSize)))

watch(open, value => {
  if (value) { problem.value = ''; list.run(page.value) }
  else { detail.cancel(); applying.value = '' }
})

function go(number) {
  page.value = number
  list.run(page.value)
}
async function select(id) {
  if (detail.busy.value) return
  applying.value = id
  problem.value = ''
  const outfit = await detail.run(id)
  if (!open.value || !outfit) return
  if (!outfit.items?.length || outfit.items.some(item => !item.available || item.current?.visibility !== 'public')) {
    problem.value = '这套穿搭含私密或失效单品。仅含本人当前公开衣物的穿搭可以关联。'
    return
  }
  emit('pick', outfit)
  open.value = false
}
</script>

<template>
  <AppSheet v-model="open" title="选择已保存穿搭">
    <p class="body-small muted">仅含本人公开衣物的穿搭可关联。分享不会改变衣物的公开设置。</p>
    <StatusPanel v-if="list.busy.value" loading title="正在读取穿搭" />
    <StatusPanel v-else-if="list.error.value" error retry title="暂时无法读取穿搭" :message="list.error.value" @retry="go(page)" />
    <StatusPanel v-else-if="rows && !rows.list.length" title="没有可选择的穿搭" />
    <ul v-else-if="rows" class="sheet-options">
      <li v-for="outfit in rows.list" :key="outfit.id">
        <button type="button" class="wrap" :disabled="detail.busy.value" @click="select(outfit.id)">
          {{ outfit.name }} <span v-if="detail.busy.value && applying === outfit.id" class="meta">正在核对</span>
        </button>
      </li>
    </ul>
    <p v-if="problem || detail.error.value" class="notice is-error wrap" role="alert">{{ problem || detail.error.value }}</p>
    <nav v-if="last > 1" class="spread" aria-label="穿搭分页">
      <AppButton variant="secondary" :disabled="page <= 1 || detail.busy.value" @click="go(page - 1)">上一页</AppButton>
      <span class="meta">第 {{ page }} / {{ last }} 页</span>
      <AppButton variant="secondary" :disabled="page >= last || detail.busy.value" @click="go(page + 1)">下一页</AppButton>
    </nav>
  </AppSheet>
</template>
