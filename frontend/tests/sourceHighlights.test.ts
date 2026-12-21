import test from 'node:test'
import assert from 'node:assert/strict'
import { sourceHighlights, isSourceHighlighted } from '../src/utils/sourceHighlights.ts'
import { focusGraph } from '../src/utils/graphExplorer.ts'

test('source stars respect the selected document instead of leaking between documents', () => {
  const node = {sourceHighlights:[{documentId:'a',documentName:'source.md',heading:'🌟HashMap',locator:'第 1 行'}]}
  assert.equal(isSourceHighlighted(node),true)
  assert.equal(isSourceHighlighted(node,'all'),true)
  assert.equal(isSourceHighlighted(node,'a'),true)
  assert.equal(isSourceHighlighted(node,'b'),false)
  assert.deepEqual(sourceHighlights({},'a'),[])
})

test('graph keeps ordinary neighbors and all relations beside highlighted nodes', () => {
  const nodes = [{id:'a',name:'HashMap',summary:'',topic:'Map',sourceHighlighted:true},{id:'b',name:'HashSet',summary:'',topic:'Set',sourceHighlighted:false}]
  const result = focusGraph(nodes,[{id:'edge',from:'b',to:'a',type:'USES',explanation:''}],'a')
  assert.equal(result.nodes.find(n=>n.id==='a')?.sourceHighlighted,true)
  assert.equal(result.nodes.find(n=>n.id==='b')?.sourceHighlighted,false)
  assert.equal(result.edges.length,1)
})
