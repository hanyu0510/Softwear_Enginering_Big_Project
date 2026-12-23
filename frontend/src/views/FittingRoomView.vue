<script setup>
import { ref, computed, shallowRef, onScopeDispose, watch, reactive } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import RoomPhoto from '../components/RoomPhoto.vue'
import AppSheet from '../components/AppSheet.vue'
import AppIcon from '../components/AppIcon.vue'
import { canRecommend, loadRoom, recommend } from '../api/fittingRoom'
import { fetchRecommendation } from '../api/recommendation'
import { asset, selectable, categories, recommendationOutfit } from '../fittingRoom/catalog'
import { renderer } from '../fittingRoom/renderer'

import { featured } from '../outfitIdeas'

const router = useRouter()
const sample = useRoute().query.preset === 'mint'
const recommendation = useRoute().query.recommendation
const fromWardrobe = recommendation !== undefined
function back() {
  if (history.state?.back?.startsWith('/outfit')) router.back()
  else router.replace('/outfit')
}
const info = shallowRef(), catalog = shallowRef(), canvas = ref()
const error = ref(''), failed = ref(false), painting = ref(false)
const tab = ref('tops'), panel = ref(false), dynamic = ref(false), sending = ref(false)
const base = ref(''), makeup = ref({}), chosen = ref({}), locks = ref({})
const form = reactive({sceneText:'',styleText:'',city:'',date:'',includeAccessories:true})
const controller = new AbortController()
const { signal } = controller
const painter = renderer()
onScopeDispose(() => { controller.abort(); painter.dispose() })
const options = computed(() => catalog.value ? selectable(info.value.wardrobe,catalog.value,base.value) : [])
const groups = computed(() => Object.keys(categories).filter(k => options.value.some(i => i.category === k)))
const outfit = computed(() => Object.fromEntries(options.value.filter(i => chosen.value[i.category] === i.id).map(i => [i.category,i])))
const empty = {outerwear:'不穿外套',accessory:'不戴配饰',bag:'不拿包'}
const exclusive = computed(() => outfit.value.shoes?.layerPolicy === 'above-pants-exclusive')
const selected = computed(() => options.value.filter(i => i.category === tab.value))
const initial = ref(), recommended = ref(false), notice = ref('')
const steps = shallowRef([])
function remember() {
  const state = { base:base.value, makeup:{...makeup.value}, ids:{...chosen.value} }
  steps.value = [...steps.value.slice(-19), state]
}
function undo() {
  if (!steps.value.length) return
  apply(steps.value[steps.value.length - 1])
  steps.value = steps.value.slice(0, -1)
}
function setMakeup(key, value) {
  if (makeup.value[key] === value) return
  remember()
  makeup.value[key] = value
}
const strip = ref()
const left = ref(false), right = ref(false)
function edges() {
  const el = strip.value
  if (!el) return
  left.value = el.scrollLeft > 1
  right.value = el.scrollLeft + el.clientWidth < el.scrollWidth - 1
}
function reveal(button) {
  const el = strip.value
  const bounds = el.getBoundingClientRect()
  const box = button.getBoundingClientRect()
  if (box.left < bounds.left + 14) el.scrollLeft += box.left - bounds.left - 14
  else if (box.right > bounds.right - 14) el.scrollLeft += box.right - bounds.right + 14
  edges()
}
watch(strip, (el, _, cleanup) => {
  if (!el) return
  const observer = new ResizeObserver(() => {
    const active = el.querySelector('[aria-pressed=true]')
    if (active) reveal(active)
  })
  observer.observe(el)
  cleanup(() => observer.disconnect())
}, { flush:'post' })
function reset() {
  steps.value = []
  apply(initial.value)
}
function apply(snap) {
  base.value = snap.base
  makeup.value = {...snap.makeup}
  chosen.value = {...snap.ids}
  notice.value = ''
}
async function load() {
  error.value = ''
  try {
    if (fromWardrobe && (typeof recommendation !== 'string' || !/^[\w-]+$/.test(recommendation))) {
      error.value = '推荐编号无效，请从搭配建议页重新进入。'
      return
    }
    const [[data, pixels], result] = await Promise.all([
      loadRoom(signal),
      fromWardrobe ? fetchRecommendation(recommendation, signal) : null,
    ])
    if (signal.aborted) return
    const defaults = pixels.defaults
    const available = selectable(data.wardrobe,pixels,defaults.base)
    if (!available.length || !pixels.bases?.length || !pixels.makeupModules) throw Error()
    const ids = {}
    if (fromWardrobe || sample) {
      const look = recommendationOutfit(fromWardrobe ? result?.items : featured, available)
      if (!look) {
        error.value = '这套推荐暂时无法完整试穿，请返回核对单品。'
        return
      }
      for (const item of Object.values(look)) ids[item.category] = item.id
      recommended.value = fromWardrobe
    } else {
      for (const [key, slot] of Object.entries({tops:'top',bottoms:'bottom',shoes:'shoes'})) {
        const item = available.find(i => i.category === key && i.id === defaults[slot]) ||
          available.find(i => i.category === key && !i.layerPolicy)
        if (!item) throw Error()
        ids[key] = item.id
      }
    }
    initial.value = {base:defaults.base, makeup:defaults.makeup, ids}
    info.value = data
    catalog.value = pixels
    reset()
    dynamic.value = !fromWardrobe && await canRecommend(data,signal).catch(() => false)
  } catch { error.value = fromWardrobe ? '暂时无法读取推荐或试穿素材。' : '暂时无法读取精选素材' }
}
load()
let frame = 0
async function paint() {
  if (!canvas.value || !catalog.value) return
  const current = ++frame
  painting.value = true
  failed.value = false
  try { await painter.paint(canvas.value,catalog.value,base.value,outfit.value,makeup.value) }
  catch { if (current === frame) failed.value = true }
  finally { if (current === frame) painting.value = false }
}
watch([canvas,base,outfit,makeup], paint, {deep:true,flush:'post'})
function choose(item) {
  if (chosen.value[tab.value] === item?.id) return
  remember()
  chosen.value[tab.value] = item?.id
  notice.value = ''
  if (exclusive.value && outfit.value.bottoms?.garmentType === 'pants') {
    delete chosen.value.bottoms
    notice.value = '这双靴子不能搭配长裤，已取下长裤'
  }
}
function changeBase(id) {
  if (!Object.values(chosen.value).filter(Boolean).every(key => selectable(info.value.wardrobe,catalog.value,id).some(i => i.id === key))) {
    notice.value = '当前单品暂不支持这个形象，请先更换单品'
    return
  }
  if (base.value === id) return
  remember()
  base.value = id
  notice.value = ''
}
const problem = ref('')
let activeRequest
watch(panel, open => {
  if (!open) activeRequest?.abort()
})
onScopeDispose(() => activeRequest?.abort())
async function generate() {
  if (sending.value || !dynamic.value) return
  problem.value = ''
  if (!form.sceneText.trim() && !form.styleText.trim() && !Object.values(locks.value).some(Boolean)) {
    problem.value = '请填写场景、风格或锁定一件单品'
    return
  }
  const locked = key => options.value.find(item => item.id === locks.value[key])
  if (locked('shoes')?.layerPolicy === 'above-pants-exclusive' && locked('bottoms')?.garmentType === 'pants') {
    problem.value = '这双靴子不能和长裤同时锁定，请更换其中一件'
    return
  }
  activeRequest = new AbortController()
  sending.value = true
  try {
    const run = await recommend(info.value,activeRequest.signal,{...form,locks:Object.values(locks.value).filter(Boolean)})
    if (signal.aborted || activeRequest.signal.aborted) return
    const ids = {}
    if (!run.items?.length) throw Error()
    for (const row of run.items) {
      const match = options.value.find(i => i.id === row.id)
      if (!match || ids[match.category]) throw Error()
      ids[match.category] = match.id
    }
    const lookup = k => options.value.find(i => i.id === ids[k])
    if (lookup('shoes')?.layerPolicy === 'above-pants-exclusive' && lookup('bottoms')?.garmentType === 'pants') delete ids.bottoms
    initial.value = {ids,base:base.value,makeup:{...makeup.value}}
    recommended.value = fromWardrobe
    reset()
    panel.value = false
    if (run.collageError) notice.value = '拼贴暂不可用，可以继续换装'
  } catch (e) {
    if (activeRequest.signal.aborted) return
    problem.value = ['400','422'].includes(e.message) ? '请检查日期和锁定条件' : '推荐暂不可用，已保留造型，可继续手动换装'
  } finally { activeRequest = null; sending.value = false }
}
</script>
<template>
<section class="room">
  <header>
    <button @click="back" aria-label="返回穿搭推荐"><AppIcon name="back"/></button>
    <h1>虚拟试衣间</h1>
    <button v-if="catalog" class="undo" aria-label="撤销上一步" title="撤销上一步" :disabled="!steps.length" @click="undo"><AppIcon name="undo" /></button>
    <button v-if="catalog" class="reset" @click="reset">{{ recommended ? '恢复推荐' : '恢复初始' }}</button>
  </header>
  <div v-if="!catalog" class="empty">{{ error || '正在准备试衣间…' }} <button v-if="error" @click="load">重试</button></div>
  <div v-else class="studio">
    <div class="stage">
      <canvas ref="canvas" width="768" height="1024" aria-label="当前试穿造型" :aria-busy="painting" />
      <span v-if="failed" role="alert">素材加载失败 <button @click="paint">重试</button></span>
      <span v-else-if="notice || painting" role="status">{{ notice || '正在换装…' }}</span>
    </div>
    <div class="tools">
      <div class="overview">
        <div><strong>{{ fromWardrobe ? '我的衣橱推荐' : recommended ? '规则推荐' : '精选衣架' }}</strong>
          <small>{{ options.length }} 件精选单品 · {{ fromWardrobe ? '换装不会修改原推荐' : '手动换装' }}</small>
        </div>
        <button v-if="dynamic" class="primary" @click="panel=true">{{ recommended ? '换一套' : '推荐搭配' }} <AppIcon name="sparkle"/></button>
      </div>
      <div class="tabs" ref="strip" :class="{ left, right }" @scroll="edges">
        <button v-for="(label,key) in {base:'形象',makeup:'妆容',...Object.fromEntries(groups.map(k=>[k,categories[k]]))}"
          :key="key" :data-tab="key" :aria-pressed="tab===key" @click="tab=key;reveal($event.currentTarget)">{{ label }}</button>
      </div>
      <div :key="tab" class="picker">
        <div v-if="tab==='base'" class="bases">
          <button v-for="b in catalog.bases" :key="b.id" :aria-pressed="base===b.id" @click="changeBase(b.id)">
            <div class="portrait"><RoomPhoto :path="asset('generated/avatars/'+b.id+'.png',true)" /></div>{{ b.short || b.name }}
          </button>
        </div>
        <div v-else-if="tab==='makeup'" class="makeup">
          <div v-for="m in catalog.makeupModules.filter(x=>!x.availableBases || x.availableBases.includes(base))" :key="m.id">
            <strong>{{ m.name }}</strong>
            <button v-for="o in m.options" :key="o.id" :aria-pressed="makeup[m.id]===o.id" @click="setMakeup(m.id,o.id)">{{ o.name }}</button>
          </div>
        </div>
        <div v-else class="room-pieces">
          <button v-if="empty[tab]" :aria-pressed="!chosen[tab]" @click="choose(null)"><b>∅</b>{{ empty[tab] }}</button>
          <button v-for="i in selected" :key="i.id" :data-piece="i.id" :title="i.name" :aria-pressed="chosen[tab]===i.id"
            :disabled="exclusive && i.garmentType==='pants'" @click="choose(i)">
            <RoomPhoto :path="i.photo" />
            <span class="piece-name">{{ i.name }}</span>
          </button>
        </div>
      </div>
    </div>
  </div>
  <AppSheet v-model="panel" title="精选单品 · 规则推荐">
    <form class="room-form stack" @submit.prevent="generate">
      <p class="meta">仅用于本机体验，运行记录不私密，请勿输入个人信息。</p>
      <label>穿搭场景<input v-model="form.sceneText" class="control" placeholder="周末去公园散步" maxlength="600"></label>
      <label>风格偏好<input v-model="form.styleText" class="control" placeholder="轻松、清新" maxlength="200"></label>
      <label><input type="checkbox" v-model="form.includeAccessories" @change="delete locks.accessory"> 加入配饰</label>
      <details><summary>锁定单品和更多条件</summary>
        <label v-for="key in groups" :key="key">{{ categories[key] }}
          <select class="control" v-model="locks[key]" :disabled="key==='accessory' && !form.includeAccessories">
            <option :value="undefined">不限</option>
            <option v-for="item in options.filter(i=>i.category===key)" :key="item.id" :value="item.id">{{ item.name }}</option>
          </select>
        </label>
        <label>城市<input v-model="form.city" class="control" maxlength="80"></label>
        <label>日期<input type="date" class="control" v-model="form.date" :min="info?.today" :max="info?.maxDate"></label>
      </details>
      <p v-if="problem" role="alert">{{ problem }}</p>
      <button class="button primary" :disabled="sending">{{ sending ? '正在搭配…' : recommended ? '换一套' : '推荐搭配' }}</button>
    </form>
  </AppSheet>
