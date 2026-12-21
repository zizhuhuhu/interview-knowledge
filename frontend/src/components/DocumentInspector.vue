<script setup lang="ts">
import { computed, onBeforeUnmount, shallowRef, watch } from 'vue'
import { useAdminStore, type DocumentTask } from '../stores/admin'
import { request, requestFile, type Page } from '../api/client'
import { createLearningJob, type LearningJobView } from '../api/learning'
import { ElMessage } from 'element-plus'
import AppIcon from './AppIcon.vue'
import StatusTag from './StatusTag.vue'

const props=defineProps<{ document:DocumentTask; initialSection?:'result'|'info'; learningJobs?:LearningJobView[]; learningError?:string; processingBusy?:boolean }>()
const emit=defineEmits<{ (event:'learning-jobs-updated', documentId:string, jobs:{knowledgeId:string;jobId:string}[]):void }>()
const admin=useAdminStore(), section=shallowRef(props.initialSection??'result')
const coverUrl=shallowRef('')
let coverGeneration=0
function clearCover(){if(coverUrl.value)URL.revokeObjectURL(coverUrl.value);coverUrl.value=''}
async function loadCover(){const current=++coverGeneration;clearCover();if(!props.document.hasCover)return;try{const blob=await requestFile('/admin/documents/'+props.document.id+'/cover');if(current===coverGeneration)coverUrl.value=URL.createObjectURL(blob)}catch{/* retain placeholder */}}
watch(()=>[props.document.id,props.document.hasCover],()=>void loadCover(),{immediate:true})

const nodes=computed(()=>admin.data.knowledge.filter(k=>props.document.knowledgeIds?.includes(k.id)))
const edges=computed(()=>admin.data.relations.filter(r=>props.document.relationIds?.includes(r.id)))
interface Segment { index:number;locator:string;text:string }
const segments=shallowRef<Segment[]>([]),segmentError=shallowRef('')
watch(()=>[props.document.id,props.document.segments],async(_,__,onCleanup)=>{
 const controller=new AbortController();onCleanup(()=>controller.abort());segments.value=[];segmentError.value=''
 if(!props.document.segments)return
 try{const result=await request<Page<Segment>>(`/admin/documents/${props.document.id}/segments?pageSize=100`,{signal:controller.signal});segments.value=result.items}
 catch(cause){if(!controller.signal.aborted)segmentError.value=cause instanceof Error?cause.message:'正文读取失败'}
},{immediate:true})

const extracted=computed(()=>props.document.extractionStatus??'NOT_RUN')
const waiting=computed(()=>['QUEUED','RUNNING'].includes(extracted.value))
const extractionBusy=shallowRef(false),parseBusy=shallowRef(false)
async function runExtraction(){
 if(extractionBusy.value)return
 extractionBusy.value=true
 try{await admin.extractDocument(props.document.id);ElMessage.success('已加入知识抽取队列')}
 catch(cause){ElMessage.error(cause instanceof Error?cause.message:'抽取请求失败')}
 finally{extractionBusy.value=false}
}
async function runTextParse(){
 if(parseBusy.value)return
 parseBusy.value=true
 try{await admin.parseDocument(props.document.id);ElMessage.success('已加入正文解析队列')}
 catch(cause){ElMessage.error(cause instanceof Error?cause.message:'重新解析失败')}
 finally{parseBusy.value=false}
}

const retryingAll=shallowRef(false)
const latestLearningJobs=computed(()=>props.learningJobs??[])
const failedLearningJobs=computed(()=>latestLearningJobs.value.filter(job=>job.status==='FAILED'))
const completedLearningJobs=computed(()=>latestLearningJobs.value.filter(job=>job.status==='DONE'))
const activeLearningJobs=computed(()=>latestLearningJobs.value.filter(job=>job.status==='QUEUED'||job.status==='RUNNING'))
const hasExtractionFailure=computed(()=>props.document.status==='FAILED'||extracted.value==='FAILED')
const hasSuccess=computed(()=>extracted.value==='READY'||nodes.value.length>0||edges.value.length>0)
const successLabel=computed(()=>extracted.value==='FAILED'?'部分解析成功':'解析成功')
const hasFailure=computed(()=>hasExtractionFailure.value||failedLearningJobs.value.length>0)
const showExtractionPending=computed(()=>!hasSuccess.value&&!hasFailure.value&&(waiting.value||extracted.value==='NOT_RUN'||extracted.value==='UNAVAILABLE'))

