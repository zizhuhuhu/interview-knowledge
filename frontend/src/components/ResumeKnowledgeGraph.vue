<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { CanvasEvent, ComboEvent, Graph, NodeEvent, type GraphData } from '@antv/g6'
import type { Knowledge, Relation } from '../stores/admin'
import AppIcon from './AppIcon.vue'

const props = defineProps<{
  title: string
  knowledge: Knowledge[]
  relations: Relation[]
  highlightedIds?: string[]
  activeSkillLabel?: string
}>()

const emit = defineEmits<{
  (e: 'open-node', node: Knowledge): void
  (e: 'clear'): void
}>()

const RELATION_LABELS: Record<string, string> = {
  IS_A: '属于',
  PART_OF: '组成',
  USES: '使用',
  REQUIRES: '前置依赖',
  CONTRASTS_WITH: '对比',
}

type DomainPalette = {
  main: string
  soft: string
  comboFill: string
  comboStroke: string
}

// High-contrast, Neo4j-Bloom-inspired studio palette harmonized with 知序 tokens.
const PALETTES: DomainPalette[] = [
  { main: '#087e8b', soft: '#d9f0f2', comboFill: 'rgba(8, 126, 139, 0.055)', comboStroke: '#7dbcc3' },
  { main: '#2c6aa0', soft: '#dcebf7', comboFill: 'rgba(44, 106, 160, 0.055)', comboStroke: '#8ab1d4' },
  { main: '#227450', soft: '#dbf0e5', comboFill: 'rgba(34, 116, 80, 0.055)', comboStroke: '#82bfa3' },
  { main: '#b36b16', soft: '#fae9d2', comboFill: 'rgba(179, 107, 22, 0.055)', comboStroke: '#d9ae77' },
  { main: '#5b5699', soft: '#e6e5f7', comboFill: 'rgba(91, 86, 153, 0.055)', comboStroke: '#a29ed1' },
  { main: '#4d6575', soft: '#e3ebf0', comboFill: 'rgba(77, 101, 117, 0.055)', comboStroke: '#96aab8' },
]

const containerRef = ref<HTMLElement | null>(null)
const zoomPercent = ref(100)
const collapsedCombos = ref<Record<string, boolean>>({})

let graph: Graph | null = null
let resizeObserver: ResizeObserver | null = null
let renderGeneration = 0

const isFocused = computed(() => (props.highlightedIds?.length ?? 0) > 0)

const knowledgeById = computed(() => {
  const map = new Map<string, Knowledge>()
  for (const item of props.knowledge) map.set(item.id, item)
  return map
})

const degreeById = computed(() => {
  const counts = new Map<string, number>()
  for (const rel of props.relations) {
    if (!knowledgeById.value.has(rel.from) || !knowledgeById.value.has(rel.to)) continue
    counts.set(rel.from, (counts.get(rel.from) ?? 0) + 1)
    counts.set(rel.to, (counts.get(rel.to) ?? 0) + 1)
  }
  return counts
})

const domainGroups = computed(() => {
  const map = new Map<string, Knowledge[]>()
  for (const item of props.knowledge) {
    const key = (item.scope || item.topic || '其他').trim() || '其他'
    const list = map.get(key)
    if (list) list.push(item)
    else map.set(key, [item])
  }
  const sorted = [...map.entries()].sort((a, b) => b[1].length - a[1].length)
  return sorted.map(([name, items], idx) => ({
    name,
    comboId: `combo:${name}`,
    count: items.length,
    items: [...items].sort(
      (a, b) => (degreeById.value.get(b.id) ?? 0) - (degreeById.value.get(a.id) ?? 0)
    ),
    palette: PALETTES[idx % PALETTES.length]!,
  }))
})

const paletteByDomain = computed(() => {
  const map = new Map<string, DomainPalette>()
  for (const d of domainGroups.value) map.set(d.name, d.palette)
  return map
})

function domainOf(node: Knowledge): string {
  return (node.scope || node.topic || '其他').trim() || '其他'
}

function paletteOf(node: Knowledge): DomainPalette {
  return paletteByDomain.value.get(domainOf(node)) ?? PALETTES[0]!
}

