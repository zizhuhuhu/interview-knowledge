<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, useId, useTemplateRef, watch } from 'vue'
import { useGraphCamera } from '../composables/useGraphCamera'
import { edgeGeometry, graphEdgeGeometry, graphNodeRadius, nodeLabel, relationMeanings, type ExplorerRelation, type PositionedNode, type Point } from '../utils/graphExplorer'
import AppIcon from './AppIcon.vue'

const props=withDefaults(defineProps<{
  nodes:PositionedNode[]
  edges:ExplorerRelation[]
  centerId:string
  readableIds?:string[]
  appearance?:'cards'|'graph'
  /** Nodes to locate: they and their 1-hop neighbours stay lit, the rest of the graph dims. */
  focusIds?:string[]
  /** Hovering a node temporarily lights its neighbourhood (only when nothing is focused). */
  hoverHighlight?:boolean
  /** Emit node clicks immediately instead of waiting for the ripple animation. */
  instantActivate?:boolean
  /** Hide relation labels and muted node labels below this zoom (unless they are lit). */
  minLabelScale?:number
}>(),{appearance:'cards',minLabelScale:0})
const emit=defineEmits<{ focus:[id:string]; read:[id:string]; connections:[id:string]; relation:[edge:ExplorerRelation]; details:[]; blank:[] }>()
const svg=useTemplateRef<SVGSVGElement>('svg')
const {camera,size,panning,fit,zoom,pan,clientPoint,worldPoint,startPan,movePan,endPan}=useGraphCamera(svg)
const markerId='arrow-'+useId().replace(/:/g,'')
const offsets=ref<Record<string,Point>>({})
const draggingId=shallowRef('')
const hoveredEdge=shallowRef(''),selectedEdge=shallowRef('')
const rippleId=shallowRef('')
const rippleNode=computed(()=>nodes.value.find(node=>node.id===rippleId.value))
let activationTimer:ReturnType<typeof setTimeout>|undefined
let drag:{id:string;start:Point;origin:Point;client:Point;moved:boolean}|null=null
let suppressClick=false

const nodes=computed(()=>props.nodes.map(n=>({
  ...n,
  ...(offsets.value[n.id]??{}),
  lines:nodeLabel(n.name,n.kind==='topic'?9:props.appearance==='graph'?6.5:10),
  radius:n.kind==='topic'?64:graphNodeRadius(n.name),
})))
const byId=computed(()=>new Map(nodes.value.map(n=>[n.id,n])))
const edges=computed(()=>{
  const groups=new Map<string,ExplorerRelation[]>()
  for(const edge of props.edges){
    const key=[edge.from,edge.to].sort().join(':')
    const group=groups.get(key)??[]
    group.push(edge)
    groups.set(key,group)
  }
  return props.edges.flatMap(edge=>{
    const from=byId.value.get(edge.from),to=byId.value.get(edge.to)
    if(!from||!to)return []
    const group=groups.get([edge.from,edge.to].sort().join(':'))!
    const lane=group.findIndex(r=>r.id===edge.id)-(group.length-1)/2
    const geometry=props.appearance==='graph'
      ? graphEdgeGeometry(from,to,lane,from.radius,to.radius)
      : edgeGeometry(from,to,lane)
    return [{...edge,...geometry,label:relationMeanings[edge.type]??edge.type}]
  })
})
const hoverId=shallowRef('')
const focusSet=computed(()=>{
  if(props.focusIds?.length)return new Set(props.focusIds)
  return props.hoverHighlight&&hoverId.value?new Set([hoverId.value]):new Set<string>()
})
const dimming=computed(()=>focusSet.value.size>0)
const litSet=computed(()=>{
  const lit=new Set(focusSet.value)
  if(!lit.size)return lit
  for(const edge of props.edges){
    if(focusSet.value.has(edge.from))lit.add(edge.to)
    if(focusSet.value.has(edge.to))lit.add(edge.from)
  }
  return lit
})
const edgeLit=(edge:ExplorerRelation)=>focusSet.value.has(edge.from)||focusSet.value.has(edge.to)
const showEdgeLabel=(edge:ExplorerRelation)=>!edge.presentation&&(dimming.value?edgeLit(edge):camera.value.scale>=props.minLabelScale)
const showNodeLabel=(node:{id:string;muted?:boolean})=>!node.muted||litSet.value.has(node.id)||camera.value.scale>=props.minLabelScale

