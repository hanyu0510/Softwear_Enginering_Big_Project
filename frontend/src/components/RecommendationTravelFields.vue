<script setup>
import { computed, ref, watch } from 'vue'
import { searchRecommendationCities } from '../api/recommendation'
import { useRequest } from '../composables/useRequest'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppSheet from './AppSheet.vue'
import RecommendationWeatherCard from './RecommendationWeatherCard.vue'
import StatusPanel from './StatusPanel.vue'

const props = defineProps({
  travel: Boolean,
  city: Object,
  date: String,
  range: { type: Object, required: true },
  forecast: Object,
  weatherBusy: Boolean,
  weatherProblem: String,
  weatherUnavailable: String,
  weatherStatus: String,
  weatherFallback: Boolean,
  travelIssue: String,
  disabled: Boolean,
})
const emit = defineEmits(['mode', 'city', 'date', 'retry'])
const continueWithoutWeather = defineModel('continueWithoutWeather', { type: Boolean, default: false })
const wantsWeather = defineModel('wantsWeather', { type: Boolean, default: true })
const showCities = ref(false)
const keyword = ref('')
const searched = ref(false)
const {
  data: cities,
  busy,
  error,
  run,
  cancel,
} = useRequest((signal, term) => searchRecommendationCities(term, signal))
const commonCities = ['深圳', '上海', '北京', '杭州', '成都', '广州', '南京', '武汉']
const localCities = computed(() => {
  const term = keyword.value.trim()
  const matches = commonCities.filter((city) => city.includes(term) || term.includes(city))
  return matches.length ? matches : commonCities
})
const cityLabel = computed(() => (props.travel ? '旅行目的地' : '所在城市'))
const validTerm = computed(() => Array.from(keyword.value.trim()).length >= 2)

watch(keyword, () => {
  cancel()
  searched.value = false
})
watch(showCities, (value) => {
  cancel()
  searched.value = false
  if (value) keyword.value = ''
})

function search() {
  if (!validTerm.value || busy.value) return
  searched.value = true
  run(keyword.value.trim())
}

function select(city) {
  if (!city.cityId && !city.local) return
  emit('city', city)
  showCities.value = false
}

function clearCity() {
  emit('city', null)
  showCities.value = false
}
</script>

