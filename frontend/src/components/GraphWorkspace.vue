<script setup lang="ts">
import { computed, nextTick, shallowRef, watch } from 'vue'
import { useAdminStore, type Knowledge, type Relation } from '../stores/admin'
import { graphDegrees, normalizeTopic } from '../utils/graphExplorer'
import { buildKnowledgeOutline } from '../utils/knowledgeStructure'
import { useKnowledgeLearning } from '../composables/useKnowledgeLearning'
import { subjectHomes, subjectPath, useTeachingOutlines } from '../composables/useTeachingOutlines'
import { isSourceHighlighted } from '../utils/sourceHighlights'
import { type LearningRequest } from '../api/learning'
import { hasKnowledgeSource } from '../api/knowledgeSource'
import DimensionExplorer from './DimensionExplorer.vue'
import SpaceKnowledgeBrowser from './SpaceKnowledgeBrowser.vue'
import AppIcon from './AppIcon.vue'
import KnowledgeReaderDrawer from './KnowledgeReaderDrawer.vue'
import KnowledgeFilters from './KnowledgeFilters.vue'

const props=defineProps<{knowledge:Knowledge[];relations:Relation[];initialNode?:string;documentId?:string;apiBase?:string;request?:LearningRequest;documents?:{id:string;knowledgeIds?:string[]}[]}>()
const emit=defineEmits<{focus:[id:string]}>()
const centerId=shallowRef(''),readingId=shallowRef(''),detailOpen=shallowRef(false)
const readingDocumentId = shallowRef<string>()
const graphQuery=shallowRef(''),graphTopic=shallowRef(''),graphHighlights=shallowRef(false)
const directoryOpen=shallowRef(false),showLearning=shallowRef(false)
const graphTopics=computed(()=>[...new Set(props.knowledge.map(n=>n.topic).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'zh-CN')).map(name=>({value:normalizeTopic(name),label:name})))
const briefReading=shallowRef(false),sourceAvailable=shallowRef(false)
watch([centerId,()=>props.documentId],async([id,doc],_,onCleanup)=>{let active=true;onCleanup(()=>{active=false});sourceAvailable.value=false;if(id){const found=await hasKnowledgeSource(id,doc,apiBase,requestFn);if(active)sourceAvailable.value=found}})
const admin = useAdminStore()
const apiBase=props.apiBase??'/admin', requestFn=props.request
const documentList=computed(()=>props.documents??admin.data.documents)
const learning=useKnowledgeLearning({apiBase,request:requestFn})
type ReaderTarget=
 | {kind:'item';profileId:string;versionId:string;itemId:string}
 | {kind:'dimension';profileId:string;versionId:string;dimensionId:string;query?:string}
const learningTarget=shallowRef<ReaderTarget|null>(null)
const selected=computed(()=>props.knowledge.find(n=>n.id===centerId.value))
const { outlines, loading: outlineLoading } = useTeachingOutlines(() => props.documentId && props.documentId !== 'all'
  ? props.documentId : documentList.value.map(document => document.id).join(','), {apiBase,request:requestFn})
