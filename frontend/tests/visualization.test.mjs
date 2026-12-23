import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  autoCompose, buildVisualization, matchesTask, unavailable, waiting, canCompose, visualizationError, notDeployed,
} from '../src/visualization.js'
import { recommendationRequest } from '../src/recommendationConditions.js'

const items = Array.from({length: 10}, (_, i) => ({ source: 'owned', id: 'item_' + i, available: true }))
const plan = { id: 'rec_1', recommendationVersion: 'v1', items: items.slice(0, 3) }

test('only free collage starts on first display, never paid, stale or repeated work', () => {
  assert.equal(autoCompose(plan, 'OUTFIT_COLLAGE'), true)
  for (const style of ['REALISTIC_MODEL', 'PIXEL_AVATAR', 'unknown']) assert.equal(autoCompose(plan, style), false)
  for (const status of ['SUCCESS', 'FAILED', 'PENDING', 'PROCESSING'])
    assert.equal(autoCompose(plan, 'OUTFIT_COLLAGE', { status }), false)
  assert.equal(autoCompose(plan, 'OUTFIT_COLLAGE', null, { key: 'unresolved' }), false)
  assert.equal(autoCompose({ ...plan, items: [{ ...items[0], available: false }] }, 'OUTFIT_COLLAGE'), false)
})

test('only the verified edge-to-edge jacket asset receives a full frame collage mask', () => {
  const jacket = { ...items[0], pixelId: 'white_puffer_jacket' }
  const look = { ...plan, items: [jacket, items[1]] }
  assert.deepEqual(Object.keys(buildVisualization(look, 'OUTFIT_COLLAGE').subjectMasks), [jacket.id])
  assert.equal(buildVisualization(look, 'REALISTIC_MODEL').subjectMasks, undefined)
  assert.equal(buildVisualization(plan, 'OUTFIT_COLLAGE').subjectMasks, undefined)
})

test('selected garments alone serialize without invented scene or style', () => {
  const request = recommendationRequest({ sceneText: '', styleText: '', scope: 'owned', locks: [items[0]] })
  assert.deepEqual(request, {
    wardrobeScope: 'owned', sceneText: '', styleText: '', locked_items: [{ source: 'owned', id: 'item_0' }],
  })
})

test('both active visualization styles retain the exact plan and owned garment set', () => {
  for (const style of ['OUTFIT_COLLAGE', 'REALISTIC_MODEL']) {
    const body = buildVisualization(plan, style)
    assert.deepEqual(body.garmentIds, ['item_0', 'item_1', 'item_2'])
    assert.equal(body.implementation, style === 'OUTFIT_COLLAGE' ? 'COMPOSITION' : 'HYBRID')
    assert.equal(body.modelConsistency, style === 'REALISTIC_MODEL' ? 'PROMPT' : undefined)
    assert.equal(body.forceRegenerate, false)
    assert.equal(body.recommendationVersion, plan.recommendationVersion)
    assert(matchesTask({ ...body, garmentIds: body.garmentIds.toReversed() }, body))
    for (const change of [{ recommendationId: 'other' }, { recommendationVersion: 'v2' },
      { garmentIds: ['extra'] }, { style: 'other' }]) assert(!matchesTask({ ...body, ...change }, body))
  }
})

test('invalid input cannot start a visualization', () => {
  for (const change of [{ id: '' }, { recommendationVersion: '' }, { items: [] },
    { items: [items[0], items[0]] }, { items: [{ ...items[0], source: 'wish' }] },
    { items: [{ ...items[0], available: false }] }, { items:[...items, { ...items[0], id: "extra" }] }]) {
    for (const style of ['PIXEL_AVATAR','REALISTIC_MODEL','OUTFIT_COLLAGE']) {
      assert.throws(() => buildVisualization({ ...plan, ...change }, style))
    }
  }
  assert.throws(() => buildVisualization({ ...plan, items }, 'PIXEL_AVATAR'))
  for (const style of ['REALISTIC_MODEL','OUTFIT_COLLAGE']) assert.equal(unavailable({ ...plan, items }, style), '')
})

test('poll only pending tasks, and recompose successful hybrids with subject assets', () => {
  const hybrid = { status: 'SUCCESS', implementation: 'HYBRID', subjectImageUrl: '/api/v1/uploads/1' }
  assert(canCompose(hybrid))
  assert(!canCompose({ ...hybrid, subjectImageUrl: null }))
  assert(!canCompose({ ...hybrid, implementation: 'COMPOSITION' }))
  for (const status of ['PENDING', 'PROCESSING', 'SUCCESS', 'FAILED']) {
    assert.equal(waiting({ status }), ['PENDING', 'PROCESSING'].includes(status))
    assert.equal(canCompose({ ...hybrid, status }), status === 'SUCCESS')
  }
})

test('missing collection, missing task and invalid references get distinct messages', () => {
  const missing = { status: 404, code: 40401, message: '衣物不可用' }
  assert.equal(visualizationError({ status: 404 }, 'history'), notDeployed)
  assert.match(visualizationError(missing, 'detail'), /任务/)
  assert.equal(visualizationError(missing, 'create'), missing.message)
  for (const status of [401, 403, 409, 429, 503])
    assert.notEqual(visualizationError({ status }, 'create'), notDeployed)
})

test('legacy pixel tasks remain readable but cannot generate or recompose', () => {
  for (const force of [false, true]) assert.throws(() => buildVisualization({id:'r',recommendationVersion:'v',items:[{id:'a',available:true,source:'owned'}]}, 'PIXEL_AVATAR', force))
  const old = { style: 'PIXEL_AVATAR', status: 'PROCESSING', implementation: 'HYBRID', subjectImageUrl: '/api/v1/uploads/1' }
  assert(waiting(old))
  assert(!canCompose({ ...old, status: 'SUCCESS' }))
})
