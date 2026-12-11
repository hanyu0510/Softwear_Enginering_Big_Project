<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { loginAdmin } from '../api/admin'
import { describeError } from '../api/http'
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
  <section class="console-login">
    <aside class="login-brand-pane" aria-label="系统简介">
      <div class="brand-top">
        <div class="brand-logo">
          <span class="brand-badge">衣</span>
          <div>
            <strong>YIDA Console</strong>
            <small>衣搭运营管理台</small>
          </div>
        </div>
        <h1 class="brand-headline">社区内容安全与<br>智能衣橱运营后台</h1>
        <p class="brand-lead">面向衣搭平台管理员的独立工作台，提供全站运行总览、多类型举报处置、用户治理与全链路审计能力。</p>

        <ul class="brand-features">
          <li>
            <span class="feat-dot" />
            <div>
              <strong>实时数据总览与业务洞察</strong>
              <p>聚合社区发帖、举报趋势、衣橱品类与推荐满意度。</p>
            </div>
          </li>
          <li>
            <span class="feat-dot" />
            <div>
              <strong>分级权限与差异化审核</strong>
              <p>超级/普通管理员隔离，支持帖子、评论、用户精准处置。</p>
            </div>
          </li>
          <li>
            <span class="feat-dot" />
            <div>
              <strong>单事务留痕与会话安全</strong>
              <p>独立 2 小时管理会话，操作全程写入审计日志并支持导出。</p>
            </div>
          </li>
        </ul>
      </div>
      <p class="brand-foot">YIDA Smart Wardrobe &amp; Community · Admin Portal</p>
    </aside>

    <div class="login-form-pane">
      <div class="login-card">
        <div class="card-header">
          <span class="console-pill">独立管理员入口</span>
          <h2>登录 YIDA Console</h2>
          <p>请使用专用管理员账号登录，普通用户账号无法访问后台。</p>
        </div>

        <p v-if="route.query.expired" class="alert-box is-warn" role="status">管理会话已失效，请重新登录。</p>

        <form class="login-form" @submit.prevent="submit">
          <div class="saas-field">
            <label for="admin-name">管理员用户名</label>
            <input
              id="admin-name"
              v-model="username"
              class="saas-input"
              autocomplete="username"
              required
              maxlength="64"
              placeholder="请输入管理员用户名"
            >
          </div>

          <div class="saas-field">
            <label for="admin-password">登录密码</label>
            <div class="password-wrap">
              <input
                id="admin-password"
                v-model="password"
                class="saas-input"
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

          <AppButton type="submit" class="saas-submit full" :busy="busy">登录管理台</AppButton>
        </form>

        <div class="login-footer">
          <RouterLink class="back-user-link" to="/login">← 返回普通用户登录</RouterLink>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.console-login {
  min-height: 100vh;
  display: grid;
  grid-template-columns: minmax(340px, 44%) minmax(0, 1fr);
  background: #f8fafc;
  color: #0f172a;
}

.login-brand-pane {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 44px clamp(28px, 4vw, 56px);
  background:
    radial-gradient(circle at 18% 15%, rgba(37, 99, 235, .24), transparent 45%),
    radial-gradient(circle at 85% 85%, rgba(56, 189, 248, .12), transparent 42%),
    #0f172a;
  color: #f8fafc;
  border-right: 1px solid #1e293b;
}

