<script setup>
import { ref, watch, nextTick, computed, onMounted } from 'vue'
import { session } from '../api/session'
import { useVisualization } from '../composables/useVisualization'
import { styles, statusLabels, canCompose, taskFailure, waiting } from '../visualization'
import AppImage from './AppImage.vue'
import AppIcon from './AppIcon.vue'

const props = defineProps({ result: Object, locks: Array })
const { open, screen, task, list, page, pages, problem, notice, busy,
  viewId, writing, history, showTask, readTask, compose } =
  useVisualization(props)
const drawer = ref()
const zoom = ref()
const zooming = ref(false)
const body = ref()
const imageKey = ref(0)
// SQLite drops the offset of the visualization service's UTC timestamps.
function date(value) {
  if (!value) return ''
  const instant = new Date(/(?:Z|[+-]\d\d:?\d\d)$/i.test(value) ? value : value + 'Z')
  return Number.isFinite(+instant) ? instant.toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }) : ''
}
const picture = url => /^\/api\/v1\/uploads\/[\w-]+$/.test(url) ? url : ''
const title = computed(() => screen.value === 'history' ? '效果图历史' : '效果图详情')
let opener
watch(open, async value => {
  if (!value) {
    zoom.value?.close()
    drawer.value?.close()
    if (opener?.isConnected) opener.focus({ preventScroll: true })
    return
  }
  opener = document.activeElement
  await nextTick()
  if (open.value && drawer.value && !drawer.value.open) drawer.value.showModal()
})
watch([screen, page], () => body.value?.scrollTo(0, 0), { flush: 'post' })


// Restore this browser entry only. Vue Router owns the other history fields.
onMounted(() => {
  const saved = window.history.state?.yidaDrawer
  if (!saved || saved.owner !== session.user?.id || saved.rec !== props.result?.id) return
  if (saved.screen === 'detail' && saved.id) {
    page.value = saved.page
    open.value = true
    showTask(saved.id)
  } else if (saved.screen === 'history') history(saved.page)
})
watch([open, screen, page, viewId], () => {
  const state = window.history.state
  window.history.replaceState({ ...state, yidaDrawer: open.value ? {
    owner: session.user?.id, rec: props.result?.id, locks: props.locks?.slice(), screen: screen.value, page: page.value, id: viewId.value,
  } : null }, '')
})
</script>

<template>
  <div class="viz-entry">
    <button type="button" class="text-button" @click="history(1)">效果图历史</button>
  </div>
  <dialog ref="drawer" class="viz-drawer" :aria-label="title"
    @cancel.prevent="open = false" @click.self="open = false">
    <div v-if="open" class="viz-panel">
      <header class="viz-header">
        <h2>{{ title }}</h2>
        <button type="button" class="icon-button" aria-label="关闭效果图" @click="open = false"><AppIcon name="close" /></button>
      </header>
      <div ref="body" class="viz-body">
        <button v-if="screen === 'detail'" class="text-button" type="button" :disabled="writing" @click="history(page)">← 返回效果图历史</button>
        <div v-if="busy && !(busy === 'detail' && task)" class="viz-loading" role="status">
          <span class="spinner" />{{ busy === 'compose' ? '正在重新排版' : '正在读取' }}
        </div>
        <div v-if="problem" role="alert" class="notice is-error">
          {{ problem }}
          <button v-if="!busy" type="button" class="text-button"
            @click="screen === 'history' ? history(page) : readTask()">重新读取</button>
        </div>
        <template v-if="screen === 'history' && !busy && !problem">
          <div v-if="list.length" class="viz-grid">
            <button v-for="item in list" :key="item.taskId" type="button" class="viz-card" @click="showTask(item.taskId)">
              <AppImage v-if="item.status === 'SUCCESS' && picture(item.imageUrl)" :path="picture(item.imageUrl)" alt="效果图缩略图" />
              <span v-else class="viz-empty"><AppIcon name="image" />{{ item.reviewRequired ? '未核对单品' : statusLabels[item.status] }}</span>
              <strong>{{ styles[item.style]?.name }}</strong>
              <small>{{ item.reviewRequired ? '未核对单品' : statusLabels[item.status] }}</small>
              <time>{{ date(item.createdAt) }}</time>
            </button>
          </div>
          <p v-else class="viz-empty">还没有效果图记录</p>
          <nav v-if="pages > 1 || page > 1" class="viz-row" aria-label="效果图翻页">
            <button type="button" class="text-button" :disabled="page <= 1" @click="history(page - 1)">上一页</button>
            {{ page }} / {{ pages }}
            <button type="button" class="text-button" :disabled="page >= pages" @click="history(page + 1)">下一页</button>
          </nav>
        </template>
        <section v-if="task" class="viz-task" aria-live="polite">
          <div class="viz-row">
            <strong>{{ styles[task.style]?.name }} · {{ task.reviewRequired ? '未核对单品' : statusLabels[task.status] }}</strong>
            <span class="meta">{{ date(task.createdAt) }}</span>
          </div>
          <p v-if="notice" class="body-small">{{ notice }}</p>
          <div v-if="waiting(task) && !problem" class="viz-empty">
            <span class="spinner" />{{ task.status === 'PENDING' ? '正在排队' : '正在制作效果图' }}，可稍后在历史查看
          </div>
          <p v-else-if="task.status === 'FAILED'" class="notice is-error" role="alert">{{ taskFailure(task) }}</p>
          <template v-else-if="task.status === 'SUCCESS'">
            <p v-if="task.reviewRequired" class="notice">这张历史图未核对穿搭单品，请从原搭配重新生成。</p>
            <button v-else-if="picture(task.imageUrl)" class="viz-picture" type="button" aria-label="放大效果图"
              @click="zooming = true; zoom.showModal()">
              <AppImage :key="imageKey" :path="picture(task.imageUrl)" alt="穿搭效果图" eager />
            </button>
            <p v-else class="notice">结果图片不可用</p>
            <div class="viz-row">
              <button class="text-button" type="button" @click="imageKey++">重新加载图片</button>
              <button v-if="canCompose(task)" class="button secondary" type="button"
                :disabled="!!busy" @click="compose">免费重新排版</button>
            </div>
          </template>
          <p v-if="canCompose(task)" class="meta">重排复用已有主体素材，不再调用模型。</p>
          <details><summary class="meta">任务信息</summary><small class="meta wrap">{{ task.taskId }}</small></details>
        </section>
      </div>
    </div>
    <dialog ref="zoom" class="viz-zoom" @close="zooming = false" aria-label="效果图大图" @click="zoom.close()">
      <button type="button" class="icon-button" aria-label="关闭大图"><AppIcon name="close" /></button>
      <AppImage v-if="zooming && task && picture(task.imageUrl)" :path="picture(task.imageUrl)" alt="效果图大图" eager />
    </dialog>
  </dialog>
