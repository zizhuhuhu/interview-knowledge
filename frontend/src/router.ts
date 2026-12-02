import { createRouter, createWebHistory } from 'vue-router'
import Overview from './views/Overview.vue'
import { useAuthStore } from './stores/auth'

export const navigation = [
  { path: '/overview', label: '知识空间', icon: 'layout', group: '工作空间' },
  { path: '/documents/upload', label: '上传文档', icon: 'upload', group: '文档处理' },
  { path: '/documents', label: '文档管理', icon: 'file', group: '文档处理' },
  { path: '/knowledge', label: '知识点管理', icon: 'book', group: '图谱内容' },
  { path: '/relations', label: '知识关系', icon: 'network', group: '图谱内容' },
  { path: '/sources', label: '资料来源', icon: 'library', group: '图谱内容' },
  { path: '/system', label: '系统状态', icon: 'settings', group: '系统' },
]
export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/overview' },
    { path: '/login', component: () => import('./views/Login.vue'), meta: { public: true } },
    { path: '/overview', component: Overview },
    { path: '/documents/upload', component: () => import('./views/Upload.vue') },
    { path: '/documents', component: () => import('./views/Documents.vue') },
    { path: '/knowledge', component: () => import('./views/Knowledge.vue') },
    { path: '/relations', component: () => import('./views/Relations.vue') },
    { path: '/sources', component: () => import('./views/Sources.vue') },
    { path: '/reviews', redirect: '/documents' },
    { path: '/system', component: () => import('./views/System.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/overview' },
  ],
  scrollBehavior: () => ({ top: 0 }),
})
router.afterEach(to => {
  document.title = `${navigation.find(item => item.path === to.path)?.label ?? '管理端'} · 知序`
})
router.beforeEach(async to=>{
 const auth=useAuthStore()
 await auth.ensure()
 if(to.meta.public)return auth.isAuthenticated?'/overview':true
 if(!auth.isAuthenticated)return {path:'/login',query:{redirect:to.fullPath}}
 return true
})
