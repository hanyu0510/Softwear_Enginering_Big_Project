<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { logout } from '../api/session'
import { describeError } from '../api/http'
import AppButton from '../components/AppButton.vue'
import AppSheet from '../components/AppSheet.vue'
const router = useRouter()
const ask = ref(false)
const busy = ref(false)
const message = ref('')
async function exit() {
  if (busy.value) return
  busy.value = true
  message.value = ''
  try {
    await logout()
    ask.value = false
    await router.replace('/login')
  } catch (error) {
    if (error.kind !== 'stale') message.value = describeError(error)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <section class="screen narrow settings-home">
    <h2>账号与安全</h2>
    <nav aria-label="账号与安全">
      <RouterLink to="/profile/edit">编辑资料<span>›</span></RouterLink>
      <RouterLink to="/profile/password">修改密码<span>›</span></RouterLink>
      <RouterLink to="/profile/email">换绑邮箱<span>›</span></RouterLink>
    </nav>
    <h2>隐私与偏好</h2>
    <nav aria-label="隐私与偏好">
      <RouterLink to="/profile/privacy">隐私设置<span>›</span></RouterLink>
      <RouterLink to="/profile/preferences">穿搭偏好<span>›</span></RouterLink>
    </nav>
    <button class="sign-out" @click="ask=true">退出登录</button>
    <AppSheet v-model="ask" title="退出登录？">
      <p class="body-small muted">当前登录会话将结束。</p>
      <p v-if="message" class="notice is-error" role="alert">{{ message }}</p>
      <div class="actions">
        <AppButton variant="secondary" :disabled="busy" @click="ask = false">继续使用</AppButton
        ><AppButton :busy="busy" @click="exit">退出</AppButton>
      </div>
    </AppSheet>
  </section>
</template>
<style scoped>
.settings-home { max-width: 680px; margin-inline:auto }
h2 { color:var(--muted); font-size:14px; margin:26px 12px 10px }
nav,.sign-out { display:block; width:100%; border-radius:20px; background:white; padding-inline:20px }
nav a { display:flex; min-height:56px; align-items:center; justify-content:space-between }
nav a+a { border-top:1px solid var(--line) }
nav a:hover { color:var(--brand-pressed) }
span { font-size:24px; color:var(--muted) }
.sign-out { margin-top:32px; min-height:52px; color:#a02a50; border:0; cursor:pointer }
</style>