const learningPending=computed(()=>retryingAll.value||activeLearningJobs.value.length>0||waiting.value||(props.learningJobs===undefined&&props.processingBusy))
function knowledgeName(job:LearningJobView){
 return nodes.value.find(node=>node.id===job.knowledgeId)?.name
  ??admin.data.knowledge.find(node=>node.id===job.knowledgeId)?.name
  ??'未知知识点'
}
async function retryFailed(){
 const jobs=failedLearningJobs.value.filter(job=>job.knowledgeId)
 if(!jobs.length||retryingAll.value)return
 retryingAll.value=true
 try{
  const results=await Promise.allSettled(jobs.map(job=>createLearningJob(job.knowledgeId!,props.document.id)))
  const submitted=results.flatMap((result,index)=>result.status==='fulfilled'?[{knowledgeId:jobs[index].knowledgeId!,jobId:result.value.jobId}]:[])
  emit('learning-jobs-updated',props.document.id,submitted)
  const failed=results.filter(result=>result.status==='rejected').length
  if(failed)ElMessage.warning(`已提交部分重试任务，${failed} 条提交失败，请检查模型配置后重试`)
  else ElMessage.success(`已提交 ${jobs.length} 条失败任务，仅重试失败项`)
 }finally{retryingAll.value=false}
}
onBeforeUnmount(()=>{coverGeneration++;clearCover()})
</script>