function nodeSize(id: string, isMatchCenter = false): number {
  const deg = degreeById.value.get(id) ?? 0
  const base = isMatchCenter ? 46 : 34
  return Math.min(isMatchCenter ? 60 : 54, base + deg * 4)
}

function initCollapsedDefaults() {
  const total = props.knowledge.length
  const next: Record<string, boolean> = {}
  domainGroups.value.forEach((d, idx) => {
    next[d.comboId] = total > 36 && idx >= 3
  })
  collapsedCombos.value = next
}

/**
 * Place nodes inside one domain combo in a spacious organic ring/hub layout
 * so nodes and their bottom labels NEVER overlap.
 */
function layoutClusterOffsets(items: Knowledge[]): {
  positions: Map<string, { x: number; y: number }>
  width: number
  height: number
} {
  const positions = new Map<string, { x: number; y: number }>()
  const n = items.length
  if (n === 0) return { positions, width: 140, height: 120 }
  if (n === 1) {
    positions.set(items[0]!.id, { x: 0, y: 0 })
    return { positions, width: 160, height: 130 }
  }
  if (n === 2) {
    positions.set(items[0]!.id, { x: -72, y: 0 })
    positions.set(items[1]!.id, { x: 72, y: 0 })
    return { positions, width: 270, height: 140 }
  }
  if (n === 3) {
    positions.set(items[0]!.id, { x: 0, y: -56 })
    positions.set(items[1]!.id, { x: -82, y: 54 })
    positions.set(items[2]!.id, { x: 82, y: 54 })
    return { positions, width: 300, height: 220 }
  }

  // Put the highest-degree hub node in the center, surrounded by well-spaced rings.
  positions.set(items[0]!.id, { x: 0, y: 0 })
  let placed = 1
  let ring = 1
  let maxRadiusX = 0
  let maxRadiusY = 0

  while (placed < n) {
    const remaining = n - placed
    const capacity = ring === 1 ? Math.min(remaining, 7) : Math.min(remaining, 12)
    // Scale radius by node count so adjacent nodes always keep >= 115px separation.
    const rx = Math.max(122 * ring, (capacity * 124) / (2 * Math.PI))
    const ry = Math.max(98 * ring, (capacity * 102) / (2 * Math.PI))
    maxRadiusX = Math.max(maxRadiusX, rx)
    maxRadiusY = Math.max(maxRadiusY, ry)
    const angleOffset = ring % 2 === 1 ? -Math.PI / 2 : -Math.PI / 2 + Math.PI / capacity

    for (let i = 0; i < capacity && placed < n; i++) {
      const angle = angleOffset + (i * 2 * Math.PI) / capacity
      positions.set(items[placed]!.id, {
        x: Math.round(Math.cos(angle) * rx),
        y: Math.round(Math.sin(angle) * ry),
      })
      placed++
    }
    ring++
  }

  return {
    positions,
    width: Math.round(maxRadiusX * 2 + 160),
    height: Math.round(maxRadiusY * 2 + 150),
  }
}

