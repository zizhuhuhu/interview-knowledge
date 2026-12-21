<script setup lang="ts">
import AppIcon from './AppIcon.vue'
import type { Knowledge } from '../stores/admin'

export interface SubjectRow {
  id: string
  name: string
  group: string
  children: SubjectRow[]
  details: Knowledge[]
  highlight: boolean
  dimensionId?: string | null
}

defineProps<{ row: SubjectRow; expanded: ReadonlySet<string>; searching: boolean; selectedId?: string }>()
const emit = defineEmits<{
  toggle: [id: string]
  select: [id: string]
  section: [value: {knowledgeId: string; query: string}]
}>()
const dimensionNames: Record<string, string> = {
  basics: '基本认识', mechanism: '工作原理', practice: '应用实践',
  prerequisites: '前置关联', advanced: '进阶拓展',
}
</script>

<template>
 <li class="subject-branch">
  <div class="subject-line" :class="{selected:row.id===selectedId}">
   <button class="subject-name" @click="emit('select', row.id)">
    <span v-if="row.highlight" class="star" aria-hidden="true" title="包含原文重点">★</span>{{ row.name }}
   </button>
   <span v-if="row.dimensionId" class="subject-dimension">{{ dimensionNames[row.dimensionId] }}</span>
   <button v-if="row.children.length || row.details.length" class="detail-toggle"
     :aria-label="`${row.name} 内部知识`" :aria-expanded="searching || expanded.has(row.id)"
     @click="emit('toggle', row.id)">
    <AppIcon :name="searching || expanded.has(row.id) ? 'down' : 'chevron'" :size="14"/>
   </button>
  </div>
  <ul v-if="searching || expanded.has(row.id)" class="subject-details">
   <SubjectDirectoryBranch v-for="child in row.children" :key="child.id" :row="child"
     :expanded="expanded" :searching="searching" :selected-id="selectedId"
     @toggle="emit('toggle',$event)" @select="emit('select',$event)" @section="emit('section',$event)"/>
   <li v-for="detail in row.details" :key="detail.id">
    <button class="detail-name" @click="emit('section',{knowledgeId:row.id,query:detail.name})">{{ detail.name }}</button>
   </li>
  </ul>
 </li>
</template>

<style scoped>
.subject-branch,.subject-details{list-style:none;margin:0;padding:0}
.subject-line{display:flex;align-items:center;border-radius:4px;min-height:44px}
.subject-line:hover,.subject-line.selected{background:var(--active)}
button{border:0;background:none;text-align:left;color:var(--text);cursor:pointer}
.subject-name{flex:1;min-width:0;padding:10px 10px;font-size:14px;overflow-wrap:anywhere}
.subject-dimension{flex:none;color:var(--muted);font-size:11px}
.detail-toggle{display:flex;align-items:center;gap:4px;flex:none;font-size:11px;color:var(--muted);padding:8px}
.detail-toggle:hover{color:var(--accent)}
.star{color:var(--warning);margin-right:6px}
.subject-details:not(:empty){margin:0 2px 6px 12px;border-inline-start:1px solid var(--border)}
.detail-name{padding:9px 12px;font-size:13px;color:var(--muted)}
.detail-name:hover{color:var(--accent);background:var(--raised)}
</style>
