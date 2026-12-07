import { test, beforeEach } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'

const source=readFileSync(new URL('../src/participation.ts',import.meta.url),'utf8')
const compiled=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
const store=await import('data:text/javascript;base64,'+Buffer.from(compiled).toString('base64'))
const valid=()=>({activityId:'activity-1',requestId:'request-1',token:'a'.repeat(43),status:'PENDING',createdAt:'2026-12-02T00:00:00Z'})
let values
beforeEach(()=>{
  values=new Map()
  globalThis.localStorage={getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)}
  Object.defineProperty(globalThis,'navigator',{value:{},configurable:true})
})
test('unknown outcomes keep the original credentials and draft',()=>{
  const record=valid();record.body={activityId:record.activityId,requestId:record.requestId,content:'A persisted original blessing',anonymous:true,author:''}
  store.writeSaved(record)
  assert.deepEqual(store.readSaved(),record)
})
test('another tab cannot overwrite an existing opportunity',()=>{
  const original=valid();store.writeSaved(original)
  assert.throws(()=>store.writeSaved({...original,requestId:'other-request'}),store.ChangedParticipation)
  assert.deepEqual(store.readSaved(),original)
})
test('a stale tab cannot delete another request',()=>{
  store.writeSaved(valid())
  assert.throws(()=>store.removeSaved('other-request'),store.ChangedParticipation)
  assert.equal(store.readSaved().requestId,'request-1')
})
test('completing a request can update status without changing its credential',()=>{
  store.writeSaved(valid());store.writeSaved({...valid(),status:'COMPLETED'})
  assert.equal(store.readSaved().status,'COMPLETED')
  assert.equal(store.readSaved().token,valid().token)
})
test('corrupt storage is not silently replaced',()=>{
  values.set(store.STORAGE_KEY,'{broken')
  assert.throws(()=>store.writeSaved(valid()))
  assert.equal(values.get(store.STORAGE_KEY),'{broken')
})
test('a draft cannot point to another request',()=>{
  values.set(store.STORAGE_KEY,JSON.stringify({...valid(),body:{activityId:'activity-1',requestId:'other-request',content:'hello',author:'',anonymous:true}}))
  assert.throws(()=>store.readSaved())
})
test('unavailable browser lock does not perform a submission',async()=>{
  navigator.locks={request:async(name,options,callback)=>callback(null)}
  let submitted=false
  await assert.rejects(store.withParticipationLock(async()=>{submitted=true}))
  assert.equal(submitted,false)
})
test('supported lock holds the action and propagates its failure',async()=>{
  let released=false
  navigator.locks={request:async(name,options,callback)=>{try{return await callback({name})}finally{released=true}}}
  await assert.rejects(store.withParticipationLock(async()=>{throw new Error('network interrupted')}),/network interrupted/)
  assert.equal(released,true)
})
test('older browsers can still operate with identity checks',async()=>{
  let called=0
  await store.withParticipationLock(async()=>{called++})
  assert.equal(called,1)
})
