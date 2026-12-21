<script setup lang="ts">
import {computed,nextTick,onUnmounted,onMounted,reactive,shallowRef,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {createAuthTransport,ApiError,type AdminUser,type AuthResult} from '../api/authTransport'
import {ElMessage} from 'element-plus'
import {Camera,Mail,LockKeyhole} from 'lucide-vue-next'
import MemberHome from '../components/MemberHome.vue'
import MemberSpace from '../components/MemberSpace.vue'
import MemberLearning from '../components/MemberLearning.vue'
import AppIcon from '../components/AppIcon.vue'

const route=useRoute(),router=useRouter()
const member=shallowRef<AdminUser|null>(null)
const mode=shallowRef<'password'|'login'|'register'|'reset'>('password')
const form=reactive({email:'',password:'',displayName:'',code:''})
const busy=shallowRef(false),sending=shallowRef(false),checking=shallowRef(true),error=shallowRef(''),seconds=shallowRef(0)
const section = computed(() => route.params.section)
const workspace = computed(() => member.value && !checking.value)
const returnTo = () => route.query.next === '/user/profile' ? '/user/profile' : '/user/home'
const pageHeading = shallowRef<HTMLElement>()
watch(() => [section.value, workspace.value], async ([current, signedIn], [, wasSignedIn]) => {
 if (!signedIn || !wasSignedIn || current === 'login') return
 await nextTick()
 pageHeading.value?.focus({ preventScroll: true })
})
const requestFile=async (path:string)=>(await auth.send(path)).blob()
const heading=computed(()=>mode.value==='reset'?'重置密码':mode.value==='register'?'创建账号':'登录知序')
const channel=typeof BroadcastChannel==='undefined'?null:new BroadcastChannel('zhixu.member')
const auth=createAuthTransport({
 tokenKey:'zhixu.member.access',storage:sessionStorage,
 fetch:(url,options)=>fetch(String(url).replace('/api/v1/auth/','/api/v1/user/auth/'),options),
 withAuthLock:async action=>navigator.locks?await navigator.locks.request('zhixu.member',action):await action(),
 onExpired:clear,onLogout:()=>channel?.postMessage('logout')
})
function clear(){
 member.value=null
 if(route.path !== '/user/login') {
  const next = route.path === '/user/profile' ? route.path : undefined
  void router.replace({ path: '/user/login', query: next ? { next } : {} })
 }
}
if(channel)channel.onmessage=()=>{auth.setAccessToken('');clear()}
const profileName=shallowRef(''),profileBusy=shallowRef(false),passwordOpen=shallowRef(false)
const profileTab=shallowRef<'personal'|'security'>('personal')
watch(section, current=>{if(current==='profile')profileTab.value='personal'})
const avatarInput=shallowRef<HTMLInputElement>(),avatarBusy=shallowRef(false),avatarUrl=shallowRef('')
const avatarSrc=computed(()=>avatarUrl.value||'/avatar-default.svg')
let avatarGeneration=0
function clearAvatar(){if(avatarUrl.value)URL.revokeObjectURL(avatarUrl.value);avatarUrl.value=''}
watch(()=>member.value?.id+':'+(member.value?.avatarVersion??''),async()=>{
 const current=++avatarGeneration
 clearAvatar()
 if(!member.value?.avatarVersion)return
 try{const blob=await requestFile('/user/profile/avatar');if(current===avatarGeneration)avatarUrl.value=URL.createObjectURL(blob)}
 catch{/* Default avatar remains available if storage cannot be read. */}
},{immediate:true})
async function chooseAvatar(event:Event){
 const input=event.target as HTMLInputElement,file=input.files?.[0]
 input.value=''
 if(!file||avatarBusy.value)return
 if(!['image/jpeg','image/png','image/webp'].includes(file.type)||!file.size||file.size>5*1024*1024){ElMessage.warning('请选择不超过 5 MB 的 JPG、PNG 或 WebP 图片');return}
 avatarBusy.value=true
 try{const body=new FormData();body.append('avatar',file);const data=await auth.request<{user:AdminUser}>('/user/profile/avatar',{method:'PUT',body});member.value=data.user;ElMessage.success('头像已更新')}
 catch(e){ElMessage.error(e instanceof Error?e.message:'头像上传失败')}
 finally{avatarBusy.value=false}
}
const passwordForm=reactive({current:'',next:'',confirm:''})
const passwordError=shallowRef('')
watch(()=>member.value?.displayName,name=>{profileName.value=name??''},{immediate:true})
async function saveProfile(){
 if(profileBusy.value||!profileName.value.trim())return
 profileBusy.value=true
 try{const data=await auth.request<{user:AdminUser}>('/user/profile',{method:'PATCH',body:JSON.stringify({displayName:profileName.value.trim()})});member.value=data.user;ElMessage.success('昵称已更新')}
 catch(e){ElMessage.error(e instanceof Error?e.message:'保存失败')}finally{profileBusy.value=false}
}
async function changePassword(){
 if(profileBusy.value)return
 passwordError.value=''
 if(passwordForm.next.length<10){passwordError.value='新密码至少 10 位';return}
 if(passwordForm.next!==passwordForm.confirm){passwordError.value='两次新密码不一致';return}
 profileBusy.value=true
 try{await auth.request('/user/profile/password',{method:'POST',body:JSON.stringify({currentPassword:passwordForm.current,newPassword:passwordForm.next})});passwordOpen.value=false;auth.setAccessToken('');channel?.postMessage('logout');clear();switchMode('password');ElMessage.success('密码已修改，请重新登录')}
 catch(e){passwordError.value=e instanceof Error?e.message:'修改失败'}finally{profileBusy.value=false}
}
function openPassword(){passwordForm.current=passwordForm.next=passwordForm.confirm='';passwordError.value='';passwordOpen.value=true}
function switchMode(next:typeof mode.value){
 mode.value=next
 error.value='';form.password='';form.code=''
}
async function restore(){
 try{
  const data=await auth.request<{user:AdminUser}>('/auth/me')
  member.value=data.user
  if(route.path === '/user/login') await router.replace(returnTo())
 }catch(e){if(!(e instanceof ApiError&&e.status===401))error.value=e instanceof Error?e.message:'连接失败'}
 finally{checking.value=false}
}
let timer:ReturnType<typeof setInterval>, check:ReturnType<typeof setInterval>
onMounted(()=>{
 void restore()
 timer=setInterval(()=>{if(seconds.value)seconds.value--},1000)
 check=setInterval(()=>{if(member.value&&!document.hidden)void restore()},60000)
})
onUnmounted(()=>{clearInterval(timer);clearInterval(check);channel?.close();avatarGeneration++;clearAvatar()})
async function post<T>(path:string,data:object):Promise<T>{
 const result=await fetch('/api/v1/user/auth/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),signal:AbortSignal.timeout(25000)})
 if(!result.ok)throw new Error((await result.json()).error?.message||'请求失败')
 return result.status===204?undefined as T:result.json()
}
async function send(){
 if(!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email)){error.value='请填写有效邮箱';return}
 sending.value=true;error.value=''
 try{
  const result=await post<{channel:string}>('code',{email:form.email,purpose:mode.value})
  seconds.value=60
  ElMessage.success(result.channel==='local'?'验证码已写入本机调试收件箱':'验证码已发送，5 分钟内有效')
 }catch(e){error.value=e instanceof Error?e.message:'发送失败'}finally{sending.value=false}
}
async function logout() {
 if (busy.value) return
 busy.value = true
 try {
  await auth.request('/auth/logout', { method: 'POST' })
  clear()
  switchMode('password')
 } catch (cause) {
  ElMessage.error(cause instanceof Error ? cause.message : '退出失败，请重试')
 } finally {
  busy.value = false
 }
}
async function accountCommand(command:string){
 if(command==='profile'){await router.push('/user/profile');return}
 if(command==='logout')await logout()
}
async function submit(){
 if(busy.value)return
 busy.value=true;error.value=''
 try{
  const {email,password,code,displayName}=form
  if(mode.value==='reset'){
   await post('reset',{email,password,code})
   switchMode('password');ElMessage.success('如邮箱已注册，密码已重置，请登录');return
  }
  const result=mode.value==='register'?await post<AuthResult>('register',{email,password,code,displayName}):
   await auth.request<AuthResult>('/auth/login',{method:'POST',body:JSON.stringify(mode.value==='login'?{email,code}:{email,password})})
  auth.setAccessToken(result.accessToken,result.expiresIn)
  member.value=result.user;form.password='';form.code=''
  await router.replace(returnTo())
 }catch(e){error.value=e instanceof Error?e.message:'请求失败'}finally{busy.value=false}
}
</script>
<template>
 <div v-if="workspace && member" class="member-workspace">
  <a class="skip-link" href="#member-main">跳至内容</a>
  <header class="member-header">
   <div class="member-header-inner">
    <RouterLink to="/user/home" class="member-brand" aria-label="知序首页">
     <img src="/favicon.svg" alt="" /> <strong>知序</strong>
    </RouterLink>
    <nav class="member-nav" aria-label="用户导航">
     <RouterLink to="/user/home" class="member-nav-link" exact-active-class="selected">
      <AppIcon name="layout" :size="17"/>首页
     </RouterLink>
     <RouterLink to="/user/space" class="member-nav-link" exact-active-class="selected">
      <AppIcon name="network" :size="17"/>知识空间
     </RouterLink>
    </nav>
    <el-dropdown class="member-account" trigger="click" @command="accountCommand">
     <button class="member-account-button" type="button" :aria-label="'账户菜单：'+member.displayName">
      <img class="member-avatar" :src="avatarSrc" alt="" aria-hidden="true"/>
      <span class="member-account-name">{{member.displayName}}</span>
      <AppIcon name="down" :size="14"/>
     </button>
     <template #dropdown>
      <el-dropdown-menu>
       <el-dropdown-item command="profile"><AppIcon name="users" :size="15"/>账户设置</el-dropdown-item>
       <el-dropdown-item command="logout" divided><AppIcon name="logout" :size="15"/>退出登录</el-dropdown-item>
      </el-dropdown-menu>
     </template>
    </el-dropdown>
   </div>
  </header>
  <main id="member-main" ref="pageHeading" class="member-content" :class="{'member-content-space': section === 'space', 'member-content-learning': section === 'learning'}" tabindex="-1">
   <p v-if="error" class="inline-error" role="alert">{{ error }}</p>
   <MemberSpace v-show="section === 'space'" :key="member.id" :active="section === 'space'" :request="auth.request" :request-file="requestFile"/>
   <MemberHome v-if="section === 'home'" :request="auth.request" :request-file="requestFile"/>
   <MemberLearning v-else-if="section === 'learning'" :request="auth.request" :request-file="requestFile"/>
   <section v-else-if="section === 'profile'" class="member-profile" aria-label="账户设置">
    <header class="profile-summary profile-card">
     <input ref="avatarInput" type="file" accept="image/jpeg,image/png,image/webp" hidden @change="chooseAvatar"/>
     <button type="button" class="profile-avatar-button" :disabled="avatarBusy" aria-label="更换头像" title="更换头像" @click="avatarInput?.click()">
      <img class="member-avatar profile-avatar" :src="avatarSrc" alt="个人头像"/>
      <span class="avatar-camera"><Camera :size="15" :stroke-width="1.8" aria-hidden="true"/></span>
     </button>
     <div class="profile-identity">
      <h1>{{member.displayName}}</h1>
      <div class="profile-contact"><Mail :size="15" :stroke-width="1.7" aria-hidden="true"/><span>{{member.username}}</span><span class="profile-verified"><AppIcon name="done" :size="12"/>已验证</span></div>
     </div>
     <span v-if="avatarBusy" class="profile-upload-state" role="status">正在处理…</span>
    </header>
    <nav class="profile-tabs" aria-label="账户设置分类">
     <button type="button" :class="{selected:profileTab==='personal'}" :aria-pressed="profileTab==='personal'" @click="profileTab='personal'">个人资料</button>
     <button type="button" :class="{selected:profileTab==='security'}" :aria-pressed="profileTab==='security'" @click="profileTab='security'">账户安全</button>
    </nav>
    <section v-if="profileTab==='personal'" class="profile-card profile-details" aria-labelledby="account-heading">
     <h2 id="account-heading">个人资料</h2>
     <form class="profile-form" @submit.prevent="saveProfile">
      <label for="profile-name">昵称</label>
      <el-input id="profile-name" v-model="profileName" maxlength="64" autocomplete="nickname" :disabled="profileBusy"/>
      <div class="profile-form-footer"><el-button native-type="submit" type="primary" :disabled="!profileName.trim() || profileName.trim() === member.displayName" :loading="profileBusy">保存修改</el-button></div>
     </form>
    </section>
    <section v-else class="profile-card profile-details" aria-labelledby="security-heading">
     <h2 id="security-heading">账户安全</h2>
     <div class="security-row">
      <span class="security-label"><LockKeyhole :size="17" :stroke-width="1.7" aria-hidden="true"/>登录密码</span>
      <el-button @click="openPassword">修改密码</el-button>
     </div>
     <div class="security-row">
      <span class="security-label"><AppIcon name="logout" :size="17"/>当前账户</span>
      <el-button :loading="busy" @click="logout">退出登录</el-button>
     </div>
    </section>
   </section>
  </main>
  <el-dialog v-model="passwordOpen" title="修改密码" width="min(460px, 94vw)" @closed="passwordForm.current = passwordForm.next = passwordForm.confirm = ''">
   <el-form label-position="top" @submit.prevent="changePassword">
    <p class="password-hint">保存新密码后，需要重新登录。</p>
    <el-form-item label="当前密码" for="current-password"><el-input id="current-password" v-model="passwordForm.current" type="password" show-password autocomplete="current-password" required/></el-form-item>
    <el-form-item label="新密码" for="new-password"><el-input id="new-password" v-model="passwordForm.next" type="password" show-password autocomplete="new-password" minlength="10" maxlength="128" required/></el-form-item>
    <el-form-item label="确认密码" for="confirm-password"><el-input id="confirm-password" v-model="passwordForm.confirm" type="password" show-password autocomplete="new-password" maxlength="128" required/></el-form-item>
    <p v-if="passwordError" role="alert" class="login-error">{{ passwordError }}</p>
    <el-button type="primary" native-type="submit" :loading="profileBusy">保存密码</el-button>
   </el-form>
  </el-dialog>
 </div>
 <main v-else class="member-auth">
  <section class="member-auth-panel login-form" :aria-labelledby="checking ? undefined : 'member-auth-heading'">
   <div class="member-brand"><img src="/favicon.svg" alt="" /> <strong>知序</strong></div>
   <p v-if="checking" role="status" class="member-auth-status">正在验证登录…</p>
   <template v-else>
    <h1 id="member-auth-heading">{{ heading }}</h1>
    <div v-if="mode === 'password' || mode === 'login'" class="segmented auth-modes" role="group" aria-label="登录方式">
     <button type="button" :class="{ selected: mode === 'password' }" :aria-pressed="mode === 'password'" :disabled="busy || sending" @click="switchMode('password')">密码登录</button>
     <button type="button" :class="{ selected: mode === 'login' }" :aria-pressed="mode === 'login'" :disabled="busy || sending" @click="switchMode('login')">验证码登录</button>
    </div>
    <form @submit.prevent="submit">
     <label for="email">邮箱</label>
     <el-input id="email" v-model.trim="form.email" type="email" required autocomplete="username" maxlength="254"/>
     <template v-if="mode === 'register'">
      <label for="nickname">昵称</label>
      <el-input id="nickname" v-model.trim="form.displayName" maxlength="64" required autocomplete="nickname"/>
     </template>
     <template v-if="mode !== 'password'">
      <label for="code">邮箱验证码</label>
      <div class="code-row">
       <el-input id="code" v-model.trim="form.code" required inputmode="numeric" maxlength="6" pattern="[0-9]{6}" autocomplete="one-time-code"/>
       <el-button :loading="sending" :disabled="!!seconds || busy" @click="send">{{ seconds ? seconds + ' 秒后重发' : '发送验证码' }}</el-button>
      </div>
     </template>
     <template v-if="mode !== 'login'">
      <label for="pass">{{ mode === 'reset' ? '新密码' : '密码' }}</label>
      <el-input id="pass" v-model="form.password" type="password" show-password required :autocomplete="mode === 'password' ? 'current-password' : 'new-password'" :minlength="mode === 'password' ? 1 : 10" maxlength="128" :placeholder="mode === 'password' ? '' : '至少 10 位'"/>
     </template>
     <p v-if="error" class="login-error" role="alert">{{ error }}</p>
     <el-button class="login-submit" native-type="submit" type="primary" :loading="busy" :disabled="sending">{{ mode === 'register' ? '注册并登录' : mode === 'reset' ? '重置密码' : '登录' }}</el-button>
    </form>
    <footer class="member-auth-links">
     <template v-if="mode === 'password' || mode === 'login'">
      <button type="button" class="text-button" :disabled="busy || sending" @click="switchMode('register')">注册账号</button>
      <button type="button" class="text-button" :disabled="busy || sending" @click="switchMode('reset')">忘记密码</button>
     </template>
     <button v-else type="button" class="text-button" :disabled="busy || sending" @click="switchMode('password')">返回登录</button>
    </footer>
   </template>
  </section>
 </main>
</template>

<style scoped>
.member-workspace { min-height: 100dvh; background: var(--surface); }
.member-header { border-bottom: 1px solid var(--border); }
.member-header-inner, .member-content {
 width: 100%;
 max-width: 110rem;
 margin-inline: auto;
 padding-inline: clamp(24px, 2.5vw, 48px);
}
.member-header-inner { min-height: var(--topbar-height); display: flex; align-items: stretch; gap: var(--s8); }
.member-brand { display: inline-flex; align-items: center; gap: var(--s2); color: var(--text); flex: none; }
.member-brand img { width: var(--s8); height: var(--s8); }
.member-brand strong { font-size: var(--fs-lg); font-weight: 600; }
.member-nav { flex: 1; display: flex; align-items: stretch; gap: var(--s5); min-width: 0; }
.member-account { flex:none; display:flex; align-items:center; margin-left:auto; }
.member-account-button { display:flex; align-items:center; gap:10px; min-height:42px; padding:4px 10px 4px 4px; border:0; border-radius:24px; background:transparent; color:var(--text); font-size:var(--fs-sm); }
.member-account-button:hover { background:var(--raised); }
.member-account-button:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
.member-avatar { display:grid; place-items:center; width:34px; height:34px; flex:none; border-radius:50%; object-fit:cover; box-shadow:0 2px 7px rgb(20 115 120 / 18%); }
.member-account-name { max-width:140px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-weight:500; }
.member-nav-link {
 display: inline-flex;
 align-items: center;
 gap: var(--s2);
 padding-inline: var(--s2);
 border-bottom: 2px solid transparent;
 color: var(--muted);
 white-space: nowrap;
}
.member-nav-link.selected { color: var(--accent); border-bottom-color: var(--accent); }
.member-account-link { margin-left: auto; }
.member-content { padding-block: clamp(28px, 4vh, 52px); }
.member-content.member-content-space { padding-top: 16px; }
.member-content.member-content-learning { padding-block: 12px 16px; }
.member-content:focus { outline: none; }
.member-nav-link:focus-visible, .member-brand:focus-visible, .member-auth :is(button,a):focus-visible {
 outline: 2px solid var(--accent);
 outline-offset: 2px;
}
.member-profile { max-width: 800px; margin-inline: auto; display: grid; gap: 20px; }
.profile-card { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 24px; min-width: 0; }
.profile-summary { position: relative; display: flex; align-items: center; gap: 20px; min-height: 132px; }
.profile-avatar-button { position: relative; flex: none; border: 0; padding: 0; background: transparent; border-radius: 50%; }
.member-profile .profile-avatar { display: block; width: 84px; height: 84px; border: 1px solid var(--rule); box-shadow: none; }
.avatar-camera { position: absolute; right: -3px; bottom: -3px; width: 28px; height: 28px; display: grid; place-items: center; border-radius: 50%; background: var(--surface); border: 1px solid var(--border); color: var(--text); box-shadow: 0 1px 3px rgb(20 40 50 / 8%); transition: color .15s, border-color .15s; }
.profile-avatar-button:hover .avatar-camera, .profile-avatar-button:focus-visible .avatar-camera { color: var(--accent); border-color: var(--accent); }
.profile-avatar-button:focus-visible, .profile-tabs button:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
.profile-avatar-button:disabled { opacity: .6; cursor: wait; }
.profile-identity { flex: 1; min-width: 0; }
.profile-identity h1 { margin: 0 0 9px; font-size: 23px; font-weight: 650; line-height: 1.3; overflow-wrap: anywhere; }
.profile-contact { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; color: var(--muted); font-size: 13px; }
.profile-contact > span:first-of-type { overflow-wrap: anywhere; min-width: 0; }
.profile-contact > svg { flex: none; }
.profile-verified { display: inline-flex; align-items: center; gap: 3px; color: var(--success); background: var(--success-bg); padding: 2px 7px; border-radius: 4px; font-size: 11px; white-space: nowrap; }
.profile-upload-state { position: absolute; right: 24px; bottom: 12px; font-size: 12px; color: var(--muted); }
.profile-tabs { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 4px; padding: 4px; background: var(--ground); border-radius: 9px; }
.profile-tabs button { border: 1px solid transparent; background: transparent; border-radius: 6px; color: var(--muted); min-height: 36px; font-size: 14px; font-weight: 500; }
.profile-tabs button.selected { background: var(--surface); border-color: var(--border); color: var(--accent); box-shadow: 0 1px 3px rgb(20 40 50 / 5%); }
.profile-tabs button:hover { color: var(--accent); }
.profile-details h2 { font-size: 16px; font-weight: 600; margin: 0 0 22px; }
.profile-form { display: grid; gap: 8px; }
.profile-form label { font-size: 13px; font-weight: 500; color: var(--text); }
.profile-form :deep(.el-input__wrapper) { min-height: 38px; border-radius: 6px; box-shadow: 0 0 0 1px var(--border) inset; }
.profile-form :deep(.el-input__wrapper.is-focus) { box-shadow: 0 0 0 1px var(--accent) inset; }
.profile-form-footer { display: flex; justify-content: flex-end; margin-top: 14px; }
.profile-form-footer :deep(.el-button), .security-row :deep(.el-button) { min-height: 34px; border-radius: 6px; font-size: 13px; }
.security-row { display: flex; align-items: center; justify-content: space-between; gap: 16px; min-height: 54px; }
.security-row + .security-row { border-top: 1px solid var(--rule); margin-top: 8px; padding-top: 8px; }
.security-label { display: flex; align-items: center; gap: 9px; font-size: 13px; }
.security-label svg { color: var(--muted); flex: none; }
.password-hint { color: var(--muted); margin: 0 0 var(--s4); }
.member-auth {
 min-height: 100dvh;
 background: var(--ground);
 display: grid;
 align-items: start;
 justify-items: center;
 padding: clamp(var(--s6), 9vh, var(--s16)) var(--s4) var(--s8);
}
.member-auth-panel {
 box-sizing: border-box;
 width: min(100%, 28rem);
 padding: var(--s8);
 border: 1px solid var(--border);
 border-radius: var(--radius);
 background: var(--surface);
}
.member-auth-panel h1 { margin: var(--s6) 0 var(--s4); }
.member-auth-status { margin: var(--s6) 0 0; color: var(--muted); }
.member-auth-panel label { margin-top: var(--s4); }
.auth-modes { margin: 0; }
.auth-modes button { min-height: var(--s10); font-size: var(--fs-base); }
.code-row, .member-auth-links { display: flex; align-items: center; justify-content: space-between; gap: var(--s2); }
.code-row :deep(.el-button) { min-height: calc(var(--s10) + var(--s1)); }
.member-auth-panel :deep(.login-submit) { min-height: calc(var(--s10) + var(--s1)); }
.member-auth-links { margin-top: var(--s4); }
.member-auth-links button { min-height: var(--s8); }
@media (hover: hover) {
 .member-nav-link:hover { color: var(--accent); background: var(--raised); }
 .auth-modes button:not(:disabled):hover { color: var(--accent); }
}
@media (max-width: 640px) {
 .member-header-inner, .member-content { padding-inline: var(--s4); }
 .member-header-inner { gap: var(--s3); }
 .member-account-button { gap:6px; padding-right:4px; }
 .member-account-name { display:none; }
 .member-nav { gap: var(--s1); }
 .member-nav-link { gap: var(--s1); padding-inline: var(--s1); }
 .member-content { padding-block: var(--s6); }
 .member-profile { gap: 14px; }
 .profile-card { padding: 18px; }
 .profile-summary { gap: 14px; flex-wrap: wrap; }
 .member-profile .profile-avatar { width: 68px; height: 68px; }
 .profile-identity h1 { font-size: 20px; }
 .member-auth-panel { padding: var(--s5); }
}
</style>