<template><aside class="document-inspector" aria-label="文档检查器">
 <div class="inspector-heading"><h2>{{ document.name }}</h2><StatusTag :status="document.status"/></div>
 <div class="segmented" aria-label="详情分类"><button :class="{selected:section==='result'}" :aria-pressed="section==='result'" @click="section='result'">解析结果</button><button :class="{selected:section==='info'}" :aria-pressed="section==='info'" @click="section='info'">文件信息</button></div>
 <template v-if="section==='result'">
  <template v-if="['SUCCEEDED','TEXT_READY','FAILED'].includes(document.status)">
  <div v-if="document.status!=='FAILED'&&['SUCCEEDED','TEXT_READY'].includes(document.status)" class="result-numbers"><div><strong>{{ nodes.length }}</strong><span>知识</span></div><div><strong>{{ edges.length }}</strong><span>关系</span></div><div><strong>{{ document.segments }}</strong><span>片段</span></div></div>
  <section class="parse-status-list" aria-label="文档解析状态">
   <div v-if="learningPending" class="parse-running-status"><span class="parse-badge active"><i/>{{ waiting?'知识图谱抽取中':'学习内容生成中' }}</span></div>
   <div v-else-if="learningJobs===undefined" class="parse-running-status" role="status"><span>{{ learningError?'任务状态读取失败，正在重新获取':'正在读取解析状态…' }}</span></div>
   <template v-else>
   <details v-if="hasSuccess" class="parse-accordion parse-success">
    <summary><span class="parse-badge success"><i/>{{ successLabel }}</span><span class="parse-summary">{{ nodes.length }} 个知识点 · {{ edges.length }} 条关系</span></summary>
    <div class="parse-accordion-body">
     <div class="parse-metrics"><span>知识点 <strong>{{ nodes.length }}</strong></span><span>关系 <strong>{{ edges.length }}</strong></span><span v-if="completedLearningJobs.length">学习内容生成成功 <strong>{{ completedLearningJobs.length }}</strong> 条</span></div>
     <div class="confirmed-actions"><RouterLink :to="`/knowledge?document=${document.id}`" class="text-button">在知识页查看全部<AppIcon name="right" :size="13"/></RouterLink></div>
     <RouterLink v-for="node in nodes.slice(0,12)" :key="node.id" :to="`/knowledge?edit=${node.id}`" class="extracted-node"><i/><span>{{ node.name }}</span><AppIcon name="chevron" :size="14"/></RouterLink>
     <div v-for="edge in edges.slice(0,12)" :key="edge.id" class="relation-mini"><span>{{ admin.knowledgeName(edge.from) }}</span><small>{{ edge.type }}</small><AppIcon name="right" :size="13"/><span>{{ admin.knowledgeName(edge.to) }}</span></div>
     <p v-if="nodes.length>12||edges.length>12" class="muted small">当前仅预览前 12 个知识点和 12 条关系，完整内容可在知识图谱中查看。</p>
     <p v-if="!nodes.length&&!edges.length" class="muted small">解析结果已成功写入。</p>
    </div>
   </details>

    <details v-if="hasFailure" class="parse-accordion parse-failure" open>
    <summary><span class="parse-badge failure"><i/>解析失败</span><span class="parse-summary">{{ failedLearningJobs.length?(`学习内容生成失败 ${failedLearningJobs.length} 条`):document.status==='FAILED'?'正文解析失败':'知识图谱抽取失败' }}</span><el-button v-if="failedLearningJobs.length" class="parse-retry" size="small" type="danger" plain :loading="retryingAll" @click.stop.prevent="retryFailed">重试</el-button></summary>
    <div class="parse-accordion-body">
     <section v-if="document.status==='FAILED'" class="failure-block">
      <h4>正文解析失败</h4><p>{{ document.error||'正文解析未成功，请重新解析。' }}</p>
      <el-button size="small" :loading="parseBusy" @click="runTextParse">重新解析正文</el-button>
     </section>
     <section v-if="extracted==='FAILED'" class="failure-block">
      <h4>知识图谱抽取失败</h4><p>{{ document.extractionError||'模型抽取未完整完成。' }}</p>
      <el-button size="small" :loading="extractionBusy" @click="runExtraction">重新抽取知识</el-button>
     </section>
     <section v-if="failedLearningJobs.length" class="failure-block">
      <div class="failed-list">
       <div v-for="job in failedLearningJobs" :key="job.id" class="failed-item">
        <div class="failed-item-copy"><strong>{{ knowledgeName(job) }}</strong><p>{{ job.safeError||job.errorCode||job.stage||'学习内容生成失败' }}</p></div>
       </div>
      </div>
     </section>
    </div>
   </details>

   <section v-if="showExtractionPending" class="parse-pending">
    <template v-if="waiting"><p class="muted small">{{ document.stage }}</p><div class="task-progress" role="progressbar" :aria-valuenow="document.extractionProgress??0" aria-valuemin="0" aria-valuemax="100"><span :style="{width:(document.extractionProgress??0)+'%'}"/></div></template>
    <template v-else-if="extracted==='UNAVAILABLE'"><p class="muted small">模型服务尚未配置，暂时无法抽取知识图谱。</p><el-button size="small" :loading="extractionBusy" @click="runExtraction">模型已配置，开始抽取</el-button></template>
    <template v-else><p class="muted small">正文已就绪，尚未开始知识图谱抽取。</p><el-button size="small" :loading="extractionBusy" @click="runExtraction">开始知识抽取</el-button></template>
   </section>
   </template>
  </section>
  <details v-if="document.segments>0" class="evidence-details"><summary>原文片段</summary><p v-if="segmentError" role="alert">{{ segmentError }}</p><blockquote v-for="segment in segments" :key="segment.index"><small>{{ segment.locator }}</small><p>{{ segment.text }}</p></blockquote><p v-if="document.segments>100" class="muted">当前显示前 100 段。</p></details>
  </template>
  <div v-else class="task-empty"><AppIcon name="clock" :size="28"/><h3>{{ document.stage.replace('示例：','') }}</h3><div class="task-progress"><span :style="{width:document.progress+'%'}"/></div></div>
 </template>
 <template v-else><dl class="property-list"><div><dt>格式</dt><dd>{{ document.type }}</dd></div><div><dt>大小</dt><dd>{{ document.size }}</dd></div><div><dt>添加时间</dt><dd>{{ document.createdAt }}</dd></div><div><dt>范围</dt><dd>{{ document.scope||'—' }}</dd></div></dl>
 <section class="inspector-cover"><h3>封面</h3><img v-if="coverUrl" :src="coverUrl" :alt="document.name+'封面'"/><p v-else class="muted small">未设置封面</p></section></template>
