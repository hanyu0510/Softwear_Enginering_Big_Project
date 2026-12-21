import test from 'node:test'
import assert from 'node:assert/strict'
import { pieceRank, gridPosition, outfitSlots } from '../src/outfitSlots.js'
import { recommendationRequest, recommendationModeLabel } from '../src/recommendationConditions.js'

test('daily city stays local, travel sends one destination and date', () => {
  const draft = { sceneText:'', styleText:'', dailyCity:{cityId:'daily'}, dailyDate:'2026-01-01',
    scope:'owned', locks:[{source:'owned', id:'1'}] }
  const daily = recommendationRequest(draft)
  assert.deepEqual(daily, {sceneText:'',styleText:'',wardrobeScope:'owned',locked_items:draft.locks})
  const trip = {destination:{cityId:'trip'}, travelDate:'2027-01-02'}
  assert.deepEqual(recommendationRequest({...draft, ...trip, travel:true}), {...daily,...trip})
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
