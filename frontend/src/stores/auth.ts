import { computed, shallowRef } from 'vue'
import { defineStore } from 'pinia'
import { ApiError, request, getAccessToken, setAccessToken } from '../api/client'

export interface AdminUser { id: string; username: string; displayName: string; role: string }
interface AuthResult { user: AdminUser; accessToken: string; tokenType: string; expiresIn: number }

export const useAuthStore = defineStore('auth', () => {
  const user = shallowRef<AdminUser | null>(null)
  const ready = shallowRef(false)
  const error = shallowRef('')
  let pending: Promise<void> | null = null
  const isAuthenticated = computed(() => user.value?.role === 'admin')
  function clear() { user.value = null; setAccessToken(''); ready.value = true }
  function accept(result: AuthResult) { user.value = result.user; setAccessToken(result.accessToken); ready.value = true }
  async function ensure() {
    if (ready.value) return
    if (!getAccessToken()) { clear(); return }
    if (!pending) pending = (async () => {
      try { const result=await request<{user:AdminUser}>('/auth/me');user.value=result.user;ready.value=true;error.value='' }
      catch (cause) {
        clear()
        if (!(cause instanceof ApiError) || cause.status !== 401) error.value = cause instanceof Error ? cause.message : '连接失败'
      } finally { pending = null }
    })()
    await pending
  }
  async function login(username: string, password: string) {
    const result = await request<AuthResult>('/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) })
    accept(result)
    if (!isAuthenticated.value) { await logout(); throw new ApiError(403, 'ADMIN_REQUIRED', '当前账号没有管理权限') }
    error.value = ''
  }
  async function logout() {
    try { await request<void>('/auth/logout', { method: 'POST' }) }
    catch (cause) { if (!(cause instanceof ApiError) || cause.status !== 401) throw cause }
    clear()
  }
  async function changePassword(currentPassword: string, newPassword: string) {
    await request<void>('/auth/password', { method: 'POST', body: JSON.stringify({ currentPassword, newPassword }) })
    clear()
  }
  return { user, ready, error, isAuthenticated, ensure, login, logout, clear, changePassword }
})
