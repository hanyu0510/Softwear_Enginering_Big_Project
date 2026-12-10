<script setup>
import { computed, onScopeDispose, reactive, ref, shallowRef } from 'vue'
import { onBeforeRouteLeave, useRoute } from 'vue-router'
import { describeError } from '../api/http'
import { loadIdentity, session } from '../api/session'
import { fetchItem, labelFor } from '../api/wardrobe'
import { confirmRecognitionBatch, fetchRecognitionBatch, recognitionResponseUnknown } from '../api/wardrobeRecognition'
import { recognitionDraft, rememberRecognitionDraft } from '../composables/recognitionDraft'
import { useRequest } from '../composables/useRequest'
import { createItemFields, itemFieldLabel, itemFieldValues } from '../itemFields'
import { itemBack, itemQuery, wardrobeIntakeLocation } from '../router/wardrobe'
import AppButton from '../components/AppButton.vue'
import AppImage from '../components/AppImage.vue'
import AppSheet from '../components/AppSheet.vue'
import ItemColorLabel from '../components/ItemColorLabel.vue'
import ItemFields from '../components/ItemFields.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const batchId = route.params.batchId
const viewer = session.user?.id
const draftKey = 'batch-confirm:' + batchId
const request = useRequest(signal => fetchRecognitionBatch(batchId, signal))
const batch = request.data
const candidates = computed(() => batch.value?.candidates || [])
const pending = computed(() => candidates.value.filter(item => item.status === 'pending'))
const ready = computed(() => ['ready', 'partial'].includes(batch.value?.status))
const chosen = ref([])
const drafts = reactive(new Map())
const editorOpen = ref(false)
const editor = shallowRef(null)
const fields = ref(createItemFields())
const checkedName = ref(false)
const confirmError = ref('')
const readError = ref('')
const confirmation = shallowRef(recognitionDraft(draftKey))
const submitting = ref(false)
const readback = ref(false)
const confirmedItems = shallowRef([])
const count = computed(() => chosen.value.length)
const busy = computed(() => submitting.value || readback.value || request.busy.value)
const limit = 8
const statuses = { recognizing: '正在识图', ready: '待确认', partial: '部分候选已处理', completed: '已处理', failed: '识图失败' }
let active = true
onScopeDispose(() => { active = false })
onBeforeRouteLeave(() => !submitting.value || !session.token || session.expired)

function values(candidate) {
  return drafts.get(candidate.id) || createItemFields(candidate.suggestion ?? {})
}

function toggle(id) {
  if (busy.value || confirmation.value) return
  if (chosen.value.includes(id)) chosen.value = chosen.value.filter(value => value !== id)
  else if (chosen.value.length < limit) chosen.value = [...chosen.value, id]
  confirmError.value = ''
}

function selectAll() {
  chosen.value = pending.value.slice(0, limit).map(item => item.id)
  confirmError.value = ''
}

function edit(candidate) {
  editor.value = candidate
  fields.value = createItemFields(values(candidate))
  checkedName.value = false
  editorOpen.value = true
}

function keepEdits() {
  checkedName.value = true
  if (!fields.value.name.trim()) {
    document.getElementById('item-name')?.focus()
    return
  }
  drafts.set(editor.value.id, createItemFields(fields.value))
  confirmError.value = ''
  editorOpen.value = false
}

function remember(value) {
  if (!active || viewer !== session.user?.id) return
  confirmation.value = value
  rememberRecognitionDraft(draftKey, value, viewer)
}

async function refresh() {
  const value = await request.run()
  if (!active || !value) return
  const pendingIds = new Set(value.candidates.filter(item => item.status === 'pending').map(item => item.id))
  chosen.value = chosen.value.filter(id => pendingIds.has(id))
  const record = confirmation.value
  if (!record) return
  const submitted = value.candidates.filter(item => record.ids.includes(item.id))
  if (submitted.length !== record.ids.length || submitted.some(item => item.status === 'pending')) return
  const imported = submitted.filter(item => item.status === 'imported' && item.itemId).map(item => item.itemId)
  readback.value = true
  readError.value = ''
  try {
    const items = await Promise.all(imported.map(id => fetchItem(id)))
    if (!active) return
    confirmedItems.value = items
    confirmError.value = ''
    remember(null)
  } catch (error) {
    if (active && error.kind !== 'stale') readError.value = describeError(error)
  } finally { readback.value = false }
}

