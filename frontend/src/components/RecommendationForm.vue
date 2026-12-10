<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  fetchRecentRecommendations, fetchRecommendationInventory, fetchRecommendationWeather, generateRecommendation, parseScene,
} from '../api/recommendation'
import { fetchWishlist } from '../api/wardrobe'
import { recommendationDraft as draft } from '../composables/useRecommendationDraft'
import { useRequest } from '../composables/useRequest'
import {
  recommendationDateRange, recommendationItemKey, recommendationLockLimit, recommendationRequest, recommendationSourceLabel,
} from '../recommendationConditions'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppSheet from './AppSheet.vue'
import RecommendationLockPicker from './RecommendationLockPicker.vue'
import RecommendationParsed from './RecommendationParsed.vue'
import RecommendationTravelFields from './RecommendationTravelFields.vue'
import StatusPanel from './StatusPanel.vue'

const router = useRouter()
const sceneChoices = ['日常通勤', '公园野餐拍照', '周末咖啡馆']
const styleChoices = ['美拉德', '极简', '复古']
const validation = ref('')
const sceneInput = ref()
const confirmRetry = ref(false)
const showRecent = ref(false)
const openLocks = ref(false)
const scopeNotice = ref('')
const continueWithoutWeather = ref(false)
const range = ref(recommendationDateRange())
const mixed = computed(() => draft.scope === 'owned_and_wish')
const body = computed(() => ({ sceneText: draft.sceneText.trim(), styleText: draft.styleText.trim() }))
const preview = useRequest((signal, input) => parseScene(input, signal))
const generate = useRequest((signal, input) => generateRecommendation(input, signal))
const wishes = useRequest(fetchWishlist)
const wishList = computed(() => wishes.data.value?.list || [])
const availableWishes = computed(() => wishList.value.filter(wish => wish.available).length)
const weather = useRequest((signal, cityId, date) => fetchRecommendationWeather(cityId, date, signal))
const dateValid = computed(() => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(draft.travelDate) || draft.travelDate < range.value.today) return false
  const date = new Date(draft.travelDate + 'T00:00:00Z')
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === draft.travelDate
})
const inForecastRange = computed(() => dateValid.value && draft.travelDate <= range.value.latest)
const weatherKey = computed(() => draft.travel && draft.destination && inForecastRange.value
  ? JSON.stringify([draft.destination.cityId, draft.travelDate]) : '')
const travelIssue = computed(() => {
  if (!draft.travel) return ''
  if (!draft.destination?.cityId?.trim()) return dateValid.value
    ? '请选择旅行目的地。' : '请选择旅行目的地和今天或之后的有效出行日期。'
  if (!dateValid.value) return '出行日期须为今天或之后的有效日期。'
  if (weather.failure.value?.code === 50302) return '目的地无法识别，请从搜索结果重新选择。'
  return ''
})
const canFallback = computed(() => !!draft.destination && dateValid.value &&
  (!inForecastRange.value || weather.failure.value?.code === 50301))
const weatherProblem = computed(() => {
  if (travelIssue.value) return ''
  if (!inForecastRange.value) return '出行日超出可用预报范围。'
  return weather.error.value
})
const weatherSummary = computed(() => {
  if (!draft.travel) return '暂不参考城市天气'
  if (travelIssue.value) return '旅行条件待补充'
  if (weather.data.value) return '将参考目的地天气'
  if (canFallback.value && continueWithoutWeather.value) return '天气不可用时继续，保留旅行条件'
  if (weather.busy.value) return '正在读取目的地天气'
  return '天气暂不可用'
})
const verify = useRequest(async (signal, locks) => {
  const own = locks.filter(item => item.source === 'owned')
  const wish = locks.filter(item => item.source === 'wish')
  const [inventory, wishlist] = await Promise.all([
    own.length ? fetchRecommendationInventory(own, signal) : null,
    wish.length ? fetchWishlist(signal) : null,
  ])
  const available = new Set(wishlist?.list.filter(item => item.available && item.snapshot?.category).map(item => item.id))
  return locks.filter(item => item.source === 'owned' ? !!inventory.byId.get(item.id)?.category : available.has(item.id))
})
const submitting = computed(() => generate.busy.value || verify.busy.value)
const history = useRequest(fetchRecentRecommendations)
const recent = computed(() => history.data.value?.list || [])
const dateFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })

watch(body, () => { preview.cancel(); validation.value = '' })
watch(showRecent, open => { if (!open) history.cancel() })
watch(mixed, value => { if (value) wishes.run(); else wishes.cancel() }, { immediate: true })
watch([() => draft.travel, () => draft.destination?.cityId, () => draft.travelDate], () => {
  continueWithoutWeather.value = false
  validation.value = ''
})
watch(weatherKey, () => {
  weather.cancel()
  continueWithoutWeather.value = false
  validation.value = ''
  if (weatherKey.value) readWeather()
}, { immediate: true })

