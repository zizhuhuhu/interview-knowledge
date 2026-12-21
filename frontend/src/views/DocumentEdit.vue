<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { request, requestFile } from '../api/client'
import { useAdminStore } from '../stores/admin'
import AppIcon from '../components/AppIcon.vue'
import CoverPicker from '../components/CoverPicker.vue'
import DocumentProcessingStatus from '../components/DocumentProcessingStatus.vue'
import { useDocumentProcessing } from '../composables/useDocumentProcessing'

const route=useRoute(),router=useRouter(),admin=useAdminStore()
const id=computed(()=>String(route.params.id??''))
const document=computed(()=>admin.data.documents.find(item=>item.id===id.value))
const form=reactive({name:'',scope:'',description:''})
const processingActions=useDocumentProcessing(()=>admin.data.documents,admin.parseDocument)
const coverFile=shallowRef<File>(),coverUrl=shallowRef('')
const busy=shallowRef(false),reparseBusy=shallowRef(false),loading=shallowRef(true)
const processingState=computed(()=>document.value?processingActions.state(document.value):undefined)
const processing=computed(()=>document.value?processingActions.state(document.value).busy:false)
let initializedId='',coverGeneration=0

function clearCover(){if(coverUrl.value)URL.revokeObjectURL(coverUrl.value);coverUrl.value=''}
async function loadCover(){
 const current=++coverGeneration
 clearCover()
 const item=document.value
 if(!item?.hasCover)return
 try{
  const blob=await requestFile('/admin/documents/'+encodeURIComponent(item.id)+'/cover')
  if(current===coverGeneration)coverUrl.value=URL.createObjectURL(blob)
 }catch{/* Keep the empty preview if the cover cannot be loaded. */}
}
watch(document,item=>{
 if(!item||item.id===initializedId)return
 initializedId=item.id
 form.name=item.name
 form.scope=item.scope??''
 form.description=item.description??''
 coverFile.value=undefined
 void loadCover()
},{immediate:true})
onMounted(async()=>{
 try{
  if(!admin.loaded)await admin.refresh()
  else if(!document.value)await admin.refreshDocuments()
 }catch(cause){ElMessage.error(cause instanceof Error?cause.message:'文档读取失败')}
 finally{loading.value=false}
 if(!document.value)ElMessage.error('文档不存在或已删除')
})
onBeforeUnmount(()=>{coverGeneration++;clearCover()})

async function save(){
 if(busy.value||!document.value)return
 if(!form.name.trim()){ElMessage.warning('请填写文档名称');return}
 if(!form.scope.trim()){ElMessage.warning('请填写知识范围');return}
 busy.value=true
 try{
  await request('/admin/documents/'+encodeURIComponent(id.value),{
   method:'PUT',
   body:JSON.stringify({name:form.name.trim(),scope:form.scope.trim(),description:form.description.trim()})
  })
  if(coverFile.value){
   const body=new FormData();body.append('cover',coverFile.value)
   await request('/admin/documents/'+encodeURIComponent(id.value)+'/cover',{method:'PUT',body})
  }
  await admin.refreshDocuments()
  ElMessage.success('文档修改已保存')
  await router.push('/documents')
 }catch(cause){ElMessage.error(cause instanceof Error?cause.message:'保存失败')}
 finally{busy.value=false}
}
async function reparse(){
 if(reparseBusy.value||processing.value)return
 try{
  await ElMessageBox.confirm('将重新提取文档正文并更新解析结果，是否继续？','重新解析',{type:'warning',confirmButtonText:'重新解析',cancelButtonText:'取消'})
  reparseBusy.value=true
  await processingActions.parse(document.value!)
 }catch(cause){
  if(cause==='cancel'||cause==='close')return
  ElMessage.error(cause instanceof Error?cause.message:'重新解析失败')
 }finally{reparseBusy.value=false}
}
</script>

<template>
 <div class="document-edit-page">
  <div v-if="loading" class="empty-state"><p>正在读取文档…</p></div>
  <template v-else-if="document">
   <header class="edit-heading">
    <div class="edit-heading-main">
     <button type="button" class="edit-back" aria-label="返回文档管理" title="返回文档管理" @click="router.push('/documents')"><AppIcon name="left" :size="21"/></button>
     <h1>编辑文档</h1>
    </div>
    <DocumentProcessingStatus v-if="processingState" :state="processingState"/>
   </header>
   <section class="edit-card">
    <el-form label-position="top" class="edit-form">
     <el-form-item label="文档名称" required><el-input v-model="form.name" maxlength="200" placeholder="输入文档名称"/></el-form-item>
     <el-form-item label="知识范围" required><el-input v-model="form.scope" maxlength="100" placeholder="例如：Java、Redis、MySQL"/></el-form-item>
     <el-form-item label="备注"><el-input v-model="form.description" type="textarea" :rows="3" maxlength="2000" show-word-limit placeholder="补充文档说明（选填）"/></el-form-item>
     <el-form-item label="文档封面">
      <CoverPicker v-model="coverFile" :existing-url="coverUrl" :disabled="busy" minimal/>
      <p class="muted small cover-hint">建议使用 16:9 横版图片；支持 JPG、PNG、WebP，最大 5 MB。</p>
     </el-form-item>
    </el-form>
    <div class="edit-footer">
     <el-button @click="router.push('/documents')">取消</el-button>
     <el-button :disabled="processing" :loading="reparseBusy" @click="reparse">重新解析</el-button>
     <el-button type="primary" :loading="busy" @click="save">保存修改</el-button>
    </div>
   </section>
  </template>
  <div v-else class="empty-state"><h3>没有找到这份文档</h3><el-button @click="router.push('/documents')">返回列表</el-button></div>
 </div>
</template>

<style scoped>
.document-edit-page{max-width:860px;margin:0 auto;padding:var(--s5) var(--s4) var(--s10)}
.edit-heading{display:flex;align-items:center;justify-content:space-between;gap:20px;margin:0 0 20px}
.edit-heading-main{display:flex;align-items:center;gap:10px;min-width:0}
.edit-heading h1{margin:0;font-size:26px;font-weight:600}
.edit-back{display:grid;place-items:center;flex:0 0 34px;width:34px;height:34px;margin-left:-6px;padding:0;border:0;border-radius:8px;background:transparent;color:var(--muted);cursor:pointer}
.edit-back:hover{background:var(--raised);color:var(--text)}
.edit-card{padding:28px 32px;border:1px solid var(--border);border-radius:12px;background:var(--surface)}
.edit-form{max-width:680px}
.edit-form :deep(.el-input),.edit-form :deep(.el-textarea){width:100%}
.cover-hint{flex:0 0 100%;margin:8px 0 0;text-align:left;line-height:1.5}
.edit-footer{display:flex;justify-content:flex-end;gap:10px;padding-top:22px;margin-top:8px;border-top:1px solid var(--rule)}
@media(max-width:640px){.edit-card{padding:20px 16px}.edit-heading{align-items:flex-start;flex-direction:column}.edit-footer{flex-wrap:wrap}.edit-footer .el-button{flex:1}}
</style>