let flight=0
/** Smoothly move the camera so the given nodes fill the viewport. */
function flyTo(ids:Set<string>){
  const targets=nodes.value.filter(n=>ids.has(n.id))
  if(!targets.length)return
  const xs=targets.map(n=>n.x),ys=targets.map(n=>n.y)
  const from={...camera.value}
  fit({minX:Math.min(...xs)-70,minY:Math.min(...ys)-70,maxX:Math.max(...xs)+70,maxY:Math.max(...ys)+70,padding:36,maxScale:1.15})
  const to={...camera.value}
  camera.value=from
  const id=++flight,start=performance.now(),duration=520
  const step=(now:number)=>{
    if(id!==flight)return
    const t=Math.min(1,(now-start)/duration),e=1-Math.pow(1-t,3)
    camera.value={x:from.x+(to.x-from.x)*e,y:from.y+(to.y-from.y)*e,scale:from.scale+(to.scale-from.scale)*e}
    if(t<1)requestAnimationFrame(step)
  }
  requestAnimationFrame(step)
}
watch(()=>(props.focusIds??[]).join(','),value=>{if(value)flyTo(litSet.value)})

let blankDown:Point|null=null
function svgPointerDown(event:PointerEvent){
  blankDown=clientPoint(event)
  flight++
  startPan(event)
}
function svgClick(event:MouseEvent){
  const down=blankDown
  blankDown=null
  if(!down)return
  const point=clientPoint(event)
  if(Math.hypot(point.x-down.x,point.y-down.y)<5)emit('blank')
}

function fitCurrent(){
  if(!nodes.value.length){fit();return}
  const radius=props.appearance==='graph'?70:96
  const xs=nodes.value.map(n=>n.x),ys=nodes.value.map(n=>n.y)
  fit({minX:Math.min(...xs)-radius,minY:Math.min(...ys)-radius,maxX:Math.max(...xs)+radius,maxY:Math.max(...ys)+radius,padding:28})
}
watch(()=>props.nodes,(next,previous)=>{
  const layoutChanged=!previous||next.length!==previous.length||next.some((node,index)=>node.id!==previous[index]?.id||node.x!==previous[index]?.x||node.y!==previous[index]?.y)
  if(layoutChanged){
    offsets.value={}
    selectedEdge.value=''
    fitCurrent()
  }
},{immediate:true})
watch(()=>props.edges,()=>{selectedEdge.value=''})
function startNode(event:PointerEvent,id:string){
  if(event.button!==0)return
  const node=byId.value.get(id)!
  drag={id,start:worldPoint(event),origin:{x:node.x,y:node.y},client:clientPoint(event),moved:false}
  suppressClick=false
  ;(event.currentTarget as Element).setPointerCapture(event.pointerId)
}
function pointerMove(event:PointerEvent){
  if(!drag){movePan(event);return}
  const point=worldPoint(event),client=clientPoint(event)
  if(Math.hypot(client.x-drag.client.x,client.y-drag.client.y)>5)drag.moved=true
  if(!drag.moved)return
  draggingId.value=drag.id
  offsets.value={...offsets.value,[drag.id]:{x:drag.origin.x+point.x-drag.start.x,y:drag.origin.y+point.y-drag.start.y}}
}
function pointerUp(event:PointerEvent){
  if(drag){
    suppressClick=drag.moved
    if((event.target as Element).hasPointerCapture?.(event.pointerId))(event.target as Element).releasePointerCapture(event.pointerId)
    drag=null
    draggingId.value=''
  }
  endPan(event)
}
function activateEdge(edge:ExplorerRelation){
  if(suppressClick){suppressClick=false;return}
  selectedEdge.value=edge.id
  if(!edge.presentation)emit('relation',edge)
}
function activate(id:string){
  if(suppressClick){suppressClick=false;return}
  if(props.appearance==='graph'&&props.instantActivate){
    if(activationTimer)clearTimeout(activationTimer)
    rippleId.value=id
    activationTimer=setTimeout(()=>{rippleId.value='';activationTimer=undefined},620)
    emit('focus',id)
    return
  }
  if(props.appearance==='graph'){
    if(activationTimer)clearTimeout(activationTimer)
    rippleId.value=id
    activationTimer=setTimeout(()=>{
      rippleId.value=''
      activationTimer=undefined
      emit('focus',id)
    },620)
    return
  }
  if(id===props.centerId)emit('details')
  else emit('focus',id)
}
onUnmounted(()=>{if(activationTimer)clearTimeout(activationTimer)})
function keyboard(event:KeyboardEvent){
  if(event.target!==svg.value)return
  const directions:Record<string,Point>={ArrowLeft:{x:60,y:0},ArrowRight:{x:-60,y:0},ArrowUp:{x:0,y:60},ArrowDown:{x:0,y:-60}}
  const point=directions[event.key]
  if(point){event.preventDefault();pan(point.x,point.y)}
  else if(event.key==='+'||event.key==='='){event.preventDefault();zoom(1.2)}
  else if(event.key==='-'){event.preventDefault();zoom(.8)}
  else if(event.key==='0'){event.preventDefault();offsets.value={};fitCurrent()}
}
</script>

