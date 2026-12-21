<script setup lang="ts">
import { computed } from 'vue'
import { sourceHighlights, type HighlightedKnowledge } from '../utils/sourceHighlights'
import AppIcon from './AppIcon.vue'
const props = defineProps<{ knowledge:HighlightedKnowledge; documentId?:string; compact?:boolean }>()
const marks = computed(()=>sourceHighlights(props.knowledge,props.documentId))
const label = computed(()=>`原文重点：${marks.value.map(m=>`${m.documentName} · ${m.heading}（${m.locator}）`).join('；')}`)
</script>

<template><span v-if="marks.length" class="source-highlight" :class="{compact}" role="img" :aria-label="label" :title="label"><AppIcon name="star" :size="compact?15:14"/><span v-if="!compact" aria-hidden="true">原文重点</span></span></template>

<style scoped>
.source-highlight { display:inline-flex; align-items:center; gap:var(--s1); flex:none; vertical-align:middle; color:var(--warning); font-size:var(--fs-xs); white-space:nowrap; }
.source-highlight :deep(svg) { fill:currentColor; }
.source-highlight:not(.compact) { background:var(--warning-bg); padding:var(--s1) var(--s2); border-radius:var(--radius-sm); }
</style>
