<script setup lang="ts">
import {computed,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {ElMessage} from 'element-plus'
import AppIcon from './AppIcon.vue'

const model=defineModel<File|undefined>()
const props=withDefaults(defineProps<{disabled?:boolean;existingUrl?:string;minimal?:boolean;variant?:'default'|'upload'}>(),{minimal:false,variant:'default'})
const input=ref<HTMLInputElement>(),preview=shallowRef('')
watch(model,file=>{if(preview.value)URL.revokeObjectURL(preview.value);preview.value=file?URL.createObjectURL(file):''},{immediate:true})
onBeforeUnmount(()=>{if(preview.value)URL.revokeObjectURL(preview.value)})
const shown=computed(()=>preview.value||props.existingUrl||'')
function choose(event:Event){
 const target=event.target as HTMLInputElement,file=target.files?.[0]
 target.value=''
 if(!file)return
 if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>5*1024*1024||!file.size){ElMessage.warning('请选择不超过 5 MB 的 JPG、PNG 或 WebP 图片');return}
 model.value=file
}
function remove(){model.value=undefined}
</script>
<template>
 <div class="cover-picker" :class="{'cover-picker-minimal':props.minimal,'cover-picker-upload':props.variant==='upload'}">
  <input ref="input" type="file" accept="image/jpeg,image/png,image/webp" hidden @change="choose"/>
  <button type="button" class="cover-picker-preview" :disabled="disabled" :title="shown?'点击图片更换封面':'添加文档封面'" aria-label="选择或更换文档封面" @click="input?.click()">
   <img v-if="shown" :src="shown" alt="文档封面预览"/>
   <span v-else class="cover-picker-placeholder"><AppIcon name="plus" :size="22"/><span>添加封面</span></span>
  </button>
  <div v-if="props.variant==='upload'&&shown" class="cover-picker-actions">
   <button type="button" :disabled="disabled" @click.stop="input?.click()">更换图片</button>
   <button type="button" :disabled="disabled" @click.stop="remove">移除图片</button>
  </div>
  <p v-if="props.variant==='upload'" class="cover-picker-upload-hint">JPG / PNG / WebP · 最大 5 MB</p>
  <div v-else-if="!props.minimal" class="cover-picker-info">
   <span>建议使用 16:9 横版图片</span>
   <small>JPG、PNG、WebP · 最大 5 MB</small>
   <small v-if="model">{{model.name}}</small>
   <div><el-button size="small" :disabled="disabled" @click="input?.click()">{{shown?'更换图片':'选择图片'}}</el-button><el-button v-if="model" size="small" text :disabled="disabled" @click="remove">取消选择</el-button></div>
  </div>
 </div>
</template>
<style scoped>
.cover-picker{display:flex;align-items:center;gap:16px;width:100%;flex-wrap:wrap}
.cover-picker-preview{width:176px;aspect-ratio:16/9;display:grid;place-items:center;overflow:hidden;border:1px dashed var(--border);border-radius:8px;background:var(--raised);color:var(--accent);padding:0}
.cover-picker-preview:not(:disabled){cursor:pointer}
.cover-picker-preview:hover{border-color:var(--accent)}
.cover-picker-minimal .cover-picker-preview{width:176px;max-width:100%}
.cover-picker-preview img{width:100%;height:100%;object-fit:cover;background:var(--raised)}
.cover-picker-placeholder{display:grid;justify-items:center;gap:7px;font-size:12px}
.cover-picker-info{display:grid;gap:5px;line-height:1.5;font-size:12px;color:var(--text);min-width:0}
.cover-picker-info small{font-size:11px;color:var(--muted);overflow-wrap:anywhere}
.cover-picker-upload{position:relative;display:grid;justify-items:start;gap:8px;width:100%;max-width:420px}
.cover-picker-upload .cover-picker-preview{width:100%;max-width:420px;aspect-ratio:16/9;border-radius:9px}
.cover-picker-upload .cover-picker-preview img{object-fit:cover}
.cover-picker-upload .cover-picker-preview:has(img){border-style:solid;background:var(--surface)}
.cover-picker-actions{position:absolute;left:10px;right:10px;bottom:38px;display:flex;justify-content:center;gap:8px;pointer-events:none}
.cover-picker-actions button{pointer-events:auto;padding:7px 13px;border:1px solid rgba(255,255,255,.72);border-radius:6px;background:rgba(255,255,255,.94);color:var(--text);font-size:12px;cursor:pointer;box-shadow:0 1px 4px rgba(0,0,0,.12)}
.cover-picker-actions button:disabled{opacity:.5;cursor:default}
.cover-picker-upload-hint{margin:0;color:var(--muted);font-size:11px;line-height:1.5}
@media(hover:hover){.cover-picker-actions button:not(:disabled):hover{background:#fff;border-color:var(--accent);color:var(--accent)}}
</style>
