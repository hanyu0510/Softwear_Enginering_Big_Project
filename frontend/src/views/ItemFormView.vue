<script setup>
import { computed, onScopeDispose, reactive, ref, shallowRef } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { api, loadIdentity, session } from '../api/session'
import { describeError } from '../api/http'
import { courseEnabled } from '../api/capabilities'
import { fetchItem, itemPath, prepareImage, uploadItemImage } from '../api/wardrobe'
import { confirmRecognizedItem, findRecognizedItem, recognitionResponseUnknown, retryGarmentRecognition } from '../api/wardrobeRecognition'
import { useRequest } from '../composables/useRequest'
import { recognitionDraft, rememberRecognitionDraft } from '../composables/recognitionDraft'
import { useRecognitionQuota } from '../composables/useRecognitionQuota'
import { notify } from '../composables/useFeedback'
import { itemBack, itemQuery, wardrobeIntakeLocation, wardrobeQuery } from '../router/wardrobe'
import { createItemFields, itemFieldLabel, itemFieldValues } from '../itemFields'
import AppButton from '../components/AppButton.vue'
import AppImage from '../components/AppImage.vue'
import AppIcon from '../components/AppIcon.vue'
import AppSheet from '../components/AppSheet.vue'
import ItemFields from '../components/ItemFields.vue'
import RecognitionQuotaCard from '../components/RecognitionQuotaCard.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const id = route.params.id
const recognition = route.path.startsWith('/wardrobe/recognition/')
const newItem = !id
const confirmationKey = recognition ? 'item-confirm:' + id : ''
const viewer = session.user?.id
const failedSource = newItem && typeof route.query.failedItem === 'string' ? route.query.failedItem : ''
const importedMode = newItem && ['single', 'batch'].includes(route.query.photoDraft) ? route.query.photoDraft : ''
const quota = recognition && !courseEnabled ? useRecognitionQuota() : null
const stage = ref(newItem ? 'upload' : 'fields')
const preview = ref('')
const selected = shallowRef()
const uploaded = shallowRef()
const original = shallowRef()
const fields = reactive(createItemFields())
const busy = ref(false)
const action = ref('')
const message = ref('')
const checkedFields = ref(false)
const badName = computed(() => checkedFields.value && !fields.name.trim())
const badCategory = computed(() => checkedFields.value && !fields.category)
const recognizeFailed = ref(false)
const fieldChanged = ref(false)
const ask = ref(false)
const writeUnknown = ref(!!(recognition && recognitionDraft(confirmationKey)))
const linkedPhoto = ref(false)
let resolveNavigation
let active = true
let savedFields
const { busy: loading, error: loadError, run: requestItem } = useRequest(signal => fetchItem(id || failedSource, signal))
const title = computed(() => recognition ? '确认识图建议' : newItem ? (courseEnabled ? '添加衣物' : '手动添加') : '编辑衣物')
const recognitionStatus = computed(() => recognition ? original.value?.verify_status : '')
const confirmedLocation = computed(() => ({ path: '/wardrobe/items/' + encodeURIComponent(id), query: itemQuery(route.query) }))

function setFields(item = {}) {
  Object.assign(fields, createItemFields(item))
  savedFields = itemFieldValues(fields)
}
async function load() {
  const item = await requestItem()
  if (!item) return
  if (failedSource) {
    if (item.verify_status !== 'failed') {
      message.value = '这件衣物的状态已变化，请选择新的照片。'
      return
    }
    linkedPhoto.value = true
    uploaded.value = { fileId: item.imageFileId, url: item.image_url }
    stage.value = 'fields'
    return
  }
  original.value = item
  if (recognition && item.verify_status === 'confirmed') {
    writeUnknown.value = false
    rememberRecognitionDraft(confirmationKey, null, viewer)
  }
  if (!fieldChanged.value) setFields(item)
}
if (id || failedSource) load()
else {
  const handoff = importedMode && recognitionDraft(importedMode)
  if (handoff && ['preview', 'failed'].includes(handoff.status)) {
    selected.value = handoff.file
    uploaded.value = handoff.upload
    if (selected.value) preview.value = URL.createObjectURL(selected.value)
    if (selected.value || uploaded.value) stage.value = 'fields'
  }
  setFields()
}

