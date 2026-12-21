<script setup lang="ts">
import { reactive, shallowRef } from 'vue'
import { ElMessage, type UploadFile, type UploadInstance } from 'element-plus'
import { useRouter } from 'vue-router'
import { useAdminStore } from '../stores/admin'
import AppIcon from '../components/AppIcon.vue'
import CoverPicker from '../components/CoverPicker.vue'

const admin=useAdminStore(),router=useRouter(),busy=shallowRef(false)
const ACCEPT=['.pdf','.docx','.pptx','.xlsx','.txt','.md','.markdown','.csv','.tsv','.json','.html','.htm','.xml','.rtf','.yaml','.yml','.log']
const accept=ACCEPT.join(',')
const file=shallowRef<UploadFile>(),uploadRef=shallowRef<UploadInstance>()
const cover=shallowRef<File>()
const form=reactive({name:'',scope:'',description:''})
const scopeOptions=['MySQL','Redis','Java','公共基础','操作系统','计算机网络','Java 后端校招']

function remove(){
 file.value=undefined
 form.name=''
 uploadRef.value?.clearFiles()
}
function chooseFile(value:UploadFile){
 const suffix='.'+(value.name.split('.').pop()??'').toLowerCase()
 if(!ACCEPT.includes(suffix)){
  remove()
  ElMessage.warning('暂不支持该文件格式')
  return
 }
 if((value.size??0)>20*1024*1024){
  remove()
  ElMessage.warning('文件不能超过 20 MB')
  return
 }
 file.value=value
 if(!form.name.trim())form.name=value.name.replace(/\.[^.]+$/,'')
}
async function submit(){
 if(busy.value||!file.value?.raw)return
 if(!form.name.trim()){ElMessage.warning('请输入文档名称');return}
 if(!form.scope.trim()){ElMessage.warning('请选择知识范围');return}
 busy.value=true
 try{
  const document=await admin.upload(file.value.raw,form.name,form.scope,form.description,cover.value)
  await router.push(`/documents?task=${document.id}`)
 }catch(cause){
  ElMessage.error(cause instanceof Error?cause.message:'上传失败')
 }finally{
  busy.value=false
 }
}
</script>

<template>
 <div class="upload-page">
  <RouterLink to="/documents" class="upload-back"><AppIcon name="left" :size="15"/>文档</RouterLink>
  <section class="upload-card">
   <div class="upload-file-field">
    <label class="upload-field-label">文档文件</label>
    <el-upload
     v-if="!file"
     ref="uploadRef"
     class="document-drop"
     drag
     :auto-upload="false"
     :show-file-list="false"
     :limit="1"
     :accept="accept"
     :on-change="chooseFile"
     aria-label="选择文档"
    >
     <div class="drop-content">
      <span class="drop-icon"><AppIcon name="file" :size="22"/></span>
      <span class="drop-copy">
       <strong>选择文档或拖拽至此</strong>
       <small>PDF、Word、PPT、Excel、Markdown 等 · 最大 20 MB</small>
      </span>
      <AppIcon name="plus" :size="17" class="drop-plus"/>
     </div>
    </el-upload>
    <div v-else class="selected-file">
     <span class="selected-file-icon"><AppIcon name="file" :size="21"/></span>
     <span class="selected-file-info">
      <strong>{{file.name}}</strong>
      <small>{{((file.size??0)/1024).toFixed(0)}} KB</small>
     </span>
     <button type="button" class="remove-file" aria-label="移除文档" @click="remove"><AppIcon name="x" :size="17"/></button>
    </div>
   </div>

   <el-form label-position="top" class="upload-form">
    <el-form-item label="文档名称" required>
     <el-input v-model="form.name" maxlength="200" placeholder="输入文档名称"/>
    </el-form-item>
    <el-form-item label="知识范围" required>
     <el-select v-model="form.scope" filterable allow-create default-first-option placeholder="选择或输入分类">
      <el-option v-for="scope in scopeOptions" :key="scope" :label="scope" :value="scope"/>
     </el-select>
    </el-form-item>
    <el-form-item label="文档封面">
     <CoverPicker v-model="cover" :disabled="busy" variant="upload"/>
    </el-form-item>
   </el-form>

   <footer class="upload-card-footer">
    <el-button type="primary" :loading="busy" :disabled="!file?.raw" @click="submit">上传并解析</el-button>
   </footer>
  </section>
 </div>
