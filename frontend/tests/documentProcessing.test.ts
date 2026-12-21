import test from 'node:test'
import assert from 'node:assert/strict'
import { documentProcessing, hasParsedDocument } from '../src/utils/documentProcessing.ts'
import type { DocumentTask } from '../src/stores/admin'
import { restoreLearningBatch } from '../src/utils/documentLearningProgress.ts'

const doc = { id: 'd', status: 'TEXT_READY', extractionStatus: 'READY', progress: 100, segments: 100 } as DocumentTask

test('learning generation takes precedence over extracted document status', () => {
  const state = documentProcessing(doc, { done: 30, failed: 2, total: 100, complete: false })
  assert.deepEqual(state, { label: '生成中', tone: 'active', progress: 32, busy: true })
})
test('failed results are distinct from successful completion and can retry', () => {
  assert.deepEqual(documentProcessing(doc, { done: 98, failed: 2, total: 100, complete: true }), { label: '部分失败', tone: 'warning', progress: 100, busy: false })
  assert.equal(documentProcessing(doc, { done: 0, failed: 2, total: 2, complete: true }).tone, 'bad')
  assert.equal(documentProcessing(doc, { done: 2, failed: 0, total: 2, complete: true }).label, '已完成')
})
test('source extraction maps to a single status and bounded progress', () => {
  assert.equal(documentProcessing({ ...doc, extractionStatus: 'RUNNING', extractionProgress: 50 }).progress, 60)
  assert.equal(documentProcessing({ ...doc, extractionStatus: 'FAILED' }).label, '解析失败')
  assert.equal(hasParsedDocument(doc), true)
  assert.equal(hasParsedDocument({ ...doc, status: 'UPLOADED', segments: 0, extractionStatus: 'NOT_RUN' }), false)
})

test('completed learning batches restore their exact status before polling', () => {
  const saved = restoreLearningBatch(JSON.stringify({ ids: ['a','b'], progress: { done: 1, failed: 1, total: 2, complete: true } }))
  assert.equal(documentProcessing(doc, saved?.progress).label, '部分失败')
  assert.equal(documentProcessing(doc, saved?.progress).progress, 100)
  assert.equal(documentProcessing(doc, saved?.progress).busy, false)
})
test('running learning batches restore the confirmed percentage', () => {
  const saved = restoreLearningBatch(JSON.stringify({ ids: ['a','b','c','d'], progress: { done: 2, failed: 0, total: 4, complete: false } }))
  assert.equal(documentProcessing(doc, saved?.progress).progress, 50)
  assert.equal(documentProcessing(doc, saved?.progress).busy, true)
})
test('legacy and invalid cache entries do not fabricate a zero percent result', () => {
  assert.deepEqual(restoreLearningBatch('["a","a","b"]'), { ids: ['a','b'] })
  assert.equal(restoreLearningBatch('invalid'), undefined)
  assert.deepEqual(restoreLearningBatch(JSON.stringify({ ids: ['a'], progress: { done: 2, failed: 0, total: 1, complete: true } })), { ids: ['a'] })
})
