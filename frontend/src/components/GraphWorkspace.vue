<script setup lang="ts">
import { computed, ref, shallowRef } from 'vue'
import type { Knowledge, Relation } from '../stores/admin'
import { layoutGraph } from '../utils/graphLayout'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ knowledge: Knowledge[]; relations: Relation[] }>()
const selectedId = shallowRef('')

const layout = computed(() =>
  layoutGraph(
    props.knowledge.map(item => item.id),
    props.relations.map(item => ({ from: item.from, to: item.to }))
  )
)
const nodeById = computed(() => new Map(props.knowledge.map(item => [item.id, item])))
const indexOf = computed(() => new Map(props.knowledge.map((item, position) => [position, item])))
const selected = computed(() => props.knowledge.find(item => item.id === selectedId.value) ?? null)
const linked = computed(() => {
  const result: { edge: Relation; target: Knowledge }[] = []
  if (!selected.value) return result
  const current = selected.value.id
  for (const edge of props.relations) {
    if (edge.from !== current && edge.to !== current) continue
    const target = nodeById.value.get(edge.from === current ? edge.to : edge.from)
    if (target) result.push({ edge, target })
  }
  return result
})
const focusedIds = computed(() => {
  const ids = new Set<string>()
  if (!selected.value) return ids
  ids.add(selected.value.id)
  for (const item of linked.value) ids.add(item.target.id)
  return ids
})

const zoom = ref(1)
const pan = ref({ x: 0, y: 0 })
const stage = ref<HTMLElement>()
const dragging = ref(false)
let dragStart = { x: 0, y: 0, panX: 0, panY: 0, moved: false }

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value))
}
function zoomAt(factor: number, clientX?: number, clientY?: number) {
  const next = clamp(zoom.value * factor, 0.35, 6)
  const ratio = next / zoom.value
  const box = stage.value?.getBoundingClientRect()
  const originX = clientX != null && box ? clientX - box.left : (box?.width ?? 0) / 2
  const originY = clientY != null && box ? clientY - box.top : (box?.height ?? 0) / 2
  pan.value = {
    x: originX - (originX - pan.value.x) * ratio,
    y: originY - (originY - pan.value.y) * ratio,
  }
  zoom.value = next
}
function onWheel(event: WheelEvent) {
  zoomAt(Math.exp(-event.deltaY * 0.0015), event.clientX, event.clientY)
}
function resetView() {
  zoom.value = 1
  pan.value = { x: 0, y: 0 }
}
function onPointerDown(event: PointerEvent) {
  if (event.button !== 0) return
  dragging.value = true
  dragStart = { x: event.clientX, y: event.clientY, panX: pan.value.x, panY: pan.value.y, moved: false }
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}
function onPointerMove(event: PointerEvent) {
  if (!dragging.value) return
  const deltaX = event.clientX - dragStart.x
  const deltaY = event.clientY - dragStart.y
  if (Math.abs(deltaX) + Math.abs(deltaY) > 4) dragStart.moved = true
  pan.value = { x: dragStart.panX + deltaX, y: dragStart.panY + deltaY }
}
function onPointerUp(event: PointerEvent) {
  dragging.value = false
  ;(event.currentTarget as HTMLElement).releasePointerCapture?.(event.pointerId)
}
function selectNode(id: string) {
  if (dragStart.moved) return
  selectedId.value = selectedId.value === id ? '' : id
}
function isFocusedEdge(from: number, to: number) {
  if (!selected.value) return false
  const current = selected.value.id
  const start = layout.value.nodes[from]?.id
  const end = layout.value.nodes[to]?.id
  return start === current || end === current
}
function radius(degree: number) {
  return 4 + Math.min(degree, 12) * 0.7
}
const showLabels = computed(() => props.knowledge.length <= 40 || zoom.value >= 1.4)
const zoomLabel = computed(() => `${Math.round(zoom.value * 100)}%`)
</script>
<template>
 <section class="graph-workspace" aria-label="知识图谱工作区">
  <div class="graph-field">
   <div class="graph-caption"><span class="graph-key"/>已入库<span class="muted">{{ knowledge.length }} 知识 · {{ layout.edges.length }} 关系</span><span class="graph-hint">滚轮缩放 · 拖动平移</span></div>
   <div v-if="knowledge.length" ref="stage" class="graph-stage" :class="{dragging}" @wheel.prevent="onWheel" @pointerdown="onPointerDown" @pointermove="onPointerMove" @pointerup="onPointerUp" @pointercancel="onPointerUp">
    <svg class="graph-canvas" viewBox="0 0 1000 700" preserveAspectRatio="xMidYMid meet" :style="{transform:`translate(${pan.x}px, ${pan.y}px) scale(${zoom})`}">
     <g class="graph-edges"><path v-for="edge in layout.edges" :key="edge.key" :d="edge.path" :class="{focused:isFocusedEdge(edge.from,edge.to)}"/></g>
     <g class="graph-nodes">
      <g v-for="(node, position) in layout.nodes" :key="node.id" class="graph-node" :class="{selected:selectedId===node.id,dim:focusedIds.size>0&&!focusedIds.has(node.id)}" :transform="`translate(${node.x} ${node.y})`" role="button" tabindex="0" :aria-label="`选择${indexOf.get(position)?.name??''}`" @click="selectNode(node.id)" @keydown.enter.prevent="selectNode(node.id)">
       <circle :r="radius(node.degree)" :class="{foundation:indexOf.get(position)?.scope==='公共基础'}"/>
       <text v-if="showLabels||focusedIds.has(node.id)" class="graph-label" :y="radius(node.degree)+12" text-anchor="middle">{{ indexOf.get(position)?.name }}</text>
      </g>
     </g>
    </svg>
    <div class="graph-controls">
     <button type="button" aria-label="放大" @click="zoomAt(1.25)">+</button>
     <button type="button" aria-label="缩小" @click="zoomAt(0.8)">−</button>
     <button type="button" class="graph-reset" aria-label="重置视图" @click="resetView">重置</button>
     <span class="graph-zoom">{{ zoomLabel }}</span>
    </div>
   </div>
   <div v-else class="empty-state"><AppIcon name="network" :size="28"/><h3>暂无已入库知识</h3><RouterLink to="/documents" class="text-button">去确认候选</RouterLink></div>
  </div>
  <aside class="graph-inspector" v-if="selected" aria-live="polite"><div class="inspector-kicker">{{ selected.scope }}<span>/</span>{{ selected.topic||'未分类' }}</div><h2>{{ selected.name }}</h2><p class="definition">{{ selected.summary }}</p><div class="inspector-section"><h3>关联知识 <span>{{ linked.length }}</span></h3><button v-for="item in linked" :key="item.edge.id" class="linked-node" @click="selectNode(item.target.id)"><span>{{ item.target.name }}</span><small>{{ item.edge.type }}</small><AppIcon name="right" :size="14"/></button><p v-if="!linked.length" class="muted small">暂无关联</p></div><div class="inspector-bottom"><span class="mono">{{ selected.semanticKey }}</span><RouterLink :to="`/knowledge?edit=${selected.id}`" class="button secondary">编辑知识<AppIcon name="arrow" :size="15"/></RouterLink></div></aside>
 </section>
</template>
