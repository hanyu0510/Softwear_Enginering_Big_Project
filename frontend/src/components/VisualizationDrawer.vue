<script setup>
import { ref, watch, nextTick, computed, onMounted } from 'vue'
import { session } from '../api/session'
import { useVisualization } from '../composables/useVisualization'
import { creationStyles as styleOrder, styles, statusLabels, canCompose, taskFailure, waiting, notDeployed } from '../visualization'
import AppImage from './AppImage.vue'
import AppIcon from './AppIcon.vue'

const props = defineProps({ result: Object, locks: Array })
const { open, screen, style, plan, task, list, page, pages, problem, notice, busy, pending,
  viewId, blocked, writing, choose, generatePanel, submit, history, showTask, readTask, compose } =
  useVisualization(props)
const drawer = ref()
const zoom = ref()
const zooming = ref(false)
const confirming = ref(false)
watch([open, style, screen, task], () => { confirming.value = false })
function generate() {
  if ((task.value || style.value === 'REALISTIC_MODEL') && !confirming.value) {
    confirming.value = true
    return
  }
  confirming.value = false
  submit()
}
const body = ref()
const imageKey = ref(0)
const generating = computed(() => screen.value === 'generate')
// SQLite drops the offset of the visualization service's UTC timestamps.
function date(value) {
  if (!value) return ''
  const instant = new Date(/(?:Z|[+-]\d\d:?\d\d)$/i.test(value) ? value : value + 'Z')
  return Number.isFinite(+instant) ? instant.toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }) : ''
}
const picture = url => /^\/api\/v1\/uploads\/[\w-]+$/.test(url) ? url : ''
const title = computed(() => generating.value ? '穿搭效果图' : screen.value === 'history' ? '效果图历史' : '效果图详情')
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
watch([screen, style, page], () => body.value?.scrollTo(0, 0), { flush: 'post' })


