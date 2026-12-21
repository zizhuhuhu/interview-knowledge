<script setup lang="ts">
import { onMounted,onUnmounted,shallowRef,watch } from 'vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import {request} from '../api/client'
import AppIcon from '../components/AppIcon.vue'

interface Row { id:string; email:string; displayName:string; active:boolean; createdAt:string; lastLogin:string|null }
const rows=shallowRef<Row[]>([]), total=shallowRef(0),page=shallowRef(1)
const query=shallowRef(''),status=shallowRef(''),busy=shallowRef(''),error=shallowRef('')
const date=(iso:string|null)=>iso?new Date(iso).toLocaleString('sv-SE').slice(0,16):'—'
let sequence=0,timer:ReturnType<typeof setInterval>,debounce:ReturnType<typeof setTimeout>
async function load(){
 const id=++sequence
 const params=new URLSearchParams({q:query.value.trim(),page:String(page.value)})
 if(status.value)params.set('active',status.value)
 try{
  const result=await request<{items:Row[];total:number}>('/admin/users?'+params)
  if(id!==sequence)return
  error.value='';rows.value=result.items;total.value=result.total
  page.value=Math.min(page.value,Math.max(1,Math.ceil(total.value/12)))
 }catch(e){if(id===sequence)error.value=e instanceof Error?e.message:'读取失败'}
}
async function toggle(row:Row){
 if(busy.value)return
 if(row.active)try{await ElMessageBox.confirm('禁用后，该用户的所有登录会话都将失效。','禁用 '+row.email+'？',{confirmButtonText:'禁用',cancelButtonText:'取消'})}catch{return}
 busy.value=row.id
 try{
  await request('/admin/users/'+row.id,{method:'PATCH',body:JSON.stringify({active:!row.active})})
  await load()
 }catch(e){ElMessage.error(e instanceof Error?e.message:'操作失败')}finally{busy.value=''}
}
watch([query,status],()=>{page.value=1;clearTimeout(debounce);debounce=setTimeout(load,250)})
watch(page,load)
onMounted(()=>{void load();timer=setInterval(()=>{if(!document.hidden)void load()},10000)})
onUnmounted(()=>{sequence++;clearTimeout(debounce);clearInterval(timer)})
</script>
<template>
 <section>
  <div class="workspace-toolbar">
   <el-input v-model="query" clearable placeholder="搜索昵称或邮箱" aria-label="搜索昵称或邮箱" class="search-field"><template #prefix><AppIcon name="search" :size="16"/></template></el-input>
   <el-select v-model="status" aria-label="用户状态" class="scope-field"><el-option label="全部状态" value=""/><el-option label="正常" value="true"/><el-option label="已禁用" value="false"/></el-select>
   <button class="text-button" style="margin-left:auto" @click="load"><AppIcon name="refresh" :size="15"/>刷新</button>
   <RouterLink to="/user-documents" class="text-button">用户简历<AppIcon name="file" :size="15"/></RouterLink>
   <RouterLink to="/user/login" target="_blank" class="text-button">用户端<AppIcon name="arrow" :size="15"/></RouterLink>
  </div>
  <p v-if="error" class="inline-error" role="alert">{{error}}</p>
  <div class="collection-table">
   <el-table :data="rows" row-key="id" empty-text="暂无用户">
    <el-table-column label="昵称" prop="displayName" min-width="140" show-overflow-tooltip/>
    <el-table-column label="邮箱" prop="email" min-width="240" show-overflow-tooltip/>
    <el-table-column label="注册时间" width="175"><template #default="{row}">{{date(row.createdAt)}}</template></el-table-column>
    <el-table-column label="最近登录" width="175"><template #default="{row}">{{date(row.lastLogin)}}</template></el-table-column>
    <el-table-column label="状态" width="116"><template #default="{row}"><span class="status-tag" :class="row.active?'good':'bad'"><i/>{{row.active?'正常':'已禁用'}}</span></template></el-table-column>
    <el-table-column label="操作" width="90"><template #default="{row}"><button class="text-button" :disabled="!!busy" @click="toggle(row)">{{row.active?'禁用':'启用'}}</button></template></el-table-column>
   </el-table>
  </div>
  <el-pagination v-if="total>12" v-model:current-page="page" class="collection-pagination" :page-size="12" :total="total" layout="prev, pager, next"/>
 </section>
</template>
