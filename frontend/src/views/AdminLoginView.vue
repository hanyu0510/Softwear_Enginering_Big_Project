<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { loginAdmin } from '../api/admin'
import { describeError } from '../api/http'
import AdminBrandLogo from '../components/AdminBrandLogo.vue'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'

const route = useRoute()
const router = useRouter()
const username = ref('')
const password = ref('')
const showPassword = ref(false)
const busy = ref(false)
const error = ref('')

async function submit() {
  if (busy.value) return
  if (!username.value.trim()) { error.value = '请输入管理员用户名。'; return }
  busy.value = true
  error.value = ''
  try {
    await loginAdmin(username.value.trim(), password.value)
    if (router.currentRoute.value.path === '/admin/login') await router.replace('/admin/dashboard')
  } catch (problem) {
    error.value = problem.status === 401 ? '用户名或密码不正确，或账号已停用。' : describeError(problem)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="yida-admin-login">
    <div class="login-shell">
      <aside class="login-brand-card" aria-label="系统简介">
        <div class="brand-top">
          <div class="yida-wordmark">
            <AdminBrandLogo light />
          </div>
          <h1 class="brand-headline">衣搭运营与内容安全<br>管理工作台</h1>
          <p class="brand-lead">面向平台管理员的独立后台，统一承接全站数据总览、社区举报审核、用户治理与衣橱运营洞察。</p>

          <ul class="brand-features">
            <li>
              <span class="feat-icon"><AppIcon name="grid" /></span>
              <div>
                <strong>全站总览与运营洞察</strong>
                <p>实时掌握发帖举报趋势、衣橱品类分布与推荐好评率。</p>
              </div>
            </li>
            <li>
              <span class="feat-icon"><AppIcon name="bell" /></span>
              <div>
                <strong>分级权限与差异化审核</strong>
                <p>超级/普通管理员隔离，支持帖子、评论、用户精准处置。</p>
              </div>
            </li>
            <li>
              <span class="feat-icon"><AppIcon name="check" /></span>
              <div>
                <strong>全链路审计与会话安全</strong>
                <p>独立 2 小时管理会话，敏感操作全程留痕并支持导出 CSV。</p>
              </div>
            </li>
          </ul>
        </div>
        <p class="brand-foot">YIDA Smart Wardrobe &amp; Community · Admin Console</p>
      </aside>

      <div class="login-form-card">
        <div class="card-header">
          <span class="sakura-pill">独立管理员入口</span>
          <h2>欢迎回到 YIDA 管理台</h2>
          <p>请使用专用管理员账号登录，普通用户账号无法访问后台。</p>
        </div>

        <p v-if="route.query.expired" class="alert-box is-warn" role="status">管理会话已失效，请重新登录。</p>

        <form class="login-form" @submit.prevent="submit">
          <div class="yida-field">
            <label for="admin-name">管理员用户名</label>
            <input
              id="admin-name"
              v-model="username"
              class="yida-input"
              autocomplete="username"
              required
              maxlength="64"
              placeholder="请输入管理员用户名"
            >
          </div>

          <div class="yida-field">
            <label for="admin-password">登录密码</label>
            <div class="password-wrap">
              <input
                id="admin-password"
                v-model="password"
                class="yida-input"
                :type="showPassword ? 'text' : 'password'"
                autocomplete="current-password"
                required
                maxlength="256"
                placeholder="请输入密码"
              >
              <button
                type="button"
                class="pw-toggle"
                :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                @click="showPassword = !showPassword"
              >
                <AppIcon :name="showPassword ? 'eyeOff' : 'eye'" />
              </button>
            </div>
          </div>

          <p v-if="error" class="alert-box is-err wrap" role="alert">{{ error }}</p>

          <AppButton type="submit" class="yida-submit full" :busy="busy">登录管理台</AppButton>
        </form>

        <div class="login-footer">
          <RouterLink class="back-user-link" to="/login">← 返回普通用户登录</RouterLink>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.yida-admin-login {
  min-height: 100vh;
  display: grid;
  place-items: center;
  padding: 24px;
  background:
    radial-gradient(circle at 12% 10%, rgba(249, 230, 242, .85), transparent 40%),
    radial-gradient(circle at 88% 90%, rgba(235, 224, 245, .7), transparent 42%),
    #f6f5f9;
  color: #1f141d;
}

.login-shell {
  width: min(100%, 980px);
  display: grid;
  grid-template-columns: minmax(320px, 1.05fr) minmax(320px, 1fr);
  gap: 20px;
  align-items: stretch;
}

.login-brand-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 36px 34px;
  border-radius: 24px;
  background:
    radial-gradient(circle at 90% 10%, rgba(217, 50, 122, .22), transparent 42%),
    linear-gradient(160deg, #2b1227 0%, #1d0c1a 100%);
  color: #fff;
  box-shadow: 0 18px 40px rgba(38, 16, 34, .14);
}

.yida-wordmark { display: flex; align-items: center; gap: 4px; margin-bottom: 32px; }
.wordmark-text { font-size: 1.55rem; font-weight: 900; letter-spacing: .04em; color: #fff; }
.wordmark-star { color: #f472b6; font-size: .95rem; margin-top: -10px; }
.wordmark-badge {
  margin-left: 8px; padding: 3px 10px; border-radius: 999px;
  background: rgba(249, 230, 242, .16); color: #fbcfe8;
  font-size: .74rem; font-weight: 600;
}

.brand-headline {
  font-size: clamp(1.5rem, 2.2vw, 1.95rem);
  line-height: 1.32;
  font-weight: 700;
  margin: 0 0 12px;
}
.brand-lead { font-size: .88rem; line-height: 1.65; color: rgba(255, 255, 255, .74); margin: 0 0 28px; }

.brand-features { list-style: none; margin: 0; padding: 0; display: grid; gap: 16px; }
.brand-features li { display: flex; align-items: flex-start; gap: 12px; }
.feat-icon {
  width: 34px; height: 34px; border-radius: 50%; flex: none;
  display: grid; place-items: center;
  background: rgba(249, 230, 242, .14); color: #fbcfe8;
}
.feat-icon .icon { width: 16px; height: 16px; }
.brand-features strong { display: block; font-size: .88rem; color: #fff; margin-bottom: 2px; }
.brand-features p { font-size: .78rem; color: rgba(255, 255, 255, .66); line-height: 1.5; margin: 0; }
.brand-foot { font-size: .74rem; color: rgba(255, 255, 255, .45); margin-top: 28px; }

.login-form-card {
  padding: 40px 36px;
  border-radius: 24px;
  background: #fff;
  border: 1px solid rgba(38, 16, 34, .06);
  box-shadow: 0 12px 32px rgba(38, 16, 34, .06);
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 22px;
}

.card-header { display: grid; gap: 6px; }
.sakura-pill {
  justify-self: start;
  padding: 4px 12px; border-radius: 999px;
  background: #f9e6f2; color: #9d174d;
  font-size: .75rem; font-weight: 600;
}
.card-header h2 { font-size: 1.45rem; font-weight: 700; color: #1f141d; margin: 4px 0 0; }
.card-header p { font-size: .84rem; color: #7a6e78; margin: 0; }

.login-form { display: grid; gap: 16px; }
.yida-field { display: grid; gap: 6px; }
.yida-field label { font-size: .82rem; font-weight: 600; color: #3f2d3c; }
.yida-input {
  width: 100%; height: 46px; padding: 0 16px;
  border-radius: 14px; border: 1px solid transparent;
  background: #f6f5f9; color: #1f141d; font-size: .92rem;
  transition: border-color .15s, background .15s, box-shadow .15s;
}
.yida-input:focus {
  outline: none;
  background: #fff;
  border-color: #d9327a;
  box-shadow: 0 0 0 3px rgba(217, 50, 122, .12);
}
.password-wrap { position: relative; }
.password-wrap .yida-input { padding-right: 44px; }
.pw-toggle {
  position: absolute; inset: 0 4px 0 auto; width: 40px;
  display: grid; place-items: center; border: 0; background: transparent;
  color: #7a6e78;
}
.pw-toggle .icon { width: 18px; height: 18px; }
.pw-toggle:hover { color: #261022; }

.alert-box { margin: 0; padding: 10px 14px; border-radius: 12px; font-size: .82rem; font-weight: 500; }
.alert-box.is-warn { background: #fff7ed; color: #9a3412; border: 1px solid #fed7aa; }
.alert-box.is-err { background: #fdf2f8; color: #be185d; border: 1px solid #fbcfe8; }

.yida-submit,
.login-card :deep(.brand-button.t-button) {
  background: #261022 !important;
  color: #fff !important;
  border-color: #261022 !important;
  border-radius: 999px !important;
  min-height: 48px;
}
.login-card :deep(.t-button::after) { display: none !important; border: 0 !important; }
.yida-submit:hover { background: #3b1935 !important; }

.login-footer { padding-top: 14px; border-top: 1px solid #f2eff5; text-align: center; }
.back-user-link { font-size: .84rem; font-weight: 600; color: #7a6e78; }
.back-user-link:hover { color: #261022; }

@media (max-width: 820px) {
  .yida-admin-login { padding: 14px; align-content: start; }
  .login-shell { grid-template-columns: minmax(0, 1fr); gap: 14px; }
  .login-brand-card { padding: 22px 20px; border-radius: 20px; }
  .yida-wordmark { margin-bottom: 14px; }
  .brand-headline { font-size: 1.3rem; margin-bottom: 6px; }
  .brand-lead { font-size: .82rem; margin-bottom: 0; }
  .brand-features, .brand-foot { display: none; }
  .login-form-card { padding: 26px 20px; border-radius: 20px; }
}
</style>
