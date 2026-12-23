<script setup>
import { computed, onScopeDispose, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { fetchRecommendationInventory, fetchRecommendationWeather, parseScene } from '../api/recommendation'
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
import VisualizationDrawer from './VisualizationDrawer.vue'
import RecommendationLockPicker from './RecommendationLockPicker.vue'
import RecommendationOperationStatus from './RecommendationOperationStatus.vue'
import RecommendationParsed from './RecommendationParsed.vue'
import RecommendationTravelFields from './RecommendationTravelFields.vue'

const router = useRouter()
const sceneChoices = ['日常', '通勤', '约会', '运动', '旅行']
const styleChoices = ['极简', '复古', '街头', '学院', '美拉德']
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
const preview = useRequest((signal, input) => parseScene(input, signal))
const wishes = useRequest(fetchWishlist)
const wishList = computed(() => wishes.data.value?.list || [])
const availableWishes = computed(() => wishList.value.filter((wish) => wish.available).length)
const weather = useRequest((signal, cityId, date) => fetchRecommendationWeather(cityId, date, signal))
const selectedCity = computed({
  get: () => (draft.travel ? draft.destination : draft.dailyCity),
  set: (value) => {
    if (draft.travel) draft.destination = value
    else draft.dailyCity = value
  },
})
const selectedDate = computed({
  get: () => (draft.travel ? draft.travelDate : draft.dailyDate) ?? range.value.today,
  set: (value) => {
    if (draft.travel) draft.travelDate = value
    else draft.dailyDate = value
  },
})
const wantsWeather = computed({
  get: () => (draft.travel ? draft.travelWeather : draft.dailyWeather),
  set: (value) => {
    if (draft.travel) draft.travelWeather = value
    else draft.dailyWeather = value
  },
})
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
  if (!selectedCity.value.cityId) return '本地选项没有可查询的城市标识，暂无法获取真实天气。'
  if (!inForecastRange.value) return '仅支持查询北京时间今天至未来 14 天的预报。'
  return ''
})
const travelIssue = computed(() => {
  if (!draft.travel) return ''
  if (!dateValid.value || selectedDate.value < range.value.today) return '出行日期须为今天或之后的有效日期。'
  if (!draft.destination?.cityId)
    return draft.destination
      ? '本地城市选择暂未用于推荐，请从在线搜索结果选择旅行目的地。'
      : '请从在线搜索结果选择旅行目的地。'
  if (weather.failure.value?.code === 50302) return '目的地无法识别，请从在线搜索结果重新选择。'
  return ''
})
const canFallback = computed(
  () =>
    draft.travel && !travelIssue.value && (!inForecastRange.value || weather.failure.value?.code === 50301),
)
const weatherSummary = computed(() => {
  if (weather.busy.value) return '正在查询'
  if (weather.data.value) return '已获取'
  if (weather.failure.value?.code === 50301) return '天气暂不可用'
  if (weather.error.value) return '查询失败'
  if (selectedCity.value && weatherUnavailable.value) return '暂无法查询'
  return '尚未获取'
})
const weatherPreferenceSummary = computed(() => {
  if (!draft.travel) return wantsWeather.value ? '自动查询 · 仅供查看' : '关闭 · 本次推荐不参考天气'
  if (!wantsWeather.value) return '手动查询 · 旅行推荐仍会尝试参考天气'
  return canFallback.value && continueWithoutWeather.value
    ? '天气不可用时仍可继续'
    : '生成时尝试参考目的地天气'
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
  operations.value.filter((record) => record.status !== 'success' || record.resultId !== draft.resultId),
)
const generating = computed(() => operations.value.some(isRecommendationBusy))
const submitting = computed(() => generating.value || verify.busy.value)
const currentRequest = computed(() =>
  draft.travel && travelIssue.value ? null : recommendationRequest(draft),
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
  !draft.travel &&
  !draft.locks.length &&
  !draft.resultId
) {
  loadRecommendationConditions(initialRequest)
}
let active = true
onScopeDispose(() => {
  active = false
})

watch(body, () => {
  preview.cancel()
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
  [() => draft.travel, selectedCity, selectedDate, () => session.viewerVersion],
  () => {
    weather.cancel()
    continueWithoutWeather.value = false
    validation.value = ''
    if (wantsWeather.value && canQueryWeather.value) readWeather()
  },
  { immediate: true },
)

watch(wantsWeather, (enabled) => {
  if (enabled && !weather.data.value) readWeather()
})

function readWeather() {
  if (canQueryWeather.value && !weather.busy.value) {
    continueWithoutWeather.value = false
    weather.cancel()
    weather.run(selectedCity.value.cityId, selectedDate.value)
  }
}

function setTravel(value) {
  if (draft.travel === value) return
  range.value = recommendationDateRange()
  if (value && draft.travelDate === null) draft.travelDate = range.value.today
  draft.travel = value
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
  if (!draft.travel) {
    if (draft.locks.length > recommendationLockLimit) {
      validation.value = '最多指定 ' + recommendationLockLimit + ' 件单品。'
      return false
    }
    if (body.value.sceneText || body.value.styleText || draft.locks.length) return true
    validation.value = '请填写场景、风格或指定单品。'
    sceneInput.value?.focus()
    return false
  }
  if (travelIssue.value) {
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
      ? '请根据目的地天气的提示重试或调整条件。'
      : weather.busy.value
        ? '请等待目的地天气查询完成。'
        : '请先获取目的地天气。'
  return false
}

async function submit() {
  if (submitting.value || sameRequestPending.value || !readyToGenerate()) return
  if (!session.user?.id) {
    validation.value = '暂时无法确认当前账号，请重新加载资料后再生成。'
    return
  }
  preview.cancel()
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
    cityName: draft.travel ? draft.destination.cityName : '',
    lockNames: draft.locks.map((item) => item.name),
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
        <VisualizationDrawer v-if="!$slots.default" />
        <RouterLink to="/outfit/history" class="button secondary">推荐历史</RouterLink>
      </div>
    </header>
    <RouterLink class="fitting-entry" to="/outfit/fitting-room">
      <AppIcon name="hanger" />
      <span><strong>{{ $slots.default ? '体验虚拟试衣间' : '虚拟试衣间' }}</strong>
        <small>{{ $slots.default ? '这里使用精选单品，与你的衣橱分开。' : '从精选单品中，搭配属于你的专属造型。' }}</small>
      </span>
      <AppIcon name="next" />
    </RouterLink>
    <div class="stylist-layout">
      <form class="recommendation-conditions" novalidate @submit.prevent="submit">
        <div class="condition-fields">
          <div class="assistant-mode" role="group" aria-label="搭配类型">
            <button
              type="button"
              class="mode-tab"
              :aria-pressed="!draft.travel"
              :disabled="submitting"
              @click="setTravel(false)"
            >
              <span>日常搭配</span>
            </button>
            <button
              type="button"
              class="mode-tab"
              :aria-pressed="draft.travel"
              :disabled="submitting"
              @click="setTravel(true)"
            >
              <span>旅行搭配</span>
            </button>
          </div>
          <section class="condition-panel field prompt-panel">
            <h2 class="section-title">今天想怎么穿？</h2>
            <label for="scene">今天有什么安排？</label>
            <textarea
              id="scene"
              ref="sceneInput"
              v-model="draft.sceneText"
              class="control"
              placeholder="例如：去看展，想穿得温柔一点，适合拍照，也方便走路。"
              maxlength="300"
              :disabled="submitting"
            />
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

          <RecommendationTravelFields v-if="draft.travel"
            v-model:continue-without-weather="continueWithoutWeather"
            v-model:wants-weather="wantsWeather"
            class="condition-panel"
            :travel="draft.travel"
            :city="selectedCity"
            :date="selectedDate"
            :range="range"
            :travel-issue="travelIssue"
            :forecast="weather.data.value"
            :weather-busy="weather.busy.value"
            :weather-problem="weather.error.value"
            :weather-unavailable="weatherUnavailable"
            :weather-status="weatherSummary"
            :weather-fallback="canFallback"
            :disabled="submitting"
            @mode="setTravel"
            @city="selectedCity = $event"
            @date="selectedDate = $event"
            @retry="readWeather"
          />
          <section class="condition-panel field">
            <h2 class="section-title">偏好风格</h2>
            <label for="outfit-style">想穿什么风格？</label>
            <input
              id="outfit-style"
              v-model="draft.styleText"
              class="control"
              placeholder="也可以自定义风格"
              maxlength="300"
              :disabled="submitting"
            />
            <div class="choice-wrap">
              <button
                v-for="word in ['', ...styleChoices]"
                :key="word"
                type="button"
                class="choice"
                :aria-pressed="draft.styleText === word"
                :disabled="submitting"
                @click="draft.styleText = draft.styleText === word ? '' : word"
              >
                <span>{{ word || '不限' }}</span>
              </button>
            </div>
          </section>
          <section class="condition-panel stack" aria-labelledby="recommend-lock-heading">
            <div class="condition-heading">
              <h2 id="recommend-lock-heading" class="section-title">指定单品</h2>
              <AppButton variant="secondary" :disabled="submitting" @click="openLocks = true"
                >选择衣物</AppButton
              >
            </div>
            <p class="body-small muted">
              选填，最多 {{ recommendationLockLimit }} 件。已指定 {{ draft.locks.length }} 件。
            </p>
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
          <details class="assistant-extra">
            <summary>更多搭配条件 <span>{{ mixed ? '含心愿衣橱' : '衣物来源、天气与解析' }}</span></summary>
            <div class="stack">
              <section class="condition-panel stack scope-choices" aria-labelledby="recommend-scope-heading">
                <h2 id="recommend-scope-heading" class="section-title">衣物来源</h2>
                <div class="choice-wrap recommend-mode-options" role="group" aria-label="推荐衣物来源">
                  <button
                    type="button"
                    class="choice"
                    :aria-pressed="!mixed"
                    :disabled="submitting"
                    @click="setScope('owned')"
                  >
                    <span>仅我的衣橱</span>
                  </button>
                  <button
                    type="button"
                    class="choice"
                    :aria-pressed="mixed"
                    :disabled="submitting"
                    @click="setScope('owned_and_wish')"
                  >
                    <span>我的衣橱与心愿衣橱</span>
                  </button>
                </div>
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
              </section>
              <RecommendationTravelFields v-if="!draft.travel"
                v-model:continue-without-weather="continueWithoutWeather"
                v-model:wants-weather="wantsWeather"
                class="condition-panel"
                :travel="draft.travel"
                :city="selectedCity"
                :date="selectedDate"
                :range="range"
                :travel-issue="travelIssue"
                :forecast="weather.data.value"
                :weather-busy="weather.busy.value"
                :weather-problem="weather.error.value"
                :weather-unavailable="weatherUnavailable"
                :weather-status="weatherSummary"
                :weather-fallback="canFallback"
                :disabled="submitting"
                @mode="setTravel"
                @city="selectedCity = $event"
                @date="selectedDate = $event"
                @retry="readWeather"
              />
              <div class="actions">
                <AppButton variant="secondary" :disabled="submitting" @click="inspectScene"
                  >查看场景解析</AppButton
                >
              </div>
              <p v-if="preview.busy.value" class="meta" role="status">正在解析场景</p>
              <p v-else-if="preview.error.value" class="notice is-error wrap" role="alert">
                {{ preview.error.value }}
              </p>
              <RecommendationParsed v-else-if="preview.data.value" :parsed="preview.data.value" />
              <details>
                <summary id="recommend-summary-heading">核对推荐条件</summary>
                <dl class="condition-summary-list">
                  <div>
                    <dt>搭配类型</dt>
                    <dd>{{ draft.travel ? '旅行搭配' : '日常搭配' }}</dd>
                  </div>
                  <div>
                    <dt>场景</dt>
                    <dd>{{ body.sceneText || '未填写' }}</dd>
                  </div>
                  <div>
                    <dt>{{ draft.travel ? '旅行目的地' : '所在城市' }}</dt>
                    <dd>
                      {{ selectedCity?.cityName || '未选择' }}
                      <small v-if="selectedCity && (!draft.travel || selectedCity.local)" class="meta"
                        >暂未用于本次推荐</small
                      >
                    </dd>
                  </div>
                  <div>
                    <dt>{{ draft.travel ? '出行日期' : '搭配日期' }}</dt>
                    <dd>
                      {{ selectedDate || '未选择' }}
                      <small v-if="!draft.travel && selectedDate" class="meta">前端选择 · 暂未用于本次推荐</small>
                    </dd>
                  </div>
                  <div>
                    <dt>参考天气</dt>
                    <dd>{{ weatherPreferenceSummary }}</dd>
                  </div>
                  <div>
                    <dt>天气查询</dt>
                    <dd>{{ weatherSummary }}</dd>
                  </div>
                  <div>
                    <dt>衣物来源</dt>
                    <dd>{{ mixed ? '我的衣橱与心愿衣橱' : '仅我的衣橱' }}</dd>
                  </div>
                  <div v-if="draft.locks.length">
                    <dt>指定衣物</dt>
                    <dd>
                      <ul class="condition-lock-list">
                        <li v-for="item in draft.locks" :key="recommendationItemKey(item)">
                          <span class="wrap"
                            >{{ item.name }}
                            <small class="meta">{{ recommendationSourceLabel(item.source) }}</small></span
                          >
                        </li>
                      </ul>
                    </dd>
                  </div>
                  <div v-else>
                    <dt>指定衣物</dt>
                    <dd>未指定</dd>
                  </div>
                  <div>
                    <dt>风格</dt>
                    <dd>{{ body.styleText || '未填写' }}</dd>
                  </div>
                </dl>
              </details>
            </div>
          </details>
        </div>
        <aside class="condition-summary stack" aria-label="生成穿搭">
          <p v-if="!draft.travel" id="recommend-daily-note" class="visually-hidden">
            日常推荐按北京时间当天生成，不会参考所选城市、日期或天气。
          </p>
          <p v-if="validation" id="recommend-input-error" class="notice is-error wrap" role="alert">
            {{ validation }}
          </p>
          <RecommendationOperationStatus
            v-for="operation in visibleOperations"
            :key="operation.key"
            :operation="operation"
            :compact="matchesCurrentRequest(operation) && (draft.travel || operation.day === range.today)"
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
            :disabled="!!travelIssue"
            :aria-describedby="
              !draft.travel ? 'recommend-daily-note' : travelIssue ? 'recommend-travel-issue' : undefined
            "
          >
            <AppIcon name="sparkle" />{{
              verify.busy.value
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
          <div class="waiting-look" :class="{ working: submitting }" role="status">
            <svg class="closet-art" viewBox="0 0 340 234" aria-hidden="true" fill="none">
              <ellipse cx="171" cy="126" rx="123" ry="94" fill="#fbecf7"/>
              <g stroke="#32172c" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
                <path d="M57 207h226M76 206V37q0-9 9-9h170q9 0 9 9v169"/>
                <path d="M128 28c0-11 17-12 17 0q0 6-8 11v9l-43 22h86l-43-22M195 28c0-11 17-12 17 0q0 6-8 11v9l-43 22h86l-43-22"/>
                <path fill="#f2b6dc" d="M186 57l-32 14-9 46 23 6 7-25-5 74q34 11 69 0l-5-74 8 25 21-7-9-45-32-14q-18 22-36 0Z"/>
                <path d="M205 69v105m14-85h11v13h-11z"/>
                <path fill="white" d="M120 56 88 71l-18 36 26 12 8-16-2 57h70l-2-57 9 16 26-12-19-36-32-15q-17 26-34 0Z"/>
                <path d="M114 60q23 32 46 0m-57 92h68"/>
              </g>
              <path fill="#d75b9f" d="M40 65q1 22 19 23-18 2-19 22-3-20-20-22 17-1 20-23M286 120q3 31 29 32-26 3-29 33-3-30-29-33 26-1 29-32"/>
            </svg>
            <h2 class="section-title">{{ submitting ? '正在为你挑选合适的单品…' : '告诉我今天的安排' }}</h2>
            <p>{{ submitting ? '正在核对场景和衣橱单品' : '写下需求，或从喜欢的单品开始搭配。' }}</p>
            <RouterLink v-if="!submitting" to="/wardrobe" class="button secondary">查看我的衣橱</RouterLink>
          </div>
        </slot>
        <div v-if="$slots.default && submitting" class="requesting" role="status">
          <AppIcon name="hanger" />正在生成新搭配
        </div>
      </div>
    </div>
    <RecommendationLockPicker
      v-model="openLocks"
      :mixed="mixed"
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
.fitting-entry { display:flex; align-items:center; gap:12px; padding:12px 16px; border-radius:20px; margin-bottom:16px; background:linear-gradient(115deg,#fbddec,#fff6fa); color:#32152c }
.fitting-entry span { flex:1 }
.fitting-entry small { display:block; font-size:12px; margin-top:3px; color:#70445b }
.fitting-entry :deep(svg:first-child) { width:32px; height:32px }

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
.recommendation-conditions :deep(.recommend-mode-options) {
  gap: 6px 8px;
}
.recommendation-conditions :deep(.recommend-mode-options .choice span) {
  display: grid;
  place-items: center;
  min-height: var(--touch);
  padding: 6px 12px;
  border-radius: var(--radius);
  font-size: 0.875rem;
}
.recommendation-conditions :deep(.recommend-mode-options .choice[aria-pressed='true'] span) {
  color: var(--white);
  background: var(--brand-pressed);
  border-color: var(--brand-pressed);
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
.condition-summary-list {
  display: grid;
  margin: 0;
}
.condition-summary-list > div {
  display: grid;
  grid-template-columns: 4.5em minmax(0, 1fr);
  gap: 8px;
  padding: 7px 0;
}
.condition-summary-list > div + div {
  border-top: 1px solid var(--line);
}
.condition-summary-list dt {
  color: var(--muted);
  font-size: 0.8125rem;
}
.condition-summary-list dd {
  margin: 0;
  font-size: 0.875rem;
  overflow-wrap: anywhere;
}
.condition-summary-list dd > small {
  display: block;
  margin-top: 2px;
}
@media (min-width: 900px) {
  .recommendation-conditions {
    grid-template-columns: minmax(0, 1.65fr) minmax(0, 1fr);
    gap: clamp(16px, 2vw, 28px);
    align-items: start;
  }
}
@media (min-width: 900px) and (min-height: 640px) {
  .condition-summary {
    position: sticky;
    top: calc(var(--top) + 10px);
    max-height: calc(100vh - var(--top) - 26px);
    overflow: auto;
  }
}
</style>
