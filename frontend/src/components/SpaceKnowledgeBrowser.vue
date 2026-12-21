<script setup lang="ts">
import type { Knowledge } from '../stores/admin'
import type { TeachingOutline } from '../composables/useTeachingOutlines'
import KnowledgeDirectory from './KnowledgeDirectory.vue'

const props=defineProps<{items:Knowledge[];selectedId:string;documentId?:string;outlines:TeachingOutline[]}>()
const emit=defineEmits<{select:[id:string];read:[id:string];section:[value:{knowledgeId:string;query:string}]}>()
</script>
<template>
 <section class="space-knowledge-browser" aria-label="知识浏览区">
  <KnowledgeDirectory class="browser-directory" :items="props.items" :selected-id="props.selectedId" :document-id="props.documentId" :outlines="props.outlines" compact summaries @select="emit('select',$event)" @read="emit('read',$event)" @section="emit('section',$event)"/>
 </section>
</template>
<style scoped>
.space-knowledge-browser { flex:1; min-height:0; min-width:0; display:flex; flex-direction:column; }
.browser-directory { flex:1; min-height:0; }
</style>