function readWeather() {
  if (weatherKey.value) {
    continueWithoutWeather.value = false
    weather.run(draft.destination.cityId, draft.travelDate)
  }
}

function setTravel(value) {
  if (draft.travel === value) return
  range.value = recommendationDateRange()
  draft.travel = value
  draft.destination = null
  draft.travelDate = value ? range.value.today : ''
  validation.value = ''
}

function setScope(scope) {
  if (draft.scope === scope) return
  draft.scope = scope
  scopeNotice.value = ''
  if (scope === 'owned' && draft.locks.some(item => item.source === 'wish')) {
    draft.locks = draft.locks.filter(item => item.source === 'owned')
    scopeNotice.value = '已移除本次指定的心愿衣物。'
  }
  validation.value = ''
}

function toggleLock(lock) {
  if (submitting.value || lock.source === 'wish' && !mixed.value) return
  const key = recommendationItemKey(lock)
  if (draft.locks.some(item => recommendationItemKey(item) === key)) {
    draft.locks = draft.locks.filter(item => recommendationItemKey(item) !== key)
  } else if (draft.locks.length < recommendationLockLimit) draft.locks.push(lock)
}

function validInput() {
  if (body.value.sceneText || body.value.styleText) return true
  validation.value = '请填写场景或风格，至少一项。'
  sceneInput.value?.focus()
  return false
}

function inspectScene() {
  if (!submitting.value && validInput()) preview.run(body.value)
}

function readyToGenerate() {
  validation.value = ''
  range.value = recommendationDateRange()
  if (!draft.travel) return validInput()
  if (travelIssue.value) {
    document.getElementById(!draft.destination?.cityId || dateValid.value ? 'recommend-destination' : 'recommend-travel-date')?.focus()
    return false
  }
  if (weather.data.value || canFallback.value && continueWithoutWeather.value) return true
  validation.value = canFallback.value ? '请确认天气不可用时是否继续推荐。'
    : weather.error.value ? '请根据目的地天气的提示重试或调整条件。' : '请等待目的地天气查询完成。'
  return false
}

function submit() {
  if (submitting.value || !readyToGenerate()) return
  if (draft.uncertain) confirmRetry.value = true
  else create()
}

async function create() {
  if (submitting.value || !readyToGenerate()) return
  confirmRetry.value = false
  preview.cancel()
  if (draft.locks.length) {
    const verified = await verify.run([...draft.locks])
    if (!verified) {
      validation.value = verify.error.value || '暂时无法核对指定衣物。'
      return
    }
    if (verified.length !== draft.locks.length) {
      draft.locks = verified
      validation.value = '部分指定衣物已失效或缺少分类。请核对当前选项，再生成。'
      return
    }
  }
  const result = await generate.run(recommendationRequest(draft))
  if (generate.failure.value?.kind === 'uncertain') draft.uncertain = true
  if (result) {
    draft.uncertain = false
    draft.resultId = result.id
    await router.push('/outfit/results/' + encodeURIComponent(result.id))
  }
}

function checkRecent() {
  showRecent.value = true
  history.run()
}

function formatted(value) {
  const date = new Date(value)
  return Number.isFinite(date.getTime()) ? dateFormat.format(date) : ''
}
</script>

