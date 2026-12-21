import { onMounted, onUnmounted, ref, shallowRef, type Ref } from 'vue'
import type { Point } from '../utils/graphExplorer'

export interface CameraBounds {
  minX:number
  minY:number
  maxX:number
  maxY:number
  padding?:number
  maxScale?:number
}

/** Owns viewport measurement and pan/zoom; graph topology never depends on DOM size. */
export function useGraphCamera(svg: Ref<SVGSVGElement | null>) {
  const size = ref({ width: 1000, height: 520 })
  const camera = ref({ x: 0, y: 0, scale: 1 })
  const panning = shallowRef(false)
  let observer: ResizeObserver | undefined
  let anchor: Point | null = null
  let origin = { x: 0, y: 0 }
  let fittedBounds:CameraBounds = {minX:0,minY:0,maxX:1040,maxY:520,padding:0}
  const fit = (bounds?:CameraBounds) => {
    if(bounds) fittedBounds=bounds
    const padding=fittedBounds.padding??48
    const minX=fittedBounds.minX-padding,minY=fittedBounds.minY-padding
    const maxX=fittedBounds.maxX+padding,maxY=fittedBounds.maxY+padding
    const width=Math.max(1,maxX-minX),height=Math.max(1,maxY-minY)
    const scale = Math.min((size.value.width - 48) / width, (size.value.height - 56) / height, fittedBounds.maxScale ?? 1.35)
    const centerX=(minX+maxX)/2,centerY=(minY+maxY)/2
    camera.value = { scale, x: size.value.width / 2 - centerX * scale, y: size.value.height / 2 - centerY * scale }
  }
  onMounted(() => {
    if (!svg.value) return
    observer = new ResizeObserver(entries => {
      const rect = entries[0]?.contentRect
      if (rect && rect.width && rect.height) { size.value = { width: rect.width, height: rect.height }; fit() }
    })
    observer.observe(svg.value)
  })
  onUnmounted(() => observer?.disconnect())
  function clientPoint(event: { clientX: number; clientY: number }): Point {
    const rect = svg.value?.getBoundingClientRect()
    return { x: event.clientX - (rect?.left ?? 0), y: event.clientY - (rect?.top ?? 0) }
  }
  function worldPoint(event: { clientX: number; clientY: number }): Point {
    const point = clientPoint(event)
    return { x: (point.x - camera.value.x) / camera.value.scale, y: (point.y - camera.value.y) / camera.value.scale }
  }
  function zoom(factor: number, point: Point = { x: size.value.width / 2, y: size.value.height / 2 }) {
    const scale = Math.min(2.8, Math.max(.16, camera.value.scale * factor))
    const ratio = scale / camera.value.scale
    camera.value = { ...camera.value, scale, x: point.x - (point.x - camera.value.x) * ratio, y: point.y - (point.y - camera.value.y) * ratio }
  }
  function startPan(event: PointerEvent) {
    if (event.button !== 0) return
    anchor = clientPoint(event); origin = { x: camera.value.x, y: camera.value.y }; panning.value = true
    svg.value?.setPointerCapture(event.pointerId)
  }
  function movePan(event: PointerEvent) {
    if (!anchor) return
    const point = clientPoint(event)
    camera.value = { ...camera.value, x: origin.x + point.x - anchor.x, y: origin.y + point.y - anchor.y }
  }
  function endPan(event: PointerEvent) {
    anchor = null; panning.value = false
    if (svg.value?.hasPointerCapture(event.pointerId)) svg.value.releasePointerCapture(event.pointerId)
  }
  function pan(x: number, y: number) { camera.value = { ...camera.value, x: camera.value.x + x, y: camera.value.y + y } }
  return { size, camera, panning, fit, zoom, pan, clientPoint, worldPoint, startPan, movePan, endPan }
}
