import { onMounted, onUnmounted, shallowRef, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { request } from '../api/client'
import type { LearningJobView } from '../api/learning'
import type { DocumentTask } from '../stores/admin'
import { restoreLearningBatch, latestLearningProgress } from '../utils/documentLearningProgress'
import { documentProcessing, type LearningProgress } from '../utils/documentProcessing'

export function useDocumentProcessing(getDocuments: () => DocumentTask[], parseSource: (id: string) => Promise<void>) {
  const progress = shallowRef<Record<string, LearningProgress>>({})
  const snapshots = shallowRef<Record<string, LearningJobView[]>>({})
  const errors = shallowRef<Record<string, string>>({})
  const submitting = shallowRef(new Set<string>())
  const hydrated = new Set<string>()
  const generations = new Map<string, number>()
  const lastRead = new Map<string, number>()
  const key = (id: string) => 'zhixu.document-learning.' + id
  let disposed = false, polling = false
  let timer: ReturnType<typeof setInterval> | undefined
  function state(doc: DocumentTask) { return documentProcessing(doc, progress.value[doc.id], submitting.value.has(doc.id)) }
  function jobs(id:string) { return snapshots.value[id] }
  function error(id:string) { return errors.value[id] ?? '' }
  function hydrate(id: string) {
    if (hydrated.has(id)) return
    hydrated.add(id)
    try {
      const saved = restoreLearningBatch(localStorage.getItem(key(id)))
      if (saved?.progress) progress.value = { ...progress.value, [id]: saved.progress }
    } catch { /* Storage is optional. */ }
  }
  function save(id:string, rows:LearningJobView[]) {
    snapshots.value = { ...snapshots.value, [id]: rows }
    const value = latestLearningProgress(rows)
    progress.value = { ...progress.value, [id]: value }
    try {
      if(rows.length) localStorage.setItem(key(id), JSON.stringify({ ids:rows.map(row=>row.id), progress:value }))
      else localStorage.removeItem(key(id))
    } catch { /* Storage is optional. */ }
  }
  async function refreshLearning(id:string, submitted: {knowledgeId:string;jobId:string}[] = []) {
    if(disposed) return
    hydrate(id)
    const generation = (generations.get(id) ?? 0) + 1
    generations.set(id,generation)
    if(submitted.length) {
      const byKnowledge = new Map(submitted.map(item=>[item.knowledgeId,item.jobId]))
      const old = snapshots.value[id] ?? []
      save(id,old.map(job=>byKnowledge.has(job.knowledgeId??'') ? {...job,id:byKnowledge.get(job.knowledgeId!)!,status:'QUEUED',progress:0,safeError:null,errorCode:null} : job))
    }
    try {
      const rows=await request<LearningJobView[]>('/admin/documents/'+encodeURIComponent(id)+'/learning-jobs/latest')
      if(disposed || generations.get(id)!==generation) return
      save(id,rows)
      errors.value={...errors.value,[id]:''}
      lastRead.set(id,Date.now())
    } catch(cause) {
      if(!disposed && generations.get(id)===generation) errors.value={...errors.value,[id]:cause instanceof Error?cause.message:'读取任务状态失败'}
    }
  }
  async function poll() {
    if(polling || disposed) return
    polling=true
    try{
      await Promise.all(getDocuments().filter(doc=>{
        hydrate(doc.id)
        const value=progress.value[doc.id]
        return !lastRead.has(doc.id) || (!!value?.total&&!value.complete) || Date.now()-(lastRead.get(doc.id)??0)>30000
      }).map(doc=>refreshLearning(doc.id)))
    } finally{polling=false}
  }
  watch(()=>getDocuments().map(doc=>doc.id).join('|'),()=>{getDocuments().forEach(doc=>hydrate(doc.id));void poll()},{immediate:true,flush:'sync'})
  async function parse(doc: DocumentTask) {
    if(state(doc).busy) return
    submitting.value=new Set([...submitting.value,doc.id])
    try {
      if(doc.knowledgeIds?.length) {
        const result=await request<{jobIds:string[]}>('/admin/documents/'+doc.id+'/learning-jobs',{
          method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({allNodes:true,force:true}),
        })
        if(!result.jobIds.length){ElMessage.info('没有需要解析的知识');return}
        await refreshLearning(doc.id)
      } else await parseSource(doc.id)
      ElMessage.success('已加入解析队列')
    } catch(cause){ElMessage.error(cause instanceof Error?cause.message:'解析提交失败')}
    finally{submitting.value=new Set([...submitting.value].filter(id=>id!==doc.id))}
  }
  onMounted(()=>{void poll();timer=setInterval(()=>void poll(),2500)})
  onUnmounted(()=>{disposed=true;clearInterval(timer)})
  return {state,parse,refreshLearning,jobs,error}
}