.brand-logo { display: flex; align-items: center; gap: 12px; margin-bottom: 44px; }
.brand-badge {
  width: 40px; height: 40px; border-radius: 10px;
  display: grid; place-items: center;
  background: #2563eb; color: #fff; font-weight: 700; font-size: 1.05rem;
  box-shadow: 0 6px 18px rgba(37, 99, 235, .35);
}
.brand-logo strong { display: block; font-size: 1.05rem; line-height: 1.2; }
.brand-logo small { display: block; font-size: .76rem; color: #94a3b8; }

.brand-headline {
  font-size: clamp(1.65rem, 2.4vw, 2.2rem);
  line-height: 1.28;
  font-weight: 700;
  letter-spacing: -.01em;
  margin: 0 0 14px;
}
.brand-lead { font-size: .92rem; line-height: 1.65; color: #cbd5e1; max-width: 420px; margin: 0 0 34px; }

.brand-features { list-style: none; margin: 0; padding: 0; display: grid; gap: 18px; max-width: 420px; }
.brand-features li { display: flex; align-items: flex-start; gap: 12px; }
.feat-dot {
  width: 8px; height: 8px; border-radius: 999px; margin-top: 7px; flex: none;
  background: #3b82f6; box-shadow: 0 0 0 4px rgba(59, 130, 246, .18);
}
.brand-features strong { display: block; font-size: .9rem; color: #f8fafc; margin-bottom: 2px; }
.brand-features p { font-size: .8rem; color: #94a3b8; line-height: 1.5; margin: 0; }

.brand-foot { font-size: .75rem; color: #64748b; margin-top: 32px; }

.login-form-pane {
  display: grid;
  place-items: center;
  padding: 32px 20px;
}

.login-card {
  width: min(100%, 420px);
  padding: 34px 32px;
  border-radius: 14px;
  background: #fff;
  border: 1px solid #e2e8f0;
  box-shadow: 0 12px 32px rgba(15, 23, 42, .06);
  display: grid;
  gap: 22px;
}

.card-header { display: grid; gap: 6px; }
.console-pill {
  justify-self: start;
  padding: 3px 10px; border-radius: 999px;
  background: #eef2ff; color: #1d4ed8;
  font-size: .74rem; font-weight: 600;
}
.card-header h2 { font-size: 1.45rem; font-weight: 700; color: #0f172a; margin: 4px 0 0; }
.card-header p { font-size: .84rem; color: #64748b; margin: 0; }

.login-form { display: grid; gap: 16px; }
.saas-field { display: grid; gap: 6px; }
.saas-field label { font-size: .82rem; font-weight: 600; color: #334155; }
.saas-input {
  width: 100%; height: 44px; padding: 0 13px;
  border-radius: 8px; border: 1px solid #cbd5e1;
  background: #fff; color: #0f172a; font-size: .92rem;
  transition: border-color .15s, box-shadow .15s;
}
.saas-input:focus {
  outline: none;
  border-color: #0f172a;
  box-shadow: 0 0 0 3px rgba(15, 23, 42, .08);
}
.password-wrap { position: relative; }
.password-wrap .saas-input { padding-right: 44px; }
.pw-toggle {
  position: absolute; inset: 0 0 0 auto; width: 42px;
  display: grid; place-items: center; border: 0; background: transparent;
  color: #64748b;
}
.pw-toggle .icon { width: 18px; height: 18px; }
.pw-toggle:hover { color: #0f172a; }

.alert-box {
  margin: 0; padding: 10px 12px; border-radius: 8px; font-size: .82rem; font-weight: 500;
}
.alert-box.is-warn { background: #fffbeb; color: #b45309; border: 1px solid #fde68a; }
.alert-box.is-err { background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; }

.saas-submit {
  background: #0f172a !important;
  color: #fff !important;
  border-color: #0f172a !important;
  border-radius: 8px;
}
.saas-submit:hover { background: #1e293b !important; }

.login-footer {
  padding-top: 14px;
  border-top: 1px solid #f1f5f9;
  text-align: center;
}
.back-user-link { font-size: .84rem; font-weight: 600; color: #475569; }
.back-user-link:hover { color: #0f172a; }

@media (max-width: 860px) {
  .console-login { grid-template-columns: minmax(0, 1fr); align-content: start; }
  .login-brand-pane { padding: 24px 20px; border-right: 0; border-bottom: 1px solid #1e293b; }
  .brand-logo { margin-bottom: 16px; }
  .brand-headline { font-size: 1.35rem; margin-bottom: 8px; }
  .brand-lead { font-size: .84rem; margin-bottom: 0; }
  .brand-features, .brand-foot { display: none; }
  .login-form-pane { padding: 20px 16px 36px; }
  .login-card { padding: 24px 20px; }
}
</style>
