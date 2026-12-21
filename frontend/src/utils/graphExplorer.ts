/** Pure graph projections: document membership is resolved by the route owner. */
export interface ExplorerNode { id: string; name: string; topic: string; summary: string; sourceHighlighted?:boolean }
export interface ExplorerRelation { id: string; from: string; to: string; type: string; explanation: string; presentation?:boolean }
export interface Point { x: number; y: number }
export interface PositionedNode extends ExplorerNode, Point { center: boolean; kind?:'knowledge'|'dimension'|'content'|'topic'; active?:boolean; muted?:boolean; count?:number }
export const relationMeanings: Record<string, string> = {
  // Display terminology only; API and graph storage keep the canonical type codes.
  IS_A: '属于', PART_OF: '组成', USES: '使用', REQUIRES: '依赖', CONTRASTS_WITH: '对比',
}

export function normalizeTopic(value: string): string {
  return (value || '未分类').toLowerCase().replace(/[\s/·,，、()（）]+/g, '')
}

export function graphDegrees(nodes: ExplorerNode[], relations: ExplorerRelation[]) {
  const adjacent = new Map(nodes.map(n => [n.id, new Set<string>()]))
  for (const edge of relations) {
    if (edge.from === edge.to || !adjacent.has(edge.from) || !adjacent.has(edge.to)) continue
    adjacent.get(edge.from)!.add(edge.to)
    adjacent.get(edge.to)!.add(edge.from)
  }
  return new Map([...adjacent].map(([id, targets]) => [id, targets.size]))
}

/** Keep all types and both directions. Paging affects neighbors, never edge semantics. */
export function focusGraph(nodes: ExplorerNode[], relations: ExplorerRelation[], centerId: string, page = 1, type = '') {
  const byId = new Map(nodes.map(n => [n.id, n]))
  const center = byId.get(centerId)
  const edges = relations.filter(r => (!type || r.type === type) && r.from !== r.to && byId.has(r.from) && byId.has(r.to) && (r.from === centerId || r.to === centerId))
  const incoming = new Set(edges.filter(r => r.to === centerId).map(r => r.from))
  const neighbors = [...new Set(edges.map(r => r.from === centerId ? r.to : r.from))]
  // A reciprocal neighbor has one position, with both directed edges retained.
  const left = neighbors.filter(id => incoming.has(id)).sort((a,b) => byId.get(a)!.name.localeCompare(byId.get(b)!.name, 'zh-CN'))
  const right = neighbors.filter(id => !incoming.has(id)).sort((a,b) => byId.get(a)!.name.localeCompare(byId.get(b)!.name, 'zh-CN'))
  const pages = Math.max(1, Math.ceil(Math.max(left.length, right.length) / 4))
  const currentPage = Math.min(pages, Math.max(1, page))
  const offset = (currentPage - 1) * 4
  const visibleLeft = left.slice(offset, offset + 4), visibleRight = right.slice(offset, offset + 4)
  const positions: PositionedNode[] = center ? [{ ...center, x: 520, y: 260, center: true }] : []
  for (const [side, x] of [[visibleLeft, 120], [visibleRight, 920]] as const) {
    side.forEach((id, index) => positions.push({ ...byId.get(id)!, x, y: 260 + (index - (side.length - 1) / 2) * 112, center: false }))
  }
  const shown = new Set(positions.map(n => n.id))
  return { nodes: positions, edges: edges.filter(r => shown.has(r.from) && shown.has(r.to)), totalEdges: edges.length, totalNeighbors: neighbors.length, pages, page: currentPage }
}

/** Radius used by the circular document-graph nodes. */
export function graphNodeRadius(name: string): number {
  const length = [...(name || '')].length
  return Math.max(38, Math.min(54, 30 + length * 2.2))
}