function releasePreview() {
  if (preview.value) URL.revokeObjectURL(preview.value)
  preview.value = ''
}
onScopeDispose(() => { active = false; releasePreview(); resolveNavigation?.(false) })
onBeforeRouteLeave(() => {
  if (!fieldChanged.value || !session.token || session.expired) return true
  ask.value = true
  return new Promise(resolve => { resolveNavigation = resolve })
})
function confirmLeave(allow) {
  if (allow) fieldChanged.value = false
  resolveNavigation?.(allow)
  resolveNavigation = undefined
  ask.value = false
}

async function choose(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || busy.value) return
  message.value = ''
  recognizeFailed.value = false
  busy.value = true
  action.value = 'preparing'
  try {
    const image = await prepareImage(file)
    if (!active) return
    releasePreview()
    selected.value = image
    uploaded.value = null
    linkedPhoto.value = false
    writeUnknown.value = false
    preview.value = URL.createObjectURL(image)
  } catch (error) { message.value = describeError(error) }
  finally { busy.value = false; action.value = '' }
}
async function upload() {
  if (uploaded.value) return uploaded.value
  if (!selected.value) throw new Error('请选择衣物照片')
  uploaded.value = await uploadItemImage(selected.value)
  return uploaded.value
}

async function analyze() {
  if (!courseEnabled || busy.value) return
  busy.value = true
  message.value = ''
  action.value = 'recognize'
  try {
    const { fileId } = await upload()
    const result = await api('/ai/recognize', { method: 'POST', body: { imageFileId: fileId } })
    if (active) await router.push({ path: '/wardrobe/recognition/' + result.id, query: wardrobeQuery(route.query) })
  } catch (error) {
    if (active && error.kind !== 'stale') {
      message.value = describeError(error)
      recognizeFailed.value = error.code === 50002
    }
  } finally { busy.value = false; action.value = '' }
}

async function showSaved(item) {
  fieldChanged.value = false
  if (recognition) rememberRecognitionDraft(confirmationKey, null, viewer)
  if (importedMode) rememberRecognitionDraft(importedMode, null, viewer)
  if (failedSource && recognitionDraft('single')?.resultId === failedSource) rememberRecognitionDraft('single', null, viewer)
  notify(recognition ? '已确认并保存衣物' : '衣物已保存')
  await router.replace({ path: '/wardrobe/items/' + encodeURIComponent(item.id), query: itemQuery(route.query) })
}

async function readSaveResult() {
  if (busy.value) return
  busy.value = true
  try {
    const item = recognition ? await fetchItem(id) : await findRecognizedItem(uploaded.value.fileId)
    if (!active) return
    if (item?.verify_status === 'confirmed') await showSaved(item)
    else message.value = '暂时未读到已确认的衣物。可以继续核对，或返回衣橱查看。'
  } catch (error) {
    if (active && error.kind !== 'stale') message.value = describeError(error)
  } finally { busy.value = false }
}

async function retryRecognition() {
  if (busy.value || recognitionStatus.value !== 'failed' || !quota?.canRecognize.value) return
  busy.value = true
  action.value = 'recognize'
  message.value = ''
  try {
    await retryGarmentRecognition(id)
    await load()
  } catch (error) {
    if (!active || error.kind === 'stale') return
    await load()
    if (recognitionStatus.value !== 'pending') message.value = describeError(error)
  } finally {
    busy.value = false
    action.value = ''
    if (active) quota.run()
  }
}

