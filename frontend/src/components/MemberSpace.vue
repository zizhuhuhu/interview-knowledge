<script setup lang="ts">
import {onMounted,onBeforeUnmount,shallowRef,watch} from 'vue'
import {useRouter} from 'vue-router'
import AppIcon from './AppIcon.vue'
import type {LearningRequest} from '../api/learning'
type SpaceDocument={id:string;name:string;scope:string;status:string;stage:string;progress:number;knowledgeCount:number;hasCover?:boolean;relationCount:number;createdAt:string}
type SpaceResume={id:string;name:string;byteSize:number;status:string;parseStatus?:string;parseStage?:string;parseProgress?:number;matchedKnowledgeCount?:number;extractedSkillCount?:number;createdAt:string}
type SpaceData={documents:SpaceDocument[];resumes:SpaceResume[]}
const props=defineProps<{request:LearningRequest;requestFile:(path:string)=>Promise<Blob>;active:boolean}>()
const router=useRouter()
const data=shallowRef<SpaceData>({documents:[],resumes:[]})
const loaded=shallowRef(false),loading=shallowRef(false),error=shallowRef('')
const covers=shallowRef<Record<string,string>>({})
const coverTimes=new Map<string,number>(),coverPending=new Set<string>()
const coverTTL=60_000
let alive=true,requestPending:Promise<void>|null=null,coverGeneration=0
let validCovers=new Set<string>()
function removeCover(id:string){
 const previous=covers.value[id]
 if(previous){const next={...covers.value};delete next[id];covers.value=next;URL.revokeObjectURL(previous)}
 coverTimes.delete(id)
}
function syncCovers(documents:SpaceDocument[]){
 validCovers=new Set(documents.filter(item=>item.hasCover).map(item=>item.id))
 for(const id of Object.keys(covers.value))if(!validCovers.has(id))removeCover(id)
 const queue=documents.filter(item=>item.hasCover&&!coverPending.has(item.id)&&(!covers.value[item.id]||Date.now()-(coverTimes.get(item.id)??0)>=coverTTL))
 const current=++coverGeneration
 void Promise.all(Array.from({length:Math.min(4,queue.length)},async()=>{
  while(alive&&current===coverGeneration&&queue.length){
   const item=queue.shift()!
   if(coverPending.has(item.id)||!validCovers.has(item.id))continue
   coverPending.add(item.id)
   try{
    const blob=await props.requestFile('/user/space/documents/'+encodeURIComponent(item.id)+'/cover')
    if(!alive||!validCovers.has(item.id))continue
    const previous=covers.value[item.id]
    covers.value={...covers.value,[item.id]:URL.createObjectURL(blob)}
    coverTimes.set(item.id,Date.now())
    if(previous)URL.revokeObjectURL(previous)
   }catch{/* Keep the current cover or fallback. */}
   finally{coverPending.delete(item.id)}
  }
 }))
}
onBeforeUnmount(()=>{
 alive=false;coverGeneration++
 for(const url of Object.values(covers.value))URL.revokeObjectURL(url)
 covers.value={};coverTimes.clear();validCovers.clear()
})
const date=(value:string)=>new Date(value).toLocaleDateString('zh-CN')
const size=(n:number)=>n>=1048576?(n/1048576).toFixed(1)+' MB':(n/1024).toFixed(1)+' KB'
const ext=(name:string)=>name.split('.').pop()?.toUpperCase()||'PDF'
function resumeStatusText(item:SpaceResume){
 if(item.status==='DELETE_PENDING')return '待删除'
 if(item.parseStatus==='PARSED')return '个人简历 · 已解析'
 if(item.parseStatus==='QUEUED'||item.parseStatus==='RUNNING')return item.parseStage||'解析中'
 if(item.parseStatus==='FAILED')return '解析失败'
 return '个人简历 · 待解析'
}
function load(){
 if(requestPending)return requestPending
 loading.value=true;error.value=''
 requestPending=(async()=>{
  try{
   const result=await props.request<SpaceData>('/user/space')
   if(!alive)return
   data.value=result;loaded.value=true
   syncCovers(result.documents)
  }catch(e){if(alive)error.value=e instanceof Error?e.message:'知识空间加载失败'}
  finally{if(alive)loading.value=false;requestPending=null}
 })()
 return requestPending
}
function openDocument(item:SpaceDocument){void router.push({path:'/user/learning',query:{document:item.id}})}
function openResume(item:SpaceResume){void router.push({path:'/user/learning',query:{resume:item.id}})}
onMounted(()=>void load())
watch(()=>props.active,active=>{if(active)void load()})
</script>
<template>
 <section class="member-space">
  <p v-if="error" class="inline-error" role="alert">{{error}} <button class="text-button" @click="load">重试</button></p>
  <div v-if="!loaded&&!error" class="space-skeleton" role="status" aria-label="正在加载知识空间" :aria-busy="loading">
   <div class="section-title"><h2>知识文档</h2></div>
   <div class="space-card-grid" aria-hidden="true">
    <div v-for="i in 3" :key="i" class="space-skeleton-card"><div class="skeleton-cover"/><div class="skeleton-line"/><div class="skeleton-line short"/></div>
   </div>
   <div class="section-title skeleton-resume-heading"><h2>我的简历</h2></div>
   <div class="skeleton-resume" aria-hidden="true"/>
  </div>
  <template v-if="loaded">
  <section class="member-space-section" aria-labelledby="space-documents-heading">
   <div class="section-title"><h2 id="space-documents-heading">知识文档</h2></div>
   <div v-if="data.documents.length" class="space-card-grid">
    <button v-for="item in data.documents" :key="item.id" class="space-card document-card" @click="openDocument(item)">
     <span class="document-cover" :data-tone="item.scope.toLowerCase().includes('redis')?'redis':item.scope.toLowerCase().includes('mysql')?'mysql':item.scope.toLowerCase().includes('java')?'java':'default'">
      <span v-if="!covers[item.id]" class="cover-placeholder"><AppIcon name="book" :size="30"/><strong>{{item.scope||'知识文档'}}</strong></span>
      <img v-if="covers[item.id]" :src="covers[item.id]" alt="" decoding="async" @error="removeCover(item.id)"/>
     </span>
     <span class="space-card-title">{{item.name}}</span>
     <span class="space-card-meta">{{item.scope||'知识文档'}}</span>
     <span class="space-card-footer"><span>{{item.knowledgeCount}} 个知识点</span><span>{{date(item.createdAt)}}</span></span>
     <span class="space-card-open">进入学习<AppIcon name="arrow" :size="14"/></span>
    </button>
   </div>
   <div v-else class="member-space-empty"><AppIcon name="library" :size="22"/><span>暂无可学习的知识文档</span></div>
  </section>
  <section class="member-space-section" aria-labelledby="space-resumes-heading">
   <div class="section-title"><h2 id="space-resumes-heading">我的简历</h2></div>
   <div v-if="data.resumes.length" class="space-card-grid">
    <button v-for="item in data.resumes" :key="item.id" class="space-card document-card" @click="openResume(item)">
     <span class="document-cover" data-tone="resume">
      <svg class="resume-cover-art" viewBox="0 0 240 135" fill="none" aria-hidden="true">
       <rect x="26" y="20" width="76" height="95" rx="8" fill="#ffffff" stroke="#a6d1d4" stroke-width="1.5"/>
       <rect x="38" y="34" width="24" height="6" rx="3" fill="#087e8b" fill-opacity="0.7"/>
       <rect x="38" y="48" width="52" height="5" rx="2.5" fill="#c7e0e2"/>
       <rect x="38" y="59" width="42" height="5" rx="2.5" fill="#d7eaec"/>
       <rect x="38" y="74" width="50" height="5" rx="2.5" fill="#c7e0e2"/>
       <rect x="38" y="85" width="36" height="5" rx="2.5" fill="#d7eaec"/>
       <path d="M102 52 C124 52, 128 38, 152 38" stroke="#087e8b" stroke-opacity="0.45" stroke-width="1.6"/>
       <path d="M102 68 C126 68, 130 70, 156 70" stroke="#087e8b" stroke-opacity="0.65" stroke-width="1.8"/>
       <path d="M102 86 C124 86, 130 100, 154 100" stroke="#3b6e98" stroke-opacity="0.45" stroke-width="1.6"/>
       <path d="M168 44 L196 58 M172 70 L198 66 M168 96 L196 74" stroke="#7ebdc2" stroke-width="1.4" stroke-dasharray="3 3"/>
       <circle cx="160" cy="38" r="10" fill="#ffffff" stroke="#087e8b" stroke-width="1.8"/>
       <circle cx="160" cy="38" r="3.5" fill="#087e8b"/>
       <circle cx="164" cy="70" r="12" fill="#087e8b"/>
       <circle cx="164" cy="70" r="4" fill="#ffffff"/>
       <circle cx="162" cy="100" r="10" fill="#ffffff" stroke="#3b6e98" stroke-width="1.8"/>
       <circle cx="162" cy="100" r="3.5" fill="#3b6e98"/>
       <circle cx="204" cy="64" r="9" fill="#ffffff" stroke="#24714f" stroke-width="1.6"/>
       <circle cx="204" cy="64" r="3" fill="#24714f"/>
      </svg>
      <span class="resume-cover-badge">{{ext(item.name)}}</span>
     </span>
     <span class="space-card-title" :title="item.name">{{item.name}}</span>
     <span class="space-card-meta">{{resumeStatusText(item)}}</span>
     <span class="space-card-footer"><span>{{item.parseStatus==='PARSED'?`${item.matchedKnowledgeCount??0} 个知识点`:size(item.byteSize)}}</span><span>{{date(item.createdAt)}}</span></span>
     <span class="space-card-open">进入学习<AppIcon name="arrow" :size="14"/></span>
    </button>
   </div>
   <div v-else class="member-space-empty resume-space-empty">暂无上传简历</div>
  </section>
  </template>
 </section>
