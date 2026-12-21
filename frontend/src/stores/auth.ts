import { computed, shallowRef } from 'vue'
import { defineStore } from 'pinia'
import { ApiError, request, setAccessToken, notifyLoggedOut, type AdminUser, type AuthResult } from '../api/client'
export type { AdminUser } from '../api/client'

export const useAuthStore = defineStore('auth', () => {
  const user = shallowRef<AdminUser | null>(null)
  const ready = shallowRef(false), error = shallowRef('')
  let pending: Promise<void> | null = null, generation=0
  const isAuthenticated = computed(() => user.value?.role === 'admin')
  function clear() { generation++;user.value=null;setAccessToken('');ready.value=true }
  function accept(result: AuthResult) { generation++;user.value=result.user;setAccessToken(result.accessToken,result.expiresIn);ready.value=true }
  async function ensure() {
    if(ready.value)return
    if(!pending){
      const expected=generation
      pending=(async()=>{
        try{
          const result=await request<{user:AdminUser}>('/auth/me')
          if(expected===generation){user.value=result.user;ready.value=true;error.value=''}
        }catch(cause){
          if(expected!==generation)return
          if(cause instanceof ApiError&&cause.status===401){clear();error.value=''}
          else {error.value=cause instanceof Error?cause.message:'连接失败';ready.value=false}
        }finally{pending=null}
      })()
    }
    await pending
  }
  async function login(username:string,password:string) {
    generation++
    const result=await request<AuthResult>('/auth/login',{method:'POST',body:JSON.stringify({username,password})})
    accept(result)
    if(!isAuthenticated.value){await logout();throw new ApiError(403,'ADMIN_REQUIRED','当前账号没有管理权限')}
    error.value=''
  }
  async function logout() {
    generation++
    try{await request<void>('/auth/logout',{method:'POST'})}
    catch(cause){if(!(cause instanceof ApiError)||cause.status!==401)throw cause}
    clear()
  }
  async function changePassword(currentPassword:string,newPassword:string) {
    await request<void>('/auth/password',{method:'POST',body:JSON.stringify({currentPassword,newPassword})})
    clear();notifyLoggedOut()
  }
  return {user,ready,error,isAuthenticated,ensure,login,logout,clear,changePassword}
})
