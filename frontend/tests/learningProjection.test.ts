import test from 'node:test'
import assert from 'node:assert/strict'
import type { LearningSummary } from '../src/api/learning.ts'
import {
  learningGroups,
  learningItemNodeId,
  learningProjection,
  parseLearningItemNodeId,
} from '../src/utils/learningProjection.ts'
import { knowledgeDimensions, type DimensionNode } from '../src/utils/knowledgeDimensions.ts'
import { LEARNING_DIMENSION_CATALOG } from '../src/utils/learningProjection.ts'

const center: DimensionNode = { id: 'k1', name: 'ArrayList', topic: '集合', summary: '定义' }

test('dimension labels omit redundant prose and retain only comparison counts', () => {
  const view = learningProjection(center, summary(4), '')
  for (const node of view.nodes.filter(node => node.kind === 'dimension')) {
    assert.equal(node.topic, node.id === 'dimension:comparison' ? '4 个对象' : '')
  }
})

function summary(items: number, state: 'READY' | 'NOT_GENERATED' = 'READY'): LearningSummary {
  const dimensions = ['basics', 'mechanism', 'practice', 'comparison', 'prerequisites', 'advanced'].map(id => ({
    id,
    state,
    total: id === 'comparison' ? items : 0,
    items:
      id === 'comparison'
        ? Array.from({ length: items }, (_, index) => ({
            id: `item-${index}`,
            title: `条目 ${index}`,
            summary: '摘要',
            priority: 'CORE' as const,
            order: index,
            origins: ['DOCUMENT' as const],
            reasonCodes: [],
            relatedConcepts: [],
            bodyMarkdown: '',
            claims: [],
            comparison: null,
            codeExamples: [],
            caveats: [],
          }))
        : [],
  }))
  return {
    profileId: 'p1',
    knowledgeId: 'k1',
    documentId: 'd1',
    technologyVersion: 'java21',
    state,
    versionId: state === 'READY' ? 'v1' : null,
    freshness: 'CURRENT',
    schemaVersion: 'learning.v1',
    dimensions,
  }
}

test('dimensions are always the same six in the same order', () => {
  const groups = learningGroups(summary(2))
  assert.deepEqual(
    groups.map(group => group.id),
    ['basics', 'mechanism', 'practice', 'comparison', 'prerequisites', 'advanced'],
  )
  assert.equal(groups[3].total, 2)
  assert.equal(groups[0].total, 0)
})

test('empty summary still returns six collapsed dimensions', () => {
  const groups = learningGroups(null)
  assert.equal(groups.length, 6)
  assert.ok(groups.every(group => group.total === 0 && group.state === 'NOT_GENERATED'))
})

test('item node ids round-trip and never collide with knowledge ids', () => {
  const id = learningItemNodeId('v1', 'arraylist-vs-linkedlist')
  assert.equal(id, 'learning:v1:arraylist-vs-linkedlist')
  assert.deepEqual(parseLearningItemNodeId(id), {
    versionId: 'v1',
    itemId: 'arraylist-vs-linkedlist',
  })
  assert.equal(parseLearningItemNodeId('0c34aec1-56b5'), null)
  assert.equal(parseLearningItemNodeId('learning:nope'), null)
})

test('one dimension page shows at most four items', () => {
  const projection = learningProjection(center, summary(6), 'comparison', 1)
  assert.equal(projection.total, 6)
  assert.equal(projection.pages, 2)
  assert.equal(projection.nodes.filter(node => node.id.startsWith('learning:')).length, 4)

  const second = learningProjection(center, summary(6), 'comparison', 2)
  assert.equal(second.page, 2)
  assert.equal(second.nodes.filter(node => node.id.startsWith('learning:')).length, 2)
})

test('inactive projection only shows the centre and the six dimensions', () => {
  const projection = learningProjection(center, summary(3), '', 1)
  assert.equal(projection.nodes.length, 7)
  assert.equal(projection.edges.length, 6)
})