<template>
  <section class="travel-conditions stack" aria-labelledby="recommend-travel-heading">
    <h2 id="recommend-travel-heading" class="section-title"><AppIcon name="sun" />日期与天气</h2>
    <div class="choice-wrap recommend-mode-options" role="group" aria-label="搭配类型">
      <button
        type="button"
        class="choice"
        :aria-pressed="!travel"
        :disabled="disabled"
        @click="$emit('mode', false)"
      >
        <span>日常搭配</span>
      </button>
      <button
        type="button"
        class="choice"
        :aria-pressed="travel"
        :disabled="disabled"
        @click="$emit('mode', true)"
      >
        <span>旅行搭配</span>
      </button>
    </div>
    <div class="travel-fields">
      <div class="field">
        <span id="recommend-city-label" class="field-label">{{ cityLabel }}</span>
        <AppButton
          id="recommend-destination"
          variant="secondary"
          :disabled="disabled"
          aria-labelledby="recommend-city-label recommend-city-value"
          aria-haspopup="dialog"
          @click="showCities = true"
        >
          <AppIcon name="search" /><span id="recommend-city-value">{{ city?.cityName || '选择城市' }}</span>
        </AppButton>
        <p v-if="city?.local" class="meta">本地选择 · 仅保存到前端</p>
        <p v-else-if="city?.region || city?.country" class="meta wrap">
          {{ [city.region, city.country].filter(Boolean).join(' · ') }}
        </p>
        <button
          v-if="city"
          type="button"
          class="text-button clear-city"
          :disabled="disabled"
          @click="clearCity"
        >
          清除城市
        </button>
      </div>
      <div class="field">
        <label for="recommend-travel-date">{{ travel ? '出行日期' : '搭配日期' }}</label>
        <input
          id="recommend-travel-date"
          class="control"
          type="date"
          :value="date"
          :disabled="disabled"
          :min="travel ? range.today : undefined"
          @change="$emit('date', $event.target.value)"
        />
      </div>
    </div>
    <div class="weather-preference">
      <label class="weather-switch">
        <input
          v-model="wantsWeather"
          type="checkbox"
          role="switch"
          :disabled="disabled"
          aria-describedby="recommend-weather-policy"
        />
        <span class="weather-switch-track" aria-hidden="true"></span>
        参考当地天气
      </label>
      <p id="recommend-weather-policy" class="meta wrap">
        {{
          !travel
            ? '可查询当地天气。所选城市、日期和天气暂未用于日常推荐。'
            : wantsWeather
              ? '旅行推荐生成时会尝试参考目的地天气。'
              : '已关闭天气偏好。当前旅行推荐仍会尝试参考目的地天气。'
        }}
      </p>
    </div>
    <p v-if="travelIssue" id="recommend-travel-issue" class="notice body-small" role="status">
      {{ travelIssue }}
    </p>
    <RecommendationWeatherCard
      v-if="city || weatherBusy || weatherProblem"
      :city="city"
      :date="date"
      :forecast="forecast"
      :busy="weatherBusy"
      :disabled="disabled"
      :problem="weatherProblem"
      :unavailable="weatherUnavailable"
      :status="weatherStatus"
      @fetch="$emit('retry')"
    />
    <label v-if="weatherFallback" class="recommend-weather-consent">
      <input v-model="continueWithoutWeather" type="checkbox" :disabled="disabled" />
      保留目的地与日期，天气不可用时继续推荐
    </label>
    <AppSheet v-model="showCities" :title="travel ? '选择旅行目的地' : '选择所在城市'">
      <div class="travel-city-search">
        <label class="visually-hidden" for="recommend-city-keyword">城市名称</label>
        <input
          id="recommend-city-keyword"
          v-model="keyword"
          class="control"
          type="search"
          maxlength="80"
          placeholder="输入至少两个字符"
          @keydown.enter.prevent.stop="search"
        />
        <AppButton variant="secondary" :disabled="!validTerm" :busy="busy" @click="search">搜索</AppButton>
      </div>
      <p v-if="city" class="city-current meta">
        已选 {{ city.cityName }}
        <button type="button" class="text-button" @click="clearCity">清除城市</button>
      </p>
      <StatusPanel v-if="busy" loading title="正在搜索城市" />
      <StatusPanel v-else-if="error" error retry title="城市搜索暂不可用" :message="error" @retry="search" />
      <ul v-else-if="cities?.length" class="sheet-options city-list">
        <li v-for="item in cities" :key="item.cityId">
          <button type="button" :aria-pressed="city?.cityId === item.cityId" @click="select(item)">
            <span
              >{{ item.cityName }}
              <small class="meta">{{ [item.region, item.country].filter(Boolean).join(' · ') }}</small></span
            >
            <AppIcon v-if="city?.cityId === item.cityId" name="check" />
          </button>
        </li>
      </ul>
      <div v-else-if="searched && cities" class="travel-city-help">
        <p class="body-small muted" role="status">暂未找到匹配城市。</p>
        <div class="local-cities">
          <p class="body-small">本地常用城市</p>
          <p class="meta">仅保存前端选择，暂不能查询天气或用作旅行目的地。</p>
          <div class="choice-wrap">
            <button
              v-for="name in localCities"
              :key="name"
              type="button"
              class="choice"
              :aria-pressed="!!city?.local && city.cityName === name"
              @click="select({ cityName: name, local: true })"
            >
              {{ name }}
            </button>
          </div>
        </div>
      </div>
      <p v-else class="body-small muted travel-city-help">输入城市名称，再从搜索结果选择。</p>
    </AppSheet>
  </section>
</template>

<style scoped>
.travel-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: start;
  gap: 10px;
}
.travel-fields .field,
.travel-city-search input {
  min-width: 0;
}
.travel-fields .control {
  min-width: 0;
  padding-inline: 7px;
}
.travel-fields .button {
  white-space: normal;
  max-width: 100%;
  justify-content: flex-start;
}
.clear-city {
  justify-self: start;
}
.travel-city-search {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 8px;
}
.travel-city-help {
  margin-top: 12px;
}
.city-current {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.city-list button {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.local-cities {
  display: grid;
  gap: 6px;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}
.weather-preference {
  display: grid;
  gap: 2px;
}
.weather-switch {
  display: flex;
  align-items: center;
  gap: 9px;
  width: fit-content;
  min-height: var(--touch);
  cursor: pointer;
  position: relative;
}
.weather-switch input {
  position: absolute;
  width: 38px;
  height: 24px;
  margin: 0;
  opacity: 0;
}
.weather-switch-track {
  width: 38px;
  height: 22px;
  border: 1px solid var(--line);
  border-radius: 99px;
  background: var(--oat);
  padding: 3px;
}
.weather-switch-track::before {
  content: '';
  display: block;
  border-radius: 50%;
  width: 14px;
  height: 14px;
  background: var(--muted);
}
.weather-switch input:checked + .weather-switch-track {
  background: var(--brand-pressed);
  border-color: var(--brand-pressed);
}
.weather-switch input:checked + .weather-switch-track::before {
  transform: translateX(16px);
  background: var(--paper);
}
.weather-switch input:focus-visible + .weather-switch-track {
  outline: 2px solid var(--brand-pressed);
  outline-offset: 2px;
}
.weather-switch input:disabled + .weather-switch-track {
  opacity: 0.65;
}
.recommend-weather-consent {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: var(--touch);
  font-size: 0.875rem;
}
@media (max-width: 360px) {
  .travel-fields {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
