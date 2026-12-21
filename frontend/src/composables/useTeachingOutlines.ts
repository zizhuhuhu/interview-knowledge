import { shallowRef, watch, type WatchSource } from 'vue'
import { request } from '../api/client'
import type { LearningRequest } from '../api/learning'

export interface OutlineUnit {
  unitId: string
  kind: string
  title: string
  subjectKnowledgeId?: string | null
  detailKnowledgeId?: string | null
  dimensionId?: string | null
  children: OutlineUnit[]
}

export interface TeachingOutline {
  documentId: string
  outlineId: string
  active: boolean
  units: OutlineUnit[]
  memberships: { knowledgeId: string; primaryUnitId: string; role: string; name: string; group?: string }[]
}

export function useTeachingOutlines(documentIds: WatchSource<string>, options:{apiBase?:string;request?:LearningRequest}={}) {
  const apiBase=options.apiBase??'/admin', requestFn=options.request??request
  const outlines = shallowRef<TeachingOutline[]>([])
  const loading = shallowRef(false)
  watch(documentIds, async (key, _, onCleanup) => {
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    outlines.value = []
    const ids = key.split(',').filter(Boolean)
    loading.value = ids.length > 0
    const results = await Promise.all(ids.map(async documentId => {
      try {
        const outline = await requestFn<Omit<TeachingOutline, 'documentId'>>(
          `${apiBase}/documents/${documentId}/learning-outline`,
          { signal: controller.signal },
        )
        return outline.active ? { ...outline, documentId } : null
      } catch {
        return null
      }
    }))
    if (!controller.signal.aborted) {
      outlines.value = results.filter((outline): outline is TeachingOutline => outline !== null)
      loading.value = false
    }
  }, { immediate: true })
  return { outlines, loading }
}

export function subjectHomes(outline: TeachingOutline) {
  const byUnit = new Map<string, OutlineUnit>()
  function visit(unit: OutlineUnit, parentSubject?: OutlineUnit) {
    const subject = unit.kind === 'SUBJECT' ? unit : parentSubject
    if (subject?.subjectKnowledgeId) byUnit.set(unit.unitId, subject)
    unit.children.forEach(child => visit(child, subject))
  }
  outline.units.forEach(unit => visit(unit))
  return new Map(outline.memberships.map(member => [member.knowledgeId, byUnit.get(member.primaryUnitId)]))
}

export function subjectPath(units: OutlineUnit[], knowledgeId: string): OutlineUnit[] {
  for (const unit of units) {
    if (unit.subjectKnowledgeId === knowledgeId || unit.detailKnowledgeId === knowledgeId) return [unit]
    const path = subjectPath(unit.children, knowledgeId)
    if (path.length) return [unit, ...path]
  }
  return []
}
