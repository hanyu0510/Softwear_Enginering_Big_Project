<script setup>
import { computed, ref, onScopeDispose, nextTick, watch } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import {
  fetchRecommendation,
  fetchRecommendationInventory,
  findSavedRecommendation,
  write,
} from '../api/recommendation'
import { saveOutfit } from '../api/savedOutfits'
import { session } from '../api/session'
import { fetchWishlist } from '../api/wardrobe'
import { adjustRecommendation, recommendationDraft } from '../composables/useRecommendationDraft'
import {
  hasMatchingRecommendationRequest,
  isRecommendationBusy,
  isRecommendationUnresolved,
  knownRecommendationConditions,
  recommendationOperations,
  recoverRecommendation,
  startRecommendation,
} from '../composables/useRecommendationOperations'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import { pageNumber } from '../router/profile'
import { historyResultQuery, recommendationBack, recommendationItemLocation } from '../router/recommendation'
import {
  recommendationItemKey,
  recommendationLockLimit,
} from '../recommendationConditions'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import VisualizationPreview from './VisualizationPreview.vue'
import { fetchCurrentVisualizations } from '../api/outfitVisualization'
import { unavailable } from '../visualization'
import AppSheet from './AppSheet.vue'
import RecommendationPixel from './RecommendationPixel.vue'
import RecommendationOperationStatus from './RecommendationOperationStatus.vue'
import RecommendationFeedback from './RecommendationFeedback.vue'
import AppImage from './AppImage.vue'
import { lookTitle } from '../outfitIdeas'
import { outfitSlots, gridPosition, pieceRank } from '../outfitSlots'
import StatusPanel from './StatusPanel.vue'

const route = useRoute()
const id = route.params.id
const router = useRouter()
const detail = useRequest((signal) => fetchRecommendation(id, signal))
const inventory = useRequest((signal, items) => fetchRecommendationInventory(items, signal))
const wishes = useRequest(fetchWishlist)
const saved = useRequest((signal) => findSavedRecommendation(id, signal))
const audit = useRequest(async (signal) => {
  const result = await fetchRecommendation(id, signal)
  const owned = await fetchRecommendationInventory(result.items, signal)
  return { result, owned }
})
const saving = useRequest((signal, body) => write((request) => saveOutfit(body, request), signal))
const regenerationAudit = useRequest((signal) => fetchRecommendation(id, signal))
const result = detail.data
const previews = useRequest((signal, plan) => fetchCurrentVisualizations(plan, signal))
const effects = previews.data
const canPreview = computed(() => !unavailable(result.value, 'OUTFIT_COLLAGE'))
function readPreviews() {
  previews.cancel()
  if (canPreview.value) previews.run(result.value)
}
watch(() => [result.value?.id, result.value?.recommendationVersion, canPreview.value].join('/'), readPreviews)
watch(
  result,
  async (value) => {
    if (value && roomReturn) {
      await nextTick()
      requestAnimationFrame(() => window.scrollTo(0, roomReturn.top))
    } else if (value && matchMedia('(max-width:880px)').matches) {
      await nextTick()
      document.querySelector('.recommendation-result-screen')?.scrollIntoView({ block: 'start' })
    }
  },
  { once: true },
)
const items = computed(() => result.value?.items || [])
const hasPixel = computed(() => items.value.some(item => item.pixelId))
const showPixel = computed(() => hasPixel.value && items.value.every(
  item => item.pixelId && item.available === true && item.source === 'owned',
))
const containsWish = computed(() => items.value.some((item) => item.source === 'wish'))

const wishById = computed(() => new Map(wishes.data.value?.list.map((wish) => [wish.id, wish]) || []))
const savedOutfit = saved.data
const showSave = ref(false)
const checking = ref(false)
const checkingRegeneration = ref(false)
const uncertain = ref(false)
const saveError = ref('')
const name = ref('')
const confirmed = ref(null)
const operations = computed(() => recommendationOperations(id))
const regenerationBusy = computed(() => operations.value.some(isRecommendationBusy))
const priorLocks =
  operations.value.find(isRecommendationUnresolved)?.body.locked_items ||
  (recommendationDraft.resultId === id ? recommendationDraft.locks : [])
