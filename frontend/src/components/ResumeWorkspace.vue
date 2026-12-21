<script setup lang="ts">
import { computed, ref, shallowRef } from 'vue'
import type { LearningRequest } from '../api/learning'
import type { Knowledge, Relation } from '../stores/admin'
import type { ExtractedSkill, MatchedNodeRef, ResumeAnalysis } from './ResumeAnalysisPanel.vue'
import ResumeKnowledgeGraph from './ResumeKnowledgeGraph.vue'
import KnowledgeReaderDrawer from './KnowledgeReaderDrawer.vue'
import AppIcon from './AppIcon.vue'

const props = defineProps<{
  title: string
  knowledge: Knowledge[]
  relations: Relation[]
  matchedIds?: string[]
  analysis: ResumeAnalysis | null
  reparseBusy: boolean
  request: LearningRequest
}>()

const emit = defineEmits<{ (e: 'reparse'): void }>()

const leftTab = ref<'skills' | 'resume'>('skills')
const skillFilter = ref<'ALL' | 'MATCHED' | 'UNMATCHED'>('ALL')
const activeSkillId = ref('')
const highlightedNodeIds = ref<string[]>([])
const readerNode = shallowRef<Knowledge | undefined>(undefined)
const readerOpen = ref(false)

const skills = computed(() => props.analysis?.extractedSkills ?? [])
const knowledgeById = computed(() => {
  const map = new Map<string, Knowledge>()
  for (const item of props.knowledge) map.set(item.id, item)
  return map
})

function skillNodes(skill: ExtractedSkill): MatchedNodeRef[] {
  if (skill.matchedNodes?.length) {
    return skill.matchedNodes.filter(n => knowledgeById.value.has(n.id))
  }
  if (skill.matchedKnowledgeId && knowledgeById.value.has(skill.matchedKnowledgeId)) {
    return [
      {
        id: skill.matchedKnowledgeId,
        name: skill.matchedKnowledgeName || knowledgeById.value.get(skill.matchedKnowledgeId)!.name,
        matchType: skill.matchType,
        matchScore: skill.matchScore,
      },
    ]
  }
  return []
}

const matchedSkillCount = computed(() => skills.value.filter(item => skillNodes(item).length > 0).length)
const unmatchedSkillCount = computed(() => skills.value.length - matchedSkillCount.value)

const filteredSkills = computed(() => {
  if (skillFilter.value === 'MATCHED') return skills.value.filter(item => skillNodes(item).length > 0)
  if (skillFilter.value === 'UNMATCHED') return skills.value.filter(item => skillNodes(item).length === 0)
  return skills.value
})

const redactionEntries = computed(() => {
  const counts = props.analysis?.redactionSummary?.counts ?? {}
  const labels = props.analysis?.redactionSummary?.labels ?? {}
  return Object.entries(counts)
    .filter(([, count]) => count > 0)
    .map(([key, count]) => ({ key, label: labels[key] || key, count }))
})

const activeSkillLabel = computed(() =>
  activeSkillId.value ? skills.value.find(s => s.id === activeSkillId.value)?.name ?? '' : ''
)

const matchLabel = (type: string) => {
  if (type === 'EXACT') return '精确'
  if (type === 'ALIAS') return '别名'
  if (type === 'SEMANTIC') return '语义'
  return '未收录'
}

function toggleSkill(skill: ExtractedSkill) {
  const nodes = skillNodes(skill)
  if (!nodes.length) return
  if (activeSkillId.value === skill.id) {
    activeSkillId.value = ''
    highlightedNodeIds.value = []
    return
  }
  activeSkillId.value = skill.id
  highlightedNodeIds.value = nodes.map(n => n.id)
}

function focusSingleNode(skillId: string, nodeId: string) {
  activeSkillId.value = skillId
  highlightedNodeIds.value = [nodeId]
}

function clearHighlight() {
  activeSkillId.value = ''
  highlightedNodeIds.value = []
}

function openNodeDrawer(node: Knowledge) {
  readerNode.value = node
  readerOpen.value = true
}
</script>

