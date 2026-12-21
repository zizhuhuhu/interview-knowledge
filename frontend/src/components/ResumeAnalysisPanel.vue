<script setup lang="ts">
import { computed, ref } from 'vue'
import AppIcon from './AppIcon.vue'

export type RedactedSegment = {
  locator: string
  section: string
  sectionLabel: string
  text: string
}

export type MatchedNodeRef = {
  id: string
  name: string
  topic?: string
  matchType: string
  matchScore: number
}

export type ExtractedSkill = {
  id: string
  name: string
  category: string
  contextType: string
  projectName?: string
  evidenceQuote: string
  evidenceLocator: string
  evidenceVerified: boolean
  confidence: number
  matchedKnowledgeId: string | null
  matchedKnowledgeName: string | null
  matchedKnowledgeTopic?: string | null
  matchedNodes?: MatchedNodeRef[]
  matchType: 'EXACT' | 'ALIAS' | 'SEMANTIC' | 'UNMATCHED' | string
  matchScore: number
}

export type ResumeProject = {
  name: string
  role?: string
  period?: string
  summary?: string
  highlights?: string[]
  techStack?: string[]
  locator?: string
}

export type ResumeAnalysis = {
  resumeId: string
  name: string
  parseStatus: string
  parseStage: string
  parseProgress: number
  parseError?: string | null
  parsedAt?: string | null
  version: number
  extractionMode: string
  modelName: string
  redactionSummary: {
    total?: number
    counts?: Record<string, number>
    labels?: Record<string, string>
    redactedBeforeLlm?: boolean
  }
  redactedSegments: RedactedSegment[]
  structuredProfile: {
    summary?: string
    skills?: { category: string; items: string[] }[]
    projects?: ResumeProject[]
    experiences?: {
      role?: string
      period?: string
      summary?: string
      highlights?: string[]
      techStack?: string[]
      locator?: string
    }[]
  }
  extractedSkills: ExtractedSkill[]
  matchedKnowledgeIds: string[]
  unmatchedSkills: { id: string; name: string; category: string; evidenceQuote?: string; evidenceLocator?: string }[]
}

const props = defineProps<{ analysis: ResumeAnalysis }>()
const emit = defineEmits<{ (e: 'select-knowledge', id: string): void }>()

const activeTab = ref<'skills' | 'structure' | 'redacted'>('skills')
const skillFilter = ref<'ALL' | 'MATCHED' | 'UNMATCHED'>('ALL')

const redactionEntries = computed(() => {
  const counts = props.analysis.redactionSummary?.counts ?? {}
  const labels = props.analysis.redactionSummary?.labels ?? {}
  return Object.entries(counts)
    .filter(([, count]) => count > 0)
    .map(([key, count]) => ({ key, label: labels[key] || key, count }))
})

const matchedSkillCount = computed(
  () => (props.analysis.extractedSkills ?? []).filter(item => !!item.matchedKnowledgeId).length
)

const filteredSkills = computed(() => {
  const items = props.analysis.extractedSkills ?? []
  if (skillFilter.value === 'MATCHED') return items.filter(item => !!item.matchedKnowledgeId)
  if (skillFilter.value === 'UNMATCHED') return items.filter(item => !item.matchedKnowledgeId)
  return items
})

const matchLabel = (type: string) => {
  if (type === 'EXACT') return '精确'
  if (type === 'ALIAS') return '别名'
  if (type === 'SEMANTIC') return '语义'
  return '未收录'
}

const contextLabel = (ctx: string) => {
  if (ctx === 'PROJECT') return '项目'
  if (ctx === 'EXPERIENCE') return '经历'
  return '技能'
}
</script>