function buildPanoramaData(): GraphData {
  // Compute guaranteed non-overlapping positions for every Combo container & its inner nodes.
  const clusterBoxes = domainGroups.value.map(group => {
    const collapsed = !!collapsedCombos.value[group.comboId]
    if (collapsed) {
      return {
        group,
        collapsed: true,
        positions: new Map(group.items.map(item => [item.id, { x: 0, y: 0 }])),
        width: 150,
        height: 130,
      }
    }
    const local = layoutClusterOffsets(group.items)
    return {
      group,
      collapsed: false,
      positions: local.positions,
      width: local.width,
      height: local.height,
    }
  })

  // Pack combos cleanly into balanced rows (max 3 per row) with clean gutters so default zoom stays large (~85-95%).
  const maxPerRow = clusterBoxes.length <= 2 ? clusterBoxes.length || 1 : clusterBoxes.length <= 4 ? 2 : 3
  const gapX = 56
  const gapY = 56
  const rows: typeof clusterBoxes[] = []
  for (let i = 0; i < clusterBoxes.length; i += maxPerRow) {
    rows.push(clusterBoxes.slice(i, i + maxPerRow))
  }

  const comboOrigin = new Map<string, { cx: number; cy: number }>()
  let cursorY = 0
  for (const row of rows) {
    const rowWidth =
      row.reduce((sum, box) => sum + box.width, 0) + Math.max(0, row.length - 1) * gapX
    const rowHeight = Math.max(...row.map(box => box.height))
    let cursorX = -rowWidth / 2
    for (const box of row) {
      const cx = cursorX + box.width / 2
      const cy = cursorY + rowHeight / 2
      comboOrigin.set(box.group.comboId, { cx, cy })
      cursorX += box.width + gapX
    }
    cursorY += rowHeight + gapY
  }

  const nodes = clusterBoxes.flatMap(box => {
    const origin = comboOrigin.get(box.group.comboId) ?? { cx: 0, cy: 0 }
    return box.group.items.map(item => {
      const offset = box.positions.get(item.id) ?? { x: 0, y: 0 }
      const pal = box.group.palette
      const size = nodeSize(item.id, false)
      return {
        id: item.id,
        combo: box.group.comboId,
        data: {
          name: item.name,
          domain: box.group.name,
          degree: degreeById.value.get(item.id) ?? 0,
        },
        style: {
          x: origin.cx + offset.x,
          y: origin.cy + offset.y,
          size,
          fill: pal.main,
          fillOpacity: 1,
          stroke: '#ffffff',
          strokeOpacity: 1,
          lineWidth: 2.5,
          shadowColor: 'rgba(18, 43, 58, 0.22)',
          shadowBlur: 10,
          shadowOffsetY: 2,
          labelText: item.name,
          labelFill: '#122634',
          labelFillOpacity: 1,
          labelFontSize: 13.5,
          labelFontWeight: 600,
          labelPlacement: 'bottom' as const,
          labelOffsetY: 7,
          labelBackground: true,
          labelBackgroundFill: '#ffffff',
          labelBackgroundOpacity: 0.94,
          labelBackgroundStroke: '#d8e3e9',
          labelBackgroundLineWidth: 1,
          labelBackgroundRadius: 5,
          labelPadding: [2, 7],
        },
      }
    })
  })

  const edges = props.relations
    .filter(rel => knowledgeById.value.has(rel.from) && knowledgeById.value.has(rel.to))
    .map(rel => ({
      id: rel.id,
      source: rel.from,
      target: rel.to,
      data: {
        relLabel: RELATION_LABELS[rel.type] || rel.type,
      },
      style: {
        stroke: '#6c8a98',
        lineWidth: 1.7,
        strokeOpacity: 0.78,
        endArrow: true,
        endArrowSize: 7,
        endArrowFill: '#547382',
        labelText: '',
      },
    }))

  const combos = clusterBoxes.map(box => {
    const d = box.group
    const collapsed = box.collapsed
    const origin = comboOrigin.get(d.comboId) ?? { cx: 0, cy: 0 }
    return {
      id: d.comboId,
      data: { name: d.name, count: d.count },
      style: {
        x: origin.cx,
        y: origin.cy,
        collapsed,
        collapsedSize: 64,
        labelText: `${d.name} (${d.count})`,
        labelPlacement: collapsed ? ('bottom' as const) : ('top' as const),
        labelFill: d.palette.main,
        labelFillOpacity: 1,
        labelFontSize: 14,
        labelFontWeight: 700,
        labelOffsetY: collapsed ? 8 : -8,
        fill: collapsed ? d.palette.main : d.palette.comboFill,
        fillOpacity: 1,
        stroke: collapsed ? '#ffffff' : d.palette.comboStroke,
        strokeOpacity: 1,
        lineWidth: collapsed ? 3 : 1.5,
        lineDash: collapsed ? undefined : [6, 4],
        radius: collapsed ? 32 : 18,
        padding: [34, 28, 30, 28],
      },
    }
  })

  return { nodes, edges, combos }
}