const outlineHomes = computed(() => outlines.value.map(outline => ({
  documentId: outline.documentId,
  homes: subjectHomes(outline),
})))
const firstPublishedSubject = computed(() => {
  const subjects = outlines.value.flatMap(outline => outline.units.flatMap(group => group.children))
  const available = new Map(props.knowledge.map(node => [node.id, node]))
  return subjects.map(subject => available.get(subject.subjectKnowledgeId ?? '')).find(Boolean)
})
const learningContext = computed(() => {
  const id = centerId.value
  const preferredDocuments = selected.value?.documentPaths?.filter(path => !path.reference) ?? []
  const outline = preferredDocuments.map(path => outlineHomes.value.find(item => item.documentId === path.documentId))
    .find(item => item?.homes.has(id)) ?? outlineHomes.value.find(item => item.homes.has(id))
  const home = outline?.homes.get(id)
  const documentId = props.documentId && props.documentId !== 'all'
    ? props.documentId : outline?.documentId ?? documentList.value.find(document => document.knowledgeIds?.includes(id))?.id
  return { id: home?.subjectKnowledgeId ?? id, documentId, home }
})
const readingKnowledge=computed(()=>props.knowledge.find(n=>n.id===(readingId.value||centerId.value)))
const readingChildren = computed(() => {
  if (learningTarget.value?.kind !== 'dimension') return []
  const outline = outlines.value.find(item => item.documentId === readingDocumentId.value)
  const topic = subjectPath(outline?.units ?? [], readingId.value).at(-1)
  return (topic?.children ?? []).filter(unit =>
    !!unit.subjectKnowledgeId && unit.dimensionId === (learningTarget.value?.kind === 'dimension' ? learningTarget.value.dimensionId : null))
    .map(unit => ({ id: unit.subjectKnowledgeId!, title: unit.title }))
})
function followTeachingChild(id: string) {
  detailOpen.value = false
  focus(id)
}
const isHighlight=(node:Knowledge)=>isSourceHighlighted(node,props.documentId)
const graphNodes=computed(()=>props.knowledge.map(node=>({...node,sourceHighlighted:isHighlight(node)})))
const degrees=computed(()=>graphDegrees(props.knowledge,props.relations))
const ranked=computed(()=>[...props.knowledge].sort((a,b)=>Number(isHighlight(b))-Number(isHighlight(a))||(degrees.value.get(b.id)??0)-(degrees.value.get(a.id)??0)||a.name.localeCompare(b.name,'zh-CN')))
function readKnowledge(id=centerId.value){briefReading.value=false;learningTarget.value=null;readingId.value=id;readingDocumentId.value=props.documentId;detailOpen.value=true}
function selectKnowledge(id:string){directoryOpen.value=false;briefReading.value=false;focus(id)}
function openLearningItem(payload:{versionId:string;itemId:string}){
 const profileId=learning.summary.value?.profileId
 if(!profileId)return
 readingId.value=learningContext.value.id
 readingDocumentId.value=learningContext.value.documentId
 learningTarget.value={kind:'item',profileId,versionId:payload.versionId,itemId:payload.itemId};detailOpen.value=true
}
function openLearningDimension(payload:{versionId:string;dimensionId:string;query?:string}){
 briefReading.value=false
 const profileId=learning.summary.value?.profileId
 if(!profileId)return
 readingId.value=learningContext.value.id
 readingDocumentId.value=learningContext.value.documentId
 learningTarget.value={kind:'dimension',profileId,versionId:payload.versionId,dimensionId:payload.dimensionId};detailOpen.value=true
}
async function openSection(value:{knowledgeId:string;query:string}){
 directoryOpen.value=false;focus(value.knowledgeId);await nextTick()
 const documentId = learningContext.value.documentId
 const data=await learning.load(value.knowledgeId,documentId)
 if(!data?.versionId||centerId.value!==value.knowledgeId)return
 readingId.value=value.knowledgeId
 readingDocumentId.value=documentId
 learningTarget.value={kind:'dimension',profileId:data.profileId,versionId:data.versionId,dimensionId:/头插|尾插|版本/.test(value.query)?'advanced':'mechanism',query:value.query};detailOpen.value=true
}
function generateLearning(){void learning.generate(learningContext.value.id,learningContext.value.documentId)}
function retryLearning(){void learning.load(learningContext.value.id,learningContext.value.documentId,undefined,true)}
function focus(id:string,openLearning=true){
 if(!props.knowledge.some(n=>n.id===id))return
 if(openLearning)showLearning.value=true
 centerId.value=id;emit('focus',id)
}
function backToGraph(){showLearning.value=false}
watch([()=>props.knowledge, outlineLoading],()=>{
 if(outlineLoading.value||selected.value)return
 const first=props.knowledge.find(n=>n.id===props.initialNode)??firstPublishedSubject.value??buildKnowledgeOutline(ranked.value,props.documentId)[0]?.items[0]??ranked.value[0]
 if(first)focus(first.id,false);else centerId.value=''
},{immediate:true})
watch(()=>props.initialNode,id=>{if(id&&id!==centerId.value)focus(id,false)})
watch([() => learningContext.value.id, () => learningContext.value.documentId, outlineLoading, centerId], ([id, documentId, waiting]) => {
  learningTarget.value = null
  if (!waiting) void learning.load(id, documentId)
}, { immediate: true })
</script>
<template>
 <section class="knowledge-explorer" aria-label="文档知识探索">
  <header class="workspace-toolbar">
   <div class="workspace-leading"><slot name="leading" :learning="showLearning"/></div>
   <div class="workspace-tools">
    <el-input v-model="graphQuery" class="workspace-search" clearable placeholder="搜索知识节点" aria-label="搜索图谱知识"><template #prefix><AppIcon name="search" :size="16"/></template></el-input>
    <KnowledgeFilters v-model:topic="graphTopic" v-model:highlights="graphHighlights" context="space" :topics="graphTopics" :show-tags="false"/>
    <el-popover v-model:visible="directoryOpen" trigger="click" placement="bottom-start" :width="360" :show-arrow="false" popper-class="workspace-directory-popover">
     <template #reference><button class="workspace-tool" :class="{active:directoryOpen}" aria-label="知识目录"><AppIcon name="library" :size="17"/>目录<AppIcon name="down" :size="14"/></button></template>
     <div class="workspace-directory"><SpaceKnowledgeBrowser :items="ranked" :selected-id="centerId" :document-id="documentId" :outlines="outlines" @select="selectKnowledge" @read="readKnowledge" @section="openSection"/></div>
    </el-popover>
    <button v-if="graphTopic||graphHighlights" class="workspace-tool" @click="graphTopic='';graphHighlights=false">清除筛选</button>
   </div>
  </header>
  <div class="explorer-main" aria-label="知识图谱画布">
   <div v-if="!knowledge.length" class="empty-state"><AppIcon name="network" :size="30"/><h3>暂无已入库知识</h3><RouterLink :to="apiBase==='/user'?'/user/space':'/documents'" class="text-button">查看文档解析结果</RouterLink></div>
   <DimensionExplorer v-else :knowledge="graphNodes" :relations="relations" :center-id="centerId" :graph-query="graphQuery" :graph-topic="graphTopic" :graph-highlights="graphHighlights" :show-learning="showLearning" :document-id="documentId" :api-base="apiBase" :request-fn="requestFn" :learning="learning.summary.value" :learning-loading="outlineLoading||learning.loading.value" :learning-generating="learning.generating.value" :learning-stage="learning.stage.value" :learning-error="learning.error.value" @focus="focus" @read="readKnowledge" @open-learning="openLearningItem" @open-dimension="openLearningDimension" @generate="generateLearning" @retry="retryLearning" @back="backToGraph"/>
  </div>
  <KnowledgeReaderDrawer v-model="detailOpen" :knowledge="readingKnowledge" :document-id="readingDocumentId" :learning-target="learningTarget" :api-base="apiBase" :request-fn="requestFn" :teaching-children="readingChildren" :brief="briefReading" @follow-teaching-child="followTeachingChild"/>
 </section>
