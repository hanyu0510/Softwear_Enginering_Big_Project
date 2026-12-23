<script setup>
import { computed, onMounted, ref } from 'vue'
import { useVisualization } from '../composables/useVisualization'
import { styles, taskFailure, waiting } from '../visualization'
import AppIcon from './AppIcon.vue'
import AppImage from './AppImage.vue'

const props = defineProps({
  result: { type: Object, required: true },
  mode: { type: String, required: true },
  existing: Object,
  enabled: Boolean,
})
const { task, problem, pending, busy, blocked, viewId, openInline, submit, readTask } = useVisualization(props)
const realistic = computed(() => props.mode === 'REALISTIC_MODEL')
const ready = computed(() => task.value?.status === 'SUCCESS' &&
  /^\/api\/v1\/uploads\/[\w-]+$/.test(task.value.imageUrl))
const loading = computed(() => !problem.value && (waiting(task.value) || !!busy.value))
const zoom = ref()
const zooming = ref(false)
onMounted(() => openInline(props.mode, props.existing))
</script>

<template>
  <div v-if="!realistic" class="collage-tools">
    <button v-if="ready" class="zoom-collage" type="button" aria-label="放大单品拼贴" title="查看已保存的拼贴大图"
      @click="zooming = true; zoom.showModal()">
      <AppIcon name="zoom" />
    </button>
    <span v-else-if="loading" class="meta" role="status">排版中</span>
    <button v-else-if="!blocked" class="text-button" type="button" :title="problem || '保存拼贴'"
      @click="viewId && problem ? readTask() : submit()">重试</button>
  </div>
  <span v-else-if="!enabled && !ready && !task && !problem && !loading && !pending" class="model-off">
    <AppIcon name="camera" /> 真人试穿暂未开放
  </span>
  <section v-else class="effect model" :class="{ compact: !ready }"
    :aria-label="styles[mode].name">
    <div class="effect-title">
      <AppIcon v-if="!ready" name="camera" />
      <div>
        <strong>{{ styles[mode].name }}</strong>
        <p v-if="!ready && !loading && !problem && !task && !pending" class="meta">
          {{ enabled ? '同一图像服务会生成并核对本套穿搭，点击后可能产生费用。' : '当前未启用真人图服务' }}
        </p>
      </div>
    </div>
    <div v-if="ready" class="photo-tools">
      <span>AI 试穿示意 · 单品细节以原图为准</span>
      <button v-if="enabled && !blocked && !loading && !pending && !problem" type="button" class="text-button"
        @click="submit">重新生成真人图（可能收费）</button>
    </div>
    <button v-if="ready" class="effect-image" type="button" :aria-label="'放大' + styles[mode].name"
      @click="zooming = true; zoom.showModal()">
      <AppImage :path="task.imageUrl" :alt="styles[mode].name" eager />
      <AppIcon name="zoom" />
    </button>
    <div v-if="loading" class="progress" role="status">
      <span class="spinner" />正在生成并核对穿搭单品…
    </div>
    <div v-else-if="problem || pending || (!ready && (blocked || task))" class="effect-message" role="status">
      {{ blocked || problem || (task?.reviewRequired ? '这张历史图未核对穿搭单品，可重新生成' : task?.status === 'FAILED' ? taskFailure(task) : pending ? '上次提交结果待确认' : '图片暂不可用') }}
      <button v-if="pending && enabled && !blocked" type="button" class="text-button" @click="submit">核对上次提交</button>
      <button v-else-if="viewId && problem" type="button" class="text-button" @click="readTask()">重新读取</button>
      <button v-else-if="!blocked && enabled" class="text-button" type="button" @click="submit">
        重新生成真人图（可能收费）
      </button>
    </div>
    <button v-else-if="!ready" class="button secondary model-action" type="button" :disabled="!enabled"
      @click="submit"><AppIcon name="sparkle" />生成真人图</button>
  </section>
  <dialog ref="zoom" class="effect-zoom" :aria-label="styles[mode].name" @close="zooming = false"
    @click="zoom.close()">
    <button type="button" class="icon-button" aria-label="关闭大图"><AppIcon name="close" /></button>
    <AppImage v-if="zooming && ready" :path="task.imageUrl" :alt="styles[mode].name" eager />
  </dialog>
</template>

<style scoped>
.model-off { display:inline-flex; align-items:center; gap:6px; color:var(--muted); font-size:14px }
.model-off .icon { width:18px; height:18px }
.zoom-collage {
  display:grid; place-items:center; width:30px; height:30px; border:0; border-radius:50%;
  background:white; color:var(--ink); cursor:zoom-in;
}
.zoom-collage .icon { width:17px; height:17px }
.effect {
  display:grid;
  min-width:0;
  grid-template-rows:auto auto minmax(0,1fr);
  gap:8px;
  padding:14px;
  border-radius:20px;
  background:var(--paper);
}
.effect-title, .compact, .progress, .model-action { display:flex; align-items:center; gap:10px }
.effect-title, .compact { justify-content:space-between }
.photo-tools { display:flex; gap:6px 12px; align-items:center; justify-content:space-between; flex-wrap:wrap;
  font-size:14px; color:var(--muted) }
.photo-tools .text-button { font-size:14px }
.effect-title .meta { margin:2px 0 0; font-size:12px }
.effect-title > .icon { width:22px; height:22px; flex:none }
.effect-image { position:relative; width:100%; min-height:0; border:none; border-radius:14px; background:white; padding:0; overflow:hidden; cursor:zoom-in }
.effect-image > .icon { position:absolute; right:10px; bottom:10px; color:var(--ink); width:18px; height:18px }
.effect-image .image-frame, .effect :deep(img), .effect-zoom :deep(img) { object-fit:contain; width:100%; height:100% }
.progress, .effect-message { color:var(--muted); font-size:13px; align-self:center; justify-content:center; text-align:center }
.compact { grid-column:1 / -1; padding:12px 16px; border-radius:16px; flex-wrap:wrap }
.compact .effect-title { justify-content:flex-start }
.model-action { min-height:38px; font-size:13px; padding:0 14px; gap:6px; white-space:nowrap }
.model-action .icon { width:16px }
.model-action:disabled { cursor:not-allowed; opacity:.6 }
.effect-zoom { position:fixed; margin:auto; width:min(94vw,900px); max-height:96dvh; border:0; padding:8px; border-radius:18px; cursor:zoom-out }
.effect-zoom::backdrop { background:#210b1d66 }
.effect-zoom .image-frame { height:88dvh }
.effect-zoom button { position:absolute; top:10px; right:10px; background:var(--paper); z-index:1 }
@media(max-width:460px) {
  .compact { gap:8px; padding:12px }
  .compact .effect-title > .icon { display:none }
  .model-action { padding-inline:10px }
}
</style>
