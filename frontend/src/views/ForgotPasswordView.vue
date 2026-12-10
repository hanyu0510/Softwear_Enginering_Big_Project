<script setup>
import { useRoute } from 'vue-router'
import { courseEnabled } from '../api/capabilities'
import AuthForm from '../components/AuthForm.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
</script>

<template>
  <AuthForm v-if="courseEnabled" mode="reset" />
  <section v-else class="screen narrow">
    <header class="page-lead"><h1 class="display">找回密码</h1></header>
    <StatusPanel title="自助找回密码暂未开放" message="安全验证流程尚未启用。若仍可登录，请在账号管理中修改密码。">
      <RouterLink :to="{ path: '/login', query: { next: route.query.next } }" class="button secondary">返回登录</RouterLink>
    </StatusPanel>
  </section>
</template>
