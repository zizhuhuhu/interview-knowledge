<script setup lang="ts">
import { useInspectorNavigation } from '../composables/useInspectorNavigation'
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { useAdminStore, type Knowledge } from '../stores/admin'
import PageHeader from '../components/PageHeader.vue'
import AppIcon from '../components/AppIcon.vue'
import StatusTag from '../components/StatusTag.vue'
const admin=useAdminStore(), route=useRoute()
const query=ref(String(route.query.q??'')), tab=ref('ALL'), scope=ref(''), missing=ref(route.query.missing==='1'), drawer=ref(false), formRef=ref<FormInstance>()
const empty=():Knowledge=>({id:crypto.randomUUID(),name:'',semanticKey:'',aliases:'',scope:'Java',topic:'集合框架',summary:'',content:'',applicability:'',status:'DRAFT',updatedAt:'',sourceId:''})
const form=reactive<Knowledge>(empty())
const editing=ref(false), selectedId=ref('')
const rules:FormRules={name:[{required:true,message:'请输入标准名称',trigger:'blur'}],semanticKey:[{required:true,message:'请输入唯一语义标识',trigger:'blur'}],summary:[{required:true,message:'请填写简短定义',trigger:'blur'}]}
const states=[{value:'ALL',label:'全部知识'},{value:'PUBLISHED',label:'已入库'},{value:'DRAFT',label:'未入库'},{value:'DISABLED',label:'已停用'}]
const sourceDocument=computed(()=>admin.data.documents.find(item=>item.id===String(route.query.document??'')))
const documentIds=computed(()=>route.query.document?new Set(sourceDocument.value?.knowledgeIds??[]):null)
const documentKnowledge=computed(()=>admin.data.knowledge.filter(k=>!documentIds.value||documentIds.value.has(k.id)))
const rows=computed(()=>documentKnowledge.value.filter(k=>(tab.value==='ALL'||k.status===tab.value)&&(!scope.value||k.scope===scope.value)&&(!missing.value||!k.sourceId)&&(!query.value||[k.name,k.aliases,k.semanticKey].some(s=>s.toLowerCase().includes(query.value.toLowerCase())))))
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
function handleRoute(){query.value=String(route.query.q??'');missing.value=route.query.missing==='1';if(route.query.create==='1')open();if(route.query.edit){const item=admin.data.knowledge.find(k=>k.id===route.query.edit);if(item)open(item)}}
watch(()=>route.fullPath,handleRoute,{immediate:true})
const selected=computed(()=>rows.value.find(k=>k.id===selectedId.value)??rows.value[0])
const linkedRelations=computed(()=>admin.data.relations.filter(r=>r.from===selected.value?.id||r.to===selected.value?.id))
const selectedSource=computed(()=>admin.data.sources.find(s=>s.id===selected.value?.sourceId))
const scopes=computed(()=>['',...new Set(['Java','公共基础','MySQL','Redis',...admin.data.knowledge.map(item=>item.scope).filter(Boolean)])])
const { inspect, backToList }=useInspectorNavigation(selectedId,'.knowledge-workspace')
</script>
<template><div>
 <PageHeader title="知识"><el-button type="primary" @click="open()"><AppIcon name="plus" :size="16"/>新建知识</el-button></PageHeader>
 <div v-if="route.query.document" class="document-filter-note"><span>{{ sourceDocument?.name??'未找到文档' }}</span><RouterLink to="/knowledge" class="text-button">全部知识<AppIcon name="x" :size="14"/></RouterLink></div>
 <div class="workspace-toolbar"><el-input v-model="query" placeholder="搜索知识" aria-label="搜索知识点" clearable class="search-field"><template #prefix><AppIcon name="search" :size="16"/></template></el-input><el-select v-model="tab" aria-label="知识状态" class="scope-field"><el-option v-for="state in states" :key="state.value" :value="state.value" :label="state.label"/></el-select><el-checkbox v-model="missing">缺少来源</el-checkbox><span class="result-count">{{ rows.length }} 个</span></div>
 <div class="knowledge-workspace" :class="{'inspect-open':!!selectedId}"><aside class="topic-rail" aria-label="知识分类"><button v-for="item in scopes" :key="item" :class="{selected:scope===item}" :aria-pressed="scope===item" @click="scope=item"><span>{{ item||'全部知识' }}</span><small>{{ documentKnowledge.filter(k=>!item||k.scope===item).length }}</small></button></aside>
 <section class="knowledge-list" aria-label="知识目录"><button v-for="item in rows" :key="item.id" class="knowledge-entry" :class="{selected:selected?.id===item.id}" :aria-pressed="selected?.id===item.id" @click="inspect(item.id,$event)"><span class="node-index"><AppIcon name="book" :size="17"/></span><span class="grow"><strong>{{ item.name }}</strong><small>{{ item.topic }}</small></span><StatusTag :status="item.status"/></button><div v-if="!rows.length" class="empty-state"><h3>暂无匹配知识</h3><button class="text-button" @click="query='';scope='';tab='ALL';missing=false">清除筛选</button></div></section>
 <aside v-if="selected" class="knowledge-inspector"><button class="mobile-inspector-close text-button" @click="backToList">返回目录<AppIcon name="x" :size="14"/></button><div class="inspector-heading"><span class="inspector-kicker">{{ selected.scope }}</span><button class="text-button" @click="open(selected)">编辑<AppIcon name="arrow" :size="14"/></button></div><h2>{{ selected.name }}</h2><p class="definition">{{ selected.summary }}</p><div class="inspector-section"><h3>关联 <span>{{ linkedRelations.length }}</span></h3><RouterLink v-for="edge in linkedRelations" :key="edge.id" to="/relations" class="linked-node"><span>{{ admin.knowledgeName(edge.from===selected.id?edge.to:edge.from) }}</span><small>{{ edge.type }}</small></RouterLink><span v-if="!linkedRelations.length" class="muted small">暂无关联</span></div><div class="inspector-section"><h3>来源</h3><a v-if="selectedSource?.url" :href="selectedSource.url" target="_blank" rel="noopener noreferrer" class="source-reference">{{ selectedSource.title }}<AppIcon name="external" :size="13"/></a><span v-else class="muted small">{{ selectedSource?.title??'未关联来源' }}</span></div><dl class="property-list"><div><dt>适用范围</dt><dd>{{ selected.applicability||'—' }}</dd></div></dl><details class="evidence-details"><summary>完整内容</summary><p class="knowledge-content">{{ selected.content }}</p><code class="break-token">{{ selected.semanticKey }}</code></details></aside>
 </div>
 <el-drawer v-model="drawer" :title="editing?'编辑知识点':'新建知识点'" size="min(580px, 100vw)" destroy-on-close><el-form ref="formRef" :model="form" :rules="rules" label-position="top"><el-form-item label="名称" prop="name"><el-input v-model="form.name" maxlength="100"/></el-form-item><el-form-item label="语义标识" prop="semanticKey"><el-input v-model="form.semanticKey" placeholder="java:java.util.HashMap"/></el-form-item><el-form-item label="定义" prop="summary"><el-input v-model="form.summary" type="textarea" :rows="3"/></el-form-item><el-form-item label="状态"><el-select v-model="form.status"><el-option label="已入库" value="PUBLISHED"/><el-option label="未入库" value="DRAFT"/><el-option label="已停用" value="DISABLED"/></el-select></el-form-item><el-form-item label="来源"><el-select v-model="form.sourceId" clearable placeholder="选择来源"><el-option v-for="source in admin.data.sources" :key="source.id" :label="source.title" :value="source.id"/></el-select></el-form-item><details class="optional-fields"><summary>更多属性</summary><div class="form-grid"><el-form-item label="范围"><el-select v-model="form.scope"><el-option v-for="scope in ['Java','公共基础','MySQL','Redis']" :key="scope" :value="scope" :label="scope"/></el-select></el-form-item><el-form-item label="主题"><el-input v-model="form.topic"/></el-form-item></div><el-form-item label="别名"><el-input v-model="form.aliases"/></el-form-item><el-form-item label="适用条件"><el-input v-model="form.applicability"/></el-form-item><el-form-item label="完整内容"><el-input v-model="form.content" type="textarea" :rows="5"/></el-form-item></details></el-form><template #footer><el-button @click="drawer=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存知识点</el-button></template></el-drawer>

</div></template>
