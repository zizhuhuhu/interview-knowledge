import { request } from './client'
import type { LearningRequest } from './learning'
const cache=new Map<string,{time:number;value:Promise<boolean>}>()
export function hasKnowledgeSource(id:string,documentId?:string,apiBase='/admin',requestFn:LearningRequest=request):Promise<boolean>{
 const key=`${apiBase}|${id}|${documentId??''}`,hit=cache.get(key)
 if(hit&&Date.now()-hit.time<60000)return hit.value
 const query=new URLSearchParams({pageSize:'1'})
 if(documentId&&documentId!=='all')query.set('documentId',documentId)
 const value=requestFn<{items:{match:string}[]}>(`${apiBase}/knowledge/${id}/reading?${query}`)
  .then(data=>data.items.some(section=>section.match==='section')).catch(()=>{cache.delete(key);return false})
 cache.set(key,{time:Date.now(),value});return value
}