<template>
  <div class="official-recommendation">
    <header class="recommendation-lead">
      <div>
        <h1 class="display">今天穿什么？</h1>
        <p class="body-small muted">按场景、行程和你想穿的单品挑一套搭配。</p>
      </div>
      <RouterLink to="/outfit/history" class="button secondary">推荐历史</RouterLink>
    </header>
    <form class="recommendation-conditions" novalidate @submit.prevent="submit">
      <div class="condition-fields">
      <section class="condition-panel field">
        <h2 class="section-title">穿搭场景</h2>
        <label for="scene">今天有什么安排？</label>
        <textarea id="scene" ref="sceneInput" v-model="draft.sceneText" class="control" placeholder="例如：公园野餐拍照" maxlength="300"
          :disabled="submitting" />
        <div class="choice-wrap">
          <button v-for="word in sceneChoices" :key="word" type="button" class="choice" :aria-pressed="draft.sceneText === word"
            :disabled="submitting" @click="draft.sceneText = draft.sceneText === word ? '' : word"><span>{{ word }}</span></button>
        </div>
      </section>
      <RecommendationTravelFields v-model:continue-without-weather="continueWithoutWeather" class="condition-panel"
        :travel="draft.travel" :city="draft.destination" :date="draft.travelDate" :range="range" :travel-issue="travelIssue"
        :forecast="weather.data.value" :weather-busy="weather.busy.value" :weather-problem="weatherProblem"
        :weather-fallback="canFallback" :disabled="submitting" @mode="setTravel"
        @city="draft.destination = $event" @date="draft.travelDate = $event" @retry="readWeather" />
      <section class="condition-panel stack" aria-labelledby="recommend-scope-heading">
        <h2 id="recommend-scope-heading" class="section-title">衣物来源</h2>
        <div class="choice-wrap recommend-mode-options" role="group" aria-label="推荐衣物来源">
          <button type="button" class="choice" :aria-pressed="!mixed" :disabled="submitting"
            @click="setScope('owned')"><span>仅我的衣橱</span></button>
          <button type="button" class="choice" :aria-pressed="mixed" :disabled="submitting"
            @click="setScope('owned_and_wish')"><span>我的衣橱与心愿衣橱</span></button>
        </div>
        <p v-if="scopeNotice" class="meta" role="status">{{ scopeNotice }}</p>
        <p v-if="mixed && wishes.busy.value" class="meta" role="status">正在核对心愿衣物…</p>
        <p v-else-if="mixed && wishes.error.value" class="body-small muted">
          暂时无法核对心愿。<button type="button" class="text-button" :disabled="submitting" @click="wishes.run()">重新读取心愿</button>
        </p>
        <p v-else-if="mixed && wishes.data.value && !availableWishes" class="body-small muted">
          暂无可用心愿衣物，本次仍可用本人衣物搭配。
        </p>
        <p v-else-if="mixed && availableWishes" class="body-small muted">当前有 {{ availableWishes }} 件有效心愿。心愿衣物仍属于原作者。</p>
      </section>
      <section class="condition-panel stack" aria-labelledby="recommend-lock-heading">
        <div class="condition-heading">
          <h2 id="recommend-lock-heading" class="section-title">指定想搭配的衣物</h2>
          <AppButton variant="secondary" :disabled="submitting" @click="openLocks = true">选择衣物</AppButton>
        </div>
        <p class="body-small muted">选填，最多 {{ recommendationLockLimit }} 件。已指定 {{ draft.locks.length }} 件。</p>
        <ul v-if="draft.locks.length" class="condition-lock-list">
          <li v-for="item in draft.locks" :key="recommendationItemKey(item)">
            <span class="wrap">{{ item.name }} <small class="meta">{{ recommendationSourceLabel(item.source) }}</small></span>
            <button type="button" class="text-button" :aria-label="'取消指定 ' + item.name" :disabled="submitting"
              @click="toggleLock(item)">移除</button>
          </li>
        </ul>
      </section>
      <section class="condition-panel field">
        <h2 class="section-title">补充穿搭需求</h2>
        <label for="outfit-style">想穿什么风格？</label>
        <input id="outfit-style" v-model="draft.styleText" class="control" placeholder="例如：美拉德" maxlength="300" :disabled="submitting">
        <div class="choice-wrap">
          <button v-for="word in styleChoices" :key="word" type="button" class="choice" :aria-pressed="draft.styleText === word"
            :disabled="submitting" @click="draft.styleText = draft.styleText === word ? '' : word"><span>{{ word }}</span></button>
        </div>
        <div class="actions">
          <AppButton variant="secondary" :disabled="submitting" @click="inspectScene">查看场景解析</AppButton>
        </div>
        <p v-if="preview.busy.value" class="meta" role="status">正在解析场景</p>
        <p v-else-if="preview.error.value" class="notice is-error wrap" role="alert">{{ preview.error.value }}</p>
        <RecommendationParsed v-else-if="preview.data.value" :parsed="preview.data.value" />
      </section>
      </div>
      <aside class="condition-summary stack" aria-labelledby="recommend-summary-heading">
      <h2 id="recommend-summary-heading" class="section-title">本次推荐条件</h2>
      <dl class="condition-summary-list">
        <div><dt>搭配类型</dt><dd>{{ draft.travel ? '旅行搭配' : '日常搭配' }}</dd></div>
        <div v-if="body.sceneText"><dt>场景</dt><dd>{{ body.sceneText }}</dd></div>
        <div v-if="draft.travel && draft.destination"><dt>目的地</dt><dd>{{ draft.destination.cityName }}</dd></div>
        <div><dt>{{ draft.travel ? '出行日期' : '搭配日期' }}</dt><dd>{{ draft.travel ? draft.travelDate || '待选择' : range.today }}</dd></div>
        <div><dt>天气</dt><dd>{{ weatherSummary }}</dd></div>
        <div><dt>衣物来源</dt><dd>{{ mixed ? '我的衣橱与心愿衣橱' : '仅我的衣橱' }}</dd></div>
        <div v-if="draft.locks.length"><dt>指定衣物</dt><dd>{{ draft.locks.map(item => item.name).join('、') }}</dd></div>
        <div v-if="body.styleText"><dt>风格</dt><dd>{{ body.styleText }}</dd></div>
      </dl>
      <p v-if="validation" id="recommend-input-error" class="notice is-error wrap" role="alert">{{ validation }}</p>
      <p v-if="generate.error.value && generate.failure.value?.kind !== 'uncertain'" class="notice is-error wrap" role="alert">{{ generate.error.value }}</p>
      <div v-if="draft.uncertain" class="notice stack" role="status">
        <p>暂时无法确认是否已生成搭配。输入已保留，可先核对最近结果，避免重复生成。</p>
        <AppButton variant="secondary" @click="checkRecent">核对最近结果</AppButton>
      </div>
      <AppButton type="submit" class="full" :busy="submitting" :disabled="!!travelIssue"
        :aria-describedby="travelIssue ? 'recommend-travel-issue' : undefined">
        <AppIcon name="sparkle" />{{ verify.busy.value ? '正在核对指定衣物' : generate.busy.value ? '正在生成搭配' : draft.uncertain ? '重新生成' : '生成搭配' }}
      </AppButton>
      </aside>
    <AppSheet v-model="showRecent" title="最近的推荐结果">
      <StatusPanel v-if="history.busy.value" loading title="正在读取最近结果" />
      <StatusPanel v-else-if="history.error.value" error retry title="最近结果加载失败" :message="history.error.value" @retry="history.run" />
      <ul v-else-if="recent.length" class="recommend-history">
        <li v-for="item in recent" :key="item.id">
          <RouterLink :to="'/outfit/results/' + encodeURIComponent(item.id)" class="text-button">
            {{ item.sceneText || item.styleText || '搭配建议' }} · {{ formatted(item.createdAt) }}
          </RouterLink>
        </li>
      </ul>
      <p v-else class="body-small muted">暂无最近结果。</p>
    </AppSheet>
    <AppSheet v-model="confirmRetry" title="确认重新生成？">
      <p class="body-small">上一条请求可能已经生成。继续提交可能新增一条推荐记录。</p>
      <div class="actions">
        <AppButton variant="secondary" autofocus @click="confirmRetry = false">返回调整</AppButton>
        <AppButton @click="create">确认重新生成</AppButton>
      </div>
    </AppSheet>
    </form>
    <RecommendationLockPicker v-model="openLocks" :mixed="mixed" :selected="draft.locks" :wishes="wishList"
      :wish-busy="wishes.busy.value" :wish-error="wishes.error.value" @select="toggleLock" @retry="wishes.run" />
  </div>
