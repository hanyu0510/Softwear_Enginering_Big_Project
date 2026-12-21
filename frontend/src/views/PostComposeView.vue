<script setup>
import { audiences, audienceOf } from '../postVisibility'
import { computed, nextTick, onScopeDispose, reactive, ref } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import {
  editPost,
  fetchPost,
  postWriteUncertain,
  publishPost,
  readPostUpload,
  uploadPostImage,
} from '../api/community'
import { fetchSavedOutfit } from '../api/savedOutfits'
import { describeError } from '../api/http'
import { session } from '../api/session'
import { prepareImage } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import { retainPendingPostDraft, takePendingPostDraft } from '../composables/usePendingPostDraft'
import { postLocation } from '../router/community'
import SavedOutfitCollage from '../components/SavedOutfitCollage.vue'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AppImage from '../components/AppImage.vue'
import AppSheet from '../components/AppSheet.vue'
import PostOutfitPicker from '../components/PostOutfitPicker.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const id = route.params.id
const { data: original, busy, error, failure, run } = useRequest((signal) => fetchPost(id, signal))
const owner = computed(() => !!session.user?.id && original.value?.author?.id === session.user.id)
const unavailable = computed(() => failure.value?.status === 404 || (original.value && !owner.value))
const previous = id ? null : takePendingPostDraft()
const draft = reactive(
  previous?.draft || { visibility: id ? '' : 'public', title: '', text: '', post_type: 'outfit', tags: '', outfit_id: '' },
)
const choosingAudience = ref(false)
const audience = computed(() => audienceOf(draft.visibility))
const images = ref(previous?.images || [])
const outfit = ref(previous?.outfit || null)
const outfitError = ref('')
const selectingOutfit = ref(false)
const replacing = ref(null)
const photoInput = ref()
const editChecking = ref(false)
const editChecked = ref(false)
const outcomeSnapshot = ref(null)
const imageError = ref('')
const touched = reactive({ title: false, text: false })
const summary = ref()
const submitted = ref(false)
const checking = ref(false)
const asking = ref(false)
const sending = ref(false)
const publishing = ref(false)
const submitError = ref('')
const uncertain = ref(!!previous)
const showOutcome = ref(false)
const showRetry = ref(false)
const formats = ['image/jpeg', 'image/png', 'image/webp']
const maxImageSize = 10 * 1024 * 1024
const previewLimit = 9
let resolveLeave
let disposed = false
let imageKey = Math.max(0, ...images.value.map((image) => image.id))
let saved = false
let retaining = false
let uploadController
const viewer = session.viewerVersion
const unknownMessage = id
  ? '暂时无法确认编辑结果。原文字、图片和上传编号已保留，请先核对当前帖子。'
  : '暂时无法确认发布结果，请先前往『我的帖子』查看，避免重复发布。你的编辑内容已保留。'
const photoState = {
  existing: '原有图片',
  pending: '新增 · 待上传',
  uploading: '上传中',
  uploaded: '新增 · 已上传',
  failed: '上传失败',
}
let originalImageIds = []
const mediaChanged = computed(
  () =>
    images.value.length !== originalImageIds.length ||
    images.value.some((photo, index) => photo.id !== originalImageIds[index]),
)

