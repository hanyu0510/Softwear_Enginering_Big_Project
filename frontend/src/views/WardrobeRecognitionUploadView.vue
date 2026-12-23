<script setup>
import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { describeError } from '../api/http'
import { session } from '../api/session'
import { demoWardrobe, ready } from '../api/wardrobeWarmup'
import { prepareImage, uploadItemImage } from '../api/wardrobe'
import { findRecognizedItem, recognitionResponseUnknown, recognizeGarment } from '../api/wardrobeRecognition'
import { recognitionDraft, rememberRecognitionDraft } from '../composables/recognitionDraft'
import { useRecognitionQuota } from '../composables/useRecognitionQuota'
import { useRequest } from '../composables/useRequest'
import { itemBack, itemQuery, recognitionItemLocation, wardrobeIntakeLocation } from '../router/wardrobe'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AppImage from '../components/AppImage.vue'
import RecognitionQuotaCard from '../components/RecognitionQuotaCard.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const viewer = session.user?.id
const batch = !!route.meta.recognitionBatch
const mode = batch ? 'batch' : 'single'
const samplePath = '/api/v1/wardrobe/examples/' + mode
const sampleName = batch ? '灰色卫衣和长裤' : '米白针织衫'
const quota = useRecognitionQuota()
const entry = shallowRef(recognitionDraft(mode))
const canSubmit = computed(() => quota.canRecognize.value ||
  (entry.value?.example && ready[mode] === 'ready' && quota.state.value === 'exhausted'))
// One group photo per B5 request. Keep each job independent, including unknown results.
const queue = ref(batch ? recognitionDraft('photo-queue')?.jobs || [] : [])
const queueIndex = ref(
  queue.value.findIndex(
    (job) =>
      (job.upload?.fileId && job.upload.fileId === entry.value?.upload?.fileId) ||
      (job.file && job.file === entry.value?.file),
  ),
)
const processing = ref(false)
function persistQueue() {
  if (active && batch) rememberRecognitionDraft('photo-queue', { jobs: queue.value }, viewer)
}
function focusJob(index) {
  if (phase.value || processing.value) return
  queueIndex.value = index
  update(queue.value[index])
}
async function processQueue() {
  if (processing.value || busy.value) return
  processing.value = true
  try {
    for (let i = 0; i < queue.value.length; i++) {
      if (!active || !quota.canRecognize.value || viewer !== session.user?.id) break
      if (queue.value[i].status !== 'preview') continue
      queueIndex.value = i
      update(queue.value[i])
      await start()
      if (!active || locked.value) break
      await quota.run()
    }
  } finally {
    processing.value = false
  }
}
const preview = ref('')
const phase = ref('')
const invalidImage = ref('')
const lookup = useRequest((signal, fileId) => findRecognizedItem(fileId, signal))
const busy = computed(() => !!phase.value || lookup.busy.value)
const locked = computed(() => ['unknown', 'recognizing'].includes(entry.value?.status))
const hasPhoto = computed(() => !!(entry.value?.upload || preview.value))
const resultLocation = computed(() => {
  if (!entry.value?.resultId) return null
  if (batch)
    return {
      path: '/wardrobe/recognition/batch/' + encodeURIComponent(entry.value.resultId),
      query: itemQuery(route.query),
    }
  return recognitionItemLocation(route, entry.value.resultId)
})
const manualLocation = computed(() =>
  wardrobeIntakeLocation(
    route,
    '/manual',
    !batch && entry.value?.status === 'failed-item'
      ? { failedItem: entry.value.resultId }
      : entry.value && !locked.value && !resultLocation.value
        ? { photoDraft: mode }
        : {},
  ),
)
const phaseTitle = { preparing: '正在处理照片', uploading: '正在上传照片', recognizing: '正在识图' }
const singleStatus = {
  failed: 'failed-item',
  recognizing: 'recognizing',
  pending: 'ready',
  confirmed: 'ready',
}
let active = true

