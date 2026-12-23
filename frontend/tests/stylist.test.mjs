import test from 'node:test'
import assert from 'node:assert/strict'
import { pieceRank, gridPosition, outfitSlots } from '../src/outfitSlots.js'
import { recommendationRequest, recommendationModeLabel } from '../src/recommendationConditions.js'

test('weather can be added to or removed from any style without changing the scene or locks', () => {
  const draft = { sceneText:'通勤', styleText:'极简',
    scope:'owned', locks:[{source:'owned', id:'1'}] }
  const daily = recommendationRequest(draft)
  assert.deepEqual(daily, {sceneText:'通勤',styleText:'极简',wardrobeScope:'owned',locked_items:draft.locks})
  const city = {cityId:'om_123', cityName:'上海'}
  const withWeather = {...draft, destination:city, travelDate:null}
  assert.deepEqual(recommendationRequest(withWeather, '2027-01-01'),
    {...daily, destination:{cityId:city.cityId}, travelDate:'2027-01-01'})
  assert.deepEqual(recommendationRequest({...withWeather, travelDate:'2027-01-02'}),
    {...daily, destination:{cityId:city.cityId}, travelDate:'2027-01-02'})
  assert.deepEqual(recommendationRequest({...draft, travelDate:'2027-01-02', destination:null}), daily)
  assert.deepEqual(recommendationRequest({...draft, sceneText:'旅行'}), {...daily,sceneText:'旅行'})
  assert.equal(recommendationModeLabel('rule_based'),'规则推荐')
  assert.equal(recommendationModeLabel('unknown'),undefined)
})

test('prioritize clothes, reserve lock coordinates and keep distinct grid positions', () => {
  assert.ok(pieceRank('outerwear') < pieceRank('shoes'))
  for (let count=2; count<=10; count++) {
    const keys = Array.from({length:count}, (_,i)=>String(i))
    const slots = outfitSlots(keys,['0'],new Map([['0',1]]))
    assert.equal(slots.get('0'),1)
    assert.equal(new Set([...slots.values()].map(n=>JSON.stringify(gridPosition(n,count)))).size,count)
  }
})

test('a manual weather choice alone is sent without a city or a forecast date', () => {
  const draft = {sceneText:'', styleText:'', scope:'owned', locks:[], destination:{cityId:'om_123'}, travelDate:'2027-01-02'}
  for (const manualWeather of ['晴天', '阴天', '下雨', '下雪']) {
    assert.deepEqual(recommendationRequest({...draft, manualWeather}),
      {sceneText:'', styleText:'', wardrobeScope:'owned', manualWeather})
  }
})

import { nextIdea, lookTitle, featured } from '../src/outfitIdeas.js'

test('inspiration refresh never repeats the displayed prompt', () => {
  let current = ''
  for (let i=0; i<64; i++) {
    const next = nextIdea(current)
    assert.ok(next.length > 0 && next.length <= 300)
    assert.notEqual(next, current)
    current = next
  }
})

test('the example has one layer per slot and titles use selected clothes, not the raw request', () => {
  assert.equal(new Set(featured.map(i => i.category)).size, featured.length)
  assert.equal(lookTitle({items:featured,styleAnalysis:{tags:['sweet','minimal']},sceneText:'想穿得温柔一点'}), '薄荷方领与短裙的温柔日常')
  assert.match(lookTitle({items:featured,parsed:{style_tags:['formal']}}), /利落通勤/)
  assert.equal(lookTitle({items:[]}), '搭配建议')
})