const editReady = ref(false)
function cancelEdit() {
  const target = postLocation(id, route.query)
  if (router.options.history.state.back === router.resolve(target).fullPath) router.back()
  else router.replace(target)
}
const dirty = computed(
  () =>
    !saved &&
    (id
      ? editReady.value && owner.value &&
        (draft.visibility !== (audienceOf(original.value.visibility)?.value || '') ||
          draft.title !== original.value.title ||
          draft.text !== original.value.text ||
          draft.post_type !== original.value.post_type ||
          draft.outfit_id !== (original.value.outfit_id || '') ||
          draft.tags !== (original.value.tags || []).join('，') ||
          mediaChanged.value)
      : !!(
          draft.visibility !== 'public' ||
          draft.title ||
          draft.text ||
          draft.tags ||
          draft.outfit_id ||
          draft.post_type !== 'outfit' ||
          images.value.length ||
          checking.value
        )),
)
const tags = computed(() => [
  ...new Set(
    draft.tags
      .split(/[,，、\n]/)
      .map((tag) => tag.trim().replace(/^#+/, '').trim())
      .filter(Boolean),
  ),
])
function textError(value, label, max) {
  const trimmed = value.trim()
  if (!trimmed) return '请填写' + label + '。'
  return Array.from(trimmed).length > max ? label + '不能超过 ' + max + ' 字。' : ''
}
const errors = computed(() => ({
  visibility: audience.value ? '' : '请确认帖子可见范围',
  title: touched.title ? textError(draft.title, '标题', 60) : '',
  text: touched.text ? textError(draft.text, '正文', 2000) : '',
  tags:
    submitted.value &&
    (tags.value.length > 5 || tags.value.some((tag) => !/^[\p{L}\p{N}_·-]{1,20}$/u.test(tag)))
      ? '最多填写 5 个标签，每个 1–20 字。可以使用字母、数字、下划线、间隔号和连字符。'
      : '',
}))
const invalid = computed(() => Object.entries(errors.value).filter(([, message]) => message))

if (id) loadExisting()
else if (!previous && typeof route.query.outfit === 'string') loadOutfit(route.query.outfit, true)
async function loadExisting() {
  const post = await run()
  if (!post || !owner.value) return
  Object.assign(draft, {
    visibility: audienceOf(post.visibility)?.value || '',
    title: post.title,
    text: post.text,
    post_type: post.post_type,
    tags: (post.tags || []).join('，'),
    outfit_id: post.outfit_id || '',
  })
  images.value = (post.images?.length ? post.images : (post.image_urls || []).map((url) => ({ url }))).map(
    (image, index) => ({
      id: ++imageKey,
      name: '原有图片 ' + (index + 1),
      status: 'existing',
      media: image,
      url: image.url || image.thumb_url,
      fileId: image.url.match(/^\/api\/v1\/uploads\/([\w-]{1,64})$/)?.[1] || '',
    }),
  )
  originalImageIds = images.value.map((image) => image.id)
  editReady.value = true
  if (post.outfit_id) loadOutfit(post.outfit_id)
}

async function loadOutfit(outfitId, choose = false) {
  try {
    const result = await fetchSavedOutfit(outfitId)
    if (disposed) return
    if (
      choose &&
      (!result.items?.length ||
        result.items.some((item) => !item.available || item.current?.visibility !== 'public'))
    ) {
      outfitError.value = '这套穿搭含私密或失效单品，请选择由当前公开衣物组成的穿搭。'
    } else if (choose) pickOutfit(result)
    else if (draft.outfit_id === result.id) outfit.value = result
  } catch (problem) {
    if (!disposed && problem.kind !== 'stale') outfitError.value = describeError(problem)
  }
}

function pickOutfit(value) {
  draft.outfit_id = value?.id || ''
  outfit.value = value
  outfitError.value = ''
}

async function selectImages(event) {
  const files = Array.from(event.target.files || [])
  const replacement = replacing.value
  replacing.value = null
  event.target.value = ''
  if (!files.length || checking.value || sending.value) return
  checking.value = true
  const problems = []
  try {
    for (const file of replacement ? files.slice(0, 1) : files) {
      if (disposed) return
      if (!replacement && images.value.length >= previewLimit) {
        problems.push(`编辑预览最多保留 ${previewLimit} 张照片。`)
        break
      }
      if (!formats.includes(file.type) || file.size > maxImageSize) {
        problems.push('请选择 10 MB 以内的 JPEG、PNG 或 WebP 图片。')
        continue
      }
      try {
        const prepared = await prepareImage(file)
        if (disposed) return
        const payload =
          prepared === file
            ? file
            : new File([prepared], file.name.replace(/\.[^.]+$/, '') + '.jpg', { type: prepared.type })
        const next = {
          id: ++imageKey,
          url: URL.createObjectURL(payload),
          name: file.name,
          file: payload,
          fileId: '',
          status: 'pending',
          error: '',
        }
        const index = images.value.findIndex((photo) => photo.id === replacement)
        if (index >= 0) {
          releasePhoto(images.value[index])
          images.value.splice(index, 1, next)
        } else images.value.push(next)
      } catch (problem) {
        problems.push('「' + file.name + '」' + describeError(problem))
      }
    }
    imageError.value = [...new Set(problems)].join(' ')
  } finally {
    checking.value = false
  }
}

function releasePhoto(photo) {
  if (photo.url?.startsWith('blob:')) URL.revokeObjectURL(photo.url)
}
function replacePhoto(photo) {
  replacing.value = photo.id
  photoInput.value?.click()
}
function remove(index) {
  if (sending.value) return
  releasePhoto(images.value[index])
  images.value.splice(index, 1)
}

function move(index, step) {
  if (sending.value) return
  const destination = index + step
  if (destination < 0 || destination >= images.value.length) return
  const [photo] = images.value.splice(index, 1)
  images.value.splice(destination, 0, photo)
}

function leave(answer) {
  const finish = resolveLeave
  resolveLeave = null
  asking.value = false
  finish?.(answer)
}

function confirmReload(event) {
  if (dirty.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}

onBeforeRouteLeave((to) => {
  if (saved || retaining || to.path === '/login') return true
  if (sending.value) return false
  if (!dirty.value) return true
  resolveLeave?.(false)
  asking.value = true
  return new Promise((resolve) => {
    resolveLeave = resolve
  })
})
window.addEventListener('beforeunload', confirmReload)
onScopeDispose(() => {
  disposed = true
  uploadController?.abort()
  if (!retaining) images.value.forEach(releasePhoto)
  window.removeEventListener('beforeunload', confirmReload)
  resolveLeave?.(false)
})

async function upload(photo, signal) {
  photo.status = 'uploading'
  photo.error = ''
  try {
    const result = await uploadPostImage(photo.file, signal)
    if (!result?.fileId) throw new Error('服务没有返回图片编号，请重试。')
    photo.fileId = result.fileId
    photo.media = { url: result.url, thumb_url: result.thumbUrl || result.url, width: 0, height: 0 }
    photo.status = 'uploaded'
    return true
  } catch (problem) {
    photo.status = 'failed'
    if (!disposed && problem.kind !== 'stale') photo.error = describeError(problem)
    return false
  }
}

async function retryUpload(photo) {
  if (sending.value || checking.value || photo.fileId) return
  uploadController = new AbortController()
  sending.value = true
  try {
    await upload(photo, uploadController.signal)
  } finally {
    sending.value = false
  }
}

async function markMissingUploads(signal) {
  await Promise.all(
    images.value
      .filter((photo) => photo.fileId && photo.file)
      .map(async (photo) => {
        try {
          await readPostUpload(photo.fileId, signal)
        } catch (problem) {
          if (problem.status === 404 && !disposed) {
            photo.fileId = ''
            photo.status = 'failed'
            photo.error = '上传已失效，请重新上传。'
          }
        }
      }),
  )
}

function unknown() {
  uncertain.value = true
  showOutcome.value = true
}

async function checkPublished() {
  showOutcome.value = false
  retaining = true
  retainPendingPostDraft({ draft: { ...draft }, images: images.value, outfit: outfit.value })
  try {
    await router.push('/profile/posts')
  } finally {
    if (!disposed && route.path === '/posts/new') {
      takePendingPostDraft()
      retaining = false
    }
  }
}

async function finishDraft() {
  saved = true
  await router.replace('/profile/posts')
}

function save() {
  if (sending.value || checking.value) return
  if (uncertain.value && id && !editChecked.value) checkEdited()
  else if (uncertain.value) showRetry.value = true
  else submit()
}

function imagePayload() {
  if (images.value.every((photo) => photo.fileId))
    return { imageFileIds: images.value.map((photo) => photo.fileId) }
  return { images: images.value.map((photo) => photo.media) }
}

function matchesEdit(post, snapshot) {
  if (!snapshot) return false
  return (
    Object.entries(snapshot.fields).every(
      ([key, value]) => JSON.stringify(post[key] ?? null) === JSON.stringify(value),
    ) &&
    (!snapshot.urls || JSON.stringify(post.image_urls) === JSON.stringify(snapshot.urls))
  )
}

async function checkEdited() {
  if (editChecking.value) return
  showOutcome.value = false
  editChecking.value = true
  submitError.value = ''
  try {
    const post = await fetchPost(id)
    if (disposed) return
    if (matchesEdit(post, outcomeSnapshot.value)) await finishSave(id)
    else {
      editChecked.value = true
      submitError.value = '已读取帖子，暂未核对到本次完整改动。可继续编辑，或明确确认重试。'
    }
  } catch (problem) {
    if (!disposed && problem.kind !== 'stale') submitError.value = describeError(problem)
  } finally {
    editChecking.value = false
  }
}

async function finishSave(postId) {
  saved = true
  notify(id ? '帖子已更新' : '帖子已发布')
  const target = postLocation(postId, id ? route.query : { sort: 'newest' })
  if (id && router.options.history.state.back === router.resolve(target).fullPath) router.back()
  else await router.replace(target)
}

async function submit() {
  if (sending.value || checking.value || (id && !owner.value)) return
  showRetry.value = false
  submitError.value = ''
  submitted.value = true
  Object.assign(touched, { title: true, text: true })
  if (invalid.value.length) {
    await nextTick()
    summary.value?.focus()
    return
  }
  sending.value = true
  uploadController = new AbortController()
  const uploadSignal = uploadController.signal
  let publishSignal
  let writeStarted = false
  let editAccepted = false
  try {
    const content = {
      visibility: draft.visibility,
      title: draft.title.trim(),
      text: draft.text.trim(),
      post_type: draft.post_type,
      tags: tags.value,
      outfit_id: draft.outfit_id || null,
    }
    if (!id || mediaChanged.value) {
      for (const photo of images.value) {
        if (photo.file && !photo.fileId && !(await upload(photo, uploadSignal))) {
          if (!disposed) submitError.value = '有图片尚未上传。请重试或移除该图片后再发布。'
          return
        }
      }
      if (disposed || viewer !== session.viewerVersion) return
    }
    publishSignal = AbortSignal.timeout(20_000)
    publishing.value = true
    const fields = id
      ? Object.fromEntries(
          Object.entries(content).filter(
            ([key, value]) => JSON.stringify(original.value[key] ?? null) !== JSON.stringify(value),
          ),
        )
      : content
    const media = !id || mediaChanged.value ? imagePayload() : {}
    if (id)
      outcomeSnapshot.value = {
        fields: { ...fields, visibility: content.visibility },
        urls: mediaChanged.value ? images.value.map((photo) => photo.media.url) : null,
      }
    writeStarted = true
    const result = id
      ? await editPost(id, { ...fields, visibility: content.visibility, ...media }, publishSignal)
      : await publishPost({ ...fields, ...media }, publishSignal)
    if (disposed) return
    if (!id && !result?.id) {
      unknown()
      return
    }
    if (id) {
      editAccepted = true
      const post = await fetchPost(id)
      if (disposed) return
      if (!matchesEdit(post, outcomeSnapshot.value)) {
        editChecked.value = false
        unknown()
        return
      }
    }
    await finishSave(id || result.id)
  } catch (problem) {
    if (disposed || viewer !== session.viewerVersion) return
    if (editAccepted || (writeStarted && (publishSignal.aborted || postWriteUncertain(problem)))) {
      editChecked.value = false
      unknown()
    } else if (problem.kind !== 'stale') {
      submitError.value = describeError(problem)
      if (publishSignal && problem.code === 40001 && problem.message.includes('图片不存在或不可用')) {
        await markMissingUploads(uploadSignal)
      }
    }
  } finally {
    publishing.value = false
    sending.value = false
  }
}
const preview = ref(),
  position = ref(0),
  dragging = ref(false)
const slide = computed(() => images.value[position.value] || images.value[0])
const ready = computed(
  () =>
    !checking.value &&
    !sending.value &&
    !editChecking.value &&
    !!audience.value &&
    !textError(draft.title, '标题', 60) &&
    !textError(draft.text, '正文', 2000),
)
let start = -1
function reorder(index) {
  if (start >= 0 && start < images.value.length) {
    move(start, index - start)
    position.value = index
  }
  start = -1
}
async function dropFiles(e) {
  dragging.value = false
  if (!e.dataTransfer.files.length) return
  replacing.value = null
  await selectImages({ target: { files: e.dataTransfer.files } })
  position.value = Math.max(0, images.value.length - 1)
}
function erase() {
  remove(position.value)
  position.value = Math.min(position.value, Math.max(0, images.value.length - 1))
}
function step(n) {
  move(position.value, n)
  position.value += n
}
</script>

<template>
  <section class="screen compose-screen">
    <div class="page-lead">
      <h1 class="display">{{ id ? '编辑帖子' : '发布穿搭' }}</h1>
    </div>
    <StatusPanel v-if="busy" loading title="正在读取帖子" />
    <StatusPanel
      v-else-if="unavailable"
      title="帖子不可编辑"
      message="帖子已不可用，或当前账号没有编辑权限。"
    >
      <RouterLink :to="postLocation(id, route.query)" class="button secondary">返回帖子</RouterLink>
    </StatusPanel>
    <StatusPanel v-else-if="error" error retry title="帖子加载失败" :message="error" @retry="loadExisting" />
    <template v-else>
      <section v-if="uncertain && !showOutcome" class="notice compose-status" aria-label="待核对的帖子">
        <div class="stack">
          <p>{{ unknownMessage }}</p>
          <div class="actions">
            <AppButton
              v-if="id"
              variant="secondary"
              :busy="editChecking"
              :disabled="sending"
              @click="checkEdited"
              >核对当前帖子</AppButton
            >
            <template v-else>
              <AppButton variant="secondary" :disabled="sending" @click="checkPublished"
                >查看我的帖子</AppButton
              >
              <AppButton variant="quiet" :disabled="sending" @click="finishDraft"
                >确认已发布，结束编辑</AppButton
              >
            </template>
          </div>
        </div>
      </section>
      <form class="compose-layout" novalidate @submit.prevent="save">
        <section
          v-if="submitted && invalid.length"
          ref="summary"
          tabindex="-1"
          class="notice is-error compose-summary"
          aria-label="请检查帖子内容"
        >
          <div>
            <strong>请补充以下内容</strong>
            <ul>
              <li v-for="[field, message] in invalid" :key="field">
                <button
                  class="text-button"
                  type="button"
                  @click="$el.querySelector('#compose-' + field)?.focus()"
                >
                  {{ message }}
                </button>
              </li>
            </ul>
          </div>
        </section>
        <section
          class="studio-media"
          :class="{ over: dragging }"
          @dragover.prevent="dragging = true"
          @dragleave.self="dragging = false"
          @drop.prevent="dropFiles"
          aria-labelledby="compose-media-title"
        >
          <div class="spread">
            <h2 id="compose-media-title" class="section-title">穿搭照片</h2>
            <p class="meta" aria-live="polite">{{ images.length }} / 9</p>
            <button
              v-if="images.length && images.length < 9"
              type="button"
              class="text-button"
              :disabled="checking || sending"
              @click="$event => { replacing = null; photoInput.click() }"
            >
              ＋ 添加图片
            </button>
          </div>
          <input
            id="compose-images"
            ref="photoInput"
            type="file"
            class="file-input"
            multiple
            accept="image/jpeg,image/png,image/webp"
            :disabled="checking || sending"
            :aria-invalid="!!imageError"
            :aria-describedby="imageError ? 'compose-photo-hint compose-image-error' : 'compose-photo-hint'"
            @cancel="replacing = null"
            @change="selectImages"
          />
          <label v-if="!images.length" for="compose-images" class="studio-drop">
            <svg
              viewBox="0 0 200 154"
              fill="none"
              stroke="currentColor"
              stroke-width="3"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path
                fill="#fbe0f3"
                stroke="none"
                d="M14 85C2 43 40 14 83 25s85-23 100 23-26 89-71 87S26 136 14 85"
              />
              <g transform="rotate(-11 90 80)">
                <rect x="35" y="24" width="103" height="110" rx="12" fill="white" />
                <path d="M45 112V36h82v76z" fill="#f3f2f7" />
                <path d="M80 53a6 6 0 1 1 6 6v8l-29 17h58L86 67" />
              </g>
              <g transform="rotate(8 130 90)">
                <path
                  d="M92 68h14l6-10h25l7 10h14q8 0 8 8v38q0 9-8 9H92q-8 0-8-9V76q0-8 8-8Z"
                  fill="#f1b1de"
                />
                <circle cx="125" cy="93" r="20" fill="white" />
                <path d="M114 93q0-10 11-11m23-4h6" />
              </g>
              <path d="M167 12q1 15 14 16-13 1-14 16-1-15-14-16 13-1 14-16" fill="white" />
            </svg>
            <strong>拖放穿搭照片到这里</strong>
            <span class="button primary">{{ checking ? '正在读取照片' : '选择图片' }}</span>
            <small id="compose-photo-hint">选填，最多 9 张 · JPEG、PNG、WebP · 单张不超过 10 MB</small>
          </label>
          <template v-else>
            <div class="studio-stage">
              <AppImage
                :key="slide.id"
                :preview="slide.file ? slide.url : undefined"
                :path="slide.url"
                :alt="slide.name"
              />
              <span>{{ position + 1 }} / {{ images.length }}</span>
              <div>
                <button type="button" :disabled="sending || checking" @click="replacePhoto(slide)">
                  替换
                </button>
                <button type="button" :disabled="sending || checking" @click="erase">删除</button>
              </div>
            </div>
            <TransitionGroup tag="ol" name="reorder" class="studio-strip" aria-label="图片预览顺序">
              <li
                v-for="(photo, index) in images"
                :key="photo.id"
                draggable="true"
                @dragstart="$event => { start = index; $event.dataTransfer.setData('text/plain', String(index)) }"
                @dragend="$event => { start = -1; dragging = false }"
                @dragover.prevent.stop
                @drop.stop.prevent="$event => { reorder(index); dragging = false }"
              >
                <button
                  type="button"
                  :aria-label="'第 ' + (index + 1) + ' 张图片'"
                  :aria-pressed="index === position"
                  @click="position = index"
                >
                  <AppImage :preview="photo.file ? photo.url : undefined" :path="photo.url" /><small
                    v-if="!index"
                    >封面</small
                  ><strong v-if="photo.status === 'failed'">失败</strong>
                </button>
              </li></TransitionGroup
            >
            <div class="spread">
              <small role="status">{{ photoState[slide.status] }}</small>
              <div class="actions">
                <button
                  class="text-button"
                  type="button"
                  :disabled="!position || sending"
                  @click="step(-position)"
                >
                  设为封面
                </button>
                <button
                  class="icon-button"
                  type="button"
                  aria-label="前移"
                  :disabled="!position || sending"
                  @click="step(-1)"
                >
                  <AppIcon name="back" />
                </button>
                <button
                  class="icon-button"
                  type="button"
                  aria-label="后移"
                  :disabled="position === images.length - 1 || sending"
                  @click="step(1)"
                >
                  <AppIcon name="next" />
                </button>
              </div>
            </div>
            <template v-for="(photo, index) in images" :key="photo.id"
              ><p v-if="photo.error" class="form-error" role="alert">
                第 {{ index + 1 }} 张 · {{ photo.error }}
                <button
                  type="button"
                  class="text-button"
                  :disabled="sending || checking"
                  @click="retryUpload(photo)"
                >
                  重试上传
                </button>
              </p></template
            >
          </template>
          <p v-if="imageError" id="compose-image-error" class="form-error" role="alert">{{ imageError }}</p>
        </section>
        <section class="compose-fields stack" aria-label="帖子内容">
          <div class="spread">
            <h2 class="section-title">帖子内容</h2>
            <div class="studio-type">
              <label class="visually-hidden" for="compose-type">帖子类型</label
              ><select id="compose-type" v-model="draft.post_type" class="control" :disabled="sending">
                <option value="outfit">穿搭推荐</option>
                <option value="help">个人求助</option>
              </select>
            </div>
          </div>
          <div class="field">
            <label for="compose-title"
              >标题<small>{{ Array.from(draft.title).length }} / 60</small></label
            ><input
              id="compose-title"
              v-model="draft.title"
              class="control"
              required
              placeholder="给这套穿搭起个名字"
              :disabled="sending"
              :aria-invalid="!!errors.title"
              :aria-describedby="errors.title ? 'compose-title-error' : undefined"
              @blur="touched.title = true"
            />
            <p v-if="errors.title" id="compose-title-error" class="form-error">{{ errors.title }}</p>
          </div>
          <div class="field">
            <label for="compose-text"
              >正文<small>{{ Array.from(draft.text).length }} / 2000</small></label
            ><textarea
              id="compose-text"
              v-model="draft.text"
              class="control"
              rows="5"
              required
              placeholder="记录这套搭配的细节"
              :disabled="sending"
              :aria-invalid="!!errors.text"
              :aria-describedby="errors.text ? 'compose-text-error' : undefined"
              @blur="touched.text = true"
            />
            <p v-if="errors.text" id="compose-text-error" class="form-error">{{ errors.text }}</p>
          </div>

          <div class="field">
            <label for="compose-tags">穿搭标签 <small class="muted">选填</small></label
            ><input
              id="compose-tags"
              @keydown.enter.prevent="draft.tags += draft.tags.trim().endsWith('，') ? '' : '，'"
              v-model="draft.tags"
              class="control"
              placeholder="通勤，叠穿"
              :disabled="sending"
              :aria-invalid="!!errors.tags"
              :aria-describedby="errors.tags ? 'compose-tag-hint compose-tags-error' : 'compose-tag-hint'"
            />
            <p id="compose-tag-hint" class="meta">用逗号分隔，最多 5 个。</p>
            <p v-if="errors.tags" id="compose-tags-error" class="form-error">{{ errors.tags }}</p>
            <div v-if="tags.length" class="choice-wrap">
              <button
                v-for="tag in tags"
                :key="tag"
                class="tag compose-tag"
                type="button"
                :disabled="sending"
                @click="draft.tags = tags.filter((t) => t !== tag).join('，')"
              >
                #{{ tag }} ×
              </button>
            </div>
          </div>
          <button id="compose-visibility" class="scope-picker" type="button" :disabled="sending"
            @click="choosingAudience = true">
            <AppIcon :name="audience?.icon || 'lock'" />可见范围
            <span>{{ audience?.name || '请确认' }}</span><AppIcon name="next" />
          </button>
          <section class="stack compose-associations" aria-label="帖子关联">
            <div class="spread">
              <h2 class="section-title">关联穿搭</h2>
              <span class="meta">选填</span>
            </div>
            <div v-if="outfit?.items?.length" class="studio-look">
              <SavedOutfitCollage :items="outfit.items" cover />
            </div>
            <p v-if="draft.outfit_id" class="body-small wrap">{{ outfit?.name || '已关联穿搭' }}</p>
            <div class="actions">
              <AppButton variant="secondary" :disabled="sending" @click="selectingOutfit = true">{{
                draft.outfit_id ? '更换关联穿搭' : '选择已保存穿搭'
              }}</AppButton>
              <AppButton v-if="draft.outfit_id" variant="quiet" :disabled="sending" @click="pickOutfit(null)"
                >移除关联</AppButton
              >
            </div>
            <p v-if="outfitError" class="notice is-error wrap" role="alert">{{ outfitError }}</p>
          </section>
          <p v-if="submitError" class="notice is-error wrap" role="alert">{{ submitError }}</p>
          <div class="studio-actions" :class="{ editing: id }">
            <AppButton v-if="id" variant="secondary" :disabled="sending || editChecking" @click="cancelEdit">取消编辑</AppButton>
            <AppButton variant="secondary" :disabled="!ready" @click="preview.showModal()"
              ><AppIcon name="eye" />预览</AppButton
            >
            <AppButton type="submit" :busy="sending || editChecking" :disabled="!ready">
              {{
                id
                  ? uncertain && !editChecked
                    ? '核对编辑结果'
                    : '保存修改'
                  : publishing
                    ? '正在发布'
                    : sending
                      ? '正在处理图片'
                      : uncertain
                        ? '重新发布'
                        : '发布帖子'
              }}
            </AppButton>
          </div>
        </section>
      </form>
    </template>
    <AppSheet
      :model-value="asking"
      title="放弃本次编辑？"
      @update:model-value="
        (open) => {
          if (!open) leave(false)
        }
      "
    >
      <p class="body-small muted">离开后会清除这次编辑的文字和图片。</p>
      <div class="actions">
        <AppButton variant="secondary" @click="leave(false)">继续编辑</AppButton
        ><AppButton @click="leave(true)">{{ id ? '放弃修改' : '放弃并离开' }}</AppButton>
      </div>
    </AppSheet>
    <AppSheet v-model="showOutcome" :title="id ? '编辑结果未知' : '发布结果未知'">
      <div class="stack">
        <p class="body-small">{{ unknownMessage }}</p>
        <div class="actions">
          <AppButton v-if="id" @click="checkEdited">核对当前帖子</AppButton>
          <AppButton v-else @click="checkPublished">查看我的帖子</AppButton>
          <AppButton variant="secondary" @click="showOutcome = false">返回编辑</AppButton>
        </div>
      </div>
    </AppSheet>
    <AppSheet v-model="showRetry" :title="id ? '确认重新保存？' : '确认重新发布？'">
      <div class="stack">
        <p class="body-small">
          {{
            id
              ? '本次会重新保存当前表单内容和图片顺序。'
              : '上一条请求可能已经发布成功。重新提交可能生成重复帖子，请先核对「我的帖子」。'
          }}
        </p>
        <div class="actions">
          <AppButton variant="secondary" autofocus @click="showRetry = false">返回编辑</AppButton>
          <AppButton @click="submit">{{ id ? '我已核对，重新保存' : '我已核对，重新发布' }}</AppButton>
        </div>
      </div>
    </AppSheet>
    <AppSheet v-model="choosingAudience" title="可见范围">
      <button v-for="option in audiences" :key="option.value" type="button" class="scope-picker"
        :aria-pressed="draft.visibility === option.value"
        @click="draft.visibility = option.value; choosingAudience = false">
        <AppIcon :name="option.icon" />
        <strong>{{ option.name }}<small>{{ option.hint }}</small></strong>
        <span v-if="draft.visibility === option.value">✓</span>
      </button>
    </AppSheet>
    <dialog ref="preview" aria-label="发布预览" class="studio-preview" @click.self="preview.close()">
      <article class="story-card" :class="{ words: !slide }">
        <div v-if="slide" class="gallery">
          <AppImage
            class="gallery-frame"
            :key="slide.id"
            :preview="slide.file ? slide.url : undefined"
            :path="slide.url"
          />
          <div v-if="images.length > 1" class="gallery-controls">
            <button
              class="icon-button"
              aria-label="上一张"
              @click="position = (position + images.length - 1) % images.length"
            >
              <AppIcon name="back" /></button
            ><button
              class="icon-button"
              aria-label="下一张"
              @click="position = (position + 1) % images.length"
            >
              <AppIcon name="next" />
            </button>
          </div>
        </div>
        <div class="story-side">
          <div class="story-author byline">
            <AppImage
              v-if="session.user?.avatar_url"
              class="avatar medium"
              :path="session.user.avatar_url"
            />{{ session.user?.nickname }}
          </div>
          <div class="story-scroll">
            <small class="meta">{{ audience?.name }}</small>
            <h1 class="display">{{ draft.title }}</h1>
            <p class="post-body">{{ draft.text }}</p>
            <div class="actions">
              <span class="tag" v-for="tag in tags" :key="tag">#{{ tag }}</span>
            </div>
            <div v-if="outfit" class="studio-look">
              <SavedOutfitCollage v-if="outfit.items" :items="outfit.items" cover />{{ outfit.name }}
            </div>
          </div>
          <div class="story-dock"><AppButton @click="preview.close()">返回编辑</AppButton></div>
        </div>
      </article>
    </dialog>
    <PostOutfitPicker v-model="selectingOutfit" @pick="pickOutfit" />
  </section>
</template>

<style scoped>
.scope-picker {
  display:flex; align-items:center; gap:9px; width:100%; min-height:48px; text-align:left;
  border:0; background:transparent; padding:10px 4px; font-size:14px; cursor:pointer; color:inherit
}
.scope-picker span { margin-left:auto; color:var(--muted) }
.scope-picker small { display:block; margin-top:5px; font-weight:400; color:var(--muted) }
.scope-picker[aria-pressed=true],.scope-picker[aria-pressed=true] span { color:#ad285f }

.yida .studio-actions.editing { grid-template-columns: repeat(3,minmax(0,1fr)); gap:6px }
.studio-actions.editing :deep(button) { padding-inline:4px; min-width:0; white-space:normal }
</style>