<template>
  <div class="resume-workbench">
    <aside class="workbench-left">
      <div class="left-header">
        <h1 class="left-title" :title="title">{{ title }}</h1>
        <el-tooltip content="重新解析" placement="bottom">
          <button
            type="button"
            class="icon-ghost"
            aria-label="重新解析简历"
            :disabled="reparseBusy"
            @click="emit('reparse')"
          >
            <AppIcon name="refresh" :size="15" />
          </button>
        </el-tooltip>
      </div>

      <nav class="left-tabs" role="tablist" aria-label="简历内容切换">
        <button
          type="button"
          role="tab"
          :aria-selected="leftTab === 'skills'"
          :class="{ active: leftTab === 'skills' }"
          @click="leftTab = 'skills'"
        >
          技术清单 ({{ skills.length }})
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="leftTab === 'resume'"
          :class="{ active: leftTab === 'resume' }"
          @click="leftTab = 'resume'"
        >
          脱敏简历
        </button>
      </nav>

      <div v-if="leftTab === 'skills'" class="left-body">
        <div class="left-filters">
          <button type="button" :class="{ active: skillFilter === 'ALL' }" @click="skillFilter = 'ALL'">
            全部 {{ skills.length }}
          </button>
          <button type="button" :class="{ active: skillFilter === 'MATCHED' }" @click="skillFilter = 'MATCHED'">
            已匹配 {{ matchedSkillCount }}
          </button>
          <button type="button" :class="{ active: skillFilter === 'UNMATCHED' }" @click="skillFilter = 'UNMATCHED'">
            未收录 {{ unmatchedSkillCount }}
          </button>
        </div>

        <ul v-if="filteredSkills.length" class="skill-list">
          <li v-for="skill in filteredSkills" :key="skill.id">
            <div
              class="skill-item"
              :class="{
                clickable: skillNodes(skill).length > 0,
                active: activeSkillId === skill.id,
              }"
              @click="toggleSkill(skill)"
            >
              <div class="skill-item-head">
                <strong>{{ skill.name }}</strong>
                <span class="match-pill" :class="{ matched: skillNodes(skill).length > 0 }">
                  {{ matchLabel(skill.matchType) }}
                </span>
              </div>
              <div v-if="skillNodes(skill).length" class="skill-mapped-chips">
                <button
                  v-for="hit in skillNodes(skill)"
                  :key="hit.id"
                  type="button"
                  class="mapped-chip"
                  :class="{ active: highlightedNodeIds.includes(hit.id) && activeSkillId === skill.id }"
                  @click.stop="focusSingleNode(skill.id, hit.id)"
                >
                  → {{ hit.name }}
                </button>
              </div>
              <p v-if="skill.evidenceQuote" class="skill-quote">{{ skill.evidenceQuote }}</p>
            </div>
          </li>
        </ul>
        <p v-else class="left-empty">当前筛选下暂无技术点</p>
      </div>

      <div v-else class="left-body resume-doc-body">
        <div v-if="redactionEntries.length" class="redaction-chips">
          <span v-for="entry in redactionEntries" :key="entry.key" class="redaction-chip">
            <AppIcon name="done" :size="11" />{{ entry.label }} ×{{ entry.count }}
          </span>
        </div>
        <div v-if="analysis?.redactedSegments?.length" class="segment-stack">
          <article v-for="(seg, idx) in analysis.redactedSegments" :key="idx" class="segment-block">
            <div class="segment-meta">
              <span>{{ seg.sectionLabel || '正文' }}</span>
              <span>{{ seg.locator }}</span>
            </div>
            <pre class="segment-pre">{{ seg.text }}</pre>
          </article>
        </div>
        <p v-else class="left-empty">暂无脱敏正文</p>
      </div>
    </aside>

    <main class="workbench-center">
      <ResumeKnowledgeGraph
        v-if="knowledge.length > 0"
        :title="title"
        :knowledge="knowledge"
        :relations="relations"
        :matched-ids="matchedIds"
        :highlighted-ids="highlightedNodeIds"
        :active-skill-label="activeSkillLabel"
        @open-node="openNodeDrawer"
        @clear="clearHighlight"
      />
      <div v-else class="graph-empty">
        <AppIcon name="network" :size="26" />
        <p>已识别 {{ skills.length }} 项技术点，暂未命中公共知识库节点</p>
      </div>
    </main>

    <KnowledgeReaderDrawer
      v-model="readerOpen"
      :knowledge="readerNode"
      default-tab="learning"
      api-base="/user"
      :request-fn="props.request"
    />
  </div>
