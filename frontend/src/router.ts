import { createRouter, createWebHistory } from 'vue-router'
import Overview from './views/Overview.vue'
import { useAuthStore } from './stores/auth'

export const navigation = [
  { path: '/overview', label: '知识空间', icon: 'layout', group: '工作空间' },
  { path: '/documents/upload', label: '上传文档', icon: 'upload', group: '文档处理' },
  { path: '/documents', label: '文档管理', icon: 'file', group: '文档处理' },
  { path: '/knowledge', label: '知识点管理', icon: 'book', group: '图谱内容' },
  { path: '/relations', label: '知识关系', icon: 'network', group: '图谱内容' },
  { path:'/users',label:'用户管理',icon:'users',group:'系统' },
  { path: '/user-documents', label: '用户简历', icon: 'file', group: '系统' },
  { path: '/system', label: '系统状态', icon: 'settings', group: '系统' },
]
export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/overview' },
    { path: '/user', redirect: '/user/home' },
    { path: '/user/resumes', redirect: '/user/home' },
    { path: '/user/:section(home|space|learning|profile|login)', component: () => import('./views/Member.vue'), meta: { member: true } },
    { path:'/user-documents',component:()=>import('./views/AdminResumes.vue') },
    { path:'/users',component:()=>import('./views/Users.vue') },
    { path: '/login', component: () => import('./views/Login.vue'), meta: { public: true } },
    { path: '/overview', component: Overview },
    { path: '/documents/upload', component: () => import('./views/Upload.vue') },
    { path: '/documents/:id/edit', component: () => import('./views/DocumentEdit.vue') },
    { path: '/documents', component: () => import('./views/Documents.vue') },
    { path: '/knowledge', component: () => import('./views/Knowledge.vue') },
    { path: '/relations', component: () => import('./views/Relations.vue') },
    { path: '/sources', redirect: '/documents' },
    { path: '/reviews', redirect: '/documents' },
    { path: '/system', component: () => import('./views/System.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/overview' },
  ],
  scrollBehavior: () => ({ top: 0 }),
})
router.afterEach(to => {
  const userTitles = { home: '首页', space: '知识空间', learning: '知识学习', profile: '账户设置', login: '用户登录' }
  const section = to.params.section as keyof typeof userTitles
  const title = to.meta.member ? userTitles[section] : to.path.startsWith('/documents/') && to.path.endsWith('/edit') ? '编辑文档' : navigation.find(item => item.path === to.path)?.label ?? '管理端'
  document.title = `${title} · 知序`
})
router.beforeEach(async to=>{
 if(to.meta.member)return true
 const auth=useAuthStore()
 await auth.ensure()
 if(!auth.ready)return true
 if(to.meta.public)return auth.isAuthenticated?'/overview':true
 if(!auth.isAuthenticated)return {path:'/login',query:{redirect:to.fullPath}}
 return true
})
