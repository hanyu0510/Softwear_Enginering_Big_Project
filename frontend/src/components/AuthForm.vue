<script setup>
import { onMounted, onBeforeUnmount, watch, computed, nextTick, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { login, register, resetPassword, session } from '../api/session'
import EmailVerification from './EmailVerification.vue'
import { describeError } from '../api/http'
import { validEmail, passwordError } from '../api/validation'
import { notify } from '../composables/useFeedback'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'

const props = defineProps({ mode: { type: String, required: true } })
const route = useRoute()
const router = useRouter()
const modes = {
  login: { title: '欢迎回来', hint: '登录后继续整理衣橱、探索搭配。', submit: '登录' },
  register: { title: '创建账号', hint: '创建你的个人衣橱。', submit: '创建账号' },
  reset: { title: '重置密码', hint: '填写账号邮箱和新密码。', submit: '重置密码' },
}
const mode = computed(() => modes[props.mode])
const isLogin = computed(() => props.mode === 'login')
// Keep passwords and verification purposes separate. The drafts die with this dialog.
const drafts = reactive({})
function blank(email = '') {
  return { email, nickname: '', password: '', confirmation: '' }
}
drafts[props.mode] = blank(typeof route.query.email === 'string' ? route.query.email : '')
const data = computed(() => drafts[props.mode])
const errors = reactive({})
const show = reactive({ password: false, confirmation: false })
const verification = ref()
const form = ref()
const modal = ref()
let resize
function close() {
  if (busy.value) return
  const target = route.query.next
  const safe =
    typeof target === 'string' &&
    /^\/(home|posts\/[\w-]+)(\?|$)/.test(target) &&
    !router.resolve(target).meta.private &&
    router.resolve(target).query.scope !== 'following'
  router.replace(safe ? target : '/home')
}
onMounted(() => {
  const el = modal.value
  el.showModal()
  form.value.querySelector('input')?.focus({ preventScroll: true })
})
watch(() => props.mode, async (key, old) => {
  drafts[key] ??= blank(drafts[old].email)
  message.value = ''
  for (const name of Object.keys(errors)) delete errors[name]
  show.password = show.confirmation = false
  const el = modal.value
  const from = el.offsetHeight
  resize?.cancel()
  await nextTick()
  if (!el.open || key !== props.mode) return
  el.scrollTop = 0
  form.value.querySelector('input')?.focus({ preventScroll: true })
  const to = el.offsetHeight
  if (from !== to && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    resize = el.animate([{ height: from + 'px' }, { height: to + 'px' }], { duration: 220, easing: 'ease-out' })
  }
})
onBeforeUnmount(() => {
  resize?.cancel()
  modal.value?.close()
})
const busy = ref(false)
const message = ref('')
const fields = computed(() => [
  ...(props.mode === 'register'
    ? [{ id: 'nickname', label: '昵称', type: 'text', max: 30, autocomplete: 'nickname' }]
    : []),
  {
    id: 'email',
    label: '邮箱',
    type: 'email',
    max: 254,
    autocomplete: isLogin.value ? 'username' : 'email',
    placeholder: 'name@example.com',
  },
  {
    id: 'password',
    label: isLogin.value ? '密码' : '新密码',
    type: 'password',
    autocomplete: isLogin.value ? 'current-password' : 'new-password',
    placeholder: isLogin.value ? '输入密码' : '至少 8 个字符',
  },
  ...(!isLogin.value
    ? [{ id: 'confirmation', label: '确认密码', type: 'password', autocomplete: 'new-password' }]
    : []),
])

async function submit() {
  const data = drafts[props.mode]
  if (busy.value) return
  const email = data.email.trim().toLowerCase()
  const nickname = data.nickname.trim()
  message.value = ''
  errors.nickname = props.mode === 'register' && !nickname ? '请输入昵称。' : ''
  errors.email = validEmail(email) ? '' : '请输入有效的邮箱地址。'
  const length = Array.from(data.password).length
  errors.password = isLogin.value
    ? length && length <= 128
      ? ''
      : '请输入 1 至 128 字符的密码。'
    : passwordError(data.password)
  errors.confirmation = !isLogin.value && data.password !== data.confirmation ? '两次密码不一致。' : ''
  const first = fields.value.find((field) => errors[field.id])
  if (first) {
    await nextTick()
    form.value.elements.namedItem(first.id)?.focus()
    return
  }
  const verified = isLogin.value ? {} : verification.value?.fields()
  if (!verified) return
  busy.value = true
  try {
    const next =
      typeof route.query.next === 'string' &&
      /^\/(?!\/)/.test(route.query.next) &&
      !router.resolve(route.query.next).meta.admin &&
      !router.resolve(route.query.next).meta.account
        ? route.query.next
        : '/home'
    if (isLogin.value) {
      await login({ email, password: data.password })
      await router.replace(next)
    } else {
      if (props.mode === 'register') await register({ email, nickname, password: data.password, ...verified })
      else await resetPassword({ email, newPassword: data.password, ...verified })
      notify(props.mode === 'register' ? '账号已创建，请登录' : '密码已重置，请重新登录')
      drafts.login = blank(email)
      drafts[props.mode] = blank(email)
      verification.value?.clearCode()
      await router.replace({ path: '/login', query: { next } })
    }
  } catch (error) {
    if (error.kind !== 'stale') message.value = describeError(error)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <dialog
    class="auth-window"
    ref="modal"
    :aria-label="mode.title"
    @cancel.prevent="close"
    @click.self="close"
  >
    <div class="auth-panel">
      <button type="button" class="icon-button auth-close" aria-label="关闭" :disabled="busy" @click="close">
        <AppIcon name="close" />
      </button>
      <div class="auth-logo">
        <span class="logo" aria-label="衣搭 YIDA"
          ><svg viewBox="0 0 125 42">
            <path
              fill="currentColor"
              fill-rule="evenodd"
              d="M1 5h12l7 12 8-12h11L24 26v12H14V26zm40 0h10v33H41zm15 0h14C94 5 94 38 70 38H56zm10 8v17h4C81 30 81 13 70 13zM84 38 97 5h12l13 33h-11l-2-6H96l-2 6zm15-14h7l-3.5-10z"
            />
            <path fill="#ee92ce" d="M117 0q1 7 8 8-7 1-8 8-1-7-8-8 7-1 8-8" /></svg
        ></span>
      </div>
      <div class="page-lead">
        <h1 class="display">{{ mode.title }}</h1>
        <p class="body-small muted">{{ mode.hint }}</p>
      </div>
      <p v-if="route.query.expired" class="notice is-warning" role="status">会话已过期，请重新登录。</p>
      <p v-else-if="session.message" class="notice is-warning" role="status">{{ session.message }}</p>
      <form ref="form" class="auth-form stack" novalidate @submit.prevent="submit">
        <div v-for="field in fields" :key="field.id" class="field">
          <label :for="field.id">{{ field.label }}</label>
          <div :class="{ 'field-with-action': field.type === 'password' }">
            <input
              class="control"
              v-model="data[field.id]"
              :id="field.id"
              :name="field.id"
              :type="show[field.id] ? 'text' : field.type"
              :disabled="busy"
              :maxlength="field.max"
              :autocomplete="field.autocomplete"
              :placeholder="field.placeholder"
              required
              :aria-invalid="!!errors[field.id]"
              :aria-describedby="errors[field.id] ? field.id + '-error' : undefined"
              @input="errors[field.id] = ''"
            />
            <button
              v-if="field.type === 'password'"
              type="button"
              class="icon-button"
              :aria-label="show[field.id] ? '隐藏' + field.label : '显示' + field.label"
              @click="show[field.id] = !show[field.id]"
            >
              <AppIcon :name="show[field.id] ? 'eyeOff' : 'eye'" />
            </button>
          </div>
          <p v-if="errors[field.id]" :id="field.id + '-error'" class="form-error">{{ errors[field.id] }}</p>
        </div>
        <template v-if="!isLogin">
          <p class="meta">新密码需 8–128 个字符，包含英文大写、小写和数字，不能有空白。</p>
        </template>
        <KeepAlive>
          <EmailVerification
            v-if="!isLogin"
            :key="props.mode"
            ref="verification"
            :purpose="props.mode === 'register' ? 'register' : 'reset-password'"
            :email="data.email"
            :disabled="busy"
          />
        </KeepAlive>
        <p v-if="message" class="notice is-error wrap" role="alert">{{ message }}</p>
        <AppButton type="submit" class="full" :busy="busy">{{ mode.submit }}</AppButton>
      </form>
      <nav :inert="busy" class="auth-links" aria-label="账号导航">
        <template v-if="isLogin">
          <RouterLink class="text-button" to="/admin/login">管理员登录</RouterLink>
          <RouterLink
            replace
            class="text-button"
            :to="{ path: '/register', query: { next: route.query.next } }"
            >创建账号</RouterLink
          >
          <RouterLink
            replace
            class="text-button"
            :to="{ path: '/forgot-password', query: { next: route.query.next } }"
            >忘记密码</RouterLink
          >
        </template>
        <RouterLink
          replace
          v-else
          class="text-button"
          :to="{ path: '/login', query: { next: route.query.next } }"
          >返回登录</RouterLink
        >
      </nav>
    </div>
  </dialog>
</template>
