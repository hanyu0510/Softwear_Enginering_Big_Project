<script>
// B5 throttles by mailbox across purposes. Never retain codes or passwords here.
import { reactive } from 'vue'
const cooldowns = reactive(new Map())
function rememberCooldown(email, seconds) {
  const until = Date.now() + seconds * 1000
  cooldowns.set(email, until)
  setTimeout(() => {
    if (cooldowns.get(email) === until) cooldowns.delete(email)
  }, seconds * 1000)
}
</script>

<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { authConfig, emailCode } from '../api/session'
import { validEmail } from '../api/validation'
import { describeError } from '../api/http'
import { useRequest } from '../composables/useRequest'
import AppButton from './AppButton.vue'

const props = defineProps({ purpose: String, email: String, oldPassword: String, disabled: Boolean })
const { data, error, busy, run } = useRequest(async signal => {
  const config = await authConfig(signal)
  if (typeof config?.emailVerificationRequired !== 'boolean') throw Error('验证配置不可用')
  return config
})
const address = computed(() => props.email.trim().toLowerCase())
const required = computed(() => props.purpose !== 'register' || data.value?.emailVerificationRequired)
const code = ref('')
const sending = ref(false)
const problem = ref('')
const now = ref(Date.now())
const expires = ref(0)
const wait = computed(() => Math.max(0, Math.ceil(((cooldowns.get(address.value) || 0) - now.value) / 1000)))
const timer = setInterval(() => { now.value = Date.now() }, 1000)
onUnmounted(() => clearInterval(timer))
watch(address, () => {
  code.value = problem.value = ''
  expires.value = 0
})
run()

async function request() {
  if (sending.value || wait.value || props.disabled) return
  const body = { email: address.value, purpose: props.purpose }
  if (!validEmail(body.email)) { problem.value = '请输入有效邮箱'; return }
  if (props.purpose === 'change-email') {
    if (!props.oldPassword) { problem.value = '请先填写当前密码'; return }
    body.oldPassword = props.oldPassword
  }
  sending.value = true
  problem.value = ''
  try {
    const result = await emailCode(body)
    if (!(result?.expiresIn > 0 && result.resendAfter >= 0)) throw Error('发送状态未知，请稍后重试')
    now.value = Date.now()
    rememberCooldown(body.email, result.resendAfter)
    if (body.email !== address.value) return
    expires.value = now.value + result.expiresIn * 1000
    code.value = ''
  } catch (e) {
    if (body.email === address.value) problem.value = describeError(e)
  } finally { sending.value = false }
}
function fields() {
  if (!data.value || sending.value) { problem.value = '请等验证配置和发码请求完成'; return }
  if (!required.value) return {}
  if (!data.value.emailVerificationRequired) {
    problem.value = '邮箱验证尚未启用，暂不能完成安全操作'
    return
  }
  if (!/^[0-9]{6}$/.test(code.value)) { problem.value = '请输入 6 位数字验证码'; return }
  problem.value = ''
  return { verificationCode: code.value }
}
defineExpose({ fields, clearCode: () => { code.value = '' } })
</script>
<template>
  <p v-if="busy" role="status">读取邮箱验证配置…</p>
  <p v-else-if="error" class="notice is-error">{{ error }} <button class="text-button" type="button" @click="run()">重试</button></p>
  <p v-else-if="required && !data?.emailVerificationRequired" class="notice">当前环境未启用邮箱验证。</p>
  <div v-else-if="required"  class="field">
    <label for="verification-code">邮箱验证码</label>
    <div class="code-row">
      <input id="verification-code" class="control" v-model="code" inputmode="numeric" autocomplete="one-time-code"
        :disabled="disabled || sending" maxlength="6" placeholder="6 位数字" @input="problem = ''">
      <AppButton variant="secondary" :busy="sending" :disabled="disabled || !!wait" @click="request">
        {{ wait ? wait + ' 秒后重发' : expires ? '重新发送' : '获取验证码' }}
      </AppButton>
    </div>
    <p v-if="expires" class="meta" role="status">{{ expires > now ? '请查收邮件，验证码剩余 ' + Math.ceil((expires-now)/1000) + ' 秒有效' : '验证码已超时，请重新获取' }}</p>
  </div>
  <p v-if="problem" role="alert" class="form-error">{{ problem }}</p>
</template>
<style scoped>
.code-row { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:8px }
</style>
