<script setup lang="ts">
import { useAdminStore } from '../stores/admin'
import PageHeader from '../components/PageHeader.vue'
import AppIcon from '../components/AppIcon.vue'
import StatusTag from '../components/StatusTag.vue'
import GraphWorkspace from '../components/GraphWorkspace.vue'
const admin = useAdminStore()
</script>
<template><div class="space-page">
 <PageHeader title="知识空间"><RouterLink to="/documents/upload" class="button primary"><AppIcon name="plus" :size="16"/>添加文档</RouterLink></PageHeader>
 <div class="space-meta"><span>Java 后端校招</span><span class="meta-rule"/><RouterLink to="/knowledge">{{ admin.data.knowledge.length }} 知识</RouterLink><RouterLink to="/relations">{{ admin.data.relations.length }} 关系</RouterLink></div>
 <GraphWorkspace :knowledge="admin.data.knowledge" :relations="admin.data.relations"/>
 <section class="recent-strip"><div class="section-header"><h2>最近文档</h2><RouterLink to="/documents" class="text-button">全部<AppIcon name="right" :size="14"/></RouterLink></div><div class="recent-docs"><RouterLink v-for="doc in admin.data.documents.slice(0,3)" :key="doc.id" :to="`/documents?task=${doc.id}`"><AppIcon name="file" :size="19"/><span class="grow ellipsis">{{ doc.name }}</span><StatusTag :status="doc.status"/></RouterLink><p v-if="!admin.data.documents.length" class="muted">暂无文档</p></div></section>
</div></template>
