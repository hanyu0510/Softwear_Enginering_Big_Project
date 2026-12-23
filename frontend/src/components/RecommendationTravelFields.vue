<script setup>
import { computed, ref, watch } from 'vue'
import { searchRecommendationCities } from '../api/recommendation'
import { useRequest } from '../composables/useRequest'
import { manualWeatherIcons } from '../recommendationConditions'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppSheet from './AppSheet.vue'
import RecommendationWeatherCard from './RecommendationWeatherCard.vue'
import StatusPanel from './StatusPanel.vue'

const props = defineProps({
  city: Object,
  manualWeather: String,
  date: String,
  range: { type: Object, required: true },
  forecast: Object,
  weatherBusy: Boolean,
  weatherProblem: String,
  weatherUnavailable: String,
  weatherStatus: String,
  weatherFallback: Boolean,
  weatherIssue: String,
  disabled: Boolean,
})
const emit = defineEmits(['city', 'date', 'weather', 'retry'])
const continueWithoutWeather = defineModel('continueWithoutWeather', { type: Boolean, default: false })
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
const cityMode = ref(!!props.city)
const popular = [
  { label: '国内', cities: [['上海','🏙️'], ['北京','🏯'], ['深圳','🌆'], ['杭州','🍃'], ['成都','🐼'], ['广州','🌺']] },
  { label: '海外', cities: [['东京','🌸'], ['巴黎','🗼'], ['纽约','🗽'], ['伦敦','🎡'], ['首尔','🏮'], ['新加坡','🌿']] },
]
watch(() => props.city, city => { if (city) cityMode.value = true })
function chooseMode(mode) {
  cityMode.value = mode === 'city'
  if (cityMode.value) showCities.value = true
  else if (props.city) clearCity()
}
async function choosePopular(name) {
  keyword.value = name
  searched.value = true
  const rows = await run(name)
  if (showCities.value && keyword.value === name && rows?.length) select(rows[0])
}
const validTerm = computed(() => Array.from(keyword.value.trim()).length >= 2)

watch(keyword, () => {
  cancel()
  searched.value = false
}, { flush: 'sync' })
watch(showCities, (value) => {
  cancel()
  searched.value = false
  if (value) keyword.value = ''
  else if (!props.city) cityMode.value = false
})

function search() {
  if (!validTerm.value || busy.value) return
  searched.value = true
  run(keyword.value.trim())
}

function select(city) {
  if (!city.cityId) return
  emit('city', city)
  showCities.value = false
}

function clearCity() {
  cityMode.value = false
  emit('city', null)
  showCities.value = false
}
</script>

<template>
  <section class="travel-conditions stack" aria-labelledby="recommend-travel-heading">
    <h2 id="recommend-travel-heading" class="section-title">天气与城市</h2>
    <div class="weather-modes" role="group" aria-label="选择参考方式">
      <button type="button" :disabled="disabled" :aria-pressed="!cityMode"
        @click="chooseMode('manual')"><AppIcon name="sun" />手选天气</button>
      <button type="button" :disabled="disabled" :aria-pressed="cityMode"
        @click="chooseMode('city')"><AppIcon name="globe" />按城市查询</button>
    </div>
    <div v-if="!cityMode" class="choice-wrap weather-choices" role="group" aria-label="手选天气">
      <button type="button" class="choice" :aria-pressed="!city && !manualWeather"
        :disabled="disabled" @click="emit('weather', '')"><span>不限</span></button>
      <button v-for="(icon, condition) in manualWeatherIcons" :key="condition" type="button" class="choice"
        :aria-pressed="manualWeather === condition" :disabled="disabled"
        @click="emit('weather', manualWeather === condition ? '' : condition)">
        <span><AppIcon :name="icon" />{{ condition }}</span>
      </button>
    </div>
    <div v-if="cityMode && !city" class="city-empty">
      <button id="recommend-destination" type="button" class="control city-button" :disabled="disabled"
        aria-haspopup="dialog" @click="showCities = true"><AppIcon name="search" />选择城市</button>
      <p>选定城市后自动查询天气，搭配也会参考城市风格。</p>
    </div>
    <div v-if="cityMode && city" class="travel-fields">
      <button id="recommend-destination" type="button" class="control city-button" :disabled="disabled"
        aria-haspopup="dialog" :aria-label="city ? '更换城市 ' + city.cityName : '选择城市'" @click="showCities = true">
        <AppIcon name="search" /><span>{{ city?.cityName || '选择城市' }}</span>
      </button>
      <input id="recommend-travel-date" class="control" type="date" aria-label="搭配日期"
        :value="date" :disabled="disabled || !city" :min="range.today"
        @change="$emit('date', $event.target.value)" />
    </div>
    <p v-if="weatherIssue" id="recommend-travel-issue" class="notice body-small" role="status">
      {{ weatherIssue }}
    </p>
    <RecommendationWeatherCard
      v-if="cityMode && (city || weatherBusy || weatherProblem)"
      compact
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
      保留城市和日期，天气不可用时继续推荐
    </label>
    <AppSheet v-model="showCities" title="选择城市">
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
      <p v-else-if="searched && cities" class="body-small muted travel-city-help" role="status">未找到匹配城市，试试其他名称。</p>
      <div class="popular-group" v-for="group in popular" :key="group.label">
        <h3>{{ group.label }}热门城市</h3>
        <div class="popular-cities">
          <button v-for="[name, icon] in group.cities" :key="name" type="button" :disabled="busy"
            @click="choosePopular(name)">
            <span aria-hidden="true">{{ icon }}</span>{{ name }}
          </button>
        </div>
      </div>
    </AppSheet>
  </section>
</template>

<style scoped>
.weather-modes { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:6px; background:var(--paper); border-radius:14px; padding:4px }
.weather-modes button { display:flex; align-items:center; gap:6px; justify-content:center; min-height:42px;
  border:1px solid transparent; background:transparent; color:var(--ink); border-radius:11px; font-size:15px }
.weather-modes button[aria-pressed=true] { background:white; border-color:#edc5de; font-weight:650 }
.weather-modes .icon, .city-empty .icon { width:17px; height:17px }
.city-empty { display:grid; gap:8px; font-size:14px; color:var(--muted) }
.popular-group { margin-top:12px }
.popular-group h3 { font-size:16px; margin:0 0 8px }
.popular-cities { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:8px }
.popular-cities button { display:flex; align-items:center; justify-content:center; gap:5px; color:var(--ink);
  padding:6px; min-height:44px; border:0; border-radius:12px; background:var(--paper); font-size:15px }
.popular-cities button:hover { background:var(--oat) }
.popular-cities button:disabled { opacity:.65 }

.city-button {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.weather-choices { container-type: inline-size }
.weather-choices .choice { flex: 1 }
.weather-choices .choice span { display: flex; justify-content: center; gap: 4px; white-space: nowrap }
.weather-choices .icon { width: 16px; height: 16px; flex: none }
@container (max-width: 350px) {
  .weather-choices .choice span { padding-inline: 4px }
}
@container (max-width: 290px) {
  .weather-choices .icon { display: none }
}
.travel-fields {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(142px, 1fr);
  gap: 10px;
}
.travel-city-search input, .travel-fields .control { min-width: 0 }
.travel-fields .control { width: 100%; height: 44px; padding-inline: 10px; font-size: 14px }
.city-button { justify-content: flex-start; cursor: pointer }
.city-button span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis }
.city-button .icon { flex: none; width: 17px; height: 17px }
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
