<script setup lang="ts">
import { computed } from 'vue'
import { Eye, Trash2, Users, LayoutDashboard, BookOpen, Network, Library, ClipboardCheck, FileText, Settings2, Search, Plus, ArrowUpRight, ArrowRight, ChevronRight, ChevronDown, ChevronsDownUp, ChevronsUpDown, Upload, CircleHelp, Menu, X, RefreshCw, Check, Clock3, CircleAlert, ExternalLink, Database, ChevronLeft, MoreHorizontal, SlidersHorizontal, Download, PanelLeftClose, Layers, FileUp, RotateCcw, LogOut, Star } from 'lucide-vue-next'
const props = withDefaults(defineProps<{ name: string; size?: number }>(), { size: 18 })
const icons: Record<string, typeof Search> = { users: Users, layout: LayoutDashboard, book: BookOpen, network: Network, library: Library, check: ClipboardCheck, file: FileText, settings: Settings2, search: Search, plus: Plus, arrow: ArrowUpRight, right: ArrowRight, chevron: ChevronRight, down: ChevronDown, 'collapse-all': ChevronsDownUp, 'expand-all': ChevronsUpDown, upload: Upload, help: CircleHelp, menu: Menu, x: X, refresh: RefreshCw, done: Check, clock: Clock3, alert: CircleAlert, external: ExternalLink, database: Database, left: ChevronLeft, more: MoreHorizontal, filter: SlidersHorizontal, download: Download, panel: PanelLeftClose, layers: Layers, fileup: FileUp, reset: RotateCcw, logout: LogOut, star: Star, eye: Eye, trash: Trash2 }
const component = computed(() => icons[props.name] ?? FileText)
</script>
<template><component :is="component" :size="size" :stroke-width="1.7" aria-hidden="true" /></template>