</template>

<style scoped>
.recommendation-lead { display: flex; flex-wrap: wrap; align-items: end; justify-content: space-between; gap: 10px; margin-bottom: 16px; }
.recommendation-lead p { margin-top: 6px; }
.recommendation-conditions, .condition-fields { display: grid; gap: 10px; min-width: 0; }
.condition-panel, .condition-summary { min-width: 0; padding: clamp(11px, 1.45vw, 17px); border: 1px solid var(--line); border-radius: var(--radius-panel); }
.condition-panel { gap: 8px; background: var(--white); }
.condition-panel textarea { min-height: 62px; }
.recommendation-conditions :deep(.recommend-mode-options) { gap: 6px 8px; }
.recommendation-conditions :deep(.recommend-mode-options .choice span) { display: grid; place-items: center; min-height: var(--touch); padding: 6px 12px; border-radius: var(--radius); font-size: .875rem; }
.recommendation-conditions :deep(.recommend-mode-options .choice[aria-pressed="true"] span) { color: var(--white); background: var(--brand-pressed); border-color: var(--brand-pressed); }
.condition-heading, .condition-lock-list li { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 12px; }
.condition-lock-list { display: grid; gap: 2px; margin: 0; padding: 0; list-style: none; }
.condition-lock-list li + li { border-top: 1px solid var(--line); }
.condition-summary { background: var(--oat); align-self: start; }
.condition-summary-list { display: grid; margin: 0; }
.condition-summary-list > div { display: grid; grid-template-columns: 4.5em minmax(0, 1fr); gap: 8px; padding: 7px 0; }
.condition-summary-list > div + div { border-top: 1px solid var(--line); }
.condition-summary-list dt { color: var(--muted); font-size: .8125rem; }
.condition-summary-list dd { margin: 0; font-size: .875rem; overflow-wrap: anywhere; }
@media (min-width: 900px) {
  .recommendation-conditions { grid-template-columns: minmax(0, 1.65fr) minmax(0, 1fr); gap: clamp(16px, 2vw, 28px); align-items: start; }
}
@media (min-width: 900px) and (min-height: 640px) {
  .condition-summary { position: sticky; top: calc(var(--top) + 10px); max-height: calc(100vh - var(--top) - 26px); overflow: auto; }
}
</style>