</aside></template>

<style scoped>
.inspector-cover{border-top:1px solid var(--rule);padding:16px 0}.inspector-cover h3{font-size:14px;margin-bottom:12px}.inspector-cover img{display:block;max-width:100%;max-height:420px;object-fit:contain;object-position:left top;border:1px solid var(--rule);border-radius:8px}.inspector-cover p{margin:0}
.parse-status-list{display:flex;flex-direction:column;gap:10px;padding:2px 0 14px}
.parse-accordion{border:1px solid var(--rule);border-radius:9px;background:var(--surface);overflow:hidden}
.parse-accordion>summary{display:flex;align-items:center;gap:10px;min-height:52px;padding:10px 14px;cursor:pointer;list-style:disclosure-closed}
.parse-accordion[open]>summary{border-bottom:1px solid var(--rule);list-style:disclosure-open}
.parse-success>summary::marker{color:var(--success,#23825b)}
.parse-failure>summary::marker{color:var(--danger,#b94747)}
.parse-badge{display:inline-flex;align-items:center;gap:7px;flex:none;font-size:13px;font-weight:600}
.parse-badge i{width:7px;height:7px;border-radius:50%;background:currentColor}
.parse-badge.success{color:var(--success,#23825b)}
.parse-badge.failure{color:var(--danger,#b94747)}
.parse-badge.active{color:var(--accent)}
.parse-running-status{display:flex;align-items:center;gap:12px;min-height:46px;padding:8px 14px;border:1px solid var(--rule);border-radius:9px;background:var(--surface);color:var(--muted);font-size:12px}
.parse-summary{min-width:0;color:var(--muted);font-size:12px;overflow-wrap:anywhere}
.parse-retry{margin-left:auto;flex:none}
.parse-accordion-body{padding:12px 14px}
.parse-metrics{display:flex;flex-wrap:wrap;gap:16px;color:var(--muted);font-size:12px}
.parse-metrics strong{color:var(--text);font-variant-numeric:tabular-nums}
.confirmed-actions{display:flex;justify-content:flex-end;padding:7px 0}
.extracted-node{display:flex;align-items:center;gap:9px;padding:8px 2px;border-top:1px solid var(--rule);color:var(--text);text-decoration:none;font-size:13px}
.extracted-node i{width:7px;height:7px;border-radius:50%;background:var(--accent);flex:none}
.extracted-node span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.relation-mini{display:flex;align-items:center;gap:8px;padding:7px 2px;border-top:1px solid var(--rule);color:var(--muted);font-size:11px}
.relation-mini span{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.relation-mini small{flex:none;padding:2px 5px;border-radius:4px;background:var(--raised);color:var(--accent)}
.parse-pending{padding:14px;border:1px dashed var(--rule);border-radius:9px}
.parse-pending p{margin:0 0 10px}
.failure-block+.failure-block{margin-top:16px;padding-top:14px;border-top:1px solid var(--rule)}
.failure-block h4{margin:0 0 6px;font-size:13px;color:var(--text)}
.failure-block>p{margin:0 0 10px;color:var(--muted);font-size:12px;line-height:1.6;overflow-wrap:anywhere}
.failed-list{border-top:1px solid var(--rule)}
.failed-item{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 0;border-bottom:1px solid var(--rule)}
.failed-item-copy{min-width:0;flex:1}
.failed-item-copy strong{display:block;font-size:13px;color:var(--text);overflow-wrap:anywhere}
.failed-item-copy p{margin:4px 0 0;color:var(--danger,#b94747);font-size:12px;line-height:1.45;overflow-wrap:anywhere}
@media(max-width:560px){.parse-accordion>summary{padding-inline:10px}.parse-accordion-body{padding-inline:10px}}
</style>
