import { ref } from 'vue'
import { defineStore } from 'pinia'
export const useSystemStore = defineStore('system', () => {
  const loading = ref(false)
  const checkedAt = ref('')
  const status = ref<'unknown'|'ok'|'degraded'|'offline'>('unknown')
  const checks = ref<Record<string,string>>({})
  const error = ref('')
  async function refresh() {
    if(loading.value) return
    loading.value=true; error.value=''
    try {
      const response=await fetch('/api/health',{signal:AbortSignal.timeout(15000)})
      const result=await response.json()
      if(![200,503].includes(response.status) || !result.checks || !['ok','degraded'].includes(result.status)) throw new Error('invalid')
      status.value=result.status; checks.value=result.checks
    } catch {
      status.value='offline'; checks.value={}; error.value='无法连接后端。请确认 FastAPI 已在 8000 端口启动。'
    } finally { loading.value=false; checkedAt.value=new Date().toLocaleTimeString('zh-CN',{hour12:false}) }
  }
  return {loading,checkedAt,status,checks,error,refresh}
})