const previousRoom = history.state?.fittingReturn
const roomReturn = previousRoom?.viewer === session.viewerVersion && previousRoom.id === id ? previousRoom : null
const backLocks = history.state?.lockViewer === session.viewerVersion ? history.state?.lookLocks : null
const lockedKeys = ref(backLocks || roomReturn?.locks || priorLocks.map(recommendationItemKey))
// A popstate navigation has already changed the active history entry. Record
// lock edits as they happen, so going back cannot overwrite another look.
watch(lockedKeys, locks => {
  history.replaceState({ ...history.state, lookLocks:[...locks], lockViewer:session.viewerVersion }, '')
}, { deep:true, flush:'sync' })
onBeforeRouteLeave(to => {
  if (history.state?.current !== route.fullPath) return
  if (to.path === '/outfit/fitting-room') history.replaceState({ ...history.state, fittingReturn: {
    viewer: session.viewerVersion, id, locks: [...lockedKeys.value], top: window.scrollY,
  } }, '')
})
const regenerateError = ref('')
let active = true
onScopeDispose(() => {
  active = false
})

function itemName(item) {
  return item.name || '未命名单品'
}
function category(item) {
  if (item.source === 'owned') return inventory.data.value?.byId.get(item.id)?.category
  return wishById.value.get(item.id)?.snapshot?.category
}
function itemLocation(item) {
  if (item.available !== true) return null
  if (item.source === 'owned') return recommendationItemLocation(route, item.id)
  const wish = wishById.value.get(item.id)
  return wish?.available && wish.source_item_id
    ? recommendationItemLocation(route, wish.source_item_id)
    : null
}
const accessibleId = computed(() => detail.failure.value?.status !== 404)
const hasConfirmed = computed(() => inventory.data.value?.hasConfirmed)
const emptyTitle = computed(() =>
  hasConfirmed.value === false
    ? '还没有可用衣物'
    : hasConfirmed.value
      ? '当前衣物暂时无法组成搭配'
      : '本次未生成搭配',
)
const emptyMessage = computed(() =>
  hasConfirmed.value === false
    ? '先添加并确认衣物，再来生成搭配。'
    : hasConfirmed.value
      ? '可以补充不同类别的衣物，或调整搭配需求。'
      : '可以重试读取衣橱，或返回调整需求。',
)
const warnings = computed(() => result.value?.warnings || [])
const missingCityNotice = (line) => line.startsWith('未确定当前城市')
const failedWeatherNotice = (line) => line.startsWith('未获取天气')
const unavailableWeatherNotice = (line) =>
  line.startsWith('天气暂不可用') || line.startsWith('天气服务暂不可用')
