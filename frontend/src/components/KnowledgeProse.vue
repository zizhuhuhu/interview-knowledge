<script setup lang="ts">
import { computed } from 'vue'
import { renderKnowledgeInline, renderKnowledgeMarkdown } from '../utils/knowledgeMarkdown'
const props = defineProps<{ content:string; format?:'markdown'|'text'; inline?:boolean }>()
const rendered = computed(() => {
  if (props.format === 'text') return ''
  return props.inline ? renderKnowledgeInline(props.content) : renderKnowledgeMarkdown(props.content)
})
</script>

<template>
 <span v-if="inline && format==='text'" class="knowledge-prose-inline plain-prose">{{ content }}</span>
 <span v-else-if="inline" class="knowledge-prose-inline" v-html="rendered"/>
 <div v-else-if="format==='text'" class="knowledge-prose plain-prose">{{ content }}</div>
 <div v-else class="knowledge-prose" v-html="rendered"/>
</template>

<style scoped>
.knowledge-prose { color:var(--text); font-size:var(--fs-base); line-height:1.95; overflow-wrap:anywhere; }
.knowledge-prose-inline { overflow-wrap:anywhere; }
.knowledge-prose-inline :deep(code) { font:0.88em var(--font-mono); background:var(--raised); padding:1px 4px; border-radius:var(--radius-sm); }
.knowledge-prose-inline :deep(.math-block) { display:block; overflow-x:auto; overflow-y:hidden; padding-block:var(--s2); margin-block:var(--s2); }
.knowledge-prose-inline :deep(.katex) { font-size:1.04em; }
.plain-prose { white-space:pre-wrap; }
.knowledge-prose :deep(> :first-child) { margin-top:0; }
.knowledge-prose :deep(p),.knowledge-prose :deep(ul),.knowledge-prose :deep(ol),.knowledge-prose :deep(blockquote) { margin-block:var(--s4); }
.knowledge-prose :deep(h1),.knowledge-prose :deep(h2),.knowledge-prose :deep(h3),.knowledge-prose :deep(h4),.knowledge-prose :deep(h5),.knowledge-prose :deep(h6) { line-height:1.5; margin:var(--s8) 0 var(--s4); font-weight:500; color:var(--text); }
.knowledge-prose :deep(h1),.knowledge-prose :deep(h2) { font-size:var(--fs-xl); }
.knowledge-prose :deep(h3) { font-size:var(--fs-lg); }
.knowledge-prose :deep(h4),.knowledge-prose :deep(h5),.knowledge-prose :deep(h6) { font-size:var(--fs-md); }
.knowledge-prose :deep(ul),.knowledge-prose :deep(ol) { padding-left:var(--s6); }
.knowledge-prose :deep(li + li) { margin-top:var(--s2); }
.knowledge-prose :deep(pre) { overflow-x:auto; overscroll-behavior:contain; padding:var(--s5); margin-block:var(--s5); background:var(--raised); border-radius:var(--radius-sm); line-height:1.7; tab-size:4; }
.knowledge-prose :deep(code) { font:0.88em var(--font-mono); background:var(--raised); padding:2px 4px; border-radius:var(--radius-sm); }
.knowledge-prose :deep(pre code) { white-space:pre; padding:0; background:none; }
.knowledge-prose :deep(blockquote) { padding:var(--s2) var(--s5); margin-inline:0; border-left:2px solid var(--border); color:var(--muted); }
.knowledge-prose :deep(a) { color:var(--accent); text-decoration:underline; text-underline-offset:3px; }
.knowledge-prose :deep(img) { display:block; max-width:100%; height:auto; margin:var(--s5) auto; outline:1px solid oklch(0 0 0 / .1); outline-offset:-1px; }
.knowledge-prose :deep(table) { display:block; max-width:100%; overflow-x:auto; border-collapse:collapse; margin-block:var(--s5); font-size:var(--fs-sm); }
.knowledge-prose :deep(th),.knowledge-prose :deep(td) { border:1px solid var(--border); padding:var(--s2) var(--s3); text-align:left; }
.knowledge-prose :deep(th) { background:var(--raised); font-weight:500; }
.knowledge-prose :deep(hr) { border:0; border-top:1px solid var(--rule); margin-block:var(--s6); }
.knowledge-prose :deep(.math-block) { overflow-x:auto; overflow-y:hidden; overscroll-behavior:contain; padding-block:var(--s2); margin-block:var(--s4); }
.knowledge-prose :deep(.katex-display) { margin:0.25em 0; }
.knowledge-prose :deep(.katex) { font-size:1.05em; }
.knowledge-prose :deep(.hljs-keyword),.knowledge-prose :deep(.hljs-selector-tag),.knowledge-prose :deep(.hljs-built_in) { color:oklch(0.43 0.1 280); }
.knowledge-prose :deep(.hljs-string),.knowledge-prose :deep(.hljs-attr) { color:oklch(0.4 0.09 160); }
.knowledge-prose :deep(.hljs-title),.knowledge-prose :deep(.hljs-type),.knowledge-prose :deep(.hljs-number),.knowledge-prose :deep(.hljs-literal) { color:oklch(0.45 0.1 55); }
.knowledge-prose :deep(.hljs-comment),.knowledge-prose :deep(.hljs-quote) { color:var(--muted); }
</style>
