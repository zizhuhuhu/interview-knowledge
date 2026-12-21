<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'

type Point = { x:number; y:number; vx:number; vy:number }
const canvas = ref<HTMLCanvasElement>()
let cleanup: (()=>void) | undefined

onMounted(()=>{
 const el=canvas.value
 const ctx=el?.getContext('2d')
 if(!el||!ctx)return
 const motion=window.matchMedia('(prefers-reduced-motion: reduce)')
 const pointer={x:0,y:0,active:false}
 let points:Point[]=[], width=0, height=0, frame=0, last=0
 const linkRadius=138, mouseRadius=180
 const ink='8, 126, 139'

 function draw(dt:number){
  if(!ctx)return
  ctx.clearRect(0,0,width,height)
  for(const p of points){
   p.x+=p.vx*dt;p.y+=p.vy*dt
   if(pointer.active&&dt){
    const dx=pointer.x-p.x,dy=pointer.y-p.y,d=Math.hypot(dx,dy)
    if(d>30&&d<mouseRadius){
     const pull=(1-d/mouseRadius)*.55*dt
     p.x+=dx/d*pull;p.y+=dy/d*pull
    }
   }
   if(p.x<0||p.x>width){p.x=Math.max(0,Math.min(width,p.x));p.vx*=-1}
   if(p.y<0||p.y>height){p.y=Math.max(0,Math.min(height,p.y));p.vy*=-1}
  }
  ctx.lineWidth=.85
  for(let i=0;i<points.length;i++){
   const a=points[i]!
   for(let j=i+1;j<points.length;j++){
    const b=points[j]!,d=Math.hypot(a.x-b.x,a.y-b.y)
    if(d>=linkRadius)continue
    ctx.strokeStyle='rgba('+ink+','+(.32*(1-d/linkRadius))+')'
    ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke()
   }
   if(pointer.active){
    const d=Math.hypot(a.x-pointer.x,a.y-pointer.y)
    if(d<mouseRadius){
     ctx.strokeStyle='rgba('+ink+','+(.52*(1-d/mouseRadius))+')'
     ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(pointer.x,pointer.y);ctx.stroke()
    }
   }
   ctx.fillStyle='rgba('+ink+',.38)'
   ctx.beginPath();ctx.arc(a.x,a.y,1.4,0,Math.PI*2);ctx.fill()
  }
 }
 function tick(now:number){
  const dt=last?Math.min((now-last)/16.667,2):0
  last=now;draw(dt);frame=requestAnimationFrame(tick)
 }
 function resize(){
  if(!el||!ctx)return
  const rect=el.getBoundingClientRect()
  width=rect.width;height=rect.height
  const dpr=Math.min(window.devicePixelRatio||1,2)
  el.width=Math.round(width*dpr);el.height=Math.round(height*dpr)
  ctx.setTransform(dpr,0,0,dpr,0,0)
  const count=Math.max(26,Math.min(150,Math.round(width*height/11500)))
  points=Array.from({length:count},()=>{
   const angle=Math.random()*Math.PI*2,speed=.12+Math.random()*.28
   return {x:Math.random()*width,y:Math.random()*height,vx:Math.cos(angle)*speed,vy:Math.sin(angle)*speed}
  })
  draw(0)
 }
 function move(e:PointerEvent){
  if(!el||motion.matches||e.pointerType==='touch'){pointer.active=false;return}
  const rect=el.getBoundingClientRect()
  pointer.x=e.clientX-rect.left;pointer.y=e.clientY-rect.top
  pointer.active=pointer.x>=0&&pointer.x<=width&&pointer.y>=0&&pointer.y<=height
 }
 function clearPointer(){pointer.active=false}
 function leave(e:PointerEvent){if(!e.relatedTarget)clearPointer()}
 function syncMotion(){
  cancelAnimationFrame(frame);last=0;clearPointer()
  if(motion.matches)draw(0)
  else frame=requestAnimationFrame(tick)
 }
 const observer=new ResizeObserver(resize)
 observer.observe(el)
 window.addEventListener('pointermove',move,{passive:true})
 window.addEventListener('pointerout',leave,{passive:true})
 window.addEventListener('blur',clearPointer)
 motion.addEventListener('change',syncMotion)
 resize();syncMotion()
 cleanup=()=>{
  cancelAnimationFrame(frame);observer.disconnect()
  window.removeEventListener('pointermove',move)
  window.removeEventListener('pointerout',leave)
  window.removeEventListener('blur',clearPointer)
  motion.removeEventListener('change',syncMotion)
 }
})
onUnmounted(()=>cleanup?.())
</script>

<template>
 <canvas ref="canvas" class="home-network" aria-hidden="true"></canvas>
</template>

<style scoped>
.home-network{position:fixed;inset:calc(var(--topbar-height) + 1px) 0 0;width:100%;height:calc(100dvh - var(--topbar-height) - 1px);display:block;pointer-events:none;z-index:0;mask-image:radial-gradient(ellipse at center,rgba(0,0,0,.28) 0%,rgba(0,0,0,.48) 30%,#000 72%)}
</style>
