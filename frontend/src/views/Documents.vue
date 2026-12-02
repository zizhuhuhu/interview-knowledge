<script setup lang="ts">
import { useInspectorNavigation } from '../composables/useInspectorNavigation'
import { computed, onMounted, onUnmounted, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAdminStore } from '../stores/admin'
import PageHeader from '../components/PageHeader.vue'
import AppIcon from '../components/AppIcon.vue'
import StatusTag from '../components/StatusTag.vue'
import DocumentInspector from '../components/DocumentInspector.vue'
const admin=useAdminStore(),route=useRoute(),router=useRouter()
const query=shallowRef(''),status=shallowRef('ALL'),selectedId=shallowRef('')
const rows=computed(()=>admin.data.documents.filter(doc=>(status.value==='ALL'||doc.status===status.value)&&doc.name.toLowerCase().includes(query.value.toLowerCase())))
const selected=computed(()=>rows.value.find(doc=>doc.id===selectedId.value)??rows.value[0])
watch(()=>route.query,value=>{if(value.upload==='1'){router.replace('/documents/upload');return}selectedId.value=String(value.task??'')},{immediate:true})
const { inspect, backToList }=useInspectorNavigation(selectedId,'.document-space')
let timer:ReturnType<typeof setInterval>|undefined
onMounted(()=>{timer=setInterval(()=>{if(admin.data.documents.some(d=>['QUEUED','RUNNING'].includes(d.status)))admin.refreshDocuments().catch(()=>{})},2000)})
onUnmounted(()=>clearInterval(timer))
</script>
<template><div>
 <PageHeader title="文档"><RouterLink to="/documents/upload" class="button primary"><AppIcon name="plus" :size="16"/>添加文档</RouterLink></PageHeader>
 <div class="workspace-toolbar"><el-input v-model="query" clearable placeholder="搜索文档" aria-label="搜索文档" class="search-field"><template #prefix><AppIcon name="search" :size="16"/></template></el-input><el-select v-model="status" aria-label="文档状态" class="scope-field"><el-option label="全部状态" value="ALL"/><el-option label="待解析" value="UPLOADED"/><el-option label="排队中" value="QUEUED"/><el-option label="处理中" value="RUNNING"/><el-option label="正文就绪" value="TEXT_READY"/><el-option label="失败" value="FAILED"/></el-select><span class="result-count">{{ rows.length }} 份</span></div>
 <div class="split-workspace document-space" :class="{'inspect-open':!!selectedId}"><section class="document-library" aria-label="文档列表"><button v-for="doc in rows" :key="doc.id" class="library-document" :class="{selected:selected?.id===doc.id}" :aria-pressed="selected?.id===doc.id" @click="inspect(doc.id,$event)"><span class="document-glyph"><AppIcon name="file" :size="23"/><small>{{ doc.name.endsWith('.pdf')?'PDF':'DOCX' }}</small></span><span class="grow"><strong>{{ doc.name }}</strong><span class="row-metadata">{{ doc.size }}<span>·</span>{{ doc.createdAt.split(' ')[0] }}<span v-if="doc.extractionStatus==='READY'"> · 候选就绪</span></span></span><StatusTag :status="doc.status"/><AppIcon name="chevron" :size="15"/></button><div v-if="!rows.length" class="empty-state"><AppIcon name="file" :size="26"/><h3>暂无匹配文档</h3><button class="text-button" @click="query='';status='ALL'">清除筛选</button></div></section><div class="inspector-wrap" v-if="selected"><button class="mobile-inspector-close text-button" @click="backToList">返回列表<AppIcon name="x" :size="14"/></button><DocumentInspector :key="selected.id" :document="selected"/></div></div>
</div></template>
