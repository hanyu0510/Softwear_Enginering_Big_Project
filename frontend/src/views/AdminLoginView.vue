<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { loginAdmin } from '../api/admin'
import { describeError } from '../api/http'
import AppButton from '../components/AppButton.vue'
import photo from '../assets/auth/login.png'

const route = useRoute()
const router = useRouter()
const username = ref('')
const password = ref('')
const busy = ref(false)
const error = ref('')

async function submit() {
  if (busy.value) return
  if (!username.value.trim()) { error.value = '请输入管理员用户名。'; return }
  busy.value = true
  error.value = ''
  try {
    await loginAdmin(username.value.trim(), password.value)
    if (router.currentRoute.value.path === '/admin/login') await router.replace('/admin/reports')
  } catch (problem) {
    error.value = problem.status === 401 ? '用户名或密码不正确，或账号已停用。' : describeError(problem)
  }
  finally { busy.value = false }
}
</script>

<template>
  <section class="auth-layout admin-auth">
    <figure class="auth-photo"><img :src="photo" alt="" fetchpriority="high"></figure>
    <div class="auth-panel">
      <div class="page-lead"><p class="eyebrow">衣搭管理工作台</p><h1 class="display">管理员登录</h1><p class="body-small muted">使用专用管理员账号查看举报和审核记录。</p></div>
      <p v-if="route.query.expired" class="notice is-warning" role="status">管理会话已失效，请重新登录。</p>
      <form class="auth-form stack" @submit.prevent="submit">
        <div class="field"><label for="admin-name">管理员用户名</label>
          <input id="admin-name" v-model="username" class="control" autocomplete="username" required maxlength="64" placeholder="输入用户名"></div>
        <div class="field"><label for="admin-password">密码</label>
          <input id="admin-password" v-model="password" class="control" type="password" autocomplete="current-password" required maxlength="256" placeholder="输入密码">
        </div>
        <p v-if="error" class="notice is-error wrap" role="alert">{{ error }}</p>
        <AppButton type="submit" class="full" :busy="busy">登录</AppButton>
      </form>
      <nav class="auth-links" aria-label="登录入口"><RouterLink class="text-button" to="/login">返回用户登录</RouterLink></nav>
    </div>
  </section>
</template>

<style scoped>
.admin-auth .eyebrow { margin: 0 0 5px; }
.admin-auth .auth-photo img { object-position: center 45%; }
</style>
