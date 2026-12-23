<script setup>
import { computed, onScopeDispose, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { fetchRecommendationInventory, fetchRecommendationWeather } from '../api/recommendation'
import { session } from '../api/session'
import { fetchWishlist } from '../api/wardrobe'
import {
  loadRecommendationConditions,
  recommendationDraft as draft,
} from '../composables/useRecommendationDraft'
import {
  hasMatchingRecommendationRequest,
  isRecommendationBusy,
  isRecommendationUnresolved,
  recommendationOperations,
  recoverRecommendation,
  startRecommendation,
} from '../composables/useRecommendationOperations'
import { useRequest } from '../composables/useRequest'
import {
  recommendationDateRange,
  recommendationItemKey,
  recommendationLockLimit,
  recommendationRequest,
  recommendationSourceLabel,
} from '../recommendationConditions'
import AppImage from './AppImage.vue'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import { nextIdea, featured } from '../outfitIdeas'
import RecommendationPixel from './RecommendationPixel.vue'
import RecommendationLockPicker from './RecommendationLockPicker.vue'
import RecommendationOperationStatus from './RecommendationOperationStatus.vue'
import RecommendationTravelFields from './RecommendationTravelFields.vue'

const router = useRouter()
const sceneChoices = ['日常', '通勤', '约会', '运动', '旅行']
const idea = ref(nextIdea())
function acceptIdea(event) {
  if (!idea.value || draft.sceneText || submitting.value || event.isComposing || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey) return
  event.preventDefault()
  draft.sceneText = idea.value
  sceneInput.value?.focus()
}
function toggleScene(word) {
  const parts = draft.sceneText.split('，')
  const current = sceneChoices.includes(parts[0]) ? parts.shift() : ''
  if (current !== word) parts.unshift(word)
  const next = parts.filter(Boolean).join('，')
  if (next.length <= 300) return next
  validation.value = '添加场合后超过 300 字，请先缩短需求。'
  return draft.sceneText
}
const validation = ref('')
const sceneInput = ref()
const openLocks = ref(false)
const scopeNotice = ref('')
const continueWithoutWeather = ref(false)
const range = ref(recommendationDateRange())
const mixed = computed(() => draft.scope === 'owned_and_wish')
const body = computed(() => ({ sceneText: draft.sceneText.trim(), styleText: draft.styleText.trim() }))
const wishes = useRequest(fetchWishlist)
const wishList = computed(() => wishes.data.value?.list || [])
const availableWishes = computed(() => wishList.value.filter((wish) => wish.available).length)
const weather = useRequest((signal, cityId, date) => fetchRecommendationWeather(cityId, date, signal))
const selectedCity = computed(() => draft.destination)
const selectedDate = computed(() => draft.travelDate ?? range.value.today)
const dateValid = computed(() => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(selectedDate.value)) return false
  const date = new Date(selectedDate.value + 'T00:00:00Z')
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === selectedDate.value
})
const inForecastRange = computed(
  () =>
    dateValid.value && selectedDate.value >= range.value.today && selectedDate.value <= range.value.latest,
)
const canQueryWeather = computed(() => !!selectedCity.value?.cityId && inForecastRange.value)
const weatherUnavailable = computed(() => {
  if (!selectedCity.value) return '选择城市后可查询天气。'
  if (!selectedCity.value.cityId) return '请重新选择城市。'
  if (!inForecastRange.value) return '仅支持查询北京时间今天至未来 14 天的预报。'
  return ''
})
const weatherIssue = computed(() => {
  if (!selectedCity.value) return ''
  if (!dateValid.value || selectedDate.value < range.value.today) return '请选择今天或之后的日期。'
  if (!selectedCity.value.cityId || weather.failure.value?.code === 50302) return '无法识别城市，请重新选择。'
  return ''
})
const canFallback = computed(() =>
  !!selectedCity.value && !weatherIssue.value && (!inForecastRange.value || weather.failure.value?.code === 50301),
)
const weatherSummary = computed(() => {
  if (weather.busy.value) return '正在查询'
  if (weather.data.value) return '已获取'
  if (weather.failure.value?.code === 50301) return '天气暂不可用'
  if (weather.error.value) return '查询失败'
  if (selectedCity.value && weatherUnavailable.value) return '暂无法查询'
  return '尚未获取'
})
const verify = useRequest(async (signal, locks) => {
  const own = locks.filter((item) => item.source === 'owned')
  const wish = locks.filter((item) => item.source === 'wish')
  const [inventory, wishlist] = await Promise.all([
    own.length ? fetchRecommendationInventory(own, signal) : null,
    wish.length ? fetchWishlist(signal) : null,
  ])
  const available = new Set(
    wishlist?.list.filter((item) => item.available && item.snapshot?.category).map((item) => item.id),
  )
  return locks.filter((item) =>
    item.source === 'owned' ? !!inventory.byId.get(item.id)?.category : available.has(item.id),
  )
})
const operations = computed(() => recommendationOperations())
const visibleOperations = computed(() =>
  operations.value.filter(record => record.status !== 'success'),
)
const generating = computed(() => operations.value.some(isRecommendationBusy))
const submitting = computed(() => generating.value || verify.busy.value)
const currentRequest = computed(() =>
  weatherIssue.value ? null : recommendationRequest(draft, range.value.today),
)
const sameRequestPending = computed(
  () => !!currentRequest.value && hasMatchingRecommendationRequest('', currentRequest.value),
)
const hasUnresolved = computed(() => operations.value.some(isRecommendationUnresolved))
const initialRequest = operations.value.find(isRecommendationUnresolved)
if (
  initialRequest &&
  !draft.sceneText &&
  !draft.styleText &&
  !draft.manualWeather &&
  !selectedCity.value &&
  !draft.locks.length &&
  !draft.resultId
) {
  loadRecommendationConditions(initialRequest)
}
// Keep older, two-field history editable when returning to the new single input.
watch(() => draft.styleText, style => {
  if (style) {
    draft.sceneText = [...new Set([draft.sceneText, style].filter(Boolean))].join('，')
    draft.styleText = ''
  }
}, { immediate: true })
let active = true
onScopeDispose(() => {
  active = false
})

