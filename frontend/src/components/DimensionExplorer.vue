<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue'
import type { Knowledge, Relation } from '../stores/admin'
import type { LearningSummary, LearningRequest } from '../api/learning'
import { isLearningV2 } from '../api/learning'
import { learningGroups, learningProjection, parseLearningItemNodeId } from '../utils/learningProjection'
import { documentGraphProjection, normalizeTopic, relationMeanings, topicOverviewProjection, type ExplorerNode, type ExplorerRelation } from '../utils/graphExplorer'
import { isInferredRelation, type DimensionRelation } from '../utils/knowledgeDimensions'
import ExplorerCanvas from './ExplorerCanvas.vue'
import KnowledgeProse from './KnowledgeProse.vue'
import AppIcon from './AppIcon.vue'
import { hasKnowledgeSource } from '../api/knowledgeSource'

const props=defineProps<{
  knowledge:(Knowledge&{sourceHighlighted?:boolean})[]
  relations:Relation[]
  centerId:string
  graphQuery?:string
  graphTopic?:string
  graphHighlights?:boolean
  showLearning?:boolean
  documentId?:string
  learning?:LearningSummary|null
  learningLoading?:boolean
  learningGenerating?:boolean
  learningStage?:string
  learningError?:string
  apiBase?:string
  requestFn?:LearningRequest
}>()
const emit=defineEmits<{
  focus:[id:string]
  read:[id:string]
  'open-learning':[payload:{versionId:string;itemId:string}]
  'open-dimension':[payload:{versionId:string;dimensionId:string}]
  generate:[]
  retry:[]
  back:[]
}>()

const active=shallowRef('')
const page=shallowRef(1)
const selectedRelation=shallowRef<Relation|null>(null)

const v2=computed(()=>isLearningV2(props.learning))
const center=computed(()=>props.knowledge.find(n=>n.id===props.centerId))
const groups=computed(()=>learningGroups(props.learning??null))
const learningReady=computed(()=>!!props.learning?.versionId&&(props.learning.state==='READY'||props.learning.state==='PARTIAL'))
const selectedLearning=computed(()=>groups.value.find(g=>g.id===active.value))
const learningView=computed(()=>learningProjection(center.value,props.learning??null,active.value,page.value))
const projection=learningView
const selectedName=computed(()=>selectedLearning.value?.name)
const total=computed(()=>learningView.value.total)
const pages=computed(()=>learningView.value.pages)
const currentPage=computed(()=>learningView.value.page)

const expandedTopic=shallowRef('')
const graphOverview=computed(()=>!expandedTopic.value&&!(props.graphQuery??'').trim()&&!props.graphTopic&&!props.graphHighlights)
const filteredGraphNodes=computed(()=>{
  const query=(props.graphQuery??'').trim().toLocaleLowerCase()
  const topic=props.graphTopic ? normalizeTopic(props.graphTopic) : ''
  let topicNodes=props.knowledge.filter(node=>(!topic||normalizeTopic(node.topic)===topic)&&(!props.graphHighlights||node.sourceHighlighted))
  if(expandedTopic.value)topicNodes=topicNodes.filter(node=>normalizeTopic(node.topic)===expandedTopic.value)
  if(!query)return topicNodes
  const matches=topicNodes.filter(node=>[node.name,node.topic,node.summary,node.semanticKey,node.aliases].join(' ').toLocaleLowerCase().includes(query))
  const matchIds=new Set(matches.map(node=>node.id))
  const visible=new Set(matchIds)
  const topicIds=new Set(topicNodes.map(node=>node.id))
  for(const relation of props.relations){
    if(matchIds.has(relation.from)&&topicIds.has(relation.to))visible.add(relation.to)
    if(matchIds.has(relation.to)&&topicIds.has(relation.from))visible.add(relation.from)
  }
  return topicNodes.filter(node=>visible.has(node.id))
})
const graphNodeIds=computed(()=>new Set(filteredGraphNodes.value.map(node=>node.id)))
const filteredGraphEdges=computed(()=>props.relations.filter(relation=>graphNodeIds.value.has(relation.from)&&graphNodeIds.value.has(relation.to)))
const graphLayout=computed(()=>documentGraphProjection(filteredGraphNodes.value as ExplorerNode[],filteredGraphEdges.value))
const topicOverview=computed(()=>topicOverviewProjection(props.knowledge as ExplorerNode[],props.relations))
const graphNodes=computed(()=>graphOverview.value?topicOverview.value.nodes:graphLayout.value.nodes)
const graphEdges=computed(()=>graphOverview.value?topicOverview.value.edges:graphLayout.value.edges)
const expandedTopicName=computed(()=>props.knowledge.find(node=>normalizeTopic(node.topic)===expandedTopic.value)?.topic??'')

