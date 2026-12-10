<script setup>
import { ref, watch } from 'vue'
import { searchRecommendationCities } from '../api/recommendation'
import { useRequest } from '../composables/useRequest'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppSheet from './AppSheet.vue'
import StatusPanel from './StatusPanel.vue'
import WeatherLine from './WeatherLine.vue'

defineProps({
  travel: Boolean, city: Object, date: String, range: { type: Object, required: true },
  forecast: Object, weatherBusy: Boolean, weatherProblem: String, weatherFallback: Boolean, travelIssue: String, disabled: Boolean,
})
const emit = defineEmits(['mode', 'city', 'date', 'retry'])
const continueWithoutWeather = defineModel('continueWithoutWeather', { type: Boolean, default: false })
const showCities = ref(false)
const keyword = ref('')
const searched = ref(false)
const { data: cities, busy, error, run, cancel } = useRequest((signal, term) => searchRecommendationCities(term, signal))

watch(keyword, () => { cancel(); searched.value = false })
watch(showCities, value => {
  cancel()
  searched.value = false
  if (value) keyword.value = ''
})

function search() {
  const term = keyword.value.trim()
  if (Array.from(term).length < 2 || busy.value) return
  searched.value = true
  run(term)
}

function select(city) {
  if (!city.cityId) return
  emit('city', city)
  showCities.value = false
}
</script>

<template>
  <section class="travel-conditions stack" aria-labelledby="recommend-travel-heading">
    <h2 id="recommend-travel-heading" class="section-title">日期与天气</h2>
    <div class="choice-wrap recommend-mode-options" role="group" aria-label="搭配类型">
      <button type="button" class="choice" :aria-pressed="!travel" :disabled="disabled" @click="$emit('mode', false)"><span>日常搭配</span></button>
      <button type="button" class="choice" :aria-pressed="travel" :disabled="disabled" @click="$emit('mode', true)"><span>旅行搭配</span></button>
    </div>
    <p v-if="!travel" class="body-small muted">日常搭配适用于当天，暂不参考城市天气。</p>
    <template v-else>
      <div class="travel-fields">
        <div class="field">
          <span class="field-label">目的地</span>
          <AppButton id="recommend-destination" variant="secondary" :disabled="disabled" @click="showCities = true">
            <AppIcon name="search" />{{ city?.cityName || '选择目的地' }}
          </AppButton>
          <p v-if="city?.region || city?.country" class="meta wrap">{{ [city.region, city.country].filter(Boolean).join(' · ') }}</p>
        </div>
        <div class="field">
          <label for="recommend-travel-date">出行日期</label>
          <input id="recommend-travel-date" class="control" type="date" :value="date" :disabled="disabled"
            :min="range.today" @input="$emit('date', $event.target.value)">
        </div>
      </div>
      <p class="meta">出行日期不能早于北京时间的今天。天气预报覆盖今天至未来 14 天，天气对应目的地的当地日期。</p>
      <p v-if="travelIssue" id="recommend-travel-issue" class="notice body-small" role="status">{{ travelIssue }}</p>
      <div v-else class="travel-forecast stack" aria-label="目的地天气">
        <WeatherLine :weather="forecast" :pending="weatherBusy" :problem="weatherProblem" />
        <p v-if="forecast?.rainProbability != null" class="meta">降雨概率 {{ forecast.rainProbability }}%</p>
        <AppButton v-if="city && weatherProblem && date && date >= range.today && date <= range.latest"
          variant="secondary" :disabled="disabled || weatherBusy" @click="$emit('retry')">重新获取天气</AppButton>
        <label v-if="weatherFallback" class="recommend-weather-consent">
          <input v-model="continueWithoutWeather" type="checkbox" :disabled="disabled">
          保留目的地与日期，天气不可用时继续推荐
        </label>
      </div>
    </template>
    <AppSheet v-model="showCities" title="选择目的地">
      <div class="travel-city-search">
        <label class="visually-hidden" for="recommend-city-keyword">城市名称</label>
        <input id="recommend-city-keyword" v-model="keyword" class="control" type="search" maxlength="80"
          placeholder="输入至少两个字符" @keydown.enter.prevent.stop="search">
        <AppButton variant="secondary" :disabled="Array.from(keyword.trim()).length < 2" :busy="busy" @click="search">搜索</AppButton>
      </div>
      <StatusPanel v-if="busy" loading title="正在搜索城市" />
      <StatusPanel v-else-if="error" error retry title="城市搜索暂不可用" :message="error" @retry="search" />
      <ul v-else-if="cities?.length" class="sheet-options">
        <li v-for="item in cities" :key="item.cityId">
          <button type="button" @click="select(item)">{{ item.cityName }}
            <small class="meta">{{ [item.region, item.country].filter(Boolean).join(' · ') }}</small>
          </button>
        </li>
      </ul>
      <p v-else-if="searched" class="body-small muted travel-city-help" role="status">暂未找到匹配城市，请换个名称重试。</p>
      <p v-else class="body-small muted travel-city-help">输入城市名称，再从搜索结果选择目的地。</p>
    </AppSheet>
  </section>
</template>

<style scoped>
.travel-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; gap: 10px; }
.travel-fields .field { min-width: 0; }
.travel-fields .control { min-width: 0; padding-inline: 7px; }
.travel-fields .button { white-space: normal; max-width: 100%; }
.travel-forecast { padding: 9px 12px; border-radius: var(--radius); background: var(--paper); }
.travel-forecast .button { justify-self: start; }
.travel-city-search { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px; }
.travel-city-help { margin-top: 12px; }
.recommend-weather-consent { display: flex; align-items: center; gap: 8px; min-height: var(--touch); font-size: .875rem; }
@media (max-width: 360px) {
  .travel-fields { grid-template-columns: minmax(0, 1fr); }
}
</style>
