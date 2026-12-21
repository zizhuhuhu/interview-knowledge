import type { LearningProgress } from './documentProcessing'

export interface LearningBatchSnapshot {
  ids: string[]
  progress?: LearningProgress
}

// Accept the previous ids-only cache format, but never invent a 0% result.
export function restoreLearningBatch(raw: string | null): LearningBatchSnapshot | undefined {
  try {
    const value = JSON.parse(raw ?? 'null')
    const ids = Array.isArray(value) ? value : value?.ids
    if (!Array.isArray(ids) || !ids.length || !ids.every(id => typeof id === 'string' && id)) return
    const unique: string[] = [...new Set<string>(ids)]
    const p = value?.progress
    const valid = p && Number.isInteger(p.done) && Number.isInteger(p.failed) &&
      p.done >= 0 && p.failed >= 0 && p.total === unique.length &&
      p.done + p.failed <= p.total && p.complete === (p.done + p.failed === p.total)
    return { ids: unique, ...(valid ? { progress: { done:p.done, failed:p.failed, total:p.total, complete:p.complete } } : {}) }
  } catch { return undefined }
}

type Job = { id: string; status: string }
type JobPage<T> = { items: T[]; total: number }

// Count task identities, never rows: pages can overlap while the queue changes.
export async function documentLearningProgress<T extends Job>(
  ids: string[],
  fetchPage: (page: number) => Promise<JobPage<T>>,
) {
  const wanted = new Set(ids)
  const jobs = new Map<string, T>()
  let page = 1, total = 1
  while ((page - 1) * 100 < total && jobs.size < wanted.size) {
    const result = await fetchPage(page++)
    total = result.total
    for (const job of result.items) if (wanted.has(job.id)) jobs.set(job.id, job)
  }
  const values = [...jobs.values()]
  const done = values.filter(job => job.status === 'DONE').length
  const failed = values.filter(job => job.status === 'FAILED').length
  return { done, failed, total: wanted.size, complete: wanted.size > 0 && done + failed === wanted.size }
}

/** One latest job per knowledge point, not the history of all attempts. */
export function latestLearningProgress(jobs: Job[]): LearningProgress {
  const done=jobs.filter(job=>job.status==='DONE').length
  const failed=jobs.filter(job=>job.status==='FAILED').length
  return {done,failed,total:jobs.length,complete:done+failed===jobs.length}
}
