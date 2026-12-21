<script setup lang="ts">
import { computed, reactive, shallowRef, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useAdminStore, type Relation } from '../stores/admin'
import AppIcon from '../components/AppIcon.vue'
import StatusTag from '../components/StatusTag.vue'
import { relationMeanings } from '../utils/graphExplorer'
const admin=useAdminStore(), query=shallowRef(''), type=shallowRef(''), drawer=shallowRef(false)
const types=['IS_A','PART_OF','USES','REQUIRES','CONTRASTS_WITH']
const meanings=relationMeanings
const form=reactive<Relation>({id:'',from:'',to:'',type:'USES',explanation:'',sourceId:'',applicability:'',status:'PUBLISHED'})
const rows=computed(()=>admin.data.relations.filter(r=>(!type.value||r.type===type.value)&&(!query.value||`${admin.knowledgeName(r.from)} ${admin.knowledgeName(r.to)}`.toLowerCase().includes(query.value.toLowerCase()))))
function open(item?:Relation){selectedId.value='';Object.assign(form,item?{...item}:{id:crypto.randomUUID(),from:'',to:'',type:'USES',explanation:'',sourceId:'',applicability:'',status:'PUBLISHED'});drawer.value=true}
const saving=shallowRef(false)
async function save(){if(saving.value)return;saving.value=true;try{await persist()}finally{saving.value=false}}
async function persist(){
 if(!form.from||!form.to||!form.explanation.trim()||!form.sourceId){ElMessage.warning('请补全关系与来源');return}
 try {await admin.saveRelation(form);drawer.value=false;ElMessage.success('关系已保存')}
 catch(cause){ElMessage.error(cause instanceof Error?cause.message:'保存失败')}
}
const selectedId=shallowRef('')
const selected=computed(()=>admin.data.relations.find(r=>r.id===selectedId.value))
const detailOpen=computed({get:()=>!!selected.value,set:value=>{if(!value)selectedId.value=''}})
const page=shallowRef(1)
const pageRows=computed(()=>rows.value.slice((page.value-1)*15,page.value*15))
watch([query,type],()=>{page.value=1})
watch(()=>rows.value.length,()=>{page.value=Math.min(page.value,Math.max(1,Math.ceil(rows.value.length/15)))})
const graphLink=computed(()=>{
 const doc=admin.data.documents.find(d=>selected.value&&d.relationIds?.includes(selected.value.id))
 return `/overview?document=${doc?.id??'all'}&node=${selected.value?.from??''}`
})
</script>
<template><div><div class="workspace-toolbar"><el-input v-model="query" placeholder="搜索知识关系" aria-label="搜索关系" clearable class="search-field"><template #prefix><AppIcon name="search" :size="16"/></template></el-input><el-select v-model="type" clearable placeholder="全部类型" class="scope-field" aria-label="关系类型"><el-option v-for="t in types" :key="t" :value="t" :label="meanings[t]"/></el-select><span class="result-count">{{ rows.length }} 条</span><el-button type="primary" @click="open()"><AppIcon name="plus" :size="16"/>新建关系</el-button></div>
 <div class="mobile-collection" aria-label="关系目录"><article v-for="item in pageRows" :key="item.id" class="mobile-collection-row"><button class="mobile-relation-path" @click="selectedId=item.id"><strong>{{ admin.knowledgeName(item.from) }}</strong><span>{{ meanings[item.type] }}<AppIcon name="right" :size="15"/></span><strong>{{ admin.knowledgeName(item.to) }}</strong></button><p class="mobile-relation-summary">{{ item.explanation }}</p><div class="mobile-row-meta"><StatusTag :status="item.status"/><div class="table-actions"><button class="text-button" @click="selectedId=item.id">详情</button><button class="text-button" @click="open(item)">编辑</button></div></div></article><div v-if="!pageRows.length" class="empty-state"><h3>暂无匹配关系</h3></div></div>
 <div class="collection-table relation-table">
  <el-table :data="pageRows" row-key="id" empty-text="暂无匹配关系">
   <el-table-column label="起点知识" min-width="170"><template #default="{ row }"><button class="table-entity" @click="selectedId=row.id">{{ admin.knowledgeName(row.from) }}</button></template></el-table-column>
   <el-table-column label="关系" width="160"><template #default="{ row }"><span class="relation-type-label">{{ meanings[row.type] }}<AppIcon name="right" :size="16"/></span></template></el-table-column>
   <el-table-column label="终点知识" min-width="170"><template #default="{ row }"><button class="table-entity" @click="selectedId=row.id">{{ admin.knowledgeName(row.to) }}</button></template></el-table-column>
   <el-table-column label="说明" min-width="280" show-overflow-tooltip><template #default="{ row }"><span class="muted">{{ row.explanation }}</span></template></el-table-column>
   <el-table-column label="状态" width="100"><template #default="{ row }"><StatusTag :status="row.status"/></template></el-table-column>
   <el-table-column label="操作" width="120" fixed="right"><template #default="{ row }"><div class="table-actions"><button class="text-button" @click="selectedId=row.id">详情</button><button class="text-button" @click="open(row)">编辑</button></div></template></el-table-column>
  </el-table>
 </div>
 <div v-if="rows.length>15" class="collection-pagination"><span class="muted small">每页 15 条</span><el-pagination v-model:current-page="page" :page-size="15" :total="rows.length" layout="prev, pager, next"/></div>
 <el-drawer v-model="detailOpen" title="关系详情" size="min(600px,100vw)" destroy-on-close>
  <section v-if="selected" class="relation-detail">
   <div class="detail-endpoints"><RouterLink :to="`/knowledge?edit=${selected.from}`">{{ admin.knowledgeName(selected.from) }}</RouterLink><span>{{ meanings[selected.type] }}<AppIcon name="right" :size="20"/></span><RouterLink :to="`/knowledge?edit=${selected.to}`">{{ admin.knowledgeName(selected.to) }}</RouterLink></div>
   <p class="definition">{{ selected.explanation }}</p>
   <dl class="property-list"><div><dt>类型</dt><dd>{{ meanings[selected.type] }}</dd></div><div v-if="selected.applicability"><dt>适用条件</dt><dd>{{ selected.applicability }}</dd></div><div><dt>来源</dt><dd>{{ admin.sourceName(selected.sourceId) }}</dd></div><div><dt>状态</dt><dd><StatusTag :status="selected.status"/></dd></div></dl>
   <div class="detail-actions"><RouterLink :to="graphLink" class="button secondary">在图谱中查看<AppIcon name="network" :size="16"/></RouterLink><el-button type="primary" @click="open(selected)">编辑关系</el-button></div>
  </section>
 </el-drawer>
<el-drawer v-model="drawer" title="编辑关系" size="min(560px,100vw)"><el-form label-position="top"><el-form-item label="起点知识"><el-select v-model="form.from" placeholder="选择起点"><el-option v-for="k in admin.data.knowledge" :key="k.id" :value="k.id" :label="k.name"/></el-select></el-form-item><el-form-item label="关系类型"><el-select v-model="form.type"><el-option v-for="t in types" :key="t" :value="t" :label="meanings[t]"/></el-select></el-form-item><el-form-item label="终点知识"><el-select v-model="form.to" placeholder="选择终点"><el-option v-for="k in admin.data.knowledge" :key="k.id" :value="k.id" :label="k.name"/></el-select></el-form-item><el-form-item label="关系说明"><el-input v-model="form.explanation" type="textarea" :rows="4"/></el-form-item><el-form-item label="公开资料来源"><el-select v-model="form.sourceId" placeholder="选择来源"><el-option v-for="s in admin.data.sources" :key="s.id" :value="s.id" :label="s.title"/></el-select></el-form-item><el-form-item label="适用条件"><el-input v-model="form.applicability"/></el-form-item></el-form><template #footer><el-button @click="drawer=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存关系</el-button></template></el-drawer></div></template>