watch(()=>[(props.graphQuery??'').trim(),props.graphTopic??'',!!props.graphHighlights],([query,topic,highlights])=>{
  if(query||topic||highlights)expandedTopic.value=''
})

const readableIds=shallowRef<string[]>([])
watch(()=>[props.documentId,projection.value.nodes.map(n=>n.id).join(',')],async(_,__,onCleanup)=>{
  let activeRequest=true
  onCleanup(()=>{activeRequest=false})
  readableIds.value=[]
  const ids=projection.value.nodes.filter(n=>n.kind!=='dimension'&&!n.id.startsWith('learning:')).map(n=>n.id)
  const found=await Promise.all(ids.map(async id=>await hasKnowledgeSource(id,props.documentId,props.apiBase??'/admin',props.requestFn)?id:null))
  if(activeRequest)readableIds.value=found.filter((id):id is string=>!!id)
},{immediate:true})

function activate(id:string){
  if(id.startsWith('learning:')){
    const parsed=parseLearningItemNodeId(id)
    if(parsed)emit('open-learning',parsed)
    return
  }
  const dimensionId=id.startsWith('dimension:')?id.slice('dimension:'.length):''
  if(dimensionId){
    const group=groups.value.find(g=>g.id===dimensionId)
    if(!group)return
    if(v2.value&&dimensionId!=='comparison'&&props.learning?.versionId&&group.total>0&&!group.relatedConcepts.length){
      emit('open-dimension',{versionId:props.learning.versionId,dimensionId})
      return
    }
    active.value=active.value===dimensionId?'':dimensionId
    page.value=1
    return
  }
  if(id.startsWith('content:'))emit('read',props.centerId)
  else emit('focus',id)
}
function read(id:string){
  const parsed=parseLearningItemNodeId(id)
  if(parsed){emit('open-learning',parsed);return}
  emit('read',id.startsWith('content:')?props.centerId:id)
}
function readActiveArticle(){
  if(props.learning?.versionId&&selectedLearning.value?.article)
    emit('open-dimension',{versionId:props.learning.versionId,dimensionId:active.value})
}
function pageBy(delta:number){page.value=Math.max(1,Math.min(pages.value,currentPage.value+delta))}
function originLabel(relation:DimensionRelation){
  if(isInferredRelation(relation,props.documentId))return '模型拓展'
  return relation.sourceOrigins?.some(origin=>(!props.documentId||props.documentId==='all'||origin.documentId===props.documentId)&&origin.origin==='EXTRACT')?'原文关联':'维护关系'
}
function focusGraphNode(id:string){
  if(id.startsWith('topic:')){
    const topic=topicOverview.value.nodes.find(node=>node.id===id)?.topic
    if(topic)expandedTopic.value=normalizeTopic(topic)
    return
  }
  emit('focus',id)
}
function selectRelation(edge:ExplorerRelation){selectedRelation.value=props.relations.find(relation=>relation.id===edge.id)??null}
function closeRelation(){selectedRelation.value=null}

watch(()=>props.centerId,()=>{
  active.value=''
  page.value=1
  selectedRelation.value=null
})
watch(()=>props.learning?.versionId,()=>{
  if(active.value&&!groups.value.some(group=>group.id===active.value))active.value=''
})
watch(active,()=>{page.value=1})
</script>

