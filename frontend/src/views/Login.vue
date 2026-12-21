<script setup lang="ts">
import { reactive, shallowRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import AppIcon from '../components/AppIcon.vue'
const auth=useAuthStore(), router=useRouter(), route=useRoute()
const form=reactive({username:'',password:''}), busy=shallowRef(false), error=shallowRef('')
async function submit(){
 if(busy.value)return
 if(!form.username.trim()||!form.password){error.value='请输入账号和密码';return}
 busy.value=true;error.value=''
 try {
  await auth.login(form.username.trim(),form.password)
  form.password=''
  const next=String(route.query.redirect??'/overview')
  await router.replace(next.startsWith('/')&&!next.startsWith('//')&&!next.startsWith('/login')?next:'/overview')
 }catch(cause){error.value=cause instanceof Error?cause.message:'登录失败'}finally{busy.value=false}
}
</script>
<template><section class="login-page"><RouterLink to="/login" class="studio-brand"><img src="/favicon.svg" alt=""/><strong>知序</strong></RouterLink><div class="login-form"><span class="inspector-kicker">知识库管理</span><h1>登录管理端</h1><form @submit.prevent="submit"><label for="login-username">账号</label><el-input id="login-username" v-model="form.username" autocomplete="username" maxlength="64" :disabled="busy"/><label for="login-password">密码</label><el-input id="login-password" v-model="form.password" type="password" autocomplete="current-password" show-password maxlength="128" :disabled="busy"/><p v-if="error||auth.error" role="alert" class="login-error">{{ error||auth.error }}</p><el-button type="primary" native-type="submit" :loading="busy" class="login-submit">登录<AppIcon name="right" :size="16"/></el-button></form><RouterLink class="text-button" style="margin-top:20px" to="/user/login">用户登录与注册<AppIcon name="arrow" :size="15"/></RouterLink></div></section></template>