<template>
  <div class="explorer-canvas-wrap" :class="{panning,'moving-node':!!draggingId,'graph-appearance':appearance==='graph',dimming}">
    <svg ref="svg" class="explorer-svg" :viewBox="'0 0 '+size.width+' '+size.height" tabindex="0" role="group" aria-label="知识关联画布；拖动知识节点调整位置；滚轮缩放，拖动画布平移，按 0 适应画布"
      @pointerdown="svgPointerDown" @click="svgClick" @pointermove="pointerMove" @pointerup="pointerUp" @pointercancel="pointerUp" @keydown="keyboard" @wheel.prevent="zoom(Math.exp(-$event.deltaY*.0012),clientPoint($event))">
      <defs><marker :id="markerId" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 1 1 L 8 5 L 1 9" fill="none" stroke="var(--accent)" stroke-width="1.5"/></marker></defs>
      <g :transform="'translate('+camera.x+' '+camera.y+') scale('+camera.scale+')'">
        <g v-for="edge in edges" :key="edge.id" class="explorer-edge" :class="{active:hoveredEdge===edge.id,selected:selectedEdge===edge.id,'dimension-branch':edge.presentation,lit:dimming&&edgeLit(edge),dimmed:dimming&&!edgeLit(edge)}" role="button" tabindex="0"
          :aria-label="edge.presentation?edge.explanation:(byId.get(edge.from)?.name??'')+' '+edge.label+' '+(byId.get(edge.to)?.name??'')+'，查看关系'"
          @pointerdown.stop @mouseenter="hoveredEdge=edge.id" @mouseleave="hoveredEdge=''" @focus="selectedEdge=edge.id" @click.stop="activateEdge(edge)" @keydown.enter.prevent="activateEdge(edge)" @keydown.space.prevent="activateEdge(edge)">
          <title>{{ edge.explanation }}</title>
          <path class="edge-hit" :d="edge.path"/>
          <path class="edge-stroke" :d="edge.path" :marker-start="edge.type==='CONTRASTS_WITH'?'url(#'+markerId+')':undefined" :marker-end="edge.presentation?undefined:'url(#'+markerId+')'"/>
          <text v-if="showEdgeLabel(edge)" :x="edge.x" :y="edge.y" text-anchor="middle">{{ edge.label }}</text>
        </g>
        <circle v-if="rippleNode" class="node-ripple" :cx="rippleNode.x" :cy="rippleNode.y" :r="rippleNode.radius+7" aria-hidden="true"/>
        <g v-for="node in nodes" :key="node.id" class="explorer-node" :class="{'graph-node':appearance==='graph','topic-node':node.kind==='topic','ripple-source':rippleId===node.id,center:node.center,highlighted:node.sourceHighlighted,dimension:node.kind==='dimension','dimension-active':node.active,dragging:draggingId===node.id,'context-node':node.muted,focused:focusSet.has(node.id),lit:dimming&&litSet.has(node.id)&&!focusSet.has(node.id),dimmed:dimming&&!litSet.has(node.id)}"
          :style="{transform:'translate('+node.x+'px,'+node.y+'px)'}" role="button" tabindex="0"
          :aria-expanded="node.kind==='dimension'?!!node.active:undefined"
          :aria-label="node.kind==='topic'?node.name+'，'+(node.count??0)+' 个知识点，展开主题':node.kind==='dimension'?node.name+'，'+node.topic+'，'+(node.active?'收起':'展开'):(node.sourceHighlighted?'原文重点，':'')+(node.kind==='content'?node.name+'，阅读完整内容':node.center?node.name+'，当前选中':node.name+'，点击查看六维学习内容')"
          @pointerdown.stop="startNode($event,node.id)" @click.stop="activate(node.id)" @mouseenter="hoverId=node.id" @mouseleave="hoverId===node.id&&(hoverId='')" @keydown.enter.prevent="suppressClick=false;activate(node.id)" @keydown.space.prevent="suppressClick=false;activate(node.id)">
          <title>{{ node.sourceHighlighted?'★ 原文重点 · ':'' }}{{ node.name }} · {{ node.topic||'未分类' }}&#10;{{ node.summary }}</title>
          <circle v-if="appearance==='graph'" :r="node.radius"/>
          <rect v-else x="-88" :y="node.kind==='dimension'?-30:-38" width="176" :height="node.kind==='dimension'?60:76" rx="6"/>
          <AppIcon v-if="node.sourceHighlighted&&node.kind!=='dimension'" name="star" :size="15" :x="appearance==='graph'?node.radius*.48:-78" :y="appearance==='graph'?-node.radius*.72:-32" class="node-highlight"/>
          <text v-if="appearance!=='graph'&&(node.kind!=='dimension'||node.topic)" class="explorer-node-topic" :y="node.kind==='dimension'?18:-20" text-anchor="middle">{{ node.center?'当前中心':node.topic||'未分类' }}</text>
          <text v-if="showNodeLabel(node)" class="explorer-node-name" :y="appearance==='graph'?(node.kind==='topic'?-9:node.lines.length>1?-5:5):node.kind==='dimension'?(node.topic?-4:6):node.lines.length>1?1:10" text-anchor="middle">
            <tspan v-for="(line,index) in node.lines" :key="index" x="0" :dy="index?(appearance==='graph'?16:20):0">{{ line }}</tspan>
          </text>
          <text v-if="appearance==='graph'&&node.kind==='topic'" class="explorer-node-count" y="25" text-anchor="middle">{{ node.count }} 个知识点</text>
        </g>
        <template v-if="appearance!=='graph'" v-for="node in nodes" :key="'actions-'+node.id">
          <g v-if="node.kind!=='dimension'&&(!readableIds||readableIds.includes(node.id))" class="node-read" :transform="'translate('+(node.x+66)+' '+(node.y-24)+')'" role="button" tabindex="0" :aria-label="'阅读 '+node.name+' 完整内容'" @pointerdown.stop @click.stop="emit('read',node.id)" @keydown.enter.stop.prevent="emit('read',node.id)" @keydown.space.stop.prevent="emit('read',node.id)">
            <title>阅读全文</title><rect x="-12" y="-12" width="24" height="24" rx="4"/><path d="M-6 -5 H-1 Q0 -5 0 -3 V6 Q-1 4 -3 4 H-6 Z M6 -5 H1 Q0 -5 0 -3 M0 6 Q1 4 3 4 H6 V-5"/>
          </g>
          <g v-if="node.kind==='knowledge'" class="node-read" :transform="'translate('+(node.x+66)+' '+(node.y+23)+')'" role="button" tabindex="0" :aria-label="'查看与 '+node.name+' 的关系'" @pointerdown.stop @click.stop="emit('connections',node.id)" @keydown.enter.stop.prevent="emit('connections',node.id)" @keydown.space.stop.prevent="emit('connections',node.id)">
            <title>查看真实关系</title><rect x="-12" y="-12" width="24" height="24" rx="4"/><AppIcon name="network" :size="14" x="-7" y="-7"/>
          </g>
        </template>
      </g>
    </svg>
    <div class="explorer-camera" aria-label="画布控制">
      <slot name="controls"/>
      <button aria-label="缩小图谱" @click="zoom(.8)">−</button><span>{{ Math.round(camera.scale*100) }}%</span><button aria-label="放大图谱" @click="zoom(1.25)">+</button><button aria-label="适应画布" title="适应画布" @click="offsets={};fitCurrent()"><AppIcon name="reset" :size="17"/></button>
    </div>
  </div>
