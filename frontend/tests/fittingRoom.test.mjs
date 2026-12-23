import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { asset, selectable, sequence, recommendationOutfit } from '../src/fittingRoom/catalog.js'
import { clearStudioBackdrop, exportWidth, exportHeight } from '../src/fittingRoom/exportImage.js'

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

const json = file => JSON.parse(readFileSync(new URL('../../outfit_demo/data/' + file + '.json', import.meta.url)))
const wardrobe = json('wardrobe')
const catalog = json('pixel_catalog')
const owned = item => ({ source: 'owned', available: true, id: 'item_' + item.number,
  category: item.category, pixelId: item.id, name: '重命名' })

test('each of the 43 items resolves exactly once on all three bases, including split earrings', () => {
  for (const base of ['A', 'B', 'C']) {
    const options = selectable(wardrobe, catalog, base)
    assert.equal(options.length, 43)
    for (const item of wardrobe) {
      const ids = ['pink_camisole', 'white_pleated_skirt', 'mary_janes']
      const set = wardrobe.filter(i => ids.includes(i.id) && i.category !== item.category).concat(item)
      const outfit = recommendationOutfit(set.map(owned), options)
      assert.deepEqual(Object.values(outfit).map(i => i.id).sort(), set.map(i => i.id).sort())
      const paths = sequence(catalog, base, outfit)
      for (const piece of Object.values(outfit)) {
        for (const layer of piece.layers) assert.ok(paths.includes(layer), layer)
      }
      if (item.id === 'heart_earrings') assert.equal(outfit.accessory.layers.length, 2)
    }
  }
})

test('stale, mixed, incomplete or incompatible results never show a substituted look', () => {
  const options = selectable(wardrobe, catalog, 'A')
  const pieces = (...ids) => ids.map(id => owned(wardrobe.find(i => i.id === id)))
  const valid = pieces('pink_camisole', 'flared_jeans', 'mary_janes')
  for (const changes of [{source:'wish'}, {available:false}, {pixelId:null}, {pixelId:'missing'},
    {pixelId:'heart_earrings'}, {pixelId:'olive_studded_slouch_boots'}]) {
    assert.equal(recommendationOutfit([...valid.slice(0,2), {...valid[2], ...changes}], options), null)
  }
  assert.equal(recommendationOutfit(valid.slice(0,2), options), null)
  assert.equal(recommendationOutfit(valid.concat(pieces('white_turtleneck')), options), null)
})

test('export removes the neutral base backdrop without clearing similar colors inside the avatar', () => {
  const gray = [227, 223, 220, 255]
  const edge = [152, 113, 91, 255]
  const picture = { width: 5, height: 5, data: new Uint8ClampedArray(100) }
  for (let y = 0; y < picture.height; y++) {
    for (let x = 0; x < picture.width; x++) {
      const border = x === 0 || y === 0 || x === 4 || y === 4
      const center = x === 2 && y === 2
      picture.data.set(border || center ? gray : edge, (y * picture.width + x) * 4)
    }
  }
  clearStudioBackdrop(picture)
  assert.deepEqual(Array.from(picture.data.slice(0, 4)), [227, 223, 220, 0])
  assert.deepEqual(Array.from(picture.data.slice(24, 28)), edge)
  assert.deepEqual(Array.from(picture.data.slice(48, 52)), gray)
  assert.equal(exportWidth / exportHeight, 3 / 4)
  assert.ok(exportWidth > 1000)
})
