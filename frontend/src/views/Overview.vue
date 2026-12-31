<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAdminStore } from '../stores/admin'
import { projectDocumentKnowledge } from '../utils/knowledgeStructure'
import AppIcon from '../components/AppIcon.vue'
import GraphWorkspace from '../components/GraphWorkspace.vue'

const admin = useAdminStore(), route = useRoute(), router = useRouter()
onMounted(async () => {
  try {
    await admin.refreshDocuments()
    const knownNodes = new Set(admin.data.knowledge.map(n => n.id))
    const knownRelations = new Set(admin.data.relations.map(r => r.id))
    const missingGraphData = admin.data.documents.some(d =>
      (d.knowledgeIds ?? []).some(id => !knownNodes.has(id)) ||
      (d.relationIds ?? []).some(id => !knownRelations.has(id)),
    )
    if (missingGraphData) await admin.refresh()
  } catch { /* Store exposes any connection error. */ }
})
const readyDocuments = computed(() =>
  admin.data.documents.filter(d =>
    !d.learningBusy &&
    d.status !== 'QUEUED' && d.status !== 'RUNNING' && d.status !== 'FAILED' &&
    d.extractionStatus !== 'QUEUED' && d.extractionStatus !== 'RUNNING' && d.extractionStatus !== 'FAILED' &&
    (d.knowledgeIds?.length ?? 0) > 0
  )
)
const documentId = computed({
  get: () => typeof route.query.document === 'string' && (route.query.document==='all'||readyDocuments.value.some(d=>d.id===route.query.document)) ? route.query.document : readyDocuments.value[0]?.id ?? 'all',
  set: value => { void router.replace({query:{document:value}}) },
})
const selectedDocument = computed(() => readyDocuments.value.find(d=>d.id===documentId.value))
const knowledge = computed(() => {
  const ids = new Set(selectedDocument.value?.knowledgeIds ?? [])
  return admin.data.knowledge.filter(n=>n.status==='PUBLISHED'&&(documentId.value==='all'||ids.has(n.id))).map(n=>projectDocumentKnowledge(n,documentId.value))
})
const relations = computed(() => {
  const ids = new Set(selectedDocument.value?.relationIds ?? []), nodeIds = new Set(knowledge.value.map(n=>n.id))
  return admin.data.relations.filter(r=>r.status==='PUBLISHED'&&nodeIds.has(r.from)&&nodeIds.has(r.to)&&(documentId.value==='all'||ids.has(r.id)))
})
const initialNode = computed(()=>typeof route.query.node==='string'?route.query.node:'')
function rememberNode(id:string) { if(route.query.node!==id) void router.replace({query:{document:documentId.value,node:id}}) }
</script>

<template>
 <div class="space-page">
  <GraphWorkspace :key="documentId" :knowledge="knowledge" :relations="relations" :initial-node="initialNode" :document-id="documentId" @focus="rememberNode">
   <template #leading>
   <h1>知识空间</h1>
   <div class="document-picker">
    <span class="document-picker-sizer" aria-hidden="true">{{ selectedDocument?.name || '全部已入库知识' }}</span>
    <el-select id="graph-document" v-model="documentId" filterable aria-label="选择图谱文档" class="document-graph-select"><el-option v-for="doc in readyDocuments" :key="doc.id" :label="doc.name" :value="doc.id"/><el-option label="全部已入库知识" value="all"/></el-select>
   </div>
   </template>
  </GraphWorkspace>
 </div>
</template>

<style scoped>
.space-page { display:flex; flex-direction:column; height:100dvh; min-height:600px; overflow:hidden; }
.space-page h1 { font-size:var(--fs-lg); font-weight:500; letter-spacing:.01em; flex:none; }
.document-picker { position:relative; flex:0 1 auto; min-width:0; max-width:min(360px, 60vw); }
.document-picker-sizer { display:block; visibility:hidden; pointer-events:none; white-space:nowrap; overflow:hidden; font-size:var(--fs-base); font-weight:400; line-height:24px; padding:4px 42px 4px 8px; }
.document-graph-select { position:absolute; inset:0; width:100%; min-width:0; }
.document-graph-select :deep(.el-select__wrapper) { width:100%; min-width:0; box-shadow:none; background:transparent; padding:4px 8px; border-radius:var(--radius-sm); gap:12px; font-size:var(--fs-base); }
.document-graph-select :deep(.el-select__selection) { min-width:0; flex:1 1 0; }
.document-graph-select :deep(.el-select__suffix) { flex:0 0 14px; width:14px; justify-content:center; }
.document-graph-select :deep(.el-select__wrapper:hover) { background:var(--raised); }
.document-graph-select :deep(.el-select__wrapper.is-focused),
.document-graph-select :deep(.el-select__wrapper:focus-visible) { box-shadow:none; outline:none; background:var(--active); }
.document-graph-select :deep(.el-select__wrapper.is-focused .el-select__selected-item),
.document-graph-select :deep(.el-select__wrapper.is-focused .el-select__caret) { color:var(--accent); }
.document-graph-select :deep(.el-select__placeholder) { color:var(--text); font-size:var(--fs-base); }
.document-graph-select :deep(.el-select__caret) { transition:color 150ms ease-out; }
</style>