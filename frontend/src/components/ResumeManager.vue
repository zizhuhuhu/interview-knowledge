<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import AppIcon from './AppIcon.vue'

type RequestFn = <T>(path:string,options?:RequestInit)=>Promise<T>
type Row = {id:string;name:string;byteSize:number;status:string;createdAt:string;ownerName?:string;ownerEmail?:string;ownerId?:string}
const props=defineProps<{admin?:boolean;request:RequestFn;requestFile:(path:string)=>Promise<Blob>}>()
const base=props.admin?'/admin/user-documents':'/user/documents'
const rows=shallowRef<Row[]>([]),total=ref(0),page=ref(1),query=ref(''),loading=ref(false),error=ref(''),busy=ref('')
const fileType=ref('ALL'),status=ref('ALL'),uploadDateRange=ref<string[]>([]),filtersOpen=ref(false)
const appliedFileType=ref('ALL'),appliedStatus=ref('ALL'),appliedDateRange=ref<string[]>([])
const fileTypes=[{value:'PDF',label:'PDF'},{value:'DOCX',label:'DOCX'}]
const statuses=[{value:'UPLOADED',label:'已上传'},{value:'DELETE_PENDING',label:'待删除'}]
function toggleFileType(value:string){fileType.value=fileType.value===value?'ALL':value}
function toggleStatus(value:string){status.value=status.value===value?'ALL':value}
const filterActive=computed(()=>appliedFileType.value!=='ALL'||appliedStatus.value!=='ALL'||appliedDateRange.value.length===2)
function localDateStartUtc(value:string,offset=0){
 const [year,month,day]=value.split('-').map(Number)
 return new Date(year,month-1,day+offset).toISOString()
}
function syncDraftFilters(){
 fileType.value=appliedFileType.value
 status.value=appliedStatus.value
 uploadDateRange.value=[...appliedDateRange.value]
}
function applyFilters(){
 appliedFileType.value=fileType.value
 appliedStatus.value=status.value
 appliedDateRange.value=[...uploadDateRange.value]
 filtersOpen.value=false
 if(page.value===1)void load();else page.value=1
}
function resetFilters(){
 fileType.value=status.value='ALL'
 uploadDateRange.value=[]
 appliedFileType.value=appliedStatus.value='ALL'
 appliedDateRange.value=[]
 filtersOpen.value=false
 if(page.value===1)void load();else page.value=1
}
const dragging=ref(false), uploadingFile=shallowRef<File|null>(null)
const input=ref<HTMLInputElement>(),previewOpen=ref(false),previewName=ref(''),previewUrl=ref(''),previewText=ref(''),previewLoading=ref(false),previewError=ref('')
let sequence=0,previewSequence=0,debounce:ReturnType<typeof setTimeout>|undefined
const date=(iso:string)=>new Date(iso).toLocaleString('zh-CN',{hour12:false})
const size=(n:number)=>n>=1048576?(n/1048576).toFixed(1)+' MB':(n/1024).toFixed(1)+' KB'
const extension=(name:string)=>name.split('.').pop()?.toUpperCase()||'FILE'
const message=(e:unknown)=>e instanceof Error?e.message:'操作失败'
async function load(){
 const current=++sequence;loading.value=true;error.value=''
 try{
  const params=new URLSearchParams({q:query.value.trim(),page:String(page.value)})
  if(props.admin){
   params.set('fileType',appliedFileType.value)
   params.set('status',appliedStatus.value)
   if(appliedDateRange.value.length===2){
    params.set('dateFrom',localDateStartUtc(appliedDateRange.value[0]))
    params.set('dateTo',localDateStartUtc(appliedDateRange.value[1],1))
   }
  }
  const data=await props.request<{items:Row[];total:number}>(base+'?'+params)
  if(current!==sequence)return
  rows.value=data.items;total.value=data.total
  if(props.admin&&page.value>Math.max(1,Math.ceil(total.value/20)))page.value=Math.max(1,Math.ceil(total.value/20))
 }catch(e){if(current===sequence)error.value=message(e)}finally{if(current===sequence)loading.value=false}
}
async function choose(event:Event){
 const target=event.target as HTMLInputElement
 const file=target.files?.[0];target.value=''
 if(file)await uploadResume(file)
}
function dropResume(event:DragEvent){dragging.value=false;const files=event.dataTransfer?.files;if(files?.length===1)void uploadResume(files[0]!);else if(files?.length)ElMessage.warning('请一次上传一份简历')}
async function uploadResume(file:File){
 if(busy.value)return
 if(!/\.(pdf|docx)$/i.test(file.name)||!file.size||file.size>20*1024*1024){ElMessage.error('请选择不超过 20 MB 的 PDF 或 DOCX 文件');return}
 busy.value='upload';uploadingFile.value=file
 try{
  const form=new FormData();form.append('file',file)
  await props.request<Row>(base,{method:'POST',body:form,signal:AbortSignal.timeout(60000)})
  ElMessage.success('简历已上传，已自动开始后台解析，可在「知识空间」查看')
  if(props.admin)await load()
 }catch(e){ElMessage.error(message(e))}finally{busy.value='';uploadingFile.value=null}
}
function clearPreview(){previewSequence++;if(previewUrl.value)URL.revokeObjectURL(previewUrl.value);previewUrl.value='';previewText.value='';previewError.value='';previewLoading.value=false}
async function preview(row:Row){
 clearPreview();const current=previewSequence;previewName.value=row.name;previewOpen.value=true;previewLoading.value=true
 try{
  if(/\.pdf$/i.test(row.name)){
   const blob=await props.requestFile(base+'/'+row.id+'/file')
   if(current===previewSequence)previewUrl.value=URL.createObjectURL(new Blob([blob],{type:'application/pdf'}))
  }else{
   const data=await props.request<{text:string}>(base+'/'+row.id+'/preview')
   if(current===previewSequence)previewText.value=data.text
  }
 }catch(e){if(current===previewSequence)previewError.value=message(e)}finally{if(current===previewSequence)previewLoading.value=false}
}
async function download(row:Row){
 if(busy.value)return;busy.value=row.id
 try{
  const url=URL.createObjectURL(await props.requestFile(base+'/'+row.id+'/file'))
  const link=document.createElement('a');link.href=url;link.download=row.name;document.body.append(link);link.click();link.remove()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
 }catch(e){ElMessage.error(message(e))}finally{busy.value=''}
}
async function remove(row:Row){
 if(busy.value)return
 try{await ElMessageBox.confirm('将删除原始简历文件及其记录，此操作无法撤销。','删除 '+row.name+'？',{type:'warning',confirmButtonText:'删除',cancelButtonText:'取消'})}catch{return}
 busy.value=row.id
 try{await props.request(base+'/'+row.id,{method:'DELETE'});ElMessage.success('已删除');await load()}catch(e){ElMessage.error(message(e));await load()}finally{busy.value=''}
}
watch(page,load)
watch(query,()=>{
 if(!props.admin)return
 page.value=1;clearTimeout(debounce);debounce=setTimeout(()=>void load(),220)
})
watch(previewOpen,open=>{if(!open)clearPreview()})
onMounted(()=>{if(props.admin)void load()})
onUnmounted(()=>{sequence++;clearTimeout(debounce);clearPreview()})
</script>
<template>
 <section v-if="admin" class="resume-admin-page">
  <div class="workspace-toolbar resume-admin-toolbar">
   <el-input v-model="query" clearable placeholder="搜索文件名或用户" aria-label="搜索文件名或用户" class="search-field resume-admin-search"><template #prefix><AppIcon name="search" :size="16"/></template></el-input>
   <el-popover v-model:visible="filtersOpen" trigger="click" placement="bottom-start" :width="380" :show-arrow="false" popper-class="resume-filter-popper" @show="syncDraftFilters">
    <template #reference><button class="filter-trigger" :class="{active:filterActive}" aria-label="筛选简历" title="筛选"><AppIcon name="filter" :size="16"/>筛选<AppIcon name="down" :size="14"/></button></template>
    <div class="resume-filter-panel" aria-label="简历筛选条件">
     <div class="resume-filter-group">
      <span class="resume-filter-label">文件类型</span>
      <div class="resume-filter-options"><button v-for="item in fileTypes" :key="item.value" :class="{selected:fileType===item.value}" :aria-pressed="fileType===item.value" @click="toggleFileType(item.value)">{{item.label}}</button></div>
     </div>
     <div class="resume-filter-group">
      <span class="resume-filter-label">文件状态</span>
      <div class="resume-filter-options"><button v-for="item in statuses" :key="item.value" :class="{selected:status===item.value}" :aria-pressed="status===item.value" @click="toggleStatus(item.value)">{{item.label}}</button></div>
     </div>
     <div class="resume-filter-group">
      <span class="resume-filter-label">上传日期</span>
      <el-date-picker v-model="uploadDateRange" type="daterange" value-format="YYYY-MM-DD" range-separator="至" start-placeholder="开始日期" end-placeholder="结束日期" size="small" :editable="false" clearable class="resume-date-range"/>
     </div>
     <div class="resume-filter-footer"><button class="resume-filter-clear" @click="resetFilters">清空</button><el-button type="primary" size="small" @click="applyFilters">查询</el-button></div>
    </div>
   </el-popover>
   <el-tooltip content="刷新" placement="top"><button class="icon-button resume-refresh" aria-label="刷新简历列表" :disabled="loading" @click="load()"><AppIcon name="refresh" :size="17"/></button></el-tooltip>
  </div>
  <p v-if="error" role="alert" class="inline-error">{{error}}</p>
  <div class="collection-table resume-admin-table">
   <el-table v-loading="loading" :data="rows" row-key="id" empty-text="暂无简历">
    <el-table-column label="文件名" min-width="250"><template #default="{row}"><button class="file-cell resume-admin-file" :aria-label="'预览 '+row.name" @click="preview(row)"><span class="file-stamp"><AppIcon name="file" :size="21"/><small>{{extension(row.name)}}</small></span><span class="grow"><strong>{{row.name}}</strong></span></button></template></el-table-column>
    <el-table-column width="190" align="left"><template #header><el-tooltip content="所属用户" placement="top"><span class="resume-owner-heading"><AppIcon name="users" :size="17"/></span></el-tooltip></template><template #default="{row}"><div class="resume-owner"><span class="resume-owner-avatar"><AppIcon name="users" :size="14"/></span><span class="grow"><strong>{{row.ownerName||'未知用户'}}</strong><small>{{row.ownerEmail||'—'}}</small></span></div></template></el-table-column>
    <el-table-column label="大小" width="100"><template #default="{row}"><span class="muted">{{size(row.byteSize)}}</span></template></el-table-column>
    <el-table-column label="状态" width="110"><template #default="{row}"><span class="status-tag" :class="row.status==='DELETE_PENDING'?'bad':'good'"><i/>{{row.status==='DELETE_PENDING'?'待删除':'已上传'}}</span></template></el-table-column>
    <el-table-column label="上传时间" width="180"><template #default="{row}"><span class="muted small">{{date(row.createdAt)}}</span></template></el-table-column>
    <el-table-column label="操作" width="132" fixed="right"><template #default="{row}"><div class="resume-icon-actions">
     <el-tooltip content="预览"><el-button link :aria-label="'预览 '+row.name" :disabled="row.status==='DELETE_PENDING'" @click="preview(row)"><AppIcon name="eye" :size="17"/></el-button></el-tooltip>
     <el-tooltip content="下载"><el-button link :aria-label="'下载 '+row.name" :disabled="!!busy||row.status==='DELETE_PENDING'" @click="download(row)"><AppIcon name="download" :size="17"/></el-button></el-tooltip>
     <el-tooltip :content="row.status==='DELETE_PENDING'?'重试删除':'删除'"><el-button link type="danger" :aria-label="'删除 '+row.name" :disabled="!!busy" @click="remove(row)"><AppIcon name="trash" :size="17"/></el-button></el-tooltip>
    </div></template></el-table-column>
   </el-table>
  </div>
  <el-pagination v-if="total>20" v-model:current-page="page" class="collection-pagination" :page-size="20" :total="total" layout="prev, pager, next"/>
 </section>
 <section v-else class="resume-manager" aria-labelledby="resume-heading">
  <input ref="input" type="file" accept=".pdf,.docx" hidden @change="choose"/>
  <button type="button" class="resume-dropzone" :class="{dragging}" :disabled="!!busy" aria-describedby="resume-formats" @click="input?.click()" @dragover.prevent="dragging=true" @dragleave.prevent="dragging=false" @drop.prevent="dropResume">
   <span class="upload-cloud"><AppIcon name="upload" :size="36"/></span>
   <strong>点击选择文件，或将简历拖到这里</strong>
   <span id="resume-formats">支持 PDF、DOCX 格式，单个文件最大 20 MB</span>
   <span class="choose-file-label">选择文件</span>
  </button>
  <div v-if="uploadingFile" class="resume-progress" role="status">
   <div class="resume-progress-title"><strong>正在上传</strong><AppIcon name="clock" :size="18"/></div>
   <el-progress :percentage="0" :indeterminate="true" :duration="1.4" :show-text="false"/>
   <div class="resume-progress-meta"><span>{{uploadingFile.name}} · {{size(uploadingFile.size)}}</span><span>上传中…</span></div>
  </div>
 </section>
 <el-drawer v-model="previewOpen" :title="previewName" size="min(900px,96vw)" destroy-on-close><div v-if="previewLoading" class="resume-preview-state">正在读取文件…</div><p v-else-if="previewError" class="inline-error">{{previewError}}</p><iframe v-else-if="previewUrl" :src="previewUrl" title="PDF 简历预览" class="resume-pdf"/><div v-else><p class="muted small">DOCX 文本预览，不保留原版式。</p><pre class="resume-text">{{previewText||'未提取到正文'}}</pre></div></el-drawer>
