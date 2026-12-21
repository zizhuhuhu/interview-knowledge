<script setup lang="ts">
import { onMounted, onUnmounted, shallowRef } from 'vue'
import { ElMessage } from 'element-plus'
import { request } from '../api/client'
import type { LearningJobView } from '../api/learning'
import { documentLearningProgress } from '../utils/documentLearningProgress'

const props=defineProps<{documentId:string}>()
const pending=shallowRef(false), label=shallowRef(''), jobIds=shallowRef<string[]>([])
const storageKey=()=>`zhixu.document-learning.${props.documentId}`
let timer:ReturnType<typeof setTimeout>|undefined
let disposed=false
async function poll(){
 try{
  const {done,failed,total,complete}=await documentLearningProgress(jobIds.value,page=>
   request<{items:LearningJobView[];total:number}>(`/admin/documents/${props.documentId}/learning-jobs?page=${page}&pageSize=100`))
  if(disposed)return
  label.value=failed?`更新中 ${done}/${total} · ${failed} 项失败`:`更新中 ${done}/${total}`
  if(complete){
   pending.value=false;localStorage.removeItem(storageKey());label.value=failed?`${failed} 项失败，点击重试`:'更新完成'
   if(failed)ElMessage.warning(`文档更新完成，${failed} 项失败；可点击重试，已成功内容会跳过`)
   else ElMessage.success('整份文档的学习内容已更新')
   return
  }
 }catch{if(!disposed)label.value='连接中断，正在重试…'}
 if(!disposed)timer=setTimeout(poll,5000)
}
async function start(){
 if(pending.value)return
 pending.value=true;label.value='提交中…'
 try{
  const result=await request<{jobIds:string[];skipped:number}>(`/admin/documents/${props.documentId}/learning-jobs`,{
   method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({allNodes:true}),
  })
  if(disposed)return
  jobIds.value=[...new Set(result.jobIds)]
  if(!result.jobIds.length){pending.value=false;label.value='已是最新';ElMessage.success('整份文档的学习内容已是最新');return}
  localStorage.setItem(storageKey(),JSON.stringify(result.jobIds))
  void poll()
 }catch(error){pending.value=false;label.value='';ElMessage.error(error instanceof Error?error.message:'提交失败')}
}
onMounted(()=>{
 try{const ids=JSON.parse(localStorage.getItem(storageKey())??'[]');if(Array.isArray(ids)&&ids.length){jobIds.value=ids;pending.value=true;void poll()}}catch{localStorage.removeItem(storageKey())}
})
onUnmounted(()=>{disposed=true;clearTimeout(timer)})
</script>
<template><button class="text-button" :disabled="pending" title="按最新策略更新整份文档的学习内容，保留原文与已有知识节点；已是最新的内容自动跳过" @click="start">{{ label||'更新整篇知识' }}</button></template>
