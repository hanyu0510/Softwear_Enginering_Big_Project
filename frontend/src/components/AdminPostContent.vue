<script setup>
import { computed, ref, watch } from 'vue'
import { getReportedImage, getReportedPost } from '../api/admin'
import { useRequest } from '../composables/useRequest'
import AppIcon from './AppIcon.vue'
import StatusPanel from './StatusPanel.vue'

const props = defineProps({ reportId: { type: String, required: true }, excerpt: String })
const { data: post, error, busy, run } = useRequest(signal => getReportedPost(props.reportId, signal))
const index = ref(0)
const current = computed(() => post.value?.images[index.value])
const attempt = ref(0)
const source = ref('')
const imageError = ref(false)
const imageMessage = ref('')

watch(() => props.reportId, () => { index.value = 0; run() }, { immediate: true })
watch([current, attempt], async ([image], _, cleanup) => {
  source.value = ''
  imageError.value = false
  imageMessage.value = ''
  if (!image) return
  const controller = new AbortController()
  let objectUrl
  cleanup(() => {
    controller.abort()
    if (objectUrl) URL.revokeObjectURL(objectUrl)
  })
  try {
    const blob = await getReportedImage(props.reportId, image.id, controller.signal)
    if (controller.signal.aborted) return
    objectUrl = URL.createObjectURL(blob)
    source.value = objectUrl
  } catch (problem) {
    if (controller.signal.aborted || problem.kind === 'stale') return
    imageError.value = true
    imageMessage.value = problem.status === 404
      ? '原图不存在，或未纳入受保护的举报附件。'
      : problem.status === 403 ? '当前账号无法读取这张举报图片。' : '读取图片时遇到问题，可以重试。'
  }
})
</script>

<template>
  <section class="stack post-evidence" aria-label="被举报的帖子">
    <div>
      <h3 class="subhead">{{ post?.title || '被举报的帖子' }}</h3>
      <p class="body-small wrap post-copy">{{ (post ? post.text : excerpt) || '无文字内容' }}</p>
    </div>
    <StatusPanel v-if="busy" loading title="正在读取原帖" />
    <StatusPanel v-else-if="error" error title="原帖暂不可用" :message="error" retry @retry="run()" />
    <template v-else-if="current">
      <figure class="review-photo">
        <StatusPanel v-if="imageError" error title="这张图片暂不可用" :message="imageMessage" retry @retry="attempt++" />
        <img v-else-if="source" :src="source" :alt="'帖子配图 ' + (index + 1)" @error="imageError = true">
        <span v-else class="meta" role="status">正在读取图片</span>
      </figure>
      <nav v-if="post.images.length > 1" class="gallery-controls" aria-label="帖子配图">
        <button type="button" class="icon-button" aria-label="上一张图片" :disabled="index === 0" @click="index--"><AppIcon name="back" /></button>
        <span class="meta" aria-live="polite">{{ index + 1 }} / {{ post.images.length }}</span>
        <button type="button" class="icon-button" aria-label="下一张图片" :disabled="index === post.images.length - 1" @click="index++"><AppIcon name="next" /></button>
      </nav>
    </template>
    <p v-else-if="post" class="meta">这条帖子没有配图。</p>
  </section>
</template>

<style scoped>
.post-evidence { gap: 8px; }
.post-copy { white-space: pre-wrap; }
.review-photo { display: grid; place-items: center; min-height: 96px; background: var(--oat); border-radius: var(--radius); overflow: hidden; }
.review-photo img { width: 100%; height: auto; max-height: 45dvh; object-fit: contain; }
.gallery-controls button:disabled { opacity: .35; }
</style>