watch(
  () => entry.value?.file,
  (file, _previous, onCleanup) => {
    preview.value = file ? URL.createObjectURL(file) : ''
    const url = preview.value
    if (url) onCleanup(() => URL.revokeObjectURL(url))
  },
  { immediate: true },
)
onScopeDispose(() => {
  active = false
})
onBeforeRouteLeave(() => (!phase.value && !processing.value) || !session.token || session.expired)

function update(next) {
  if (!active || viewer !== session.user?.id) return
  entry.value = next
  if (batch && queueIndex.value >= 0 && next) {
    queue.value[queueIndex.value] = next
    persistQueue()
  }
  rememberRecognitionDraft(mode, next, viewer)
}

function clear() {
  queueIndex.value = -1
  queue.value = []
  persistQueue()
  lookup.cancel()
  update(null)
  invalidImage.value = ''
}

async function chooseExample() {
  if (busy.value || locked.value || ready[mode] === 'pending') return
  phase.value = 'preparing'
  try {
    const response = await fetch(samplePath)
    if (!response.ok) throw Error()
    const file = new File([await response.blob()], sampleName + '.jpg', { type: 'image/jpeg' })
    if (!active) return
    clear()
    const job = { file, filename: file.name, status: 'preview', example: true }
    if (batch) queueIndex.value = 0
    update(job)
  } catch {
    invalidImage.value = '示例图片暂时无法加载，请选择本地图片。'
  } finally {
    phase.value = ''
  }
}

async function choose(event) {
  const files = Array.from(event.target.files || [])
  const file = files[0]
  event.target.value = ''
  if (!file || busy.value) return
  invalidImage.value = ''
  phase.value = 'preparing'
  try {
    if (batch) {
      const jobs = []
      for (const input of files) {
        try {
          jobs.push({ file: await prepareImage(input), status: 'preview', filename: input.name })
        } catch (e) {
          invalidImage.value += [input.name, describeError(e)].join(' · ') + ' '
        }
        if (!active) return
      }
      if (!jobs.length) return
      queue.value = jobs
      queueIndex.value = 0
      update(jobs[0])
    } else update({ file: await prepareImage(file), status: 'preview' })
  } catch (error) {
    invalidImage.value = describeError(error)
  } finally {
    phase.value = ''
  }
}

async function checkSingle() {
  if (batch || lookup.busy.value || !entry.value?.upload?.fileId) return
  const item = await lookup.run(entry.value.upload.fileId)
  if (!active || !item) return
  update({ ...entry.value, resultId: item.id, status: singleStatus[item.verify_status] || 'unknown' })
}

async function start() {
  if (busy.value || !entry.value || locked.value || resultLocation.value || !canSubmit.value) return
  invalidImage.value = ''
  let writingRecognition = false
  phase.value = entry.value.upload ? 'recognizing' : 'uploading'
  try {
    if (!entry.value.upload) update({ ...entry.value, upload: await uploadItemImage(entry.value.file) })
    if (!active || viewer !== session.user?.id) return
    phase.value = 'recognizing'
    update({ ...entry.value, status: 'unknown', message: '' })
    writingRecognition = true
    const result = await recognizeGarment(entry.value.upload.fileId, batch)
    if (!active) return
    if (result?.id) {
      update({
        ...entry.value,
        resultId: result.id,
        status: batch ? 'ready' : singleStatus[result.verify_status] || 'unknown',
      })
    } else if (!batch) await checkSingle()
  } catch (error) {
    if (!active || error.kind === 'stale') return
    const uncertain = recognitionResponseUnknown(error)
    const status =
      writingRecognition && (uncertain || (!batch && error.status !== 400 && error.status !== 404))
        ? 'unknown'
        : 'failed'
    update({
      ...entry.value,
      status,
      message: describeError(error),
      failedPhase: writingRecognition ? 'recognition' : 'upload',
    })
    if (writingRecognition && !batch && status === 'unknown') await checkSingle()
  } finally {
    phase.value = ''
    if (active && writingRecognition && !processing.value) quota.run()
  }
  if (active && !processing.value && entry.value?.status === 'ready' && resultLocation.value)
    await router.push(resultLocation.value)
}
</script>

