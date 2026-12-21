import { computed, ref, shallowRef } from 'vue'
import { defineStore } from 'pinia'
import { allPages, request } from '../api/client'
import type { SourceHighlight } from '../utils/sourceHighlights'
import type { DocumentKnowledgePath } from '../utils/knowledgeStructure'

export interface Knowledge { documentPaths?:DocumentKnowledgePath[]; sourceHighlights?:SourceHighlight[]; id: string; name: string; semanticKey: string; aliases: string; scope: string; topic: string; sectionPath?: string; topicOrder?: number; summary: string; content: string; applicability: string; status: string; updatedAt: string; sourceId: string }
export interface Relation { sourceOrigins?:{documentId:string;origin:string}[]; id: string; from: string; to: string; type: string; explanation: string; sourceId: string; applicability: string; status: string }
export interface Source { id: string; title: string; publisher: string; type: string; url: string; locator: string; status: string }
export interface DocumentTask { id: string; name: string; type: string; size: string; storageBackend?: string; hasCover?: boolean; scope: string; description?: string; status: string; stage: string; progress: number; segments: number; createdAt: string; error?: string; local?: boolean; knowledgeIds?: string[]; relationIds?: string[]; extractionStatus?: string; extractionError?: string | null; extractionProgress?: number; processedSegments?: number; learningBusy?: boolean }
export interface CandidateEvidence { segmentIndex: number; locator: string; quote: string }
export interface Candidate { id: string; documentId: string; kind: string; name: string; payload: Record<string, string>; evidence: CandidateEvidence[]; importance: number; origin: string; level: number; status: string; matched: boolean; matchedId: string | null; reason: string | null; createdAt: string; reviewedAt: string | null }
export interface BulkResult { approved: number; skipped: number; blocked: { id: string; name: string; message: string }[] }
export interface Audit { id: string; title: string; detail: string; time: string }

