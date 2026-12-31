<script setup lang="ts">
import { computed, nextTick, shallowRef, useTemplateRef, watch } from 'vue'
import type { Knowledge } from '../stores/admin'
import type { LearningRequest } from '../api/learning'
import {
  fetchLearningDimension,
  fetchLearning,
  fetchLearningItem,
  type LearningClaim,
  type LearningDimensionDetail,
  type LearningDimensionV2,
  type LearningItemDetail,
  type LearningSummary,
} from '../api/learning'
import { codeFence } from '../utils/knowledgeMarkdown'
import { briefKnowledge } from '../utils/briefKnowledge'
import { hasKnowledgeSource } from '../api/knowledgeSource'
import KnowledgeReading from './KnowledgeReading.vue'
import KnowledgeProse from './KnowledgeProse.vue'
import AppIcon from './AppIcon.vue'
import SourceHighlightBadge from './SourceHighlightBadge.vue'

type LearningTarget =
  | { kind: 'item'; profileId: string; versionId: string; itemId: string }
  | { kind: 'dimension'; profileId: string; versionId: string; dimensionId: string; query?:string }

const opened = defineModel<boolean>({required:true})
const props = defineProps<{
  knowledge?:Knowledge
  documentId?:string
  learningTarget?:LearningTarget|null
  teachingChildren?: {id: string; title: string}[]
  brief?:boolean
  defaultTab?:'learning'|'source'
  apiBase?:string
  requestFn?:LearningRequest
}>()
const emit = defineEmits<{ 'follow-teaching-child': [id: string] }>()
const wide = shallowRef(false)
const tab = shallowRef<'learning'|'source'>('source')
const detail = shallowRef<LearningItemDetail|null>(null)
const dimension = shallowRef<LearningDimensionDetail|null>(null)
const learningSummary = shallowRef<LearningSummary|null>(null)
const activeDimensionId = shallowRef('')
const loading = shallowRef(false)
const error = shallowRef('')
const scroll = useTemplateRef<HTMLElement>('scroll')
let sequence = 0
const sourceAvailable=shallowRef(false)
const localBrief=shallowRef(false)
const isBrief=computed(()=>props.brief||localBrief.value)
const readyDimensions = computed<LearningDimensionV2[]>(() => {
  const summary = learningSummary.value
  if (!summary || summary.schemaVersion !== 'learning.v2') return []
  return summary.dimensions.filter(
    item =>
      item.state === 'READY' ||
      item.state === 'PARTIAL' ||
      item.sections > 0 ||
      item.total > 0,
  )
})
function pickInitialDimension(summary: LearningSummary): string {
  if (summary.schemaVersion !== 'learning.v2') return 'basics'
  const ready = summary.dimensions.filter(
    item =>
      item.state === 'READY' ||
      item.state === 'PARTIAL' ||
      item.sections > 0 ||
      item.total > 0,
  )
  const basics = ready.find(item => item.id === 'basics')
  return basics?.id ?? ready[0]?.id ?? 'basics'
}
function loadDefaultLearning(summary: LearningSummary) {
  if (!summary.versionId) return
  if (summary.schemaVersion === 'learning.v2') {
    const dimId = pickInitialDimension(summary)
    activeDimensionId.value = dimId
    void loadDimension({
      kind: 'dimension',
      profileId: summary.profileId,
      versionId: summary.versionId,
      dimensionId: dimId,
    })
    return
  }
  const firstItem = summary.dimensions.flatMap(d => d.items)[0]
  if (firstItem) {
    void loadItem({
      kind: 'item',
      profileId: summary.profileId,
      versionId: summary.versionId,
      itemId: firstItem.id,
    })
  }
}
function selectDimension(dimensionId: string) {
  const summary = learningSummary.value
  if (!summary?.versionId || summary.schemaVersion !== 'learning.v2') return
  activeDimensionId.value = dimensionId
  tab.value = 'learning'
  void loadDimension({
    kind: 'dimension',
    profileId: summary.profileId,
    versionId: summary.versionId,
    dimensionId,
  })
}
function selectLearningTab() {
  tab.value = 'learning'
  if (!dimension.value && !detail.value && !loading.value && learningSummary.value?.versionId) {
    loadDefaultLearning(learningSummary.value)
  }
}
watch(()=>[opened.value,props.knowledge?.id,props.documentId],async(_,__,onCleanup)=>{
 let active=true;onCleanup(()=>{active=false});sourceAvailable.value=false
 if(opened.value&&props.knowledge){const found=await hasKnowledgeSource(props.knowledge.id,props.documentId,props.apiBase??'/admin',props.requestFn);if(active)sourceAvailable.value=found}
},{immediate:true})