/** A curved edge that clips to circular node boundaries and separates parallel relations. */
export function graphEdgeGeometry(from: Point, to: Point, lane = 0, sourceRadius = 42, targetRadius = 42) {
  const dx = to.x - from.x, dy = to.y - from.y
  const distance = Math.max(1, Math.hypot(dx, dy))
  const ux = dx / distance, uy = dy / distance
  const nx = -uy, ny = ux
  const start = { x: from.x + ux * sourceRadius, y: from.y + uy * sourceRadius }
  const end = { x: to.x - ux * targetRadius, y: to.y - uy * targetRadius }
  const offset = lane * 22
  const c1 = { x: start.x + (end.x - start.x) * .32 + nx * offset, y: start.y + (end.y - start.y) * .32 + ny * offset }
  const c2 = { x: start.x + (end.x - start.x) * .68 + nx * offset, y: start.y + (end.y - start.y) * .68 + ny * offset }
  const x = (start.x + 3 * c1.x + 3 * c2.x + end.x) / 8
  const y = (start.y + 3 * c1.y + 3 * c2.y + end.y) / 8
  return {
    path: 'M ' + start.x + ' ' + start.y + ' C ' + c1.x + ' ' + c1.y + ', ' + c2.x + ' ' + c2.y + ', ' + end.x + ' ' + end.y,
    x: x + nx * (offset ? 5 : 0),
    y: y + ny * (offset ? 5 : -7),
  }
}

interface GraphComponent {
  ids: string[]
  positions: Map<string, Point>
  minX: number
  minY: number
  width: number
  height: number
  area: number
}

function stableHash(value: string): number {
  let hash = 2166136261
  for (const char of value) hash = Math.imul(hash ^ char.charCodeAt(0), 16777619)
  return hash >>> 0
}

/**
 * Lay out each connected component with a deterministic force-directed pass,
 * then pack components apart. This keeps unrelated graph islands separated
 * and reduces node/edge overlap while retaining the original Neo4j topology.
 */
