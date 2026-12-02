<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue'
import { useAdminStore, type DocumentTask } from '../stores/admin'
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
</script>
<template><aside class="document-inspector" aria-label="文档检查器">
 <div class="inspector-heading"><span class="file-extension">{{ document.name.split('.').pop()?.toUpperCase() }}</span><StatusTag :status="document.status"/></div><h2>{{ document.name }}</h2>
 <div class="segmented" aria-label="详情分类"><button :class="{selected:section==='result'}" :aria-pressed="section==='result'" @click="section='result'">解析结果</button><button :class="{selected:section==='info'}" :aria-pressed="section==='info'" @click="section='info'">文件信息</button></div>
 <template v-if="section==='result'">
  <template v-if="['SUCCEEDED','TEXT_READY'].includes(document.status)"><div class="result-numbers"><div><strong>{{ nodes.length }}</strong><span>知识</span></div><div><strong>{{ edges.length }}</strong><span>关系</span></div><div><strong>{{ document.segments }}</strong><span>片段</span></div></div><p v-if="document.status==='TEXT_READY'" class="muted small">正文已就绪，模型知识抽取待接入。</p><div v-if="nodes.length" class="section-header"><h3>提取知识</h3><RouterLink :to="`/knowledge?document=${document.id}`" class="text-button">全部<AppIcon name="right" :size="13"/></RouterLink></div><RouterLink v-for="node in nodes" :key="node.id" :to="`/knowledge?edit=${node.id}`" class="extracted-node"><i/><span>{{ node.name }}</span><AppIcon name="chevron" :size="14"/></RouterLink><div v-if="edges.length" class="inspector-section"><h3>知识关系</h3><div v-for="edge in edges" :key="edge.id" class="relation-mini"><span>{{ admin.knowledgeName(edge.from) }}</span><small>{{ edge.type }}</small><AppIcon name="right" :size="13"/><span>{{ admin.knowledgeName(edge.to) }}</span></div></div><details class="evidence-details"><summary>原文片段</summary><p v-if="segmentError" role="alert">{{ segmentError }}</p><blockquote v-for="segment in segments" :key="segment.index"><small>{{ segment.locator }}</small><p>{{ segment.text }}</p></blockquote><p v-if="document.segments>100" class="muted">当前预览前 100 段，完整内容可下载原文件。</p></details></template>
  <div v-else-if="document.status==='FAILED'" class="task-empty"><AppIcon name="alert" :size="28"/><h3>处理失败</h3><p>{{ document.error||'请检查文件后重新解析' }}</p></div>
  <div v-else class="task-empty"><AppIcon name="clock" :size="28"/><h3>{{ document.stage.replace('示例：','') }}</h3><div class="task-progress"><span :style="{width:document.progress+'%'}"/></div></div>
 </template>
 <dl v-else class="property-list"><div><dt>格式</dt><dd>{{ document.name.split('.').pop()?.toUpperCase() }}</dd></div><div><dt>大小</dt><dd>{{ document.size }}</dd></div><div><dt>添加时间</dt><dd>{{ document.createdAt }}</dd></div><div><dt>范围</dt><dd>{{ document.type }}</dd></div></dl>
 <div class="inspector-bottom"><el-button :loading="busy" :disabled="['RUNNING','QUEUED'].includes(document.status)" @click="reparse">重新解析</el-button><button class="text-button" :disabled="downloading" @click="downloadOriginal">{{ downloading?'下载中…':'下载原文件' }}<AppIcon name="download" :size="14"/></button></div>
</aside></template>