const originLabel:Record<string,string> = {DOCUMENT:'原文',REFERENCE:'参考',GENERATED:'系统补充'}

async function loadItem(target:Extract<LearningTarget,{kind:'item'}>){
  const current = ++sequence
  loading.value = true; error.value = ''
  try{
    const data = await fetchLearningItem(target.profileId, target.versionId, target.itemId, props.apiBase??'/admin', props.requestFn)
    if(current!==sequence)return
    detail.value = data
  }catch(caught){
    if(current!==sequence)return
    detail.value = null
    error.value = caught instanceof Error ? caught.message : '学习条目加载失败'
  }finally{
    if(current===sequence)loading.value = false
  }
}

async function loadDimension(target:Extract<LearningTarget,{kind:'dimension'}>){
  const current = ++sequence
  activeDimensionId.value = target.dimensionId
  loading.value = true; error.value = ''
  try{
    const data = await fetchLearningDimension(target.profileId, target.versionId, target.dimensionId, props.apiBase??'/admin', props.requestFn)
    if(current!==sequence)return
    dimension.value = data
    await nextTick()
    if(current!==sequence)return
    const query=target.query?.toLowerCase()
    if(query){const section=data.article?.sections.find(s=>s.title.toLowerCase().includes(query)||s.bodyMarkdown.toLowerCase().includes(query));if(section)document.getElementById(`learning-section-${section.id}`)?.scrollIntoView({block:'start'})}
  }catch(caught){
    if(current!==sequence)return
    dimension.value = null
    error.value = caught instanceof Error ? caught.message : '学习内容加载失败'
  }finally{
    if(current===sequence)loading.value = false
  }
}

watch(()=>[opened.value,props.learningTarget,props.knowledge?.id],async()=>{
  await nextTick()
  scroll.value?.scrollTo({top:0,behavior:'instant'})
  sequence++;loading.value=false
  if(!opened.value)return
  detail.value = null; dimension.value = null; learningSummary.value = null; activeDimensionId.value = ''; error.value = ''
  const target = props.learningTarget
  localBrief.value=false
  if(target?.kind==='item'){tab.value='learning';void loadItem(target)}
  else if(target?.kind==='dimension'){tab.value='learning';void loadDimension(target)}
  else if(props.defaultTab==='learning'){tab.value='learning';loading.value=true}
  else{tab.value='source'}
  if(props.knowledge){
   const id=props.knowledge.id
   const fetchSeq = sequence
   void fetchLearning(id,props.documentId,undefined,props.apiBase??'/admin',props.requestFn).then(async summary=>{
    if(!opened.value||props.knowledge?.id!==id||fetchSeq!==sequence)return
    learningSummary.value=summary
    localBrief.value=summary.schemaVersion==='learning.v2'&&summary.readingMode==='BRIEF'
    if(!target&&summary.versionId){
     const shouldOpenLearning = tab.value==='learning'||props.defaultTab==='learning'||localBrief.value||!await hasKnowledgeSource(id,props.documentId,props.apiBase??'/admin',props.requestFn)
     if(!opened.value||props.knowledge?.id!==id||fetchSeq!==sequence)return
     if(shouldOpenLearning){
      tab.value='learning'
      loadDefaultLearning(summary)
      return
     }
    }
    if(fetchSeq===sequence&&!dimension.value&&!detail.value){
     loading.value=false
    }
   }).catch(()=>{
    if(fetchSeq===sequence&&!dimension.value&&!detail.value){
     loading.value=false
    }
   })
  } else {
   loading.value=false
  }
},{immediate:true})

