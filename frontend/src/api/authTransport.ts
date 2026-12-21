/** HTTP authentication lifecycle; injectable transport makes races testable. */
export class ApiError extends Error {
  status:number
  code:string
  requestId:string
  constructor(status:number,code:string,message:string,requestId=''){
    super(message);this.status=status;this.code=code;this.requestId=requestId
  }
}
export interface AdminUser { id:string; username:string; displayName:string; role:string; avatarVersion?:string|null }
export interface AuthResult { user:AdminUser; accessToken:string; tokenType:string; expiresIn:number; refreshExpiresIn:number }
interface Dependencies {
  fetch:typeof fetch
  tokenKey?:string
  storage?:Pick<Storage,'getItem'|'setItem'|'removeItem'>
  onExpired:()=>void
  withAuthLock:<T>(action:()=>Promise<T>)=>Promise<T>
  onLogout?:()=>void
  now?:()=>number
}
const TOKEN_KEY='zhixu.access-token'
const publicPaths=new Set(['/auth/login','/auth/refresh','/auth/logout'])

function waitWithoutCancelling<T>(promise:Promise<T>,signal?:AbortSignal|null):Promise<T>{
  if(!signal)return promise
  if(signal.aborted)return Promise.reject(signal.reason??new DOMException('Aborted','AbortError'))
  return new Promise((resolve,reject)=>{
    const abort=()=>{signal.removeEventListener('abort',abort);reject(signal.reason??new DOMException('Aborted','AbortError'))}
    signal.addEventListener('abort',abort,{once:true})
    promise.then(value=>{signal.removeEventListener('abort',abort);resolve(value)},error=>{signal.removeEventListener('abort',abort);reject(error)})
  })
}

export function createAuthTransport(deps:Dependencies){
  const storageKey=deps.tokenKey??TOKEN_KEY
  let token='',expiresAt=0,epoch=0,expiredNotified=false
  let refreshing:{epoch:number;promise:Promise<AuthResult>}|null=null
  const now=deps.now??Date.now
  function write(value:string,expiresIn?:number){
    token=value;expiresAt=0
    if(value){
      if(expiresIn!==undefined)expiresAt=now()+expiresIn*1000
      else try{expiresAt=Number(JSON.parse(atob(value.split('.')[1].replace(/-/g,'+').replace(/_/g,'/'))).exp)*1000}catch{/* Only a timing hint; the server validates JWTs. */}
    }
    try{if(value)deps.storage?.setItem(storageKey,value);else deps.storage?.removeItem(storageKey)}catch{/* Memory remains authoritative. */}
  }
  try{write(deps.storage?.getItem(storageKey)??'')}catch{/* Storage can be disabled. */}
  function setAccessToken(value:string,expiresIn?:number){epoch++;write(value,expiresIn);if(value)expiredNotified=false}
  function changed(){return new ApiError(0,'AUTH_CHANGED','登录状态已变化，请重试操作')}
  function expire(expectedEpoch:number){
    if(epoch!==expectedEpoch)return
    write('')
    if(!expiredNotified){expiredNotified=true;deps.onExpired()}
  }
  async function errorFor(response:Response){
    const body=await response.json().catch(()=>null)
    return new ApiError(response.status,body?.error?.code??'REQUEST_FAILED',body?.error?.message??'请求未能完成',body?.error?.requestId??'')
  }
  async function raw(path:string,options:RequestInit={},bearer=''):Promise<Response>{
    options.signal?.throwIfAborted()
    const headers=new Headers(options.headers)
    if(options.body&&!(options.body instanceof FormData))headers.set('Content-Type','application/json')
    if(bearer)headers.set('Authorization',`Bearer ${bearer}`)
    else headers.delete('Authorization')
    if(path.startsWith('/auth/'))headers.set('X-Zhixu-Auth','1')
    try{return await deps.fetch(`/api/v1${path}`,{...options,headers,credentials:'same-origin',signal:options.signal??AbortSignal.timeout(30000)})}
    catch(error){
      if(options.signal?.aborted)throw options.signal.reason
      throw new ApiError(0,'NETWORK_ERROR',error instanceof DOMException&&error.name==='TimeoutError'?'服务响应超时，请重试':'无法连接服务，请确认后端正在运行')
    }
  }
  function refreshAccessToken():Promise<AuthResult>{
    if(refreshing?.epoch===epoch)return refreshing.promise
    const expectedEpoch=epoch
    const promise=deps.withAuthLock(async()=>{
      if(epoch!==expectedEpoch)throw changed()
      const response=await raw('/auth/refresh',{method:'POST',signal:AbortSignal.timeout(15000)})
      if(epoch!==expectedEpoch)throw changed()
      if(!response.ok){
        if(response.status===401)expire(expectedEpoch)
        throw await errorFor(response)
      }
      const result=await response.json() as AuthResult
      if(epoch!==expectedEpoch)throw changed()
      write(result.accessToken,result.expiresIn);expiredNotified=false
      return result
    })
    const entry={epoch:expectedEpoch,promise}
    refreshing=entry
    void promise.then(()=>{if(refreshing===entry)refreshing=null},()=>{if(refreshing===entry)refreshing=null})
    return promise
  }
  async function send(path:string,options:RequestInit={}):Promise<Response>{
    const endpoint=path.split('?')[0]
    if(endpoint==='/auth/login'){
      epoch++
      return deps.withAuthLock(async()=>{
        const response=await raw(path,options)
        if(!response.ok)throw await errorFor(response)
        return response
      })
    }
    if(endpoint==='/auth/logout'){
      const previousToken=token
      setAccessToken('')
      return deps.withAuthLock(async()=>{
        const response=await raw(path,options,previousToken)
        if(!response.ok)throw await errorFor(response)
        deps.onLogout?.()
        return response
      })
    }
    const expectedEpoch=epoch,authenticated=!publicPaths.has(endpoint)
    if(authenticated&&(!token||(expiresAt>0&&expiresAt<=now()+30000)))await waitWithoutCancelling(refreshAccessToken(),options.signal)
    if(epoch!==expectedEpoch)throw changed()
    const sentToken=token
    let response=await raw(path,options,authenticated?sentToken:'')
    if(epoch!==expectedEpoch)throw changed()
    if(authenticated&&response.status===401){
      // A delayed 401 can reuse a refresh that already completed elsewhere.
      if(token===sentToken)await waitWithoutCancelling(refreshAccessToken(),options.signal)
      if(epoch!==expectedEpoch)throw changed()
      response=await raw(path,options,token)
      if(epoch!==expectedEpoch)throw changed()
      if(response.status===401)expire(expectedEpoch)
    }
    if(!response.ok)throw await errorFor(response)
    return response
  }
  async function request<T>(path:string,options:RequestInit={}):Promise<T>{
    const response=await send(path,options)
    return response.status===204?undefined as T:response.json() as Promise<T>
  }
  return {send,request,getAccessToken:()=>token,setAccessToken,refreshAccessToken}
}
