<script setup>
import { computed, ref, onScopeDispose } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchRecommendation, fetchRecommendationInventory, findSavedRecommendation, write } from '../api/recommendation'
import { saveOutfit } from '../api/savedOutfits'
import { session } from '../api/session'
import { fetchWishlist, labelFor } from '../api/wardrobe'
import { adjustRecommendation, recommendationDraft } from '../composables/useRecommendationDraft'
import {
  hasMatchingRecommendationRequest, isRecommendationBusy, isRecommendationUnresolved, knownRecommendationConditions,
  recommendationOperations, recoverRecommendation, startRecommendation,
} from '../composables/useRecommendationOperations'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import { pageNumber } from '../router/profile'
import { historyResultQuery, recommendationBack, recommendationItemLocation } from '../router/recommendation'
import { recommendationCreatedAt, recommendationItemKey, recommendationLockLimit, recommendationModeLabel, recommendationPreviewItems, recommendationSourceLabel } from '../recommendationConditions'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppSheet from './AppSheet.vue'
import RecommendationParsed from './RecommendationParsed.vue'
import RecommendationOperationStatus from './RecommendationOperationStatus.vue'
import RecommendationFeedback from './RecommendationFeedback.vue'
import RecommendationWeatherCard from './RecommendationWeatherCard.vue'
import SavedOutfitCollage from './SavedOutfitCollage.vue'
import StatusPanel from './StatusPanel.vue'

const route = useRoute()
const id = route.params.id
const router = useRouter()
const detail = useRequest(signal => fetchRecommendation(id, signal))
const inventory = useRequest((signal, items) => fetchRecommendationInventory(items, signal))
const wishes = useRequest(fetchWishlist)
const saved = useRequest(signal => findSavedRecommendation(id, signal))
const audit = useRequest(async signal => {
  const result = await fetchRecommendation(id, signal)
  const owned = await fetchRecommendationInventory(result.items, signal)
  return { result, owned }
})
const saving = useRequest((signal, body) => write(request => saveOutfit(body, request), signal))
const regenerationAudit = useRequest(signal => fetchRecommendation(id, signal))
const result = detail.data
const items = computed(() => result.value?.items || [])
const containsWish = computed(() => items.value.some(item => item.source === 'wish'))
const collageItems = computed(() => recommendationPreviewItems(items.value))
const wishById = computed(() => new Map(wishes.data.value?.list.map(wish => [wish.id, wish]) || []))
const savedOutfit = saved.data
const showSave = ref(false)
const checking = ref(false)
const checkingRegeneration = ref(false)
const uncertain = ref(false)
const saveError = ref('')
const name = ref('')
const confirmed = ref(null)
const showRegenerate = ref(false)
const operations = computed(() => recommendationOperations(id))
const regenerationBusy = computed(() => operations.value.some(isRecommendationBusy))
const priorLocks = operations.value.find(isRecommendationUnresolved)?.body.locked_items || []
const lockedKeys = ref(priorLocks.map(recommendationItemKey))
const regenerateError = ref('')
let active = true
onScopeDispose(() => { active = false })

function itemName(item) { return item.name || '未命名单品' }
function category(item) {
  if (item.source === 'owned') return inventory.data.value?.byId.get(item.id)?.category
  return wishById.value.get(item.id)?.snapshot?.category
}
function itemLocation(item) {
  if (item.available !== true) return null
  if (item.source === 'owned') return recommendationItemLocation(route, item.id)
  const wish = wishById.value.get(item.id)
  return wish?.available && wish.source_item_id ? recommendationItemLocation(route, wish.source_item_id) : null
}
const accessibleId = computed(() => detail.failure.value?.status !== 404)
const hasConfirmed = computed(() => inventory.data.value?.hasConfirmed)
const emptyTitle = computed(() => hasConfirmed.value === false ? '还没有可用衣物'
  : hasConfirmed.value ? '当前衣物暂时无法组成搭配' : '本次未生成搭配')
const emptyMessage = computed(() => hasConfirmed.value === false ? '先添加并确认衣物，再来生成搭配。'
  : hasConfirmed.value ? '可以补充不同类别的衣物，或调整搭配需求。' : '可以重试读取衣橱，或返回调整需求。')