const claimsById = computed(()=>{
  if(dimension.value){
    const claims:LearningClaim[] = []
    if(dimension.value.article)claims.push(...dimension.value.article.claims)
    for(const entry of dimension.value.items)claims.push(...entry.claims)
    return new Map(claims.map(claim=>[claim.id,claim]))
  }
  return new Map((detail.value?.item.claims??[]).map(claim=>[claim.id,claim]))
})
const evidenceTitle = (id:string) => {
  const entry = (dimension.value?.evidence ?? detail.value?.evidence ?? []).find(item=>item.id===id)
  if(!entry)return id
  if(entry.kind==='DOCUMENT')return `原文 · ${entry.document?.locator||'段落'}`
  return `参考 · ${entry.reference?.title||entry.reference?.url||''}`
}
const codeBlocks = computed(()=>(detail.value?.item.codeExamples??[]).map(example=>({
  language:example.language||'代码',
  version:example.version,
  markdown:codeFence(example.code,example.language),
})))
const dimensionClaims = computed(()=>{
  if(!dimension.value)return []
  const claims:LearningClaim[] = []
  if(dimension.value.article)claims.push(...dimension.value.article.claims)
  for(const entry of dimension.value.items)claims.push(...entry.claims)
  return claims
})
const relatedLinks = computed(()=>{
 const links=[...(props.teachingChildren??[]),...(dimension.value?.article?.relatedConcepts??[])
  .filter(item=>item.knowledgeId).map(item=>({id:item.knowledgeId!,title:item.name}))]
 return links.filter((item,index)=>item.id!==props.knowledge?.id&&links.findIndex(link=>link.id===item.id)===index).slice(0,4)
})
function sectionCode(section:{codeExamples:{language:string;code:string;version:string}[]}, index:number){
  return codeFence(section.codeExamples[index].code, section.codeExamples[index].language)
}
</script>

