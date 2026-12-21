import test from 'node:test'
import assert from 'node:assert/strict'
import { focusGraph, graphDegrees, edgeGeometry, graphEdgeGeometry, documentGraphProjection, topicOverviewProjection, nodeLabel, normalizeTopic } from '../src/utils/graphExplorer.ts'

const node = (id: string) => ({ id, name:id, topic:'索引', summary:'' })
const edge = (id:string, from:string, to:string, type='USES') => ({id,from,to,type,explanation:''})

test('document projection excludes dangling endpoints and other-document nodes', () => {
  const nodes = [node('a'),node('b')]
  const result = focusGraph(nodes,[edge('ab','a','b'),edge('outside','a','other-doc')],'a')
  assert.deepEqual(result.edges.map(e=>e.id),['ab'])
  assert.equal(result.totalNeighbors,1)
  assert.equal(graphDegrees(nodes,[edge('outside','a','other-doc')]).get('a'),0)
})

test('paging covers every neighbor and preserves reciprocal and typed relations', () => {
  const nodes = [node('a'),...Array.from({length:13},(_,i)=>node(`b${i}`))]
  const edges = nodes.slice(1).map((n,i)=>edge(`r${i}`,'a',n.id))
  edges.push(edge('reverse','b0','a','PART_OF'),edge('parallel','a','b0','REQUIRES'))
  const seenNodes = new Set<string>(), seenEdges = new Set<string>()
  const first = focusGraph(nodes,edges,'a')
  for(let page=1;page<=first.pages;page++) {
    const projection=focusGraph(nodes,edges,'a',page)
    assert.ok(projection.nodes.length<=9)
    for(const n of projection.nodes)seenNodes.add(n.id)
    for(const e of projection.edges)seenEdges.add(e.id)
    const left=projection.nodes.filter(n=>n.x<520), right=projection.nodes.filter(n=>n.x>520)
    for(const side of [left,right])for(let i=1;i<side.length;i++)assert.ok(side[i].y-side[i-1].y>=112)
  }
  assert.equal(first.totalNeighbors,13)
  assert.equal(first.totalEdges,15)
  assert.equal(seenNodes.size,14)
  assert.equal(seenEdges.size,15)
})

test('type filtering and out-of-range pages remain consistent', () => {
  const result=focusGraph([node('a'),node('b')],[edge('1','a','b'),edge('2','b','a','IS_A')],'a',999,'IS_A')
  assert.equal(result.page,1)
  assert.deepEqual(result.edges.map(e=>[e.id,e.from,e.to]),[['2','b','a']])
})

test('isolated and empty scopes are explicit without invented edges', () => {
  assert.equal(focusGraph([node('alone')],[],'alone').nodes.length,1)
  assert.equal(focusGraph([node('alone')],[],'alone').totalNeighbors,0)
  assert.deepEqual(focusGraph([],[],'missing').nodes,[])
})

test('parallel edges use separate lanes and arrows stop before card boundaries', () => {
  const left={x:120,y:260},right={x:520,y:260}
  const a=edgeGeometry(left,right,-.5),b=edgeGeometry(left,right,.5)
  assert.notEqual(a.path,b.path)
  assert.ok(a.path.endsWith('426 252'))
  assert.ok(edgeGeometry(right,left).path.endsWith('214 260'))
})

test('edge curve control offset moves the draggable handle without moving endpoints', () => {
  const left={x:120,y:260},right={x:520,y:260}
  const base=edgeGeometry(left,right)
  const adjusted=edgeGeometry(left,right,0,{x:24,y:-32})
  assert.notEqual(adjusted.path,base.path)
  assert.ok(Math.abs(adjusted.handle.x-base.handle.x-18)<1e-9)
  assert.ok(Math.abs(adjusted.handle.y-base.handle.y+24)<1e-9)
  assert.ok(adjusted.path.startsWith('M 208 260 C'))
  assert.ok(adjusted.path.endsWith('426 260'))
})

test('long mixed-language names fit two lines; topic whitespace is normalized', () => {
  assert.ok(nodeLabel('Index Nested-Loop Join').length<=2)
  assert.ok(nodeLabel('这是一段非常长非常长的知识点名称需要折行和截断').at(-1)?.endsWith('…'))
  assert.equal(normalizeTopic('MySQL 索引'),normalizeTopic('MySQL索引'))
})

test('document graph projection retains the full document topology and separates components', () => {
  const nodes = [node('a'),node('b'),node('c'),node('d'),node('e')]
  const edges = [edge('ab','a','b'),edge('bc','b','c'),edge('ba','b','a','REQUIRES'),edge('dangling','c','missing')]
  const result = documentGraphProjection(nodes,edges,'b')
  assert.equal(result.totalNodes,5)
  assert.equal(result.totalEdges,3)
  assert.equal(result.nodes.find(n=>n.id==='b')?.center,true)
  assert.equal(result.edges.some(e=>e.id==='dangling'),false)
  const first = documentGraphProjection(nodes,edges,'b')
  assert.deepEqual(result.nodes.map(n=>[n.id,n.x,n.y]),first.nodes.map(n=>[n.id,n.x,n.y]))
  const isolated = result.nodes.find(n=>n.id==='d')!
  const connected = result.nodes.filter(n=>['a','b','c'].includes(n.id))
  assert.ok(connected.every(n=>Math.hypot(n.x-isolated.x,n.y-isolated.y)>100))
})

test('topic overview groups every knowledge node and bundles cross-topic relations', () => {
  const nodes = [
    { ...node('lock-a'), topic:'锁' },
    { ...node('lock-b'), topic:'锁' },
    { ...node('pool-a'), topic:'线程池' },
    { ...node('base-a'), topic:'基础' },
  ]
  const edges = [
    edge('internal','lock-a','lock-b'),
    edge('cross-1','lock-a','pool-a'),
    edge('cross-2','pool-a','lock-b','REQUIRES'),
    edge('dangling','lock-a','missing'),
  ]
  const result = topicOverviewProjection(nodes,edges)
  assert.equal(result.topicCount,3)
  assert.equal(result.knowledgeCount,4)
  assert.equal(result.relationCount,3)
  assert.equal(result.nodes.length,3)
  assert.equal(result.nodes.find(item=>item.topic==='锁')?.count,2)
  assert.ok(result.nodes.every(item=>item.kind==='topic'))
  assert.equal(result.edges.length,1)
  assert.equal(result.edges[0].presentation,true)
  assert.match(result.edges[0].explanation,/2 条跨主题知识关系/)
  const again = topicOverviewProjection(nodes,edges)
  assert.deepEqual(result.nodes.map(item=>[item.id,item.x,item.y]),again.nodes.map(item=>[item.id,item.x,item.y]))
})

test('circular graph edges clip to nodes and parallel relationships use distinct lanes', () => {
  const a = graphEdgeGeometry({x:0,y:0},{x:200,y:0},-0.5,40,45)
  const b = graphEdgeGeometry({x:0,y:0},{x:200,y:0},0.5,40,45)
  assert.ok(a.path.startsWith('M 40 0'))
  assert.ok(a.path.endsWith('155 0'))
  assert.notEqual(a.path,b.path)
})