const warnings = computed(() => result.value?.warnings || [])
const missingCityNotice = line => line.startsWith('未确定当前城市')
const failedWeatherNotice = line => line.startsWith('未获取天气')
const unavailableWeatherNotice = line => line.startsWith('天气暂不可用') || line.startsWith('天气服务暂不可用')
const weatherProblem = computed(() => {
  if (warnings.value.some(missingCityNotice)) return ''
  if (warnings.value.some(failedWeatherNotice)) return '本次未能获取天气，搭配仅供参考。'
  if (warnings.value.some(unavailableWeatherNotice)) return '本次天气暂不可用。'
  return '本次没有可显示的天气信息。'
})
const weatherStatus = computed(() => {
  if (result.value?.weather) return '本次天气记录'
  if (warnings.value.some(missingCityNotice)) return '未参考天气'
  if (warnings.value.some(failedWeatherNotice)) return '获取失败'
  return '天气暂不可用'
})
// Weather notices are shown together so the result does not repeat the same status.
const notes = computed(() => [...new Set(warnings.value
  .filter(line => !missingCityNotice(line) && !failedWeatherNotice(line) && !unavailableWeatherNotice(line))
  .filter(line => items.value.length || hasConfirmed.value === false || line !== '当前衣橱没有已确认且可用的单品')
  .map(line => /Qwen|API Key/i.test(line) ? '本次根据可识别的场景和风格词提供搭配建议。' : line))])
const mode = computed(() => recommendationModeLabel(result.value?.modelStatus))
const created = computed(() => recommendationCreatedAt(result.value?.createdAt))

function planFor(entries, owned) {
  const included = []
  const excluded = []
  const seen = new Set()
  let nonOwned = false
  for (const [index, item] of entries.entries()) {
    let why = ''
    if (item.source !== 'owned') { nonOwned = true; why = '非本人拥有' }
    else if (item.available !== true || !owned.byId.has(item.id)) why = '衣物已失效或未确认'
    else if (seen.has(item.id)) why = '重复单品'
    if (why) excluded.push({ item, why, index })
    else { seen.add(item.id); included.push(item) }
  }
  return { included, excluded, count: entries.length, nonOwned }
}

