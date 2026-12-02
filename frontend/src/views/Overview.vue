<script setup lang="ts">
import { computed, ref } from 'vue'
import { useAdminStore } from '../stores/admin'
import PageHeader from '../components/PageHeader.vue'
import AppIcon from '../components/AppIcon.vue'
import StatusTag from '../components/StatusTag.vue'
import GraphWorkspace from '../components/GraphWorkspace.vue'
const admin = useAdminStore()
const documentId = ref('')
const selectedDocument = computed(()=>admin.data.documents.find(item=>item.id===documentId.value))
const knowledge = computed(()=>documentId.value
  ? admin.data.knowledge.filter(item=>selectedDocument.value?.knowledgeIds?.includes(item.id))
  : admin.data.knowledge.filter(item=>item.status==='PUBLISHED'))
const relations = computed(()=>documentId.value
  ? admin.data.relations.filter(item=>selectedDocument.value?.relationIds?.includes(item.id))
  : admin.data.relations.filter(item=>item.status==='PUBLISHED'))
</script>
<template><div class="space-page">
 <PageHeader title="知识空间"><RouterLink to="/documents/upload" class="button primary"><AppIcon name="plus" :size="16"/>添加文档</RouterLink></PageHeader>
 <div class="space-meta"><el-select v-model="documentId" class="graph-scope" aria-label="按文档查看" placeholder="全部已入库"><el-option label="全部已入库" value=""/><el-option v-for="doc in admin.data.documents" :key="doc.id" :label="doc.name" :value="doc.id"/></el-select><span class="meta-rule"/><RouterLink to="/knowledge">{{ knowledge.length }} 知识</RouterLink><RouterLink to="/relations">{{ relations.length }} 关系</RouterLink></div>
 <GraphWorkspace :knowledge="knowledge" :relations="relations"/>
 <section class="recent-strip"><div class="section-header"><h2>最近文档</h2><RouterLink to="/documents" class="text-button">全部<AppIcon name="right" :size="14"/></RouterLink></div><div class="recent-docs"><RouterLink v-for="doc in admin.data.documents.slice(0,3)" :key="doc.id" :to="`/documents?task=${doc.id}`"><AppIcon name="file" :size="19"/><span class="grow ellipsis">{{ doc.name }}</span><StatusTag :status="doc.status"/></RouterLink><p v-if="!admin.data.documents.length" class="muted">暂无文档</p></div></section>
</div></template>
