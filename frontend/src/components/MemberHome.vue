<script setup lang="ts">
import ResumeManager from './ResumeManager.vue'
import HomeNetworkBackground from './HomeNetworkBackground.vue'
import type { LearningRequest } from '../api/learning'
const props=defineProps<{request:LearningRequest;requestFile:(path:string)=>Promise<Blob>}>()
</script>

<template>
 <section class="member-home" aria-labelledby="home-title">
  <HomeNetworkBackground/>
  <div class="home-copy">
   <h1 id="home-title" class="reveal-line">
    <span class="reveal-text">构建你的<span class="accent-line">专属知识体系</span></span>
   </h1>
   <p class="home-description reveal-line">
    <span class="reveal-text">从简历出发，串联零散知识，让技术学习与面试准备更有方向。</span>
   </p>
   <div class="home-upload">
    <ResumeManager :request="props.request" :request-file="props.requestFile"/>
   </div>
  </div>
 </section>
</template>

<style scoped>
.member-home{width:100%;min-width:0;min-height:calc(100dvh - var(--topbar-height) - clamp(28px,4vh,52px) * 2 - 1px);display:grid;justify-items:center;align-items:center;padding-block:clamp(12px,3vh,32px);box-sizing:border-box}
.member-home{position:relative;isolation:isolate}
.home-copy{position:relative;z-index:1;width:min(100%,680px);min-width:0}
.home-copy h1{margin:0;text-align:center;font-size:clamp(32px,4vw,52px);line-height:1.24;letter-spacing:-.045em;font-weight:650;color:var(--text)}
.accent-line{color:var(--accent)}
.home-description{margin:20px 0 30px;text-align:center;font-size:clamp(14px,1.15vw,17px);line-height:1.85;color:var(--muted)}
.reveal-line{display:block;overflow:hidden;padding-block:2px}
.reveal-text{display:block;animation:line-reveal .65s cubic-bezier(.22,1,.36,1) both}
.home-description .reveal-text{animation-delay:.18s}
.home-upload{animation:upload-reveal .65s cubic-bezier(.22,1,.36,1) .36s both}
.home-upload :deep(.resume-dropzone){min-height:195px;gap:10px;padding:22px 14px;background:var(--raised);border-color:color-mix(in srgb,var(--accent) 40%,var(--border))}
.home-upload :deep(.resume-dropzone:hover),.home-upload :deep(.resume-dropzone.dragging){background:var(--active);border-color:var(--accent)}
.home-upload :deep(.upload-cloud){width:48px;height:48px;border-radius:12px}
.home-upload :deep(.upload-cloud svg){width:25px;height:25px}
.home-upload :deep(.resume-dropzone strong){font-size:15px}
.home-upload :deep(.choose-file-label){background:var(--accent);border-color:var(--accent);color:var(--accent-fg);padding:7px 20px}
@keyframes line-reveal{from{opacity:0;transform:translateY(100%)}to{opacity:1;transform:translateY(0)}}
@keyframes upload-reveal{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:translateY(0)}}
@media(prefers-reduced-motion:reduce){.reveal-text,.home-upload{animation:none}}
@media(max-width:640px){.member-home{min-height:calc(100dvh - var(--topbar-height) - 49px);padding-block:16px}.home-description{margin:16px 0 24px}.home-upload :deep(.resume-dropzone){min-height:180px}.home-copy h1{font-size:clamp(28px,8vw,40px)}}
</style>
