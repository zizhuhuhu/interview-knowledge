import test from 'node:test'
import assert from 'node:assert/strict'
import {loadAllPages} from '../src/api/pagination.ts'
test('remaining pages load concurrently within the limit and retain server ordering',async()=>{
 let active=0,peak=0
 const result=await loadAllPages('/items?status=PUBLISHED',async path=>{
  assert.ok(path.includes('status=PUBLISHED&'))
  const page=Number(new URL(path,'http://local').searchParams.get('page'))
  active++;peak=Math.max(peak,active)
  await new Promise(resolve=>setTimeout(resolve,(8-page)*2));active--
  return {items:Array.from({length:page===7?5:100},(_,i)=>(page-1)*100+i),total:605,page,pageSize:100}
 })
 assert.equal(peak,3);assert.deepEqual(result,Array.from({length:605},(_,i)=>i))
})
test('empty and single-page results do not request extra pages',async()=>{
 for(const count of [0,4]){
  let calls=0
  const result=await loadAllPages('/items',async()=>{calls++;return {items:Array(count).fill(1),total:count,page:1,pageSize:100}})
  assert.equal(calls,1);assert.equal(result.length,count)
 }
})
test('incomplete, changing and failed collections never return partial results',async()=>{
 await assert.rejects(loadAllPages('/items',async()=>({items:[],total:10,page:1,pageSize:100})),{code:'INCOMPLETE_PAGE'})
 await assert.rejects(loadAllPages('/items',async path=>({items:Array(100).fill(1),total:path.includes('page=1&')?200:201,page:path.includes('page=1&')?1:2,pageSize:100})),{code:'COLLECTION_CHANGED'})
 await assert.rejects(loadAllPages('/items',async()=>({items:[],total:10001,page:1,pageSize:100})),{code:'WORKSPACE_LIMIT'})
 await assert.rejects(loadAllPages('/items',async path=>{if(path.includes('page=2&'))throw new Error('offline');return {items:Array(100).fill(1),total:200,page:1,pageSize:100}}),/offline/)
})
test('retries silently when collection changes mid-load and succeeds once stable',async()=>{
 let attempt=0
 const result=await loadAllPages('/items',async path=>{
  const page=Number(new URL(path,'http://local').searchParams.get('page'))
  if(page===1)attempt++
  const total=attempt===1&&page===2?201:200
  return {items:Array(100).fill(page),total,page,pageSize:100}
 },{retries:2,retryDelayMs:1})
 assert.equal(attempt,2)
 assert.equal(result.length,200)
})
