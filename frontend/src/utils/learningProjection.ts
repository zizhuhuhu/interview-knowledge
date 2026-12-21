import type {
  LearningItem,
  LearningConcept,
  LearningSummary,
  LearningSummaryV2,
} from '../api/learning'
import type { ExplorerRelation, PositionedNode } from './graphExplorer'
import type { DimensionNode } from './knowledgeDimensions'

// Local guard: this module is imported by node --test, which cannot resolve the
// value export from api/learning (.ts extension imports are not used here).
function isV2(value: LearningSummary | null): value is LearningSummaryV2 {
  return !!value && value.schemaVersion === 'learning.v2'
}

// Kept local so this module has no runtime import cycle; a unit test asserts it
// stays identical to knowledgeDimensions.
export const LEARNING_DIMENSION_CATALOG = [
  { id: 'basics', name: '基本认识', hint: '定义与分类' },
  { id: 'mechanism', name: '工作原理', hint: '组成与实现' },
  { id: 'practice', name: '应用实践', hint: '场景与用法' },
  { id: 'comparison', name: '对比辨析', hint: '差异与选择' },
  { id: 'prerequisites', name: '前置关联', hint: '理解所需的基础' },
  { id: 'advanced', name: '进阶拓展', hint: '进一步关联' },
] as const

export interface LearningGroup {
  id: string
  name: string
  hint: string
  state: string
  total: number
  /** v1 counts items, v2 counts article sections or comparison peers. */
  unit: string
  items: LearningItem[]
  /** v2 dimensions read as one article and open the drawer directly. */
  article: boolean
  relatedConcepts: LearningConcept[]
}

export const LEARNING_ITEM_PREFIX = 'learning:'

export function learningItemNodeId(versionId: string, itemId: string): string {
  return `${LEARNING_ITEM_PREFIX}${versionId}:${itemId}`
}

export function parseLearningItemNodeId(nodeId: string): { versionId: string; itemId: string } | null {
  if (!nodeId.startsWith(LEARNING_ITEM_PREFIX)) return null
  const rest = nodeId.slice(LEARNING_ITEM_PREFIX.length)
  const split = rest.indexOf(':')
  if (split <= 0) return null
  return { versionId: rest.slice(0, split), itemId: rest.slice(split + 1) }
}

/** Fixed six dimensions, always present, even when the version has no content. */
export function learningGroups(summary: LearningSummary | null): LearningGroup[] {
  if (isV2(summary)) {
    const byId = new Map(summary.dimensions.map(dimension => [dimension.id, dimension]))
    return LEARNING_DIMENSION_CATALOG.map(catalog => {
      const found = byId.get(catalog.id)
      const comparisons = found?.presentation === 'COMPARISONS'
      return {
        id: catalog.id,
        name: catalog.name,
        hint: found?.title || catalog.hint,
        state: found?.state ?? 'NOT_GENERATED',
        total: found ? (comparisons ? found.entries.length : found.sections) : 0,
        unit: comparisons ? '个对象' : '节',
        items: found?.presentation === 'COMPARISONS' ? found.entries.map(entry=>({id:entry.id,title:`与 ${entry.peer} 对比`,summary:'',priority:entry.priority,order:entry.order,origins:[],reasonCodes:[],relatedConcepts:[],bodyMarkdown:'',claims:[],codeExamples:[],caveats:[],comparison:{peer:{name:entry.peer,semanticKey:entry.peer},purpose:'',rows:[]}})) : [],
        article: !comparisons,
        relatedConcepts: found?.relatedConcepts ?? [],
      }
    })
  }
  const byId = new Map((summary?.dimensions ?? []).map(dimension => [dimension.id, dimension]))
  return LEARNING_DIMENSION_CATALOG.map(catalog => {
    const found = byId.get(catalog.id)
    return {
      id: catalog.id,
      name: catalog.name,
      hint: catalog.hint,
      state: found?.state ?? 'NOT_GENERATED',
      total: found?.items.length ?? 0,
      unit: '项',
      items: found?.items ?? [],
      article: false,
      relatedConcepts: [],
    }
  })
}

export function learningItemLabel(item: LearningItem): string {
  if (item.comparison) return `与 ${item.comparison.peer.name} 对比`
  return item.title
}

export function learningProjection(
  center: DimensionNode | undefined,
  summary: LearningSummary | null,
  active: string,
  requestedPage = 1,
): {
  nodes: PositionedNode[]
  edges: ExplorerRelation[]
  groups: LearningGroup[]
  page: number
  pages: number
  total: number
} {
  const groups = learningGroups(summary)
  if (!center) return { nodes: [], edges: [], groups, page: 1, pages: 1, total: 0 }

  const versionId = summary?.versionId ?? ''
  const selected = groups.find(group => group.id === active)
  const itemsPerPage = 4
  const subset = selected?.items ?? []
  const pages = Math.max(1, Math.ceil(subset.length / itemsPerPage))
  const page = Math.max(1, Math.min(pages, requestedPage))
  const items = subset.slice((page - 1) * itemsPerPage, page * itemsPerPage)
  const related = selected?.relatedConcepts.filter(item => item.knowledgeId && item.knowledgeId !== center.id) ?? []
  const centerY = 0
  const dimensionX = 440
  const contentX = 880
  const selectedSlot = Math.max(0, groups.findIndex(group => group.id === active))
  const selectedY = active ? (selectedSlot - (groups.length - 1) / 2) * 112 : centerY
  const nodes: PositionedNode[] = [{ ...center, x: 0, y: centerY, center: true }]
  const edges: ExplorerRelation[] = []
  const connect = (from: string, to: string) =>
    edges.push({
      id: `branch:${from}:${to}`,
      from,
      to,
      type: 'DIMENSION_LINK',
      explanation: '',
      presentation: true,
    })

  // Keep the familiar left-to-right learning map, but give the six branches
  // enough room to use the full graph canvas instead of clustering in its centre.
  for (const [slot, group] of groups.entries()) {
    const id = `dimension:${group.id}`
    nodes.push({
      id,
      name: group.name,
      topic: group.id === 'comparison' && group.total > 0 ? `${group.total} 个对象` : '',
      summary: group.hint,
      x: dimensionX,
      y: (slot - (groups.length - 1) / 2) * 112,
      center: false,
      kind: 'dimension',
      active: group.id === active,
      muted: group.total === 0,
    } as PositionedNode)
    connect(center.id, id)
  }

  items.forEach((item, index) => {
    const id = learningItemNodeId(versionId, item.id)
    nodes.push({
      id,
      name: learningItemLabel(item),
      topic: item.comparison
        ? item.comparison.purpose || '对比辨析'
        : item.priority === 'CORE'
          ? '核心条目'
          : '补充条目',
      summary: item.summary,
      x: contentX,
      y: selectedY + (index - (items.length - 1) / 2) * 112,
      center: false,
      kind: 'content',
    } as PositionedNode)
    connect(`dimension:${active}`, id)
  })
  // Only independently readable, existing concepts become navigation nodes.
  // Article sections remain together in the reader rather than fragmenting the graph.
  if (selected?.article) related.slice(0, 4).forEach((concept, index, entries) => {
    nodes.push({ id: concept.knowledgeId!, name: concept.name, topic: '关联概念 · 点击深入',
      summary: '', x: contentX, y: selectedY + (index - (entries.length - 1) / 2) * 112,
      center: false, kind: 'knowledge' } as PositionedNode)
    connect(`dimension:${active}`, concept.knowledgeId!)
  })

  return { nodes, edges, groups, page, pages, total: selected?.total ?? 0 }
}

