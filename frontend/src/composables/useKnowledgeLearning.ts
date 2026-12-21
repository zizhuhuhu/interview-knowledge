import { computed, onScopeDispose, shallowRef } from 'vue'
import {
  createLearningJob,
  fetchLearning,
  fetchLearningJob,
  type LearningSummary,
  type LearningRequest,
} from '../api/learning'

/** Loads and polls learning content, ignoring responses for an outdated centre. */
export function useKnowledgeLearning(options:{apiBase?:string;request?:LearningRequest}={}) {
  const apiBase=options.apiBase??'/admin', requestFn=options.request
  const summary = shallowRef<LearningSummary | null>(null)
  const loading = shallowRef(false)
  const error = shallowRef('')
  const generating = shallowRef(false)
  const stage = shallowRef('')
  let sequence = 0
  let timer: number | undefined
  let cancelDelay: (() => void) | undefined
  let activeKey = ''

  const state = computed(() => summary.value?.state ?? '')

  function stopPolling() {
    if (timer !== undefined) {
      clearTimeout(timer)
      timer = undefined
    }
    cancelDelay?.()
    cancelDelay = undefined
  }

  const key = (knowledgeId: string, documentId?: string, version?: string) =>
    `${knowledgeId}|${documentId ?? ''}|${version ?? ''}`

  async function load(
    knowledgeId: string,
    documentId?: string,
    technologyVersion?: string,
    force = false,
  ): Promise<LearningSummary | null> {
    setContext(key(knowledgeId, documentId, technologyVersion))
    if (!knowledgeId || generating.value || (!force && summary.value)) return summary.value
    const current = sequence
    const data = await read(knowledgeId, documentId, technologyVersion, current)
    if (current === sequence && !generating.value &&
        (data?.state === 'QUEUED' || data?.state === 'RUNNING')) {
      generating.value = true
      void followQueuedContent(knowledgeId, documentId, technologyVersion, current, data)
    }
    return data
  }

  function setContext(next: string) {
    if (next !== activeKey) {
      reset()
      activeKey = next
    }
  }

  async function read(
    knowledgeId: string,
    documentId: string | undefined,
    technologyVersion: string | undefined,
    current: number,
    showLoading = true,
  ) {
    if (showLoading) loading.value = true
    error.value = ''
    try {
      const data = await fetchLearning(knowledgeId, documentId, technologyVersion, apiBase, requestFn)
      // A response for a previous centre must never overwrite the current one.
      if (current !== sequence) return null
      summary.value = data
      return data
    } catch (caught) {
      if (current !== sequence) return null
      summary.value = null
      error.value = caught instanceof Error ? caught.message : '学习内容加载失败'
      return null
    } finally {
      if (showLoading && current === sequence) loading.value = false
    }
  }

  function waitForPoll(delay: number) {
    return new Promise<void>(resolve => {
      cancelDelay = resolve
      timer = window.setTimeout(() => {
        timer = undefined
        cancelDelay = undefined
        resolve()
      }, delay)
    })
  }

  async function followQueuedContent(
    knowledgeId: string,
    documentId: string | undefined,
    technologyVersion: string | undefined,
    current: number,
    initial: LearningSummary,
  ) {
    let data: LearningSummary | null = initial
    try {
      while (current === sequence && (data?.state === 'QUEUED' || data?.state === 'RUNNING')) {
        stage.value = data.state === 'QUEUED' ? '排队中' : '生成中'
        await waitForPoll(2500)
        if (current !== sequence) return
        data = await read(knowledgeId, documentId, technologyVersion, current, false)
      }
    } finally {
      if (current === sequence) {
        generating.value = false
        stage.value = ''
      }
    }
  }

  async function generate(
    knowledgeId: string,
    documentId?: string,
    technologyVersion?: string,
  ): Promise<void> {
    if (!knowledgeId) return
    setContext(key(knowledgeId, documentId, technologyVersion))
    if (generating.value) return
    generating.value = true
    error.value = ''
    stage.value = '排队中'
    const current = ++sequence
    loading.value = false
    try {
      const created = await createLearningJob(knowledgeId, documentId, technologyVersion, apiBase, requestFn)
      let delay = 1200
      while (current === sequence) {
        await waitForPoll(delay)
        if (current !== sequence) return
        const job = await fetchLearningJob(created.jobId, apiBase, requestFn)
        if (current !== sequence) return
        if (job.status === 'DONE' || job.status === 'FAILED') {
          await read(knowledgeId, documentId, technologyVersion, current)
          if (current === sequence && job.status === 'FAILED') {
            error.value = job.safeError || '学习内容生成失败，请稍后重试'
          }
          return
        }
        stage.value = job.status === 'RUNNING' ? `生成中 ${job.progress}%` : '排队中'
        delay = Math.min(5000, 1500 + job.attempts * 600)
      }
    } catch (caught) {
      if (current === sequence) error.value = caught instanceof Error ? caught.message : '生成请求失败'
    } finally {
      if (current === sequence) {
        generating.value = false
        stage.value = ''
      }
    }
  }

  function reset() {
    stopPolling()
    sequence += 1
    activeKey = ''
    summary.value = null
    loading.value = false
    error.value = ''
    stage.value = ''
    generating.value = false
  }

  onScopeDispose(reset)

  return { summary, loading, error, generating, stage, state, load, generate, reset }
}
