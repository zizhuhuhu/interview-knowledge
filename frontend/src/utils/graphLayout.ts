/**
 * Deterministic force-directed layout for the knowledge graph.
 *
 * Two corrections over the first version:
 *  - nodes that take part in a relation are laid out together, and nodes without
 *    any relation are moved to a separate band below, because mixing them turns
 *    the canvas into a hairball plus random dots;
 *  - parallel relations are collapsed to one drawn line, so 150 relations do not
 *    paint the same edge several times.
 *
 * Positions are seeded on a golden-angle spiral, so the same input always
 * produces the same picture.
 */

export interface GraphNode {
  id: string
  x: number
  y: number
  degree: number
  linked: boolean
}

export interface GraphEdge {
  from: number
  to: number
  path: string
  key: string
}

export interface GraphLayout {
  nodes: GraphNode[]
  edges: GraphEdge[]
  splitY: number | null
}

const WIDTH = 1000
const HEIGHT = 700
const ITERATIONS = 320
const PADDING = 30
const GOLDEN_ANGLE = 2.399963229728653
const LABEL_CELL = 112

function seedPosition(index: number, total: number, width: number, height: number) {
  const angle = (index * GOLDEN_ANGLE) % (Math.PI * 2)
  const radius = Math.min(width, height) * 0.36 * (0.25 + (0.75 * (index + 1)) / total)
  return { x: width / 2 + Math.cos(angle) * radius, y: height / 2 + Math.sin(angle) * radius }
}

/** Force simulation for one group; returns positions in the given frame. */
function simulate(
  count: number,
  pairs: { a: number; b: number }[],
  width: number,
  height: number,
  offsetY: number
): { x: number; y: number }[] {
  const points = new Array<{ x: number; y: number }>(count)
  for (let i = 0; i < count; i++) {
    const seed = seedPosition(i, count, width, height)
    points[i] = { x: seed.x, y: seed.y + offsetY }
  }
  if (count <= 2) return points

  const k = Math.sqrt((width * height) / count)
  let temperature = Math.max(width, height) / 12
  const forceX = new Float64Array(count)
  const forceY = new Float64Array(count)
  const centreY = offsetY + height / 2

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
        const force = Math.min((k * k) / distanceSquared, 20)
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
      const force = Math.min((distance * distance) / k, 20)
      const unitX = (deltaX / distance) * force
      const unitY = (deltaY / distance) * force
      forceX[pair.a] -= unitX
      forceY[pair.a] -= unitY
      forceX[pair.b] += unitX
      forceY[pair.b] += unitY
    }
    for (let i = 0; i < count; i++) {
      forceX[i] += (width / 2 - points[i].x) * 0.02
      forceY[i] += (centreY - points[i].y) * 0.02
      const length = Math.max(Math.hypot(forceX[i], forceY[i]), 0.01)
      const stepSize = Math.min(length, temperature)
      points[i].x += (forceX[i] / length) * stepSize
      points[i].y += (forceY[i] / length) * stepSize
    }
    temperature *= 0.99
  }

  // Fit inside the frame, then guarantee a readable gap.
  let minX = Infinity
  let maxX = -Infinity
  let minY = Infinity
  let maxY = -Infinity
  for (const point of points) {
    minX = Math.min(minX, point.x)
    maxX = Math.max(maxX, point.x)
    minY = Math.min(minY, point.y)
    maxY = Math.max(maxY, point.y)
  }
  const spanX = Math.max(maxX - minX, 1)
  const spanY = Math.max(maxY - minY, 1)
  const scale = Math.min((width - PADDING * 2) / spanX, (height - PADDING * 2) / spanY)
  const offsetX = (width - spanX * scale) / 2
  const fittedY = offsetY + (height - spanY * scale) / 2
  for (const point of points) {
    point.x = offsetX + (point.x - minX) * scale
    point.y = fittedY + (point.y - minY) * scale
  }

  const minDistance = count > 120 ? 16 : count > 40 ? 26 : 46
  for (let pass = 0; pass < 36; pass++) {
    let moved = false
    for (let i = 0; i < count; i++) {
      for (let j = i + 1; j < count; j++) {
        const deltaX = points[j].x - points[i].x
        const deltaY = points[j].y - points[i].y
        const distance = Math.hypot(deltaX, deltaY)
        if (distance >= minDistance) continue
        const push = (minDistance - distance) / 2 + 0.01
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
      point.x = Math.min(width - PADDING / 2, Math.max(PADDING / 2, point.x))
      point.y = Math.min(offsetY + height - PADDING / 2, Math.max(offsetY + PADDING / 2, point.y))
    }
  }
  return points
}