watch(body, () => {
  validation.value = ''
})
watch(
  mixed,
  (value) => {
    if (value) wishes.run()
    else wishes.cancel()
  },
  { immediate: true },
)
watch(
  [selectedCity, selectedDate, () => session.viewerVersion],
  () => {
    weather.cancel()
    continueWithoutWeather.value = false
    validation.value = ''
    if (canQueryWeather.value) readWeather()
  },
  { immediate: true },
)

function readWeather() {
  if (canQueryWeather.value && !weather.busy.value) {
    continueWithoutWeather.value = false
    weather.cancel()
    weather.run(selectedCity.value.cityId, selectedDate.value)
  }
}

function selectCity(city) {
  range.value = recommendationDateRange()
  draft.manualWeather = ''
  draft.destination = city
  if (!city) draft.travelDate = null
}

function selectWeather(condition) {
  selectCity(null)
  draft.manualWeather = condition
  validation.value = ''
}

function setScope(scope) {
  if (draft.scope === scope) return
  draft.scope = scope
  scopeNotice.value = ''
  if (scope === 'owned' && draft.locks.some((item) => item.source === 'wish')) {
    draft.locks = draft.locks.filter((item) => item.source === 'owned')
    scopeNotice.value = '已移除本次指定的心愿衣物。'
  }
  validation.value = ''
}

function toggleLock(lock) {
  if (submitting.value || (lock.source === 'wish' && !mixed.value)) return
  const key = recommendationItemKey(lock)
  if (draft.locks.some((item) => recommendationItemKey(item) === key)) {
    draft.locks = draft.locks.filter((item) => recommendationItemKey(item) !== key)
  } else if (draft.locks.length < recommendationLockLimit) draft.locks.push(lock)
}

function setAccessories(enabled) {
  draft.includeAccessories = enabled
  if (!enabled) draft.locks = draft.locks.filter(item => item.category !== 'accessory')
  validation.value = ''
}

function readyToGenerate() {
  validation.value = ''
  range.value = recommendationDateRange()
  if (body.value.sceneText.length > 300) {
    validation.value = '请将穿搭想法缩短到 300 字以内。'
    sceneInput.value?.focus()
    return false
  }
  if (draft.locks.length > recommendationLockLimit) {
    validation.value = '最多指定 ' + recommendationLockLimit + ' 件单品。'
    return false
  }
  if (!selectedCity.value) {
    if (body.value.sceneText || body.value.styleText || draft.manualWeather || draft.locks.length) return true
    validation.value = '请选择场景、风格、天气或单品中的任意一项。'
    sceneInput.value?.focus()
    return false
  }
  if (weatherIssue.value) {
    document
      .getElementById(
        !dateValid.value || selectedDate.value < range.value.today
          ? 'recommend-travel-date'
          : 'recommend-destination',
      )
      ?.focus()
    return false
  }
  if (weather.data.value || (canFallback.value && continueWithoutWeather.value)) return true
  validation.value = canFallback.value
    ? '请确认天气不可用时是否继续推荐。'
    : weather.error.value
      ? '请根据天气的提示重试或调整条件。'
      : weather.busy.value
        ? '请等待天气查询完成。'
        : '请先获取天气。'
  return false
}

