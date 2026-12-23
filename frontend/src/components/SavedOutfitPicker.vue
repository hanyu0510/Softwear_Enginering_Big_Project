<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { session } from '../api/session'
import { fetchWardrobeItems, labelFor } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppImage from './AppImage.vue'
import StatusPanel from './StatusPanel.vue'

const props = defineProps({
  active: { type: Boolean, default: true },
  selectedIds: { type: Array, required: true },
  replacing: String,
  disabled: Boolean,
  selectionLimit: { type: Number, default: 8 },
  requireCategory: Boolean,
  excludeAccessories: Boolean,
})
const emit = defineEmits(['select'])
const keyword = ref('')
const search = ref(null)
const filters = reactive({ keyword: '', category: '', season: '', color: '' })
const page = ref(1)
const pageSize = 6
const dictionary = computed(() => session.dictionary || {})
const hasFilters = computed(() => Object.values(filters).some(Boolean))
const requestKey = computed(() => JSON.stringify([filters, page.value]))
const { data, busy, error, run, cancel } = useRequest((signal, query) => fetchWardrobeItems(query, signal))

async function load() {
  const key = requestKey.value
  const result = await run({ ...filters, page: page.value, pageSize })
  if (!result || !props.active || key !== requestKey.value) return
  const lastPage = Math.max(1, Math.ceil(result.total / pageSize))
  if (page.value > lastPage) page.value = lastPage
}

watch([() => props.active, requestKey], ([active]) => {
  if (active) load()
  else cancel()
}, { immediate: true })

function applySearch() {
  filters.keyword = keyword.value.trim()
  page.value = 1
}

function clearFilters() {
  keyword.value = ''
  Object.assign(filters, { keyword: '', category: '', season: '', color: '' })
  page.value = 1
}

function unavailableReason(item) {
  if (props.excludeAccessories && item.category === 'accessory') return '已关闭配饰'
  if (item.verify_status !== 'confirmed') return item.verify_status === 'pending' ? '待确认后可选' : '当前不可选'
  if (props.requireCategory && !item.category) return '补充分类后可指定'
  if (props.replacing && props.selectedIds.includes(item.id)) return '已在这套穿搭中'
  if (!props.replacing && props.selectedIds.length >= props.selectionLimit && !props.selectedIds.includes(item.id)) return '已达 ' + props.selectionLimit + ' 件上限'
  return ''
}

defineExpose({ reload: load, focusSearch: () => search.value?.focus({ preventScroll: true }) })
</script>