</template>

<style scoped>
.resume-workbench {
  display: grid;
  grid-template-columns: 330px minmax(0, 1fr);
  width: 100%;
  height: 100%;
  min-height: 0;
  border: 1px solid var(--border);
  border-radius: 10px;
  overflow: hidden;
  background: var(--surface);
}
.workbench-left {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  border-right: 1px solid var(--border);
  background: var(--surface);
}
.left-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 14px 16px 10px;
}
.left-title {
  margin: 0;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 14px;
  font-weight: 600;
  color: var(--text);
}
.icon-ghost {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 28px;
  height: 28px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--muted);
  cursor: pointer;
}
.icon-ghost:hover {
  background: var(--active);
  color: var(--accent);
}
.left-tabs {
  display: flex;
  gap: 20px;
  padding: 0 16px;
  border-bottom: 1px solid var(--border);
}
.left-tabs button {
  position: relative;
  padding: 8px 0;
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
}
.left-tabs button.active {
  color: var(--accent);
  font-weight: 600;
}
.left-tabs button.active::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 2px;
  background: var(--accent);
}
.left-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px 14px 16px;
}
.left-filters {
  display: flex;
  gap: 6px;
  margin-bottom: 10px;
}
.left-filters button {
  padding: 3px 9px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: var(--surface);
  color: var(--muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
}
.left-filters button.active {
  border-color: var(--accent);
  background: var(--active);
  color: var(--accent);
  font-weight: 500;
}
.skill-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.skill-item {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--rule);
  border-radius: 8px;
  background: var(--surface);
  text-align: left;
  transition: border-color 0.15s ease, background 0.15s ease;
}
.skill-item.clickable {
  cursor: pointer;
}
.skill-item.clickable:hover {
  border-color: var(--accent);
}
.skill-item.active {
  border-color: var(--accent);
  background: var(--active);
}
.skill-item:not(.clickable) {
  opacity: 0.72;
}
.skill-item-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}
.skill-item-head strong {
  min-width: 0;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.45;
  color: var(--text);
  overflow-wrap: anywhere;
}
.match-pill {
  flex: none;
  white-space: nowrap;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--raised);
  color: var(--muted);
  font-size: 11px;
  line-height: 1.5;
}
.match-pill.matched {
  background: var(--active);
  color: var(--accent);
  font-weight: 500;
}
.skill-mapped-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 6px;
}
.mapped-chip {
  padding: 1px 7px;
  border: 1px solid transparent;
  border-radius: 4px;
  background: var(--raised);
  color: var(--accent);
  font-size: 11px;
  cursor: pointer;
}
.mapped-chip:hover,
.mapped-chip.active {
  border-color: var(--accent);
  background: var(--surface);
}
.skill-quote {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.55;
  color: var(--muted);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.redaction-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 12px;
}
.redaction-chip {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--active);
  color: var(--accent);
  font-size: 11px;
}
.segment-stack {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.segment-block {
  padding-bottom: 12px;
  border-bottom: 1px solid var(--rule);
}
.segment-meta {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  font-weight: 600;
  color: var(--accent);
  margin-bottom: 4px;
}
.segment-meta span:last-child {
  font-weight: 400;
  color: var(--muted);
}
.segment-pre {
  margin: 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-family: inherit;
  font-size: 12px;
  line-height: 1.75;
  color: var(--text);
}
.left-empty {
  margin: 24px 0;
  text-align: center;
  font-size: 13px;
  color: var(--muted);
}
.workbench-center {
  min-width: 0;
  min-height: 0;
  position: relative;
}
.graph-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  height: 100%;
  color: var(--muted);
  font-size: 13px;
}
@media (max-width: 900px) {
  .resume-workbench {
    grid-template-columns: 1fr;
    grid-template-rows: 300px minmax(420px, 1fr);
  }
  .workbench-left {
    border-right: 0;
    border-bottom: 1px solid var(--border);
  }
}
</style>