function buildFocusedData(): GraphData {
  const focusSet = new Set(props.highlightedIds ?? [])
  const visibleIds = new Set<string>()
  for (const id of focusSet) {
    if (knowledgeById.value.has(id)) visibleIds.add(id)
  }

  const relevantRels: Relation[] = []
  for (const rel of props.relations) {
    const fromIn = focusSet.has(rel.from)
    const toIn = focusSet.has(rel.to)
    if (!fromIn && !toIn) continue
    if (!knowledgeById.value.has(rel.from) || !knowledgeById.value.has(rel.to)) continue
    relevantRels.push(rel)
    visibleIds.add(rel.from)
    visibleIds.add(rel.to)
  }

  const nodes = [...visibleIds].map(id => {
    const item = knowledgeById.value.get(id)!
    const pal = paletteOf(item)
    const isCenter = focusSet.has(id)
    const size = nodeSize(id, isCenter)
    return {
      id: item.id,
      data: {
        name: item.name,
        domain: domainOf(item),
        isCenter,
      },
      style: {
        size,
        fill: isCenter ? pal.main : pal.soft,
        stroke: isCenter ? '#ffffff' : pal.main,
        lineWidth: isCenter ? 3 : 2,
        halo: isCenter,
        haloStroke: pal.main,
        haloLineWidth: 12,
        haloStrokeOpacity: 0.22,
        shadowColor: 'rgba(18, 43, 58, 0.16)',
        shadowBlur: 10,
        shadowOffsetY: 2,
        labelText: item.name,
        labelFill: '#122634',
        labelFontSize: isCenter ? 13 : 12,
        labelFontWeight: 600,
        labelPlacement: 'bottom' as const,
        labelOffsetY: 8,
        labelBackground: true,
        labelBackgroundFill: 'rgba(255, 255, 255, 0.94)',
        labelBackgroundStroke: isCenter ? pal.main : '#dce5eb',
        labelBackgroundLineWidth: isCenter ? 1 : 0.8,
        labelBackgroundRadius: 4,
        labelPadding: [2, 7],
      },
    }
  })

  const edges = relevantRels.map(rel => {
    const label = RELATION_LABELS[rel.type] || rel.type
    return {
      id: rel.id,
      source: rel.from,
      target: rel.to,
      data: { relLabel: label },
      style: {
        stroke: '#087e8b',
        strokeOpacity: 1,
        lineWidth: 2.4,
        endArrow: true,
        endArrowSize: 9,
        endArrowFill: '#087e8b',
        labelText: label,
        labelFill: '#ffffff',
        labelFillOpacity: 1,
        labelFontSize: 12,
        labelFontWeight: 700,
        labelBackground: true,
        labelBackgroundFill: '#087e8b',
        labelBackgroundOpacity: 1,
        labelBackgroundStroke: '#087e8b',
        labelBackgroundLineWidth: 1,
        labelBackgroundRadius: 10,
        labelPadding: [3, 8],
        labelAutoRotate: false,
      },
    }
  })

  return { nodes, edges }
}

function destroyGraph() {
  if (graph) {
    try {
      graph.destroy()
    } catch {
      // Ignore cleanup errors during rapid teardown.
    }
    graph = null
  }
}

function syncZoomBadge() {
  if (!graph || graph.destroyed) return
  try {
    zoomPercent.value = Math.round(graph.getZoom() * 100)
  } catch {
    // Ignore before initial render completes.
  }
}

