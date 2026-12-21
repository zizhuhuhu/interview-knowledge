<script setup lang="ts">
import type { KnowledgeOutlineGroup } from '../utils/knowledgeStructure'
import AppIcon from './AppIcon.vue'
import SourceHighlightBadge from './SourceHighlightBadge.vue'
const props=withDefaults(defineProps<{group:KnowledgeOutlineGroup;opened:Set<string>;selectedId?:string;documentId?:string;depth?:number;compact?:boolean;summaries?:boolean}>(),{depth:0})
const emit=defineEmits<{toggle:[key:string];select:[id:string];read:[id:string]}>()
</script>
<template>
 <section class="outline-branch" :class="{compact,root:depth===0}" :style="{'--outline-depth':depth}">
  <button class="outline-heading" :aria-expanded="opened.has(group.key)" :title="group.name" @click="emit('toggle',group.key)"><AppIcon :name="opened.has(group.key)?'down':'chevron'" :size="14"/><strong>{{ group.name }}</strong><small>{{ group.items.length }}</small></button>
  <div v-if="opened.has(group.key)">
   <template v-if="group.children.length"><KnowledgeOutlineBranch v-for="child in group.children" :key="child.key" :group="child" :opened="opened" :selected-id="selectedId" :document-id="documentId" :depth="depth+1" :compact="compact" :summaries="summaries" @toggle="emit('toggle',$event)" @select="emit('select',$event)" @read="emit('read',$event)"/></template>
   <div v-else v-for="node in group.items" :key="node.id" class="outline-entry"><button class="outline-knowledge" :class="{selected:node.id===selectedId}" :aria-pressed="node.id===selectedId" :title="node.summary" @click="emit('select',node.id)"><SourceHighlightBadge :knowledge="node" :document-id="documentId" compact/><span class="outline-copy"><span>{{ node.name }}</span><small v-if="summaries">{{ node.summary }}</small></span></button><button class="outline-read" :aria-label="`阅读 ${node.name} 完整内容`" title="阅读全文" @click="emit('read',node.id)"><AppIcon name="external" :size="14"/></button></div>
  </div>
 </section>
</template>
<style scoped>
.outline-branch.root { border-bottom:1px solid var(--rule); }
.outline-heading { display:flex; align-items:center; gap:var(--s2); width:100%; min-height:44px; padding:var(--s2) var(--s3); padding-left:calc(var(--s2) + var(--outline-depth)*16px); background:none; border:0; text-align:left; }
.outline-heading strong { font-weight:500; font-size:var(--fs-sm); line-height:1.5; }
.outline-heading>svg { flex:none; color:var(--muted); }
.outline-heading small { margin-left:auto; color:var(--muted); font:var(--fs-xs) var(--font-mono); }
.outline-branch:not(.root) .outline-heading strong { font-weight:400; color:var(--muted); }
.outline-entry { display:flex; align-items:center; min-width:0; margin-bottom:var(--s1); }
.outline-knowledge { display:flex; align-items:center; gap:var(--s2); flex:1; min-width:0; min-height:40px; padding:var(--s2) var(--s2) var(--s2) calc(var(--s6) + var(--outline-depth)*16px); border:0; background:none; border-radius:var(--radius-sm); text-align:left; }
.outline-knowledge span:last-child { overflow-wrap:anywhere; font-size:var(--fs-sm); line-height:1.5; }
.outline-copy { min-width:0; flex:1; }
.outline-copy>span { display:block; }
.outline-copy>small { display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; margin-top:var(--s1); color:var(--muted); font-size:var(--fs-xs); line-height:1.8; }
.outline-knowledge.selected { background:var(--active); color:var(--accent); }
.outline-read { display:grid; place-items:center; width:28px; height:32px; flex:none; color:var(--accent); background:none; border:0; border-radius:var(--radius-sm); }
.outline-heading:focus-visible,.outline-knowledge:focus-visible,.outline-read:focus-visible { outline:2px solid var(--accent); outline-offset:-2px; }
.compact .outline-heading { min-height:40px; }
.compact .outline-knowledge { min-height:36px; }
@media(hover:hover) { .outline-heading:hover,.outline-knowledge:not(.selected):hover { background:var(--raised); } .outline-read { opacity:0; } .outline-entry:hover .outline-read,.outline-entry:focus-within .outline-read { opacity:1; } .outline-read:hover { background:var(--active); } }
</style>
