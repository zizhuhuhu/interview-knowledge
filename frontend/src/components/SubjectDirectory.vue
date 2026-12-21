<script setup lang="ts">
import { computed, shallowRef, watch } from 'vue'
import type { Knowledge } from '../stores/admin'
import { isSourceHighlighted } from '../utils/sourceHighlights'
import AppIcon from './AppIcon.vue'
import SubjectDirectoryBranch, { type SubjectRow } from './SubjectDirectoryBranch.vue'
import type { OutlineUnit, TeachingOutline } from '../composables/useTeachingOutlines'

const props = defineProps<{ items: Knowledge[]; outlines: TeachingOutline[]; selectedId?: string; searching?: boolean; documentId?: string }>()
const emit = defineEmits<{ select: [id: string]; section: [value: { knowledgeId: string; query: string }] }>()
const expanded = shallowRef(new Set<string>())
const collapsedGroups = shallowRef(new Set(['公共基础', '其它知识']))

const directory = computed(() => {
  const available = new Map(props.items.map(node => [node.id, node]))
  const rows = new Map<string, SubjectRow>()
  const parents = new Map<string, string>()
  const groupOrder = new Set<string>()
  const handled = new Set<string>()
  const fallbackGroups = new Map<string, string>()

  for (const outline of props.outlines) {
    const homes = new Map<string, SubjectRow>()
    function visit(unit: OutlineUnit, group: string, parent?: SubjectRow) {
      if (unit.kind === 'GROUP') {
        group = unit.title
        groupOrder.add(group)
      }
      const nodeId = unit.subjectKnowledgeId || unit.detailKnowledgeId
      if (nodeId) {
        const node = available.get(nodeId)
        const row: SubjectRow = rows.get(nodeId) ?? {
          id: nodeId, name: unit.title, group, dimensionId: unit.dimensionId,
          children: [], details: [], highlight: !!node && isSourceHighlighted(node, props.documentId),
        }
        if (!rows.has(row.id)) {
          rows.set(row.id, row)
          if (parent && parent.id !== row.id) parents.set(row.id, parent.id)
        }
        parent = row
      }
      if (parent) homes.set(unit.unitId, parent)
      unit.children.forEach(child => visit(child, group, parent))
    }
    outline.units.forEach(unit => visit(unit, ''))
    for (const member of outline.memberships) {
      const node = available.get(member.knowledgeId)
      if (!node) continue
      if (member.role === 'SHARED') fallbackGroups.set(node.id, '公共基础')
      if (member.role === 'UNRESOLVED') fallbackGroups.set(node.id, '其它知识')
      const home = homes.get(member.primaryUnitId)
      if (!home || handled.has(node.id)) continue
      handled.add(node.id)
      if (home.id !== node.id) home.details.push(node)
      home.highlight ||= isSourceHighlighted(node, props.documentId)
    }
  }

  for (const node of props.items) {
    if (handled.has(node.id) || rows.has(node.id)) continue
    const group = fallbackGroups.get(node.id) || node.topic || '其它知识'
    groupOrder.add(group)
    rows.set(node.id, { id: node.id, name: node.name, group, children: [], details: [], highlight: isSourceHighlighted(node, props.documentId) })
  }

  for (const [childId, parentId] of parents) {
    const child = rows.get(childId)
    const parent = rows.get(parentId)
    if (child && parent) parent.children.push(child)
  }
  function prune(row: SubjectRow): boolean {
    row.children = row.children.filter(prune)
    return available.has(row.id) || row.details.length > 0 || row.children.length > 0
  }
  const roots = [...rows.values()].filter(row => !parents.has(row.id)).filter(prune)
  return {
    groups: [...groupOrder].map(name => ({ name, rows: roots.filter(row => row.group === name) })).filter(group => group.rows.length),
    rows, parents,
  }
})

function toggle(id: string) {
  const next = new Set(expanded.value)
  next.has(id) ? next.delete(id) : next.add(id)
  expanded.value = next
}

function toggleGroup(name: string) {
  const next = new Set(collapsedGroups.value)
  next.has(name) ? next.delete(name) : next.add(name)
  collapsedGroups.value = next
}

watch([directory, () => props.selectedId], ([tree, selected]) => {
  if (!selected) return
  const next = new Set(expanded.value)
  let parent = tree.parents.get(selected)
  while (parent && !next.has(parent)) {
    next.add(parent)
    parent = tree.parents.get(parent)
  }
  expanded.value = next
  const group = tree.rows.get(selected)?.group
  if (group && collapsedGroups.value.has(group)) toggleGroup(group)
}, { immediate: true })

const anyOpen = computed(() => directory.value.groups.some(group => !collapsedGroups.value.has(group.name)))
function toggleAll() {
  const collapse = anyOpen.value
  collapsedGroups.value = collapse ? new Set(directory.value.groups.map(group => group.name)) : new Set()
  expanded.value = collapse ? new Set() : new Set(directory.value.rows.keys())
}
defineExpose({ toggleAll, anyOpen })
</script>

<template>
 <div class="subject-directory" aria-label="专题学习目录">
  <section v-for="group in directory.groups" :key="group.name">
   <h3><button class="subject-group-toggle" @click="toggleGroup(group.name)" :aria-expanded="searching || !collapsedGroups.has(group.name)">
    <AppIcon :name="searching || !collapsedGroups.has(group.name) ? 'down' : 'chevron'" :size="16"/>{{ group.name }}
   </button></h3>
   <ul v-if="searching || !collapsedGroups.has(group.name)" class="subject-root">
    <SubjectDirectoryBranch v-for="row in group.rows" :key="row.id" :row="row"
      :expanded="expanded" :searching="!!searching" :selected-id="selectedId"
      @toggle="toggle" @select="emit('select',$event)" @section="emit('section',$event)"/>
   </ul>
  </section>
  <p v-if="!directory.groups.length">没有匹配知识</p>
 </div>
</template>

<style scoped>
.subject-directory{overflow:auto;min-height:0;flex:1;padding:12px 16px}
.subject-directory h3{font-size:12px;font-weight:500;color:var(--muted);padding:16px 8px 8px;border-bottom:1px solid var(--rule);margin-bottom:6px}
.subject-group-toggle{display:flex;align-items:center;gap:8px;width:100%;min-height:32px;padding:4px 0;border:0;background:none;text-align:left;color:var(--text);cursor:pointer}
.subject-group-toggle svg{flex:none;color:var(--muted)}
.subject-group-toggle:hover,.subject-group-toggle:hover svg{color:var(--accent)}
.subject-root{list-style:none;margin:0;padding:0}
</style>