export function documentGraphProjection(
  nodes: ExplorerNode[],
  relations: ExplorerRelation[],
  centerId = '',
): { nodes: PositionedNode[]; edges: ExplorerRelation[]; totalNodes: number; totalEdges: number } {
  const byId = new Map(nodes.map(node => [node.id, node]))
  const edges = relations.filter(edge => edge.from !== edge.to && byId.has(edge.from) && byId.has(edge.to))
  if (!nodes.length) return { nodes: [], edges: [], totalNodes: 0, totalEdges: 0 }

  const adjacency = new Map(nodes.map(node => [node.id, new Set<string>()]))
  for (const edge of edges) {
    adjacency.get(edge.from)!.add(edge.to)
    adjacency.get(edge.to)!.add(edge.from)
  }

  const visited = new Set<string>()
  const components: GraphComponent[] = []
  const orderedRoots = [...nodes].sort((a, b) =>
    (adjacency.get(b.id)!.size - adjacency.get(a.id)!.size) ||
    a.name.localeCompare(b.name, 'zh-CN') || a.id.localeCompare(b.id),
  )

  for (const root of orderedRoots) {
    if (visited.has(root.id)) continue
    const ids: string[] = []
    const queue = [root.id]
    visited.add(root.id)
    while (queue.length) {
      const id = queue.shift()!
      ids.push(id)
      const neighbors = [...adjacency.get(id)!].sort((a, b) => byId.get(a)!.name.localeCompare(byId.get(b)!.name, 'zh-CN'))
      for (const next of neighbors) {
        if (visited.has(next)) continue
        visited.add(next)
        queue.push(next)
      }
    }

    const localEdges: [number, number][] = []
    const index = new Map(ids.map((id, i) => [id, i]))
    const pairs = new Set<string>()
    for (const edge of edges) {
      if (!index.has(edge.from) || !index.has(edge.to)) continue
      const a = index.get(edge.from)!, b = index.get(edge.to)!
      const key = a < b ? String(a) + ':' + b : String(b) + ':' + a
      if (!pairs.has(key)) { pairs.add(key); localEdges.push([a, b]) }
    }

    const count = ids.length
    const positions: Point[] = ids.map((id, i) => {
      const angle = i * 2.399963229728653 + (stableHash(id) % 6283) / 1000
      const radius = count <= 2 ? 54 : 38 + Math.sqrt(i + 1) * 24
      return { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius }
    })

    if (count > 1) {
      const k = Math.max(96, 92 + Math.sqrt(count) * 5)
      const iterations = count > 180 ? 80 : 120
      for (let step = 0; step < iterations; step++) {
        const dxs = new Array<number>(count).fill(0)
        const dys = new Array<number>(count).fill(0)
        for (let i = 0; i < count; i++) {
          for (let j = i + 1; j < count; j++) {
            let dx = positions[i].x - positions[j].x
            let dy = positions[i].y - positions[j].y
            const distance = Math.max(.1, Math.hypot(dx, dy))
            const repulsion = (k * k) / distance + Math.max(0, 104 - distance) * 2.1
            dx /= distance; dy /= distance
            dxs[i] += dx * repulsion; dys[i] += dy * repulsion
            dxs[j] -= dx * repulsion; dys[j] -= dy * repulsion
          }
        }
        for (const [a, b] of localEdges) {
          const dx = positions[a].x - positions[b].x
          const dy = positions[a].y - positions[b].y
          const distance = Math.max(.1, Math.hypot(dx, dy))
          const attraction = (distance * distance / k) * .72
          const fx = dx / distance * attraction, fy = dy / distance * attraction
          dxs[a] -= fx; dys[a] -= fy
          dxs[b] += fx; dys[b] += fy
        }
        const temperature = 18 * (1 - step / iterations) + .6
        for (let i = 0; i < count; i++) {
          dxs[i] -= positions[i].x * .018
          dys[i] -= positions[i].y * .018
          const magnitude = Math.max(.001, Math.hypot(dxs[i], dys[i]))
          const move = Math.min(magnitude, temperature)
          positions[i].x += dxs[i] / magnitude * move
          positions[i].y += dys[i] / magnitude * move
        }
      }
    }

    const radius = 58
    const xs = positions.map(point => point.x), ys = positions.map(point => point.y)
    const minX = Math.min(...xs) - radius, maxX = Math.max(...xs) + radius
    const minY = Math.min(...ys) - radius, maxY = Math.max(...ys) + radius
    const map = new Map<string, Point>()
    ids.forEach((id, i) => map.set(id, positions[i]))
    components.push({
      ids, positions: map, minX, minY,
      width: maxX - minX, height: maxY - minY,
      area: (maxX - minX) * (maxY - minY),
    })
  }

  // Large components first; shelf packing keeps separate components from touching.
  components.sort((a, b) => b.area - a.area || b.ids.length - a.ids.length)
  const totalArea = components.reduce((sum, component) => sum + component.area, 0)
  const targetWidth = Math.max(1120, Math.sqrt(totalArea) * 1.28, ...components.map(component => component.width + 100))
  let cursorX = 0, cursorY = 0, rowHeight = 0
  const finalPositions = new Map<string, Point>()
  for (const component of components) {
    const width = component.width + 110, height = component.height + 110
    if (cursorX > 0 && cursorX + width > targetWidth) {
      cursorX = 0
      cursorY += rowHeight + 90
      rowHeight = 0
    }
    const shiftX = cursorX + 55 - component.minX
    const shiftY = cursorY + 55 - component.minY
    for (const [id, point] of component.positions) {
      finalPositions.set(id, { x: point.x + shiftX, y: point.y + shiftY })
    }
    cursorX += width + 80
    rowHeight = Math.max(rowHeight, height)
  }

  const positioned = nodes.map(node => {
    const point = finalPositions.get(node.id) ?? { x: 0, y: 0 }
    return { ...node, ...point, center: node.id === centerId, kind: 'knowledge' as const }
  })
  return { nodes: positioned, edges, totalNodes: positioned.length, totalEdges: edges.length }
}

/**
 * A compact overview that groups every real knowledge node by its topic.
 * Synthetic topic links bundle cross-topic relations for display only; they
 * never replace or mutate the underlying knowledge graph.
 */
