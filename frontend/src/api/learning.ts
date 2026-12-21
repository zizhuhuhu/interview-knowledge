import { request } from './client'
export type LearningRequest = <T>(path:string, options?:RequestInit)=>Promise<T>

export type LearningOrigin = 'DOCUMENT' | 'REFERENCE' | 'GENERATED'
export type LearningState =
  | 'NOT_GENERATED'
  | 'QUEUED'
  | 'RUNNING'
  | 'READY'
  | 'PARTIAL'
  | 'STALE'
  | 'FAILED'
  | 'UNAVAILABLE'
  | 'AMBIGUOUS'
export type LearningVerification =
  | 'VERIFIED_DOCUMENT'
  | 'VERIFIED_REFERENCE'
  | 'UNVERIFIED'
  | 'REJECTED'
export type LearningPresentation = 'ARTICLE' | 'COMPARISONS'

export interface LearningClaim {
  id: string
  text: string
  origin: LearningOrigin
  verification: LearningVerification
  supportIds: string[]
  contextIds: string[]
  applicableVersions: string[]
}
export interface LearningComparisonRow {
  axis: string
  leftClaimId: string
  rightClaimId: string
  decisionClaimIds: string[]
}
export interface LearningConcept {
  semanticKey: string
  name: string
  knowledgeId?: string | null
}
export interface LearningComparison {
  peer: LearningConcept
  purpose: string
  rows: LearningComparisonRow[]
}
export interface LearningCodeExample {
  language: string
  code: string
  version: string
}
export interface LearningItem {
  id: string
  title: string
  summary: string
  priority: 'CORE' | 'SUPPLEMENTARY'
  order: number
  origins: LearningOrigin[]
  reasonCodes: string[]
  relatedConcepts: LearningConcept[]
  bodyMarkdown: string
  claims: LearningClaim[]
  comparison?: LearningComparison | null
  codeExamples: LearningCodeExample[]
  caveats: string[]
}
export interface LearningDimension {
  id: string
  state: LearningState
  total: number
  items: LearningItem[]
}

/** learning.v1 summary: each dimension is an item list. */
export interface LearningSummaryV1 {
  profileId: string
  knowledgeId: string
  documentId: string | null
  technologyVersion: string
  state: LearningState
  versionId: string | null
  freshness: 'CURRENT' | 'STALE' | 'UNKNOWN'
  schemaVersion: 'learning.v1'
  dimensions: LearningDimension[]
}

export interface LearningComparisonSummary {
  id: string
  peer: string
  priority: 'CORE' | 'SUPPLEMENTARY'
  order: number
}
/** learning.v2 dimension: one article, or the comparison catalogue. */
export interface LearningDimensionV2 {
  id: string
  presentation: LearningPresentation
  state: LearningState
  title: string
  total: number
  sections: number
  entries: LearningComparisonSummary[]
  relatedConcepts?: LearningConcept[]
}

export interface LearningSummaryV2 {
  readingMode?: 'TOPIC'|'BRIEF'
  profileId: string
  knowledgeId: string
  documentId: string | null
  technologyVersion: string
  state: LearningState
  versionId: string | null
  freshness: 'CURRENT' | 'STALE' | 'UNKNOWN'
  schemaVersion: 'learning.v2'
  outlineVersionId: string | null
  dimensions: LearningDimensionV2[]
}

export type LearningSummary = LearningSummaryV1 | LearningSummaryV2

export function isLearningV2(
  value: LearningSummary | null | undefined,
): value is LearningSummaryV2 {
  return !!value && value.schemaVersion === 'learning.v2'
}

export interface LearningArticleSection {
  id: string
  objectiveKey: string
  title: string
  bodyMarkdown: string
  claimIds: string[]
  sourceConceptIds: string[]
  codeExamples: LearningCodeExample[]
}

export interface LearningFollowUp {
  question: string
  answer: string
  claimIds: string[]
}

