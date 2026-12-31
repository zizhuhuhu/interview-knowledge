<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus'
import { download, request, requestFile } from '../api/client'
import type { DocumentTask } from '../stores/admin'
import { computed, onMounted, onUnmounted, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAdminStore } from '../stores/admin'
import AppIcon from '../components/AppIcon.vue'
import DocumentInspector from '../components/DocumentInspector.vue'
import DocumentPreview from '../components/DocumentPreview.vue'
import DocumentProcessingStatus from '../components/DocumentProcessingStatus.vue'
import { useDocumentProcessing } from '../composables/useDocumentProcessing'

const admin = useAdminStore(), route = useRoute(), router = useRouter()
const processing=useDocumentProcessing(()=>admin.data.documents,admin.parseDocument)
const downloading=shallowRef(new Set<string>())
const coverPreviewOpen=shallowRef(false),coverPreviewUrl=shallowRef(''),coverPreviewName=shallowRef('')
const coverZoom=shallowRef(1)
const coverOffset=shallowRef({x:0,y:0})
const coverDragging=shallowRef(false)
let coverDragStart={x:0,y:0,offsetX:0,offsetY:0}
let coverDidDrag=false
function resetCoverZoom(){
 coverZoom.value=1
 coverOffset.value={x:0,y:0}
 coverDragging.value=false
}
function setCoverZoom(value:number){
 coverZoom.value=Math.min(4,Math.max(0.5,Math.round(value*100)/100))
 if(coverZoom.value<=1)coverOffset.value={x:0,y:0}
}
function zoomCover(delta:number){setCoverZoom(coverZoom.value+delta)}
function handleCoverWheel(event:WheelEvent){
 event.preventDefault()
 setCoverZoom(coverZoom.value+(event.deltaY<0?0.15:-0.15))
}
function startCoverDrag(event:PointerEvent){
 if(coverZoom.value<=1)return
 if((event.target as HTMLElement).closest('.cover-preview-controls'))return
 coverDragging.value=true
 coverDidDrag=false
 coverDragStart={x:event.clientX,y:event.clientY,offsetX:coverOffset.value.x,offsetY:coverOffset.value.y}
 ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}
function moveCoverDrag(event:PointerEvent){
 if(!coverDragging.value)return
 const dx=event.clientX-coverDragStart.x,dy=event.clientY-coverDragStart.y
 if(Math.abs(dx)+Math.abs(dy)>3)coverDidDrag=true
 coverOffset.value={x:coverDragStart.offsetX+dx,y:coverDragStart.offsetY+dy}
}
function endCoverDrag(){
 coverDragging.value=false
 if(coverDidDrag)window.setTimeout(()=>{coverDidDrag=false},0)
}
function closeCoverPreviewOnBackdrop(){
 if(coverDidDrag){coverDidDrag=false;return}
 if(coverZoom.value<=1)coverPreviewOpen.value=false
}
function openCoverPreview(doc:DocumentTask){
 const url=coverUrls.value[doc.id]
 if(!url)return
 coverPreviewUrl.value=url
 coverPreviewName.value=doc.name
 resetCoverZoom()
 coverPreviewOpen.value=true
}
async function deleteDocument(doc:DocumentTask){
 try{
  await ElMessageBox.confirm(
   '删除后该文档将从管理列表中隐藏；原文件和封面保留，已生成的知识点和关系不会自动删除。',
   '删除文档',
   {type:'warning',confirmButtonText:'删除',cancelButtonText:'取消',distinguishCancelAndClose:true}
  )
  await request('/admin/documents/'+encodeURIComponent(doc.id),{method:'DELETE'})
  await admin.refreshDocuments()
  ElMessage.success('文档已删除')
 }catch(cause){
  if(cause==='cancel'||cause==='close')return
  ElMessage.error(cause instanceof Error?cause.message:'删除失败')
 }
}
async function downloadDocument(document:DocumentTask){
 if(downloading.value.has(document.id))return
 downloading.value=new Set([...downloading.value,document.id])
 try{await download(`/admin/documents/${document.id}/file`,document.name)}
 catch(cause){ElMessage.error(cause instanceof Error?cause.message:'下载失败')}
 finally{downloading.value=new Set([...downloading.value].filter(id=>id!==document.id))}
}
const query = shallowRef(''), status = shallowRef('ALL'), page = shallowRef(1)
function statusCategory(doc:DocumentTask){
 const current=processing.state(doc)
 if(current.busy)return '处理中'
 if(current.label==='已完成')return '已完成'
 if(['解析失败','部分失败','待配置'].includes(current.label))return '需处理'
 return '待处理'
}
const rows = computed(() => admin.data.documents.filter(doc =>
  (status.value === 'ALL' || statusCategory(doc) === status.value) && doc.name.toLowerCase().includes(query.value.trim().toLowerCase())))
