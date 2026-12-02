<script setup lang="ts">
import { computed, shallowRef } from 'vue'
import type { Knowledge, Relation } from '../stores/admin'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ knowledge: Knowledge[]; relations: Relation[] }>()
const selectedId = shallowRef('')
const locations = [[34,32],[77,29],[67,75],[18,72],[49,53],[85,63],[15,22],[43,85]]
const nodes = computed(() => props.knowledge.filter(k=>k.status==='PUBLISHED').slice(0,8).map((node,index)=>({
  ...node, x:locations[index]![0]!, y:locations[index]![1]!,
})))
const selected = computed(()=>nodes.value.find(node=>node.id===selectedId.value)??nodes.value[0])
const edges = computed(()=>props.relations.flatMap(edge=>{
 const a=nodes.value.find(n=>n.id===edge.from), b=nodes.value.find(n=>n.id===edge.to)
 if(!a||!b||edge.status!=='PUBLISHED')return []
 const x1=a.x*10,y1=a.y*5,x2=b.x*10,y2=b.y*5
 return [{...edge,path:`M ${x1} ${y1} C ${(x1+x2)/2} ${y1}, ${(x1+x2)/2} ${y2}, ${x2} ${y2}`,x:(x1+x2)/2,y:(y1+y2)/2-12}]
}))
const linked = computed(()=>edges.value.filter(e=>e.from===selected.value?.id||e.to===selected.value?.id).map(edge=>({
 ...edge,target:nodes.value.find(n=>n.id===(edge.from===selected.value?.id?edge.to:edge.from))!,
})))
</script>
<template>
 <section class="graph-workspace" aria-label="知识图谱工作区">
  <div class="graph-field">
   <div class="graph-caption"><span class="graph-key"/>已入库<span class="muted">{{ nodes.length }} 节点 · {{ edges.length }} 关系</span></div>
   <div v-if="nodes.length" class="graph-stage">
    <svg class="connection-layer" viewBox="0 0 1000 500" preserveAspectRatio="none" aria-hidden="true"><g v-for="edge in edges" :key="edge.id" :class="{focused:edge.from===selected?.id||edge.to===selected?.id}"><path :d="edge.path"/><text :x="edge.x" :y="edge.y" text-anchor="middle">{{ edge.type }}</text></g></svg>
    <button v-for="node in nodes" :key="node.id" class="entity-node" :class="{selected:selected?.id===node.id,foundation:node.scope==='公共基础'}" :style="{left:node.x+'%',top:node.y+'%'}" :aria-pressed="selected?.id===node.id" :aria-label="`选择${node.name}`" @click="selectedId=node.id"><span class="node-title"><i/><span class="ellipsis">{{ node.name }}</span></span><small>{{ node.topic }}</small></button>
   </div>
   <div v-else class="empty-state"><AppIcon name="network" :size="28"/><h3>暂无已入库知识</h3><RouterLink to="/knowledge" class="text-button">添加知识</RouterLink></div>
   <div class="graph-scale"><span><i/>专业知识</span><span><i class="foundation"/>公共基础</span><span class="grow"/><AppIcon name="network" :size="16"/></div>
  </div>
  <aside class="graph-inspector" v-if="selected" aria-live="polite"><div class="inspector-kicker">{{ selected.scope }}<span>/</span>{{ selected.topic }}</div><h2>{{ selected.name }}</h2><p class="definition">{{ selected.summary }}</p><div class="inspector-section"><h3>关联知识 <span>{{ linked.length }}</span></h3><button v-for="edge in linked" :key="edge.id" class="linked-node" @click="selectedId=edge.target.id"><span>{{ edge.target.name }}</span><small>{{ edge.type }}</small><AppIcon name="right" :size="14"/></button><p v-if="!linked.length" class="muted small">暂无关联</p></div><div class="inspector-bottom"><span class="mono">{{ selected.semanticKey }}</span><RouterLink :to="`/knowledge?edit=${selected.id}`" class="button secondary">编辑知识<AppIcon name="arrow" :size="15"/></RouterLink></div></aside>
 </section>
</template>