<template>
  <section class="screen">
    <header class="page-lead">
      <h1 class="display">{{ batch ? '批量识图' : '智能识图' }}</h1>
      <p class="body-small muted">
        {{
          batch
            ? '每张合照独立识别，多选时逐张处理，每张占用一次识图额度。'
            : '选一张单件衣物照片，识别后可核对和编辑属性。'
        }}
      </p>
    </header>
    <section v-if="batch && queue.length" class="queue-list account-block">
      <div class="spread">
        <strong
          >照片任务 · {{ queue.filter((job) => job.status === 'ready').length }} /
          {{ queue.length }} 已完成</strong
        >
        <AppButton
          :busy="processing"
          :disabled="busy || !quota.canRecognize.value || !queue.some((job) => job.status === 'preview')"
          @click="processQueue"
          >识别全部待处理照片</AppButton
        >
      </div>
      <div
        v-for="(job, index) in queue"
        :key="index"
        class="spread"
        :class="{ 'selected-job': index === queueIndex }"
      >
        <button class="text-button wrap" :disabled="processing || busy" @click="focusJob(index)">
          {{ index + 1 }} · {{ job.filename }}
        </button>
        <RouterLink
          v-if="job.resultId"
          class="button secondary"
          :to="'/wardrobe/recognition/batch/' + encodeURIComponent(job.resultId)"
          >核对候选</RouterLink
        >
        <small v-else>{{
          job.message ||
          { preview: '待处理', unknown: '结果待核实', failed: '失败，选择照片重试' }[job.status] ||
          '处理中'
        }}</small>
      </div>
      <small
        >未上传的照片刷新后需重新选择。已有批次可在本标签页核对。结果未知时先核对，系统不会自动重试。</small
      >
    </section>
    <div class="recognition-upload" :inert="processing">
      <section
        class="recognition-photo stack"
        :class="{ scanning: phase === 'recognizing' }"
        aria-label="衣物照片"
      >
        <AppImage
          v-if="hasPhoto"
          class="recognition-preview"
          :preview="preview"
          :path="entry?.upload?.url"
          alt="本次衣物照片"
          eager
        />
        <div :class="{ 'recognition-photo-actions': hasPhoto }">
          <input
            id="recognition-photo"
            :multiple="batch"
            type="file"
            class="file-input"
            accept="image/jpeg,image/png,image/webp"
            :disabled="busy"
            @change="choose"
          />
          <label
            for="recognition-photo"
            :class="hasPhoto ? 'button secondary' : 'upload-drop'"
            :aria-disabled="busy"
          >
            <span v-if="hasPhoto">重新选择图片</span>
            <span v-else
              ><AppIcon name="image" /><strong>选择衣物图片</strong><br /><small class="meta"
                >JPEG / PNG / WebP · 大图自动压缩</small
              ></span
            >
          </label>
          <AppButton v-if="hasPhoto && !locked" variant="secondary" :disabled="busy" @click="clear"
            >取消选择</AppButton
          >
        </div>
        <p v-if="locked" class="meta">如选择另一张照片，原请求可能仍在服务端处理。</p>
        <p v-if="invalidImage" class="notice is-error wrap" role="alert">{{ invalidImage }}</p>
        <button v-if="demoWardrobe && !hasPhoto" type="button" class="sample-photo"
          :disabled="busy || ready[mode] === 'pending'" @click="chooseExample">
          <img :src="samplePath" alt="" />
          <span><strong>试试示例图片</strong><small>{{ sampleName }}</small></span>
          <span class="sample-select">{{ ready[mode] === 'pending' ? '准备中…' : '选择' }}</span>
        </button>
        <p v-if="demoWardrobe && !hasPhoto && ready[mode] === 'ready'" class="meta">示例图已用 Qwen 识别，选择后可直接核对结果。</p>
      </section>

      <div class="stack">
        <RecognitionQuotaCard :quota="quota.data.value" :state="quota.state.value" @refresh="quota.run" />
        <StatusPanel
          v-if="phase"
          loading
          :title="phaseTitle[phase]"
          :message="phase === 'recognizing' ? '识图需要一点时间，请在这里等待。' : undefined"
        />
        <StatusPanel
          v-else-if="entry?.status === 'failed-item'"
          error
          title="识图未完成"
          :message="entry.message"
        >
          <RouterLink v-if="resultLocation" :to="resultLocation" class="button secondary"
            >核对衣物及重新识图</RouterLink
          >
        </StatusPanel>
        <StatusPanel
          v-else-if="locked"
          :title="entry.status === 'recognizing' ? '衣物仍在识别' : '暂时无法确认识图结果'"
          :message="
            batch
              ? '当前没有可用的批次编号，无法查询该请求。可回衣橱核对，或换一张照片开始。'
              : '可以按已上传的照片核对衣物，原请求不会自动重复发送。'
          "
        >
          <AppButton v-if="!batch" variant="secondary" :busy="lookup.busy.value" @click="checkSingle"
            >核对识图记录</AppButton
          >
          <RouterLink v-if="resultLocation" :to="resultLocation" class="button secondary"
            >查看衣物状态</RouterLink
          >
          <RouterLink :to="itemBack(route)" class="button secondary">返回衣橱核对</RouterLink>
          <p v-if="lookup.error.value" class="body-small wrap">{{ lookup.error.value }}</p>
          <p v-else-if="lookup.data.value === null && !lookup.busy.value && entry.message" class="meta wrap">
            {{ entry.message }}
          </p>
        </StatusPanel>
        <StatusPanel
          v-else-if="entry?.status === 'failed'"
          error
          :title="entry.failedPhase === 'recognition' ? '识图未完成' : '照片上传未完成'"
          :message="entry.message"
        />
        <RouterLink
          v-if="entry?.status === 'ready' && resultLocation"
          :to="resultLocation"
          class="button primary"
        >
          {{ batch ? '查看已有批次' : '查看识图结果' }}
        </RouterLink>
        <AppButton
          v-else-if="!locked && !resultLocation"
          :disabled="!hasPhoto || busy || !canSubmit"
          :busy="busy"
          @click="start"
        >
          {{ entry?.status === 'failed' ? '重新识图' : entry?.upload ? '开始识图' : '上传并识图' }}
        </AppButton>
        <div class="recognition-alternatives">
          <RouterLink
            :to="manualLocation"
            class="button secondary"
            :aria-disabled="busy || undefined"
            @click="(event) => busy && event.preventDefault()"
            >手动添加</RouterLink
          >
          <RouterLink :to="wardrobeIntakeLocation(route)" class="button secondary">返回添加方式</RouterLink>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.recognition-upload {
  display: grid;
  gap: 16px;
  align-items: start;
}
.recognition-photo {
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  background: var(--paper);
}
.recognition-photo .upload-drop {
  min-height: clamp(120px, 24vw, 165px);
}
.recognition-photo-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.recognition-photo-actions .button {
  flex: 1 1 110px;
}
.recognition-preview {
  height: clamp(220px, 42vw, 470px);
}
.recognition-preview :deep(img) {
  object-fit: contain;
}
.sample-photo {
  display: flex;
  gap: 14px;
  align-items: center;
  border: 1px solid var(--line);
  border-radius: 16px;
  padding: 10px 14px;
  text-align: left;
  background: var(--paper);
  color: inherit;
}
.sample-photo img { width: 66px; height: 66px; object-fit: cover; border-radius: 12px; }
.sample-photo small { display: block; margin-top: 4px; color: var(--muted); }
.sample-select { margin-left: auto; background: var(--oat); padding: 8px 14px; border-radius: 24px; }
.sample-photo:hover:not(:disabled) { border-color: var(--brand); }
.recognition-alternatives {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
@media (min-width: 760px) {
  .recognition-upload {
    grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr);
  }
}
</style>
