import test from 'node:test'
import assert from 'node:assert/strict'
import { commentThreads } from '../src/commentThreads.js'

const data = ['a','b','c','d','e'].map((id,i)=>({id,parent_id:[null,'a','b',null,'b'][i]}))
test('server order leads, deep replies stay flat, duplicate ids do not change totals',()=>{
  const rows = commentThreads([...data, data[4]],new Set())
  assert.deepEqual(rows.map(row=>row.id),['a','b','c','d'])
  assert.equal(rows[2].thread,'a')
  assert.equal(rows[2].nested,true)
  assert.equal(data[2].nested,undefined)
})
test('target and manual expansion reveal hidden replies',()=>{
  for (const rows of [commentThreads(data,new Set(),'e'),commentThreads(data,new Set(['a']))]) {
    assert.deepEqual(rows.map(row=>row.id),['a','b','c','e','d'])
    assert.equal(rows[3].toggle,'收起回复')
  }
})
test('missing parent on another page or deleted does not produce synthetic entries',()=>{
  assert.equal(commentThreads([data[1]],new Set())[0].context,true)
  assert.deepEqual(commentThreads([],new Set()),[])
})