</template>
<style scoped>
.resume-admin-page{width:100%;min-width:0}
.resume-admin-toolbar{gap:var(--s2);margin-bottom:var(--s5)}
.resume-admin-search{width:min(420px,48vw);max-width:420px;flex:none}
.resume-refresh{margin-left:auto}
.filter-trigger{display:flex;align-items:center;gap:var(--s2);height:36px;padding:0 var(--s3);background:none;border:0;border-radius:var(--radius-sm);font-size:var(--fs-sm);color:var(--muted)}
.filter-trigger.active{color:var(--accent)}
.filter-trigger:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.resume-filter-panel{color:var(--text)}
.resume-filter-group{margin-bottom:12px}
.resume-filter-label{display:block;margin-bottom:6px;color:var(--muted);font-size:12px;line-height:18px}
.resume-filter-options{display:flex;align-items:center;gap:6px}
.resume-filter-options button{height:28px;min-width:52px;padding:0 10px;border:1px solid var(--border);border-radius:3px;background:var(--surface);color:var(--muted);font-size:12px;font-weight:400}
.resume-filter-options button.selected{border-color:var(--accent);background:var(--active);color:var(--accent)}
.resume-date-range{width:100%!important;min-width:0}
.resume-filter-panel :deep(.el-date-editor--daterange){width:100%!important;min-width:0}
.resume-filter-panel :deep(.el-input__wrapper){min-height:30px;padding:1px 8px;box-shadow:0 0 0 1px var(--border) inset}
.resume-filter-panel :deep(.el-range-input),.resume-filter-panel :deep(.el-range-separator){font-size:12px}
.resume-filter-footer{display:flex;align-items:center;justify-content:flex-end;gap:8px;margin-top:12px;padding-top:10px;border-top:1px solid var(--rule)}
.resume-filter-clear{height:28px;padding:0 10px;border:0;background:transparent;color:var(--muted);font-size:12px}
.resume-filter-clear:hover{color:var(--accent)}
:global(.resume-filter-popper.el-popper){padding:12px 14px;border:1px solid var(--border);border-radius:4px;box-shadow:0 6px 18px rgb(32 51 66 / 12%)}
:global(.resume-filter-popper .el-popper__arrow){display:none}
.resume-admin-table{border-top:1px solid var(--border)}
.resume-admin-table :deep(.el-table){--el-table-header-bg-color:var(--surface);--el-table-row-hover-bg-color:var(--raised);--el-table-border-color:var(--rule);color:var(--text);font-size:var(--fs-sm)}
.resume-admin-table :deep(.el-table th.el-table__cell){color:var(--muted);font-weight:500;padding-block:var(--s3);background:var(--surface)}
.resume-admin-table :deep(.el-table td.el-table__cell){padding-block:var(--s3)}
.resume-admin-table :deep(.el-table .cell){padding-inline:var(--s3)}
.resume-admin-file{gap:var(--s3);min-width:0}
.resume-admin-file .file-stamp{width:38px;height:44px}
.resume-admin-file strong{font-size:var(--fs-sm);font-weight:500}
.resume-owner-heading{display:inline-flex;align-items:center;color:var(--muted);padding-left:var(--s3)}
.resume-owner{display:flex;align-items:center;gap:var(--s2);min-width:0}
.resume-owner-avatar{display:grid;place-items:center;width:28px;height:28px;flex:none;border-radius:50%;background:var(--active);color:var(--accent)}
.resume-owner strong,.resume-owner small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.resume-owner strong{font-size:var(--fs-sm);font-weight:500;color:var(--text)}
.resume-owner small{font-size:11px;color:var(--muted);margin-top:2px}
.resume-icon-actions{display:flex;align-items:center;gap:var(--s2)}
.resume-icon-actions :deep(.el-button){width:28px;height:28px;margin:0;padding:0;color:var(--muted);border-radius:var(--radius-sm)}
.resume-icon-actions :deep(.el-button:hover){color:var(--accent);background:var(--active)}
.resume-icon-actions :deep(.el-button--danger:hover){color:var(--error);background:var(--error-bg)}
.resume-icon-actions :deep(.el-button.is-disabled){opacity:.35}
.resume-pdf{width:100%;height:calc(100vh - 130px);border:0}
.resume-text{white-space:pre-wrap;overflow-wrap:anywhere;font-family:inherit;line-height:1.9;background:var(--raised);padding:var(--s5)}
.resume-preview-state{padding:var(--s8);color:var(--muted)}
.resume-manager { min-width: 0; }
.resume-files { list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--border); }
.resume-row {
 display: grid;
 grid-template-columns: minmax(0, 1fr) auto auto;
 align-items: center;
 gap: var(--s6);
 padding-block: var(--s4);
 border-bottom: 1px solid var(--rule);
}
.resume-file { display: flex; align-items: center; gap: var(--s3); min-width: 0; }
.resume-file > svg { color: var(--accent); flex: none; }
.resume-file-text { min-width: 0; }
.resume-name {
 display: block; width: fit-content; max-width: 100%;
 overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
 min-height: var(--s6); padding: 0; border: 0; background: transparent;
 text-align: left; color: var(--text); font: inherit; font-weight: 600;
}
button.resume-name { color: var(--accent); }
button.resume-name:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.resume-meta, .resume-date { color: var(--muted); font-size: var(--fs-sm); font-variant-numeric: tabular-nums; }
.resume-meta { display: flex; align-items: center; gap: var(--s2); margin-top: var(--s1); }
.resume-actions { display: flex; align-items: center; gap: var(--s1); }
.resume-actions :deep(.el-button) { min-height: var(--s8); padding-inline: var(--s2); }
.resume-actions :deep(.el-button + .el-button) { margin: 0; }
.resume-feedback { display: flex; align-items: center; gap: var(--s3); margin: 0; padding: var(--s6) 0; border-top: 1px solid var(--border); color: var(--muted); }
.resume-feedback[role="alert"] { color: var(--error); }
.resume-feedback p { margin: 0; }
@media (hover: hover) {
 button.resume-name:hover { color: var(--accent-hover); text-decoration: underline; text-underline-offset: 3px; }
}
@media (max-width: 640px) {
 .resume-heading { align-items: flex-start; flex-direction: column; gap: var(--s3); margin-bottom: var(--s5); }
 .resume-row { grid-template-columns: minmax(0, 1fr) auto; gap: var(--s1) var(--s2); }
 .resume-actions { grid-column: 2; grid-row: 1 / span 2; }
 .resume-date { grid-column: 1; padding-left: var(--s8); }
}
@media (max-width: 700px) {
 .resume-admin-toolbar { flex-wrap: wrap; }
 .resume-admin-search { width: calc(100% - 48px); max-width: none; flex: 1; }
 .resume-refresh { margin-left: auto; }
}

