<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useAdminStore, type Source } from '../stores/admin'
import PageHeader from '../components/PageHeader.vue'
import AppIcon from '../components/AppIcon.vue'
import StatusTag from '../components/StatusTag.vue'
const admin=useAdminStore(),query=ref(''),dialog=ref(false)
const form=ref<Source>({id:'',title:'',publisher:'',type:'官方文档',url:'',locator:'',status:'AVAILABLE'})
const rows=computed(()=>admin.data.sources.filter(s=>`${s.title} ${s.publisher}`.toLowerCase().includes(query.value.toLowerCase())))
function hostname(url:string){try{return new URL(url).hostname}catch{return '地址待核对'}}
function open(item?:Source){Object.assign(form.value,item?{...item}:{id:crypto.randomUUID(),title:'',publisher:'',type:'官方文档',url:'',locator:'',status:'AVAILABLE'});dialog.value=true}
const saving=ref(false)
async function save(){if(saving.value)return;saving.value=true;try{await persist()}finally{saving.value=false}}
async function persist(){
 if(!form.value.title.trim()){ElMessage.warning('请填写资料名称');return}
 if(form.value.url){try{const url=new URL(form.value.url);if(!['http:','https:'].includes(url.protocol))throw new Error()}catch{ElMessage.warning('请输入有效的 HTTP 或 HTTPS 地址');return}}
 try {await admin.saveSource(form.value);dialog.value=false;ElMessage.success('来源已保存')}
 catch(cause){ElMessage.error(cause instanceof Error?cause.message:'保存失败')}
}
</script>
<template><div><PageHeader title="来源"><el-button type="primary" @click="open()"><AppIcon name="plus" :size="16"/>登记来源</el-button></PageHeader><div class="workspace-toolbar"><el-input v-model="query" placeholder="搜索资料或作者" aria-label="搜索资料" clearable class="search-field"><template #prefix><AppIcon name="search" :size="16"/></template></el-input><span class="result-count">{{ rows.length }} 份</span></div><section class="source-catalog" aria-label="来源目录"><article v-for="source in rows" :key="source.id" class="source-item"><div class="source-monogram">{{ source.publisher==='待补充'?'DS':source.publisher.slice(0,2).toUpperCase() }}</div><div class="source-body"><div class="inspector-heading"><span class="inspector-kicker">{{ source.type }}</span><StatusTag :status="source.status"/></div><h2><button class="title-button" @click="open(source)">{{ source.title }}</button></h2><p>{{ source.publisher }}<span class="middle-dot">·</span>{{ source.locator||'位置未填写' }}</p><div class="source-foot"><span>{{ admin.data.knowledge.filter(k=>k.sourceId===source.id).length }} 个知识</span><a v-if="source.url" :href="source.url" target="_blank" rel="noopener noreferrer" class="text-button">{{ hostname(source.url) }}<AppIcon name="external" :size="13"/></a><button v-else class="text-button" @click="open(source)">补充来源<AppIcon name="plus" :size="14"/></button></div></div></article><div v-if="!rows.length" class="empty-state"><h3>暂无匹配来源</h3><button class="text-button" @click="query=''">清除搜索</button></div></section>
<el-dialog v-model="dialog" title="登记资料来源" width="min(540px,94vw)"><el-form label-position="top"><el-form-item label="资料名称" required><el-input v-model="form.title"/></el-form-item><div class="form-grid"><el-form-item label="发布机构 / 作者"><el-input v-model="form.publisher"/></el-form-item><el-form-item label="资料类型"><el-select v-model="form.type"><el-option v-for="kind in ['官方文档','教材章节','技术文章']" :key="kind" :value="kind" :label="kind"/></el-select></el-form-item></div><el-form-item label="公开访问地址"><el-input v-model="form.url" placeholder="https://"/></el-form-item><el-form-item label="章节 / 页码 / 标题"><el-input v-model="form.locator"/></el-form-item></el-form><template #footer><el-button @click="dialog=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存来源</el-button></template></el-dialog></div></template>