export function topicOverviewProjection(
  nodes: ExplorerNode[],
  relations: ExplorerRelation[],
): {
  nodes: PositionedNode[]
  edges: ExplorerRelation[]
  topicCount: number
  knowledgeCount: number
  relationCount: number
} {
  const groups = new Map<string, { topic: string; nodes: ExplorerNode[] }>()
  for (const node of nodes) {
    const topic = (node.topic || '未分类').trim() || '未分类'
    const key = normalizeTopic(topic)
    const group = groups.get(key)
    if (group) group.nodes.push(node)
    else groups.set(key, { topic, nodes: [node] })
  }

  const ordered = [...groups.entries()].sort(
    (a, b) => b[1].nodes.length - a[1].nodes.length ||
      a[1].topic.localeCompare(b[1].topic, 'zh-CN'),
  )
  const columns = Math.max(1, Math.ceil(Math.sqrt(ordered.length)))
  const rows = Math.ceil(ordered.length / columns)
  const positions = new Map<string, Point>()

  const topicNodes: PositionedNode[] = ordered.map(([key, group], index) => {
    const row = Math.floor(index / columns)
    const rowStart = row * columns
    const rowCount = Math.min(columns, ordered.length - rowStart)
    const column = index - rowStart
    const point = {
      x: (column - (rowCount - 1) / 2) * 360,
      y: (row - (rows - 1) / 2) * 300,
    }
    positions.set(key, point)
    return {
      id: 'topic:' + key,
      name: group.topic,
      topic: group.topic,
      summary: group.nodes.length + ' 个知识点；点击主题可查看组内全部知识节点。',
      count: group.nodes.length,
      ...point,
      center: false,
      kind: 'topic',
    }
  })

  const topicByNode = new Map(nodes.map(node => [
    node.id,
    normalizeTopic(node.topic || '未分类'),
  ]))
  const pairCounts = new Map<string, { left: string; right: string; count: number }>()
  let relationCount = 0
  for (const relation of relations) {
    if (relation.from === relation.to) continue
    const fromTopic = topicByNode.get(relation.from)
    const toTopic = topicByNode.get(relation.to)
    if (!fromTopic || !toTopic || !positions.has(fromTopic) || !positions.has(toTopic)) continue
    relationCount += 1
    if (fromTopic === toTopic) continue
    const [left, right] = [fromTopic, toTopic].sort()
    const key = JSON.stringify([left, right])
    const pair = pairCounts.get(key)
    if (pair) pair.count += 1
    else pairCounts.set(key, { left, right, count: 1 })
  }

  const overviewEdges: ExplorerRelation[] = [...pairCounts.entries()].map(([key, pair]) => ({
    id: 'topic-link:' + key,
    from: 'topic:' + pair.left,
    to: 'topic:' + pair.right,
    type: 'TOPIC_LINK',
    explanation: pair.count + ' 条跨主题知识关系',
    presentation: true,
  }))

  return {
    nodes: topicNodes,
    edges: overviewEdges,
    topicCount: topicNodes.length,
    knowledgeCount: nodes.length,
    relationCount,
  }
}

/** Clips the arrow to the card boundary, with independent lanes and an editable curve offset. */
export function edgeGeometry(from: Point, to: Point, lane = 0, curveOffset: Point = { x: 0, y: 0 }) {
  const sign = to.x >= from.x ? 1 : -1
  const start = { x: from.x + sign * 88, y: from.y + lane * 16 }
  const end = { x: to.x - sign * 94, y: to.y + lane * 16 }
  const bend = Math.max(50, Math.abs(end.x - start.x) * .5)
  const control1 = { x: start.x + sign * bend + curveOffset.x, y: start.y + curveOffset.y }
  const control2 = { x: end.x - sign * bend + curveOffset.x, y: end.y + curveOffset.y }
  const handle = {
    x: (start.x + 3 * control1.x + 3 * control2.x + end.x) / 8,
    y: (start.y + 3 * control1.y + 3 * control2.y + end.y) / 8,
  }
  return {
    path: 'M ' + start.x + ' ' + start.y + ' C ' + control1.x + ' ' + control1.y + ', ' + control2.x + ' ' + control2.y + ', ' + end.x + ' ' + end.y,
    x: handle.x, y: handle.y - 8, handle,
  }
}

export function nodeLabel(name: string, maxWidth = 10): string[] {
  const chars = [...name], lines: string[] = []
  let line = '', width = 0
  for (const char of chars) {
    const next = /[^\x00-\xff]/.test(char) ? 1 : .55
    if (width + next > maxWidth) { lines.push(line); line = ''; width = 0 }
    line += char; width += next
  }
  if (line) lines.push(line)
  if (lines.length > 2) return [lines[0], lines[1].slice(0, -1) + '…']
  return lines
}