<template>
  <section class="dimension-explorer"  aria-label="知识图谱与六维学习">
    <Transition name="graph-screen">
    <section v-show="!showLearning" class="graph-panel" aria-label="文档知识图谱">
      <button v-if="expandedTopic" type="button" class="graph-back" aria-label="返回主题总览" title="返回主题总览" @click="expandedTopic=''"><AppIcon name="left" :size="20"/></button>
      <ExplorerCanvas
        appearance="graph"
        :nodes="graphNodes"
        :edges="graphEdges"
        :center-id="centerId"
        @focus="focusGraphNode"
        @relation="selectRelation"
      >
        <template #controls>
          <span v-if="expandedTopicName" class="graph-topic-name">{{ expandedTopicName }}</span>
        </template>
      </ExplorerCanvas>
      <div v-if="!graphNodes.length" class="graph-empty">
        <AppIcon name="network" :size="28"/>
        <strong>没有找到匹配的知识节点</strong>
        <span>可以清空搜索条件或切换专题</span>
      </div>
    </section>
    </Transition>

    <Transition name="graph-screen">
    <section v-show="showLearning" class="learning-panel" aria-label="当前知识的六维学习结构">
      <button type="button" class="graph-back" aria-label="返回知识图谱" title="返回知识图谱" @click="emit('back')"><AppIcon name="left" :size="20"/></button>
      <ExplorerCanvas
        :readable-ids="readableIds"
        :nodes="projection.nodes"
        :edges="projection.edges"
        :center-id="centerId"
        @focus="activate"
        @details="emit('read',centerId)"
        @read="read"
      >
        <template #controls>
          <span class="dimension-dock-label">{{ selectedName??center?.name??'六维总览' }}</span>
          <div v-if="selectedName" class="dimension-selection" aria-live="polite">
            <span v-if="active==='comparison'">{{ total }} 个对象</span>
            <button aria-label="收起当前维度" title="收起当前维度" @click="active=''"><AppIcon name="x" :size="15"/></button>
          </div>
          <button v-if="selectedLearning?.article&&selectedLearning.total>0" class="text-button" @click="readActiveArticle">阅读全文<AppIcon name="book" :size="15"/></button>
          <span class="dimension-status" aria-live="polite">
            <template v-if="learningGenerating">{{ learningStage||'生成中' }}</template>
            <template v-else-if="learningLoading">加载中…</template>
            <template v-else-if="learning?.state==='QUEUED'">排队中</template>
            <template v-else-if="learning?.state==='RUNNING'">生成中</template>
            <template v-else-if="learningError&&learning?.state!=='FAILED'">{{ learningError }} <button class="button secondary small" @click="emit('retry')">重试加载</button></template>
            <template v-else-if="!learningReady">
              <button class="button secondary small" :disabled="learningGenerating" @click="emit('generate')">{{ learning?.state==='FAILED'?'重新生成':'生成六维内容' }}</button>
            </template>
            <template v-else-if="learning?.freshness==='STALE'"><span title="当前内容使用旧版文档或生成策略，仍可阅读；更新成功后切换新版本">有新版生成策略</span> <button class="button secondary small" @click="emit('generate')">更新内容</button></template>
            <template v-else-if="selectedLearning&&selectedLearning.total===0">该维度暂无内容</template>
          </span>
          <div v-if="pages>1" class="dimension-pagination">
            <button :disabled="currentPage===1" aria-label="上一组" @click="pageBy(-1)"><AppIcon name="left" :size="16"/></button>
            <span>{{ currentPage }} / {{ pages }}</span>
            <button :disabled="currentPage===pages" aria-label="下一组" @click="pageBy(1)"><AppIcon name="chevron" :size="16"/></button>
          </div>
        </template>
      </ExplorerCanvas>
    </section>
    </Transition>

    <el-drawer :model-value="!!selectedRelation" title="知识关系" size="min(480px, 92vw)" destroy-on-close @update:model-value="!$event&&closeRelation()">
      <div v-if="selectedRelation" class="relation-detail">
        <div class="relation-origin" :class="{inferred:originLabel(selectedRelation as DimensionRelation)==='模型拓展'}">{{ originLabel(selectedRelation as DimensionRelation) }}</div>
        <div class="relation-endpoints">
          <strong>{{ props.knowledge.find(node=>node.id===selectedRelation?.from)?.name??'未知节点' }}</strong>
          <span>{{ relationMeanings[selectedRelation.type]??selectedRelation.type }}</span>
          <strong>{{ props.knowledge.find(node=>node.id===selectedRelation?.to)?.name??'未知节点' }}</strong>
        </div>
        <p><KnowledgeProse :content="selectedRelation.explanation||'暂无关系说明'" inline/></p>
        <p v-if="selectedRelation.applicability"><KnowledgeProse :content="selectedRelation.applicability" inline/></p>
        <button class="button secondary" @click="emit('focus',selectedRelation.from);closeRelation()">以起点知识为中心<AppIcon name="arrow" :size="15"/></button>
      </div>
    </el-drawer>
  </section>