async function confirm() {
  if (busy.value || confirmation.value || !count.value || !ready.value || count.value > limit) return
  const selected = pending.value.filter(item => chosen.value.includes(item.id))
  if (!selected.length) return
  const incomplete = selected.find(item => !values(item).name.trim())
  if (incomplete) {
    confirmError.value = '请先填写已选衣物的名称。'
    edit(incomplete)
    return
  }
  const payload = selected.map(item => ({ candidateId: item.id, selected: true, ...itemFieldValues(values(item)) }))
  submitting.value = true
  confirmError.value = ''
  confirmedItems.value = []
  remember({ confirming: true, ids: selected.map(item => item.id) })
  try {
    const result = await confirmRecognitionBatch(batchId, payload)
    if (active && Array.isArray(result?.list)) remember({ ...confirmation.value, responseIds: result.list.map(item => item.id) })
  } catch (error) {
    if (!active || error.kind === 'stale') return
    if (!recognitionResponseUnknown(error)) remember(null)
    confirmError.value = describeError(error)
  } finally {
    submitting.value = false
    if (active) await refresh()
  }
}

refresh()
</script>

<template>
  <section class="screen recognition-batch">
    <header class="page-lead">
      <h1 class="display">确认批量识图</h1>
      <p class="body-small muted">挑选需要加入衣橱的单品，并核对名称和属性。</p>
    </header>
    <StatusPanel v-if="!batch && request.busy.value" loading title="正在读取批次" />
    <StatusPanel v-else-if="!batch && request.error.value" error retry title="批次暂不可用" :message="request.error.value" @retry="refresh">
      <RouterLink :to="wardrobeIntakeLocation(route, '/batch')" class="button secondary">返回批量识图</RouterLink>
    </StatusPanel>
    <div v-else-if="batch" class="batch-layout">
      <aside class="batch-reference stack">
        <div class="spread"><h2 class="section-title">原始照片</h2><span class="tag">{{ statuses[batch.status] || batch.status }}</span></div>
        <AppImage class="batch-source" :path="batch.sourceFileId ? '/api/v1/uploads/' + encodeURIComponent(batch.sourceFileId) : ''" alt="批量识图原始照片" eager />
        <AppButton variant="secondary" :busy="request.busy.value" :disabled="submitting || readback" @click="refresh">重新读取批次</AppButton>
        <RouterLink :to="wardrobeIntakeLocation(route, '/batch')" class="button secondary">返回批量识图</RouterLink>
      </aside>
      <div class="stack">
        <StatusPanel v-if="batch.status === 'recognizing'" loading title="正在识图" message="可重新读取批次查看状态。" />
        <StatusPanel v-else-if="batch.status === 'failed'" error title="批量识图未完成" :message="batch.errorMessage">
          <RouterLink :to="wardrobeIntakeLocation(route, '/manual')" class="button secondary">手动添加</RouterLink>
        </StatusPanel>
        <p v-if="request.error.value || readError" class="notice is-error wrap" role="alert">{{ readError || request.error.value }}</p>
        <div v-if="confirmedItems.length" class="notice stack" role="status">
          <strong>已回读 {{ confirmedItems.length }} 件入库衣物</strong>
          <div class="actions">
            <RouterLink v-for="item in confirmedItems" :key="item.id"
              :to="{ path: '/wardrobe/items/' + encodeURIComponent(item.id), query: itemQuery(route.query) }" class="text-button">{{ item.name }}</RouterLink>
          </div>
          <RouterLink :to="itemBack(route)" class="button secondary">返回衣橱</RouterLink>
        </div>
        <StatusPanel v-if="confirmation && !submitting" title="正在核对入库结果"
          :message="confirmation.responseIds ? '已收到提交响应，重新读取批次核对实际入库记录。' : '暂无法确认原请求是否已完成，先重新读取批次。'">
          <AppButton variant="secondary" :busy="busy" @click="refresh">核对入库结果</AppButton>
        </StatusPanel>
        <section v-if="candidates.length || ready" class="stack" aria-labelledby="recognition-candidates">
          <div class="spread candidate-toolbar">
            <div><h2 id="recognition-candidates" class="section-title">候选衣物</h2>
              <p class="meta" aria-live="polite">{{ candidates.length }} 件候选 · 已选择 {{ count }} 件</p></div>
            <div v-if="pending.length && ready" class="actions">
              <AppButton variant="secondary" :disabled="busy || !!confirmation" @click="selectAll">全选待确认</AppButton>
              <AppButton variant="secondary" :disabled="!count || busy || !!confirmation" @click="chosen = []">清空选择</AppButton>
            </div>
          </div>
          <ul class="candidate-grid">
            <li v-for="(item, index) in candidates" :key="item.id" :class="{ 'is-chosen': chosen.includes(item.id) }">
              <AppImage class="candidate-image" :path="item.thumbUrl || item.imageUrl" :alt="values(item).name || '候选衣物 ' + (index + 1)" />
              <div class="candidate-copy stack">
                <strong class="wrap">{{ values(item).name || '候选衣物 ' + (index + 1) }}</strong>
                <div class="meta candidate-attributes">
                  <span>{{ values(item).category ? labelFor('categories', values(item).category) : '分类待补充' }}</span>
                  <ItemColorLabel v-if="values(item).color" :name="values(item).color" :label="labelFor('colors', values(item).color)" />
                  <span v-if="values(item).material">{{ values(item).material }}</span>
                </div>
                <p v-if="item.status === 'pending' && item.lowConfidenceFields?.length" class="meta wrap">需核对 {{ item.lowConfidenceFields.map(itemFieldLabel).join('、') }}</p>
                <div v-if="item.status === 'pending' && ready" class="candidate-actions">
                  <label class="candidate-select">
                    <input type="checkbox" :checked="chosen.includes(item.id)" :disabled="busy || !!confirmation || count >= limit && !chosen.includes(item.id)"
                      :aria-label="'选择 ' + (values(item).name || '候选衣物 ' + (index + 1))" @change="toggle(item.id)">
                    选择
                  </label>
                  <button type="button" class="text-button" :disabled="busy || !!confirmation"
                    :aria-label="'编辑 ' + (values(item).name || '候选衣物 ' + (index + 1))" @click="edit(item)">编辑属性</button>
                </div>
                <RouterLink v-else-if="item.status === 'imported' && item.itemId"
                  :to="{ path: '/wardrobe/items/' + encodeURIComponent(item.itemId), query: itemQuery(route.query) }" class="text-button">查看已入库衣物</RouterLink>
                <p v-else-if="item.status === 'rejected'" class="meta">未入库</p>
              </div>
            </li>
          </ul>
          <p v-if="confirmError" class="notice is-error wrap" role="alert">{{ confirmError }}</p>
          <div v-if="ready && pending.length" class="stack">
            <p class="meta">一次最多确认 {{ limit }} 件。本次只提交已选衣物，未选候选可稍后处理。</p>
            <AppButton :busy="submitting" :disabled="!count || busy || !!confirmation" @click="confirm">确认加入衣橱<span v-if="count"> · {{ count }} 件</span></AppButton>
          </div>
        </section>
      </div>
    </div>
    <AppSheet v-model="editorOpen" title="编辑候选衣物">
      <form v-if="session.dictionary && editor" class="stack" novalidate @submit.prevent="keepEdits">
        <AppImage class="candidate-editor-photo" :path="editor.thumbUrl || editor.imageUrl" alt="当前候选衣物" />
        <ItemFields v-model="fields" optional-category :bad-name="checkedName && !fields.name.trim()" />
        <div class="candidate-actions">
          <AppButton variant="secondary" @click="editorOpen = false">取消</AppButton>
          <AppButton type="submit">保留属性修改</AppButton>
        </div>
      </form>
      <StatusPanel v-else-if="!session.dictionary" retry title="衣物字典暂不可用" :message="session.detailsError" @retry="loadIdentity" />
    </AppSheet>
  </section>
