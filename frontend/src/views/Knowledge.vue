<script setup lang="ts">
import { computed, nextTick, reactive, ref, shallowRef, useTemplateRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { useAdminStore, type Knowledge } from '../stores/admin'
import AppIcon from '../components/AppIcon.vue'
import SourceHighlightBadge from '../components/SourceHighlightBadge.vue'
import { isSourceHighlighted } from '../utils/sourceHighlights'
import KnowledgeDirectory from '../components/KnowledgeDirectory.vue'
import KnowledgeFilters from '../components/KnowledgeFilters.vue'
import KnowledgeReading from '../components/KnowledgeReading.vue'
import KnowledgeReaderDrawer from '../components/KnowledgeReaderDrawer.vue'
import { usePaneResize } from '../composables/usePaneResize'
import { useKnowledgeLearning } from '../composables/useKnowledgeLearning'
import { learningGroups } from '../utils/learningProjection'
import { relationMeanings } from '../utils/graphExplorer'
import { knowledgePath, knowledgeScopeKey, knowledgeInScope, knowledgeScopeLabels, visibleKnowledgeSelection } from '../utils/knowledgeStructure'
const admin=useAdminStore(), route=useRoute()
const query=ref(String(route.query.q??'')), tab=ref('ALL'), scope=ref(''), missing=ref(route.query.missing==='1'), drawer=ref(false), formRef=ref<FormInstance>()
const onlyHighlights=ref(false)
const highlightDocument=computed(()=>String(route.query.document??'')||(scope.value?admin.data.documents.find(d=>scopeKey(d.scope)===scopeKey(scope.value))?.id:'')||'')
const isHighlight=(item:Knowledge)=>isSourceHighlighted(item,highlightDocument.value)
const empty=():Knowledge=>({id:crypto.randomUUID(),name:'',semanticKey:'',aliases:'',scope:'Java',topic:'集合框架',sectionPath:'',topicOrder:10000,summary:'',content:'',applicability:'',status:'DRAFT',updatedAt:'',sourceId:''})
const form=reactive<Knowledge>(empty())
const editing=ref(false), selectedId=ref(''), readingOpen=ref(false)
const learning=useKnowledgeLearning()
type ReaderTarget=
 | {kind:'item';profileId:string;versionId:string;itemId:string}
 | {kind:'dimension';profileId:string;versionId:string;dimensionId:string;query?:string}
const learningTarget=shallowRef<ReaderTarget|null>(null)
const learningGroupsList=computed(()=>{const data=learning.summary.value;const groups=learningGroups(data);return data?.schemaVersion==='learning.v2'&&data.readingMode==='BRIEF'?groups.filter(group=>group.id==='basics').map(group=>({...group,name:'知识解释'})):groups})
const learningReady=computed(()=>!!learning.summary.value?.versionId&&(learning.summary.value.state==='READY'||learning.summary.value.state==='PARTIAL'))
const learningTotal=computed(()=>learningGroupsList.value.reduce((sum,group)=>sum+group.total,0))
function generateLearning(){const current=selected.value;if(current)void learning.generate(current.id,selectedDocument.value)}
function openLearning(group:{id:string;items:{id:string}[];total:number}){
 const summary=learning.summary.value,profileId=summary?.profileId,versionId=summary?.versionId
 if(!profileId||!versionId)return
 if(summary.schemaVersion==='learning.v2'){
  if(!group.total)return
  learningTarget.value={kind:'dimension',profileId,versionId,dimensionId:group.id};readingOpen.value=true;return
 }
 const first=group.items[0]
 if(!first)return
 learningTarget.value={kind:'item',profileId,versionId,itemId:first.id};readingOpen.value=true
}
async function openSection(value:{knowledgeId:string;query:string}){
 if(!orderedRows.value.some(item=>item.id===value.knowledgeId))return
 selectedId.value=value.knowledgeId;await nextTick()
 const context=selectedDocument.value
 const data=await learning.load(value.knowledgeId,context)
 if(!data?.versionId||selected.value?.id!==value.knowledgeId||selectedDocument.value!==context)return
 learningTarget.value={kind:'dimension',profileId:data.profileId,versionId:data.versionId,dimensionId:/头插|尾插|版本/.test(value.query)?'advanced':'mechanism',query:value.query};readingOpen.value=true
}
function readKnowledge(id:string){if(!orderedRows.value.some(item=>item.id===id))return;selectedId.value=id;learningTarget.value=null;readingOpen.value=true}
function followRelatedConcept(id:string){
 if(!orderedRows.value.some(item=>item.id===id))return
 readingOpen.value=false;selectedId.value=id;learningTarget.value=null
}
const rules:FormRules={name:[{required:true,message:'请输入标准名称',trigger:'blur'}],semanticKey:[{required:true,message:'请输入唯一语义标识',trigger:'blur'}],summary:[{required:true,message:'请填写简短定义',trigger:'blur'}]}
const sourceDocument=computed(()=>admin.data.documents.find(item=>item.id===String(route.query.document??'')))
const documentIds=computed(()=>route.query.document?new Set(sourceDocument.value?.knowledgeIds??[]):null)
const documentKnowledge=computed(()=>admin.data.knowledge.filter(k=>!documentIds.value||documentIds.value.has(k.id)))
const scopeKey=knowledgeScopeKey
const inScope=knowledgeInScope
const rows=computed(()=>documentKnowledge.value.filter(k=>(!onlyHighlights.value||isHighlight(k))&&(tab.value==='ALL'||k.status===tab.value)&&inScope(k,scope.value)&&(!missing.value||!k.sourceId)&&(!query.value||[k.name,k.aliases,k.semanticKey].some(s=>s.toLowerCase().includes(query.value.toLowerCase())))))
function open(item?:Knowledge){Object.assign(form,item?{...item}:empty());editing.value=!!item;drawer.value=true;formRef.value?.clearValidate()}
const saving=ref(false)
async function save(){if(saving.value)return;saving.value=true;try{await persist()}finally{saving.value=false}}
async function persist(){
 if(!await formRef.value?.validate().catch(()=>false)) {
  await nextTick()
  const element=formRef.value?.$el as HTMLElement|undefined
  element?.querySelector<HTMLInputElement>('.is-error input,.is-error textarea')?.focus()
  return
 }
 if(admin.data.knowledge.some(k=>k.semanticKey===form.semanticKey.trim()&&k.id!==form.id)){ElMessage.error('语义标识已存在，请避免重复建库');return}
 try {
  await admin.saveKnowledge({...form,name:form.name.trim(),semanticKey:form.semanticKey.trim(),status:form.status})
  drawer.value=false;ElMessage.success('知识已保存')
 }catch(cause){ElMessage.error(cause instanceof Error?cause.message:'保存失败')}
}
function handleRoute(){query.value=String(route.query.q??'');missing.value=route.query.missing==='1';if(route.query.create==='1')open();if(route.query.edit){const item=admin.data.knowledge.find(k=>k.id===route.query.edit);if(item){selectedId.value=item.id;open(item)}}}
watch(()=>route.fullPath,handleRoute,{immediate:true})
const orderedRows=computed(()=>[...rows.value].sort((a,b)=>(a.topicOrder??10000)-(b.topicOrder??10000)||a.topic.localeCompare(b.topic,'zh-CN')||Number(isHighlight(b))-Number(isHighlight(a))||a.name.localeCompare(b.name,'zh-CN')))
const selected=computed(()=>visibleKnowledgeSelection(orderedRows.value,selectedId.value))
const selectedDocument=computed(()=>{
 const item=selected.value
 if(!item)return ''
 const documents=admin.data.documents
 const preferred=highlightDocument.value
 if(preferred&&documents.some(d=>d.id===preferred&&d.knowledgeIds?.includes(item.id)))return preferred
 const path=knowledgePath(item,'',scope.value)
 return documents.find(d=>d.id===path?.documentId&&d.knowledgeIds?.includes(item.id))?.id
  ??documents.find(d=>d.knowledgeIds?.includes(item.id)&&scopeKey(d.scope)===scopeKey(item.scope))?.id
  ??documents.find(d=>d.knowledgeIds?.includes(item.id))?.id??''
})
watch([()=>selected.value?.id,selectedDocument],()=>{
 readingOpen.value=false;learningTarget.value=null;learning.reset()
 const id=selected.value?.id
 if(id)void learning.load(id,selectedDocument.value)
},{immediate:true,flush:'sync'})
watch(orderedRows,items=>{
 const id=visibleKnowledgeSelection(items,selectedId.value)?.id??''
 if(id!==selectedId.value)selectedId.value=id
},{immediate:true})
const linkedRelations=computed(()=>admin.data.relations.filter(r=>r.from===selected.value?.id||r.to===selected.value?.id))
const selectedSource=computed(()=>admin.data.sources.find(s=>s.id===selected.value?.sourceId))
const scopes=computed(()=>knowledgeScopeLabels(documentKnowledge.value))
watch(scopes,labels=>{if(scope.value&&!labels.some(label=>scopeKey(label)===scopeKey(scope.value)))scope.value=''})
const splitPane=useTemplateRef<HTMLElement>('splitPane')
const pane=usePaneResize(splitPane,'zhixu.knowledge-directory-ratio')
const inspector = useTemplateRef<HTMLElement>('inspector')
const detailVersion = shallowRef(0)
watch(()=>selected.value?.id, async()=>{detailVersion.value++;await nextTick();inspector.value?.scrollTo({top:0,behavior:'instant'})})
</script>
<template><div class="knowledge-page">
 <div v-if="route.query.document" class="document-filter-note"><span>{{ sourceDocument?.name??'未找到文档' }}</span><RouterLink to="/knowledge" class="text-button">全部知识<AppIcon name="x" :size="14"/></RouterLink></div>
 <div class="workspace-toolbar"><el-input v-model="query" placeholder="搜索知识" aria-label="搜索知识点" clearable class="search-field"><template #prefix><AppIcon name="search" :size="16"/></template></el-input><KnowledgeFilters v-model:status="tab" v-model:highlights="onlyHighlights" v-model:missing="missing"/><el-button type="primary" @click="open()"><AppIcon name="plus" :size="16"/>新建知识</el-button></div>
 <div class="knowledge-browser">
 <nav class="knowledge-domains" aria-label="知识大分类"><h2>知识分类</h2><button v-for="item in scopes" :key="item" :class="{selected:scope===item}" :aria-pressed="scope===item" @click="scope=item"><span>{{ item||'全部知识' }}</span><small>{{ documentKnowledge.filter(k=>inScope(k,item)).length }}</small></button></nav>
 <div ref="splitPane" class="knowledge-split" :class="{resizing:pane.resizing.value}" :style="{'--directory-ratio':pane.ratio.value}">
 <KnowledgeDirectory :items="orderedRows" :scope="scope" :selected-id="selected?.id" :document-id="highlightDocument" :searching="!!query.trim()" @select="selectedId=$event" @read="readKnowledge" @section="openSection"/>
 <div class="pane-separator" role="separator" tabindex="0" aria-label="调整知识目录和详情宽度" aria-orientation="vertical" :aria-valuenow="Math.round(pane.ratio.value*100)" :aria-valuemin="Math.round(pane.minimum.value*100)" :aria-valuemax="Math.round(pane.maximum.value*100)" aria-controls="knowledge-details-panel" title="左右拖动调整宽度，双击恢复默认；方向键微调" @pointerdown="pane.start" @pointermove="pane.move" @pointerup="pane.end" @pointercancel="pane.end" @lostpointercapture="pane.end" @keydown="pane.keyboard" @dblclick="pane.reset"><i/></div>
 <aside v-if="selected" id="knowledge-details-panel" ref="inspector" class="knowledge-inspector" aria-label="知识详情" tabindex="0"><div :key="detailVersion" class="detail-body"><div class="inspector-heading"><span class="inspector-kicker">{{ selected.scope }}</span><button class="text-button" @click="open(selected)">编辑<AppIcon name="arrow" :size="14"/></button></div><h2 class="knowledge-title">{{ selected.name }}<SourceHighlightBadge :knowledge="selected" :document-id="selectedDocument"/></h2><p v-if="selected.sectionPath||knowledgePath(selected,highlightDocument,scope)" class="muted small">{{ knowledgePath(selected,highlightDocument,scope)?.path.join(' / ')||selected.sectionPath }}</p><p class="definition">{{ selected.summary }}</p><div class="inspector-section learning-section"><h3>学习内容 <span v-if="learningReady">{{ learningTotal }}</span></h3><template v-if="learningReady"><button v-for="group in learningGroupsList" :key="group.id" class="learning-dimension" :disabled="!group.total" :title="group.hint" @click="openLearning(group)"><span>{{ group.name }}</span><small>{{ group.total ? `${group.total} ${group.unit}` : '—' }}</small></button></template><p v-else-if="learning.generating.value" class="muted small">生成中：{{ learning.stage.value || '已排队' }}</p><p v-else-if="learning.loading.value" class="muted small">加载中…</p><template v-else><p v-if="learning.error.value" class="muted small">{{ learning.error.value }}</p><button class="text-button" :disabled="learning.loading.value" @click="generateLearning">{{ learning.state.value === 'FAILED' ? '重新生成' : '生成学习内容' }}</button></template></div><KnowledgeReading :knowledge="selected" :document-id="selectedDocument" compact @read="readingOpen=true"/><div class="inspector-section"><h3>关联 <span>{{ linkedRelations.length }}</span></h3><RouterLink v-for="edge in linkedRelations" :key="edge.id" to="/relations" class="linked-node"><span>{{ admin.knowledgeName(edge.from===selected.id?edge.to:edge.from) }}</span><small>{{ relationMeanings[edge.type] ?? edge.type }}</small></RouterLink><span v-if="!linkedRelations.length" class="muted small">暂无关联</span></div><div class="inspector-section"><h3>来源</h3><a v-if="selectedSource?.url" :href="selectedSource.url" target="_blank" rel="noopener noreferrer" class="source-reference">{{ selectedSource.title }}<AppIcon name="external" :size="13"/></a><span v-else class="muted small">{{ selectedSource?.title??'未关联来源' }}</span></div><dl class="property-list"><div><dt>适用范围</dt><dd>{{ selected.applicability||'—' }}</dd></div></dl><details class="evidence-details"><summary>语义标识</summary><code class="break-token">{{ selected.semanticKey }}</code></details></div></aside><aside v-else id="knowledge-details-panel" class="knowledge-inspector"><div class="empty-state"><h3>暂无可查看的知识</h3></div></aside>
 </div></div>
 <KnowledgeReaderDrawer v-model="readingOpen" :knowledge="selected" :document-id="selectedDocument" :learning-target="learningTarget" @follow-teaching-child="followRelatedConcept"/>
 <el-drawer v-model="drawer" :title="editing?'编辑知识点':'新建知识点'" size="min(580px, 100vw)" destroy-on-close><el-form ref="formRef" :model="form" :rules="rules" label-position="top"><el-form-item label="名称" prop="name"><el-input v-model="form.name" maxlength="100"/></el-form-item><el-form-item label="语义标识" prop="semanticKey"><el-input v-model="form.semanticKey" placeholder="java:java.util.HashMap"/></el-form-item><el-form-item label="定义" prop="summary"><el-input v-model="form.summary" type="textarea" :rows="3"/></el-form-item><el-form-item label="状态"><el-select v-model="form.status"><el-option label="已入库" value="PUBLISHED"/><el-option label="未入库" value="DRAFT"/><el-option label="已停用" value="DISABLED"/></el-select></el-form-item><el-form-item label="来源"><el-select v-model="form.sourceId" clearable placeholder="选择来源"><el-option v-for="source in admin.data.sources" :key="source.id" :label="source.title" :value="source.id"/></el-select></el-form-item><details class="optional-fields"><summary>更多属性</summary><div class="form-grid"><el-form-item label="范围"><el-select v-model="form.scope"><el-option v-for="scope in ['Java','公共基础','MySQL','Redis']" :key="scope" :value="scope" :label="scope"/></el-select></el-form-item><el-form-item label="主题"><el-input v-model="form.topic"/></el-form-item></div><el-form-item label="别名"><el-input v-model="form.aliases"/></el-form-item><el-form-item label="适用条件"><el-input v-model="form.applicability"/></el-form-item><el-form-item label="完整内容"><el-input v-model="form.content" type="textarea" :rows="5"/></el-form-item></details></el-form><template #footer><el-button @click="drawer=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存知识点</el-button></template></el-drawer>

</div></template>

<style scoped>
.knowledge-page { display:flex; flex-direction:column; height:calc(100dvh - 64px); min-height:560px; }
.knowledge-page .workspace-toolbar { flex:none; flex-wrap:wrap; gap:var(--s3); margin-bottom:var(--s4); }
.knowledge-page .workspace-toolbar>.el-button { margin-left:auto; }
.knowledge-browser { flex:1; display:grid; grid-template-columns:168px minmax(0,1fr); min-height:0; border:1px solid var(--border); border-radius:var(--radius); overflow:hidden; }
.knowledge-browser .knowledge-inspector { display:block; min-height:0; min-width:0; overflow-y:auto; overscroll-behavior:contain; padding:var(--s6); border-left:0; }
.knowledge-title { display:flex; align-items:center; flex-wrap:wrap; gap:var(--s2); }
.detail-body { max-width:780px; }
.knowledge-inspector h2 { margin:var(--s5) 0 var(--s3); font-size:var(--fs-xl); }
.knowledge-inspector .muted { overflow-wrap:anywhere; }
.knowledge-inspector .definition { margin-block:var(--s5); }
.knowledge-inspector .inspector-heading { position:sticky; top:calc(-1 * var(--s6)); background:var(--surface); padding-block:var(--s3); z-index:1; }

.knowledge-domains { overflow-y:auto; min-width:0; padding:var(--s4) var(--s3); border-right:1px solid var(--border); overscroll-behavior:contain; }
.knowledge-domains h2 { margin:0 var(--s2) var(--s4); font-size:var(--fs-sm); color:var(--muted); font-weight:400; }
.knowledge-domains button { display:flex; align-items:center; justify-content:space-between; gap:var(--s2); width:100%; min-height:44px; margin-bottom:var(--s1); border:0; border-radius:var(--radius-sm); padding:var(--s2); background:none; text-align:left; font-size:var(--fs-sm); }
.knowledge-domains button.selected { color:var(--accent); background:var(--active); }
.knowledge-domains small { color:var(--muted); font:var(--fs-xs) var(--font-mono); }
.knowledge-split { display:grid; grid-template-columns:minmax(0,calc((100% - 10px)*var(--directory-ratio))) 10px minmax(0,1fr); min-height:0; min-width:0; }
.knowledge-split.resizing { user-select:none; cursor:col-resize; }
.pane-separator { display:flex; align-items:center; justify-content:center; border-inline:1px solid var(--rule); background:var(--raised); cursor:col-resize; touch-action:none; }
.pane-separator i { height:32px; width:3px; border-radius:var(--radius-sm); background:var(--control); }
.pane-separator:focus-visible { outline:2px solid var(--accent); outline-offset:-2px; }
.pane-separator:focus-visible i,.resizing .pane-separator i { background:var(--accent); }
@media(hover:hover) { .knowledge-domains button:not(.selected):hover { background:var(--raised); } .pane-separator:hover i { background:var(--accent); } }
</style>

<style scoped>
.learning-section .learning-dimension { display:flex; align-items:center; justify-content:space-between; width:100%; gap:var(--s2); padding:var(--s2) 0; border:0; border-bottom:1px solid var(--rule); background:none; text-align:left; font-size:var(--fs-sm); color:var(--text); }
.learning-section .learning-dimension small { color:var(--muted); font:var(--fs-xs) var(--font-mono); }
.learning-section .learning-dimension:disabled { color:var(--muted); opacity:.55; }
@media(hover:hover) { .learning-section .learning-dimension:not(:disabled):hover { color:var(--accent); } }
</style>