</template>

<style scoped>
.dimension-explorer { position:relative; display:flex; flex:1; min-height:0; min-width:0; overflow:hidden; background:var(--surface); }
.graph-panel,.learning-panel { position:absolute; inset:0; display:flex; flex-direction:column; min-width:0; min-height:0; overflow:hidden; background:var(--raised); }
.graph-screen-enter-active,.graph-screen-leave-active { transition:opacity 420ms ease, transform 420ms cubic-bezier(.2,.7,.25,1); }
.graph-screen-enter-from { opacity:0; transform:scale(.985) translateY(8px); }
.graph-screen-leave-to { opacity:0; transform:scale(1.015) translateY(-6px); }
@media(prefers-reduced-motion:reduce) { .graph-screen-enter-active,.graph-screen-leave-active { transition-duration:1ms; } }
.graph-back { position:absolute; top:14px; left:16px; z-index:2; display:grid; place-items:center; width:34px; height:34px; border:0; border-radius:var(--radius-sm); background:transparent; color:var(--accent); cursor:pointer; }
.graph-back:hover { background:var(--active); }
.graph-back:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
.graph-topic-name { color:var(--muted); font-size:12px; white-space:nowrap; padding-inline:6px; }
:deep(.explorer-camera .dimension-dock-label) { max-width:180px; overflow:hidden; text-overflow:ellipsis; color:var(--text); font-size:12px; font-weight:600; white-space:nowrap; }
:deep(.explorer-camera .dimension-selection) { display:flex; align-items:center; gap:5px; flex:none; color:var(--muted); font-size:11px; white-space:nowrap; }
:deep(.explorer-camera .dimension-selection button) { display:grid; place-items:center; width:24px; height:24px; border:0; border-radius:var(--radius-sm); background:transparent; color:var(--muted); }
:deep(.explorer-camera .dimension-status) { display:flex; align-items:center; gap:6px; flex:none; color:var(--muted); font-size:11px; white-space:nowrap; }
:deep(.explorer-camera .dimension-status .button) { min-height:26px; padding:3px 8px; font-size:11px; }
:deep(.explorer-camera .dimension-pagination) { display:flex; align-items:center; gap:4px; color:var(--muted); }
:deep(.explorer-camera .dimension-pagination button) { color:var(--accent); }
:deep(.explorer-camera .dimension-pagination button:disabled) { opacity:.3; }
:deep(.explorer-camera .text-button) { flex:none; font-size:11px; white-space:nowrap; }

.graph-empty { position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:10px; color:var(--muted); pointer-events:none; }
.graph-empty strong { color:var(--text); font-size:14px; font-weight:500; }
.graph-empty span { font-size:12px; }
.relation-detail { padding:4px 2px; }
.relation-origin { margin-bottom:14px; color:var(--muted); font-size:12px; }
.relation-origin.inferred { color:var(--warning); }
.relation-endpoints { display:flex; flex-wrap:wrap; align-items:center; gap:10px; font-size:15px; }
.relation-endpoints span { color:var(--accent); font-size:12px; }
.relation-detail p { margin-top:16px; line-height:1.85; color:var(--muted); }
@media(max-width:900px) { :deep(.explorer-camera .dimension-dock-label) { max-width:110px; } }
@media(hover:hover) {
  :deep(.explorer-camera .dimension-selection button:hover) { background:var(--active); color:var(--accent); }
}
</style>