</template>
<style scoped>
.viz-entry, .viz-row, .viz-header {
  display:flex;
  align-items:center;
  gap:10px;
  flex-wrap:wrap;
}
.viz-entry { justify-content:flex-end; }
.viz-entry .text-button { padding:0 4px; white-space:nowrap; }
.viz-row, .viz-header { justify-content:space-between; }
.viz-drawer, .viz-zoom {
  border:none;
  color:var(--ink);
  padding:0;
  max-height:none;
  max-width:none;
}
.viz-drawer {
  position:fixed;
  margin:0 0 0 auto;
  width:min(510px,100%);
  height:100dvh;
  border-radius:26px 0 0 26px;
  background:white;
  overflow:hidden;
}
.viz-drawer[open] { animation:viz-in .32s var(--ease); }
.viz-drawer::backdrop, .viz-zoom::backdrop { background:#210b1d55; }
@keyframes viz-in { from { transform:translateX(100%); } }
@keyframes viz-up { from { transform:translateY(100%); } }
.viz-panel { display:flex; flex-direction:column; height:100%; --pad:26px; }
.viz-header { padding:20px var(--pad) 14px; border-bottom:1px solid var(--line); }
.viz-header h2 { font-size:21px; margin:0; }
.viz-header button { background:var(--paper); }
.viz-body {
  padding:20px var(--pad) calc(24px + env(safe-area-inset-bottom));
  overflow:auto;
  overscroll-behavior:contain;
  overflow-wrap:anywhere;
  min-height:0;
}
.viz-body > * + * { margin-top:18px; }
.viz-body .notice { display:block; line-height:1.55; }
.viz-task { display:grid; gap:12px; }
.viz-card, .viz-picture { font:inherit; color:inherit; background:transparent; border:0; padding:0; }
.viz-panel :deep(img), .viz-zoom :deep(img) { object-fit:contain; height:100%; width:100%; }
.viz-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:20px 14px; }
.viz-card { text-align:left; display:grid; gap:5px; }
.viz-empty, .viz-loading {
  display:flex;
  align-items:center;
  justify-content:center;
  gap:12px;
  color:var(--muted);
  min-height:100px;
  background:var(--paper);
  border-radius:16px;
  padding:12px;
}
.viz-empty { flex-direction:column; }
.viz-card .image-frame, .viz-card .viz-empty {
  width:100%;
  aspect-ratio:4/5;
  margin-bottom:4px;
  border-radius:18px;
  background:var(--paper);
}
.viz-card time { font-size:12px; color:var(--muted); }
.viz-card small { color:var(--brand-pressed); }
.viz-picture .image-frame { height:clamp(210px,38dvh,460px); border-radius:18px; background:var(--paper); }
.viz-picture { cursor:zoom-in; width:100%; }
.viz-zoom { width:94vw; background:white; border-radius:20px; cursor:zoom-out; margin:auto; }
.viz-zoom .image-frame { height:90dvh; }
.viz-zoom button { position:absolute; top:10px; right:10px; z-index:1; background:var(--paper); }
@media(max-width:760px) {
  .viz-drawer { height:94dvh; margin:auto 0 0; border-radius:24px 24px 0 0; }
  .viz-drawer[open] { animation-name:viz-up; }
  .viz-panel { --pad:16px; }
  .viz-header { padding-block:12px; }
  .viz-entry { gap:6px; }
  .viz-grid { gap:16px 10px; }
}
@media(prefers-reduced-motion:reduce) {
  .viz-drawer[open] { animation:none; }
}

@media(max-width:760px) {
  .viz-body { padding-bottom:calc(18px + var(--safe-bottom)) }
}
</style>
