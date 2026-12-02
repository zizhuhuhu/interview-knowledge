import { nextTick, type Ref } from 'vue'

/** Keeps focus with the inspector when a compact workspace swaps list and detail. */
export function useInspectorNavigation(selectedId: Ref<string>, container: string) {
  let trigger: HTMLElement | null = null
  async function inspect(id: string, event: MouseEvent) {
    trigger = event.currentTarget as HTMLElement
    selectedId.value = id
    await nextTick()
    if (window.matchMedia('(max-width: 800px)').matches) {
      document.querySelector<HTMLElement>(`${container} .mobile-inspector-close`)?.focus()
    }
  }
  async function backToList() {
    selectedId.value = ''
    await nextTick()
    if (trigger?.isConnected) trigger.focus()
    else document.querySelector<HTMLElement>(`${container} button`)?.focus()
  }
  return { inspect, backToList }
}