export interface LearningArticle {
  id: string
  title: string
  interviewAnswer: { text: string; claimIds: string[] }
  sections: LearningArticleSection[]
  followUps: LearningFollowUp[]
  relatedConcepts: LearningConcept[]
  claims: LearningClaim[]
  caveats: string[]
}

export interface LearningComparisonEntry {
  id: string
  peer: LearningConcept
  priority: 'CORE' | 'SUPPLEMENTARY'
  order: number
  purpose: string
  rows: LearningComparisonRow[]
  decisionClaimIds: string[]
  interviewAnswer: { text: string; claimIds: string[] }
  claims: LearningClaim[]
}

export interface LearningJobView {
  id: string
  profileId: string
  knowledgeId: string | null
  status: 'QUEUED' | 'RUNNING' | 'DONE' | 'FAILED'
  attempts: number
  progress: number
  stage: string
  errorCode: string | null
  safeError: string | null
  resultVersionId: string | null
  createdAt: string
}
export interface LearningEvidence {
  id: string
  kind: 'DOCUMENT' | 'REFERENCE'
  document?: { documentId: string; segmentIndex: number; locator: string; quote: string }
  reference?: { snapshotId: string; url: string; title: string; version: string }
}
export interface LearningItemDetail {
  itemId: string
  dimensionId: string
  versionId: string
  item: LearningItem
  evidence: LearningEvidence[]
}

/** learning.v2 dimension payload: a whole article, or the peer entries. */
export interface LearningDimensionDetail {
  versionId: string
  dimensionId: string
  presentation: LearningPresentation
  state: LearningState
  title: string
  article: LearningArticle | null
  items: LearningComparisonEntry[]
  evidence: LearningEvidence[]
}

// request() already prefixes /api/v1; adding it here produced /api/v1/api/v1/...
const base = '/admin'
const client = (requestFn?:LearningRequest) => requestFn ?? request

function query(params: Record<string, string | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value) search.set(key, value)
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export function fetchLearning(
  knowledgeId: string,
  documentId?: string,
  technologyVersion?: string,
  apiBase = base,
  requestFn?:LearningRequest,
): Promise<LearningSummary> {
  return client(requestFn)<LearningSummary>(
    `${apiBase}/knowledge/${encodeURIComponent(knowledgeId)}/learning${query({
      documentId,
      technologyVersion,
    })}`,
  )
}

export function createLearningJob(
  knowledgeId: string,
  documentId?: string,
  technologyVersion?: string,
  apiBase = base,
  requestFn?:LearningRequest,
): Promise<{ jobId: string; profileId: string; reused: boolean; status: string }> {
  return client(requestFn)(`${base}/knowledge/${encodeURIComponent(knowledgeId)}/learning-jobs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ documentId: documentId ?? '', technologyVersion: technologyVersion ?? '' }),
  })
}

export function fetchLearningJob(jobId: string, apiBase = base, requestFn?:LearningRequest): Promise<LearningJobView> {
  return client(requestFn)<LearningJobView>(`${apiBase}/learning-jobs/${encodeURIComponent(jobId)}`)
}

export function fetchLearningItem(
  profileId: string,
  versionId: string,
  itemId: string,
  apiBase = base,
  requestFn?:LearningRequest,
): Promise<LearningItemDetail> {
  return client(requestFn)<LearningItemDetail>(
    `${apiBase}/learning-profiles/${encodeURIComponent(profileId)}/versions/${encodeURIComponent(
      versionId,
    )}/items/${encodeURIComponent(itemId)}`,
  )
}

export function fetchLearningDimension(
  profileId: string,
  versionId: string,
  dimensionId: string,
  apiBase = base,
  requestFn?:LearningRequest,
): Promise<LearningDimensionDetail> {
  return client(requestFn)<LearningDimensionDetail>(
    `${apiBase}/learning-profiles/${encodeURIComponent(profileId)}/versions/${encodeURIComponent(
      versionId,
    )}/dimensions/${encodeURIComponent(dimensionId)}`,
  )
}