async function save() {
  if (busy.value || writeUnknown.value || !session.dictionary || recognition && recognitionStatus.value !== 'pending') return
  checkedFields.value = true
  if (badName.value || badCategory.value) {
    document.getElementById(badName.value ? 'item-name' : 'item-category')?.focus()
    return
  }
  busy.value = true
  action.value = 'save'
  message.value = ''
  let finalWrite = false
  let confirmAccepted = false
  try {
    const values = itemFieldValues(fields)
    let result
    if (newItem) {
      const { fileId } = await upload()
      finalWrite = true
      result = await api('/items', { method: 'POST', body: { ...values, imageFileId: fileId } })
    } else {
      const changes = Object.fromEntries(Object.entries(values)
        .filter(([key, value]) => JSON.stringify(savedFields[key]) !== JSON.stringify(value)))
      result = Object.keys(changes).length ? await api(itemPath(id), { method: 'PATCH', body: changes }) : original.value
      savedFields = values
      if (recognition) {
        finalWrite = true
        rememberRecognitionDraft(confirmationKey, { confirming: true }, viewer)
        await confirmRecognizedItem(id)
        confirmAccepted = true
        result = await fetchItem(id)
        if (result.verify_status !== 'confirmed') {
          writeUnknown.value = true
          message.value = '还未读到已确认状态，请核对入库结果。'
          return
        }
      }
    }
    if (active) await showSaved(result)
  } catch (error) {
    if (active && error.kind !== 'stale') {
      writeUnknown.value = confirmAccepted || finalWrite && (recognitionResponseUnknown(error) || recognition && error.status === 409)
      if (recognition && !writeUnknown.value) rememberRecognitionDraft(confirmationKey, null, viewer)
      message.value = describeError(error)
    }
  }
  finally { busy.value = false; action.value = '' }
}
</script>

