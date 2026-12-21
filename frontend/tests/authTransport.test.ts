import test from 'node:test'
import assert from 'node:assert/strict'
import { ApiError, createAuthTransport, type AuthResult } from '../src/api/authTransport.ts'

const result=(token='new'):AuthResult=>({accessToken:token,expiresIn:900,refreshExpiresIn:604800,tokenType:'bearer',user:{id:'admin',username:'admin',displayName:'管理员',role:'admin'}})
const unauthorized=()=>Response.json({error:{code:'TOKEN_EXPIRED',message:'expired'}},{status:401})
const tick=()=>new Promise<void>(resolve=>setImmediate(resolve))
function deferred<T>(){let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done});return {promise,resolve}}
function mutex(){let tail:Promise<unknown>=Promise.resolve();return async<T>(action:()=>Promise<T>)=>{const next=tail.then(action,action);tail=next.catch(()=>{});return next}}
function setup(handler:(path:string,options:RequestInit)=>Promise<Response>|Response,lock=mutex()){
  let expired=0
  const saved=new Map<string,string>()
  const client=createAuthTransport({fetch:((path,options)=>handler(String(path),options??{})) as typeof fetch,onExpired:()=>{expired++},withAuthLock:lock,storage:{getItem:key=>saved.get(key)??null,setItem:(key,value)=>{saved.set(key,value)},removeItem:key=>{saved.delete(key)}}})
  return {client,saved,expired:()=>expired}
}

test('concurrent 401s refresh once, retry requests, and retain credentials without redirects',async()=>{
  let refreshes=0,oldCalls=0,newCalls=0
  const gate=deferred<Response>()
  const {client,expired}=setup(async(path,options)=>{
    assert.equal(options.credentials,'same-origin')
    if(path.endsWith('/refresh')){refreshes++;assert.equal(new Headers(options.headers).get('X-Zhixu-Auth'),'1');return gate.promise}
    if(new Headers(options.headers).get('Authorization')==='Bearer old'){oldCalls++;return unauthorized()}
    newCalls++;return Response.json({ok:true})
  })
  client.setAccessToken('old',3600)
  const pending=Promise.all([1,2,3,4].map(i=>client.request(`/admin/items?page=${i}`)))
  await tick();gate.resolve(Response.json(result()))
  assert.deepEqual(await pending,Array(4).fill({ok:true}))
  assert.equal(refreshes,1);assert.equal(oldCalls,4);assert.equal(newCalls,4);assert.equal(expired(),0)
})

test('late 401s reuse a completed refresh instead of rotating again',async()=>{
  const late=deferred<Response>();let refreshes=0
  const {client}=setup((path,options)=>{
    if(path.endsWith('/refresh')){refreshes++;return Response.json(result())}
    if(new Headers(options.headers).get('Authorization')==='Bearer old')return path.endsWith('/slow')?late.promise:unauthorized()
    return Response.json({ok:true})
  })
  client.setAccessToken('old',3600)
  const slow=client.request('/slow')
  await client.request('/fast')
  late.resolve(unauthorized());await slow
  assert.equal(refreshes,1)
})

test('network/503 failures preserve tokens and a later request can refresh successfully',async()=>{
  let attempts=0
  const {client,expired}=setup(path=>{
    if(path.endsWith('/refresh'))return ++attempts===1?Response.json({error:{code:'UNAVAILABLE',message:'retry'}},{status:503}):Response.json(result())
    return Response.json({ok:true})
  })
  client.setAccessToken('old',0)
  await assert.rejects(client.request('/admin/items'),(e:ApiError)=>e.status===503)
  assert.equal(client.getAccessToken(),'old');assert.equal(expired(),0)
  await client.request('/admin/items');assert.equal(client.getAccessToken(),'new')
  const offline=setup(()=>{throw new TypeError('offline')})
  offline.client.setAccessToken('old',0)
  await assert.rejects(offline.client.request('/admin/items'),(e:ApiError)=>e.code==='NETWORK_ERROR')
  assert.equal(offline.client.getAccessToken(),'old');assert.equal(offline.expired(),0)
})

