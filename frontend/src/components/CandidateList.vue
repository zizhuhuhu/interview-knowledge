<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue'
import type { Candidate } from '../stores/admin'
import { relationMeanings } from '../utils/graphExplorer'
const props = defineProps<{ candidates: Candidate[]; busy: boolean; selectable?: boolean }>()
const emit = defineEmits<{
  approve: [candidate: Candidate]
  reject: [candidate: Candidate]
  'approve-selected': [ids: string[]]
}>()
const pageSize = 8
const group = shallowRef('CONCEPT')
const page = shallowRef(1)
const selection = shallowRef(new Set<string>())
const groups = computed(() => [
  { id: 'CONCEPT', name: '知识点', count: props.candidates.filter(candidate => candidate.kind === 'CONCEPT').length },
  { id: 'RELATION', name: '原文关系', count: props.candidates.filter(candidate => candidate.kind === 'RELATION').length },
])
const items = computed(() => props.selectable
  ? props.candidates
  : props.candidates.filter(candidate => candidate.kind === group.value))
const rows = computed(() => items.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const pageSelected = computed(() => rows.value.length > 0 && rows.value.every(item => selection.value.has(item.id)))

function select(ids: string[], checked: boolean) {
  const next = new Set(selection.value)
  for (const id of ids) {
    if (checked) next.add(id)
    else next.delete(id)
  }
  selection.value = next
}

watch(group, () => { page.value = 1 })
watch(() => props.candidates, () => {
  if (!props.selectable && !items.value.length) {
    group.value = groups.value.find(tab => tab.count > 0)?.id ?? 'CONCEPT'
  }
  page.value = Math.min(page.value, Math.max(1, Math.ceil(items.value.length / pageSize)))
  const available = new Set(props.candidates.map(item => item.id))
  selection.value = new Set([...selection.value].filter(id => available.has(id)))
}, { immediate: true })
</script>
<template>
 <div v-if="selectable" class="candidate-actions">
  <el-button size="small" :disabled="busy || !rows.length" @click="select(rows.map(item => item.id), !pageSelected)">{{ pageSelected ? '取消本页选择' : '选中本页' }}</el-button>
  <el-button type="primary" size="small" :disabled="busy || !selection.size" @click="emit('approve-selected', [...selection])">确认所选（{{ selection.size }}）</el-button>
 </div>
 <div v-else class="candidate-tabs" aria-label="候选分类"><button v-for="tab in groups" :key="tab.id" :class="{selected:group===tab.id}" :aria-pressed="group===tab.id" @click="group=tab.id">{{ tab.name }}<span>{{ tab.count }}</span></button></div>
 <p v-if="!selectable&&!items.length" class="muted small">当前分类没有原文候选。</p>
 <article v-for="item in rows" :key="item.id" class="candidate-entry">
  <div class="candidate-head">
   <label v-if="selectable" class="candidate-select">
    <input type="checkbox" :checked="selection.has(item.id)" :disabled="busy" @change="select([item.id], ($event.target as HTMLInputElement).checked)">
    <strong>{{ item.name }}</strong>
   </label>
   <strong v-else>{{ item.name }}</strong>
   <template v-if="item.kind==='CONCEPT'"><span v-if="item.importance>=.75" class="candidate-score core">核心</span><span class="candidate-flag" :class="{known:item.matched}">{{ item.matched?'已有节点':'新建' }}</span></template><span v-else class="candidate-flag" :class="{expanded:item.origin==='EXPAND'}">{{ relationMeanings[item.payload.type]??item.payload.type }}<template v-if="item.origin==='EXPAND'"> · {{ item.payload.bridge?'补充':item.level+' 层' }}</template></span>
  </div>
  <p v-if="item.kind==='CONCEPT'&&item.payload.topic" class="muted small">{{ item.payload.sectionPath || item.payload.topic }}</p>
  <p class="candidate-summary">{{ item.kind==='CONCEPT'?item.payload.summary:item.payload.explanation }}</p>
  <details v-if="item.evidence.length" class="candidate-evidence"><summary>{{ selectable ? '查看相关原文' : '查看依据' }}<span v-if="item.evidence[0]?.locator"> · {{ item.evidence[0]?.locator }}</span></summary><blockquote v-for="(evidence,index) in item.evidence" :key="index" class="candidate-quote"><small>{{ evidence.locator }}</small>{{ evidence.quote }}</blockquote></details>
  <div class="candidate-row-actions"><button class="text-button" :disabled="busy" @click="emit('approve',item)">确认</button><button class="text-button muted" :disabled="busy" @click="emit('reject',item)">驳回</button></div>
 </article>
 <div v-if="items.length>pageSize" class="collection-pagination"><span class="muted small">{{ items.length }} 项</span><el-pagination v-model:current-page="page" :page-size="pageSize" :total="items.length" layout="prev, pager, next"/></div>
</template>
<style scoped>
.candidate-tabs { display:flex; flex-wrap:wrap; gap:var(--s2); border-bottom:1px solid var(--border); margin-bottom:var(--s4); }
.candidate-tabs button { display:flex; align-items:center; gap:var(--s2); border:0; border-bottom:2px solid transparent; background:none; padding:var(--s3) var(--s2); color:var(--muted); font-size:var(--fs-sm); }
.candidate-tabs button.selected { border-bottom-color:var(--accent); color:var(--accent); }
.candidate-tabs span { font:var(--fs-xs) var(--font-mono); }
.candidate-select { display:flex; align-items:center; gap:var(--s2); cursor:pointer; }
.candidate-select input { width:16px; height:16px; margin:0; flex:none; accent-color:var(--accent); }
.candidate-evidence { margin-top:var(--s2); font-size:var(--fs-xs); color:var(--muted); }
.candidate-evidence summary { min-height:30px; }
</style>