</template>

<style scoped>
.upload-page{width:min(620px,100%);margin:0 auto;padding:10px 20px 40px}
.upload-back{display:inline-flex;align-items:center;gap:7px;margin:0 0 10px;color:var(--muted);font-size:13px;text-decoration:none}
.upload-back:hover{color:var(--accent)}
.upload-card{padding:24px 26px 22px;border:1px solid var(--border);border-radius:13px;background:var(--surface)}
.upload-file-field{margin-bottom:21px}
.upload-field-label{display:block;margin-bottom:8px;color:var(--text);font-size:13px;font-weight:500}
.document-drop{display:block;width:100%}
.document-drop :deep(.el-upload){display:block;width:100%}
.document-drop :deep(.el-upload-dragger){display:block;box-sizing:border-box;width:100%;height:auto;min-height:76px;padding:12px 14px;border:1px dashed var(--border);border-radius:8px;background:var(--raised);text-align:left;transition:border-color .15s,background .15s}
.document-drop :deep(.el-upload-dragger:hover){border-color:var(--accent);background:var(--surface)}
.drop-content{display:flex;align-items:center;gap:12px;min-height:50px}
.drop-icon,.selected-file-icon{display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:8px;background:var(--surface);color:var(--accent)}
.drop-copy{display:grid;gap:4px;min-width:0;flex:1}
.drop-copy strong{color:var(--text);font-size:13px;font-weight:500}
.drop-copy small{color:var(--muted);font-size:11px;line-height:1.4}
.drop-plus{flex:none;color:var(--muted)}
.selected-file{display:flex;align-items:center;gap:12px;min-height:66px;padding:9px 12px;border:1px solid var(--border);border-radius:8px;background:var(--raised)}
.selected-file-info{display:grid;gap:4px;min-width:0;flex:1}
.selected-file-info strong{overflow:hidden;color:var(--text);font-size:13px;font-weight:500;text-overflow:ellipsis;white-space:nowrap}
.selected-file-info small{color:var(--muted);font-size:11px}
.remove-file{display:grid;place-items:center;width:32px;height:32px;border:0;border-radius:7px;background:transparent;color:var(--muted);cursor:pointer}
.remove-file:hover{background:var(--surface);color:var(--text)}
.upload-form :deep(.el-form-item){margin-bottom:18px}
.upload-form :deep(.el-form-item__label){height:auto;margin-bottom:7px;padding:0;color:var(--text);font-size:13px;line-height:1.4;font-weight:500}
.upload-form :deep(.el-input__wrapper),.upload-form :deep(.el-select__wrapper){min-height:40px;border-radius:8px;box-shadow:inset 0 0 0 1px var(--border);background:var(--surface)}
.upload-form :deep(.el-input__wrapper.is-focus),.upload-form :deep(.el-select__wrapper.is-focused){box-shadow:inset 0 0 0 1px var(--accent),0 0 0 3px color-mix(in srgb,var(--accent) 12%,transparent)}
.upload-form :deep(.el-select){width:100%}
.upload-form :deep(.cover-picker-upload){width:100%;max-width:320px;gap:6px}
.upload-form :deep(.cover-picker-upload .cover-picker-preview){width:100%;max-width:320px;aspect-ratio:16/9;border-radius:8px}
.upload-form :deep(.cover-picker-upload-hint){font-size:11px}
.upload-card-footer{padding-top:4px}
.upload-card-footer :deep(.el-button){width:100%;height:42px;margin:0;border-radius:8px;font-size:13px;font-weight:500}
@media(max-width:600px){
 .upload-page{padding:14px 12px 36px}
 .upload-card{padding:19px 16px 17px;border-radius:11px}
 .upload-form :deep(.el-form-item){margin-bottom:16px}
}
</style>
