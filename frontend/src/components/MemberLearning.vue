<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import GraphWorkspace from './GraphWorkspace.vue'
import ResumeWorkspace from './ResumeWorkspace.vue'
import type { ResumeAnalysis } from './ResumeAnalysisPanel.vue'
import AppIcon from './AppIcon.vue'
import type { LearningRequest } from '../api/learning'
import type { Knowledge, Relation } from '../stores/admin'

type GraphData = {
  sourceKind: string
  sourceId: string
  title: string
  status: string
  parseStage?: string
  parseProgress?: number
  parseError?: string | null
  document?: { id: string; name: string; scope: string; status: string; knowledgeCount: number } | null
  knowledge: Knowledge[]
  relations: Relation[]
  matchedIds?: string[]
}

type ResumeInfo = {
  id: string
  name: string
  byteSize: number
  status: string
  createdAt: string
}

const props = defineProps<{ request: LearningRequest; requestFile: (path: string) => Promise<Blob> }>()
const route = useRoute()
const router = useRouter()

const data = shallowRef<GraphData | null>(null)
const resume = shallowRef<ResumeInfo | null>(null)
const analysis = shallowRef<ResumeAnalysis | null>(null)
const loading = shallowRef(false)
const triggering = ref(false)
const error = shallowRef('')

let pollTimer: ReturnType<typeof setTimeout> | undefined
let alive = true

const documentId = computed(() => (typeof route.query.document === 'string' ? route.query.document : ''))
const resumeId = computed(() => (typeof route.query.resume === 'string' ? route.query.resume : ''))
const isResume = computed(() => !!resumeId.value)
const docs = computed(() =>
  data.value?.document ? [{ id: data.value.document.id, knowledgeIds: data.value.knowledge.map(n => n.id) }] : []
)

const isParsing = computed(
  () => isResume.value && (data.value?.status === 'QUEUED' || data.value?.status === 'RUNNING')
)
const isUnparsed = computed(
  () => isResume.value && (data.value?.status === 'NOT_PARSED' || data.value?.status === 'FAILED')
)
const isResumeParsed = computed(() => isResume.value && data.value?.status === 'PARSED')

function stopPolling() {
  if (pollTimer !== undefined) {
    clearTimeout(pollTimer)
    pollTimer = undefined
  }
}

function schedulePoll() {
  stopPolling()
  if (!alive || !resumeId.value) return
  pollTimer = setTimeout(() => {
    void load({ silent: true })
  }, 1500)
}

async function load(options: { silent?: boolean } = {}) {
  stopPolling()
  if (!options.silent) {
    data.value = null
    resume.value = null
    analysis.value = null
    error.value = ''
  }
  if (!documentId.value && !resumeId.value) {
    void router.replace('/user/space')
    return
  }
  if (!options.silent) loading.value = true
  try {
    if (resumeId.value) {
      if (!options.silent) {
        const rows = await props.request<{ items: ResumeInfo[]; total: number }>('/user/documents')
        resume.value = rows.items.find(item => item.id === resumeId.value) ?? null
        if (!resume.value) throw new Error('简历不存在或已删除')
      }
      const graphData = await props.request<GraphData>('/user/space/resumes/' + resumeId.value + '/graph')
      if (!alive) return
      data.value = graphData
      if (graphData.status === 'QUEUED' || graphData.status === 'RUNNING') {
        schedulePoll()
      } else if (graphData.status === 'PARSED') {
        analysis.value = await props.request<ResumeAnalysis>('/user/documents/' + resumeId.value + '/analysis')
      }
    } else {
      data.value = await props.request<GraphData>('/user/space/documents/' + documentId.value + '/graph')
    }
  } catch (e) {
    if (!alive) return
    error.value = e instanceof Error ? e.message : '学习内容加载失败'
  } finally {
    if (alive && !options.silent) loading.value = false
  }
}

async function startParse() {
  if (!resumeId.value || triggering.value) return
  triggering.value = true
  try {
    await props.request('/user/documents/' + resumeId.value + '/parse', { method: 'POST' })
    ElMessage.success('已加入后台解析队列')
    await load({ silent: true })
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : '发起解析失败')
  } finally {
    triggering.value = false
  }
}

watch([documentId, resumeId], () => void load())
onMounted(() => void load())
onBeforeUnmount(() => {
  alive = false
  stopPolling()
})
</script>