// Restore this browser entry only. Vue Router owns the other history fields.
onMounted(() => {
  const saved = window.history.state?.yidaDrawer
  if (!saved || saved.owner !== session.user?.id || saved.rec !== props.result?.id) return
  if (saved.screen === 'detail' && saved.id) {
    page.value = saved.page
    open.value = true
    showTask(saved.id)
  } else if (saved.screen === 'history') history(saved.page)
  else if (props.result) generatePanel()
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
    <button v-if="result" type="button" class="viz-trigger" @click="generatePanel">
      <AppIcon name="sparkle" />生成效果图
    </button>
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
        <div v-if="generating" class="viz-creation">
          <div class="viz-tabs" role="group" aria-label="效果图风格">
            <button v-for="key in styleOrder" :key="key" type="button"
              :aria-pressed="style === key" :disabled="writing || busy === 'plan' || busy === 'history'"
              @click="style !== key && choose(key)">
              <span>{{ styles[key].name }}</span>
              <small>{{ key === 'OUTFIT_COLLAGE' ? '免费排版' : '模型生成' }}</small>
            </button>
          </div>
          <div class="viz-row">
            <strong>当前搭配 · {{ plan?.items?.length || 0 }} 件</strong>
            <button class="text-button" type="button" :disabled="writing" @click="history(1)">效果图历史</button>
          </div>
          <div class="viz-pieces" :class="{ five: plan?.items?.length === 5 }">
            <AppImage v-for="piece in plan?.items" :key="piece.id" :path="piece.imageUrl" :alt="piece.name" />
          </div>
          <p class="meta">沿用这套衣物。切换风格不会换衣或生成图片。</p>
          <p v-if="style !== 'OUTFIT_COLLAGE'" class="body-small">{{ styles[style].hint }}</p>
          <p v-if="style === 'OUTFIT_COLLAGE'" class="viz-info">页面上的原图可即时预览。点击生成后，系统会免费排版并将图片存入效果图历史。</p>
          <p v-if="styles[style].mode === 'HYBRID'" class="viz-fee">生成或重新生成可能产生费用，实际费用以服务账单为准。</p>
          <p v-if="!busy && !problem && blocked" class="notice">{{ blocked }}</p>
        </div>
        <button v-if="screen === 'detail'" class="text-button" type="button" :disabled="writing" @click="history(page)">← 返回效果图历史</button>
        <div v-if="busy && !(busy === 'detail' && task)" class="viz-loading" role="status">
          <span class="spinner" />{{ busy === 'create' ? '正在提交任务' : busy === 'compose' ? '正在重新排版' : '正在读取' }}
        </div>
        <div v-if="problem" role="alert" class="notice is-error">
          {{ problem }}
          <button v-if="!pending && !busy" type="button" class="text-button"
            @click="screen === 'history' ? history(page) : viewId ? readTask() : generatePanel()">重新读取</button>
        </div>
        <template v-if="screen === 'history' && !busy && !problem">
          <div v-if="list.length" class="viz-grid">
            <button v-for="item in list" :key="item.taskId" type="button" class="viz-card" @click="showTask(item.taskId)">
              <AppImage v-if="item.status === 'SUCCESS' && picture(item.imageUrl)" :path="picture(item.imageUrl)" alt="效果图缩略图" />
              <span v-else class="viz-empty"><AppIcon name="image" />{{ statusLabels[item.status] }}</span>
              <strong>{{ styles[item.style]?.name }}</strong>
              <small>{{ statusLabels[item.status] }}</small>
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
            <strong>{{ styles[task.style]?.name }} · {{ statusLabels[task.status] }}</strong>
            <span class="meta">{{ date(task.createdAt) }}</span>
          </div>
          <p v-if="notice" class="body-small">{{ notice }}</p>
          <div v-if="waiting(task) && !problem" class="viz-empty">
            <span class="spinner" />{{ task.status === 'PENDING' ? '正在排队' : '正在制作效果图' }}，可稍后在历史查看
          </div>
          <p v-else-if="task.status === 'FAILED'" class="notice is-error" role="alert">{{ taskFailure(task) }}</p>
          <template v-else-if="task.status === 'SUCCESS'">
            <button v-if="picture(task.imageUrl)" class="viz-picture" type="button" aria-label="放大效果图"
              @click="zooming = true; zoom.showModal()">
              <AppImage :key="imageKey" :path="picture(task.imageUrl)" alt="穿搭效果图" eager />
            </button>
            <p v-else class="notice">结果图片不可用</p>
            <div class="viz-row">
              <button class="text-button" type="button" @click="imageKey++">重新加载图片</button>
              <button v-if="canCompose(task)" class="button secondary" type="button"
                :disabled="!!busy || !!pending" @click="compose">免费重新排版</button>
            </div>
          </template>
          <p v-if="canCompose(task)" class="meta">重排复用已有主体素材，不再调用模型。</p>
          <details><summary class="meta">任务信息</summary><small class="meta wrap">{{ task.taskId }}</small></details>
        </section>
        <p v-if="pending && !writing" class="notice">上一次提交结果尚未确认，请先查看历史。手动重试会沿用原请求标识。</p>
        <button v-if="!confirming && generating && !blocked && !waiting(task) && (!viewId || task) && problem !== notDeployed"
          type="button" class="button primary full viz-submit" :disabled="!!busy"
          @click="generate">{{ pending && !writing ? '使用原标识重试' : task ? '重新生成效果图' : '生成效果图' }}</button>
        <div v-if="confirming" class="notice">
          {{ styles[style].mode === 'HYBRID' ? '生成真人模特可能收费，确定继续吗？' : '将使用原图重新生成拼贴。' }}
          <div class="viz-row">
            <button type="button" class="text-button" @click="confirming = false">取消</button>
            <button type="button" class="button primary" @click="generate">{{ task ? '确认重新生成' : '确认生成' }}</button>
          </div>
        </div>
      </div>
    </div>
    <dialog ref="zoom" class="viz-zoom" @close="zooming = false" aria-label="效果图大图" @click="zoom.close()">
      <button type="button" class="icon-button" aria-label="关闭大图"><AppIcon name="close" /></button>
      <AppImage v-if="zooming && task && picture(task.imageUrl)" :path="picture(task.imageUrl)" alt="效果图大图" eager />
    </dialog>
  </dialog>
</template>
<style scoped>
.viz-entry, .viz-row, .viz-header, .viz-trigger {
  display:flex;
  align-items:center;
  gap:10px;
  flex-wrap:wrap;
}
.viz-entry { justify-content:flex-end; }
.viz-entry .text-button { padding:0 4px; white-space:nowrap; }
.viz-trigger {
  background:var(--oat);
  color:var(--ink);
  font:600 14px var(--sans);
  padding:0 16px;
  border:0;
  border-radius:32px;
  min-height:42px;
  gap:6px;
  transition:background .18s;
}
.viz-trigger:hover { background:var(--pink); }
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
.viz-creation, .viz-task { display:grid; gap:12px; }
.viz-tabs {
  background:var(--paper);
  padding:4px;
  display:grid;
  grid-template-columns:repeat(2,minmax(0,1fr));
  border-radius:28px;
}
.viz-tabs button, .viz-card, .viz-picture {
  font:inherit;
  color:inherit;
  background:transparent;
  border:0;
  padding:0;
}
.viz-tabs button {
  min-height:40px;
  border-radius:24px;
  font-size:14px;
  transition:background .18s,color .18s;
}
.viz-tabs button[aria-pressed=true] { background:var(--ink); color:white; }
.viz-pieces { display:flex; overflow-x:auto; gap:8px; padding:12px; border-radius:18px; background:var(--paper); }
.viz-pieces .image-frame { flex:0 0 74px; height:87px; border-radius:12px; background:white; }
.viz-panel :deep(img), .viz-zoom :deep(img) { object-fit:contain; height:100%; width:100%; }
.viz-fee { color:var(--muted); font-size:13px; }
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
.viz-submit { width:100%; }
.viz-zoom { width:94vw; background:white; border-radius:20px; cursor:zoom-out; margin:auto; }
.viz-zoom .image-frame { height:90dvh; }
.viz-zoom button { position:absolute; top:10px; right:10px; z-index:1; background:var(--paper); }
@media(max-width:760px) {
  .viz-drawer { height:94dvh; margin:auto 0 0; border-radius:24px 24px 0 0; }
  .viz-drawer[open] { animation-name:viz-up; }
  .viz-panel { --pad:16px; }
  .viz-header { padding-block:12px; }
  .viz-entry { gap:6px; }
  .viz-trigger { padding-inline:12px; }
  .viz-grid { gap:16px 10px; }
}
@media(prefers-reduced-motion:reduce) {
  .viz-drawer[open] { animation:none; }
}

.viz-creation .viz-tabs button { display:grid; justify-items:center; gap:4px; padding:12px 2px; border-radius:16px; min-width:0 }
.viz-tabs small { font-size:11px; font-weight:400; opacity:.8 }
.viz-info { padding:14px; border-radius:16px; background:var(--paper); font-size:13px; line-height:1.65 }
.viz-pieces { overflow-x:auto }
.viz-pieces .image-frame { border:1px solid var(--line); border-radius:14px }
.viz-body .viz-submit { position:relative; margin-top:4px }
.viz-picture :deep(img),.viz-pieces :deep(img) { object-fit:contain }
@media(max-width:760px) {
  .viz-body { padding-bottom:calc(18px + var(--safe-bottom)) }
  .viz-tabs button { font-size:13px }
}
@media(max-width:760px) {
  .viz-pieces.five { gap:5px }
  .viz-pieces.five .image-frame { flex:0 0 calc((100% - 20px) / 5); min-width:44px; max-width:74px }
}
@media(max-width:420px) and (max-height:680px) {
  .viz-header { padding-block:8px }
  .viz-body { padding-top:12px }
  .viz-creation { gap:8px }
  .viz-creation .viz-tabs button { padding-block:8px }
  .viz-pieces { padding:8px }
  .viz-pieces .image-frame { flex-basis:56px; height:64px }
  .viz-info { padding:9px }
}
</style>