</template>

<style scoped>
.explorer-canvas-wrap { position:relative; flex:1; min-height:320px; min-width:0; background:var(--raised); overflow:hidden; }
.explorer-svg { position:absolute; inset:0; width:100%; height:100%; touch-action:none; cursor:grab; }
.panning .explorer-svg,.moving-node .explorer-svg { cursor:grabbing; }
.explorer-edge { cursor:pointer; }
.dimension-branch .edge-stroke { stroke:var(--border); stroke-width:1.5; }
.edge-hit { stroke:transparent; stroke-width:20; fill:none; }
.edge-stroke { stroke:var(--graph-line); stroke-width:1.3; fill:none; }
.explorer-edge text { font:13px var(--font-body); fill:var(--accent); paint-order:stroke; stroke:var(--raised); stroke-width:6px; stroke-linejoin:round; }
.graph-appearance .explorer-edge text { font-size:11px; stroke-width:5px; }
.explorer-edge.active .edge-stroke,.explorer-edge.selected .edge-stroke,.explorer-edge:focus-visible .edge-stroke { stroke:var(--accent); stroke-width:2.5; }
.explorer-node { cursor:grab; outline:none; }
.explorer-node:focus,.explorer-node:focus-visible { outline:none; }
.explorer-node.dragging { cursor:grabbing; }
.node-ripple { fill:none; stroke:var(--accent); stroke-width:3.5; opacity:0; filter:drop-shadow(0 0 7px var(--accent)); transform-box:fill-box; transform-origin:center; animation:node-halo 620ms cubic-bezier(.16,.75,.28,1) forwards; pointer-events:none; }
.explorer-node.ripple-source circle { filter:drop-shadow(0 0 8px var(--accent)); animation:node-core-pulse 620ms ease-out forwards; }
@keyframes node-halo { 0% { opacity:0; transform:scale(.82); stroke-width:4; } 18% { opacity:.92; } 100% { opacity:0; transform:scale(2.25); stroke-width:1; } }
@keyframes node-core-pulse { 0%,100% { filter:none; } 20% { filter:drop-shadow(0 0 9px var(--accent)); } }
.explorer-node rect { fill:var(--surface); stroke:var(--control); stroke-width:1; }
.explorer-node circle { fill:var(--surface); stroke:var(--control); stroke-width:1.5; }
.explorer-node.highlighted:not(.center) rect,.explorer-node.highlighted:not(.center) circle { stroke:var(--warning); stroke-width:2; }
.node-highlight { color:var(--warning); fill:currentColor; }
.explorer-node.center rect,.explorer-node.center circle { fill:var(--active); stroke:var(--accent); stroke-width:2.5; }
.explorer-node.dimension rect { fill:var(--surface); stroke:var(--border); }
.explorer-node.dimension-active rect { fill:var(--active); stroke:var(--accent); stroke-width:1.5; }
.explorer-node.dimension-active .explorer-node-name { fill:var(--accent); }
.explorer-node.dimension .explorer-node-topic { font-size:11px; }
.explorer-node-topic { font:11px var(--font-body); fill:var(--muted); }
.explorer-node-name { font:500 16px var(--font-body); fill:var(--text); pointer-events:none; }
.graph-node .explorer-node-name { font-size:13px; font-weight:600; }
.graph-node.topic-node circle { fill:var(--active); stroke:var(--accent); stroke-width:2; }
.graph-node.topic-node .explorer-node-name { font-size:15px; }
.graph-node .explorer-node-count { font:11px var(--font-body); fill:var(--muted); pointer-events:none; }
.graph-appearance .dimension-branch .edge-stroke { stroke:var(--graph-line); stroke-width:1.3; stroke-dasharray:5 6; opacity:.62; }
.explorer-node.center .explorer-node-topic { fill:var(--accent); }
/* Locate mode: lit neighbourhood stays crisp, everything else steps back. */
.explorer-node,.explorer-edge { transition:opacity 220ms var(--ease-out); }
.explorer-node.dimmed { opacity:.14; }
.explorer-edge.dimmed { opacity:.07; }
.graph-node.context-node circle { stroke:var(--border); stroke-dasharray:3 3; }
.graph-node.context-node .explorer-node-name { fill:var(--muted); font-weight:500; }
.explorer-node.lit circle { stroke:var(--accent); stroke-width:2; stroke-dasharray:none; }
.explorer-node.lit .explorer-node-name { fill:var(--text); font-weight:600; }
.explorer-node.focused circle { fill:var(--accent); stroke:var(--accent); stroke-width:2; stroke-dasharray:none; filter:drop-shadow(0 0 10px rgba(8,126,139,.45)); }
.explorer-node.focused .explorer-node-name { fill:#fff; font-weight:700; }
.explorer-edge.lit .edge-stroke { stroke:var(--accent); stroke-width:2.2; }
.explorer-edge.lit text { font-weight:600; }
.node-read { cursor:pointer; }
.node-read rect { fill:var(--surface); stroke:none; }
.node-read path { fill:none; stroke:var(--accent); stroke-width:1.4; }
.node-read:focus-visible { outline:none; }
.node-read:focus-visible rect { stroke:var(--accent); stroke-width:2; }
.explorer-node:focus-visible { outline:none; }
.explorer-node:focus-visible rect,.explorer-node:focus-visible circle { stroke:var(--accent); stroke-width:3; stroke-dasharray:5 2; }
.explorer-camera { position:absolute; display:flex; align-items:center; gap:var(--s1); left:var(--s4); bottom:var(--s4); width:max-content; max-width:calc(100% - 32px); overflow-x:auto; border:1px solid var(--border); border-radius:var(--radius-sm); background:var(--surface); padding:var(--s2) var(--s3); box-shadow:var(--nav-shadow); }
:slotted(.dimension-dock-label) { max-width:120px; overflow:hidden; text-overflow:ellipsis; }
:slotted(.dimension-pagination) { flex:none; }
.explorer-camera button { display:grid; place-items:center; border:0; background:none; min-width:32px; height:32px; font-size:18px; }
.explorer-camera span { font:var(--fs-xs) var(--font-mono); min-width:40px; text-align:center; }
@media(hover:hover) { .explorer-node:hover rect,.explorer-node:hover circle { stroke:var(--accent); } .explorer-camera button:hover { background:var(--active); } }
@media(prefers-reduced-motion:no-preference) { .explorer-node:not(.dragging) { transition:transform 240ms var(--ease-out); } }
@media(max-width:600px) { .explorer-canvas-wrap { min-height:350px; } .explorer-camera { left:var(--s2); bottom:var(--s2); max-width:calc(100% - 16px); padding:var(--s1) var(--s2); } .explorer-camera button { min-width:28px; } }
</style>