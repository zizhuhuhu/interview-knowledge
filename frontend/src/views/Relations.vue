<script setup lang="ts">
import { useInspectorNavigation } from '../composables/useInspectorNavigation'
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useAdminStore, type Relation } from '../stores/admin'
import PageHeader from '../components/PageHeader.vue'
import AppIcon from '../components/AppIcon.vue'
import StatusTag from '../components/StatusTag.vue'
const admin=useAdminStore(), query=ref(''), type=ref(''), drawer=ref(false)
const types=['IS_A','PART_OF','USES','REQUIRES','CONTRASTS_WITH']
const meanings:Record<string,string>={IS_A:'是一种',PART_OF:'组成部分',USES:'使用',REQUIRES:'理解前置',CONTRASTS_WITH:'对比'}
const form=reactive<Relation>({id:'',from:'',to:'',type:'USES',explanation:'',sourceId:'',applicability:'',status:'PUBLISHED'})
const rows=computed(()=>admin.data.relations.filter(r=>(!type.value||r.type===type.value)&&(!query.value||`${admin.knowledgeName(r.from)} ${admin.knowledgeName(r.to)}`.toLowerCase().includes(query.value.toLowerCase()))))
function open(item?:Relation){Object.assign(form,item?{...item}:{id:crypto.randomUUID(),from:'',to:'',type:'USES',explanation:'',sourceId:'',applicability:'',status:'PUBLISHED'});drawer.value=true}
const saving=ref(false)
async function save(){if(saving.value)return;saving.value=true;try{await persist()}finally{saving.value=false}}
async function persist(){
 if(!form.from||!form.to||!form.explanation.trim()||!form.sourceId){ElMessage.warning('请补全关系与来源');return}
 try {await admin.saveRelation(form);drawer.value=false;ElMessage.success('关系已保存')}
 catch(cause){ElMessage.error(cause instanceof Error?cause.message:'保存失败')}
}
const selectedId=ref('')
const selected=computed(()=>rows.value.find(r=>r.id===selectedId.value)??rows.value[0])
const { inspect, backToList }=useInspectorNavigation(selectedId,'.relation-workspace')
</script>
<template><div><PageHeader title="关系"><el-button type="primary" @click="open()"><AppIcon name="plus" :size="16"/>新建关系</el-button></PageHeader><div class="workspace-toolbar"><el-input v-model="query" placeholder="搜索知识关系" aria-label="搜索关系" clearable class="search-field"><template #prefix><AppIcon name="search" :size="16"/></template></el-input><el-select v-model="type" clearable placeholder="全部类型" class="scope-field" aria-label="关系类型"><el-option v-for="t in types" :key="t" :value="t" :label="meanings[t]"/></el-select><span class="result-count">{{ rows.length }} 条</span></div>
 <div class="split-workspace relation-workspace" :class="{'inspect-open':!!selectedId}"><section class="relation-directory" aria-label="关系目录"><button v-for="item in rows" :key="item.id" class="relation-entry" :class="{selected:selected?.id===item.id}" :aria-pressed="selected?.id===item.id" @click="inspect(item.id,$event)"><span class="relation-path"><span>{{ admin.knowledgeName(item.from) }}</span><span class="relation-connector"><small>{{ meanings[item.type] }}</small><i/><AppIcon name="right" :size="14"/></span><span>{{ admin.knowledgeName(item.to) }}</span></span><span class="row-metadata"><code>{{ item.type }}</code><span>{{ item.applicability }}</span><StatusTag :status="item.status"/></span></button><div v-if="!rows.length" class="empty-state"><h3>暂无匹配关系</h3><button class="text-button" @click="query='';type=''">清除筛选</button></div></section>
 <aside v-if="selected" class="relationship-inspector"><button class="mobile-inspector-close text-button" @click="backToList">返回列表<AppIcon name="x" :size="14"/></button><div class="inspector-heading"><span class="inspector-kicker">{{ meanings[selected.type] }}</span><button class="text-button" @click="open(selected)">编辑<AppIcon name="arrow" :size="14"/></button></div><h2>{{ admin.knowledgeName(selected.from) }}</h2><div class="relation-endpoint"><AppIcon name="down" :size="20"/><code>{{ selected.type }}</code></div><h2>{{ admin.knowledgeName(selected.to) }}</h2><p class="definition">{{ selected.explanation }}</p><dl class="property-list"><div><dt>适用条件</dt><dd>{{ selected.applicability||'—' }}</dd></div><div><dt>来源</dt><dd>{{ admin.sourceName(selected.sourceId) }}</dd></div></dl></aside></div>
<el-drawer v-model="drawer" title="关系详情" size="min(560px,100vw)"><el-form label-position="top"><el-form-item label="起点知识"><el-select v-model="form.from" placeholder="选择起点"><el-option v-for="k in admin.data.knowledge" :key="k.id" :value="k.id" :label="k.name"/></el-select></el-form-item><el-form-item label="关系类型"><el-select v-model="form.type"><el-option v-for="t in types" :key="t" :value="t" :label="`${t} · ${meanings[t]}`"/></el-select></el-form-item><el-form-item label="终点知识"><el-select v-model="form.to" placeholder="选择终点"><el-option v-for="k in admin.data.knowledge" :key="k.id" :value="k.id" :label="k.name"/></el-select></el-form-item><el-form-item label="关系说明"><el-input v-model="form.explanation" type="textarea" :rows="4"/></el-form-item><el-form-item label="公开资料来源"><el-select v-model="form.sourceId" placeholder="选择来源"><el-option v-for="s in admin.data.sources" :key="s.id" :value="s.id" :label="s.title"/></el-select></el-form-item><el-form-item label="适用条件"><el-input v-model="form.applicability"/></el-form-item></el-form><template #footer><el-button @click="drawer=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存关系</el-button></template></el-drawer></div></template>
