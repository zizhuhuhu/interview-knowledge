<script setup lang="ts">
import { computed } from 'vue'
import type { Knowledge, Relation } from '../stores/admin'
import { documentGraphProjection, type ExplorerNode } from '../utils/graphExplorer'
import ExplorerCanvas from './ExplorerCanvas.vue'
import AppIcon from './AppIcon.vue'

/**
 * Resume knowledge graph — same visual language as the admin document graph
 * (white circles, names inside, labelled relations, deterministic force layout),
 * plus "locate" mode: picking a skill keeps the whole graph on screen, lights the
 * hit nodes and their 1-hop neighbours, dims the rest and flies the camera there.
 */
const props = defineProps<{
  title: string
  knowledge: Knowledge[]
  relations: Relation[]
  /** Nodes the resume directly hit; anything else is 1-hop public context. */
  matchedIds?: string[]
  highlightedIds?: string[]
  activeSkillLabel?: string
}>()

const emit = defineEmits<{
  (e: 'open-node', node: Knowledge): void
  (e: 'clear'): void
}>()

const knowledgeById = computed(() => new Map(props.knowledge.map(item => [item.id, item])))
const matchedSet = computed(() =>
  props.matchedIds?.length ? new Set(props.matchedIds) : new Set(props.knowledge.map(item => item.id))
)

const layout = computed(() => {
  const nodes: ExplorerNode[] = props.knowledge.map(item => ({
    id: item.id,
    name: item.name,
    topic: item.scope || item.topic || '',
    summary: item.summary || '',
  }))
  const projected = documentGraphProjection(nodes, props.relations)
  return {
    nodes: projected.nodes.map(node => ({ ...node, muted: !matchedSet.value.has(node.id) })),
    edges: projected.edges,
  }
})

const matchedCount = computed(() => layout.value.nodes.filter(node => !node.muted).length)
const contextCount = computed(() => layout.value.nodes.length - matchedCount.value)

const focusIds = computed(() => (props.highlightedIds ?? []).filter(id => knowledgeById.value.has(id)))
const neighbourCount = computed(() => {
  const focus = new Set(focusIds.value)
  if (!focus.size) return 0
  const lit = new Set<string>()
  for (const rel of props.relations) {
    if (focus.has(rel.from) && !focus.has(rel.to)) lit.add(rel.to)
    if (focus.has(rel.to) && !focus.has(rel.from)) lit.add(rel.from)
  }
  return lit.size
})

function openNode(id: string) {
  const node = knowledgeById.value.get(id)
  if (node) emit('open-node', node)
}
</script>

<template>
  <div class="resume-graph">
    <ExplorerCanvas
      appearance="graph"
      :nodes="layout.nodes"
      :edges="layout.edges"
      center-id=""
      :focus-ids="focusIds"
      hover-highlight
      instant-activate
      :min-label-scale="0.5"
      @focus="openNode"
      @blank="emit('clear')"
    />

    <div v-if="focusIds.length" class="locate-chip" role="status">
      <AppIcon name="network" :size="14" />
      <span class="locate-text">
        已定位 <strong>{{ activeSkillLabel || '所选技术' }}</strong>
        <small>{{ focusIds.length }} 个命中 · {{ neighbourCount }} 个关联知识</small>
      </span>
      <button type="button" aria-label="取消定位" title="取消定位" @click="emit('clear')">
        <AppIcon name="x" :size="14" />
      </button>
    </div>

    <div class="graph-legend" aria-label="图例">
      <span><i class="dot matched" />简历命中 {{ matchedCount }}</span>
      <span v-if="contextCount"><i class="dot context" />关联知识 {{ contextCount }}</span>
      <span class="legend-hint">点击节点开始学习</span>
    </div>
  </div>
</template>

<style scoped>
.resume-graph {
  position: relative;
  display: flex;
  width: 100%;
  height: 100%;
  min-height: 0;
}
.locate-chip {
  position: absolute;
  top: 14px;
  left: 16px;
  z-index: 3;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-width: calc(100% - 32px);
  padding: 6px 6px 6px 12px;
  border: 1px solid var(--accent);
  border-radius: 999px;
  background: var(--surface);
  color: var(--accent);
  box-shadow: var(--nav-shadow);
  font-size: 13px;
}
.locate-text {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  color: var(--text);
}
.locate-text strong {
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--accent);
  font-weight: 600;
}
.locate-text small {
  color: var(--muted);
  font-size: 12px;
}
.locate-chip button {
  display: grid;
  place-items: center;
  flex: none;
  width: 24px;
  height: 24px;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
}
.locate-chip button:hover {
  background: var(--active);
  color: var(--accent);
}
.graph-legend {
  position: absolute;
  right: 16px;
  bottom: 16px;
  z-index: 3;
  display: inline-flex;
  align-items: center;
  gap: 14px;
  padding: 7px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--text);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.graph-legend span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.legend-hint {
  color: var(--muted);
  padding-left: 12px;
  border-left: 1px solid var(--border);
}
.dot {
  width: 11px;
  height: 11px;
  border-radius: 50%;
  background: var(--surface);
}
.dot.matched {
  border: 1.5px solid var(--control);
  background: var(--active);
}
.resume-graph :deep(.graph-node:not(.context-node):not(.focused) circle) {
  fill: var(--active);
}
.dot.context {
  border: 1.5px dashed var(--border);
}
@media (max-width: 900px) {
  .legend-hint {
    display: none;
  }
}
</style>