<template>
  <div class="drawer-analysis">
    <div class="drawer-meta-line">
      <span>{{ analysis.extractionMode === 'LLM+RULE' ? '模型 + 规则' : '本地规则' }}</span>
      <span>脱敏 {{ analysis.redactionSummary?.total ?? 0 }} 处</span>
      <span>识别 {{ analysis.extractedSkills?.length ?? 0 }} 项</span>
      <span class="accent-text">匹配 {{ analysis.matchedKnowledgeIds?.length ?? 0 }} 个知识点</span>
    </div>

    <p v-if="analysis.structuredProfile?.summary" class="drawer-summary">
      {{ analysis.structuredProfile.summary }}
    </p>

    <nav class="drawer-tabs" role="tablist" aria-label="解析详情分类">
      <button
        type="button"
        role="tab"
        :aria-selected="activeTab === 'skills'"
        :class="{ active: activeTab === 'skills' }"
        @click="activeTab = 'skills'"
      >
        技术匹配
      </button>
      <button
        type="button"
        role="tab"
        :aria-selected="activeTab === 'structure'"
        :class="{ active: activeTab === 'structure' }"
        @click="activeTab = 'structure'"
      >
        项目与技能
      </button>
      <button
        type="button"
        role="tab"
        :aria-selected="activeTab === 'redacted'"
        :class="{ active: activeTab === 'redacted' }"
        @click="activeTab = 'redacted'"
      >
        脱敏原文
      </button>
    </nav>

    <section v-if="activeTab === 'skills'" class="drawer-section">
      <div class="filter-bar">
        <button type="button" :class="{ active: skillFilter === 'ALL' }" @click="skillFilter = 'ALL'">
          全部 ({{ analysis.extractedSkills?.length ?? 0 }})
        </button>
        <button type="button" :class="{ active: skillFilter === 'MATCHED' }" @click="skillFilter = 'MATCHED'">
          已匹配 ({{ matchedSkillCount }})
        </button>
        <button type="button" :class="{ active: skillFilter === 'UNMATCHED' }" @click="skillFilter = 'UNMATCHED'">
          暂未收录 ({{ analysis.unmatchedSkills?.length ?? 0 }})
        </button>
      </div>

      <ul v-if="filteredSkills.length" class="skill-rows">
        <li v-for="skill in filteredSkills" :key="skill.id" class="skill-row">
          <div class="skill-row-top">
            <div class="skill-row-title">
              <strong>{{ skill.name }}</strong>
              <span class="subtle-tag">{{ contextLabel(skill.contextType) }}</span>
              <span class="match-tag" :class="{ matched: !!skill.matchedKnowledgeId }">
                {{ matchLabel(skill.matchType) }}
                <template v-if="skill.matchScore > 0"> {{ Math.round(skill.matchScore * 100) }}%</template>
              </span>
            </div>
            <button
              v-if="skill.matchedKnowledgeId"
              type="button"
              class="jump-link"
              @click="emit('select-knowledge', skill.matchedKnowledgeId)"
            >
              {{ skill.matchedKnowledgeName }}
              <AppIcon name="arrow" :size="13" />
            </button>
          </div>
          <p v-if="skill.evidenceQuote" class="skill-quote">
            “{{ skill.evidenceQuote }}”
            <span class="quote-loc">
              {{ skill.evidenceLocator }}<template v-if="skill.evidenceVerified"> · 已校验</template>
            </span>
          </p>
        </li>
      </ul>
      <p v-else class="empty-note">当前筛选下暂无技术点。</p>
    </section>

    <section v-else-if="activeTab === 'structure'" class="drawer-section">
      <div v-if="analysis.structuredProfile?.projects?.length" class="structure-group">
        <h3>项目经历</h3>
        <article
          v-for="(proj, idx) in analysis.structuredProfile.projects"
          :key="idx"
          class="structure-row"
        >
          <div class="structure-head">
            <strong>{{ proj.name }}</strong>
            <span v-if="proj.role || proj.period" class="muted-small">
              {{ [proj.role, proj.period].filter(Boolean).join(' · ') }}
            </span>
          </div>
          <p v-if="proj.summary" class="structure-text">{{ proj.summary }}</p>
          <ul v-if="proj.highlights?.length" class="structure-bullets">
            <li v-for="(line, hIdx) in proj.highlights" :key="hIdx">{{ line }}</li>
          </ul>
          <div v-if="proj.techStack?.length" class="inline-tags">
            <span v-for="tech in proj.techStack" :key="tech" class="subtle-tag">{{ tech }}</span>
          </div>
        </article>
      </div>

      <div v-if="analysis.structuredProfile?.skills?.length" class="structure-group">
        <h3>技能清单</h3>
        <div
          v-for="group in analysis.structuredProfile.skills"
          :key="group.category"
          class="structure-row"
        >
          <span class="group-label">{{ group.category }}</span>
          <div class="inline-tags">
            <span v-for="item in group.items" :key="item" class="subtle-tag">{{ item }}</span>
          </div>
        </div>
      </div>

      <p
        v-if="!analysis.structuredProfile?.projects?.length && !analysis.structuredProfile?.skills?.length"
        class="empty-note"
      >
        暂未提取到结构化项目或技能分组。
      </p>
    </section>

    <section v-else class="drawer-section">
      <div v-if="redactionEntries.length" class="redaction-strip">
        <span v-for="entry in redactionEntries" :key="entry.key" class="redaction-tag">
          <AppIcon name="done" :size="12" />{{ entry.label }} × {{ entry.count }}
        </span>
      </div>
      <p v-else class="empty-note">未检测到显式个人隐私字段。</p>

      <div v-if="analysis.redactedSegments?.length" class="segment-list">
        <article v-for="(seg, idx) in analysis.redactedSegments" :key="idx" class="segment-row">
          <div class="segment-head">
            <span>{{ seg.sectionLabel || '正文内容' }}</span>
            <span class="muted-small">{{ seg.locator }}</span>
          </div>
          <pre class="segment-text">{{ seg.text }}</pre>
        </article>
      </div>
    </section>
  </div>