async function rebuildGraph() {
  const el = containerRef.value
  if (!el) return
  const gen = ++renderGeneration
  destroyGraph()

  const width = el.clientWidth || 900
  const height = el.clientHeight || 600
  const focused = isFocused.value
  const data = focused ? buildFocusedData() : buildPanoramaData()

  const instance = new Graph({
    container: el,
    width,
    height,
    autoFit: {
      type: 'view',
      options: {
        when: 'always',
        direction: 'both',
      },
    },
    padding: focused ? [64, 72, 64, 72] : [36, 36, 54, 36],
    zoomRange: [0.35, 2.4],
    data,
    node: {
      type: 'circle',
      style: {
        cursor: 'pointer',
      },
      state: {
        active: {
          opacity: 1,
          fillOpacity: 1,
          strokeOpacity: 1,
          stroke: '#ffffff',
          lineWidth: 3.5,
          halo: true,
          haloLineWidth: 18,
          haloStrokeOpacity: 0.36,
          labelOpacity: 1,
          labelFillOpacity: 1,
          labelFill: '#091c29',
          labelFontSize: 14,
          labelFontWeight: 700,
          labelBackgroundOpacity: 1,
          labelBackgroundStroke: '#087e8b',
          labelBackgroundLineWidth: 1.4,
          zIndex: 20,
        },
        inactive: {
          opacity: 1,
          fillOpacity: 0.32,
          strokeOpacity: 0.35,
          labelOpacity: 0.42,
          labelFillOpacity: 0.42,
          labelBackgroundOpacity: 0.4,
        },
      },
    },
    edge: {
      type: 'quadratic',
      style: {
        curveOffset: 28,
      },
      state: {
        active: {
          opacity: 1,
          stroke: '#087e8b',
          strokeOpacity: 1,
          lineWidth: 3,
          endArrow: true,
          endArrowSize: 10,
          endArrowFill: '#087e8b',
          labelText: (d: any) => d.data?.relLabel || '',
          labelFill: '#ffffff',
          labelOpacity: 1,
          labelFillOpacity: 1,
          labelFontSize: 12,
          labelFontWeight: 700,
          labelBackground: true,
          labelBackgroundFill: '#087e8b',
          labelBackgroundOpacity: 1,
          labelBackgroundStroke: '#087e8b',
          labelBackgroundLineWidth: 1,
          labelBackgroundRadius: 10,
          labelPadding: [3, 8],
          zIndex: 18,
        },
        inactive: {
          opacity: 1,
          strokeOpacity: 0.16,
        },
      },
    },
    combo: {
      type: 'rect',
      style: {
        cursor: 'pointer',
      },
      state: {
        active: {
          fillOpacity: 1,
          strokeOpacity: 1,
          labelOpacity: 1,
          halo: false,
        },
        inactive: {
          fillOpacity: 1,
          strokeOpacity: 0.55,
          labelOpacity: 0.65,
        },
      },
    },
    // In Panorama mode, use our guaranteed non-overlapping cluster coordinates directly;
    // in Focused mode, run antv-dagre for clean left-to-right relation hierarchy.
    ...(focused
      ? {
          layout: {
            type: 'antv-dagre',
            rankdir: 'LR',
            nodesep: 68,
            ranksep: 155,
            controlPoints: false,
          },
        }
      : {}),
    behaviors: [
      'drag-canvas',
      'zoom-canvas',
      'drag-element',
      {
        type: 'hover-activate',
        degree: 1,
        state: 'active',
        inactiveState: 'inactive',
        enable: (event: any) => event.targetType === 'node',
      },
    ],
  })

  instance.on(NodeEvent.CLICK, (event: any) => {
    const id = event?.target?.id
    if (!id) return
    const target = knowledgeById.value.get(String(id))
    if (target) emit('open-node', target)
  })

  instance.on(ComboEvent.CLICK, (event: any) => {
    const id = event?.target?.id
    if (!id || focused) return
    void toggleCombo(String(id))
  })

  instance.on(CanvasEvent.CLICK, () => {
    if (focused) emit('clear')
  })

  instance.on('viewport:transform', () => {
    syncZoomBadge()
  })

  graph = instance
  try {
    await instance.render()
    if (gen !== renderGeneration || instance.destroyed) return
    await instance.fitView()
    syncZoomBadge()
  } catch {
    // Guard against teardown races during rapid switching.
  }
}

async function toggleCombo(comboId: string) {
  if (isFocused.value) return
  collapsedCombos.value = {
    ...collapsedCombos.value,
    [comboId]: !collapsedCombos.value[comboId],
  }
  await rebuildGraph()
}

async function zoomBy(delta: number) {
  if (!graph || graph.destroyed) return
  const next = Math.min(2.2, Math.max(0.4, Number((graph.getZoom() + delta).toFixed(2))))
  await graph.zoomTo(next, { duration: 180 })
  syncZoomBadge()
}

async function fitAll() {
  if (!graph || graph.destroyed) return
  await graph.fitView(undefined, { duration: 220 })
  syncZoomBadge()
}

watch(
  () => props.knowledge,
  () => {
    initCollapsedDefaults()
    void rebuildGraph()
  },
  { immediate: true }
)

