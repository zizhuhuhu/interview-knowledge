<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue'
import { useAdminStore, type Candidate, type DocumentTask } from '../stores/admin'
import { download, request, type Page } from '../api/client'
import { ElMessage } from 'element-plus'
import AppIcon from './AppIcon.vue'
import StatusTag from './StatusTag.vue'
const props=defineProps<{ document:DocumentTask }>()
const admin=useAdminStore(), section=shallowRef('result')
const nodes=computed(()=>admin.data.knowledge.filter(k=>props.document.knowledgeIds?.includes(k.id)))
const edges=computed(()=>admin.data.relations.filter(r=>props.document.relationIds?.includes(r.id)))
interface Segment { index:number;locator:string;text:string }
const segments=shallowRef<Segment[]>([]),segmentError=shallowRef(''),busy=shallowRef(false)
watch(()=>[props.document.id,props.document.segments],async(_,__,onCleanup)=>{
 const controller=new AbortController();onCleanup(()=>controller.abort());segments.value=[];segmentError.value=''
 if(!props.document.segments)return
 try{const result=await request<Page<Segment>>(`/admin/documents/${props.document.id}/segments?pageSize=100`,{signal:controller.signal});segments.value=result.items}
 catch(cause){if(!controller.signal.aborted)segmentError.value=cause instanceof Error?cause.message:'正文读取失败'}
},{immediate:true})
async function reparse(){if(busy.value)return;busy.value=true;try{await admin.parseDocument(props.document.id)}catch(cause){ElMessage.error(cause instanceof Error?cause.message:'请求失败')}finally{busy.value=false}}
const downloading=shallowRef(false)
async function downloadOriginal(){if(downloading.value)return;downloading.value=true;try{await download(`/admin/documents/${props.document.id}/file`,props.document.name)}catch(cause){ElMessage.error(cause instanceof Error?cause.message:'下载失败')}finally{downloading.value=false}}

