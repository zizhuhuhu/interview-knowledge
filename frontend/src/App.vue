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
 {path:'/knowledge',label:'知识',icon:'book'}, {path:'/relations',label:'关系',icon:'layers'}, {path:'/users',label:'用户',icon:'users'}, {path:'/user-documents',label:'简历',icon:'file'},
]
const activePath = computed(()=>route.path.startsWith('/documents')?'/documents':route.path)
function search(){ searchOpen.value=false;router.push({path:'/knowledge',query:query.value.trim()?{q:query.value.trim()}: {}}) }
function keyboard(event:KeyboardEvent){if(!route.meta.member&&auth.isAuthenticated&&((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k')){event.preventDefault();searchOpen.value=true}}
function expired(){auth.clear();admin.clear();if(!route.meta.member&&route.path!=='/login')router.replace({path:'/login',query:{redirect:route.fullPath}})}
async function logout(){try{await auth.logout();admin.clear();await router.replace('/login')}catch(cause){ElMessage.error(cause instanceof Error?cause.message:'退出失败')}}
async function retryAuth(){await auth.ensure();if(auth.ready&&!auth.isAuthenticated)await router.replace({path:'/login',query:{redirect:route.fullPath}})}
watch(()=>auth.isAuthenticated,logged=>{if(logged)admin.refresh().catch(()=>{});else admin.clear()},{immediate:true})
onMounted(()=>{window.addEventListener('keydown',keyboard);window.addEventListener('admin-auth-expired',expired)})
onUnmounted(()=>{window.removeEventListener('keydown',keyboard);window.removeEventListener('admin-auth-expired',expired)})
watch(()=>route.path,async()=>{await nextTick();document.querySelector<HTMLElement>('#main-content')?.focus({preventScroll:true})})
</script>
<template>
 <RouterView v-if="route.meta.member"/>
 <template v-else>
 <a class="skip-link" href="#main-content">跳至内容</a>
 <aside v-if="auth.isAuthenticated" class="app-rail" aria-label="工作台导航">
  <RouterLink to="/overview" class="rail-brand" aria-label="知序首页"><img src="/favicon.svg" alt=""/><strong>知序</strong></RouterLink>
  <nav aria-label="主导航" class="rail-links"><RouterLink v-for="item in links" :key="item.path" :to="item.path" :class="{active:activePath===item.path}" :aria-current="activePath===item.path?'page':undefined"><AppIcon :name="item.icon" :size="21"/><span>{{ item.label }}</span></RouterLink></nav>
  <div class="rail-utilities"><RouterLink to="/system" class="rail-tool" :class="{active:route.path==='/system'}" aria-label="系统设置" title="系统设置"><AppIcon name="settings" :size="20"/></RouterLink><button class="rail-tool" aria-label="退出登录" title="退出登录" @click="logout"><AppIcon name="logout" :size="20"/></button><span class="rail-account" :title="auth.user?.displayName" :aria-label="auth.user?.displayName">{{ auth.user?.displayName?.slice(0,1) }}</span></div>
 </aside>
 <main id="main-content" tabindex="-1" class="studio-main" :class="{'space-layout':route.path==='/overview','has-rail':auth.isAuthenticated}"><div v-if="!auth.ready&&auth.error" role="alert" class="inline-error">{{ auth.error }} <button class="text-button" @click="retryAuth">重试</button></div><div v-else-if="!auth.ready" role="status" class="workspace-loading">正在连接服务…</div><div v-if="auth.isAuthenticated&&admin.error" role="alert" class="inline-error">{{ admin.error }} <button class="text-button" @click="admin.refresh().catch(()=>{})">重试</button></div><div v-if="auth.isAuthenticated&&admin.loading&&!admin.loaded" class="workspace-loading" role="status">正在加载知识库…</div><RouterView v-if="auth.ready&&(!auth.isAuthenticated||admin.loaded)" v-slot="{Component}"><Transition name="view" mode="out-in"><component :is="Component"/></Transition></RouterView></main>
 <el-dialog v-model="searchOpen" title="搜索知识" width="min(520px,94vw)" @opened="focusSearch"><form @submit.prevent="search"><el-input ref="searchField" v-model="query" class="command-input" placeholder="名称、别名" aria-label="搜索名称或别名" clearable/><div class="dialog-actions"><el-button type="primary" native-type="submit">搜索<AppIcon name="right" :size="15"/></el-button></div></form></el-dialog>
 </template>
</template>