watch(
  () => (props.highlightedIds ?? []).join(','),
  () => {
    void rebuildGraph()
  }
)

onMounted(() => {
  initCollapsedDefaults()
  void rebuildGraph()
  if (containerRef.value) {
    resizeObserver = new ResizeObserver(() => {
      if (!graph || graph.destroyed || !containerRef.value) return
      const w = containerRef.value.clientWidth
      const h = containerRef.value.clientHeight
      if (w > 0 && h > 0) {
        graph.resize(w, h)
      }
    })
    resizeObserver.observe(containerRef.value)
  }
})

onBeforeUnmount(() => {
  renderGeneration++
  resizeObserver?.disconnect()
  destroyGraph()
})
</script>

<template>
  <div class="resume-g6-shell">
    <div v-if="isFocused" class="focus-banner">
      <button type="button" class="back-panorama-btn" @click="emit('clear')">
        <AppIcon name="left" :size="14" />
        返回知识图谱全景
      </button>
      <span v-if="activeSkillLabel" class="focus-skill-name">{{ activeSkillLabel }}</span>
    </div>

    <div ref="containerRef" class="g6-container" aria-label="简历知识图谱画布" />

    <div class="zoom-controls">
      <button type="button" aria-label="缩小" @click="zoomBy(-0.15)">−</button>
      <span class="zoom-value">{{ zoomPercent }}%</span>
      <button type="button" aria-label="放大" @click="zoomBy(0.15)">+</button>
      <button type="button" aria-label="适应画布" title="适应画布" @click="fitAll">
        <AppIcon name="reset" :size="14" />
      </button>
    </div>

    <div v-if="!isFocused && domainGroups.length" class="domain-legend" aria-label="图谱领域图例">
      <button
        v-for="d in domainGroups"
        :key="d.comboId"
        type="button"
        class="legend-pill"
        :class="{ collapsed: !!collapsedCombos[d.comboId] }"
        :title="collapsedCombos[d.comboId] ? '点击展开该领域' : '点击折叠该领域'"
        @click="toggleCombo(d.comboId)"
      >
        <i class="legend-dot" :style="{ background: d.palette.main }" />
        <span>{{ d.name }}</span>
        <small>{{ d.count }}</small>
      </button>
    </div>
    <div v-else-if="isFocused" class="canvas-hint">
      点击任意圆形节点即可打开知识学习抽屉 · 点击空白处返回全景
    </div>
  </div>
</template>

<style scoped>
.resume-g6-shell {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
  background: #f8fbfc;
}
.g6-container {
  width: 100%;
  height: 100%;
}
.focus-banner {
  position: absolute;
  left: 16px;
  top: 14px;
  z-index: 4;
  display: inline-flex;
  align-items: center;
  gap: 10px;
  max-width: calc(100% - 32px);
}
.back-panorama-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 30px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--surface);
  color: var(--text);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.back-panorama-btn:hover {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--active);
}
.focus-skill-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.zoom-controls {
  position: absolute;
  left: 16px;
  bottom: 16px;
  z-index: 4;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 4px 6px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface);
}
.zoom-controls button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--muted);
  font-size: 15px;
  cursor: pointer;
}
.zoom-controls button:hover {
  background: var(--active);
  color: var(--accent);
}
.zoom-value {
  min-width: 42px;
  text-align: center;
  font-size: 12px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.domain-legend {
  position: absolute;
  right: 16px;
  bottom: 16px;
  z-index: 4;
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
  max-width: calc(100% - 210px);
}
.legend-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 9px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: rgb(255 255 255 / 95%);
  color: var(--text);
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.15s ease, opacity 0.15s ease;
}
.legend-pill:hover {
  border-color: var(--accent);
}
.legend-pill.collapsed {
  opacity: 0.55;
  border-style: dashed;
}
.legend-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex: none;
}
.legend-pill small {
  font-size: 11px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.canvas-hint {
  position: absolute;
  right: 16px;
  bottom: 18px;
  z-index: 4;
  padding: 5px 10px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: rgb(255 255 255 / 94%);
  color: var(--muted);
  font-size: 12px;
  pointer-events: none;
}
</style>
