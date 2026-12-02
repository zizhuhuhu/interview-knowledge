<script setup lang="ts">
import { computed, ref, shallowRef } from 'vue'
import type { Knowledge, Relation } from '../stores/admin'
import { layoutGraph } from '../utils/graphLayout'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ knowledge: Knowledge[]; relations: Relation[] }>()
const selectedId = shallowRef('')

const layout = computed(() =>
  layoutGraph(
    props.knowledge.map(item => ({ id: item.id, group: item.topic || item.scope || '' })),
    props.relations.map(item => ({ from: item.from, to: item.to }))
  )
)
const nodeById = computed(() => new Map(props.knowledge.map(item => [item.id, item])))
const indexOf = computed(() => new Map(props.knowledge.map((item, position) => [position, item])))
const linkedCount = computed(() => layout.value.nodes.filter(node => node.linked).length)
const isolatedCount = computed(() => layout.value.nodes.length - linkedCount.value)
const internalEdges = computed(() => layout.value.edges.filter(edge => edge.internal))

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

// Zoom and pan are applied to an SVG group, so nodes stay vector-crisp.
const scale = ref(1)
const translate = ref({ x: 0, y: 0 })
const svg = ref<SVGSVGElement>()
const dragging = ref(false)
let dragStart = { clientX: 0, clientY: 0, origin: { x: 0, y: 0 }, moved: false }
let dragAnchor = { x: 0, y: 0 }

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value))
}
function clientToUser(clientX: number, clientY: number) {
  const element = svg.value
  if (!element) return { x: clientX, y: clientY }
  const matrix = element.getScreenCTM()
  if (!matrix) return { x: clientX, y: clientY }
  const point = element.createSVGPoint()
  point.x = clientX
  point.y = clientY
  const mapped = point.matrixTransform(matrix.inverse())
  return { x: mapped.x, y: mapped.y }
}
function zoomAt(factor: number, clientX?: number, clientY?: number) {
  const next = clamp(scale.value * factor, 0.6, 9)
  const ratio = next / scale.value
  const anchor =
    clientX !== undefined && clientY !== undefined
      ? clientToUser(clientX, clientY)
      : { x: 500, y: 350 }
  translate.value = {
    x: anchor.x - (anchor.x - translate.value.x) * ratio,
    y: anchor.y - (anchor.y - translate.value.y) * ratio,
  }
  scale.value = next
}
function onWheel(event: WheelEvent) {
  zoomAt(Math.exp(-event.deltaY * 0.0012), event.clientX, event.clientY)
}
function resetView() {
  scale.value = 1
  translate.value = { x: 0, y: 0 }
}
function onPointerDown(event: PointerEvent) {
  if (event.button !== 0) return
  dragAnchor = clientToUser(event.clientX, event.clientY)
  dragStart = {
    clientX: event.clientX,
    clientY: event.clientY,
    origin: { ...translate.value },
    moved: false,
  }
  dragging.value = true
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}
function onPointerMove(event: PointerEvent) {
  if (!dragging.value) return
  if (
    Math.abs(event.clientX - dragStart.clientX) + Math.abs(event.clientY - dragStart.clientY) >
    4
  ) {
    dragStart.moved = true
  }
  const current = clientToUser(event.clientX, event.clientY)
  translate.value = {
    x: dragStart.origin.x + (current.x - dragAnchor.x),
    y: dragStart.origin.y + (current.y - dragAnchor.y),
  }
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
  return layout.value.nodes[from]?.id === current || layout.value.nodes[to]?.id === current
}
// Cross-topic relations are the main source of visual noise; show them only for
// the node the reader is inspecting.
const crossEdges = computed(() =>
  selected.value
    ? layout.value.edges.filter(edge => !edge.internal && isFocusedEdge(edge.from, edge.to))
    : []
)
function radius(degree: number) {
  return 3.5 + Math.min(degree, 14) * 0.6
}
const showAllLabels = computed(() => linkedCount.value <= 25 || scale.value >= 2.2)
const zoomLabel = computed(() => `${Math.round(scale.value * 100)}%`)
</script>
<template>
 <section class="graph-workspace" aria-label="知识图谱工作区">
  <div class="graph-field">
   <div class="graph-caption"><span class="graph-key"/>按主题分组<span class="muted">{{ knowledge.length }} 知识 · {{ relations.length }} 关系 · {{ layout.clusters.length }} 组 · {{ isolatedCount }} 未关联</span><span class="graph-hint">滚轮缩放 · 拖动平移 · 点节点看关联</span></div>
   <div v-if="knowledge.length" class="graph-stage" :class="{dragging}" @wheel.prevent="onWheel" @pointerdown="onPointerDown" @pointermove="onPointerMove" @pointerup="onPointerUp" @pointercancel="onPointerUp">
    <svg ref="svg" class="graph-canvas" viewBox="0 0 1000 700" preserveAspectRatio="xMidYMid meet">
     <g :transform="`translate(${translate.x} ${translate.y}) scale(${scale})`">
      <g class="graph-clusters"><g v-for="cell in layout.clusters" :key="cell.index"><rect :x="cell.x+5" :y="cell.y+4" :width="cell.width-10" :height="cell.height-8" rx="10"/><text :x="cell.x+14" :y="cell.y+18">{{ cell.name }}<tspan dx="6" class="graph-cluster-count">{{ cell.count }}</tspan></text></g></g>
      <g class="graph-edges"><path v-for="edge in internalEdges" :key="edge.key" :d="edge.path" :class="{focused:isFocusedEdge(edge.from,edge.to)}"/><path v-for="edge in crossEdges" :key="`x-${edge.key}`" class="cross" :d="edge.path"/></g>
      <g v-if="layout.splitY!==null" class="graph-divider"><line :x1="0" :y1="layout.splitY" :x2="1000" :y2="layout.splitY"/><text :x="14" :y="layout.splitY-10">未关联知识点 {{ isolatedCount }}</text></g>
      <g class="graph-nodes">
       <g v-for="(node, position) in layout.nodes" :key="node.id" class="graph-node" :class="{selected:selectedId===node.id,dim:focusedIds.size>0&&!focusedIds.has(node.id),isolated:!node.linked}" :transform="`translate(${node.x} ${node.y})`" role="button" tabindex="0" :aria-label="`选择${indexOf.get(position)?.name??''}`" @click="selectNode(node.id)" @keydown.enter.prevent="selectNode(node.id)">
        <circle :r="node.linked?radius(node.degree):3.2" :class="{foundation:indexOf.get(position)?.scope==='公共基础'}"/>
        <text v-if="showAllLabels||focusedIds.has(node.id)||node.degree>=8||!node.linked" class="graph-label" :y="(node.linked?radius(node.degree):3.2)+11" text-anchor="middle">{{ indexOf.get(position)?.name }}</text>
       </g>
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