</template>
<style scoped>
.knowledge-explorer { display:flex; flex-direction:column; flex:1; min-height:0; min-width:0; background:var(--surface); overflow:hidden; }
.workspace-toolbar { flex:none; display:flex; align-items:center; gap:20px; min-height:60px; padding:10px 20px; border-bottom:1px solid var(--border); background:var(--surface); }
.workspace-leading { display:flex; align-items:center; gap:12px; min-width:0; flex:none; }
.workspace-tools { display:flex; align-items:center; gap:10px; flex:1; min-width:0; }
.workspace-search { width:clamp(170px,23vw,320px); }
.workspace-tool { display:inline-flex; align-items:center; gap:7px; white-space:nowrap; border:0; background:transparent; border-radius:var(--radius-sm); height:36px; padding:0 10px; color:var(--text); font-size:13px; }
.workspace-tool:hover,.workspace-tool.active { color:var(--accent); background:var(--active); }
.workspace-directory { display:flex; flex-direction:column; height:min(560px,70vh); min-height:180px; }
.explorer-main { display:flex; flex-direction:column; flex:1; min-height:0; min-width:0; }
@media(max-width:900px) { .workspace-toolbar { flex-wrap:wrap; gap:8px; padding:8px 12px; } .workspace-tools { flex:1 1 auto; } .workspace-search { width:180px; } }
</style>