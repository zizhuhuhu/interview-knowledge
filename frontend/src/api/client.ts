export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public requestId = '') {
    super(message)
  }
}

const TOKEN_KEY='zhixu.access-token'
let accessToken=''
try {accessToken=sessionStorage.getItem(TOKEN_KEY)??''} catch { /* Memory-only login when storage is unavailable. */ }
export function getAccessToken(){return accessToken}
export function setAccessToken(token:string){
 accessToken=token
 try{if(token)sessionStorage.setItem(TOKEN_KEY,token);else sessionStorage.removeItem(TOKEN_KEY)}catch{ /* Memory remains authoritative. */ }
}

async function send(path:string,options:RequestInit={}):Promise<Response>{
 const headers=new Headers(options.headers)
 if(options.body&&!(options.body instanceof FormData))headers.set('Content-Type','application/json')
 if(accessToken)headers.set('Authorization',`Bearer ${accessToken}`)
 let response:Response
 try{response=await fetch(`/api/v1${path}`,{...options,headers,credentials:'omit',signal:options.signal??AbortSignal.timeout(30000)})}
 catch(error){if(error instanceof DOMException&&error.name==='AbortError')throw error;throw new ApiError(0,'NETWORK_ERROR','无法连接服务，请确认后端正在运行')}
 if(!response.ok){
  const body=await response.json().catch(()=>null)
  if(response.status===401&&!['/auth/login','/auth/me'].includes(path))window.dispatchEvent(new Event('admin-auth-expired'))
  throw new ApiError(response.status,body?.error?.code??'REQUEST_FAILED',body?.error?.message??'请求未能完成',body?.error?.requestId??'')
 }
 return response
}
export async function request<T>(path:string,options:RequestInit={}):Promise<T>{
 const response=await send(path,options)
 return response.status===204?undefined as T:response.json() as Promise<T>
}
export async function download(path:string,filename:string):Promise<void>{
 const response=await send(path)
 const url=URL.createObjectURL(await response.blob())
 const link=document.createElement('a');link.href=url;link.download=filename;document.body.append(link);link.click();link.remove()
 setTimeout(()=>URL.revokeObjectURL(url),1000)
}

export interface Page<T> { items: T[]; total: number; page: number; pageSize: number }

/** Initial small-workspace adapter; server collection endpoints remain paginated/filterable. */
export async function allPages<T>(resource: string): Promise<T[]> {
  const items: T[] = []
  for (let page = 1; page <= 100; page++) {
    const result = await request<Page<T>>(`${resource}?page=${page}&pageSize=100`)
    items.push(...result.items)
    if (items.length >= result.total) return items
    if (!result.items.length) throw new ApiError(500, 'INCOMPLETE_PAGE', '列表数据不完整，请重试')
  }
  throw new ApiError(422, 'WORKSPACE_LIMIT', '内容过多，请改用服务端分页查询')
}
