<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue'
import { request, type Page } from '../api/client'
import type { LearningRequest } from '../api/learning'
import type { Knowledge } from '../stores/admin'
import KnowledgeProse from './KnowledgeProse.vue'
import AppIcon from './AppIcon.vue'

interface ReadingSection { id:string; documentId:string; documentName:string; heading:string; locator:string; body:string; afterword:string; format:'markdown'|'text'; match:'section'|'context' }
const props = defineProps<{ knowledge:Knowledge; documentId?:string; compact?:boolean; apiBase?:string; requestFn?:LearningRequest }>()
const emit = defineEmits<{ read:[] }>()
const section = shallowRef<ReadingSection|null>(null), total = shallowRef(0), page = shallowRef(1)
const loading = shallowRef(false), error = shallowRef(''), attempt = shallowRef(0)
const notes = computed(() => props.knowledge.content?.trim() && props.knowledge.content.trim() !== props.knowledge.summary.trim() ? props.knowledge.content : '')
watch(() => [props.knowledge.id, props.documentId], () => { page.value=1 }, {flush:'sync'})
watch(() => [props.knowledge.id, props.documentId, page.value, attempt.value], async (_value, _previous, onCleanup) => {
  const controller = new AbortController()
  let active = true
  onCleanup(() => { active=false; controller.abort() })
  section.value=null; total.value=0; loading.value=true; error.value=''
  const query = new URLSearchParams({page:String(page.value),pageSize:'1'})
  if(props.documentId && props.documentId!=='all')query.set('documentId',props.documentId)
  try {
    const result = await (props.requestFn??request)<Page<ReadingSection>>(`${props.apiBase??'/admin'}/knowledge/${props.knowledge.id}/reading?${query}`, {signal:controller.signal})
    if(active){section.value=result.items[0]??null;total.value=result.total}
  } catch(cause) {
    if(active)error.value=cause instanceof Error?cause.message:'原文加载失败'
  } finally { if(active)loading.value=false }
}, {immediate:true})
</script>

<template>
 <section class="knowledge-reading" :class="{compact}" aria-label="知识完整内容" :aria-busy="loading">
  <template v-if="notes"><div class="reading-label"><h3>知识正文</h3></div><div :class="{'reading-preview':compact}" :inert="compact||undefined"><KnowledgeProse :content="compact?notes.slice(0,1400):notes"/></div></template>
  <div class="reading-label"><h3>{{ section?.match==='context'?'原文上下文':'原文详解' }}</h3><button v-if="compact" class="text-button" @click="emit('read')">阅读全文<AppIcon name="arrow" :size="14"/></button><div v-else-if="total>1" class="reading-pages"><button :disabled="page===1" aria-label="上一篇原文" @click="page--"><AppIcon name="left" :size="16"/></button><span>{{ page }} / {{ total }} 篇原文</span><button :disabled="page===total" aria-label="下一篇原文" @click="page++"><AppIcon name="chevron" :size="16"/></button></div></div>
  <div v-if="loading" class="reading-loading" role="status"><span/>正在加载原文…</div>
  <div v-else-if="error" class="reading-error" role="alert"><p>{{ error }}</p><button class="text-button" @click="attempt++">重新加载</button></div>
  <template v-else-if="section">
   <div class="reading-source"><AppIcon name="file" :size="14"/><span>{{ section.documentName }}</span><small>{{ section.locator }}</small></div>
   <div :key="section.id" :class="{'reading-preview':compact}" class="reading-body" :inert="compact||undefined"><KnowledgeProse :content="compact?section.body.slice(0,1400):section.body" :format="section.format"/></div>
   <details v-if="!compact&&section.afterword" class="reading-afterword"><summary>原文附言</summary><KnowledgeProse :content="section.afterword" :format="section.format"/></details>
   <div v-if="!compact" class="reading-bottom"><RouterLink :to="apiBase==='/user'?'/user/space':`/documents?preview=${section.documentId}`" class="text-button">查看来源文档<AppIcon name="external" :size="14"/></RouterLink></div>
  </template>
  <p v-else class="reading-empty">{{ notes?'暂无关联原文':'暂无关联原文，可在编辑中补充正文。' }}</p>
  <button v-if="compact&&(section||notes)" class="reading-open" @click="emit('read')">展开完整内容<AppIcon name="right" :size="15"/></button>
 </section>
</template>

<style scoped>
.knowledge-reading { min-width:0; }
.reading-label { display:flex; align-items:center; justify-content:space-between; gap:var(--s3); margin:var(--s6) 0 var(--s4); }
.reading-label h3 { font-size:var(--fs-sm); font-weight:500; }
.reading-label .text-button { font-size:var(--fs-xs); }
.reading-source { display:flex; flex-wrap:wrap; align-items:center; gap:var(--s2); color:var(--muted); font-size:var(--fs-xs); margin-bottom:var(--s5); }
.reading-source small { font-size:inherit; margin-left:auto; }
.reading-body { min-width:0; }
.reading-preview { max-height:260px; overflow:hidden; }
.compact .reading-body :deep(.knowledge-prose) { font-size:var(--fs-sm); }
.compact .reading-body :deep(h1),.compact .reading-body :deep(h2),.compact .reading-body :deep(h3),.compact .reading-body :deep(h4) { font-size:var(--fs-base); }
.compact .reading-body :deep(img) { max-height:200px; object-fit:contain; }
.reading-open { display:flex; align-items:center; justify-content:center; gap:var(--s2); width:100%; min-height:40px; border:1px solid var(--border); border-radius:var(--radius-sm); background:var(--surface); color:var(--accent); font-size:var(--fs-sm); margin-top:var(--s3); }
.reading-loading,.reading-empty,.reading-error { color:var(--muted); font-size:var(--fs-sm); padding-block:var(--s4); }
.reading-loading span { display:inline-block; width:6px; height:6px; border-radius:50%; background:var(--accent); margin-right:var(--s2); }
.reading-error .text-button { margin-top:var(--s2); }
.reading-bottom { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:var(--s4); margin-top:var(--s8); padding-top:var(--s4); border-top:1px solid var(--rule); font-size:var(--fs-xs); }
.reading-pages { display:flex; align-items:center; gap:var(--s2); color:var(--muted); }
.reading-pages button { display:grid; place-items:center; width:32px; height:32px; border:0; background:var(--raised); border-radius:var(--radius-sm); }
.reading-pages button:disabled { opacity:.35; cursor:default; }
.reading-pages { font-size:var(--fs-xs); }
.reading-afterword { margin-top:var(--s8); padding-top:var(--s4); border-top:1px solid var(--rule); }
.reading-afterword summary { cursor:pointer; color:var(--muted); font-size:var(--fs-xs); margin-bottom:var(--s4); }
@media(hover:hover) { .reading-open:hover { background:var(--active); } }
</style>
