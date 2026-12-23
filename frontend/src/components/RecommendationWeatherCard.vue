<script setup>
import { computed } from 'vue'
import { manualWeatherIcons } from '../recommendationConditions'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'

const props = defineProps({
  city: Object, date: String, forecast: Object, busy: Boolean, disabled: Boolean,
  status: String, problem: String, unavailable: String, readOnly: Boolean, compact: Boolean,
})
defineEmits(['fetch'])
const weatherIcon = computed(() => ({ 晴: 'sun', 雨: 'cloud-rain', 雪: 'snowflake' })[props.forecast?.condition] || 'cloud')
const temperature = value => value == null ? '—' : value + '°C'
</script>

<template>
  <div v-if="forecast?.source === 'manual'" class="recommend-weather weather-values">
    <AppIcon :name="manualWeatherIcons[forecast.condition] || 'cloud'" />
    <strong>{{ forecast.condition }}</strong><span class="meta">手动选择</span>
  </div>
  <div v-else-if="compact && forecast" class="recommend-weather weather-line">
    <div class="weather-values" role="status">
      <AppIcon :name="weatherIcon" />
      <strong>{{ forecast.condition }}</strong>
      <span>{{ temperature(forecast.temperatureMinC) }} – {{ temperature(forecast.temperatureMaxC) }}</span>
      <span v-if="forecast.rainProbability != null">降水 {{ forecast.rainProbability }}%</span>
      <span v-if="forecast.source === 'MOCK_TEST_ONLY'">模拟天气</span>
    </div>
    <button type="button" class="icon-button" title="重新获取天气" aria-label="重新获取天气"
      :disabled="disabled || busy" @click="$emit('fetch')"><AppIcon name="refresh" /></button>
  </div>
  <section v-else class="recommend-weather" :aria-label="compact ? '参考天气' : undefined"
    :aria-labelledby="compact ? undefined : 'recommend-weather-heading'" :aria-busy="busy || undefined">
    <div class="forecast-heading">
      <span class="forecast-icon"><AppIcon :name="weatherIcon" /></span>
      <div>
        <h3 :id="compact ? undefined : 'recommend-weather-heading'" class="section-title">{{ forecast?.cityName || city?.cityName || (readOnly ? '本次天气' : '当地天气') }}</h3>
        <p class="meta">{{ forecast?.date || date || (readOnly ? '天气日期未提供' : '待选日期') }}</p>
      </div>
      <div class="forecast-caption">
        <strong>{{ forecast?.condition || '' }}</strong>
        <p class="meta" role="status">{{ status }}</p>
      </div>
    </div>
    <dl v-if="forecast" class="forecast-metrics">
      <div><dt>最低气温</dt><dd>{{ temperature(forecast?.temperatureMinC) }}</dd></div>
      <div><dt>最高气温</dt><dd>{{ temperature(forecast?.temperatureMaxC) }}</dd></div>
      <div><dt>降水概率</dt><dd>{{ forecast?.rainProbability == null ? '—' : forecast.rainProbability + '%' }}</dd></div>
    </dl>
    <div v-if="!readOnly || problem || forecast?.source" class="forecast-actions">
      <AppButton v-if="!readOnly" variant="secondary" :disabled="disabled || !!unavailable" :busy="busy"
        :aria-describedby="unavailable || problem ? 'recommend-weather-availability' : undefined" @click="$emit('fetch')">
        {{ forecast || problem ? '重新获取天气' : '获取天气' }}
      </AppButton>
      <p v-if="unavailable || problem" id="recommend-weather-availability" class="meta wrap">{{ unavailable || problem }}</p>
      <p v-else-if="forecast?.source" class="meta">{{ forecast.source === 'MOCK_TEST_ONLY' ? '模拟天气' : forecast.source }}</p>
    </div>
  </section>
</template>

<style scoped>
.recommend-weather { display: grid; gap: 12px; padding: 12px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--paper); }
.weather-line { grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 4px; padding: 2px 5px 2px 12px; border: none; }
.weather-values { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; font-size: 13px; }
.weather-line .icon { width: 18px; height: 18px; }
.weather-line .icon-button { width: 38px; height: 38px; }
.forecast-heading { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: 10px; }
.forecast-heading h3 { overflow-wrap: anywhere; }
.forecast-icon { display: grid; place-items: center; width: 38px; aspect-ratio: 1; border-radius: 50%; color: var(--brand-pressed); background: var(--oat); }
.forecast-caption { text-align: right; }
.forecast-metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 5px; margin: 0; padding-block: 9px; border-block: 1px solid var(--line); text-align: center; }
.forecast-metrics dt { color: var(--muted); font-size: .75rem; }
.forecast-metrics dd { margin: 2px 0 0; font-weight: 600; font-variant-numeric: tabular-nums; }
.forecast-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 6px 10px; }
.forecast-actions p { flex: 1 1 9rem; }
</style>