<template>
  <section class="member-learning">
    <p v-if="loading" class="learning-state" role="status">正在加载知识图谱…</p>
    <p v-else-if="error" class="inline-error" role="alert">{{ error }}</p>

    <section v-else-if="isUnparsed" class="resume-unparsed">
      <span class="resume-unparsed-icon">
        <AppIcon :name="data?.status === 'FAILED' ? 'alert' : 'file'" :size="28" />
      </span>
      <h2>{{ data?.status === 'FAILED' ? '简历解析失败' : '简历尚未解析' }}</h2>
      <p v-if="data?.status === 'FAILED'" class="parse-error-text">
        {{ data?.parseError || '解析过程发生异常，请重试。' }}
      </p>
      <p v-else>
        将先在本地脱敏隐私信息，再识别技术点并匹配公共知识库生成个人图谱。
      </p>
      <div class="resume-unparsed-actions">
        <el-button @click="router.push('/user/space')">返回知识空间</el-button>
        <el-button type="primary" :loading="triggering" @click="startParse">
          {{ data?.status === 'FAILED' ? '重新解析' : '开始解析' }}
        </el-button>
      </div>
    </section>

    <section v-else-if="isParsing" class="resume-unparsed" role="status">
      <span class="resume-unparsed-icon">
        <AppIcon name="clock" :size="28" />
      </span>
      <h2>正在后台解析简历</h2>
      <p>{{ data?.parseStage || '等待任务开始' }}</p>
      <div class="parse-progress-box">
        <el-progress :percentage="data?.parseProgress || 10" :stroke-width="6" />
      </div>
    </section>

    <ResumeWorkspace
      v-else-if="isResumeParsed && data"
      :title="data.title"
      :knowledge="data.knowledge"
      :relations="data.relations"
      :matched-ids="data.matchedIds"
      :analysis="analysis"
      :reparse-busy="triggering"
      :request="props.request"
      @reparse="startParse"
    />

    <div v-else-if="data" class="member-graph">
      <GraphWorkspace
        :knowledge="data.knowledge"
        :relations="data.relations"
        :document-id="documentId"
        :documents="docs"
        api-base="/user"
        :request="props.request"
      >
        <template #leading="{ learning }">
          <button
            v-if="!learning"
            type="button"
            class="back-link"
            aria-label="返回知识空间"
            title="返回知识空间"
            @click="router.push('/user/space')"
          >
            <AppIcon name="left" :size="20" />
          </button>
          <h1 class="workspace-document-title" :title="data.title">{{ data.title }}</h1>
        </template>
      </GraphWorkspace>
    </div>
  </section>
</template>

<style scoped>
.member-learning {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: calc(100dvh - var(--topbar-height) - 29px);
  min-height: 420px;
  min-width: 0;
}
.back-link {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 32px;
  height: 32px;
  margin: 0;
  padding: 0;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--muted);
}
.back-link:hover {
  background: var(--active);
  color: var(--accent);
}
.workspace-document-title {
  margin: 0;
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 16px;
  font-weight: 500;
}
.member-graph {
  display: flex;
  flex: 1;
  min-height: 0;
  border: 1px solid var(--border);
  border-radius: 10px;
  overflow: hidden;
  background: var(--surface);
}
.member-graph :deep(.knowledge-explorer) {
  height: 100%;
}
.learning-state {
  padding: 28px;
  color: var(--muted);
}
.resume-unparsed {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  flex: 1;
  min-height: 300px;
  padding: 36px;
  border: 1px dashed var(--border);
  border-radius: 12px;
  background: var(--surface);
  text-align: center;
}
.resume-unparsed-icon {
  display: grid;
  place-items: center;
  width: 64px;
  height: 64px;
  border-radius: 18px;
  background: var(--active);
  color: var(--accent);
}
.resume-unparsed h2 {
  margin: 18px 0 8px;
  font-size: 18px;
  font-weight: 600;
}
.resume-unparsed p {
  max-width: 520px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.8;
}
.parse-error-text {
  color: var(--error, #c0392b) !important;
}
.parse-progress-box {
  width: min(320px, 88%);
  margin-top: 16px;
}
.resume-unparsed-actions {
  display: flex;
  gap: 10px;
  margin-top: 20px;
}
@media (max-width: 640px) {
  .member-learning {
    height: auto;
    min-height: 70vh;
  }
  .member-graph {
    min-height: 650px;
  }
  .resume-unparsed {
    padding: 24px;
  }
}
</style>
