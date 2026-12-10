<script setup>
import { computed, nextTick, onScopeDispose, reactive, ref } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { editPost, fetchPost, postWriteUncertain, publishPost, readPostUpload, uploadPostImage } from '../api/community'
import { fetchSavedOutfit } from '../api/savedOutfits'
import { describeError } from '../api/http'
import { session } from '../api/session'
import { prepareImage } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import { retainPendingPostDraft, takePendingPostDraft } from '../composables/usePendingPostDraft'
import { postLocation } from '../router/community'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AppImage from '../components/AppImage.vue'
import AppSheet from '../components/AppSheet.vue'
import PostOutfitPicker from '../components/PostOutfitPicker.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const id = route.params.id
const { data: original, busy, error, failure, run } = useRequest(signal => fetchPost(id, signal))
const owner = computed(() => !!session.user?.id && original.value?.author?.id === session.user.id)
const unavailable = computed(() => failure.value?.status === 404 || original.value && !owner.value)
const previous = id ? null : takePendingPostDraft()
const draft = reactive(previous?.draft || { title: '', text: '', post_type: 'outfit', tags: '', outfit_id: '' })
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
let imageKey = Math.max(0, ...images.value.map(image => image.id))
let saved = false
let retaining = false
let uploadController
const viewer = session.viewerVersion
const unknownMessage = id ? '暂时无法确认编辑结果。原文字、图片和上传编号已保留，请先核对当前帖子。'
  : '暂时无法确认发布结果，请先前往『我的帖子』查看，避免重复发布。你的编辑内容已保留。'
const photoState = { existing: '原有图片', pending: '新增 · 待上传', uploading: '上传中', uploaded: '新增 · 已上传', failed: '上传失败' }
let originalImageIds = []
const mediaChanged = computed(() => images.value.length !== originalImageIds.length ||
  images.value.some((photo, index) => photo.id !== originalImageIds[index]))

const dirty = computed(() => !saved && (id
  ? owner.value && (draft.title !== original.value.title || draft.text !== original.value.text ||
    draft.post_type !== original.value.post_type || draft.outfit_id !== (original.value.outfit_id || '') ||
    draft.tags !== (original.value.tags || []).join('，') || mediaChanged.value)
  : !!(draft.title || draft.text || draft.tags || draft.outfit_id || draft.post_type !== 'outfit' || images.value.length || checking.value)))