/* Member upload panel only; admin table keeps its existing layout. */
.resume-manager{width:100%;max-width:960px;margin-inline:auto}
.resume-heading h2{font-size:21px;font-weight:600;margin:0}
.resume-dropzone{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;width:100%;min-height:270px;padding:32px 18px;border:1.5px dashed #b8cdd0;border-radius:12px;background:var(--raised);color:var(--text);text-align:center;transition:background .18s,border-color .18s}
.resume-dropzone:hover,.resume-dropzone.dragging{border-color:var(--accent);background:var(--active)}
.resume-dropzone:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.resume-dropzone:disabled{cursor:wait}
.upload-cloud{display:grid;place-items:center;width:72px;height:72px;background:var(--active);border-radius:22px;color:var(--accent)}
.resume-dropzone strong{font-size:18px;font-weight:600}
#resume-formats{color:var(--muted);font-size:13px}
.choose-file-label{font-size:13px;padding:7px 17px;background:var(--surface);color:var(--accent);border:1px solid var(--border);border-radius:6px}
.resume-progress,.resume-manager .resume-row{padding:18px 20px;border:1px solid var(--border);border-radius:10px;background:var(--surface)}
.resume-progress{margin-top:16px}
.resume-progress-title,.resume-progress-meta{display:flex;justify-content:space-between;align-items:center;gap:12px}
.resume-progress-title{color:var(--accent);font-size:14px;margin-bottom:12px}
.resume-progress-meta{font-size:12px;color:var(--muted);margin-top:12px;overflow-wrap:anywhere}
.resume-manager .resume-files{display:grid;gap:12px;border:0;margin-top:16px}
.resume-manager .resume-row{gap:9px 16px}
.resume-row .resume-progress-title,.resume-row .completed-bar{grid-column:1/-1;margin-bottom:0}
.resume-row .completed-bar{margin-bottom:6px}
.resume-manager .resume-feedback{border:0;padding:16px 0}
@media(max-width:640px){.resume-dropzone{min-height:240px}.resume-manager .resume-row{grid-template-columns:minmax(0,1fr) auto}.resume-manager .resume-actions{grid-column:2;grid-row:3 / span 2}.resume-manager .resume-date{grid-column:1;grid-row:4}.resume-manager .resume-file{grid-row:3}}
</style>
