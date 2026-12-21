import { createAuthTransport } from './authTransport'
import { loadAllPages, type Page } from './pagination'
export type { Page } from './pagination'
export { ApiError } from './authTransport'
export type { AdminUser, AuthResult } from './authTransport'

let storage:Storage|undefined
try{storage=sessionStorage}catch{/* Login still works when browser storage is disabled. */}
const channel=typeof BroadcastChannel!=='undefined'?new BroadcastChannel('zhixu.auth'):undefined
const transport=createAuthTransport({
  fetch:(...args)=>fetch(...args),storage,
  onExpired:()=>window.dispatchEvent(new Event('admin-auth-expired')),
  withAuthLock:async action=>navigator.locks?await navigator.locks.request('zhixu.auth',action):await action(),
  onLogout:()=>channel?.postMessage('logout'),
})
channel?.addEventListener('message',event=>{
  if(event.data==='logout'){transport.setAccessToken('');window.dispatchEvent(new Event('admin-auth-expired'))}
})
export const getAccessToken=transport.getAccessToken
export const setAccessToken=transport.setAccessToken
export const refreshAccessToken=transport.refreshAccessToken
export const request=transport.request
export function notifyLoggedOut(){channel?.postMessage('logout')}

export async function requestFile(path:string,options:RequestInit={}):Promise<Blob>{
  return (await transport.send(path,options)).blob()
}
export async function download(path:string,filename:string):Promise<void>{
  const url=URL.createObjectURL(await requestFile(path))
  const link=document.createElement('a');link.href=url;link.download=filename;document.body.append(link);link.click();link.remove()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}
export async function allPages<T>(resource:string):Promise<T[]>{
  return loadAllPages<T>(resource,path=>request<Page<T>>(path),{retries:4,retryDelayMs:300})
}