<template>
 <el-drawer v-model="opened" :title="knowledge?.name??'知识阅读'" :size="wide?'calc(100vw - 112px)':'min(880px,calc(100vw - 112px))'" class="knowledge-reader-drawer" destroy-on-close>
  <template #header><div class="reader-header"><div class="reader-tabs" role="group" aria-label="阅读内容"><button :class="{selected:tab==='learning'}" :aria-pressed="tab==='learning'" @click="selectLearningTab">学习内容</button><button v-if="sourceAvailable||defaultTab==='learning'||tab==='source'" :class="{selected:tab==='source'}" :aria-pressed="tab==='source'" @click="tab='source'">原文详解</button></div><button class="text-button" :aria-pressed="wide" @click="wide=!wide">{{ wide?'标准宽度':'宽屏阅读' }}<AppIcon name="panel" :size="16"/></button></div></template>

  <div v-if="tab==='learning'" ref="scroll" class="reader-scroll">
   <article class="reader-article">
    <p class="reader-path">{{ knowledge?.sectionPath||knowledge?.topic }}</p>
    <nav v-if="readyDimensions.length>1&&!isBrief" class="dimension-switcher" aria-label="学习维度切换">
     <button
      v-for="item in readyDimensions"
      :key="item.id"
      type="button"
      class="dimension-pill"
      :class="{active:(activeDimensionId||dimension?.dimensionId)===item.id}"
      @click="selectDimension(item.id)"
     >{{ item.title }}</button>
    </nav>

    <template v-if="dimension">
     <h2>{{ dimension.title }}<span class="learning-badge">{{ dimension.presentation==='COMPARISONS'?'多对象对比':isBrief?'简明释义':'整篇阅读' }}</span></h2>
     <p class="reader-definition">{{ knowledge?.name }}</p>
     <nav v-if="relatedLinks.length" class="learning-child-links" aria-label="本维度的关联知识">
      <button v-for="child in relatedLinks" :key="child.id" class="button secondary" @click="emit('follow-teaching-child', child.id)">
       {{ child.title }}<AppIcon name="arrow" :size="14"/>
      </button>
     </nav>

     <template v-if="dimension.article&&isBrief">
      <section class="learning-block"><KnowledgeProse :content="briefKnowledge(dimension.article.interviewAnswer.text)"/></section>
     </template>
     <template v-else-if="dimension.article">
      <section class="learning-block learning-answer">
       <h3>面试回答</h3>
       <KnowledgeProse :content="dimension.article.interviewAnswer.text"/>
      </section>

      <section v-for="section in dimension.article.sections" :key="section.id" :id="`learning-section-${section.id}`" class="learning-block">
       <h3>{{ section.title }}</h3>
       <KnowledgeProse :content="section.bodyMarkdown"/>
       <template v-if="section.codeExamples.length">
        <div v-for="(example,index) in section.codeExamples" :key="index" class="learning-code">
         <p class="learning-code-meta">{{ example.language||'代码' }}<span v-if="example.version">{{ example.version }}</span></p>
         <KnowledgeProse :content="sectionCode(section,index)"/>
        </div>
       </template>
      </section>

      <section v-if="dimension.article.followUps.length" class="learning-block">
       <h3>常见追问</h3>
       <details v-for="follow in dimension.article.followUps" :key="follow.question" class="learning-followup">
        <summary><KnowledgeProse :content="follow.question" inline/></summary>
        <KnowledgeProse :content="follow.answer"/>
       </details>
      </section>
     </template>

     <section v-else-if="dimension.items.length" class="learning-block">
      <h3>比较对象</h3>
      <article v-for="entry in dimension.items" :key="entry.id" class="learning-comparison">
       <h4>与 {{ entry.peer.name }} 对比<span class="learning-badge">{{ entry.priority==='CORE'?'核心对比':'补充对比' }}</span></h4>
       <p v-if="entry.purpose" class="reader-muted"><KnowledgeProse :content="entry.purpose" inline/></p>
       <div class="learning-answer-text"><KnowledgeProse :content="entry.interviewAnswer.text"/></div>
       <table v-if="entry.rows.length" class="learning-table">
        <thead><tr><th>比较轴</th><th>{{ knowledge?.name }}</th><th>{{ entry.peer.name }}</th></tr></thead>
        <tbody>
         <tr v-for="row in entry.rows" :key="row.axis">
          <th scope="row"><KnowledgeProse :content="row.axis" inline/></th>
          <td><KnowledgeProse :content="entry.claims.find(c=>c.id===row.leftClaimId)?.text ?? ''" inline/></td>
          <td><KnowledgeProse :content="entry.claims.find(c=>c.id===row.rightClaimId)?.text ?? ''" inline/></td>
         </tr>
        </tbody>
       </table>
      </article>
     </section>

     <p v-else class="reader-muted">该维度暂时没有内容。生成学习内容后再查看。</p>

     <details v-if="dimensionClaims.length&&!isBrief" class="learning-block evidence-details">
      <summary>资料依据（{{ dimensionClaims.length }} 条结论 · {{ dimension.evidence.length }} 条来源）</summary>
      <ul class="learning-claims">
       <li v-for="claim in dimensionClaims" :key="claim.id"><span class="claim-origin" :class="claim.origin.toLowerCase()">{{ originLabel[claim.origin]??claim.origin }}</span><KnowledgeProse :content="claim.text" inline/><span v-if="claim.supportIds.length" class="claim-support">{{ claim.supportIds.map(evidenceTitle).join('、') }}</span></li>
      </ul>
     </details>
    </template>

    <template v-else>
     <h2>{{ detail?.item.title ?? knowledge?.name }}<span v-if="detail" class="learning-badge">{{ detail.item.priority==='CORE'?'核心':'补充' }}</span></h2>
     <p v-if="detail" class="reader-definition"><KnowledgeProse :content="detail.item.summary" inline/></p>
     <p v-if="loading" class="reader-muted">正在加载学习内容…</p>
     <p v-else-if="error" class="reader-muted">{{ error }}</p>
     <p v-else-if="!detail" class="reader-muted">该知识还没有学习内容。回到知识空间，在图谱工具条点击「生成学习内容」。</p>

     <template v-else>
      <section class="learning-block"><KnowledgeProse :content="detail.item.bodyMarkdown"/></section>

      <section v-if="codeBlocks.length" class="learning-block">
       <h3>示例代码</h3>
       <div v-for="(block,index) in codeBlocks" :key="index" class="learning-code">
        <p class="learning-code-meta">{{ block.language }}<span v-if="block.version">{{ block.version }}</span></p>
        <KnowledgeProse :content="block.markdown"/>
       </div>
      </section>

      <section v-if="detail.item.comparison" class="learning-block">
       <h3>对比 · {{ detail.item.comparison.peer.name }}</h3>
       <p v-if="detail.item.comparison.purpose" class="reader-muted"><KnowledgeProse :content="detail.item.comparison.purpose" inline/></p>
       <table class="learning-table">
        <thead><tr><th>比较轴</th><th>{{ knowledge?.name }}</th><th>{{ detail.item.comparison.peer.name }}</th></tr></thead>
        <tbody>
         <tr v-for="row in detail.item.comparison.rows" :key="row.axis">
          <th scope="row"><KnowledgeProse :content="row.axis" inline/></th>
          <td><KnowledgeProse :content="claimsById.get(row.leftClaimId)?.text ?? ''" inline/></td>
          <td><KnowledgeProse :content="claimsById.get(row.rightClaimId)?.text ?? ''" inline/></td>
         </tr>
        </tbody>
       </table>
       <ul v-if="detail.item.comparison.rows.some(r=>r.decisionClaimIds.length)" class="learning-decisions">
        <li v-for="claim in detail.item.claims.filter(c=>detail!.item.comparison!.rows.some(r=>r.decisionClaimIds.includes(c.id))&&!detail!.item.comparison!.rows.some(r=>r.leftClaimId===c.id||r.rightClaimId===c.id))" :key="claim.id"><KnowledgeProse :content="claim.text" inline/></li>
       </ul>
      </section>

      <details v-if="detail.item.claims.length" class="learning-block evidence-details">
       <summary>资料依据</summary>
       <ul class="learning-claims">
        <li v-for="claim in detail.item.claims" :key="claim.id"><span class="claim-origin" :class="claim.origin.toLowerCase()">{{ originLabel[claim.origin]??claim.origin }}</span><KnowledgeProse :content="claim.text" inline/><span v-if="claim.supportIds.length" class="claim-support">{{ claim.supportIds.map(evidenceTitle).join('、') }}</span></li>
       </ul>
      </details>

      <section v-if="detail.item.caveats.length" class="learning-block">
       <h3>注意</h3>
       <ul class="learning-caveats"><li v-for="caveat in detail.item.caveats" :key="caveat"><KnowledgeProse :content="caveat" inline/></li></ul>
      </section>

      <section v-if="detail.item.relatedConcepts.length" class="learning-block">
       <h3>相关概念</h3>
       <div class="learning-concepts"><span v-for="concept in detail.item.relatedConcepts" :key="concept.semanticKey">{{ concept.name }}</span></div>
      </section>
     </template>
    </template>
   </article>
  </div>

  <div v-else-if="knowledge" ref="scroll" class="reader-scroll"><article class="reader-article"><p class="reader-path">{{ knowledge.sectionPath||knowledge.topic }}</p><h2>{{ knowledge.name }}<SourceHighlightBadge :knowledge="knowledge" :document-id="documentId"/></h2><p class="reader-definition"><KnowledgeProse :content="knowledge.summary" inline/></p><KnowledgeReading :knowledge="knowledge" :document-id="documentId" :api-base="apiBase" :request-fn="requestFn"/><div v-if="knowledge.applicability" class="reader-applicability"><h3>适用范围</h3><p><KnowledgeProse :content="knowledge.applicability" inline/></p></div><RouterLink v-if="apiBase!=='/user'" :to="`/knowledge?edit=${knowledge.id}`" class="text-button reader-edit" @click="opened=false">编辑知识<AppIcon name="arrow" :size="14"/></RouterLink></article></div>
 </el-drawer>
