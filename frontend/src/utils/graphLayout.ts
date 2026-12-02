/**
 * Deterministic force-directed layout for the knowledge graph.
 *
 * The previous graph used eight hard-coded percentage slots, which cannot show
 * a whole document. This runs a Fruchterman-Reingold style simulation: repulsion
 * between every pair, attraction along edges, a weak pull to the centre so
 * unconnected nodes do not drift to a corner, and a final overlap-separation
 * pass. Positions are seeded on a golden-angle spiral, so the result is stable
 * across renders and equal for the same input.
 */

export interface GraphNode {
  id: string
  x: number
  y: number
  degree: number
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
}

const WIDTH = 1000
const HEIGHT = 700
const ITERATIONS = 360
const PADDING = 32
const GOLDEN_ANGLE = 2.399963229728653

function seedPosition(index: number, total: number, width: number, height: number) {
  const angle = (index * GOLDEN_ANGLE) % (Math.PI * 2)
  const radius = Math.min(width, height) * 0.36 * (0.25 + (0.75 * (index + 1)) / total)
  return { x: width / 2 + Math.cos(angle) * radius, y: height / 2 + Math.sin(angle) * radius }
}

export function layoutGraph(
  ids: string[],
  links: { from: string; to: string }[],
  width = WIDTH,
  height = HEIGHT
): GraphLayout {
  const total = ids.length
  if (!total) return { nodes: [], edges: [] }

  const index = new Map(ids.map((id, position) => [id, position]))
  const xs = new Array<number>(total)
  const ys = new Array<number>(total)
  const degree = new Array<number>(total).fill(0)

  for (let i = 0; i < total; i++) {
    const seed = seedPosition(i, total, width, height)
    xs[i] = seed.x
    ys[i] = seed.y
  }

  const edges: { a: number; b: number }[] = []
  for (const link of links) {
    const a = index.get(link.from)
    const b = index.get(link.to)
    if (a === undefined || b === undefined || a === b) continue
    edges.push({ a, b })
    degree[a] += 1
    degree[b] += 1
  }

  const k = Math.sqrt((width * height) / total)
  let temperature = width / 9
  const forceX = new Float64Array(total)
  const forceY = new Float64Array(total)

  for (let step = 0; step < ITERATIONS; step++) {
    forceX.fill(0)
    forceY.fill(0)

    for (let i = 0; i < total; i++) {
      for (let j = i + 1; j < total; j++) {
        let deltaX = xs[i] - xs[j]
        let deltaY = ys[i] - ys[j]
        let distanceSquared = deltaX * deltaX + deltaY * deltaY
        if (distanceSquared < 0.01) {
          deltaX = 0.5 * (i - j || 1)
          deltaY = 0.5
          distanceSquared = deltaX * deltaX + deltaY * deltaY
        }
        const force = Math.min((k * k) / distanceSquared, 24)
        forceX[i] += deltaX * force
        forceY[i] += deltaY * force
        forceX[j] -= deltaX * force
        forceY[j] -= deltaY * force
      }
    }

    for (const edge of edges) {
      const deltaX = xs[edge.a] - xs[edge.b]
      const deltaY = ys[edge.a] - ys[edge.b]
      const distance = Math.max(Math.hypot(deltaX, deltaY), 0.01)
      const force = Math.min((distance * distance) / k, 24)
      const unitX = (deltaX / distance) * force
      const unitY = (deltaY / distance) * force
      forceX[edge.a] -= unitX
      forceY[edge.a] -= unitY
      forceX[edge.b] += unitX
      forceY[edge.b] += unitY
    }

    for (let i = 0; i < total; i++) {
      // Soft gravity keeps isolated nodes inside the frame instead of cornering.
      forceX[i] += (width / 2 - xs[i]) * 0.015
      forceY[i] += (height / 2 - ys[i]) * 0.015
      const length = Math.max(Math.hypot(forceX[i], forceY[i]), 0.01)
      const stepSize = Math.min(length, temperature)
      xs[i] += (forceX[i] / length) * stepSize
      ys[i] += (forceY[i] / length) * stepSize
    }
    temperature *= 0.99
  }

  // Fit the cloud into the frame instead of clamping it into a corner.
  let minX = Infinity
  let maxX = -Infinity
  let minY = Infinity
  let maxY = -Infinity
  for (let i = 0; i < total; i++) {
    minX = Math.min(minX, xs[i])
    maxX = Math.max(maxX, xs[i])
    minY = Math.min(minY, ys[i])
    maxY = Math.max(maxY, ys[i])
  }
  const spanX = Math.max(maxX - minX, 1)
  const spanY = Math.max(maxY - minY, 1)
  const scale = Math.min((width - PADDING * 2) / spanX, (height - PADDING * 2) / spanY)
  const offsetX = (width - spanX * scale) / 2
  const offsetY = (height - spanY * scale) / 2
  for (let i = 0; i < total; i++) {
    xs[i] = offsetX + (xs[i] - minX) * scale
    ys[i] = offsetY + (ys[i] - minY) * scale
  }

  // Guarantee a readable gap even when the simulation leaves nodes on top of
  // each other (small graphs tend to collapse).
  const minDistance = total > 120 ? 15 : 34
  for (let pass = 0; pass < 40; pass++) {
    let moved = false
    for (let i = 0; i < total; i++) {
      for (let j = i + 1; j < total; j++) {
        const deltaX = xs[j] - xs[i]
        const deltaY = ys[j] - ys[i]
        const distance = Math.hypot(deltaX, deltaY)
        if (distance >= minDistance) continue
        const push = (minDistance - distance) / 2 + 0.01
        const unitX = distance < 0.01 ? 1 : deltaX / distance
        const unitY = distance < 0.01 ? 0 : deltaY / distance
        xs[i] -= unitX * push
        ys[i] -= unitY * push
        xs[j] += unitX * push
        ys[j] += unitY * push
        moved = true
      }
    }
    if (!moved) break
    for (let i = 0; i < total; i++) {
      xs[i] = Math.min(width - PADDING / 2, Math.max(PADDING / 2, xs[i]))
      ys[i] = Math.min(height - PADDING / 2, Math.max(PADDING / 2, ys[i]))
    }
  }

  const nodes: GraphNode[] = ids.map((id, position) => ({
    id,
    x: Number(xs[position].toFixed(2)),
    y: Number(ys[position].toFixed(2)),
    degree: degree[position],
  }))

  const drawn: GraphEdge[] = edges.map((edge, order) => {
    const start = nodes[edge.a]
    const end = nodes[edge.b]
    const deltaX = end.x - start.x
    const deltaY = end.y - start.y
    const length = Math.max(Math.hypot(deltaX, deltaY), 0.01)
    const bow = 16
    const controlX = (start.x + end.x) / 2 - (deltaY / length) * bow
    const controlY = (start.y + end.y) / 2 + (deltaX / length) * bow
    return {
      from: edge.a,
      to: edge.b,
      key: `${edge.a}-${edge.b}-${order}`,
      path: `M ${start.x.toFixed(1)} ${start.y.toFixed(1)} Q ${controlX.toFixed(1)} ${controlY.toFixed(1)} ${end.x.toFixed(1)} ${end.y.toFixed(1)}`,
    }
  })

  return { nodes, edges: drawn }
}