<template>
  <div class="outfit-picker">
    <form class="picker-search" role="search" aria-label="搜索可选衣物" @submit.prevent="applySearch">
      <input ref="search" v-model="keyword" type="search" class="control" aria-label="搜索衣物名称"
        placeholder="搜索衣物名称" maxlength="120">
      <AppButton type="submit" variant="secondary"><AppIcon name="search" />搜索</AppButton>
    </form>
    <div class="picker-filters">
      <label class="field">分类
        <select v-model="filters.category" class="control" @change="page = 1">
          <option value="">全部分类</option>
          <option v-for="entry in dictionary.categories" :key="entry.value" :value="entry.value">{{ entry.label }}</option>
        </select>
      </label>
      <label class="field">颜色
        <select v-if="dictionary.colors?.length" v-model="filters.color" class="control" @change="page = 1">
          <option value="">全部颜色</option>
          <option v-for="entry in dictionary.colors" :key="entry.value" :value="entry.value">{{ entry.label }}</option>
        </select>
        <input v-else class="control" :value="filters.color" maxlength="32" placeholder="全部颜色"
          @change="filters.color = $event.target.value.trim(); page = 1">
      </label>
      <label class="field">季节
        <select v-model="filters.season" class="control" @change="page = 1">
          <option value="">全部季节</option>
          <option v-for="entry in dictionary.seasons" :key="entry.value" :value="entry.value">{{ entry.label }}</option>
        </select>
      </label>
    </div>
    <div class="spread picker-context">
      <p v-if="data && !busy && !error" class="meta">{{ data.total }} 件衣物</p>
      <button v-if="hasFilters" type="button" class="text-button" @click="clearFilters">清除衣物筛选</button>
    </div>

    <StatusPanel v-if="busy" loading title="正在读取衣橱" />
    <StatusPanel v-else-if="error" error retry title="衣物加载失败" :message="error" @retry="load" />
    <template v-else-if="data?.list.length">
      <ul class="picker-grid">
        <li v-for="item in data.list" :key="item.id">
          <button type="button" class="picker-item" :aria-pressed="selectedIds.includes(item.id)"
            :disabled="disabled || !!unavailableReason(item)" @click="emit('select', item)">
            <span class="picker-photo">
              <AppImage class="picker-image" :path="item.thumb_url || item.image_url" />
              <span v-if="selectedIds.includes(item.id)" class="picker-mark"><AppIcon name="check" />已选</span>
            </span>
            <span class="picker-caption">
              <strong>{{ item.name }}</strong>
              <small>{{ labelFor('categories', item.category) }}</small>
              <small v-if="unavailableReason(item)" class="picker-reason">{{ unavailableReason(item) }}</small>
            </span>
          </button>
        </li>
      </ul>
      <nav v-if="data.total > pageSize" class="spread picker-pagination" aria-label="可选衣物分页">
        <AppButton variant="secondary" aria-label="上一页衣物" :disabled="page <= 1" @click="page--">上一页</AppButton>
        <span class="meta" aria-live="polite">第 {{ page }} / {{ Math.ceil(data.total / pageSize) }} 页</span>
        <AppButton variant="secondary" aria-label="下一页衣物" :disabled="page * pageSize >= data.total" @click="page++">下一页</AppButton>
      </nav>
    </template>
    <StatusPanel v-else-if="data" :title="hasFilters ? '没有符合条件的衣物' : '衣橱还没有衣物'"
      :message="hasFilters ? '试试换个关键词或清除筛选。' : '先在衣橱添加衣物，再回来搭配。'" />
  </div>
</template>

<style scoped>
.outfit-picker { display: grid; gap: 12px; }
.picker-search { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; }
.picker-filters { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.picker-filters .control { padding-inline: 8px; font-size: .875rem; text-overflow: ellipsis; }
.picker-context:empty { display: none; }
.picker-grid { list-style: none; margin: 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.picker-grid li { min-width: 0; }
.picker-item { display: grid; grid-template-rows: auto minmax(66px, 1fr); align-content: start; width: 100%; height: 100%; padding: 4px; text-align: start; border: 1px solid var(--line); border-radius: var(--radius); background: var(--white); }
.picker-item[aria-pressed="true"] { border-color: var(--brand-pressed); box-shadow: inset 0 0 0 1px var(--brand-pressed); background: var(--paper); }
.picker-item:disabled:not([aria-pressed="true"]) .picker-photo { opacity: .62; }
.picker-photo { position: relative; min-width: 0; }
.picker-image { aspect-ratio: 1.1; border-radius: 5px; }
.picker-image :deep(img) { object-fit: contain; }
.picker-mark { position: absolute; top: 5px; right: 5px; display: inline-flex; align-items: center; gap: 3px; padding: 2px 6px; border-radius: 4px; color: var(--white); background: var(--brand-pressed); font-size: .75rem; }
.picker-mark .icon { width: 13px; height: 13px; }
.picker-caption { display: grid; align-content: start; gap: 2px; padding: 6px; min-width: 0; overflow-wrap: anywhere; }
.picker-caption strong { font-size: .875rem; }
.picker-caption small { color: var(--muted); font-size: .75rem; }
.picker-caption .picker-reason { color: var(--warn); }
@media (min-width: 1250px) { .picker-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
</style>