interface Workspace { knowledge:Knowledge[]; relations:Relation[]; sources:Source[]; documents:DocumentTask[]; audit:Audit[] }
const empty=():Workspace=>({knowledge:[],relations:[],sources:[],documents:[],audit:[]})
function documentView(doc:DocumentTask):DocumentTask { return {...doc,createdAt:new Date(doc.createdAt).toLocaleString('sv-SE',{hour12:false})} }
export const useAdminStore=defineStore('admin',()=>{
 const data=ref<Workspace>(empty())
 const loading=shallowRef(false),loaded=shallowRef(false),error=shallowRef('')
 const storageError=shallowRef(false)
 let pending:Promise<void>|null=null
 let generation=0
 const published=computed(()=>data.value.knowledge.filter(k=>k.status==='PUBLISHED'))
 const needsSource=computed(()=>data.value.knowledge.filter(k=>!k.sourceId))
 function clear(){generation++;data.value=empty();loaded.value=false;error.value='';pending=null;loading.value=false}
 async function refresh(){
  if(pending)return pending
  const epoch=generation
  loading.value=true;error.value=''
  pending=(async()=>{
   try {
    const [knowledge,relations,sources,documents]=await Promise.all([
     allPages<Knowledge>('/admin/knowledge'),allPages<Relation>('/admin/relations'),
     allPages<Source>('/admin/sources'),allPages<DocumentTask>('/admin/documents'),
    ])
    if(epoch===generation){data.value={knowledge,relations,sources,documents:documents.map(documentView),audit:[]};loaded.value=true}
   }catch(cause){
    const isTransientChange=cause&&typeof cause==='object'&&'code' in cause&&(cause as {code?:string}).code==='COLLECTION_CHANGED'
    if(epoch===generation){
     if(isTransientChange&&loaded.value){
      error.value=''
      return
     }
     error.value=cause instanceof Error?cause.message:'数据加载失败'
    }
    throw cause
   }
   finally{if(epoch===generation){loading.value=false;pending=null}}
  })()
  return pending
 }
 async function refreshDocuments(){
  const epoch=generation
  try {
   const items=await allPages<DocumentTask>('/admin/documents')
   if(epoch===generation){data.value.documents=items.map(documentView);if(error.value.startsWith('文档状态刷新失败'))error.value=''}
  }catch(cause){
   if(epoch===generation&&!error.value)error.value='文档状态刷新失败：'+(cause instanceof Error?cause.message:'连接失败')
   throw cause
  }
 }
 function upsert<T extends {id:string}>(items:T[],value:T){const i=items.findIndex(x=>x.id===value.id);if(i>=0)items[i]=value;else items.unshift(value)}
 async function saveKnowledge(item:Knowledge){
  const epoch=generation
  const exists=data.value.knowledge.some(k=>k.id===item.id)
  const {id,updatedAt,sourceHighlights,documentPaths,...payload}=item
  const result=await request<Knowledge>('/admin/knowledge'+(exists?`/${id}`:''),{method:exists?'PUT':'POST',body:JSON.stringify(payload)})
  if(epoch===generation)upsert(data.value.knowledge,result)
  return result
 }
 async function saveSource(item:Source){
  const epoch=generation
  const exists=data.value.sources.some(s=>s.id===item.id)
  const {id,status,...payload}=item
  const result=await request<Source>('/admin/sources'+(exists?`/${id}`:''),{method:exists?'PUT':'POST',body:JSON.stringify(payload)})
  if(epoch===generation)upsert(data.value.sources,result)
  return result
 }
 async function saveRelation(item:Relation){
  const epoch=generation
  const exists=data.value.relations.some(r=>r.id===item.id)
  const {id,sourceOrigins,...payload}=item
  const result=await request<Relation>('/admin/relations'+(exists?`/${id}`:''),{method:exists?'PUT':'POST',body:JSON.stringify(payload)})
  if(epoch===generation)upsert(data.value.relations,result)
  return result
 }
 async function upload(file:File,name:string,scope:string,description:string,cover?:File){
  const epoch=generation
  const body=new FormData();body.append('file',file);body.append('name',name);body.append('scope',scope);body.append('description',description);if(cover)body.append('cover',cover)
  const document=await request<DocumentTask>('/admin/documents',{method:'POST',body})
  if(epoch===generation)upsert(data.value.documents,documentView(document))
  return document
 }
 async function parseDocument(id:string){await request(`/admin/documents/${id}/parse`,{method:'POST'});await refreshDocuments()}
 async function extractDocument(id:string){await request(`/admin/documents/${id}/extract`,{method:'POST'});await refreshDocuments()}
 async function candidates(id:string,status='PENDING'){
  return allPages<Candidate>(`/admin/documents/${id}/candidates?status=${encodeURIComponent(status)}`)
 }
 async function approveCandidate(id:string,publish=true){
  const result=await request<Candidate>(`/admin/candidates/${id}/approve`,{method:'POST',body:JSON.stringify({publish})})
  await refreshDocuments();return result
 }
 async function rejectCandidate(id:string,reason=''){
  const result=await request<Candidate>(`/admin/candidates/${id}/reject`,{method:'POST',body:JSON.stringify({reason})})
  await refreshDocuments();return result
 }
 async function approveAll(documentId:string,publish=true,candidateIds?:string[]){
  const result=await request<BulkResult>(`/admin/documents/${documentId}/candidates/approve`,{method:'POST',body:JSON.stringify({publish,candidateIds})})
  await refresh();return result
 }
 function knowledgeName(id:string){return data.value.knowledge.find(k=>k.id===id)?.name??'未关联知识'}
 function sourceName(id:string){return data.value.sources.find(s=>s.id===id)?.title??'未关联来源'}
 return {data,loading,loaded,error,storageError,published,needsSource,refresh,refreshDocuments,clear,saveKnowledge,saveSource,saveRelation,upload,parseDocument,extractDocument,candidates,approveCandidate,rejectCandidate,approveAll,knowledgeName,sourceName}
})