</template>
<style scoped>
.member-space{width:100%;min-width:0}
.member-space-section + .member-space-section{margin-top:28px}
.section-title{display:flex;align-items:center;margin-bottom:14px}
.section-title h2{font-size:17px;font-weight:600}
.space-card-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,260px),1fr));gap:16px}
.space-card{position:relative;display:flex;flex-direction:column;align-items:flex-start;min-height:190px;padding:20px;text-align:left;border:1px solid var(--border);border-radius:12px;background:var(--surface);box-shadow:0 3px 10px rgb(26 48 60 / 4%);transition:transform .18s ease,box-shadow .18s ease,border-color .18s ease}
.space-card:hover{transform:translateY(-3px);border-color:var(--accent);box-shadow:0 12px 28px rgb(26 48 60 / 10%)}
.space-card-icon{display:grid;place-items:center;width:42px;height:42px;border-radius:11px;margin-bottom:15px}
.space-card-icon.document{background:var(--active);color:var(--accent)}
.space-card-icon.resume{background:var(--raised);color:var(--muted)}
.space-card-title{max-width:100%;font-size:14px;font-weight:600;color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.space-card-meta{margin-top:6px;color:var(--muted);font-size:12px}
.space-card-footer{display:flex;justify-content:space-between;gap:10px;width:100%;margin-top:auto;padding-top:15px;color:var(--muted);font-size:11px}
.space-card-open{display:flex;align-items:center;gap:5px;margin-top:12px;color:var(--accent);font-size:12px}
.member-space-empty,.member-space-loading{display:flex;align-items:center;gap:10px;min-height:88px;padding:20px;border:1px dashed var(--border);border-radius:10px;color:var(--muted);font-size:13px}
@media(max-width:640px){.space-card-grid{grid-template-columns:1fr}}

/* Unify document and resume cards into the same compact 5-column cover grid. */
.member-space-section .space-card-grid,.space-skeleton .space-card-grid{grid-template-columns:repeat(auto-fill,minmax(min(100%,190px),1fr));gap:14px}
.document-card{overflow:hidden;padding:0 14px 14px;min-height:0;border-radius:10px}
.document-card .space-card-footer{padding-top:10px;gap:6px}
.document-card .space-card-open{margin-top:8px}
.document-card .space-card-meta{margin-top:4px}
.document-cover{display:grid;place-items:center;position:relative;width:calc(100% + 28px);margin:0 -14px 12px;aspect-ratio:16/9;overflow:hidden;background:linear-gradient(130deg,#e5f3ef,#c3dfdf);color:#17696e}
@media(min-width:641px){.member-space-section .space-card-grid,.space-skeleton .space-card-grid{grid-template-columns:repeat(auto-fill,minmax(190px,1fr));max-width:1240px}}
@media(max-width:420px){.member-space-section .space-card-grid,.space-skeleton .space-card-grid{grid-template-columns:1fr}}
.document-cover[data-tone="redis"]{background:linear-gradient(130deg,#f7e9e7,#ecd4cf);color:#9d4a40}
.document-cover[data-tone="mysql"]{background:linear-gradient(130deg,#e5edf5,#cbddeb);color:#366989}
.document-cover[data-tone="java"]{background:linear-gradient(130deg,#f8efe2,#e8d9c1);color:#886137}
.document-cover[data-tone="resume"]{background:linear-gradient(135deg,#ecf7f6,#d5ecec);color:#087e8b}
.resume-cover-art{width:100%;height:100%;display:block}
.resume-cover-badge{position:absolute;top:8px;right:8px;padding:1px 6px;border-radius:4px;background:rgb(255 255 255 / 88%);color:var(--accent);font-size:10px;font-weight:600;letter-spacing:.04em}
.document-cover img{display:block;width:100%;height:100%;object-fit:cover;position:absolute;inset:0}
.cover-placeholder{display:grid;justify-items:center;gap:8px;font-size:13px;letter-spacing:.02em}
.cover-placeholder svg{width:25px;height:25px}
.resume-space-empty{justify-content:center;text-align:center;font-size:12px;color:var(--muted)}
.space-skeleton-card{overflow:hidden;min-height:210px;border:1px solid var(--border);border-radius:10px;background:var(--surface)}
.skeleton-cover{aspect-ratio:16/9;background:var(--ground)}
.skeleton-line{height:12px;width:55%;margin:18px 20px 0;border-radius:4px;background:var(--ground)}
.skeleton-line.short{width:32%;margin-top:12px}
.skeleton-resume-heading{margin-top:28px}
.skeleton-resume{height:88px;border-radius:10px;background:var(--raised)}
.space-skeleton-card,.skeleton-resume{animation:space-pulse 1.5s ease-in-out infinite alternate}
@keyframes space-pulse{from{opacity:.55}to{opacity:1}}
@media(prefers-reduced-motion:reduce){.space-skeleton-card,.skeleton-resume{animation:none}}
</style>