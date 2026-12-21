<script setup lang="ts">
import ResumeManager from '../components/ResumeManager.vue'
import { request, requestFile } from '../api/client'
</script>
<template><ResumeManager admin :request="request" :request-file="requestFile"/></template>
