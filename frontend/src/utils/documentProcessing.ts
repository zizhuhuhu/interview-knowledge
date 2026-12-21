import type { DocumentTask } from '../stores/admin'

export interface LearningProgress {
  done: number; failed: number; total: number; complete: boolean
}
export interface ProcessingState {
  label: string; tone: 'neutral' | 'active' | 'good' | 'warning' | 'bad'
  progress: number | null; busy: boolean
}
const percent = (value: number) => Math.max(0, Math.min(100, Math.round(value)))
export function documentProcessing(doc: DocumentTask, learning?: LearningProgress, submitting = false): ProcessingState {
  if (submitting) return { label: '提交中', tone: 'active', progress: null, busy: true }
  if (learning?.total) {
    const progress = percent((learning.done + learning.failed) / learning.total * 100)
    if (!learning.complete) return { label: '生成中', tone: 'active', progress, busy: true }
    if (learning.failed) return { label: learning.failed === learning.total ? '解析失败' : '部分失败', tone: learning.failed === learning.total ? 'bad' : 'warning', progress: 100, busy: false }
    return { label: '已完成', tone: 'good', progress: 100, busy: false }
  }
  if (doc.status === 'FAILED' || doc.extractionStatus === 'FAILED') return { label: '解析失败', tone: 'bad', progress: null, busy: false }
  if (doc.status === 'QUEUED' || doc.extractionStatus === 'QUEUED') return { label: '排队中', tone: 'neutral', progress: 0, busy: true }
  if (doc.status === 'RUNNING') return { label: '解析中', tone: 'active', progress: percent(doc.progress * .2), busy: true }
  if (doc.extractionStatus === 'RUNNING') return { label: '解析中', tone: 'active', progress: percent(20 + (doc.extractionProgress ?? 0) * .8), busy: true }
  if (doc.extractionStatus === 'READY' || doc.status === 'SUCCEEDED') return { label: '已完成', tone: 'good', progress: 100, busy: false }
  if (doc.extractionStatus === 'UNAVAILABLE') return { label: '待配置', tone: 'warning', progress: null, busy: false }
  return { label: '待解析', tone: 'neutral', progress: null, busy: false }
}
export function hasParsedDocument(doc: DocumentTask): boolean {
  return !!doc.segments || !!doc.knowledgeIds?.length || doc.extractionStatus === 'READY'
}
