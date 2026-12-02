/**
 * Deterministic, topic-grouped layout for the knowledge graph.
 *
 * A single force layout over ~150 nodes turns into a hairball: edges cross
 * between unrelated subjects and labels pile up. Knowledge already carries a
 * topic, so the canvas is divided into one cell per topic, each cell is laid out
 * on its own, and relations that cross cells are hidden until the reader selects
 * a node. Nodes with no relation at all get their own band at the bottom.
 */

export interface GraphNode {
  id: string
  x: number
  y: number
  degree: number
  linked: boolean
  cluster: number
}

export interface GraphEdge {
  from: number
  to: number
  path: string
  key: string
  internal: boolean
}

export interface GraphCluster {
  index: number
  name: string
  x: number
  y: number
  width: number
  height: number
  count: number
}

export interface GraphLayout {
  nodes: GraphNode[]
  edges: GraphEdge[]
  clusters: GraphCluster[]
  splitY: number | null
}

const WIDTH = 1000
const HEIGHT = 700
const ITERATIONS = 240
const GOLDEN_ANGLE = 2.399963229728653
const MAX_CLUSTERS = 14
const ISOLATED_CELL = 112

interface Box {
  x: number
  y: number
  width: number
  height: number
}

export function normalizeGroup(value: string): string {
  return (value || '')
    .toLowerCase()
    .replace(/[\s/·,，、()（）]+/g, '')
    .trim()
}

function seedPosition(index: number, total: number, box: Box) {
  const angle = (index * GOLDEN_ANGLE) % (Math.PI * 2)
  const radius = Math.min(box.width, box.height) * 0.34 * (0.3 + (0.7 * (index + 1)) / total)
  return {
    x: box.x + box.width / 2 + Math.cos(angle) * radius,
    y: box.y + box.height / 2 + Math.sin(angle) * radius,
  }
}

function simulate(count: number, pairs: { a: number; b: number }[], box: Box) {
  const points = new Array<{ x: number; y: number }>(count)
  for (let i = 0; i < count; i++) points[i] = seedPosition(i, count, box)
  if (count <= 1) return points

  const k = Math.sqrt((box.width * box.height) / count)
  let temperature = Math.max(box.width, box.height) / 10
  const forceX = new Float64Array(count)
  const forceY = new Float64Array(count)
  const centreX = box.x + box.width / 2
  const centreY = box.y + box.height / 2
  const pad = 18

  for (let step = 0; step < ITERATIONS; step++) {
    forceX.fill(0)
    forceY.fill(0)
    for (let i = 0; i < count; i++) {
      for (let j = i + 1; j < count; j++) {
        let deltaX = points[i].x - points[j].x
        let deltaY = points[i].y - points[j].y
        let distanceSquared = deltaX * deltaX + deltaY * deltaY
        if (distanceSquared < 0.01) {
          deltaX = 0.5 * (i - j || 1)
          deltaY = 0.5
          distanceSquared = deltaX * deltaX + deltaY * deltaY
        }
        const force = Math.min((k * k) / distanceSquared, 16)
        forceX[i] += deltaX * force
        forceY[i] += deltaY * force
        forceX[j] -= deltaX * force
        forceY[j] -= deltaY * force
      }
    }
    for (const pair of pairs) {
      const deltaX = points[pair.a].x - points[pair.b].x
      const deltaY = points[pair.a].y - points[pair.b].y
      const distance = Math.max(Math.hypot(deltaX, deltaY), 0.01)
      const force = Math.min((distance * distance) / k, 16)
      const unitX = (deltaX / distance) * force
      const unitY = (deltaY / distance) * force
      forceX[pair.a] -= unitX
      forceY[pair.a] -= unitY
      forceX[pair.b] += unitX
      forceY[pair.b] += unitY
    }
    for (let i = 0; i < count; i++) {
      forceX[i] += (centreX - points[i].x) * 0.03
      forceY[i] += (centreY - points[i].y) * 0.03
      const length = Math.max(Math.hypot(forceX[i], forceY[i]), 0.01)
      const stepSize = Math.min(length, temperature)
      points[i].x += (forceX[i] / length) * stepSize
      points[i].y += (forceY[i] / length) * stepSize
      points[i].x = Math.min(box.x + box.width - pad, Math.max(box.x + pad, points[i].x))
      points[i].y = Math.min(box.y + box.height - pad, Math.max(box.y + pad, points[i].y))
    }
    temperature *= 0.99
  }

  const minGap = count > 12 ? 20 : 26
  for (let pass = 0; pass < 24; pass++) {
    let moved = false
    for (let i = 0; i < count; i++) {
      for (let j = i + 1; j < count; j++) {
        const deltaX = points[j].x - points[i].x
        const deltaY = points[j].y - points[i].y
        const distance = Math.hypot(deltaX, deltaY)
        if (distance >= minGap) continue
        const push = (minGap - distance) / 2 + 0.01
        const unitX = distance < 0.01 ? 1 : deltaX / distance
        const unitY = distance < 0.01 ? 0 : deltaY / distance
        points[i].x -= unitX * push
        points[i].y -= unitY * push
        points[j].x += unitX * push
        points[j].y += unitY * push
        moved = true
      }
    }
    if (!moved) break
    for (const point of points) {
      point.x = Math.min(box.x + box.width - pad, Math.max(box.x + pad, point.x))
      point.y = Math.min(box.y + box.height - pad, Math.max(box.y + pad, point.y))
    }
  }
  return points
}

