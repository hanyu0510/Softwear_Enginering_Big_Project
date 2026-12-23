import { test } from 'node:test'
import assert from 'node:assert/strict'
import { asset, selectable, sequence } from '../src/fittingRoom/catalog.js'

test('product, layer and mounted paths remain distinct and public', () => {
  assert.equal(asset('assets/a'), '/outfit-demo/assets/a')
  assert.equal(asset('assets/a', true), '/outfit-demo/pixel-assets/a')
  assert.equal(asset('generated/a', true), '/outfit-demo/generated-pixel/a')
  assert.equal(asset('/outfit-demo/assets/a'), '/outfit-demo/assets/a')
  for (const value of ['/outputs/x','//example.com','assets/../private','assets/%2e%2e','https://example.com'])
    assert.equal(asset(value), '')
})

test('join only exact ready IDs with complete ordered layers on the selected base', () => {
  const a = { id:'one', category:'bag', pixel_ready:true, pixel_ready_bases:['A','B'] }
  const catalog = { accessories:[{ id:'one', layers:{ A:['generated/x','generated/y'], B:[] } },
    { id:'two', layers:{ A:'generated/z' } }] }
  const items = [a, { ...a, category:'accessory', id:'two' }, { ...a, id:1 }, { ...a, enabled:false },
    { ...a, pixel_ready:1 }, { ...a, pixel_ready_bases:['B'] }, { ...a, id:'ONE' }]
  const list = selectable(items,catalog,'A')
  assert.deepEqual(list.map(x => x.category), ['bag','accessory'])
  assert.deepEqual(list[0].layers,['/outfit-demo/generated-pixel/x','/outfit-demo/generated-pixel/y'])
  assert.equal(selectable(items,catalog,'B').length,0)
})

test('exclusive boots and foreground hair respect garment and accessory order', () => {
  const layer = name => ({id:name,layers:[name]})
  const catalog = { accessories:[layer('bag')] }
  const look = { shoes:{...layer('s'),layerPolicy:'above-pants-exclusive'}, bottoms:{...layer('b'),garmentType:'pants'},
    tops:layer('t'), outerwear:layer('o'), bag:layer('bag') }
  for (const b of ['B','C']) assert.deepEqual(sequence(catalog,b,look).slice(1),
    ['s','t','o','/outfit-demo/generated-pixel/hair_overlays/'+b+'_hair_foreground.png','bag'])
  look.bottoms.garmentType = 'skirt'
  assert.deepEqual(sequence(catalog,'A',look).slice(1),['b','s','t','o','bag'])
})