const weatherLine = computed(() => {
  const w = result.value?.weather
  if (!w) return result.value?.destinationCity?.cityName || ''
  if (w.source === 'manual') return w.condition
  return [w.cityName,w.condition, w.temperatureMinC != null ? w.temperatureMinC + '–' + w.temperatureMaxC + '°C' : ''].filter(Boolean).join(' · ')
})
// Weather notices are shown together so the result does not repeat the same status.
const notes = computed(() => [
  ...new Set(
    warnings.value
      .filter(line => !missingCityNotice(line) && !line.includes('Qwen'))
      .filter(
        (line) =>
          items.value.length || hasConfirmed.value === false || line !== '当前衣橱没有已确认且可用的单品',
      )
      .map(line => failedWeatherNotice(line) || unavailableWeatherNotice(line) ? '暂时没有天气数据，这套搭配未参考预报。' : line),
  ),
])
const reasonText = computed(() => {
  const value = result.value?.reason
  if (typeof value !== 'string') return ''
  const text = value.trim()
  if (/^[{[]/.test(text)) {
    try {
      const parsed = JSON.parse(text)
      return typeof parsed?.reason === 'string' ? parsed.reason : ''
    } catch { /* Treat non-JSON prose as ordinary text. */ }
  }
  return text
})
const lookName = computed(() => lookTitle(result.value))
const priorId = history.state?.lookViewer === session.viewerVersion && history.state?.priorLook
const previousLink = priorId ? {path: '/outfit/results/' + encodeURIComponent(priorId), query: route.query} : null
function goPrevious() {
  if (history.state?.back === router.resolve(previousLink).fullPath) router.back()
  else router.push(previousLink)
}

function planFor(entries, owned) {
  const included = []
  const excluded = []
  const seen = new Set()
  let nonOwned = false
  for (const [index, item] of entries.entries()) {
    let why = ''
    if (item.source !== 'owned') {
      nonOwned = true
      why = '非本人拥有'
    } else if (item.available !== true || !owned.byId.has(item.id)) why = '衣物已失效或未确认'
    else if (seen.has(item.id)) why = '重复单品'
    if (why) excluded.push({ item, why, index })
    else {
      seen.add(item.id)
      included.push(item)
    }
  }
  return { included, excluded, count: entries.length, nonOwned }
}

const currentPlan = computed(() => (inventory.data.value ? planFor(items.value, inventory.data.value) : null))
const cannotSave = computed(() => {
  if (containsWish.value)
    return '这套搭配包含心愿衣物，暂不能直接保存。保存整套搭配需要每件单品都在你的衣橱中。'
  if (!currentPlan.value) return '暂时无法核对衣物，请重试。'
  if (currentPlan.value.nonOwned) return '此推荐含非本人拥有的单品，不能保存。'
  if (currentPlan.value.included.length < 2) return '至少需要两件本人可用衣物才能保存。'
  if (currentPlan.value.included.length > 8) return '一次最多保存八件衣物。'
  return ''
})

async function load() {
  const value = await detail.run()
  if (!value) return
  const reads = [inventory.run(value.items), saved.run()]
  if (value.items.some((item) => item.source === 'wish' && item.available === true)) reads.push(wishes.run())
  await Promise.all(reads)
}
load()

function adjust() {
  if (!result.value) return
  if (
    route.query.from === 'history' &&
    result.value.id !== recommendationDraft.resultId &&
    !knownRecommendationConditions(result.value.id)
  ) {
    notify('请重新选择城市、日期和衣物来源。')
  }
  adjustRecommendation(result.value)
}

async function review(error = saveError) {
  const snapshot = await audit.run()
  if (!snapshot) {
    error.value = audit.error.value || '暂时无法核对衣物，请重试。'
    return null
  }
  result.value = snapshot.result
  inventory.data.value = snapshot.owned
  inventory.error.value = ''
  return planFor(snapshot.result.items, snapshot.owned)
}

async function openSave() {
  if (
    checking.value ||
    checkingRegeneration.value ||
    regenerationBusy.value ||
    saving.busy.value ||
    uncertain.value
  )
    return
  checking.value = true
  saveError.value = ''
  try {
    const plan = await review()
    if (!plan || cannotSave.value) return
    if ((await saved.run()) || saved.error.value || !active) return
    name.value ||= lookName.value
    confirmed.value = plan
    showSave.value = true
  } finally {
    checking.value = false
  }
}

function signature(plan) {
  return JSON.stringify([
    plan.count,
    plan.included.map((item) => item.id),
    plan.excluded.map((part) => [part.index, part.item.id, part.why]),
  ])
}

async function save() {
  if (!showSave.value || checking.value || saving.busy.value || uncertain.value) return
  const title = name.value.trim()
  if (!title || Array.from(title).length > 120) {
    saveError.value = '请填写 1–120 字的穿搭名称。'
    return
  }
  checking.value = true
  saveError.value = ''
  try {
    const next = await review()
    if (!next) return
    if (signature(next) !== signature(confirmed.value)) {
      confirmed.value = next
      saveError.value = '衣物状态已变化。请核对本次可保存的单品后重新确认。'
      return
    }
    if (cannotSave.value || (await saved.run()) || saved.error.value || !active) {
      if (savedOutfit.value) showSave.value = false
      return
    }
    const scene = result.value.parsed?.scene
    const sceneTags = session.dictionary?.occasions?.some((entry) => entry.value === scene) ? [scene] : []
    const outfit = await saving.run({
      name: title,
      itemIds: next.included.map((item) => item.id),
      sceneTags,
      sourceType: 'recommendation',
      sourceId: id,
    })
    if (!active) return
    if (outfit) {
      savedOutfit.value = outfit
      showSave.value = false
      notify('穿搭已保存')
    } else if (saving.failure.value?.kind === 'uncertain') {
      uncertain.value = true
    } else {
      saveError.value = saving.error.value
      if (saving.failure.value?.status === 404) {
        const updated = await review()
        if (updated) {
          confirmed.value = updated
          saveError.value += ' 衣物状态已重新核对，请查看最新清单。'
        }
      }
    }
  } finally {
    checking.value = false
  }
}

async function checkSaved() {
  if (checking.value || saved.busy.value) return
  if (await saved.run()) {
    uncertain.value = false
    showSave.value = false
    return
  }
  if (!saved.error.value) saveError.value = '目前未找到对应套装，可从已保存穿搭再次核对。'
}

const archiveKey = 'yida.slots.' + session.user?.id + '.' + id
function readSlots() {
  try {
    return new Map(JSON.parse(sessionStorage.getItem(archiveKey) || '[]'))
  } catch {
    return new Map()
  }
}
const previous = readSlots()
if (!roomReturn && !backLocks && !lockedKeys.value.length) lockedKeys.value = [...previous.keys()]
// Refreshing an open visualization must preserve the locks of this recommendation only.
const restoredDrawer = window.history.state?.yidaDrawer
if (!roomReturn && session.user?.id && restoredDrawer?.owner === session.user.id && restoredDrawer.rec === id &&
    Array.isArray(restoredDrawer.locks) && !operations.value.some(isRecommendationUnresolved)) {
  lockedKeys.value = restoredDrawer.locks.slice(0, recommendationLockLimit)
}
const slots = computed(() =>
  outfitSlots([...items.value].sort((a, b) =>
    pieceRank(a.category || category(a)) - pieceRank(b.category || category(b))
  ).map(recommendationItemKey), [...previous.keys()], previous),
)
const size = computed(() => Math.max(items.value.length, ...[...slots.value.values()].map((v) => v + 1)))
function togglePiece(item) {
  if (checking.value || regenerationBusy.value || checkingRegeneration.value) return
  const key = recommendationItemKey(item)
  if (lockedKeys.value.includes(key)) lockedKeys.value = lockedKeys.value.filter((k) => k !== key)
  else if (lockedKeys.value.length < recommendationLockLimit) lockedKeys.value.push(key)
  else notify('最多锁定 ' + recommendationLockLimit + ' 件单品')
}
function validLocks(entries) {
  return entries.filter((item) => item.available === true && ['owned', 'wish'].includes(item.source))
}

const availableLocks = computed(() => validLocks(items.value))
const chosenLocks = computed(() =>
  availableLocks.value.filter((item) => lockedKeys.value.includes(recommendationItemKey(item))),
)
const regenerationBody = computed(() => ({
  locked_items: chosenLocks.value.map(({ source, id }) => ({ source, id })),
}))
const sameRegenerationPending = computed(() => hasMatchingRecommendationRequest(id, regenerationBody.value))

function removeInvalidLocks(entries) {
  const valid = new Set(validLocks(entries).map(recommendationItemKey))
  const remaining = lockedKeys.value.filter((key) => valid.has(key))
  if (remaining.length === lockedKeys.value.length) return false
  lockedKeys.value = remaining
  return true
}

async function reviewRegeneration() {
  const fresh = await regenerationAudit.run()
  if (!fresh) {
    regenerateError.value = regenerationAudit.error.value || '暂时无法核对可保留的单品。'
    return null
  }
  result.value = fresh
  return fresh
}

async function regenerate() {
  if (
    checking.value ||
    checkingRegeneration.value ||
    regenerationBusy.value ||
    sameRegenerationPending.value
  )
    return
  if (!session.user?.id) {
    regenerateError.value = '暂时无法确认当前账号，请重新加载资料后再试。'
    return
  }
  checkingRegeneration.value = true
  regenerateError.value = ''
  try {
    const next = await reviewRegeneration()
    if (!active || !next) return
    if (removeInvalidLocks(next.items)) {
      regenerateError.value = '有锁定衣物已失效。请重新确认要保留的单品。'
      return
    }
    const generated = await startRecommendation(regenerationBody.value, {
      originId: id,
      lockNames: chosenLocks.value.map((item) => item.name),
      lockCategories: chosenLocks.value.map((item) => item.category),
    })
    if (active && generated) await openRegenerationResult(generated)
  } finally {
    checkingRegeneration.value = false
  }
}

function regenerationLink(operation) {
  if (!operation.resultId) return undefined
  return {
    path: '/outfit/results/' + encodeURIComponent(operation.resultId),
    state: { priorLook: id, lookViewer: session.viewerVersion },
    query: route.query.from === 'history' ? historyResultQuery(pageNumber(route.query.historyPage)) : {},
  }
}

function rememberRegeneration(operation) {
  if (recommendationDraft.resultId !== id) return
  recommendationDraft.resultId = operation.resultId
  recommendationDraft.locks = operation.body.locked_items.map((item, index) => ({
    ...item,
    name: operation.lockNames[index],
    category: operation.lockCategories?.[index],
    thumb: items.value.find((x) => recommendationItemKey(x) === recommendationItemKey(item))?.imageUrl,
  }))
}

// Bridge the route remount with pixels from the visible, authorized images only.
// Do not retain blob URLs, intercept input, or delay navigation and network requests.
function holdPieces(operation) {
  const host = document.querySelector('.yida')
  if (!host || matchMedia('(prefers-reduced-motion:reduce)').matches) return
  const held = []
  const keys = operation.body.locked_items.map(recommendationItemKey)
  for (const img of host.querySelectorAll('.look-board figure img')) {
    if (!keys.includes(img.closest('figure').dataset.piece) || !img.naturalWidth) continue
    const rect = img.getBoundingClientRect()
    if (rect.bottom < 0 || rect.top > innerHeight || !rect.width || !rect.height) continue
    const ratio = Math.min(rect.width / img.naturalWidth, rect.height / img.naturalHeight)
    const w = img.naturalWidth * ratio,
      h = img.naturalHeight * ratio
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(w * devicePixelRatio)
    canvas.height = Math.round(h * devicePixelRatio)
    const context = canvas.getContext('2d')
    if (!context) continue
    context.drawImage(img, 0, 0, canvas.width, canvas.height)
    canvas.setAttribute('aria-hidden', 'true')
    Object.assign(canvas.style, {
      position: 'fixed',
      pointerEvents: 'none',
      zIndex: 4,
      width: w + 'px',
      height: h + 'px',
      left: rect.left + (rect.width - w) / 2 + 'px',
      top: rect.top + (rect.height - h) / 2 + 'px',
    })
    held.push(canvas)
  }
  if (!held.length) return
  host.append(...held)
  const viewer = session.viewerVersion
  const started = performance.now()
  const target = regenerationLink(operation).path
  function release(now) {
    if (
      now - started > 420 ||
      viewer !== session.viewerVersion ||
      ![target, '/outfit/results/' + id].includes(route.path) ||
      !host.isConnected
    ) {
      held.forEach((el) => el.remove())
      return
    }
    for (const el of held) el.style.opacity = String(Math.min(1, (420 - now + started) / 120))
    requestAnimationFrame(release)
  }
  requestAnimationFrame(release)
}

async function openRegenerationResult(operation) {
  holdPieces(operation)
  try {
    const kept = operation.body.locked_items.map(recommendationItemKey)
    sessionStorage.setItem(
      'yida.slots.' + session.user?.id + '.' + operation.resultId,
      JSON.stringify([...slots.value].filter(([key]) => kept.includes(key))),
    )
  } catch {}
  rememberRegeneration(operation)
  await router.push(regenerationLink(operation))
}

async function recoverRegeneration(key) {
  if (checking.value || checkingRegeneration.value || regenerationBusy.value) return
  const recovered = await recoverRecommendation(key)
  if (active && recovered) await openRegenerationResult(recovered)
}
</script>

<template>
  <section class="screen recommendation-result-screen" :class="{ regenerating: regenerationBusy }">
    <header v-if="result && !detail.error.value" class="look-header">
      <h2 class="wrap">{{ lookName }}</h2>
      <div class="style-labels" v-if="result.styleAnalysis?.labels?.length || weatherLine">
        <span v-for="tag in result.styleAnalysis?.labels" :key="tag">{{ tag }}</span>
        <span v-if="weatherLine" class="weather-label">{{ weatherLine }}</span>
      </div>
    </header>
    <StatusPanel v-if="detail.busy.value" loading title="正在读取推荐结果" />
    <StatusPanel v-else-if="detail.error.value && !accessibleId" title="推荐结果不存在或不可访问">
      <RouterLink :to="recommendationBack(route)" class="button secondary">{{
        route.query.from === 'history' ? '返回推荐历史' : '返回推荐'
      }}</RouterLink>
    </StatusPanel>
    <StatusPanel
      v-else-if="detail.error.value"
      error
      retry
      title="推荐结果加载失败"
      :message="detail.error.value"
      @retry="load"
    />
    <div v-else-if="result" class="result-layout">
      <div class="stack">
        <template v-if="items.length">
          <div class="effect-layout" :class="{ paired: showPixel }">
            <RecommendationPixel v-if="showPixel" :key="items.map(i => i.pixelId).join(',')" :result="result" />
            <section class="collage" aria-label="单品拼贴">
              <header>
                <strong>单品拼贴</strong>
                <VisualizationPreview v-if="canPreview && effects" mode="OUTFIT_COLLAGE" :result="result"
                  :existing="effects.list.find(item => item.style === 'OUTFIT_COLLAGE')" />
              </header>
              <div
                class="look-board"
                :data-size="size"
                :style="{ '--rows': Math.ceil(size / (size > 6 ? 3 : 2)) }"
              >
                <figure
                  v-for="item in items"
                  :data-piece="recommendationItemKey(item)"
                  :data-rank="pieceRank(item.category || category(item))"
                  :key="recommendationItemKey(item)"
                  :style="gridPosition(slots.get(recommendationItemKey(item)), size)"
                  :class="{ fixed: previous.has(recommendationItemKey(item)) }"
                >
                  <RouterLink v-if="itemLocation(item)" class="piece-open" :to="itemLocation(item)"
                    :aria-label="'查看 ' + itemName(item) + ' 的详情'" :title="itemName(item)">
                    <AppImage :path="item.imageUrl" :alt="itemName(item)" eager />
                    <span>{{ itemName(item) }}</span>
                  </RouterLink>
                  <AppImage v-else-if="item.available" :path="item.imageUrl" :alt="itemName(item)" eager />
                  <span v-else class="meta">单品已失效</span>
                  <small v-if="item.source === 'wish'">心愿</small>
                  <button
                    v-if="item.available && ['owned', 'wish'].includes(item.source)"
                    type="button"
                    class="piece-lock"
                    :aria-pressed="lockedKeys.includes(recommendationItemKey(item))"
                    :aria-label="(lockedKeys.includes(recommendationItemKey(item)) ? '解锁 ' : '锁定 ') + itemName(item)"
                    :title="(lockedKeys.includes(recommendationItemKey(item)) ? '解锁 ' : '锁定 ') + itemName(item)"
                    :disabled="checking || regenerationBusy || checkingRegeneration"
                    @click="togglePiece(item)"
                  >
                    <span class="lock-badge">
                      <AppIcon :name="lockedKeys.includes(recommendationItemKey(item)) ? 'lock' : 'unlock'" />
                    </span>
                  </button>
                </figure>
              </div>
            </section>
          </div>
          <div v-if="regenerationBusy" class="requesting overlay-progress" role="status">
            <AppIcon name="hanger" />正在重新搭配
          </div>
          <p v-if="hasPixel && !showPixel" class="meta" role="status">
            部分单品已失效或没有对应的像素素材，暂时无法完整试穿。
          </p>
          <p v-if="wishes.error.value" class="meta" role="status">
            暂时无法读取心愿单品详情。<button class="text-button" @click="wishes.run()">重试</button>
          </p>
        </template>
        <StatusPanel
          v-else
          :loading="inventory.busy.value"
          :title="inventory.busy.value ? '正在核对衣橱' : emptyTitle"
          :message="inventory.busy.value ? '' : emptyMessage"
        >
          <RouterLink to="/wardrobe" class="button secondary">返回衣橱</RouterLink>
        </StatusPanel>
        <StatusPanel
          v-if="inventory.error.value"
          error
          retry
          title="衣橱暂未核对"
          :message="inventory.error.value"
          @retry="inventory.run(items)"
        />
      </div>
      <div class="result-meta">
        <section v-if="reasonText" class="story">
          <h3><AppIcon name="sparkle"/> 搭配灵感</h3>
          <p class="wrap">{{ reasonText }}</p>
          <p v-if="result.local_tips?.length" class="styling-tip wrap"><strong>穿搭小心思</strong>{{ result.local_tips.join(' ') }}</p>
        </section>
        <div v-if="items.length" class="lock-help" aria-live="polite">
          <span v-if="chosenLocks.length">已锁定 {{ chosenLocks.length }} 件 · {{ chosenLocks.map(itemName).join('、') }}</span>
          <span v-else>点图片看详情，点锁保留单品</span>
          <RouterLink to="/outfit" class="text-button edit-look" @click="adjust">修改条件</RouterLink>
        </div>
        <div v-if="items.length" class="look-actions">
          <button v-if="previousLink" class="button secondary" type="button"
            :disabled="checkingRegeneration || regenerationBusy || checking" @click="goPrevious">上一套</button>
          <button type="button" class="button secondary"
            :disabled="checking || checkingRegeneration || regenerationBusy || sameRegenerationPending"
            @click="regenerate">{{ checkingRegeneration || regenerationBusy ? '搭配中…' : chosenLocks.length ? '保留' + chosenLocks.length + '件换一套' : '换一套' }}</button>
          <RouterLink
            v-if="savedOutfit"
            :to="'/wardrobe/outfits/' + encodeURIComponent(savedOutfit.id)"
            class="button primary"
            >已保存 · 查看</RouterLink
          >
          <AppButton v-else
              :busy="checking"
              :disabled="
                checkingRegeneration ||
                regenerationBusy ||
                !!cannotSave ||
                saved.busy.value ||
                !!saved.error.value ||
                inventory.busy.value ||
                uncertain
              "
              @click="openSave"
              >保存穿搭</AppButton
            >
        </div>
        <div class="result-actions stack">
          <p v-if="regenerateError" class="notice is-error" role="alert">{{ regenerateError }}</p>
          <template v-if="!savedOutfit && items.length">
            <p v-if="saved.error.value" class="notice is-error wrap" role="alert">
              {{ saved.error.value }}
              <button type="button" class="text-button" @click="saved.run()">重新核对套装</button>
            </p>
            <p
              v-if="containsWish || (!inventory.busy.value && currentPlan && cannotSave)"
              class="body-small muted"
            >
              {{ cannotSave }}
            </p>
            <RouterLink
              v-if="!containsWish && currentPlan && cannotSave && currentPlan.included.length < 2"
              to="/wardrobe"
              class="button secondary"
              >返回衣橱</RouterLink
            >
            <RouterLink v-if="containsWish" to="/wardrobe/wishlist" class="button secondary"
              >前往心愿衣橱</RouterLink
            >
          </template>
          <p v-if="saveError && !showSave" class="notice is-error wrap" role="alert">{{ saveError }}</p>
          <div v-if="uncertain && !showSave" class="notice stack">
            <p>暂时无法确认是否已保存，请先核对已保存穿搭。</p>
            <AppButton variant="secondary" :busy="saved.busy.value" @click="checkSaved"
              >核对保存结果</AppButton
            >
            <RouterLink to="/wardrobe/outfits" class="button secondary">已保存 · 查看</RouterLink>
          </div>
          <RecommendationOperationStatus
            v-for="operation in operations.filter(o => o.status !== 'success')"
            :key="operation.key"
            :operation="operation"
            :result-link="regenerationLink(operation)"
            :recovery-busy="checking || checkingRegeneration || regenerationBusy"
            @recover="recoverRegeneration"
            @view="rememberRegeneration"
          />
          <RouterLink v-if="!items.length" to="/outfit" class="button secondary" @click="adjust">修改推荐条件</RouterLink>
        </div>
        <VisualizationPreview v-if="canPreview && effects" mode="REALISTIC_MODEL" :result="result"
          :existing="effects.list.find(item => item.style === 'REALISTIC_MODEL')"
          :enabled="effects.realisticEnabled" />
        <p v-else-if="canPreview && previews.error.value" class="notice" role="status">
          暂时无法读取穿搭效果图。<button class="text-button" @click="readPreviews">重试</button>
        </p>
        <section v-if="notes.length" aria-label="推荐提示">
          <h2 class="section-title">推荐提示</h2>
          <ul class="result-notes">
            <li v-for="(line, index) in notes" :key="index">{{ line }}</li>
          </ul>
        </section>
        <RecommendationFeedback :id="id" />
      </div>
    </div>
    <AppSheet v-model="showSave" title="保存穿搭" :locked="checking">
      <form class="stack" novalidate @submit.prevent="save">
        <div class="field">
          <label for="recommend-outfit-name">穿搭名称</label>
          <input
            id="recommend-outfit-name"
            v-model="name"
            class="control"
            maxlength="120"
            :disabled="checking"
            autofocus
          />
        </div>
        <template v-if="confirmed">
          <p class="body-small">
            原推荐 {{ confirmed.count }} 件 · 本次保存 {{ confirmed.included.length }} 件
          </p>
          <p v-if="confirmed.excluded.length" class="notice">部分单品会排除，当前搭配可能不再完整。</p>
          <ul v-if="confirmed.excluded.length" class="recommend-items" aria-label="本次排除的单品">
            <li v-for="part in confirmed.excluded" :key="part.index">
              <span class="wrap">{{ itemName(part.item) }}</span
              ><span class="meta">{{ part.why }}</span>
            </li>
          </ul>
          <ol v-if="confirmed.included.length" class="recommend-items" aria-label="本次保存的单品">
            <li v-for="item in confirmed.included" :key="item.id">{{ itemName(item) }}</li>
          </ol>
        </template>
        <p v-if="cannotSave" class="body-small muted">{{ cannotSave }}</p>
        <p v-if="saveError || saved.error.value" class="notice is-error wrap" role="alert">
          {{ saveError || saved.error.value }}
        </p>
        <div v-if="uncertain" class="notice stack">
          <p>暂时无法确认是否已保存，请先核对已保存穿搭。没有自动重试。</p>
          <AppButton variant="secondary" :busy="saved.busy.value" @click="checkSaved">核对保存结果</AppButton>
          <RouterLink to="/wardrobe/outfits" class="button secondary">已保存 · 查看</RouterLink>
        </div>
        <div class="actions">
          <AppButton variant="secondary" :disabled="checking" @click="showSave = false">取消</AppButton>
          <AppButton v-if="!uncertain" type="submit" :busy="checking" :disabled="!!cannotSave">
            {{
              confirmed?.excluded.length ? '确认保存剩余 ' + confirmed.included.length + ' 件' : '确认保存'
            }}
          </AppButton>
        </div>
      </form>
    </AppSheet>
  </section>
</template>

<style scoped>
.style-labels { display:flex; gap:6px; flex-wrap:wrap; margin:8px 0 }
.effect-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  min-width: 0;
  container-type: inline-size;
}
.effect-layout.paired { grid-template-columns: repeat(2, minmax(0,1fr)) }
.effect-layout > .pixel-preview, .collage, .effect-layout > :deep(.effect:not(.compact)) {
  height: clamp(320px, 41dvh, 478px);
}
.result-meta > :deep(.model:not(.compact)) { height:420px }
.collage {
  display:grid; grid-template-rows:auto minmax(0,1fr); gap:8px;
  min-width:0; padding:10px; border-radius:20px; background:var(--paper);
}
.collage header {
  display:flex; align-items:center; justify-content:space-between; min-height:28px;
  padding:0 4px; gap:4px;
}
.collage .look-board { height:100%; min-height:0; padding:0; gap:7px }
.collage .look-board figure { border-radius:13px }
.collage .look-board .piece-lock {
  position:absolute; right:0; bottom:0; width:44px; height:44px; padding:0; border:0;
  border-radius:50%; background:transparent; display:grid; place-items:center; cursor:pointer;
}
.collage .look-board .piece-lock:focus-visible { outline:3px solid var(--ink); outline-offset:-3px }
.collage figure:has(.piece-lock[aria-pressed=true])::after {
  content:''; position:absolute; inset:0; border:3px solid #d24c97; border-radius:inherit; pointer-events:none;
}
.piece-lock[aria-pressed=true] .icon { fill:white }
.piece-open { position:absolute; inset:0; display:block; border-radius:inherit }
.piece-open:focus-visible { outline-offset:-4px }
.piece-open span { position:absolute; top:0; left:0; right:0; padding:6px; color:white; background:#210b1dc9;
  font-size:14px; line-height:1.4; text-align:center; opacity:0; transition:opacity .15s }
.piece-open:focus-visible span { opacity:1 }
@media (hover:hover) { .piece-open:hover span { opacity:1 } }

.lock-badge {
  display:grid; place-items:center; width:32px; height:32px; border-radius:50%;
  margin:5px; background:var(--paper); color:var(--ink);
}
.lock-badge .icon { width:17px; height:17px }
.piece-lock[aria-pressed=true] .lock-badge { background:#991451; color:white }
@media (hover:hover) {
  .piece-lock[aria-pressed=false]:hover .lock-badge { background:var(--oat) }
}
@container (max-width: 515px) {
  .effect-layout.paired > .pixel-preview, .effect-layout.paired > .collage {
    height:clamp(260px, 77cqw, 360px); padding:8px; border-radius:15px;
  }
  .effect-layout.paired .collage { padding:6px; gap:4px }
  .collage .look-board { gap:4px }
  .collage .look-board figure { border-radius:9px }
  .lock-badge { width:29px; height:29px; margin:3px; background:#f4f3f8ed }
  .lock-badge .icon { width:14px; height:14px }
  .effect-layout.paired :deep(.pixel-preview .button) { padding-inline:10px; font-size:12px; min-height:34px }
  .effect-layout.paired :deep(.pixel-heading), .collage header, .effect-layout.paired :deep(.effect-title) { font-size:14px }
}
@media(max-width: 600px) {
  .effect-layout.paired { grid-template-columns: minmax(0,1fr); gap:10px }
  .effect-layout.paired > .pixel-preview { height:clamp(320px,44dvh,400px) }
  .effect-layout.paired > .collage { height:auto; padding:10px }
  .collage .look-board { display:flex; overflow-x:auto; border-radius:0; gap:6px; scroll-snap-type:x proximity }
  .collage .look-board figure { flex:1 0 86px; height:116px; scroll-snap-align:start }
  .effect-layout.paired :deep(.pixel-preview .button) { font-size:14px; min-height:40px }
}
</style>