const pageRows = computed(() => rows.value.slice((page.value - 1) * 12, page.value * 12))
const selected = computed(() => admin.data.documents.find(doc => doc.id === route.query.task))
const coverUrls=shallowRef<Record<string,string>>({})
const coverErrors=shallowRef<Record<string,boolean>>({})
let coverGeneration=0
async function loadCovers(){
 const current=++coverGeneration
 coverErrors.value={}
 const docs=pageRows.value.filter(doc=>doc.hasCover)
 const ids=new Set(docs.map(doc=>doc.id))
 const kept:Record<string,string>={}
 for(const [id,url] of Object.entries(coverUrls.value)){
  if(ids.has(id))kept[id]=url
  else URL.revokeObjectURL(url)
 }
 coverUrls.value=kept
 await Promise.all(docs.map(async doc=>{
  try{
   const blob=await requestFile('/admin/documents/'+encodeURIComponent(doc.id)+'/cover')
   if(current!==coverGeneration)return
   const previous=coverUrls.value[doc.id]
   coverUrls.value={...coverUrls.value,[doc.id]:URL.createObjectURL(blob)}
   if(previous)URL.revokeObjectURL(previous)
  }catch{if(current===coverGeneration)coverErrors.value={...coverErrors.value,[doc.id]:true}}
 }))
}
function invalidCover(id:string){
 coverErrors.value={...coverErrors.value,[id]:true}
 const previous=coverUrls.value[id]
 if(!previous)return
 const next={...coverUrls.value};delete next[id];coverUrls.value=next
 URL.revokeObjectURL(previous)
}
watch(()=>pageRows.value.map(doc=>doc.id+':'+!!doc.hasCover).join('|'),()=>void loadCovers(),{immediate:true})
watch(()=>selected.value?.id,(id,previous)=>{if(previous&&id!==previous)void loadCovers();if(id)void processing.refreshLearning(id)})
onUnmounted(()=>{coverGeneration++;for(const url of Object.values(coverUrls.value))URL.revokeObjectURL(url);coverUrls.value={}})
const detailOpen = computed({ get: () => !!selected.value, set: value => { if (!value) closeDetail() } })
function closeDetail() { const { task, ...rest } = route.query; void router.replace({ query: rest }) }
function openDetail(id: string) { const {preview,...rest}=route.query; void router.replace({query:{...rest,task:id}}) }
const previewDocument=computed(()=>admin.data.documents.find(doc=>doc.id===route.query.preview))
const previewOpen=computed({get:()=>!!previewDocument.value,set:value=>{if(!value){const {preview,...rest}=route.query;void router.replace({query:rest})}}})
function openPreview(id:string){const {task,...rest}=route.query;void router.replace({query:{...rest,preview:id}})}
watch([query, status], () => { page.value = 1 })
watch(() => rows.value.length, () => { page.value = Math.min(page.value, Math.max(1, Math.ceil(rows.value.length / 12))) })
watch(() => route.query.upload, value => { if (value === '1') void router.replace('/documents/upload') }, { immediate: true })
let timer: ReturnType<typeof setInterval> | undefined
let polling = false
onMounted(() => { timer = setInterval(async () => {
  if (polling || !admin.data.documents.some(d => ['QUEUED', 'RUNNING'].includes(d.status) || ['QUEUED', 'RUNNING'].includes(d.extractionStatus ?? '') || d.learningBusy)) return
  const previous = new Map(admin.data.documents.map(d => [d.id, { status: d.status, extractionStatus: d.extractionStatus, learningBusy: !!d.learningBusy }]))
  polling = true
  try {
    await admin.refreshDocuments()
    const completed = admin.data.documents.some(d => {
      const before = previous.get(d.id)
      if (!before) return false
      const documentFinished = ['QUEUED', 'RUNNING'].includes(before.status) && !['QUEUED', 'RUNNING'].includes(d.status)
      const extractionFinished = ['QUEUED', 'RUNNING'].includes(before.extractionStatus ?? '') && !['QUEUED', 'RUNNING'].includes(d.extractionStatus ?? '')
      const learningFinished = before.learningBusy && !d.learningBusy
      return documentFinished || extractionFinished || learningFinished
    })
    if (completed) await admin.refresh()
  } catch { /* Store exposes the connection error. */ } finally { polling = false }
}, 2000) })
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <div class="document-page">
    <div class="workspace-toolbar">
      <el-input v-model="query" clearable placeholder="搜索文档" aria-label="搜索文档" class="search-field"><template #prefix><AppIcon name="search" :size="16"/></template></el-input>
      <el-select v-model="status" aria-label="文档状态" class="scope-field"><el-option label="全部状态" value="ALL"/><el-option label="待处理" value="待处理"/><el-option label="处理中" value="处理中"/><el-option label="已完成" value="已完成"/><el-option label="需处理" value="需处理"/></el-select>
      <RouterLink to="/documents/upload" class="button primary document-add"><AppIcon name="plus" :size="16"/>添加文档</RouterLink>
    </div>
    <div class="mobile-collection" aria-label="文档目录">
      <article v-for="doc in pageRows" :key="doc.id" class="mobile-collection-row">
        <button class="file-cell" :aria-label="`预览 ${doc.name}`" @click="openPreview(doc.id)"><span class="file-stamp"><AppIcon name="file" :size="22"/><small>{{ doc.name.split('.').pop()?.toUpperCase() }}</small></span><span class="grow"><strong>{{ doc.name }}</strong><small>{{ doc.size }} · {{ doc.createdAt.split(' ')[0] }}</small></span></button>
        <button v-if="coverUrls[doc.id]" type="button" class="mobile-cover-preview" :aria-label="'放大查看 '+doc.name+' 封面'" @click="openCoverPreview(doc)"><img :src="coverUrls[doc.id]" alt="文档封面" @error="invalidCover(doc.id)"/></button>
        <div class="mobile-row-meta"><DocumentProcessingStatus :state="processing.state(doc)"/><span>{{ doc.knowledgeIds?.length??0 }} 知识 · {{ doc.relationIds?.length??0 }} 关系</span></div>
        <div class="table-actions"><button class="text-button" :disabled="downloading.has(doc.id)" @click="downloadDocument(doc)">{{ downloading.has(doc.id)?'下载中…':'下载' }}</button><RouterLink :to="`/documents/${doc.id}/edit`" class="text-button">编辑</RouterLink><button class="text-button" @click="openDetail(doc.id)">详情</button><button class="text-button delete-document" @click="deleteDocument(doc)">删除</button></div>
      </article>
      <div v-if="!pageRows.length" class="empty-state"><h3>暂无匹配文档</h3></div>
    </div>
    <div class="collection-table document-table">
      <el-table :data="pageRows" row-key="id" empty-text="暂无匹配文档">
        <el-table-column label="文档" min-width="250"><template #default="{ row }"><button class="file-cell" :aria-label="`预览 ${row.name}`" @click="openPreview(row.id)"><span class="file-stamp"><AppIcon name="file" :size="22"/><small>{{ row.name.split('.').pop()?.toUpperCase() }}</small></span><span class="grow"><strong>{{ row.name }}</strong><small>{{ row.size }} · {{ row.storageBackend==='minio'?'MinIO':'本地' }} · {{ row.scope || row.type }}</small></span></button></template></el-table-column>
        <el-table-column label="封面" width="112" align="center"><template #default="{ row }"><button type="button" class="document-cover-thumb" :aria-label="'放大查看 '+row.name+' 封面'" :disabled="!coverUrls[row.id]" title="点击放大查看封面" @click="openCoverPreview(row)"><img v-if="coverUrls[row.id]" :src="coverUrls[row.id]" alt="文档封面" @error="invalidCover(row.id)"/><span v-else>{{ row.hasCover?(coverErrors[row.id]?'加载失败':'加载中'):'未设置' }}</span></button></template></el-table-column>
        <el-table-column label="知识" width="88" align="right"><template #default="{ row }"><span class="mono">{{ row.knowledgeIds?.length ?? 0 }}</span></template></el-table-column>
        <el-table-column label="关系" width="88" align="right"><template #default="{ row }"><span class="mono">{{ row.relationIds?.length ?? 0 }}</span></template></el-table-column>
        <el-table-column label="处理状态" width="190"><template #default="{ row }"><DocumentProcessingStatus :state="processing.state(row)"/></template></el-table-column>
        <el-table-column label="添加日期" width="130"><template #default="{ row }"><span class="muted small">{{ row.createdAt.split(' ')[0] }}</span></template></el-table-column>
        <el-table-column label="操作" width="260" fixed="right"><template #default="{ row }"><div class="table-actions document-actions">
          <button class="text-button" :disabled="downloading.has(row.id)" @click="downloadDocument(row)">{{ downloading.has(row.id)?'下载中…':'下载' }}</button>
          <RouterLink :to="`/documents/${row.id}/edit`" class="text-button">编辑</RouterLink>
          <button class="text-button" @click="openDetail(row.id)">详情</button>
          <button class="text-button delete-document" @click="deleteDocument(row)">删除</button>
        </div></template></el-table-column>
      </el-table>
    </div>
    <div v-if="rows.length>12" class="collection-pagination"><el-pagination v-model:current-page="page" :page-size="12" :total="rows.length" layout="prev, pager, next"/></div>
    <el-drawer v-model="previewOpen" :title="previewDocument?.name??'文档预览'" size="min(960px,calc(100vw - 112px))" class="document-preview-drawer" destroy-on-close><DocumentPreview v-if="previewDocument" :key="previewDocument.id" :document="previewDocument"/></el-drawer>
    <el-drawer v-model="detailOpen" title="文档详情" size="min(900px,100vw)" class="document-detail-drawer" destroy-on-close>
      <DocumentInspector v-if="selected" :key="selected.id" :document="selected" :learning-jobs="processing.jobs(selected.id)" :learning-error="processing.error(selected.id)" :processing-busy="processing.state(selected).busy" @learning-jobs-updated="processing.refreshLearning"/>
    </el-drawer>
    <el-dialog v-model="coverPreviewOpen" :show-close="false" :close-on-click-modal="false" :close-on-press-escape="true" width="100vw" align-center class="cover-preview-dialog" modal-class="cover-preview-mask">
      <div class="cover-preview-stage" @wheel="handleCoverWheel" @pointerdown="startCoverDrag" @pointermove="moveCoverDrag" @pointerup="endCoverDrag" @pointercancel="endCoverDrag" @click.self="closeCoverPreviewOnBackdrop">
        <img
          v-if="coverPreviewUrl"
          :src="coverPreviewUrl"
          :alt="coverPreviewName+'封面大图'"
          class="cover-preview-large"
          :class="{ 'is-zoomed': coverZoom>1, 'is-dragging': coverDragging }"
          :style="{ transform: `translate(${coverOffset.x}px, ${coverOffset.y}px) scale(${coverZoom})` }"
          draggable="false"
        />
        <div class="cover-preview-controls" @pointerdown.stop @click.stop>
          <button type="button" aria-label="缩小图片" :disabled="coverZoom<=0.5" @click="zoomCover(-0.25)">−</button>
          <span>{{ Math.round(coverZoom*100) }}%</span>
          <button type="button" aria-label="放大图片" :disabled="coverZoom>=4" @click="zoomCover(0.25)">＋</button>
          <button type="button" aria-label="重置缩放" @click="resetCoverZoom">适应</button>
          <button type="button" aria-label="关闭预览" @click="coverPreviewOpen=false">×</button>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<style>