test('refresh rejection expires authentication once; failed retries do not loop; 403 never refreshes',async()=>{
  const denied=setup(()=>unauthorized());denied.client.setAccessToken('old',0)
  const failed=await Promise.allSettled([denied.client.request('/a'),denied.client.request('/b')])
  assert.ok(failed.every(r=>r.status==='rejected'));assert.equal(denied.expired(),1);assert.equal(denied.client.getAccessToken(),'')
  let refreshes=0,calls=0
  const loop=setup(path=>{if(path.endsWith('/refresh')){refreshes++;return Response.json(result())}calls++;return unauthorized()})
  loop.client.setAccessToken('old',3600)
  await assert.rejects(loop.client.request('/a'),(e:ApiError)=>e.status===401)
  assert.equal(refreshes,1);assert.equal(calls,2);assert.equal(loop.expired(),1)
  const forbidden=setup(()=>Response.json({error:{code:'ADMIN_REQUIRED',message:'denied'}},{status:403}))
  forbidden.client.setAccessToken('old',3600)
  await assert.rejects(forbidden.client.request('/a'),(e:ApiError)=>e.status===403)
  assert.equal(forbidden.expired(),0);assert.equal(forbidden.client.getAccessToken(),'old')
})

test('aborting one request does not cancel the refresh needed by other requests',async()=>{
  const gate=deferred<Response>();let refreshes=0
  const {client}=setup(path=>{if(path.endsWith('/refresh')){refreshes++;return gate.promise}return Response.json({ok:true})})
  client.setAccessToken('old',0)
  const controller=new AbortController()
  const cancelled=assert.rejects(client.request('/a',{signal:controller.signal}),(e:Error)=>e.name==='AbortError')
  const surviving=client.request('/b')
  await tick();controller.abort();gate.resolve(Response.json(result()))
  await cancelled;assert.deepEqual(await surviving,{ok:true});assert.equal(refreshes,1)
})

test('uploads and downloads use the same bounded retry with the original body intact',async()=>{
  const body=new FormData();body.set('file',new Blob(['test']),'test.md')
  let resourceCalls=0
  const {client}=setup((path,options)=>{
    if(path.endsWith('/refresh'))return Response.json(result())
    resourceCalls++;assert.equal(options.body,body);assert.equal(options.method,'POST')
    assert.equal(new Headers(options.headers).has('Content-Type'),false)
    return resourceCalls===1?unauthorized():new Response('file-content')
  })
  client.setAccessToken('old',3600)
  assert.equal(await (await client.send('/admin/upload',{method:'POST',body})).text(),'file-content')
  assert.equal(resourceCalls,2)
})

test('logout waits for an in-flight rotation but its late response cannot restore authentication',async()=>{
  const gate=deferred<Response>(),calls:string[]=[]
  const {client}=setup(path=>{calls.push(path);return path.endsWith('/refresh')?gate.promise:new Response(null,{status:204})})
  client.setAccessToken('old',0)
  const refreshing=assert.rejects(client.refreshAccessToken(),(e:ApiError)=>e.code==='AUTH_CHANGED')
  await tick()
  const logout=client.request('/auth/logout',{method:'POST'})
  gate.resolve(Response.json(result()))
  await refreshing;await logout
  assert.equal(client.getAccessToken(),'')
  assert.deepEqual(calls,['/api/v1/auth/refresh','/api/v1/auth/logout'])
})

test('tabs serialize cookie rotation through one shared lock',async()=>{
  const lock=mutex();let rotations=0,inside=0,peak=0
  const handler=async(path:string)=>{
    if(path.endsWith('/refresh')){inside++;peak=Math.max(peak,inside);await tick();rotations++;inside--;return Response.json(result(`token-${rotations}`))}
    return Response.json({ok:true})
  }
  const one=setup(handler,lock),two=setup(handler,lock)
  await Promise.all([one.client.request('/auth/me'),two.client.request('/auth/me')])
  assert.equal(rotations,2);assert.equal(peak,1)
  assert.equal(one.saved.size,1);assert.equal(two.saved.size,1)
  assert.ok([...one.saved.keys()].every(k=>!k.includes('refresh')))
})
