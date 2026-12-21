import type { Knowledge } from '../stores/admin'

export interface DocumentKnowledgePath { documentId:string;documentName:string;scope:string;path:string[];order:number[];sourceSection:string;reference:boolean }
export interface KnowledgeOutlineGroup {key:string;name:string;order:number;items:Knowledge[];children:KnowledgeOutlineGroup[]}
const compact=(value:string)=>value.replace(/\s+/g,'').toLowerCase()
export const knowledgeScopeKey=(value:string)=>compact(value).replace(/^java集合框架$/,'java集合').replace(/^(java多线程|juc)$/,'java线程')
export function knowledgeInScope(item:Knowledge,scope:string):boolean{
  return !scope||knowledgeScopeKey(item.scope)===knowledgeScopeKey(scope)||!!item.documentPaths?.some(p=>knowledgeScopeKey(p.scope)===knowledgeScopeKey(scope))
}
export function knowledgeScopeLabels(items:Knowledge[]):string[]{
  const labels=new Map<string,string>()
  const preferred:Record<string,string>={'java集合':'Java 集合','java线程':'Java 线程','java基础':'Java 基础','mysql':'MySQL','redis':'Redis'}
  for(const item of items)for(const label of [item.scope,...(item.documentPaths??[]).map(p=>p.scope)]){
    if(!label?.trim())continue
    const key=knowledgeScopeKey(label)
    if(!labels.has(key))labels.set(key,preferred[key]??label)
  }
  return ['',...labels.values()]
}
export function visibleKnowledgeSelection(items:Knowledge[],id:string):Knowledge|undefined{
  return items.find(item=>item.id===id)??items[0]
}
export function knowledgePath(node:Knowledge,documentId='',scope=''):DocumentKnowledgePath|undefined{
  const paths=node.documentPaths??[]
  if(documentId&&documentId!=='all')return paths.find(p=>p.documentId===documentId)
  if(scope)return paths.find(p=>knowledgeScopeKey(p.scope)===knowledgeScopeKey(scope))
  return paths.find(p=>!p.reference&&knowledgeScopeKey(p.scope)===knowledgeScopeKey(node.scope))??paths.find(p=>!p.reference)
}
export function projectDocumentKnowledge(node:Knowledge,documentId:string):Knowledge{
  const context=knowledgePath(node,documentId)
  return context?{...node,topic:context.path[0]??node.topic,topicOrder:context.order[0]??node.topicOrder,sectionPath:context.sourceSection||node.sectionPath}:node
}
export function buildKnowledgeOutline(items:Knowledge[],documentId='',scope=''):KnowledgeOutlineGroup[]{
  const roots=new Map<string,KnowledgeOutlineGroup>()
  for(const item of items){
    const context=knowledgePath(item,documentId,scope),path=context?.path.length?context.path:[item.topic||'待归类']
    const key=path[0],root=roots.get(key)??{key:JSON.stringify([key]),name:key,order:context?.order[0]??item.topicOrder??10000,items:[],children:[]}
    root.order=Math.min(root.order,context?.order[0]??item.topicOrder??10000);root.items.push(item)
    const module=path.slice(1).join(' / ')
    let child=root.children.find(g=>g.name===module)
    if(!child){child={key:JSON.stringify([key,module]),name:module,order:context?.order[1]??0,items:[],children:[]};root.children.push(child)}
    child.items.push(item);roots.set(key,root)
  }
  const byLearningOrder=(a:Knowledge,b:Knowledge)=>(knowledgePath(a,documentId,scope)?.order[2]??1000)-(knowledgePath(b,documentId,scope)?.order[2]??1000)
  return [...roots.values()].sort((a,b)=>a.order-b.order||a.name.localeCompare(b.name,'zh-CN')).map(root=>{
    root.items.sort(byLearningOrder)
    root.children.forEach(child=>child.items.sort(byLearningOrder))
    if(root.children.length===1&&!root.children[0].name)root.children=[]
    else root.children=root.children.map(c=>({...c,name:c.name||'概览'})).sort((a,b)=>a.order-b.order||a.name.localeCompare(b.name,'zh-CN'))
    return root
  })
}
