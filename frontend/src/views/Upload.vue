<script setup lang="ts">
import { reactive, shallowRef } from 'vue'
import { ElMessage, type UploadFile, type UploadInstance } from 'element-plus'
import { useRouter } from 'vue-router'
import { useAdminStore } from '../stores/admin'
import PageHeader from '../components/PageHeader.vue'
import AppIcon from '../components/AppIcon.vue'
const admin=useAdminStore(),router=useRouter(),busy=shallowRef(false)
const ACCEPT=['.pdf','.docx','.pptx','.xlsx','.txt','.md','.markdown','.csv','.tsv','.json','.html','.htm','.xml','.rtf','.yaml','.yml','.log']
const accept=ACCEPT.join(',')
const FORMAT_HINT='PDF、Word、PPT、Excel、纯文本、Markdown、CSV、JSON、HTML、XML、RTF'
const file=shallowRef<UploadFile>(),uploadRef=shallowRef<UploadInstance>()
const form=reactive({name:'',scope:'Java 后端校招',description:''})
function remove(){file.value=undefined;form.name='';uploadRef.value?.clearFiles()}
function chooseFile(value:UploadFile){
 const suffix='.'+(value.name.split('.').pop()??'').toLowerCase()
 if(!ACCEPT.includes(suffix)){remove();ElMessage.warning(`不支持的格式，请选择 ${FORMAT_HINT}`);return}
 if((value.size??0)>20*1024*1024){remove();ElMessage.warning('文件不能超过 20 MB');return}
 file.value=value;form.name=value.name.replace(/\.[^.]+$/,'')
}
async function submit(){
 if(busy.value||!file.value?.raw)return
 busy.value=true
 try {const document=await admin.upload(file.value.raw,form.name,form.scope,form.description);await router.push(`/documents?task=${document.id}`)}
 catch(cause){ElMessage.error(cause instanceof Error?cause.message:'上传失败')}finally{busy.value=false}
}
</script>
<template><div class="upload-focus">
 <RouterLink to="/documents" class="back-link"><AppIcon name="left" :size="15"/>文档</RouterLink>
 <PageHeader title="添加文档"/>
 <section class="upload-composer" :class="{'has-file':!!file}">
  <el-upload v-if="!file" ref="uploadRef" drag :auto-upload="false" :show-file-list="false" :limit="1" :accept="accept" :on-change="chooseFile" aria-label="选择文档">
   <svg class="upload-art" viewBox="0 0 240 160" fill="none" aria-hidden="true"><path class="art-route" d="M30 104H88V55H153V104H209"/><path class="art-document" d="M98 32h29l19 19v63H98z"/><path class="art-fold" d="M127 32v19h19"/><path class="art-text" d="M109 67h25m-25 12h25m-25 12h16"/><circle cx="30" cy="104" r="5"/><circle cx="209" cy="104" r="5"/></svg>
   <h2>将文档拖到这里</h2><span class="upload-action">选择文件<AppIcon name="plus" :size="15"/></span><p>{{ FORMAT_HINT }}</p><p class="upload-limit">单个文件最大 20 MB</p>
  </el-upload>
  <template v-else><div class="chosen-document"><AppIcon name="file" :size="26"/><div class="grow"><strong>{{ file.name }}</strong><small>{{ ((file.size??0)/1024).toFixed(0) }} KB</small></div><button class="icon-button" aria-label="移除文件" @click="remove"><AppIcon name="x" :size="17"/></button></div><el-form label-position="top" class="upload-form"><el-form-item label="文档名称" required><el-input v-model="form.name" maxlength="200"/></el-form-item><details class="optional-fields"><summary>更多选项</summary><el-form-item label="知识范围"><el-select v-model="form.scope"><el-option label="Java 后端校招" value="Java 后端校招"/><el-option label="计算机公共基础" value="计算机公共基础"/></el-select></el-form-item><el-form-item label="备注"><el-input v-model="form.description" type="textarea" :rows="2"/></el-form-item></details></el-form><div class="upload-final"><span>保存原文件、提取正文，并按配置调用模型抽取候选知识</span><el-button type="primary" :loading="busy" @click="submit">上传并解析<AppIcon name="right" :size="15"/></el-button></div></template>
 </section>
</div></template>
