import { computed, onMounted, onUnmounted, shallowRef, type Ref } from 'vue'

/** Local layout preference only; pointer capture keeps dragging inside this pane. */
export function usePaneResize(container:Ref<HTMLElement|null>, storageKey:string) {
  const initial=.65
  const ratio=shallowRef(initial), width=shallowRef(1000), resizing=shallowRef(false)
  const available=computed(()=>Math.max(width.value-10,1))
  const minimum=computed(()=>Math.min(.55,360/available.value))
  const maximum=computed(()=>Math.max(minimum.value,Math.min(.82,1-300/available.value)))
  const clamp=(value:number)=>Math.min(maximum.value,Math.max(minimum.value,value))
  const displayed=computed(()=>clamp(ratio.value))
  let observer:ResizeObserver|undefined
  const persist=()=>{try{localStorage.setItem(storageKey,String(ratio.value))}catch{/* Layout still works without storage. */}}
  onMounted(()=>{
    try{const saved=Number(localStorage.getItem(storageKey));if(saved>=.2&&saved<=.9)ratio.value=saved}catch{/* Use the default. */}
    if(container.value){width.value=container.value.clientWidth;observer=new ResizeObserver(entries=>{if(entries[0])width.value=entries[0].contentRect.width});observer.observe(container.value)}
  })
  onUnmounted(()=>observer?.disconnect())
  function start(event:PointerEvent){
    if(event.button!==0)return
    event.preventDefault();resizing.value=true
    ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
  }
  function move(event:PointerEvent){
    if(!resizing.value||!container.value)return
    const box=container.value.getBoundingClientRect()
    ratio.value=clamp((event.clientX-box.left-5)/available.value)
  }
  function end(event:PointerEvent){
    if(!resizing.value)return
    resizing.value=false
    const target=event.currentTarget as HTMLElement
    if(target.hasPointerCapture(event.pointerId))target.releasePointerCapture(event.pointerId)
    persist()
  }
  function keyboard(event:KeyboardEvent){
    const changes:Record<string,number>={ArrowLeft:displayed.value-.03,ArrowRight:displayed.value+.03,Home:minimum.value,End:maximum.value}
    if(changes[event.key]===undefined)return
    event.preventDefault();ratio.value=clamp(changes[event.key]);persist()
  }
  function reset(){ratio.value=initial;persist()}
  return {ratio:displayed,minimum,maximum,resizing,start,move,end,keyboard,reset}
}