test('an unready version shows an empty learning projection, never relations', () => {
  const projection = learningProjection(center, summary(0, 'NOT_GENERATED'), '', 1)
  assert.equal(projection.nodes.filter(node => node.id.startsWith('learning:')).length, 0)
  assert.equal(projection.nodes.filter(node => node.kind === 'content').length, 0)
  const dimensions = projection.nodes.filter(node => node.kind === 'dimension')
  assert.equal(dimensions.length, 6)
  assert.ok(dimensions.every(node => node.muted))
  assert.equal(projection.total, 0)
})

test('the local catalog stays identical to the shared dimension catalog', () => {
  assert.deepEqual(
    LEARNING_DIMENSION_CATALOG.map(item => ({ id: item.id, name: item.name, hint: item.hint })),
    knowledgeDimensions.map(item => ({ id: item.id, name: item.name, hint: item.hint })),
  )
})

test('v2 articles have no leaf nodes while comparisons retain peer nodes',()=>{
 const data:LearningSummary={profileId:'p',knowledgeId:'k1',documentId:'d',technologyVersion:'unspecified',state:'READY',versionId:'v2',freshness:'CURRENT',schemaVersion:'learning.v2',outlineVersionId:'o',dimensions:knowledgeDimensions.map(d=>({id:d.id,presentation:d.id==='comparison'?'COMPARISONS':'ARTICLE',state:'READY',title:d.name,total:1,sections:d.id==='comparison'?0:3,entries:d.id==='comparison'?[{id:'vs-linkedlist',peer:'LinkedList',priority:'CORE',order:0}]:[]}))}
 assert.equal(learningProjection(center,data,'mechanism').nodes.filter(n=>n.kind==='content').length,0)
 const nodes=learningProjection(center,data,'comparison').nodes
 assert.equal(nodes.filter(n=>n.kind==='content').length,1)
 assert.ok(nodes.some(n=>n.name==='与 LinkedList 对比'))
})

test('article dimensions expose bounded real concept links, not section fragments',()=>{
 const data:LearningSummary={profileId:'p',knowledgeId:'k1',documentId:'d',technologyVersion:'unspecified',state:'READY',versionId:'v2',freshness:'CURRENT',schemaVersion:'learning.v2',outlineVersionId:null,dimensions:knowledgeDimensions.map(d=>({id:d.id,presentation:d.id==='comparison'?'COMPARISONS':'ARTICLE',state:'READY',title:d.name,total:1,sections:3,entries:[],relatedConcepts:d.id==='practice'?[{semanticKey:'java:cas',name:'CAS',knowledgeId:'real-cas'},{semanticKey:'java:missing',name:'未入库对象'}]:[]}))}
 const nodes=learningProjection(center,data,'practice').nodes
 assert.ok(nodes.some(node=>node.id==='real-cas'&&node.name==='CAS'&&node.kind==='knowledge'))
 assert.equal(nodes.filter(node=>node.kind==='content').length,0)
 assert.ok(!nodes.some(node=>node.name==='未入库对象'))
 assert.ok(learningProjection(center,data,'').nodes.every(node=>node.id!=='real-cas'))
})

test('six-dimension map is spacious and keeps each branch aligned', () => {
  const view = learningProjection(center, summary(0), '')
  const root = view.nodes.find(node => node.id === center.id)!
  const dimensions = view.nodes.filter(node => node.kind === 'dimension')
  assert.deepEqual({ x: root.x, y: root.y }, { x: 0, y: 0 })
  assert.ok(dimensions.every(node => node.x === 440))
  assert.deepEqual(dimensions.map(node => node.y), [-280, -168, -56, 56, 168, 280])
})
test('expanded dimension content continues to the right of its selected branch', () => {
  const view = learningProjection(center, summary(6), 'comparison', 1)
  const dimension = view.nodes.find(node => node.id === 'dimension:comparison')!
  const items = view.nodes.filter(node => node.kind === 'content')
  assert.equal(dimension.x, 440)
  assert.ok(items.every(node => node.x === 880))
  assert.ok(items.every(node => Math.abs(node.y - dimension.y) <= 168))
})
