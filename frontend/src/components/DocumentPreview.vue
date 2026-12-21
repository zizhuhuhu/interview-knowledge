<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue'
import { request, requestFile, type Page } from '../api/client'
import type { DocumentTask } from '../stores/admin'
import KnowledgeProse from './KnowledgeProse.vue'
import AppIcon from './AppIcon.vue'
import { documentReadingText } from '../utils/documentPreview'

const props = defineProps<{ document:DocumentTask }>()
interface Segment { index:number; locator:string; text:string }
const body=shallowRef(''), fileUrl=shallowRef(''), error=shallowRef(''), loading=shallowRef(false)
const page=shallowRef(1), total=shallowRef(0), retry=shallowRef(0)
const parsed=shallowRef(false)
const suffix=computed(()=>props.document.name.split('.').pop()?.toLowerCase()??'')
const textFormats=new Set(['md','markdown','txt','csv','tsv','json','yaml','yml','xml','html','htm','log'])
watch(()=>props.document.id,()=>{page.value=1},{flush:'sync'})
watch(()=>[props.document.id,page.value,retry.value],async(_,__,onCleanup)=>{
 const controller=new AbortController()
 let active=true, url=''
 onCleanup(()=>{active=false;controller.abort();if(url)URL.revokeObjectURL(url)})
 body.value='';fileUrl.value='';error.value='';loading.value=true;parsed.value=false;total.value=0
 try {
  if(suffix.value==='pdf'||textFormats.has(suffix.value)){
   const file=await requestFile(`/admin/documents/${props.document.id}/file`,{signal:controller.signal})
   if(!active)return
   if(suffix.value==='pdf'){
    url=URL.createObjectURL(new Blob([file],{type:'application/pdf'}));fileUrl.value=url;return
   }
   const text=await file.text()
   if(!active)return
   if(text.length<=500_000){body.value=['md','markdown'].includes(suffix.value)?documentReadingText(text):text;return}
  }
  const result=await request<Page<Segment>>(`/admin/documents/${props.document.id}/segments?page=${page.value}&pageSize=30`,{signal:controller.signal})
  if(active){body.value=result.items.map(s=>s.text).join('\n\n');total.value=result.total;parsed.value=true}
 }catch(cause){if(active)error.value=cause instanceof Error?cause.message:'文档加载失败'}
 finally{if(active)loading.value=false}
},{immediate:true})
</script>

<template>
 <section class="document-preview" :aria-busy="loading" aria-label="文档预览">
  <div class="preview-actions"><span>{{ document.size }}<template v-if="parsed"> · 正文预览</template></span><RouterLink :to="`/overview?document=${document.id}`" class="text-button">查看图谱<AppIcon name="network" :size="14"/></RouterLink></div>
  <p v-if="loading" class="preview-state" role="status">正在加载文档…</p>
  <div v-else-if="error" class="preview-state" role="alert"><p>{{ error }}</p><button class="text-button" @click="retry++">重新加载</button></div>
  <iframe v-else-if="fileUrl" :src="fileUrl" :title="`${document.name} PDF 预览`" class="preview-pdf"/>
  <div v-else-if="body" :key="`${document.id}-${page}`" class="preview-scroll" tabindex="0" aria-label="文档正文"><article><KnowledgeProse :content="body" :format="!parsed&&['md','markdown'].includes(suffix)?'markdown':'text'"/></article></div>
  <div v-else class="preview-state"><p>暂未提取到可预览的正文</p><RouterLink :to="`/documents?task=${document.id}`" class="text-button">查看文档</RouterLink></div>
  <div v-if="parsed&&total>30" class="preview-pagination"><el-pagination v-model:current-page="page" :page-size="30" :total="total" layout="prev, pager, next"/></div>
 </section>
</template>

<style scoped>
.document-preview { height:100%; display:flex; flex-direction:column; min-width:0; }
.preview-actions { display:flex; align-items:center; gap:var(--s5); padding:var(--s4) var(--s6); border-bottom:1px solid var(--rule); font-size:var(--fs-xs); flex:none; }
.preview-actions>span { flex:1; color:var(--muted); }
.preview-scroll { flex:1; min-height:0; overflow:auto; overscroll-behavior:contain; padding:var(--s8); }
.preview-scroll article { max-width:800px; margin:auto; }
.preview-pdf { flex:1; width:100%; border:0; min-height:0; }
.preview-state { padding:var(--s8); color:var(--muted); font-size:var(--fs-sm); }
.preview-state .text-button { margin-top:var(--s3); }
.preview-pagination { display:flex; justify-content:center; border-top:1px solid var(--rule); padding:var(--s3); }
</style>
