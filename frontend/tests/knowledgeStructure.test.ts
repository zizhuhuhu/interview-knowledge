import test from 'node:test'
import assert from 'node:assert/strict'
import { buildKnowledgeOutline, knowledgePath, projectDocumentKnowledge, knowledgeScopeKey, knowledgeInScope, knowledgeScopeLabels, visibleKnowledgeSelection } from '../src/utils/knowledgeStructure.ts'
import type { Knowledge } from '../src/stores/admin.ts'
const node=(id:string,root:string,module:string,order:number):Knowledge=>({id,name:id,topic:'基础',topicOrder:10000,scope:'Redis',semanticKey:id,aliases:'',summary:'已有说明',content:'',applicability:'',status:'PUBLISHED',updatedAt:'',sourceId:'redis-source',documentPaths:[{documentId:'redis',documentName:'redis.md',scope:'Redis',path:[root,module],order:[order,0],sourceSection:'原文章节',reference:false}]})
test('flat generic topics become ordered roots and modules without inventing nodes',()=>{
 const items=[node('Guava Cache','缓存设计','缓存工具与多级缓存',5),node('GEO','数据类型与命令','地理空间',1),node('Geohash','数据类型与命令','地理空间',1),node('持久化','持久化','持久化概览',3)]
 const tree=buildKnowledgeOutline(items,'redis')
 assert.deepEqual(tree.map(g=>g.name),['数据类型与命令','持久化','缓存设计'])
 assert.deepEqual(tree[0].children[0].items.map(n=>n.id),['GEO','Geohash'])
 assert.equal(new Set(tree.flatMap(g=>g.items.map(n=>n.id))).size,items.length)
 assert.ok(!tree.some(g=>g.name==='基础'))
})
test('document-specific paths override foreign global topics without mutating graph data',()=>{
 const item=node('LRU','关联基础','MySQL',999);item.scope='MySQL';item.topic='存储引擎';item.documentPaths![0].reference=true
 const projection=projectDocumentKnowledge(item,'redis')
 assert.equal(projection.id,item.id);assert.equal(projection.topic,'关联基础');assert.equal(item.topic,'存储引擎')
 assert.equal(knowledgePath(item,'redis')?.documentId,'redis')
 assert.equal(knowledgePath(item,'other'),undefined)
})
test('search and highlight filtering retain ancestors while counts reflect visible items',()=>{
 const geo=node('GEO','数据类型与命令','地理空间',1)
 const tree=buildKnowledgeOutline([geo],'redis')
 assert.equal(tree[0].items.length,1);assert.equal(tree[0].children[0].name,'地理空间')
 assert.deepEqual(buildKnowledgeOutline([],'redis'),[])
 const legacy={...geo,documentPaths:[],topic:'索引'}
 assert.equal(buildKnowledgeOutline([legacy])[0].name,'索引')
})

test('core data types follow learning order and existing Java scope aliases share a category',()=>{
 const items=['zset','哈希','列表','字符串'].map((name,i)=>{
  const value=node(name,'数据类型与命令','基础数据类型',1)
  value.documentPaths![0].order.push([4,2,1,0][i])
  return value
 })
 assert.deepEqual(buildKnowledgeOutline(items,'redis')[0].children[0].items.map(n=>n.name),['字符串','列表','哈希','zset'])
 assert.equal(knowledgeScopeKey('java集合框架'),knowledgeScopeKey('Java 集合'))
})


test('switching categories cannot retain an unrelated selected knowledge point',()=>{
 const mysql={...node('MySQL','数据库','基础',1),scope:'MySQL',documentPaths:[]}
 const collection={...node('ArrayList','集合','List',1),scope:'java集合框架',documentPaths:[]}
 const items=[mysql,collection]
 assert.equal(visibleKnowledgeSelection(items.filter(k=>knowledgeInScope(k,'Java 集合')),mysql.id)?.id,collection.id)
 assert.equal(visibleKnowledgeSelection(items.filter(k=>knowledgeInScope(k,'Java 线程')),mysql.id),undefined)
 assert.equal(visibleKnowledgeSelection([],mysql.id),undefined)
})
test('JUC and Java thread are one populated category, without phantom empty categories',()=>{
 const thread={...node('JMM','内存模型','并发',1),scope:'juc',documentPaths:[]}
 const other={...node('ArrayList','集合','List',1),scope:'java集合框架',documentPaths:[]}
 assert.equal(knowledgeScopeKey('JUC'),knowledgeScopeKey('Java 线程'))
 assert.ok(knowledgeInScope(thread,'Java 线程'))
 assert.deepEqual(knowledgeScopeLabels([thread,other]),['','Java 线程','Java 集合'])
 assert.deepEqual(knowledgeScopeLabels([]),[''])
})
