<script setup lang="ts">
import type { ProcessingState } from '../utils/documentProcessing'
defineProps<{ state: ProcessingState }>()
</script>
<template>
 <div class="document-processing" :class="state.tone" aria-live="polite">
  <span class="status-tag" :class="state.tone"><i/>{{ state.label }}</span>
  <small v-if="state.progress!==null" class="document-processing-percent">{{ state.progress }}%</small>
 </div>
</template>
<style scoped>
.document-processing { display:flex; align-items:center; gap:10px; padding-block:3px; color:var(--muted); white-space:nowrap; }
.document-processing.active { color:var(--accent); }
.document-processing.good { color:var(--success,#23825b); }
.document-processing.warning { color:var(--warning); }
.document-processing.bad { color:var(--danger,#b94747); }
.document-processing-percent { font:11px var(--font-mono); }
</style>