/** Split a box into cells whose area follows each group's size. */
function treemap(
  items: { key: number; weight: number }[],
  box: Box,
  out: Map<number, Box>
): void {
  if (!items.length) return
  if (items.length === 1) {
    out.set(items[0].key, box)
    return
  }
  const total = items.reduce((sum, item) => sum + item.weight, 0)
  let accumulated = 0
  let split = 1
  for (let i = 0; i < items.length - 1; i++) {
    accumulated += items[i].weight
    split = i + 1
    if (accumulated >= total / 2) break
  }
  const first = items.slice(0, split)
  const second = items.slice(split)
  const firstWeight = first.reduce((sum, item) => sum + item.weight, 0)
  const ratio = firstWeight / total
  if (box.width >= box.height) {
    const width = box.width * ratio
    treemap(first, { ...box, width }, out)
    treemap(second, { x: box.x + width, y: box.y, width: box.width - width, height: box.height }, out)
  } else {
    const height = box.height * ratio
    treemap(first, { ...box, height }, out)
    treemap(second, { x: box.x, y: box.y + height, width: box.width, height: box.height - height }, out)
  }
}

export function layoutGraph(
  input: { id: string; group: string }[],
  links: { from: string; to: string }[],
  width = WIDTH,
  height = HEIGHT
): GraphLayout {
  const total = input.length
  if (!total) return { nodes: [], edges: [], clusters: [], splitY: null }

  const index = new Map(input.map((node, position) => [node.id, position]))
  const unique = new Map<string, { a: number; b: number }>()
  for (const link of links) {
    const a = index.get(link.from)
    const b = index.get(link.to)
    if (a === undefined || b === undefined || a === b) continue
    unique.set(a < b ? `${a}-${b}` : `${b}-${a}`, { a, b })
  }
  const pairs = [...unique.values()]
  const degree = new Array<number>(total).fill(0)
  for (const pair of pairs) {
    degree[pair.a] += 1
    degree[pair.b] += 1
  }

  const linkedIndices = input.map((_, position) => position).filter(i => degree[i] > 0)
  const isolatedIndices = input.map((_, position) => position).filter(i => degree[i] === 0)
  const splitY = isolatedIndices.length ? Math.round(height * 0.78) : null
  const mainHeight = splitY ? splitY - 16 : height

  // Group connected nodes by topic, keeping the biggest groups distinct.
  const groupKey = (position: number) => normalizeGroup(input[position].group) || '未分组'
  const counts = new Map<string, number>()
  const display = new Map<string, string>()
  for (const position of linkedIndices) {
    const key = groupKey(position)
    counts.set(key, (counts.get(key) ?? 0) + 1)
    const label = (input[position].group || '未分组').trim()
    const current = display.get(key)
    if (!current || label.length < current.length) display.set(key, label)
  }
  const ordered = [...counts.entries()].sort((a, b) => b[1] - a[1])
  const kept = ordered.slice(0, MAX_CLUSTERS).map(([key]) => key)
  const hasOther = ordered.length > kept.length
  const clusterKeys = hasOther ? [...kept, '其他'] : kept
  const clusterOf = new Map<string, number>()
  clusterKeys.forEach((key, position) => clusterOf.set(key, position))
  if (hasOther) display.set('其他', '其他')

  const members = new Map<number, number[]>()
  for (const position of linkedIndices) {
    const key = groupKey(position)
    const cluster = clusterOf.get(key) ?? clusterOf.get('其他') ?? 0
    const bucket = members.get(cluster)
    if (bucket) bucket.push(position)
    else members.set(cluster, [position])
  }

  const active = clusterKeys
    .map((key, position) => ({ key, position }))
    .filter(item => members.has(item.position))

  const cells = new Map<number, Box>()
  treemap(
    active.map(item => ({
      key: item.position,
      weight: Math.max((members.get(item.position) ?? []).length, 1),
    })),
    { x: 0, y: 0, width, height: mainHeight },
    cells
  )

  const positionById = new Map<number, { x: number; y: number }>()
  const clusters: GraphCluster[] = []

  active.forEach(item => {
    const cell = cells.get(item.position) ?? { x: 0, y: 0, width, height: mainHeight }
    const box: Box = {
      x: cell.x + 6,
      y: cell.y + 20,
      width: Math.max(cell.width - 12, 40),
      height: Math.max(cell.height - 26, 40),
    }
    const cluster = members.get(item.position) ?? []
    const localIndex = new Map(cluster.map((position, offset) => [position, offset]))
    const internalPairs = pairs
      .filter(pair => localIndex.has(pair.a) && localIndex.has(pair.b))
      .map(pair => ({
        a: localIndex.get(pair.a) as number,
        b: localIndex.get(pair.b) as number,
      }))
    const points = simulate(cluster.length, internalPairs, box)
    cluster.forEach((position, offset) => positionById.set(position, points[offset]))
    clusters.push({
      index: item.position,
      name: display.get(item.key) ?? item.key,
      x: cell.x,
      y: cell.y,
      width: cell.width,
      height: cell.height,
      count: cluster.length,
    })
  })

  if (isolatedIndices.length) {
    const bandTop = (splitY as number) + 24
    const bandHeight = Math.max(height - bandTop - 8, 40)
    const gridColumns = Math.max(1, Math.floor(width / ISOLATED_CELL))
    const gridRows = Math.ceil(isolatedIndices.length / gridColumns)
    const cellWidthI = width / gridColumns
    const cellHeightI = bandHeight / Math.max(gridRows, 1)
    isolatedIndices.forEach((position, offset) => {
      const row = Math.floor(offset / gridColumns)
      const column = offset % gridColumns
      positionById.set(position, {
        x: (column + 0.5) * cellWidthI,
        y: bandTop + (row + 0.5) * cellHeightI,
      })
    })
  }

  const nodes: GraphNode[] = input.map((node, position) => {
    const point = positionById.get(position) ?? { x: width / 2, y: height / 2 }
    return {
      id: node.id,
      x: Number(point.x.toFixed(2)),
      y: Number(point.y.toFixed(2)),
      degree: degree[position],
      linked: degree[position] > 0,
      cluster:
        degree[position] > 0
          ? (clusterOf.get(groupKey(position)) ?? clusterOf.get('其他') ?? -1)
          : -1,
    }
  })

  const edges: GraphEdge[] = pairs.map((pair, order) => {
    const start = nodes[pair.a]
    const end = nodes[pair.b]
    return {
      from: pair.a,
      to: pair.b,
      key: `${pair.a}-${pair.b}-${order}`,
      internal: start.cluster >= 0 && start.cluster === end.cluster,
      path: `M ${start.x.toFixed(1)} ${start.y.toFixed(1)} L ${end.x.toFixed(1)} ${end.y.toFixed(1)}`,
    }
  })

  return { nodes, edges, clusters, splitY }
}