const candidates=shallowRef<Candidate[]>([]),candidateError=shallowRef(''),candidateBusy=shallowRef(false),publish=shallowRef(false)
const extracted=computed(()=>props.document.extractionStatus??'NOT_RUN')
const concepts=computed(()=>candidates.value.filter(item=>item.kind==='CONCEPT'))
const relations=computed(()=>candidates.value.filter(item=>item.kind==='RELATION'))
const textRelations=computed(()=>relations.value.filter(item=>item.origin!=='EXPAND'))
const expandedRelations=computed(()=>relations.value.filter(item=>item.origin==='EXPAND'))
const coreCount=computed(()=>concepts.value.filter(item=>item.importance>=0.75).length)
const waiting=computed(()=>['QUEUED','RUNNING'].includes(extracted.value))
async function loadCandidates(){
 candidateError.value=''
 if(extracted.value!=='READY'){candidates.value=[];return}
 try{candidates.value=await admin.candidates(props.document.id)}
 catch(cause){candidateError.value=cause instanceof Error?cause.message:'候选读取失败'}
}
watch(()=>[props.document.id,props.document.extractionStatus],loadCandidates,{immediate:true})
async function runExtraction(){
 if(candidateBusy.value)return
 candidateBusy.value=true
 try{await admin.extractDocument(props.document.id);ElMessage.success('已排队抽取，完成后可在此确认候选')}
 catch(cause){ElMessage.error(cause instanceof Error?cause.message:'抽取请求失败')}
 finally{candidateBusy.value=false}
}
async function approve(candidate:Candidate){
 if(candidateBusy.value)return
 candidateBusy.value=true
 try{
  await admin.approveCandidate(candidate.id,publish.value)
  candidates.value=candidates.value.filter(item=>item.id!==candidate.id)
  ElMessage.success(candidate.kind==='CONCEPT'?'知识已确认':'关系已确认')
 }catch(cause){ElMessage.error(cause instanceof Error?cause.message:'确认失败')}
 finally{candidateBusy.value=false}
}
async function reject(candidate:Candidate){
 if(candidateBusy.value)return
 candidateBusy.value=true
 try{await admin.rejectCandidate(candidate.id,'未采纳');candidates.value=candidates.value.filter(item=>item.id!==candidate.id)}
 catch(cause){ElMessage.error(cause instanceof Error?cause.message:'驳回失败')}
 finally{candidateBusy.value=false}
}
async function approveAll(){
 if(candidateBusy.value||!candidates.value.length)return
 candidateBusy.value=true
 try{
  const result=await admin.approveAll(props.document.id,publish.value)
  await loadCandidates()
  if(result.skipped)ElMessage.warning(`${result.approved} 项已确认，${result.skipped} 条语义扩展需逐条确认`)
  else if(result.blocked.length)ElMessage.warning(`${result.approved} 项已确认，${result.blocked.length} 项待补全：${result.blocked[0]?.message??''}`)
  else ElMessage.success(`${result.approved} 项候选已确认`)
 }catch(cause){ElMessage.error(cause instanceof Error?cause.message:'确认失败')}
 finally{candidateBusy.value=false}
}
</script>
<template><aside class="document-inspector" aria-label="文档检查器">
 <div class="inspector-heading"><span class="file-extension">{{ document.name.split('.').pop()?.toUpperCase() }}</span><StatusTag :status="document.status"/></div><h2>{{ document.name }}</h2>
 <div class="segmented" aria-label="详情分类"><button :class="{selected:section==='result'}" :aria-pressed="section==='result'" @click="section='result'">解析结果</button><button :class="{selected:section==='info'}" :aria-pressed="section==='info'" @click="section='info'">文件信息</button></div>
 <template v-if="section==='result'">
  <template v-if="['SUCCEEDED','TEXT_READY'].includes(document.status)"><div class="result-numbers"><div><strong>{{ nodes.length }}</strong><span>知识</span></div><div><strong>{{ edges.length }}</strong><span>关系</span></div><div><strong>{{ document.segments }}</strong><span>片段</span></div></div>
  <div v-if="nodes.length" class="section-header"><h3>已确认知识</h3><RouterLink :to="`/knowledge?document=${document.id}`" class="text-button">全部<AppIcon name="right" :size="13"/></RouterLink></div><RouterLink v-for="node in nodes" :key="node.id" :to="`/knowledge?edit=${node.id}`" class="extracted-node"><i/><span>{{ node.name }}</span><AppIcon name="chevron" :size="14"/></RouterLink><div v-if="edges.length" class="inspector-section"><h3>已确认关系</h3><div v-for="edge in edges" :key="edge.id" class="relation-mini"><span>{{ admin.knowledgeName(edge.from) }}</span><small>{{ edge.type }}</small><AppIcon name="right" :size="13"/><span>{{ admin.knowledgeName(edge.to) }}</span></div></div>
  <details class="evidence-details"><summary>原文片段</summary><p v-if="segmentError" role="alert">{{ segmentError }}</p><blockquote v-for="segment in segments" :key="segment.index"><small>{{ segment.locator }}</small><p>{{ segment.text }}</p></blockquote><p v-if="document.segments>100" class="muted">当前预览前 100 段，完整内容可下载原文件。</p></details>
  <section class="candidate-panel" aria-label="模型知识候选">
   <div class="section-header"><h3>知识候选</h3><span class="candidate-count">{{ candidates.length ? candidates.length+' 项待确认' : '' }}</span></div>
   <template v-if="extracted==='UNAVAILABLE'"><p class="muted small">未配置模型服务。在后端 .env 设置 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL 并重启后可抽取。</p><el-button size="small" @click="runExtraction">已配置，开始抽取</el-button></template>
   <template v-else-if="waiting"><p class="muted small">{{ document.stage }}</p><div class="task-progress" role="progressbar" :aria-valuenow="document.extractionProgress ?? 0" aria-valuemin="0" aria-valuemax="100"><span :style="{width:(document.extractionProgress ?? 0)+'%'}"/></div></template>
   <template v-else-if="extracted==='FAILED'"><p class="candidate-error" role="alert">{{ document.extractionError || '知识抽取失败' }}</p><el-button size="small" @click="runExtraction">重新抽取</el-button></template>
   <template v-else-if="extracted==='NOT_RUN'"><p class="muted small">正文已就绪。模型只产出候选，确认后才写入公共图谱。</p><el-button size="small" @click="runExtraction">开始知识抽取</el-button></template>
   <template v-else>
    <p v-if="document.processedSegments&&document.processedSegments<document.segments" class="coverage-note">本段资料共 {{ document.segments }} 段，本次处理前 {{ document.processedSegments }} 段；其余可调大 LLM_MAX_CHUNKS 后重新抽取。</p>
    <p v-if="candidateError" role="alert" class="candidate-error">{{ candidateError }}</p>
    <p v-else-if="!candidates.length" class="muted small">没有待确认的候选。可重新抽取或调整提示词后重试。</p>
    <template v-else>
     <div class="candidate-actions"><el-checkbox v-model="publish">确认后直接入库</el-checkbox><el-button type="primary" size="small" :loading="candidateBusy" @click="approveAll">全部确认</el-button></div>
     <div v-if="concepts.length" class="candidate-group"><h4>知识点 <span>{{ concepts.length }}</span><span v-if="coreCount" class="candidate-core-count">核心 {{ coreCount }}</span></h4>
      <article v-for="item in concepts" :key="item.id" class="candidate-entry">
       <div class="candidate-head"><strong>{{ item.name }}</strong><span class="candidate-score" :class="{core:item.importance>=0.75}">{{ item.importance>=0.75 ? '核心' : item.importance.toFixed(2) }}</span><span class="candidate-flag" :class="{known:item.matched}">{{ item.matched ? '已有节点' : '新建' }}</span></div>
       <p class="candidate-summary">{{ item.payload.summary }}</p>
       <blockquote class="candidate-quote"><small>{{ item.evidence[0]?.locator }}</small>{{ item.evidence[0]?.quote }}</blockquote>
       <div class="candidate-row-actions"><button class="text-button" :disabled="candidateBusy" @click="approve(item)">确认</button><button class="text-button muted" :disabled="candidateBusy" @click="reject(item)">驳回</button></div>
      </article>
     </div>
     <div v-if="textRelations.length" class="candidate-group"><h4>知识关系 <span>{{ textRelations.length }}</span></h4>
      <article v-for="item in textRelations" :key="item.id" class="candidate-entry">
       <div class="candidate-head"><strong>{{ item.name }}</strong><span class="candidate-flag">{{ item.payload.type }}</span></div>
       <p class="candidate-summary">{{ item.payload.explanation }}</p>
       <blockquote class="candidate-quote"><small>{{ item.evidence[0]?.locator }}</small>{{ item.evidence[0]?.quote }}</blockquote>
       <div class="candidate-row-actions"><button class="text-button" :disabled="candidateBusy" @click="approve(item)">确认</button><button class="text-button muted" :disabled="candidateBusy" @click="reject(item)">驳回</button></div>
      </article>
     </div>
     <div v-if="expandedRelations.length" class="candidate-group"><h4>语义扩展 <span>{{ expandedRelations.length }}</span></h4>
      <p class="candidate-hint">由模型依据概念定义推断，不是原文逐字陈述，需逐条确认。</p>
      <article v-for="item in expandedRelations" :key="item.id" class="candidate-entry">
       <div class="candidate-head"><strong>{{ item.name }}</strong><span class="candidate-flag expanded">{{ item.payload.type }} · {{ item.payload.bridge ? '补充' : item.level + ' 层' }}</span></div>
       <p class="candidate-summary">{{ item.payload.explanation }}</p>
       <blockquote class="candidate-quote"><small>目标概念定义</small>{{ item.evidence[0]?.quote }}</blockquote>
       <div class="candidate-row-actions"><button class="text-button" :disabled="candidateBusy" @click="approve(item)">确认</button><button class="text-button muted" :disabled="candidateBusy" @click="reject(item)">驳回</button></div>
      </article>
     </div>
    </template>
   </template>
  </section>
  </template>
  <div v-else-if="document.status==='FAILED'" class="task-empty"><AppIcon name="alert" :size="28"/><h3>处理失败</h3><p>{{ document.error||'请检查文件后重新解析' }}</p></div>
  <div v-else class="task-empty"><AppIcon name="clock" :size="28"/><h3>{{ document.stage.replace('示例：','') }}</h3><div class="task-progress"><span :style="{width:document.progress+'%'}"/></div></div>
 </template>
 <dl v-else class="property-list"><div><dt>格式</dt><dd>{{ document.type }}</dd></div><div><dt>大小</dt><dd>{{ document.size }}</dd></div><div><dt>添加时间</dt><dd>{{ document.createdAt }}</dd></div><div><dt>范围</dt><dd>{{ document.scope||'—' }}</dd></div></dl>
 <div class="inspector-bottom"><el-button :loading="busy" :disabled="['RUNNING','QUEUED'].includes(document.status)" @click="reparse">重新解析</el-button><button class="text-button" :disabled="downloading" @click="downloadOriginal">{{ downloading?'下载中…':'下载原文件' }}<AppIcon name="download" :size="14"/></button></div>
</aside></template>
