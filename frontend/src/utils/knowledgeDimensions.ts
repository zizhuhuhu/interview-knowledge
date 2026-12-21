import type { ExplorerNode, ExplorerRelation, PositionedNode } from './graphExplorer'

export const knowledgeDimensions = [
  { id:'basics', name:'基本认识', hint:'定义与分类' },
  { id:'mechanism', name:'工作原理', hint:'组成与实现' },
  { id:'practice', name:'应用实践', hint:'场景与用法' },
  { id:'comparison', name:'对比辨析', hint:'差异与选择' },
  { id:'prerequisites', name:'前置关联', hint:'理解所需的基础' },
  { id:'advanced', name:'进阶拓展', hint:'进一步关联' },
] as const
export type DimensionId = typeof knowledgeDimensions[number]['id']
export interface DimensionNode extends ExplorerNode { content?:string; applicability?:string }
export interface DimensionRelation extends ExplorerRelation {
  applicability?:string
  sourceOrigins?:{documentId:string;origin:string}[]
}
export interface DimensionEntry {
  id:string
  node:DimensionNode
  relations:DimensionRelation[]
  kind:'knowledge'|'definition'|'application'
  inferred:boolean
}
export interface DimensionGroup { id:DimensionId; name:string; hint:string; entries:DimensionEntry[] }

export function isInferredRelation(relation:DimensionRelation, documentId?:string):boolean {
  const origins=(relation.sourceOrigins??[]).filter(o=>!documentId||documentId==='all'||o.documentId===documentId)
  // Unknown/manual provenance is never relabelled as original source evidence.
  return origins.length>0&&origins.every(o=>o.origin==='EXPAND')
}

/** Direction matters: "A uses B" describes A's implementation and B's use case. */
export function relationDimension(relation:DimensionRelation, centerId:string):DimensionId {
  switch(relation.type){
    case 'IS_A': return 'basics'
    case 'PART_OF': return 'mechanism'
    case 'CONTRASTS_WITH': return 'comparison'
    case 'REQUIRES': return relation.from===centerId?'prerequisites':'advanced'
    case 'USES': return relation.from===centerId?'mechanism':'practice'
    default: return 'advanced'
  }
}

/** A projection, not an extraction: no new knowledge, relation, or model text is created. */
export function groupKnowledgeDimensions(nodes:DimensionNode[], relations:DimensionRelation[], centerId:string, documentId?:string, includeInferred=false) {
  const byId=new Map(nodes.map(n=>[n.id,n])),center=byId.get(centerId)
  const groups:DimensionGroup[]=knowledgeDimensions.map(d=>({...d,entries:[]}))
  if(!center)return {groups:[],hiddenInferred:0}
  const group=(id:DimensionId)=>groups.find(g=>g.id===id)!
  if(center.summary.trim()||center.content?.trim())group('basics').entries.push({id:'content:definition',node:center,relations:[],kind:'definition',inferred:false})
  if(center.applicability?.trim())group('practice').entries.push({id:'content:application',node:center,relations:[],kind:'application',inferred:false})
  let hiddenInferred=0
  for(const relation of relations){
    if(relation.from===relation.to||!(relation.from===centerId||relation.to===centerId))continue
    const node=byId.get(relation.from===centerId?relation.to:relation.from)
    if(!node)continue
    const inferred=isInferredRelation(relation,documentId)
    if(inferred&&!includeInferred){hiddenInferred++;continue}
    const target=group(inferred?'advanced':relationDimension(relation,centerId))
    const existing=target.entries.find(entry=>entry.kind==='knowledge'&&entry.node.id===node.id)
    if(existing){existing.relations.push(relation);existing.inferred=existing.inferred&&inferred}
    else target.entries.push({id:node.id,node,relations:[relation],kind:'knowledge',inferred})
  }
  for(const dimension of groups)dimension.entries.sort((a,b)=>Number(a.kind==='knowledge')-Number(b.kind==='knowledge')||Number(!!b.node.sourceHighlighted)-Number(!!a.node.sourceHighlighted)||a.node.name.localeCompare(b.node.name,'zh-CN'))
  return {groups:groups.filter(g=>g.entries.length),hiddenInferred}
}

export const dimensionNodeId=(id:DimensionId)=>`dimension:${id}`

export function dimensionProjection(center:DimensionNode|undefined,groups:DimensionGroup[],active:DimensionId|'',requestedPage=1){
  if(!center)return {nodes:[] as PositionedNode[],edges:[] as ExplorerRelation[],entries:[] as DimensionEntry[],pages:1,page:1,total:0}
  const selected=groups.find(g=>g.id===active),pages=Math.max(1,Math.ceil((selected?.entries.length??0)/4))
  const page=Math.max(1,Math.min(pages,requestedPage)),entries=selected?.entries.slice((page-1)*4,page*4)??[]
  const nodes:PositionedNode[]=[{...center,x:active?120:260,y:260,center:true}]
  const edges:ExplorerRelation[]=[]
  const connect=(from:string,to:string)=>edges.push({id:`branch:${from}:${to}`,from,to,type:'DIMENSION_LINK',explanation:'',presentation:true})
  for(const [slot,dimension] of groups.entries()){
    const id=dimensionNodeId(dimension.id)
    nodes.push({id,name:dimension.name,topic:`${dimension.entries.length} 项 · ${dimension.hint}`,summary:dimension.hint,x:active?520:780,y:260+(slot-(groups.length-1)/2)*82,center:false,kind:'dimension',active:dimension.id===active})
    connect(center.id,id)
  }
  entries.forEach((entry,index)=>{
    const id=entry.kind==='knowledge'?entry.node.id:entry.id
    nodes.push({...entry.node,id,name:entry.kind==='definition'?'定义与特性':entry.kind==='application'?'适用场景':entry.node.name,topic:entry.inferred?'模型拓展':entry.kind==='knowledge'?entry.node.topic:'原有知识正文',x:920,y:260+(index-(entries.length-1)/2)*112,center:false,kind:entry.kind==='knowledge'?'knowledge':'content',summary:entry.kind==='application'?entry.node.applicability??'':entry.node.summary})
    connect(dimensionNodeId(active as DimensionId),id)
  })
  return {nodes,edges,entries,pages,page,total:selected?.entries.length??0}
}
