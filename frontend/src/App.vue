<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from './components/AppIcon.vue'
import { ElMessage, type InputInstance } from 'element-plus'
import { useAuthStore } from './stores/auth'
import { useAdminStore } from './stores/admin'
const route = useRoute(), router = useRouter(), admin = useAdminStore(), auth=useAuthStore()
const searchOpen = shallowRef(false), query = shallowRef('')
const searchField = shallowRef<InputInstance>()
function focusSearch(){ searchField.value?.focus() }
const links = [
 {path:'/overview',label:'空间',icon:'network'}, {path:'/documents',label:'文档',icon:'file'},
 {path:'/knowledge',label:'知识',icon:'book'}, {path:'/relations',label:'关系',icon:'layers'},
 {path:'/sources',label:'来源',icon:'library'},
]
const activePath = computed(()=>route.path.startsWith('/documents')?'/documents':route.path)
function search(){ searchOpen.value=false;router.push({path:'/knowledge',query:query.value.trim()?{q:query.value.trim()}: {}}) }
function keyboard(event:KeyboardEvent){if(auth.isAuthenticated&&((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k')){event.preventDefault();searchOpen.value=true}}
function expired(){auth.clear();admin.clear();if(route.path!=='/login')router.replace({path:'/login',query:{redirect:route.fullPath}})}
async function logout(){try{await auth.logout();admin.clear();await router.replace('/login')}catch(cause){ElMessage.error(cause instanceof Error?cause.message:'退出失败')}}
watch(()=>auth.isAuthenticated,logged=>{if(logged)admin.refresh().catch(()=>{});else admin.clear()},{immediate:true})
onMounted(()=>{window.addEventListener('keydown',keyboard);window.addEventListener('admin-auth-expired',expired)})
onUnmounted(()=>{window.removeEventListener('keydown',keyboard);window.removeEventListener('admin-auth-expired',expired)})
watch(()=>route.path,async()=>{await nextTick();document.querySelector<HTMLElement>('#main-content')?.focus({preventScroll:true})})
</script>
<template>
 <a class="skip-link" href="#main-content">跳至内容</a>
 <header v-if="auth.isAuthenticated" class="studio-header">
  <RouterLink to="/overview" class="studio-brand"><img src="/favicon.svg" alt=""/><strong>知序</strong></RouterLink>
  <nav aria-label="主导航" class="studio-nav"><RouterLink v-for="item in links" :key="item.path" :to="item.path" :class="{active:activePath===item.path}" :aria-current="activePath===item.path?'page':undefined"><AppIcon :name="item.icon" :size="16"/><span>{{ item.label }}</span></RouterLink></nav>
  <div class="studio-tools"><span class="demo-badge">{{ auth.user?.displayName }}</span><button class="icon-button" aria-label="搜索知识" @click="searchOpen=true"><AppIcon name="search"/></button><RouterLink to="/system" class="icon-button" :class="{active:route.path==='/system'}" aria-label="系统设置"><AppIcon name="settings"/></RouterLink><button class="icon-button" aria-label="退出登录" @click="logout"><AppIcon name="logout"/></button></div>
 </header>
 <main id="main-content" tabindex="-1" class="studio-main"><div v-if="!auth.ready" role="status" class="workspace-loading">正在连接服务…</div><div v-if="auth.isAuthenticated&&admin.error" role="alert" class="inline-error">{{ admin.error }} <button class="text-button" @click="admin.refresh().catch(()=>{})">重试</button></div><div v-if="auth.isAuthenticated&&admin.loading&&!admin.loaded" class="workspace-loading" role="status">正在加载知识库…</div><RouterView v-if="auth.ready&&(!auth.isAuthenticated||admin.loaded)" v-slot="{Component}"><Transition name="view" mode="out-in"><component :is="Component"/></Transition></RouterView></main>
 <el-dialog v-model="searchOpen" title="搜索知识" width="min(520px,94vw)" @opened="focusSearch"><form @submit.prevent="search"><el-input ref="searchField" v-model="query" class="command-input" placeholder="名称、别名" aria-label="搜索名称或别名" clearable/><div class="dialog-actions"><el-button type="primary" native-type="submit">搜索<AppIcon name="right" :size="15"/></el-button></div></form></el-dialog>
</template>