const currentPlan = computed(() => inventory.data.value ? planFor(items.value, inventory.data.value) : null)
const cannotSave = computed(() => {
  if (containsWish.value) return '这套搭配包含心愿衣物，暂不能直接保存。保存整套搭配需要每件单品都在你的衣橱中。'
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
  if (value.items.some(item => item.source === 'wish' && item.available === true)) reads.push(wishes.run())
  await Promise.all(reads)
}
load()

function adjust() {
  if (!result.value) return
  if (route.query.from === 'history' && result.value.id !== recommendationDraft.resultId &&
      !knownRecommendationConditions(result.value.id)) {
    notify('历史行程和衣物来源需要重新选择。')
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
  if (checking.value || checkingRegeneration.value || regenerationBusy.value || saving.busy.value || uncertain.value) return
  checking.value = true
  saveError.value = ''
  try {
    const plan = await review()
    if (!plan || cannotSave.value) return
    if (await saved.run() || saved.error.value || !active) return
    const scene = result.value.parsed?.scene
    name.value ||= scene ? labelFor('occasions', scene) + '搭配' : '今日搭配'
    confirmed.value = plan
    showSave.value = true
  } finally { checking.value = false }
}

function signature(plan) {
  return JSON.stringify([plan.count, plan.included.map(item => item.id), plan.excluded.map(part => [part.index, part.item.id, part.why])])
}

async function save() {
  if (!showSave.value || checking.value || saving.busy.value || uncertain.value) return
  const title = name.value.trim()
  if (!title || Array.from(title).length > 120) { saveError.value = '请填写 1–120 字的穿搭名称。'; return }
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
    if (cannotSave.value || await saved.run() || saved.error.value || !active) {
      if (savedOutfit.value) showSave.value = false
      return
    }
    const scene = result.value.parsed?.scene
    const sceneTags = session.dictionary?.occasions?.some(entry => entry.value === scene) ? [scene] : []
    const outfit = await saving.run({
      name: title, itemIds: next.included.map(item => item.id), sceneTags, sourceType: 'recommendation', sourceId: id,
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
  } finally { checking.value = false }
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

function openRegenerate() {
  if (checking.value || regenerationBusy.value) return
  regenerateError.value = ''
  showRegenerate.value = true
}

function validLocks(entries) {
  return entries.filter(item => item.available === true && ['owned', 'wish'].includes(item.source))
}

const availableLocks = computed(() => validLocks(items.value))
const chosenLocks = computed(() => availableLocks.value.filter(item => lockedKeys.value.includes(recommendationItemKey(item))))
const regenerationBody = computed(() => ({ locked_items: chosenLocks.value.map(({ source, id }) => ({ source, id })) }))
const sameRegenerationPending = computed(() => hasMatchingRecommendationRequest(id, regenerationBody.value))

function removeInvalidLocks(entries) {
  const valid = new Set(validLocks(entries).map(recommendationItemKey))
  const remaining = lockedKeys.value.filter(key => valid.has(key))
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
  if (!showRegenerate.value || checking.value || checkingRegeneration.value || regenerationBusy.value || sameRegenerationPending.value) return
  if (!session.user?.id) { regenerateError.value = '暂时无法确认当前账号，请重新加载资料后再试。'; return }
  checkingRegeneration.value = true
  regenerateError.value = ''
  try {
    const next = await reviewRegeneration()
    if (!active || !next) return
    if (removeInvalidLocks(next.items)) { regenerateError.value = '有锁定衣物已失效。请重新确认要保留的单品。'; return }
    showRegenerate.value = false
    const generated = await startRecommendation(regenerationBody.value, {
      originId: id, lockNames: chosenLocks.value.map(item => item.name),
    })
    if (active && generated) await openRegenerationResult(generated)
  } finally { checkingRegeneration.value = false }
}

function regenerationLink(operation) {
  if (!operation.resultId) return undefined
  return {
    path: '/outfit/results/' + encodeURIComponent(operation.resultId),
    query: route.query.from === 'history' ? historyResultQuery(pageNumber(route.query.historyPage)) : {},
  }
}

function rememberRegeneration(operation) {
  if (recommendationDraft.resultId !== id) return
  recommendationDraft.resultId = operation.resultId
  recommendationDraft.locks = operation.body.locked_items.map((item, index) => ({ ...item, name: operation.lockNames[index] }))
}

async function openRegenerationResult(operation) {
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
  <section class="screen recommendation-result-screen">
    <header class="page-lead result-lead">
      <h1 class="display">搭配建议</h1>
      <p v-if="result && !detail.error.value" class="body-small muted wrap">{{ [result.sceneText, result.styleText].filter(Boolean).join(' · ') }}</p>
      <div v-if="result && !detail.error.value" class="result-context">
        <span v-if="mode" class="tag">{{ mode }}</span>
        <time v-if="created" class="meta" :datetime="result.createdAt">{{ created }}</time>
      </div>
    </header>
    <StatusPanel v-if="detail.busy.value" loading title="正在读取推荐结果" />
    <StatusPanel v-else-if="detail.error.value && !accessibleId" title="推荐结果不存在或不可访问">
      <RouterLink :to="recommendationBack(route)" class="button secondary">{{ route.query.from === 'history' ? '返回推荐历史' : '返回推荐' }}</RouterLink>
    </StatusPanel>
    <StatusPanel v-else-if="detail.error.value" error retry title="推荐结果加载失败" :message="detail.error.value" @retry="load" />
    <div v-else-if="result" class="result-layout">
      <div class="stack">
        <template v-if="items.length">
          <SavedOutfitCollage class="result-collage" :items="collageItems" label="搭配拼贴，按照推荐顺序" />
          <section class="result-pieces" aria-labelledby="result-pieces-heading">
            <div class="spread"><h2 id="result-pieces-heading" class="section-title">搭配单品</h2><span class="meta">{{ items.length }} 件</span></div>
            <ol class="recommend-items">
              <li v-for="(item, index) in items" :key="index">
                <span class="piece-index" aria-hidden="true">{{ index + 1 }}</span>
                <div class="piece-info">
                  <span class="wrap">{{ itemName(item) }}</span>
                  <p class="meta">{{ recommendationSourceLabel(item.source) }}<template v-if="category(item)"> · {{ labelFor('categories', category(item)) }}</template></p>
                </div>
                <span v-if="item.available === false" class="tag warning">已失效</span>
                <RouterLink v-else-if="itemLocation(item)" :to="itemLocation(item)" class="text-button piece-link"
                  :aria-label="'查看 ' + itemName(item) + ' 的详情'">查看详情 <AppIcon name="next" /></RouterLink>
              </li>
            </ol>
            <p v-if="wishes.error.value" class="meta" role="status">暂时无法核对心愿单品详情。<button type="button" class="text-button" @click="wishes.run()">重试</button></p>
          </section>
        </template>
        <StatusPanel v-else :loading="inventory.busy.value" :title="inventory.busy.value ? '正在核对衣橱' : emptyTitle" :message="inventory.busy.value ? '' : emptyMessage">
          <RouterLink to="/wardrobe" class="button secondary">返回衣橱</RouterLink>
        </StatusPanel>
        <StatusPanel v-if="inventory.error.value" error retry title="衣橱暂未核对" :message="inventory.error.value" @retry="inventory.run(items)" />
      </div>
      <div class="result-meta">
        <section v-if="result.reason" class="result-reason"><h2 class="section-title">为什么这样搭</h2><p class="wrap">{{ result.reason }}</p></section>
        <div class="stack result-actions">
          <RouterLink v-if="savedOutfit" :to="'/wardrobe/outfits/' + encodeURIComponent(savedOutfit.id)" class="button primary">查看已保存穿搭</RouterLink>
          <template v-else-if="items.length">
            <p v-if="saved.error.value" class="notice is-error wrap" role="alert">{{ saved.error.value }} <button type="button" class="text-button" @click="saved.run()">重新核对套装</button></p>
            <p v-if="containsWish || !inventory.busy.value && currentPlan && cannotSave" class="body-small muted">{{ cannotSave }}</p>
            <RouterLink v-if="!containsWish && currentPlan && cannotSave && currentPlan.included.length < 2" to="/wardrobe" class="button secondary">返回衣橱</RouterLink>
            <RouterLink v-if="containsWish" to="/wardrobe/wishlist" class="button secondary">前往心愿衣橱</RouterLink>
            <AppButton :busy="checking" :disabled="checkingRegeneration || regenerationBusy || !!cannotSave || saved.busy.value || !!saved.error.value || inventory.busy.value || uncertain" @click="openSave">保存穿搭</AppButton>
          </template>
          <p v-if="saveError && !showSave" class="notice is-error wrap" role="alert">{{ saveError }}</p>
          <div v-if="uncertain && !showSave" class="notice stack">
            <p>暂时无法确认是否已保存，请先核对已保存穿搭。</p>
            <AppButton variant="secondary" :busy="saved.busy.value" @click="checkSaved">核对保存结果</AppButton>
            <RouterLink to="/wardrobe/outfits" class="button secondary">查看已保存穿搭</RouterLink>
          </div>
          <RecommendationOperationStatus v-for="operation in operations" :key="operation.key" :operation="operation"
            :result-link="regenerationLink(operation)" :recovery-busy="checking || checkingRegeneration || regenerationBusy"
            @recover="recoverRegeneration" @view="rememberRegeneration" />
          <div class="result-alternatives" :class="{ 'single-action': !items.length }">
            <AppButton v-if="items.length" variant="secondary" :disabled="checking || checkingRegeneration || regenerationBusy" @click="openRegenerate">重新推荐</AppButton>
            <RouterLink to="/outfit" class="button secondary" @click="adjust">返回调整输入</RouterLink>
          </div>
        </div>
        <RecommendationParsed v-if="result.parsed" :parsed="result.parsed" />
        <RecommendationWeatherCard read-only :forecast="result.weather" :status="weatherStatus" :problem="result.weather ? '' : weatherProblem" />
        <section v-if="notes.length" aria-label="推荐提示"><h2 class="section-title">推荐提示</h2>
          <ul class="result-notes"><li v-for="(line, index) in notes" :key="index">{{ line }}</li></ul>
        </section>
        <section v-if="result.local_tips?.length" aria-label="当地穿搭提示"><h2 class="section-title">当地穿搭提示</h2>
          <ul class="result-notes"><li v-for="(line, index) in result.local_tips" :key="index">{{ line }}</li></ul>
        </section>
        <RecommendationFeedback :id="id" />
      </div>
    </div>
    <AppSheet v-model="showSave" title="保存穿搭" :locked="checking">
      <form class="stack" novalidate @submit.prevent="save">
        <div class="field"><label for="recommend-outfit-name">穿搭名称</label>
          <input id="recommend-outfit-name" v-model="name" class="control" maxlength="120" :disabled="checking" autofocus>
        </div>
        <template v-if="confirmed">
          <p class="body-small">原推荐 {{ confirmed.count }} 件 · 本次保存 {{ confirmed.included.length }} 件</p>
          <p v-if="confirmed.excluded.length" class="notice">部分单品会排除，当前搭配可能不再完整。</p>
          <ul v-if="confirmed.excluded.length" class="recommend-items" aria-label="本次排除的单品">
            <li v-for="part in confirmed.excluded" :key="part.index"><span class="wrap">{{ itemName(part.item) }}</span><span class="meta">{{ part.why }}</span></li>
          </ul>
          <ol v-if="confirmed.included.length" class="recommend-items" aria-label="本次保存的单品">
            <li v-for="item in confirmed.included" :key="item.id">{{ itemName(item) }}</li>
          </ol>
        </template>
        <p v-if="cannotSave" class="body-small muted">{{ cannotSave }}</p>
        <p v-if="saveError || saved.error.value" class="notice is-error wrap" role="alert">{{ saveError || saved.error.value }}</p>
        <div v-if="uncertain" class="notice stack">
          <p>暂时无法确认是否已保存，请先核对已保存穿搭。没有自动重试。</p>
          <AppButton variant="secondary" :busy="saved.busy.value" @click="checkSaved">核对保存结果</AppButton>
          <RouterLink to="/wardrobe/outfits" class="button secondary">查看已保存穿搭</RouterLink>
        </div>
        <div class="actions">
          <AppButton variant="secondary" :disabled="checking" @click="showSave = false">取消</AppButton>
          <AppButton v-if="!uncertain" type="submit" :busy="checking" :disabled="!!cannotSave">
            {{ confirmed?.excluded.length ? '确认保存剩余 ' + confirmed.included.length + ' 件' : '确认保存' }}
          </AppButton>
        </div>
      </form>
    </AppSheet>
    <AppSheet v-model="showRegenerate" title="重新推荐" :locked="checkingRegeneration">
      <form class="stack" @submit.prevent="regenerate">
        <fieldset class="recommend-locks" :disabled="checkingRegeneration || regenerationBusy">
          <legend class="body-small">保留单品 · 选填，最多 {{ recommendationLockLimit }} 件</legend>
          <label v-for="item in availableLocks" :key="recommendationItemKey(item)" class="recommend-lock">
            <input v-model="lockedKeys" type="checkbox" :value="recommendationItemKey(item)"
              :disabled="lockedKeys.length >= recommendationLockLimit && !lockedKeys.includes(recommendationItemKey(item))">
            <span class="wrap">{{ itemName(item) }} <small class="meta">{{ recommendationSourceLabel(item.source) }}</small></span>
          </label>
        </fieldset>
        <p class="meta" aria-live="polite">已锁定 {{ lockedKeys.length }} 件。重新推荐沿用本次条件，可能得到相同搭配。</p>
        <p v-if="regenerateError" class="notice is-error wrap" role="alert">{{ regenerateError }}</p>
        <p v-if="sameRegenerationPending" class="notice body-small">这组锁定衣物已有待恢复的请求。可回到原结果恢复，或调整锁定后再生成。</p>
        <div class="actions">
          <AppButton variant="secondary" :disabled="checkingRegeneration" @click="showRegenerate = false">取消</AppButton>
          <AppButton type="submit" :busy="checkingRegeneration" :disabled="sameRegenerationPending || regenerationBusy">重新生成搭配</AppButton>
        </div>
      </form>
    </AppSheet>
  </section>
</template>

<style scoped>
.result-context { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 10px; margin-top: 9px; }
.result-collage { width: 100%; }
.result-reason { padding-top: 0; border-top: 0; }
.result-reason p { white-space: pre-line; }
.result-pieces .recommend-items li { display: grid; grid-template-columns: 1.625rem minmax(0, 1fr) auto; align-items: center; gap: 8px; }
.piece-index { display: grid; place-items: center; width: 25px; aspect-ratio: 1; border-radius: 50%; background: var(--oat); color: var(--brand-pressed); font-size: .75rem; }
.piece-info p { margin-top: 2px; }
.piece-link { display: inline-flex; align-items: center; gap: 2px; padding-inline: 4px; white-space: nowrap; }
.piece-link .icon { width: 15px; height: 15px; }
.result-actions { padding-bottom: 12px; border-bottom: 1px solid var(--line); }
.result-alternatives { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.result-alternatives.single-action { grid-template-columns: minmax(0, 1fr); }
</style>
