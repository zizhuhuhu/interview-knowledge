import test from 'node:test'
import assert from 'node:assert/strict'
import { documentLearningProgress } from '../src/utils/documentLearningProgress.ts'

test('overlapping pages cannot exceed the total or hide a pending job', async () => {
  const ids = Array.from({ length: 75 }, (_, i) => String(i))
  const done = ids.slice(0, 74).map(id => ({ id, status: 'DONE' }))
  const pages: number[] = []
  const progress = await documentLearningProgress(ids, async page => {
    pages.push(page)
    return { total: 201, items: page === 1 ? done : page === 2 ? done.slice(0, 2) : [{ id: '74', status: 'RUNNING' }] }
  })
  assert.deepEqual(pages, [1, 2, 3])
  assert.deepEqual(progress, { done: 74, failed: 0, total: 75, complete: false })
})

test('counts unique requested tasks and terminates with failures', async () => {
  const progress = await documentLearningProgress(['a', 'b', 'b'], async () => ({
    total: 4,
    items: [{ id: 'a', status: 'DONE' }, { id: 'a', status: 'DONE' }, { id: 'b', status: 'FAILED' }, { id: 'other', status: 'DONE' }],
  }))
  assert.deepEqual(progress, { done: 1, failed: 1, total: 2, complete: true })
})


test('latest job snapshot preserves successes while retrying failed items', async () => {
  const { latestLearningProgress } = await import('../src/utils/documentLearningProgress.ts')
  const done = Array.from({length:194},(_,i)=>({id:String(i),status:'DONE'}))
  const first = latestLearningProgress([...done,{id:'a',status:'QUEUED'},{id:'b',status:'RUNNING'},{id:'c',status:'FAILED'}])
  assert.deepEqual(first,{done:194,failed:1,total:197,complete:false})
  assert.deepEqual(latestLearningProgress([...done,{id:'a',status:'DONE'},{id:'b',status:'DONE'},{id:'c',status:'FAILED'}]),{done:196,failed:1,total:197,complete:true})
})
