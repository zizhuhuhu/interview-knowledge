import { ApiError } from './authTransport.ts'
export interface Page<T> {items:T[];total:number;page:number;pageSize:number}

export interface LoadAllPagesOptions { retries?: number; retryDelayMs?: number }

/** At most three remaining pages in flight; assemble by page, never arrival order. */
export async function loadAllPages<T>(
 resource:string,
 fetchPage:(path:string)=>Promise<Page<T>>,
 options:LoadAllPagesOptions={},
):Promise<T[]>{
 const retries=Math.max(0,options.retries??0)
 const retryDelayMs=Math.max(0,options.retryDelayMs??300)
 const path=(page:number)=>`${resource}${resource.includes('?')?'&':'?'}page=${page}&pageSize=100`
 for(let attempt=0;;attempt++){
  const first=await fetchPage(path(1))
  if(first.total>10000)throw new ApiError(422,'WORKSPACE_LIMIT','内容过多，请改用服务端分页查询')
  const pages=Math.max(1,Math.ceil(first.total/100))
  const results:Page<T>[]=[first]
  for(let page=2;page<=pages;page+=3){
   const batch=await Promise.all(Array.from({length:Math.min(3,pages-page+1)},(_,i)=>fetchPage(path(page+i))))
   results.push(...batch)
  }
  const changed=results.some(result=>result.total!==first.total)
  if(changed){
   if(attempt<retries){
    await new Promise(resolve=>setTimeout(resolve,retryDelayMs*(attempt+1)))
    continue
   }
   throw new ApiError(409,'COLLECTION_CHANGED','列表已发生变化，请重试')
  }
  for(const [index,result] of results.entries()){
   const expected=Math.min(100,Math.max(0,first.total-index*100))
   if(result.page!==index+1||result.items.length!==expected)throw new ApiError(500,'INCOMPLETE_PAGE','列表数据不完整，请重试')
  }
  return results.flatMap(result=>result.items)
 }
}