</template>

<style scoped>
.batch-layout { display: grid; gap: 16px; align-items: start; }
.batch-reference { padding: 12px; border: 1px solid var(--line); border-radius: var(--radius-panel); background: var(--paper); }
.batch-source { height: clamp(180px, 35vw, 360px); }
.batch-source :deep(img), .candidate-image :deep(img), .candidate-editor-photo :deep(img) { object-fit: contain; }
.candidate-toolbar { flex-wrap: wrap; }
.candidate-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; padding: 0; margin: 0; list-style: none; }
.candidate-grid li { min-width: 0; overflow: hidden; border: 1px solid var(--line); border-radius: var(--radius); background: var(--white); }
.candidate-grid li.is-chosen { border-color: var(--brand-pressed); box-shadow: inset 0 0 0 1px var(--brand-pressed); }
.candidate-image { height: clamp(106px, 30vw, 200px); border-radius: 0; }
.candidate-copy { padding: 8px; gap: 4px; }
.candidate-attributes { display: flex; flex-wrap: wrap; align-items: center; gap: 3px 8px; }
.candidate-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 4px; }
.candidate-select { display: flex; align-items: center; gap: 5px; min-height: var(--touch); }
.candidate-select input { accent-color: var(--brand); width: 16px; height: 16px; flex: none; }
.candidate-actions .text-button { justify-self: end; }
.candidate-editor-photo { height: 126px; }
@media (min-width: 760px) {
  .batch-layout { grid-template-columns: minmax(0, .8fr) minmax(0, 1.35fr); }
}
</style>
