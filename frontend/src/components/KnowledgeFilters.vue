<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AppIcon from './AppIcon.vue'
const props=withDefaults(defineProps<{context?:'knowledge'|'space';topics?:{value:string;label:string}[];showTags?:boolean;compact?:boolean}>(),{context:'knowledge',showTags:true,compact:false})
const topic=defineModel<string>('topic',{default:''})
const status=defineModel<string>('status',{default:'ALL'})
const highlights=defineModel<boolean>('highlights',{default:false})
const missing=defineModel<boolean>('missing',{default:false})
const draftTopic=ref(topic.value)
const draftHighlights=ref(highlights.value)
const selectedHighlights=computed({
 get:()=>props.context==='space'?draftHighlights.value:highlights.value,
 set:(value:boolean)=>{if(props.context==='space')draftHighlights.value=value;else highlights.value=value}
})
const popoverVisible=ref(false)
watch(popoverVisible,visible=>{if(visible){draftTopic.value=topic.value;draftHighlights.value=highlights.value}})
function clearDraft(){draftTopic.value='';draftHighlights.value=false}
function applyDraft(){topic.value=draftTopic.value;highlights.value=draftHighlights.value;popoverVisible.value=false}
const states=[{value:'ALL',label:'全部知识'},{value:'PUBLISHED',label:'已入库'},{value:'DRAFT',label:'未入库'},{value:'DISABLED',label:'已停用'}]
const active=computed(()=>status.value!=='ALL'||highlights.value||missing.value||!!topic.value)
const statusLabel=computed(()=>states.find(s=>s.value===status.value)?.label)
function reset(){status.value='ALL';highlights.value=false;missing.value=false;topic.value=''}
</script>
<template>
 <div class="knowledge-filters" :class="{compact:props.compact}">
  <el-popover v-model:visible="popoverVisible" trigger="click" placement="bottom-start" :width="304" :show-arrow="false" popper-class="knowledge-filter-popover">
   <template #reference><button class="filter-trigger" :class="{active}" :title="props.context==='space'?'筛选文档知识':'筛选知识'" :aria-label="props.context==='space'?'筛选文档知识':'筛选知识'"><AppIcon name="filter" :size="16"/><template v-if="!props.compact">筛选<AppIcon name="down" :size="14"/></template></button></template>
   <div class="filter-panel" aria-label="知识筛选条件"><div v-if="props.context!=='space'" class="filter-panel-heading"><strong>筛选</strong><button class="text-button" :disabled="!active" @click="reset">重置</button></div><fieldset v-if="props.context==='space'"><legend>主题</legend><el-select v-model="draftTopic" :teleported="false" aria-label="筛选知识主题" placeholder="全部主题" filterable><el-option label="全部主题" value=""/><el-option v-for="item in props.topics" :key="item.value" :label="item.label" :value="item.value"/></el-select></fieldset><fieldset v-else><legend>状态</legend><div class="filter-options"><button v-for="state in states" :key="state.value" :class="{selected:status===state.value}" :aria-pressed="status===state.value" @click="status=state.value">{{ state.label }}</button></div></fieldset><fieldset><legend>标签</legend><div class="filter-options"><button :class="{selected:selectedHighlights}" :aria-pressed="selectedHighlights" @click="selectedHighlights=!selectedHighlights"><AppIcon name="star" :size="13"/>原文重点</button><button v-if="props.context!=='space'" :class="{selected:missing}" :aria-pressed="missing" @click="missing=!missing">缺少来源</button></div></fieldset><div v-if="props.context==='space'" class="filter-panel-footer"><button class="text-button" :disabled="!draftTopic&&!draftHighlights" @click="clearDraft">清空</button><el-button type="primary" @click="applyDraft">查询</el-button></div></div>
  </el-popover>
  <div v-if="active&&props.showTags" class="active-filters" aria-label="已选筛选条件"><el-tag v-if="status!=='ALL'" closable @close="status='ALL'">{{ statusLabel }}</el-tag><el-tag v-if="highlights" closable @close="highlights=false">原文重点</el-tag><el-tag v-if="missing" closable @close="missing=false">缺少来源</el-tag></div>
 </div>
</template>
<style scoped>
.knowledge-filters,.active-filters { display:flex; align-items:center; gap:var(--s2); flex-wrap:wrap; }
.filter-trigger { display:flex; align-items:center; gap:var(--s2); height:36px; padding:0 var(--s3); background:none; border:0; border-radius:var(--radius-sm); font-size:var(--fs-sm); }
.compact .filter-trigger { width:36px; padding:0; justify-content:center; }
.filter-trigger.active { color:var(--accent); }
.filter-trigger:focus-visible,.filter-options button:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
.filter-panel { padding:var(--s1); color:var(--text); }
.filter-panel-footer { display:flex; align-items:center; justify-content:flex-end; gap:var(--s3); margin-top:var(--s4); padding-top:var(--s3); border-top:1px solid var(--rule); }
.filter-panel-footer button { font-size:var(--fs-xs); }
.filter-panel-footer button:disabled { opacity:.4; cursor:default; }
.filter-panel-footer :deep(.el-button) { margin:0; }
.filter-panel-heading { display:flex; justify-content:space-between; align-items:center; padding-bottom:var(--s3); border-bottom:1px solid var(--rule); }
.filter-panel-heading strong { font-size:var(--fs-base); font-weight:500; }
.filter-panel-heading button { font-size:var(--fs-xs); }
.filter-panel-heading button:disabled { opacity:.4; cursor:default; }
fieldset { border:0; padding:0; margin:var(--s4) 0 0; min-width:0; }
legend { padding:0; margin-bottom:var(--s2); color:var(--muted); font-size:var(--fs-xs); }
.filter-options { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:var(--s2); }
.filter-options button { display:flex; align-items:center; justify-content:center; gap:var(--s1); padding:var(--s2) var(--s3); min-height:32px; border:1px solid var(--border); border-radius:var(--radius-sm); background:var(--surface); color:var(--muted); font-size:var(--fs-sm); }
.filter-options button.selected { background:var(--active); color:var(--accent); border-color:var(--accent); }
@media(hover:hover) { .filter-trigger:hover,.filter-options button:hover { border-color:var(--accent); color:var(--accent); } }
</style>
