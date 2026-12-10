<script setup>
import { computed, nextTick, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { ApiError, describeError } from '../api/http'
import { fetchSavedOutfit, saveOutfit, updateSavedOutfit } from '../api/savedOutfits'
import { session } from '../api/session'
import { fetchItem } from '../api/wardrobe'
import { notify } from '../composables/useFeedback'
import { useRequest } from '../composables/useRequest'
import { returnToList, savedOutfitLocation, savedOutfitsBack } from '../router/wardrobe'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AppSheet from '../components/AppSheet.vue'
import SavedOutfitCollage from '../components/SavedOutfitCollage.vue'
import SavedOutfitOrder from '../components/SavedOutfitOrder.vue'
import SavedOutfitPicker from '../components/SavedOutfitPicker.vue'
import StatusPanel from '../components/StatusPanel.vue'
import TagPicker from '../components/TagPicker.vue'

const route = useRoute()
const router = useRouter()
const id = route.params.id
const title = id ? '编辑穿搭' : '创建穿搭'
const listLocation = computed(() => savedOutfitsBack(route))
const { busy: loading, error: loadError, failure: loadFailure, run: requestOutfit } =
  useRequest(signal => fetchSavedOutfit(id, signal))

const original = shallowRef()
const name = ref('')
const scenes = ref([])
const pieces = shallowRef([])
const saving = ref(false)
const checking = ref(false)
const saveError = ref('')
const needsRefresh = ref(false)
const resultUnknown = ref(false)
let submittedEdit
const asking = ref(false)
let answerNavigation
let leavingAfterSave = false
const lifetime = new AbortController()

const layout = window.matchMedia('(min-width: 1024px)')
const desktop = ref(layout.matches)
const picker = ref(null)
const addTrigger = ref(null)
const pickerOpen = ref(false)
const replacing = ref('')
const replacementName = computed(() => {
  const piece = pieces.value.find(entry => entry.itemId === replacing.value)
  return piece?.current?.name || piece?.snapshot?.name || '所选衣物'
})

function resize(event) {
  desktop.value = event.matches
  if (desktop.value) pickerOpen.value = false
}
layout.addEventListener('change', resize)
onScopeDispose(() => {
  lifetime.abort()
  layout.removeEventListener('change', resize)
  answerNavigation?.(false)
})

const selectedIds = computed(() => pieces.value.map(piece => piece.itemId))
const originalIds = computed(() => original.value?.items.map(piece => piece.itemId) || [])
const normalizedName = computed(() => name.value.trim())
const nameLength = computed(() => Array.from(normalizedName.value).length)
const busy = computed(() => saving.value || checking.value)
const editingLocked = computed(() => busy.value || resultUnknown.value)
const nameChanged = computed(() => normalizedName.value !== (original.value?.name?.trim() || ''))
const scenesChanged = computed(() => {
  const before = original.value?.sceneTags || []
  return before.length !== scenes.value.length || scenes.value.some(scene => !before.includes(scene))
})
const piecesChanged = computed(() => originalIds.value.length !== selectedIds.value.length ||
  selectedIds.value.some((itemId, index) => itemId !== originalIds.value[index]))
const dirty = computed(() => nameChanged.value || scenesChanged.value || piecesChanged.value)
const validation = computed(() => {
  if ((nameChanged.value || !id) && (nameLength.value < 1 || nameLength.value > 120)) return '请填写 1–120 字的穿搭名称。'
  if (!id || piecesChanged.value) {
    if (pieces.value.length < 2 || pieces.value.length > 8) return '请选择 2–8 件衣物。'
    if (pieces.value.some(piece => !piece.available)) return '请先替换或移除已失效的衣物。'
  }
  if (id && !dirty.value) return '修改后可保存。'
  return ''
})
const canSave = computed(() => !busy.value && !resultUnknown.value && !validation.value)

async function loadOutfit() {
  const outfit = await requestOutfit()
  if (!outfit) return
  const ordered = [...outfit.items].sort((a, b) => a.position - b.position)
  original.value = { ...outfit, items: ordered }
  name.value = outfit.name
  scenes.value = [...outfit.sceneTags]
  pieces.value = ordered
}
if (id) loadOutfit()

onBeforeRouteLeave(() => {
  if (leavingAfterSave || !session.token || session.expired) return true
  if (busy.value) return false
  if (!dirty.value) return true
  answerNavigation?.(false)
  asking.value = true
  return new Promise(resolve => { answerNavigation = resolve })
})

function finishLeave(allow) {
  asking.value = false
  answerNavigation?.(allow)
  answerNavigation = undefined
}

function openPicker(itemId = '') {
  replacing.value = itemId
  if (desktop.value) picker.value?.focusSearch()
  else pickerOpen.value = true
}

watch(pickerOpen, open => { if (!open && !desktop.value) replacing.value = '' })

function selectItem(item) {
  if (editingLocked.value || item.verify_status !== 'confirmed') return
  const selected = selectedIds.value.includes(item.id)
  const piece = { itemId: item.id, current: item, snapshot: { name: item.name }, available: true }
  if (replacing.value) {
    if (selected) return
    pieces.value = pieces.value.map(entry => entry.itemId === replacing.value ? piece : entry)
    replacing.value = ''
    if (!desktop.value) {
      pickerOpen.value = false
      nextTick(() => addTrigger.value?.focus({ preventScroll: true }))
    }
  } else if (selected) removeItem(item.id)
  else if (pieces.value.length < 8) pieces.value = [...pieces.value, piece]
}

function removeItem(itemId) {
  pieces.value = pieces.value.filter(piece => piece.itemId !== itemId)
  if (replacing.value === itemId) replacing.value = ''
}

function moveItem(from, to) {
  const ordered = [...pieces.value]
  const [piece] = ordered.splice(from, 1)
  ordered.splice(to, 0, piece)
  pieces.value = ordered
}

async function refreshItems() {
  if (busy.value) return
  checking.value = true
  try {
    const results = await Promise.allSettled(pieces.value.map(piece => fetchItem(piece.itemId, lifetime.signal)))
    if (lifetime.signal.aborted) return
    let unavailable = false
    let incomplete = false
    pieces.value = pieces.value.map((piece, index) => {
      const result = results[index]
      const current = result.status === 'fulfilled' ? result.value : null
      const gone = result.status === 'rejected' && [403, 404].includes(result.reason?.status)
      if (!current && !gone) { incomplete = true; return piece }
      const available = current?.verify_status === 'confirmed'
      if (!available) unavailable = true
      return { ...piece, current: available ? current : null, available }
    })
    needsRefresh.value = incomplete
    saveError.value = incomplete ? '部分衣物暂时无法核对，选择已保留，可以再次刷新。'
      : unavailable ? '衣物状态已刷新，请重新选择已失效的衣物。' : ''
    if (desktop.value) await picker.value?.reload()
  } finally { checking.value = false }
}

function payload() {
  if (!id) return { name: normalizedName.value, sceneTags: scenes.value, itemIds: selectedIds.value, sourceType: 'manual' }
  return {
    ...(nameChanged.value && { name: normalizedName.value }),
    ...(scenesChanged.value && { sceneTags: scenes.value }),
    ...(piecesChanged.value && { itemIds: selectedIds.value }),
  }
}

async function openSavedOutfit(savedId, message) {
  leavingAfterSave = true
  notify(message)
  await returnToList(router, savedOutfitLocation(route, savedId))
}

function matchesSubmittedEdit(outfit, edit) {
  if ('name' in edit && outfit.name !== edit.name) return false
  if ('sceneTags' in edit && (edit.sceneTags.length !== outfit.sceneTags.length ||
    edit.sceneTags.some(scene => !outfit.sceneTags.includes(scene)))) return false
  if (!('itemIds' in edit)) return true
  const actual = [...outfit.items].sort((a, b) => a.position - b.position)
  return actual.length === edit.itemIds.length && actual.every((piece, index) => piece.itemId === edit.itemIds[index])
}

async function verifySavedEdit() {
  if (!id || !resultUnknown.value || !submittedEdit || busy.value) return
  checking.value = true
  saveError.value = ''
  try {
    const outfit = await fetchSavedOutfit(id, lifetime.signal)
    if (lifetime.signal.aborted) return
    if (matchesSubmittedEdit(outfit, submittedEdit)) {
      await openSavedOutfit(outfit.id, '已核对穿搭修改')
    } else {
      resultUnknown.value = false
      saveError.value = '当前已保存的穿搭与本次修改不一致。你的编辑仍在这里，可以核对后再次保存。'
    }
  } catch (problem) {
    if (!lifetime.signal.aborted && problem.kind !== 'stale') {
      saveError.value = '暂时无法读取已保存的穿搭。请稍后重新核对。'
    }
  } finally { checking.value = false }
}

async function save() {
  if (!canSave.value) return
  saving.value = true
  saveError.value = ''
  needsRefresh.value = false
  const timeout = AbortSignal.timeout(20_000)
  const signal = AbortSignal.any([lifetime.signal, timeout])
  const changes = payload()
  let saved
  try {
    saved = id ? await updateSavedOutfit(id, changes, signal) : await saveOutfit(changes, signal)
    if (!saved?.id) throw new ApiError('protocol', '未收到保存后的穿搭编号')
  } catch (problem) {
    if (lifetime.signal.aborted) return
    if (timeout.aborted || ['network', 'protocol'].includes(problem.kind) || problem.status >= 500 || problem.status === 408) {
      submittedEdit = id ? changes : undefined
      resultUnknown.value = true
    } else if (problem.kind !== 'stale') {
      saveError.value = describeError(problem)
      needsRefresh.value = [404, 409].includes(problem.status) && (!id || piecesChanged.value)
    }
    return
  } finally { saving.value = false }
  if (lifetime.signal.aborted) return
  await openSavedOutfit(saved.id, id ? '穿搭已更新' : '穿搭已创建')
}
</script>

<template>
  <section class="screen editor-screen">
    <header class="page-lead"><h1 class="display">{{ title }}</h1></header>
    <StatusPanel v-if="loading" loading title="正在读取穿搭" />
    <StatusPanel v-else-if="loadFailure?.status === 404" title="穿搭已不存在或不可查看">
      <RouterLink :to="listLocation" class="button secondary">返回已保存穿搭</RouterLink>
    </StatusPanel>
    <StatusPanel v-else-if="loadError" error retry title="穿搭加载失败" :message="loadError" @retry="loadOutfit" />
    <div v-else-if="!id || original" class="editor-layout">
      <aside v-if="desktop" class="editor-panel desktop-picker" aria-labelledby="picker-heading">
        <div class="editor-heading">
          <h2 id="picker-heading" class="section-title">从衣橱选衣物</h2>
        </div>
        <div v-if="replacing" class="notice picker-replacing">
          <span class="wrap" role="status">正在替换「{{ replacementName }}」</span>
          <button type="button" class="text-button" @click="replacing = ''">取消替换</button>
        </div>
        <SavedOutfitPicker ref="picker" :selected-ids="selectedIds" :replacing="replacing" :disabled="editingLocked" @select="selectItem" />
      </aside>

      <form class="editor-panel editor-main" novalidate @submit.prevent="save">
        <section class="editor-preview" aria-labelledby="preview-heading">
          <div class="spread editor-heading">
            <h2 id="preview-heading" class="section-title">穿搭预览</h2>
            <span class="tag" aria-live="polite">已选 {{ pieces.length }} / 8 件</span>
          </div>
          <SavedOutfitCollage :items="pieces" />
          <button v-if="!desktop" ref="addTrigger" type="button" class="button secondary full editor-add" :disabled="editingLocked"
            @click="openPicker()"><AppIcon name="plus" />{{ pieces.length ? '选衣物' : '添加衣物' }}</button>
          <p v-if="pieces.length >= 8" class="body-small muted editor-add">已选满 8 件。可移除一件，或替换指定衣物。</p>
        </section>

        <fieldset class="editor-fields" :disabled="editingLocked" aria-label="穿搭信息">
          <div class="field">
            <label for="outfit-name">穿搭名称</label>
            <input id="outfit-name" v-model="name" class="control" placeholder="例如：周末城市散步"
              required :aria-invalid="nameLength > 120 || undefined" aria-describedby="outfit-name-length">
            <p id="outfit-name-length" :class="nameLength > 120 ? 'form-error' : 'meta'">{{ nameLength }} / 120 字</p>
          </div>
          <TagPicker v-model="scenes" label="适用场合" :entries="session.dictionary?.occasions" :max="7" />
        </fieldset>

        <section v-if="pieces.length" class="editor-order" aria-labelledby="order-heading">
          <div class="editor-heading">
            <h2 id="order-heading" class="section-title">已选衣物</h2>
            <p class="meta">{{ desktop ? '拖动手柄或用上下箭头排序。' : '用上下箭头调整顺序。' }}</p>
          </div>
          <SavedOutfitOrder :items="pieces" :disabled="editingLocked" @move="moveItem" @replace="openPicker" @remove="removeItem" />
        </section>

        <div class="editor-footer">
          <div v-if="resultUnknown" class="notice is-warning editor-feedback" role="alert">
            <p>{{ id ? '暂时无法确认保存结果。可读取已保存的穿搭，核对这次修改。'
              : '暂时无法确认保存结果。草稿仍在此页，请先到已保存穿搭核对，再决定是否重试。' }}</p>
            <AppButton v-if="id" variant="secondary" :busy="checking" @click="verifySavedEdit">核对已保存的穿搭</AppButton>
            <div v-else class="actions">
              <RouterLink :to="listLocation" target="_blank" rel="noopener" class="button secondary">在新标签页核对</RouterLink>
              <button type="button" class="text-button" @click="resultUnknown = false">我已核对，允许重试</button>
            </div>
          </div>
          <div v-if="saveError" class="notice is-error editor-feedback" role="alert">
            <p class="wrap">{{ saveError }}</p>
            <AppButton v-if="needsRefresh" variant="secondary" :busy="checking" @click="refreshItems">刷新衣橱并核对已选衣物</AppButton>
          </div>
          <p v-if="validation" class="body-small muted" aria-live="polite">{{ validation }}</p>
          <AppButton type="submit" class="full" :busy="saving" :disabled="!canSave">{{ id ? '保存修改' : '保存穿搭' }}</AppButton>
        </div>
      </form>
    </div>

    <AppSheet v-if="!desktop" v-model="pickerOpen" :title="replacing ? '替换衣物' : '选择衣物'">
      <div class="picker-scroll">
        <div v-if="replacing" class="notice picker-replacing">
          <span class="wrap" role="status">正在替换「{{ replacementName }}」</span>
          <button type="button" class="text-button" @click="pickerOpen = false">取消替换</button>
        </div>
        <SavedOutfitPicker :active="pickerOpen" :selected-ids="selectedIds" :replacing="replacing" :disabled="editingLocked" @select="selectItem" />
      </div>
      <div class="picker-footer">
        <span class="tag" aria-live="polite">已选 {{ pieces.length }} / 8 件</span>
        <AppButton @click="pickerOpen = false">完成选择</AppButton>
      </div>
    </AppSheet>
    <AppSheet :model-value="asking" title="放弃未保存的穿搭修改？"
      @update:model-value="value => { if (!value) finishLeave(false) }">
      <div class="actions">
        <AppButton variant="secondary" @click="finishLeave(false)">继续编辑</AppButton>
        <AppButton @click="finishLeave(true)">放弃修改</AppButton>
      </div>
    </AppSheet>
  </section>
</template>

<style scoped>
.editor-screen { max-width: 1330px; }
.editor-layout { display: grid; gap: 16px; align-items: start; }
.editor-panel { min-width: 0; padding: 14px; border: 1px solid var(--line); border-radius: var(--radius-panel); background: var(--white); }
.editor-main { display: grid; gap: 16px; }
.editor-heading { margin-bottom: 10px; }
.editor-heading p { margin-top: 3px; }
.editor-fields { display: grid; min-width: 0; gap: 10px; padding: 12px 0 0; margin: 0; border: 0; border-top: 1px solid var(--line); }
.editor-add, .picker-footer { margin-top: 10px; }
.editor-footer { display: grid; gap: 8px; }
.picker-scroll { max-height: min(54dvh, 440px); overflow-y: auto; overscroll-behavior: contain; padding: 3px; margin: -3px; }
.picker-footer { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding-top: 12px; border-top: 1px solid var(--line); }
.picker-replacing { margin-bottom: 10px; align-items: center; justify-content: space-between; }
.picker-replacing .text-button { flex: none; }
.editor-feedback { display: grid; gap: 8px; }
.editor-feedback > .brand-button { justify-self: start; }
@media (min-width: 1024px) {
  .editor-layout { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 20px; }
  .editor-panel { padding: 18px; }
}
</style>