</template>

<style scoped>
.drawer-analysis {
  display: flex;
  flex-direction: column;
  gap: 14px;
  color: var(--text);
}
.drawer-meta-line {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  font-size: 12px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.accent-text {
  color: var(--accent);
  font-weight: 600;
}
.drawer-summary {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--text);
}
.drawer-tabs {
  display: flex;
  gap: 20px;
  border-bottom: 1px solid var(--border);
}
.drawer-tabs button {
  position: relative;
  padding: 8px 0;
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}
.drawer-tabs button.active {
  color: var(--accent);
  font-weight: 600;
}
.drawer-tabs button.active::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 2px;
  background: var(--accent);
}
.drawer-section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.filter-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.filter-bar button {
  padding: 4px 10px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--surface);
  color: var(--muted);
  font-size: 12px;
  cursor: pointer;
}
.filter-bar button.active {
  border-color: var(--accent);
  background: var(--active);
  color: var(--accent);
  font-weight: 500;
}
.skill-rows {
  list-style: none;
  margin: 0;
  padding: 0;
  border-top: 1px solid var(--rule);
}
.skill-row {
  padding: 12px 0;
  border-bottom: 1px solid var(--rule);
}
.skill-row-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.skill-row-title {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.skill-row-title strong {
  font-size: 14px;
  font-weight: 600;
}
.subtle-tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 6px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--raised);
  color: var(--muted);
  font-size: 11px;
}
.match-tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--raised);
  color: var(--muted);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.match-tag.matched {
  background: var(--active);
  color: var(--accent);
  font-weight: 500;
}
.jump-link {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--accent);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
}
.jump-link:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}
.skill-quote {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.65;
  color: var(--muted);
}
.quote-loc {
  margin-left: 6px;
  opacity: 0.85;
}
.structure-group h3 {
  margin: 0 0 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
}
.structure-row {
  padding: 10px 0;
  border-top: 1px solid var(--rule);
}
.structure-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
}
.structure-head strong {
  font-size: 14px;
  font-weight: 600;
}
.structure-text {
  margin: 6px 0;
  font-size: 13px;
  line-height: 1.65;
}
.structure-bullets {
  margin: 4px 0 8px;
  padding-left: 18px;
  font-size: 12px;
  line-height: 1.65;
  color: var(--muted);
}
.group-label {
  display: block;
  margin-bottom: 6px;
  font-size: 13px;
  font-weight: 600;
}
.inline-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.redaction-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.redaction-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 9px;
  border-radius: 999px;
  background: var(--active);
  color: var(--accent);
  font-size: 12px;
}
.segment-list {
  border-top: 1px solid var(--rule);
}
.segment-row {
  padding: 10px 0;
  border-bottom: 1px solid var(--rule);
}
.segment-head {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  font-weight: 600;
  color: var(--accent);
  margin-bottom: 4px;
}
.segment-text {
  margin: 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-family: inherit;
  font-size: 13px;
  line-height: 1.75;
  color: var(--text);
}
.muted-small {
  font-size: 12px;
  font-weight: 400;
  color: var(--muted);
}
.empty-note {
  margin: 0;
  font-size: 13px;
  color: var(--muted);
}
</style>
