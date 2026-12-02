<script setup lang="ts">
import { onMounted, reactive, shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '../stores/auth'
import { useSystemStore } from '../stores/system'
import PageHeader from '../components/PageHeader.vue'
import AppIcon from '../components/AppIcon.vue'
const system=useSystemStore(),auth=useAuthStore(),router=useRouter()
onMounted(()=>system.refresh())
const services=[{key:'api',name:'API',sub:'FastAPI'},{key:'mysql',name:'数据库',sub:'MySQL'},{key:'neo4j',name:'图谱库',sub:'Neo4j'}]
function connected(key:string){return key==='api'?['ok','degraded'].includes(system.status):system.checks[key]==='ok'}
const passwordOpen=shallowRef(false),saving=shallowRef(false),form=reactive({current:'',next:'',confirm:''}),error=shallowRef('')
async function changePassword(){
 if(saving.value)return
 if(form.next.length<12){error.value='新密码至少 12 个字符';return}
 if(form.next!==form.confirm){error.value='两次新密码不一致';return}
 saving.value=true;error.value=''
 try{await auth.changePassword(form.current,form.next);passwordOpen.value=false;form.current=form.next=form.confirm='';ElMessage.success('密码已修改，请重新登录');await router.replace('/login')}
 catch(cause){error.value=cause instanceof Error?cause.message:'修改失败'}finally{saving.value=false}
}
function resetPasswordForm(){form.current=form.next=form.confirm='';error.value=''}
</script>
<template><div class="settings-page"><PageHeader title="系统"><el-button :loading="system.loading" @click="system.refresh"><AppIcon name="refresh" :size="15"/>检查连接</el-button></PageHeader><div class="service-grid"><section v-for="item in services" :key="item.key" class="service-tile"><div class="section-header"><AppIcon :name="item.key==='api'?'layers':'database'" :size="22"/><span class="service-status" :class="{good:connected(item.key)}">{{ system.loading?'检查中':connected(item.key)?'已连接':system.status==='unknown'?'未检查':'不可用' }}</span></div><h2>{{ item.name }}</h2><span>{{ item.sub }}</span><div class="service-line" :class="{connected:connected(item.key)}"><i/><i/><i/></div></section></div><div v-if="system.error" class="connection-alert" role="alert"><AppIcon name="alert" :size="16"/>后端服务未连接</div><section class="settings-group"><h2>工作空间</h2><dl class="property-list"><div><dt>知识库</dt><dd>Java 后端校招</dd></div><div><dt>数据存储</dt><dd>MySQL / Neo4j</dd></div><div><dt>文档正文提取</dt><dd>PDF / DOCX / PPTX / XLSX / 文本</dd></div><div><dt>模型知识抽取</dt><dd>由 LLM_* 配置决定</dd></div><div><dt>当前账号</dt><dd>{{ auth.user?.username }}</dd></div></dl><a href="http://127.0.0.1:8000/docs" target="_blank" rel="noopener noreferrer" class="text-button">接口文档<AppIcon name="external" :size="13"/></a></section><section class="settings-group reset-group"><div><h2>账号安全</h2><p>修改密码后，现有会话全部失效。</p></div><el-button @click="passwordOpen=true">修改密码</el-button></section><el-dialog v-model="passwordOpen" title="修改密码" width="min(440px,94vw)" @closed="resetPasswordForm"><form @submit.prevent="changePassword"><el-form label-position="top"><el-form-item label="当前密码"><el-input v-model="form.current" type="password" autocomplete="current-password" show-password/></el-form-item><el-form-item label="新密码"><el-input v-model="form.next" type="password" autocomplete="new-password" show-password maxlength="128"/></el-form-item><el-form-item label="确认新密码"><el-input v-model="form.confirm" type="password" autocomplete="new-password" show-password maxlength="128"/></el-form-item></el-form><p v-if="error" role="alert" class="login-error">{{ error }}</p><div class="dialog-actions"><el-button type="primary" native-type="submit" :loading="saving">保存密码</el-button></div></form></el-dialog></div></template>