export function layoutGraph(
  ids: string[],
  links: { from: string; to: string }[],
  width = WIDTH,
  height = HEIGHT
): GraphLayout {
  const total = ids.length
  if (!total) return { nodes: [], edges: [], splitY: null }

  const index = new Map(ids.map((id, position) => [id, position]))

  // Collapse parallel relations: one drawn line per unordered pair.
  const unique = new Map<string, { a: number; b: number }>()
  for (const link of links) {
    const a = index.get(link.from)
    const b = index.get(link.to)
    if (a === undefined || b === undefined || a === b) continue
    const key = a < b ? `${a}-${b}` : `${b}-${a}`
    if (!unique.has(key)) unique.set(key, { a, b })
  }
  const pairs = [...unique.values()]

  const degree = new Array<number>(total).fill(0)
  for (const pair of pairs) {
    degree[pair.a] += 1
    degree[pair.b] += 1
  }

  const linkedIds = ids.filter((_, position) => degree[position] > 0)
  const isolatedIds = ids.filter((_, position) => degree[position] === 0)
  const splitY = isolatedIds.length ? Math.round(height * 0.68) : null
  const mainHeight = splitY ? splitY - 14 : height

  const positionById = new Map<string, { x: number; y: number }>()

  if (linkedIds.length) {
    const localIndex = new Map(linkedIds.map((id, position) => [id, position]))
    const localPairs = pairs
      .filter(pair => degree[pair.a] > 0 && degree[pair.b] > 0)
      .map(pair => ({
        a: localIndex.get(ids[pair.a]) as number,
        b: localIndex.get(ids[pair.b]) as number,
      }))
    const points = simulate(linkedIds.length, localPairs, width, mainHeight, 0)
    linkedIds.forEach((id, position) => positionById.set(id, points[position]))
  }

  if (isolatedIds.length) {
    const bandTop = (splitY as number) + 26
    const bandHeight = Math.max(height - bandTop - 10, 40)
    const columns = Math.max(1, Math.floor(width / LABEL_CELL))
    const rows = Math.ceil(isolatedIds.length / columns)
    const cellWidth = width / columns
    const cellHeight = bandHeight / Math.max(rows, 1)
    isolatedIds.forEach((id, position) => {
      const row = Math.floor(position / columns)
      const column = position % columns
      positionById.set(id, {
        x: (column + 0.5) * cellWidth,
        y: bandTop + (row + 0.5) * cellHeight,
      })
    })
  }

  const nodes: GraphNode[] = ids.map((id, position) => {
    const point = positionById.get(id) ?? { x: width / 2, y: height / 2 }
    return {
      id,
      x: Number(point.x.toFixed(2)),
      y: Number(point.y.toFixed(2)),
      degree: degree[position],
      linked: degree[position] > 0,
    }
  })

  const edges: GraphEdge[] = pairs.map((pair, order) => {
    const start = nodes[pair.a]
    const end = nodes[pair.b]
    return {
      from: pair.a,
      to: pair.b,
      key: `${pair.a}-${pair.b}-${order}`,
      path: `M ${start.x.toFixed(1)} ${start.y.toFixed(1)} L ${end.x.toFixed(1)} ${end.y.toFixed(1)}`,
    }
  })

  return { nodes, edges, splitY }
}