async function submit() {
  if (submitting.value || sameRequestPending.value || !readyToGenerate()) return
  if (!session.user?.id) {
    validation.value = '暂时无法确认当前账号，请重新加载资料后再生成。'
    return
  }
  if (draft.locks.length) {
    const verified = await verify.run([...draft.locks])
    if (!active) return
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
  if (!readyToGenerate()) return
  const result = await startRecommendation(currentRequest.value, {
    cityName: selectedCity.value?.cityName || '',
    lockNames: draft.locks.map((item) => item.name),
    lockCategories: draft.locks.map((item) => item.category),
  })
  if (active && result) await openResult(result)
}

function matchesCurrentRequest(operation) {
  return !!currentRequest.value && JSON.stringify(currentRequest.value) === JSON.stringify(operation.body)
}

function rememberResult(result) {
  if (matchesCurrentRequest(result)) {
    draft.resultId = result.resultId
  }
}

async function openResult(result) {
  rememberResult(result)
  await router.push('/outfit/results/' + encodeURIComponent(result.resultId))
}

async function recover(key) {
  if (submitting.value) return
  const result = await recoverRecommendation(key)
  if (active && result) await openResult(result)
}
</script>

<template>
  <div class="official-recommendation" :class="{ 'has-result': !!$slots.default }">
    <header class="recommendation-lead">
      <div>
        <h1 class="display">穿搭推荐</h1>
      </div>
      <div class="history-links">
        <RouterLink to="/outfit/history" class="text-button"><AppIcon name="clock" />历史记录</RouterLink>
      </div>
    </header>
    <div class="stylist-layout">
      <form class="recommendation-conditions" novalidate @submit.prevent="submit">
        <div class="condition-fields">
          <section class="condition-panel field prompt-panel">
            <h2 id="idea-title" class="section-title">今天想怎么穿？</h2>
            <div class="idea-box">
              <textarea id="scene" aria-labelledby="idea-title" ref="sceneInput" v-model="draft.sceneText" class="control"
                :placeholder="idea" maxlength="300" :disabled="submitting"
                @keydown.tab="acceptIdea" @keydown.esc="idea = ''" />
              <div class="idea-tools" v-if="!draft.sceneText">
                <button v-if="idea" type="button" :disabled="submitting" @click="acceptIdea"><kbd>Tab</kbd> 采用灵感</button>
                <button type="button" :disabled="submitting" @click="idea = nextIdea(idea)">↻ 换一句</button>
              </div>
            </div>
            <div class="choice-wrap">
              <button
                v-for="word in sceneChoices"
                :key="word"
                type="button"
                class="choice"
                :aria-pressed="draft.sceneText.split('，')[0] === word"
                :disabled="submitting"
                @click="draft.sceneText = toggleScene(word)"
              >
                <span>{{ word }}</span>
              </button>
            </div>
          </section>
          <RecommendationTravelFields
            v-model:continue-without-weather="continueWithoutWeather"
            class="condition-panel"
            :city="selectedCity"
            :manual-weather="draft.manualWeather"
            :date="selectedDate"
            :range="range"
            :weather-issue="weatherIssue"
            :forecast="weather.data.value"
            :weather-busy="weather.busy.value"
            :weather-problem="weather.error.value"
            :weather-unavailable="weatherUnavailable"
            :weather-status="weatherSummary"
            :weather-fallback="canFallback"
            :disabled="submitting"
            @city="selectCity"
            @weather="selectWeather"
            @date="draft.travelDate = $event"
            @retry="readWeather"
          />
          <section class="condition-panel stack" aria-labelledby="recommend-lock-heading">
            <div class="condition-heading">
              <h2 id="recommend-lock-heading" class="section-title">指定单品</h2>
              <AppButton variant="secondary" :disabled="submitting" @click="openLocks = true"
                >＋ 选择衣物{{ draft.locks.length ? " · " + draft.locks.length : "" }}</AppButton
              >
            </div>
            <ul v-if="draft.locks.length" class="condition-lock-list">
              <li v-for="item in draft.locks" :key="recommendationItemKey(item)">
                <AppImage v-if="item.thumb" class="avatar medium" :path="item.thumb" /><span class="wrap"
                  >{{ item.name }}
                  <small class="meta">{{ recommendationSourceLabel(item.source) }}</small></span
                >
                <button
                  type="button"
                  class="text-button"
                  :aria-label="'取消指定 ' + item.name"
                  :disabled="submitting"
                  @click="toggleLock(item)"
                >
                  移除
                </button>
              </li>
            </ul>
          </section>
          <div class="outfit-switches">
            <label>加入配饰
              <input type="checkbox" role="switch" :checked="draft.includeAccessories" :disabled="submitting"
                @change="setAccessories($event.target.checked)" />
            </label>
            <label>包含心愿衣橱
              <input type="checkbox" role="switch" :checked="mixed" :disabled="submitting"
                @change="setScope($event.target.checked ? 'owned_and_wish' : 'owned')" />
            </label>
            <p v-if="scopeNotice" class="meta" role="status">{{ scopeNotice }}</p>
            <p v-if="mixed && wishes.busy.value" class="meta" role="status">正在核对心愿衣物…</p>
            <p v-else-if="mixed && wishes.error.value" class="body-small muted">
              暂时无法核对心愿。<button
                type="button"
                class="text-button"
                :disabled="submitting"
                @click="wishes.run()"
              >
                重新读取心愿
              </button>
            </p>
            <p v-else-if="mixed && wishes.data.value && !availableWishes" class="body-small muted">
              暂无可用心愿衣物，本次仍可用本人衣物搭配。
            </p>
            <p v-else-if="mixed && availableWishes" class="body-small muted">
              当前有 {{ availableWishes }} 件有效心愿。心愿衣物仍属于原作者。
            </p>
          </div>
        </div>
        <aside class="condition-summary stack" aria-label="生成穿搭">
          <p v-if="validation" id="recommend-input-error" class="notice is-error wrap" role="alert">
            {{ validation }}
          </p>
          <RecommendationOperationStatus
            v-for="operation in visibleOperations"
            :key="operation.key"
            :operation="operation"
            :compact="matchesCurrentRequest(operation) && (!!selectedCity || operation.day === range.today)"
            :recovery-busy="submitting"
            :result-link="
              operation.resultId ? '/outfit/results/' + encodeURIComponent(operation.resultId) : undefined
            "
            @recover="recover"
            @view="rememberResult"
          />
          <p v-if="sameRequestPending && !submitting" class="meta">如需另起一条推荐，请先调整条件。</p>
          <AppButton
            v-if="!sameRequestPending || submitting"
            type="submit"
            class="full"
            :busy="submitting"
            :disabled="!!weatherIssue || weather.busy.value"
            :aria-describedby="weatherIssue ? 'recommend-travel-issue' : undefined"
          >
            <AppIcon name="sparkle" />{{
              weather.busy.value ? '正在查询天气' : verify.busy.value
                ? '正在核对指定衣物'
                : generating
                  ? '正在处理推荐'
                  : hasUnresolved
                    ? '按当前条件生成新搭配'
                    : '生成搭配'
            }}
          </AppButton>
        </aside>
      </form>
      <div class="stylist-display" :aria-busy="submitting">
        <slot>
          <section class="inspiration">
            <div class="inspiration-heading"><AppIcon name="sparkle"/> 今日灵感</div>
            <h2>薄荷与驼色的周末漫步</h2>
            <div class="inspiration-art">
              <RecommendationPixel :result="{items: featured}" sample />
              <div class="inspiration-shots">
                <img v-for="piece in featured" :key="piece.pixelId" :alt="piece.name"
                  :src="'/outfit-demo/assets/items/' + piece.pixelId + '.png'" referrerpolicy="no-referrer" />
              </div>
            </div>
            <p>薄荷绿的方领短袖配上驼色短裙，湖青托特包呼应上衣。换上轻便的板鞋，去逛一趟周末市集吧。</p>
          </section>
        </slot>
        <div v-if="submitting" class="requesting" role="status">
          <AppIcon name="hanger" />正在生成新搭配
        </div>
      </div>
    </div>
    <RecommendationLockPicker
      v-model="openLocks"
      :mixed="mixed"
      :exclude-accessories="!draft.includeAccessories"
      :selected="draft.locks"
      :wishes="wishList"
      :wish-busy="wishes.busy.value"
      :wish-error="wishes.error.value"
      @confirm="draft.locks = $event"
      @retry="wishes.run"
    />
  </div>
</template>

<style scoped>
.recommendation-lead {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 16px;
}
.recommendation-lead p {
  margin-top: 6px;
}
.recommendation-conditions,
.condition-fields {
  display: grid;
  gap: 10px;
  min-width: 0;
}
.condition-panel,
.condition-summary {
  min-width: 0;
  padding: clamp(11px, 1.45vw, 17px);
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
}
.condition-panel {
  gap: 8px;
  background: var(--white);
}
.condition-panel textarea {
  min-height: 62px;
}
.condition-heading,
.condition-lock-list li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 12px;
}
.condition-lock-list {
  display: grid;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.condition-lock-list li + li {
  border-top: 1px solid var(--line);
}
.condition-summary {
  background: var(--oat);
  align-self: start;
}
</style>