</section>
</template>

<style scoped>
.room {
  position:fixed; inset:0 0 0 calc(var(--rail) + 14px); padding:18px var(--gutter) 26px;
  max-width:1420px; margin:auto; display:grid; grid-template-rows:auto minmax(0,1fr);
  gap:16px; color:#30182e;
}
.room button { border:0; cursor:pointer; font:inherit; background:none; color:inherit; padding:0 }
.room button:disabled { opacity:.42; cursor:default }
.room > header,.overview,.tabs,.room .primary,.room > header button {
  display:flex; align-items:center; gap:10px
}
.room > header h1 { font-size:23px; margin:0 }
.room > header button,.empty button { background:white; border-radius:24px; height:42px; padding:0 12px }
.room > header .undo { margin-left:auto; width:42px; justify-content:center }
.room > header .reset { font-size:14px; padding:0 18px }
.studio { display:grid; min-height:0; grid-template-columns:45fr 55fr; gap:18px }
.stage,.tools { background:white; border-radius:26px; min-height:0; min-width:0; overflow:hidden }
.stage { position:relative; background:#e4e0dd }
.stage canvas { position:absolute; width:100%; height:100%; inset:0; object-fit:contain }
.stage span { position:absolute; bottom:6px; left:50%; transform:translateX(-50%); background:white; font-size:12px; padding:6px 12px; border-radius:18px; width:max-content; max-width:100% }
.stage span button { color:#b3205a; font-weight:bold }
.tools { display:flex; flex-direction:column; padding:24px; gap:20px }
.overview { justify-content:space-between }
.overview strong { font-size:20px }
.overview small { display:block; font-size:13px; color:var(--muted); margin-top:4px }
.room .overview .primary { background:#30182e; color:white; padding:0 18px; height:44px; border-radius:28px; font-size:14px }
.primary :deep(svg) { color:#ffb2da; width:18px }
.tabs {
  --start: black;
  --end: black;
  overflow-x:auto; flex:none; gap:6px; scrollbar-width:none;
  -webkit-mask-image:linear-gradient(to right,var(--start),black 14px,black calc(100% - 14px),var(--end));
  mask-image:linear-gradient(to right,var(--start),black 14px,black calc(100% - 14px),var(--end))
}
.tabs.left { --start:transparent }
.tabs.right { --end:transparent }
.tabs button { min-width:54px; min-height:44px; white-space:nowrap }
.tabs button,.makeup button { flex:none; padding:10px 12px; border-radius:24px; font-size:14px }
.tabs button[aria-pressed=true],.makeup button[aria-pressed=true] { background:#ffd9ec; font-weight:600 }
.picker { overflow:auto; min-height:0; overscroll-behavior:contain }
.room-pieces,.bases { display:grid; grid-template-columns:repeat(auto-fill,minmax(118px,1fr)); gap:12px }
.room-pieces button,.bases button { position:relative; min-width:0; border-radius:18px; border:2px solid transparent; background:#eeedf3; padding:10px; font-size:13px; transition:background .18s,border-color .18s }
.picker button[aria-pressed=true] { border-color:#e566a1; background:#fff1f8 }
.room-pieces button[aria-pressed=true]::after,.bases button[aria-pressed=true]::after {
  content:'✓'; position:absolute; right:5px; top:5px; background:#bc346e; color:white; border-radius:50%; width:20px; line-height:20px
}
.room-pieces :deep(.photo),.picker b { display:block; width:100%; height:auto; aspect-ratio:1; object-fit:contain;  margin-bottom:8px }
.portrait { overflow:hidden; border-radius:50%; aspect-ratio:1; margin:0 auto 8px; max-width:100px }
.portrait :deep(img) { width:100%; height:100%; object-fit:cover; object-position:center top; transform:scale(1.9); transform-origin:50% 16% }
.room-pieces button { display:flex; flex-direction:column; justify-content:center; align-items:stretch }
.room-pieces :deep(.photo) { object-fit:contain; flex:none; max-height:114px }
.picker b { display:grid; place-items:center; font-size:30px; color:#88355f }
.room-pieces .piece-name {
  display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical;
  overflow:hidden; overflow-wrap:anywhere; height:2.7em; line-height:1.35
}
.room-pieces :deep(img) { filter:drop-shadow(0 1px 2px #40213e26) }
.bases { grid-template-columns:repeat(3,minmax(0,1fr)) }
.makeup > div { margin-bottom:12px }
.makeup strong { display:block; margin:6px }
.room-form .primary { background:#30182e; color:white; border-radius:24px; min-height:44px; justify-content:center }
.room-form [role=alert] { color:#a02d5b; font-size:14px }
.room-form label { display:block; margin-top:6px }
.room-form summary { cursor:pointer }
@media(max-width:1050px) {
  .tools { padding:14px; gap:10px }
  .room-pieces { grid-template-columns:repeat(3,minmax(0,1fr)) }
}
@media(max-width:880px) and (orientation:portrait), (max-width:540px) {
  .room { padding:0 10px max(8px,env(safe-area-inset-bottom)); gap:6px }
  .room > header { padding-top:env(safe-area-inset-top); height:52px }
  .room > header h1 { font-size:18px }
  .studio { grid-template-columns:100%; grid-template-rows:minmax(0,1fr) clamp(210px,40vh,390px); gap:8px }
  .stage,.tools { border-radius:20px }
  .tools { padding:10px; gap:6px }
  .overview strong { font-size:15px }
  .overview small { font-size:11px }
  .room .overview .primary { height:38px; padding:0 14px }
  .tabs button,.makeup button { padding:9px 10px; font-size:13px }
  .room-pieces { grid-template-columns:repeat(4,minmax(0,1fr)); gap:6px }
  .room-pieces :deep(.photo) { max-height:74px }
  .room-pieces button,.bases button { font-size:12px; padding:5px; border-radius:12px }
}
@media(max-width:700px) { .room { left:0 } }
@media(max-height:620px) and (orientation:portrait) {
  .room-pieces :deep(.photo),.picker b { max-height:50px; margin-bottom:4px }
}
@media(max-height:500px) and (orientation:landscape) {
  .room { padding:4px 10px; gap:4px }
  .tools { padding:8px; gap:4px }
  .overview strong { font-size:15px }
  .overview small { font-size:11px }
  .room-pieces button { padding:5px }
}
</style>
