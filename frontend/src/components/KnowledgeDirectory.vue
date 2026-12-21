<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue'
import type { Knowledge } from '../stores/admin'
import { buildKnowledgeOutline } from '../utils/knowledgeStructure'
import KnowledgeOutlineBranch from './KnowledgeOutlineBranch.vue'
import AppIcon from './AppIcon.vue'
import SubjectDirectory from './SubjectDirectory.vue'
import { useAdminStore } from '../stores/admin'
import { useTeachingOutlines, type TeachingOutline } from '../composables/useTeachingOutlines'
const admin=useAdminStore(),subjects=shallowRef<InstanceType<typeof SubjectDirectory>|null>(null)
const props=defineProps<{items:Knowledge[];selectedId?:string;searching?:boolean;documentId?:string;scope?:string;compact?:boolean;summaries?:boolean;outlines?:TeachingOutline[]}>()
const emit=defineEmits<{select:[id:string];read:[id:string];section:[value:{knowledgeId:string;query:string} ]}>()
const { outlines: fetchedOutlines } = useTeachingOutlines(() => props.outlines ? '' :
  props.documentId && props.documentId !== 'all' ? props.documentId :
    admin.data.documents.map(document => document.id).join(','))
const outlines = computed(() => props.outlines ?? fetchedOutlines.value)
const allConcepts=shallowRef(false)
const subjectAvailable=computed(()=>outlines.value.length>0&&props.items.length>0&&props.items.every(n=>outlines.value.some(o=>o.memberships.some(m=>m.knowledgeId===n.id))))
const useSubjects=computed(()=>subjectAvailable.value&&!allConcepts.value)
const groups=computed(()=>buildKnowledgeOutline(props.items,props.documentId,props.scope))
const opened=shallowRef(new Set<string>())
const allKeys=computed(()=>groups.value.flatMap(g=>[g.key,...g.children.map(c=>c.key)]))
function toggle(key:string){const next=new Set(opened.value);if(next.has(key))next.delete(key);else next.add(key);opened.value=next}
const anyOpen=computed(()=>useSubjects.value?!!subjects.value?.anyOpen:opened.value.size>0)
function toggleAll(){if(useSubjects.value){subjects.value?.toggleAll();return}opened.value=anyOpen.value?new Set():new Set(allKeys.value)}
defineExpose({toggleAll,anyOpen})
function revealSelection(){
 const root=groups.value.find(g=>g.items.some(n=>n.id===props.selectedId))??groups.value[0]
 if(!root)return
 const child=root.children.find(g=>g.items.some(n=>n.id===props.selectedId))??root.children[0]
 opened.value=new Set([...opened.value,root.key,...(child?[child.key]:[])])
}
watch([groups,()=>props.selectedId,()=>props.searching],()=>{
 if(props.searching){opened.value=new Set(allKeys.value);return}
 revealSelection()
},{immediate:true})
watch([()=>props.documentId,()=>props.scope],()=>{opened.value=new Set();revealSelection()})
</script>
<template>
 <section class="knowledge-directory" :class="{compact}" aria-label="知识体系目录">
  <header v-if="!compact" class="directory-tools"><span>{{ subjectAvailable?'知识目录':`${groups.length} 个主题` }}</span><button v-if="subjectAvailable" class="text-button" :aria-pressed="allConcepts" @click="allConcepts=!allConcepts">{{ allConcepts?'专题学习':'全部概念' }}</button><button class="text-button directory-collapse" :aria-label="anyOpen?'收起全部主题':'展开全部主题'" :title="anyOpen?'收起全部主题':'展开全部主题'" @click="toggleAll"><AppIcon :name="anyOpen?'collapse-all':'expand-all'" :size="18"/></button></header>
  <SubjectDirectory v-if="useSubjects" ref="subjects" :items="items" :outlines="outlines" :selected-id="selectedId" :searching="searching" :document-id="documentId" @select="emit('select',$event)" @section="emit('section',$event)"/>
  <div v-else class="directory-scroll" tabindex="0" aria-label="滚动知识体系目录"><KnowledgeOutlineBranch v-for="group in groups" :key="group.key" :group="group" :opened="opened" :selected-id="selectedId" :document-id="documentId" :compact="compact" :summaries="summaries" @toggle="toggle" @select="emit('select',$event)" @read="emit('read',$event)"/><p v-if="!groups.length" class="directory-empty">没有匹配知识</p></div>
 </section>
</template>
<style scoped>
.knowledge-directory { display:flex; flex-direction:column; min-height:0; min-width:0; }
.directory-tools { display:flex; justify-content:space-between; align-items:center; gap:var(--s3); padding:var(--s2) var(--s4); border-bottom:1px solid var(--rule); font-size:var(--fs-xs); color:var(--muted); }
.directory-tools>div { display:flex; gap:var(--s4); }
.directory-tools .text-button { font-size:var(--fs-xs); }
.directory-collapse { width:32px; height:32px; border-radius:var(--radius-sm); color:var(--muted); }
.directory-collapse:hover { background:var(--raised); color:var(--accent); }
.compact .directory-tools { justify-content:flex-end; border:0; padding:0 var(--s5) var(--s2); }
.directory-scroll { flex:1; min-height:0; overflow-y:auto; overscroll-behavior:contain; padding:var(--s1) var(--s3) var(--s4); }
.directory-empty { padding:var(--s4); font-size:var(--fs-sm); color:var(--muted); }
</style>
