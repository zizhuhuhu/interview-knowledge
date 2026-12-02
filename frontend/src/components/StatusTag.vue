<script setup lang="ts">
import { computed } from 'vue'
const props = defineProps<{ status: string }>()
const states: Record<string, [string, string]> = {
  PUBLISHED: ['已入库', 'good'], DRAFT: ['未入库', 'neutral'], DISABLED: ['已停用', 'neutral'],
  UPLOADED: ['待解析', 'neutral'], QUEUED: ['排队中', 'neutral'],
  SUCCEEDED: ['已入库', 'good'], RUNNING: ['处理中', 'active'], FAILED: ['处理失败', 'bad'],
  TEXT_READY: ['正文就绪', 'neutral'], LOCAL: ['未上传', 'neutral'], AVAILABLE: ['已登记', 'neutral'], MISSING: ['待补充', 'warning'],
}
const state = computed(() => states[props.status] ?? [props.status, 'neutral'])
</script>
<template><span class="status-tag" :class="state[1]"><i></i>{{ state[0] }}</span></template>