<template>
  <section class="screen screen-form item-form-screen">
    <div class="page-lead"><h1 class="display">{{ title }}</h1>
      <p v-if="newItem" class="body-small muted">{{ stage === 'upload' ? '先选一张清晰的衣物照片。' : '填写衣物信息并保存至个人衣橱。' }}</p>
    </div>
    <StatusPanel v-if="loading" loading />
    <StatusPanel v-else-if="loadError" error retry :message="loadError" @retry="load" />
    <template v-else>
      <p v-if="recognitionStatus === 'pending'" class="notice is-warning">
        <AppIcon name="info" /><span><template v-if="courseEnabled">识图流程演示 · 模拟建议。</template>当前状态为待确认，请核对属性后加入衣橱。<template v-if="original.low_confidence_fields?.length"> 需核对 {{ original.low_confidence_fields.map(itemFieldLabel).join('、') }}。</template></span>
      </p>
      <div class="item-form-layout">
      <div v-if="newItem" class="upload-block item-form-media">
        <AppImage v-if="preview || uploaded" class="upload-preview" :preview="preview" :path="uploaded?.url" alt="衣物预览" />
        <input id="garment-photo" type="file" class="file-input" accept="image/jpeg,image/png,image/webp" :disabled="busy" @change="choose">
        <label for="garment-photo" :class="preview || uploaded ? 'button secondary' : 'upload-drop'">
          <span v-if="preview || uploaded">重新选择图片</span><span v-else><AppIcon name="image" /><strong>选择衣物图片</strong><br><small class="meta">JPEG / PNG / WebP · 大图自动压缩</small></span>
        </label>
        <p v-if="action === 'preparing'" class="body-small muted" role="status">正在处理照片</p>
      </div>
      <AppImage v-else-if="original" class="upload-preview item-form-media" :path="original.image_url || original.thumb_url" :alt="original.name" eager />
      <div class="item-form-fields">
      <p v-if="message" class="notice is-error section" role="alert">{{ recognizeFailed ? '识图失败，可继续手动录入。' : '' }} {{ message }}</p>
      <p v-if="linkedPhoto" class="notice body-small">手动保存会使用原照片，并替代本次识图失败记录。</p>
      <div v-if="writeUnknown" class="notice stack">
        <p>暂时无法确认是否已加入衣橱，请先核对结果。</p>
        <AppButton variant="secondary" :busy="busy" @click="readSaveResult">核对入库结果</AppButton>
      </div>
      <div v-if="recognition && recognitionStatus !== 'pending'" class="stack">
        <template v-if="recognitionStatus === 'failed'">
          <StatusPanel v-if="action === 'recognize'" loading title="正在重新识图" />
          <p v-else class="body-small muted">可使用原照片重新识图，也可以手动完善信息。</p>
          <RecognitionQuotaCard v-if="quota" :quota="quota.data.value" :state="quota.state.value" @refresh="quota.run" />
          <AppButton v-if="quota" :busy="action === 'recognize'" :disabled="!quota.canRecognize.value || busy" @click="retryRecognition">重新识图</AppButton>
          <RouterLink v-if="!busy" :to="wardrobeIntakeLocation(route, '/manual', { failedItem: id })" class="button secondary">手动完善信息</RouterLink>
        </template>
        <StatusPanel v-else-if="recognitionStatus === 'recognizing'" title="识图结果尚未确认" message="该衣物仍标记为识别中，可重新读取状态。" retry @retry="load" />
        <RouterLink v-else-if="recognitionStatus === 'confirmed'" :to="confirmedLocation" class="button primary">查看已确认衣物</RouterLink>
        <RouterLink v-if="recognitionStatus === 'recognizing'" :to="wardrobeIntakeLocation(route, '/manual')" class="button secondary">另选照片手动添加</RouterLink>
        <RouterLink :to="itemBack(route)" class="button secondary">{{ route.query.from === 'insights' ? '返回衣橱体检' : '返回衣橱' }}</RouterLink>
      </div>
      <section v-else-if="newItem && stage === 'upload'" class="section">
        <h2 class="section-title">{{ courseEnabled ? '选择录入方式' : '衣物信息' }}</h2>
        <div class="upload-choices" :class="{ 'upload-manual': !courseEnabled }">
          <AppButton variant="secondary" :disabled="!selected || busy" @click="stage = 'fields'; message = ''"><AppIcon name="edit" /><span><strong>手动填写</strong><small>自选分类和属性</small></span></AppButton>
          <AppButton v-if="courseEnabled" :disabled="!selected || busy && action !== 'recognize'" :busy="action === 'recognize'" @click="analyze"><AppIcon name="sparkle" /><span><strong>{{ action === 'recognize' ? '识别中' : 'AI 识图' }}</strong><small>识图流程演示 · 模拟建议</small></span></AppButton>
        </div>
      </section>
      <StatusPanel v-else-if="!session.dictionary" retry title="衣物字典暂不可用" :message="session.detailsError" @retry="loadIdentity" />
      <form v-else class="stack section border-section" novalidate @submit.prevent="save" @input="fieldChanged = true" @change="fieldChanged = true">
        <ItemFields :model-value="fields" :disabled="busy || writeUnknown" :bad-name="badName" :bad-category="badCategory" @change="fieldChanged = true" />
        <AppButton type="submit" class="full" :busy="action === 'save'" :disabled="busy || writeUnknown">{{ recognition ? '确认加入衣橱' : newItem ? '保存到衣橱' : '保存修改' }}</AppButton>
      </form>
      </div>
      </div>
    </template>
    <AppSheet :model-value="ask" title="放弃未保存的修改？" @update:model-value="value => { if (!value) confirmLeave(false) }">
      <div class="actions"><AppButton variant="secondary" @click="confirmLeave(false)">继续编辑</AppButton><AppButton @click="confirmLeave(true)">放弃修改</AppButton></div>
    </AppSheet>
  </section>
</template>

<style scoped>
.upload-manual { grid-template-columns: minmax(0, 1fr); }
.upload-manual .brand-button { min-height: 3.5rem; }
</style>