</template>

<style scoped>
.reader-header { display:flex; align-items:center; justify-content:space-between; gap:var(--s5); width:100%; color:var(--muted); font-size:var(--fs-sm); }
.reader-tabs { display:flex; gap:var(--s1); padding:2px; border:1px solid var(--border); border-radius:var(--radius-sm); }
.reader-tabs button { border:0; background:none; border-radius:var(--radius-sm); padding:var(--s1) var(--s3); font-size:var(--fs-xs); color:var(--muted); }
.reader-tabs button.selected { background:var(--active); color:var(--accent); }
.reader-scroll { height:100%; overflow-y:auto; overscroll-behavior:contain; padding:var(--s5) var(--s8) var(--s8); }
.reader-article { max-width:840px; margin-inline:auto; }
.reader-path { color:var(--muted); font-size:var(--fs-xs); margin-bottom:var(--s3); }
.dimension-switcher { display:flex; flex-wrap:wrap; gap:var(--s2); margin-bottom:var(--s4); }
.dimension-pill { border:1px solid var(--border); background:var(--surface); color:var(--muted); border-radius:999px; padding:4px 12px; font-size:var(--fs-xs); cursor:pointer; transition:color .15s,background .15s,border-color .15s; }
.dimension-pill:hover { color:var(--accent); border-color:var(--accent); }
.dimension-pill.active { background:var(--active); color:var(--accent); border-color:var(--accent); font-weight:500; }
.reader-article>h2 { display:flex; align-items:center; flex-wrap:wrap; gap:var(--s3); font-size:var(--fs-2xl,29px); line-height:1.4; margin-bottom:var(--s4); }
.reader-definition { font-size:var(--fs-base); line-height:1.9; color:var(--muted); padding-bottom:var(--s5); border-bottom:1px solid var(--rule); }
.reader-muted { color:var(--muted); font-size:var(--fs-sm); line-height:1.9; }
.learning-badge { font-size:var(--fs-xs); color:var(--accent); background:var(--active); border-radius:var(--radius-sm); padding:var(--s1) var(--s2); }
.learning-block { margin-top:var(--s6); }
.learning-child-links { display:flex; flex-wrap:wrap; gap:var(--s2); margin-block:var(--s4); }
.learning-block h3 { font-size:var(--fs-sm); color:var(--muted); margin-bottom:var(--s3); letter-spacing:.02em; }
.learning-answer { background:var(--raised); border-radius:var(--radius-md,10px); padding:var(--s5); }
.learning-answer h3 { margin-bottom:var(--s2); }
.learning-answer :deep(.knowledge-prose) { font-size:var(--fs-base); line-height:1.95; }
.learning-answer :deep(.knowledge-prose > p:last-child) { margin-bottom:0; }
.learning-code { margin-top:var(--s4); }
.learning-code-meta { display:flex; gap:var(--s3); font:var(--fs-xs) var(--font-mono); color:var(--muted); margin-bottom:var(--s2); }
.learning-code-meta span { color:var(--muted); }
.learning-followup { border-bottom:1px solid var(--rule); padding:var(--s3) 0; }
.learning-followup summary { cursor:pointer; font-size:var(--fs-sm); }
.learning-followup :deep(.knowledge-prose) { margin-top:var(--s3); font-size:var(--fs-sm); }
.learning-comparison { padding:var(--s4) 0 var(--s5); border-bottom:1px solid var(--rule); }
.learning-comparison h4 { display:flex; align-items:center; gap:var(--s2); font-size:var(--fs-md); margin-bottom:var(--s2); }
.learning-answer-text { font-size:var(--fs-sm); line-height:1.9; margin-bottom:var(--s3); }
.learning-answer-text :deep(.knowledge-prose) { font-size:var(--fs-sm); line-height:1.9; }
.learning-answer-text :deep(.knowledge-prose > p:last-child) { margin-bottom:0; }
.learning-table { width:100%; border-collapse:collapse; font-size:var(--fs-sm); }
.learning-table th,.learning-table td { text-align:left; vertical-align:top; padding:var(--s3); border-bottom:1px solid var(--rule); }
.learning-table thead th { font-weight:500; color:var(--muted); font-size:var(--fs-xs); }
.learning-table tbody th { font-weight:500; width:22%; }
.learning-decisions,.learning-claims,.learning-caveats { list-style:none; padding:0; margin:0; font-size:var(--fs-sm); line-height:1.9; }
.learning-claims li { display:flex; flex-wrap:wrap; align-items:baseline; gap:var(--s2); padding:var(--s2) 0; border-bottom:1px solid var(--rule); }
.claim-origin { flex:none; font-size:11px; padding:1px var(--s2); border-radius:var(--radius-sm); background:var(--raised); color:var(--muted); }
.claim-origin.document { background:var(--active); color:var(--accent); }
.claim-origin.generated { background:repeating-linear-gradient(135deg,var(--raised),var(--raised) 4px,var(--surface) 4px,var(--surface) 8px); }
.claim-support { color:var(--muted); font-size:11px; }
.learning-concepts { display:flex; flex-wrap:wrap; gap:var(--s2); }
.learning-concepts span { font-size:var(--fs-xs); padding:var(--s1) var(--s2); border:1px solid var(--border); border-radius:var(--radius-sm); color:var(--muted); }
.evidence-details summary { cursor:pointer; color:var(--muted); font-size:var(--fs-sm); margin-bottom:var(--s3); }
.reader-applicability { margin-top:var(--s6); font-size:var(--fs-sm); }
.reader-applicability h3 { font-size:inherit; margin-bottom:var(--s2); }
.reader-edit { margin-top:var(--s8); font-size:var(--fs-xs); }
</style>

<style>
.knowledge-reader-drawer .el-drawer__header { margin-bottom:0; padding:var(--s4) var(--s6); border-bottom:1px solid var(--rule); }
.knowledge-reader-drawer .el-drawer__body { padding:0; overflow:hidden; }
@media(prefers-reduced-motion:reduce) { .knowledge-reader-drawer { transition:none !important; } }
</style>
