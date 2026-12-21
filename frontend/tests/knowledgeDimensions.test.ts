import test from 'node:test'
import assert from 'node:assert/strict'
import { dimensionProjection, groupKnowledgeDimensions, isInferredRelation, relationDimension, type DimensionNode, type DimensionRelation } from '../src/utils/knowledgeDimensions.ts'

const node=(id:string):DimensionNode=>({id,name:id,topic:'集合',summary:'已有定义'})
const edge=(id:string,from:string,to:string,type='USES'):DimensionRelation=>({id,from,to,type,explanation:'已有关系说明'})

test('classification respects semantic type and direction instead of treating IS-A as definition',()=>{
  const expected={IS_A:['basics','basics'],PART_OF:['mechanism','mechanism'],USES:['mechanism','practice'],REQUIRES:['prerequisites','advanced'],CONTRASTS_WITH:['comparison','comparison']}
  for(const [type,dimensions] of Object.entries(expected)){
    assert.equal(relationDimension(edge('r','a','b',type),'a'),dimensions[0])
    assert.equal(relationDimension(edge('r','a','b',type),'b'),dimensions[1])
  }
})

test('dimensions only contain existing content; empty categories and out-of-document endpoints disappear',()=>{
  const result=groupKnowledgeDimensions([node('a'),node('b')],[edge('ok','a','b'),edge('outside','a','other')],'a')
  assert.deepEqual(result.groups.map(g=>g.id),['basics','mechanism'])
  assert.equal(result.groups[0].entries[0].kind,'definition')
  assert.equal(result.groups[1].entries[0].relations[0].id,'ok')
  assert.deepEqual(groupKnowledgeDimensions([{...node('a'),summary:''}],[],'a').groups,[])
  assert.deepEqual(groupKnowledgeDimensions([],[],'missing').groups,[])
})

test('explicit applicability is available without creating a knowledge entity',()=>{
  const result=groupKnowledgeDimensions([{...node('a'),applicability:'用于去重'}],[],'a')
  assert.equal(result.groups.find(g=>g.id==='practice')?.entries[0].kind,'application')
})

test('model extensions are hidden by default and revealed separately with document-scoped provenance',()=>{
  const inferred={...edge('model','a','b'),sourceOrigins:[{documentId:'d1',origin:'EXPAND'},{documentId:'d2',origin:'EXTRACT'}]}
  assert.equal(isInferredRelation(inferred,'d1'),true)
  assert.equal(isInferredRelation(inferred,'d2'),false)
  assert.equal(isInferredRelation(inferred,'all'),false)
  assert.equal(isInferredRelation(edge('manual','a','b'),'d1'),false)
  const hidden=groupKnowledgeDimensions([node('a'),node('b')],[inferred],'a','d1')
  assert.equal(hidden.hiddenInferred,1)
  assert.equal(hidden.groups.length,1)
  const revealed=groupKnowledgeDimensions([node('a'),node('b')],[inferred],'a','d1',true)
  assert.equal(revealed.groups.at(-1)?.id,'advanced')
  assert.equal(revealed.groups.at(-1)?.entries[0].inferred,true)
})

test('one neighbor per dimension preserves every parallel relation and both directions',()=>{
  const relations=[edge('out','a','b','PART_OF'),edge('in','b','a','PART_OF'),edge('other','a','b','CONTRASTS_WITH')]
  const result=groupKnowledgeDimensions([node('a'),node('b')],relations,'a')
  assert.deepEqual(result.groups.find(g=>g.id==='mechanism')?.entries[0].relations.map(e=>e.id),['out','in'])
  assert.equal(result.groups.find(g=>g.id==='comparison')?.entries[0].node.id,'b')
  assert.equal(relations[0].from,'a')
})

test('overview starts collapsed; branch slots stay fixed across centers and pages cover all content',()=>{
  const nodes=[node('a'),...Array.from({length:11},(_,i)=>node(`b${i}`))]
  const relations=nodes.slice(1).map((n,i)=>edge(`e${i}`,'a',n.id))
  const {groups}=groupKnowledgeDimensions(nodes,relations,'a')
  const initial=dimensionProjection(nodes[0],groups,'')
  assert.equal(initial.entries.length,0)
  assert.ok(initial.edges.every(e=>e.presentation))
  const seen=new Set<string>(),slots=new Set<number>()
  for(let page=1;page<=3;page++){
    const view=dimensionProjection(nodes[0],groups,'mechanism',page)
    assert.ok(view.entries.length<=4)
    for(const entry of view.entries)seen.add(entry.id)
    slots.add(view.nodes.find(n=>n.id==='dimension:mechanism')!.y)
  }
  assert.equal(seen.size,11)
  assert.equal(slots.size,1)
  assert.equal(dimensionProjection(nodes[0],groups,'mechanism',999).page,3)
})