const tags = computed(() => [...new Set(draft.tags.split(/[,，、\n]/).map(tag => tag.trim().replace(/^#+/, '').trim()).filter(Boolean))])
function textError(value, label, max) {
  const trimmed = value.trim()
  if (!trimmed) return '请填写' + label + '。'
  return Array.from(trimmed).length > max ? label + '不能超过 ' + max + ' 字。' : ''
}
const errors = computed(() => ({
  title: touched.title ? textError(draft.title, '标题', 60) : '',
  text: touched.text ? textError(draft.text, '正文', 2000) : '',
  tags: submitted.value && (tags.value.length > 5 || tags.value.some(tag => !/^[\p{L}\p{N}_·-]{1,20}$/u.test(tag)))
    ? '最多填写 5 个标签，每个 1–20 字。可以使用字母、数字、下划线、间隔号和连字符。' : '',
}))
const invalid = computed(() => Object.entries(errors.value).filter(([,message]) => message))

if (id) loadExisting()
else if (!previous && typeof route.query.outfit === 'string') loadOutfit(route.query.outfit, true)
async function loadExisting() {
  const post = await run()
  if (!post || !owner.value) return
  Object.assign(draft, { title: post.title, text: post.text, post_type: post.post_type,
    tags: (post.tags || []).join('，'), outfit_id: post.outfit_id || '' })
  images.value = (post.images?.length ? post.images : (post.image_urls || []).map(url => ({ url }))).map((image, index) => ({
    id: ++imageKey, name: '原有图片 ' + (index + 1), status: 'existing', media: image, url: image.thumb_url || image.url,
    fileId: image.url.match(/^\/api\/v1\/uploads\/([\w-]{1,64})$/)?.[1] || '',
  }))
  originalImageIds = images.value.map(image => image.id)
  if (post.outfit_id) loadOutfit(post.outfit_id)
}

async function loadOutfit(outfitId, choose = false) {
  try {
    const result = await fetchSavedOutfit(outfitId)
    if (disposed) return
    if (choose && (!result.items?.length || result.items.some(item => !item.available || item.current?.visibility !== 'public'))) {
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
      if (!replacement && images.value.length >= previewLimit) { problems.push(`编辑预览最多保留 ${previewLimit} 张照片。`); break }
      if (!formats.includes(file.type) || file.size > maxImageSize) { problems.push('请选择 10 MB 以内的 JPEG、PNG 或 WebP 图片。'); continue }
      try {
        const prepared = await prepareImage(file)
        if (disposed) return
        const payload = prepared === file ? file : new File([prepared],
          file.name.replace(/\.[^.]+$/, '') + '.jpg', { type: prepared.type })
        const next = {
          id: ++imageKey, url: URL.createObjectURL(payload), name: file.name,
          file: payload, fileId: '', status: 'pending', error: '',
        }
        const index = images.value.findIndex(photo => photo.id === replacement)
        if (index >= 0) {
          releasePhoto(images.value[index])
          images.value.splice(index, 1, next)
        } else images.value.push(next)
      } catch (problem) {
        problems.push('「' + file.name + '」' + describeError(problem))
      }
    }
    imageError.value = [...new Set(problems)].join(' ')
  } finally { checking.value = false }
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
  if (dirty.value) { event.preventDefault(); event.returnValue = '' }
}

onBeforeRouteLeave(to => {
  if (saved || retaining || to.path === '/login') return true
  if (sending.value) return false
  if (!dirty.value) return true
  resolveLeave?.(false)
  asking.value = true
  return new Promise(resolve => { resolveLeave = resolve })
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
  try { await upload(photo, uploadController.signal) }
  finally { sending.value = false }
}

async function markMissingUploads(signal) {
  await Promise.all(images.value.filter(photo => photo.fileId && photo.file).map(async photo => {
    try { await readPostUpload(photo.fileId, signal) }
    catch (problem) {
      if (problem.status === 404 && !disposed) {
        photo.fileId = ''
        photo.status = 'failed'
        photo.error = '上传已失效，请重新上传。'
      }
    }
  }))
}

function unknown() {
  uncertain.value = true
  showOutcome.value = true
}

async function checkPublished() {
  showOutcome.value = false
  retaining = true
  retainPendingPostDraft({ draft: { ...draft }, images: images.value, outfit: outfit.value })
  try { await router.push('/profile/posts') }
  finally {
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
  if (images.value.every(photo => photo.fileId)) return { imageFileIds: images.value.map(photo => photo.fileId) }
  return { images: images.value.map(photo => photo.media) }
}

function matchesEdit(post, snapshot) {
  if (!snapshot) return false
  return Object.entries(snapshot.fields).every(([key, value]) => JSON.stringify(post[key] ?? null) === JSON.stringify(value)) &&
    (!snapshot.urls || JSON.stringify(post.image_urls) === JSON.stringify(snapshot.urls))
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
  } finally { editChecking.value = false }
}

async function finishSave(postId) {
  saved = true
  notify(id ? '帖子已更新' : '帖子已发布')
  const target = postLocation(postId, id ? route.query : { sort: 'newest' })
  if (id && router.options.history.state.back === router.resolve(target).fullPath) router.back()
  else await router.replace(target)
}

async function submit() {
  if (sending.value || checking.value || id && !owner.value) return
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
    const content = { title: draft.title.trim(), text: draft.text.trim(), post_type: draft.post_type,
      tags: tags.value, outfit_id: draft.outfit_id || null }
    if (!id || mediaChanged.value) {
      for (const photo of images.value) {
        if (photo.file && !photo.fileId && !await upload(photo, uploadSignal)) {
          if (!disposed) submitError.value = '有图片尚未上传。请重试或移除该图片后再发布。'
          return
        }
      }
      if (disposed || viewer !== session.viewerVersion) return
    }
    publishSignal = AbortSignal.timeout(20_000)
    publishing.value = true
    const fields = id ? Object.fromEntries(Object.entries(content).filter(([key, value]) =>
      JSON.stringify(original.value[key] ?? null) !== JSON.stringify(value))) : content
    const media = !id || mediaChanged.value ? imagePayload() : {}
    if (id) outcomeSnapshot.value = { fields, urls: mediaChanged.value ? images.value.map(photo => photo.media.url) : null }
    writeStarted = true
    const result = id
      ? await editPost(id, { ...fields, ...media }, publishSignal)
      : await publishPost({ ...fields, ...media }, publishSignal)
    if (disposed) return
    if (!id && !result?.id) { unknown(); return }
    if (id) {
      editAccepted = true
      const post = await fetchPost(id)
      if (disposed) return
      if (!matchesEdit(post, outcomeSnapshot.value)) { editChecked.value = false; unknown(); return }
    }
    await finishSave(id || result.id)
  } catch (problem) {
    if (disposed || viewer !== session.viewerVersion) return
    if (editAccepted || writeStarted && (publishSignal.aborted || postWriteUncertain(problem))) {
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
</script>

<template>
  <section class="screen compose-screen">
    <div class="page-lead"><h1 class="display">{{ id ? '编辑帖子' : '发布穿搭' }}</h1></div>
    <StatusPanel v-if="busy" loading title="正在读取帖子" />
    <StatusPanel v-else-if="unavailable" title="帖子不可编辑" message="帖子已不可用，或当前账号没有编辑权限。">
      <RouterLink :to="postLocation(id, route.query)" class="button secondary">返回帖子</RouterLink>
    </StatusPanel>
    <StatusPanel v-else-if="error" error retry title="帖子加载失败" :message="error" @retry="loadExisting" />
    <template v-else>
    <section v-if="uncertain && !showOutcome" class="notice compose-status" aria-label="待核对的帖子">
      <div class="stack">
        <p>{{ unknownMessage }}</p>
        <div class="actions">
          <AppButton v-if="id" variant="secondary" :busy="editChecking" :disabled="sending" @click="checkEdited">核对当前帖子</AppButton>
          <template v-else>
            <AppButton variant="secondary" :disabled="sending" @click="checkPublished">查看我的帖子</AppButton>
            <AppButton variant="quiet" :disabled="sending" @click="finishDraft">确认已发布，结束编辑</AppButton>
          </template>
        </div>
      </div>
    </section>
    <form class="compose-layout" novalidate @submit.prevent="save">
      <section v-if="submitted && invalid.length" ref="summary" tabindex="-1" class="notice is-error compose-summary" aria-label="请检查帖子内容">
        <div><strong>请补充以下内容</strong><ul><li v-for="[field,message] in invalid" :key="field"><button class="text-button" type="button" @click="$el.querySelector('#compose-' + field)?.focus()">{{ message }}</button></li></ul></div>
      </section>
      <section class="compose-media" aria-labelledby="compose-media-title">
        <div class="spread"><h2 id="compose-media-title" class="section-title">穿搭照片</h2><p class="meta" aria-live="polite">已选 {{ images.length }} 张</p></div>
        <input id="compose-images" ref="photoInput" type="file" class="file-input" multiple accept="image/jpeg,image/png,image/webp" :disabled="checking || sending" :aria-invalid="!!imageError" :aria-describedby="imageError ? 'compose-photo-hint compose-image-error' : 'compose-photo-hint'" @cancel="replacing = null" @change="selectImages">
        <label for="compose-images" class="upload-drop compose-upload" :class="{ 'with-photos': images.length }" @click="replacing = null">
          <span><AppIcon :name="images.length ? 'plus' : 'image'" /><strong>{{ checking ? '正在读取照片' : images.length ? '继续添加照片' : '选择穿搭照片' }}</strong><small id="compose-photo-hint">选填，最多 9 张。JPEG、PNG 或 WebP · 单张不超过 10 MB。</small></span>
        </label>
        <p v-if="imageError" id="compose-image-error" class="form-error" role="alert">{{ imageError }}</p>
        <ol v-if="images.length" class="compose-gallery" aria-label="图片预览顺序">
          <li v-for="(photo,index) in images" :key="photo.id" class="compose-photo">
            <figure><AppImage :preview="photo.file ? photo.url : undefined" :path="photo.file ? undefined : photo.url" :alt="photo.name" /><figcaption v-if="index === 0" class="tag">封面</figcaption></figure>
            <div class="compose-photo-state">
              <p class="meta" role="status">{{ photoState[photo.status] }}</p>
              <p v-if="photo.error" class="form-error wrap" role="alert">{{ photo.error }}</p>
              <button v-if="photo.status === 'failed'" type="button" class="text-button"
                :disabled="sending || checking" @click="retryUpload(photo)">重试上传</button>
            </div>
            <div class="compose-photo-controls">
              <button type="button" class="icon-button" :aria-label="`前移第 ${index + 1} 张图片`" :disabled="sending || index === 0" @click="move(index,-1)"><AppIcon name="up" /></button>
              <button type="button" class="icon-button" :aria-label="`后移第 ${index + 1} 张图片`" :disabled="sending || index === images.length - 1" @click="move(index,1)"><AppIcon name="down" /></button>
              <button type="button" class="icon-button" :aria-label="`替换第 ${index + 1} 张图片`" :disabled="sending || checking" @click="replacePhoto(photo)"><AppIcon name="refresh" /></button>
              <button type="button" class="icon-button" :aria-label="`删除第 ${index + 1} 张图片`" :disabled="sending" @click="remove(index)"><AppIcon name="close" /></button>
            </div>
          </li>
        </ol>
      </section>
      <section class="compose-fields stack" aria-label="帖子内容">
        <div class="field"><label for="compose-title">帖子标题</label><input id="compose-title" v-model="draft.title" class="control" required placeholder="给这套穿搭起个名字" :disabled="sending" :aria-invalid="!!errors.title" :aria-describedby="errors.title ? 'compose-title-error' : undefined" @blur="touched.title = true"><p v-if="errors.title" id="compose-title-error" class="form-error">{{ errors.title }}</p></div>
        <div class="field"><label for="compose-text">帖子正文</label><textarea id="compose-text" v-model="draft.text" class="control" rows="5" required placeholder="记录这套搭配的细节" :disabled="sending" :aria-invalid="!!errors.text" :aria-describedby="errors.text ? 'compose-text-error' : undefined" @blur="touched.text = true" /><p v-if="errors.text" id="compose-text-error" class="form-error">{{ errors.text }}</p></div>
        <div class="field"><label for="compose-type">帖子类型</label><select id="compose-type" v-model="draft.post_type" class="control" :disabled="sending"><option value="outfit">穿搭推荐</option><option value="help">个人求助</option></select></div>
        <div class="field"><label for="compose-tags">穿搭标签 <small class="muted">选填</small></label><input id="compose-tags" v-model="draft.tags" class="control" placeholder="通勤，叠穿" :disabled="sending" :aria-invalid="!!errors.tags" :aria-describedby="errors.tags ? 'compose-tag-hint compose-tags-error' : 'compose-tag-hint'"><p id="compose-tag-hint" class="meta">用逗号分隔，最多 5 个。</p><p v-if="errors.tags" id="compose-tags-error" class="form-error">{{ errors.tags }}</p><div v-if="tags.length" class="choice-wrap"><span v-for="tag in tags" :key="tag" class="tag compose-tag">{{ tag }}</span></div></div>
        <section class="stack compose-associations" aria-label="帖子关联">
          <div class="spread"><h2 class="section-title">关联穿搭</h2><span class="meta">选填</span></div>
          <p v-if="draft.outfit_id" class="body-small wrap">{{ outfit?.name || '已关联穿搭' }}</p>
          <div class="actions">
            <AppButton variant="secondary" :disabled="sending" @click="selectingOutfit = true">{{ draft.outfit_id ? '更换关联穿搭' : '选择已保存穿搭' }}</AppButton>
            <AppButton v-if="draft.outfit_id" variant="quiet" :disabled="sending" @click="pickOutfit(null)">移除关联</AppButton>
            <AppButton variant="secondary" disabled aria-describedby="compose-public-item-status">关联公开衣物</AppButton>
          </div>
          <p v-if="outfitError" class="notice is-error wrap" role="alert">{{ outfitError }}</p>
          <p id="compose-public-item-status" class="meta">单独关联公开衣物暂未开放。</p>
        </section>
        <p v-if="submitError" class="notice is-error wrap" role="alert">{{ submitError }}</p>
        <div class="compose-actions">
          <AppButton type="submit" :busy="sending || editChecking" :disabled="checking">
            {{ id ? (uncertain && !editChecked ? '核对编辑结果' : '保存修改') : publishing ? '正在发布' : sending ? '正在处理图片' : uncertain ? '重新发布' : '发布帖子' }}
          </AppButton>
        </div>
      </section>
    </form>
    </template>
    <AppSheet :model-value="asking" title="放弃本次编辑？" @update:model-value="open => { if (!open) leave(false) }">
      <p class="body-small muted">离开后会清除这次编辑的文字和图片。</p>
      <div class="actions"><AppButton variant="secondary" @click="leave(false)">继续编辑</AppButton><AppButton @click="leave(true)">放弃并离开</AppButton></div>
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
        <p class="body-small">{{ id ? '本次会重新保存当前表单内容和图片顺序。' : '上一条请求可能已经发布成功。重新提交可能生成重复帖子，请先核对「我的帖子」。' }}</p>
        <div class="actions">
          <AppButton variant="secondary" autofocus @click="showRetry = false">返回编辑</AppButton>
          <AppButton @click="submit">{{ id ? '我已核对，重新保存' : '我已核对，重新发布' }}</AppButton>
        </div>
      </div>
    </AppSheet>
    <PostOutfitPicker v-model="selectingOutfit" @pick="pickOutfit" />
  </section>
</template>

<style scoped>
.compose-associations { border-top: 1px solid var(--line); padding-top: 10px; gap: 8px; }
.compose-photo-controls { display: flex; flex-wrap: wrap; }
.compose-photo figure .image-frame { position: absolute; inset: 0; border-radius: 0; }
@media (max-width: 550px) {
  .compose-photo-controls .icon-button { flex: 1 0 40%; }
}
</style>