.document-add { margin-left:auto; }
.delete-document{color:var(--danger,#b94b42)}
.document-cover-thumb:disabled{cursor:default;opacity:.8}
.cover-preview-mask{background:rgba(8,18,18,.86)!important}
.cover-preview-dialog.el-dialog{position:fixed!important;top:50%!important;left:50%!important;transform:translate(-50%,-50%)!important;width:100vw!important;height:100vh!important;max-width:100vw!important;max-height:100vh!important;margin:0!important;padding:0!important;display:flex;align-items:center;justify-content:center;overflow:hidden;background:transparent!important;box-shadow:none!important;border:0}
.cover-preview-dialog .el-dialog__header{display:none!important}
.cover-preview-dialog .el-dialog__body{width:100%;height:100%;padding:0!important;display:flex;align-items:center;justify-content:center;overflow:hidden;background:transparent!important}
.cover-preview-stage{position:relative;width:100%;height:100%;display:flex;align-items:center;justify-content:center;overflow:hidden;touch-action:none}
.cover-preview-large{display:block;width:auto;height:auto;max-width:86vw;max-height:82vh;margin:0;object-fit:contain;background:transparent;user-select:none;touch-action:none;transform-origin:center center;transition:transform .12s ease;cursor:default}
.cover-preview-large.is-zoomed{cursor:grab}
.cover-preview-large.is-dragging{cursor:grabbing;transition:none}
.cover-preview-controls{position:absolute;top:24px;right:28px;z-index:2;display:flex;align-items:center;gap:8px;padding:8px 10px;border:1px solid rgba(255,255,255,.2);border-radius:12px;background:rgba(20,30,30,.78);backdrop-filter:blur(12px);color:#fff}
.cover-preview-controls button{min-width:34px;height:32px;padding:0 9px;border:0;border-radius:7px;background:rgba(255,255,255,.12);color:#fff;font-size:18px;cursor:pointer}
.cover-preview-controls button:hover:not(:disabled){background:rgba(255,255,255,.24)}
.cover-preview-controls button:disabled{opacity:.35;cursor:not-allowed}
.cover-preview-controls span{min-width:48px;text-align:center;font-size:13px;font-variant-numeric:tabular-nums}
@media(max-width:600px){.cover-preview-controls{top:auto;right:50%;bottom:18px;transform:translateX(50%);gap:5px}.cover-preview-controls button{min-width:30px;padding:0 7px}}
.document-cover-thumb{display:grid;place-items:center;width:88px;aspect-ratio:16/9;margin:auto;padding:0;overflow:hidden;border:1px solid var(--rule);border-radius:5px;background:var(--raised);color:var(--muted);font-size:11px}
.document-cover-thumb:hover{border-color:var(--accent)}
.document-cover-thumb img,.mobile-cover-preview img{width:100%;height:100%;object-fit:contain;display:block}
.mobile-cover-preview{display:block;width:120px;aspect-ratio:16/9;margin-top:10px;padding:0;overflow:hidden;border:1px solid var(--rule);border-radius:5px;background:var(--raised);cursor:zoom-in}
.document-actions { gap:14px; }
.document-actions .text-button:disabled { opacity:.38; cursor:default; }
.document-preview-drawer .el-drawer__header { margin-bottom:0; padding:var(--s5) var(--s6); border-bottom:1px solid var(--rule); }
.document-preview-drawer .el-drawer__body { padding:0; overflow:hidden; }
</style>
