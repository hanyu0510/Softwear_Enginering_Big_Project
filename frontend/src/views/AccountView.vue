<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { changePassword, loadIdentity, session } from '../api/session'
import { fetchProfile, patchProfile } from '../api/profile'
import { describeError } from '../api/http'
import EmailVerification from '../components/EmailVerification.vue'
import PrivacySettings from '../components/PrivacySettings.vue'
import { passwordError as validatePassword, validEmail } from '../api/validation'
import { notify } from '../composables/useFeedback'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AvatarEditor from '../components/AvatarEditor.vue'
import StatusPanel from '../components/StatusPanel.vue'
import { onBeforeRouteLeave } from 'vue-router'
const props = defineProps({ mode: String })
onBeforeRouteLeave(to => {
  if (!session.user || to.path === '/login') return true
  if (busy.value || avatarBusy.value) return false
  const dirty = props.mode === 'edit' ? form.nickname !== session.user.nickname || form.bio !== (session.user.bio || '')
    : props.mode === 'email' ? changingEmail.value || emailPassword.value
    : props.mode === 'password' && Object.values(password).some(Boolean)
  return !dirty || window.confirm('放弃未保存的修改？')
})
const router = useRouter()
const form = reactive({ nickname: '', email: '', bio: '' })
const emailPassword = ref('')
const verification = ref()
const changingEmail = computed(() => form.email.trim().toLowerCase() !== session.user?.email)
watch(changingEmail, (changed) => {
  if (!changed) emailPassword.value = ''
})
const bioLimit = 200
const bioLength = computed(() => Array.from(form.bio.trim()).length)
const password = reactive({ oldPassword: '', newPassword: '', confirm: '' })
const busy = ref(false)
const avatarBusy = ref(false)
const error = ref('')
const passwordError = ref('')
watch(
  () => session.user,
  (user, previous) => {
    for (const field of Object.keys(form)) {
      if (user?.id !== previous?.id || user?.[field] !== previous?.[field]) form[field] = user?.[field] ?? ''
    }
  },
  { immediate: true },
)
async function saveProfile() {
  if (busy.value || avatarBusy.value || !session.user) return
  error.value = ''
  const email = form.email.trim().toLowerCase()
  const nickname = form.nickname.trim()
  const bio = form.bio.trim()
  if (props.mode === 'edit' ? !nickname : !validEmail(email)) {
    error.value = props.mode === 'edit' ? '请填写昵称' : '请填写有效邮箱'
    return
  }
  if (props.mode === 'edit' && bioLength.value > bioLimit) {
    error.value = '请将个人简介缩短至 200 字符以内'
    return
  }
  const body = {}
  if (props.mode === 'edit' && nickname !== session.user.nickname) body.nickname = nickname
  if (props.mode === 'email' && changingEmail.value) {
    if (!emailPassword.value) {
      error.value = '请填写当前密码'
      return
    }
    const fields = verification.value?.fields()
    if (!fields) return
    Object.assign(body, { email, oldPassword: emailPassword.value, ...fields })
  }
  if (props.mode === 'edit' && bio !== (session.user.bio ?? '')) body.bio = bio
  if (!Object.keys(body).length) {
    notify('资料没有变化')
    return
  }
  busy.value = true
  const viewer = session.viewerVersion
  let saved = false
  try {
    const updated = await patchProfile(body)
    if (session.viewerVersion !== viewer) return
    session.user = updated
    saved = true
    const current = await fetchProfile()
    if (session.viewerVersion !== viewer) return
    session.user = current
    notify('资料已保存')
  } catch (problem) {
    if (session.viewerVersion === viewer && problem.kind !== 'stale') {
      error.value = saved ? '资料已保存，暂时无法重新读取。' + describeError(problem) : describeError(problem)
    }
  } finally {
    busy.value = false
  }
}
async function savePassword() {
  if (busy.value || avatarBusy.value) return
  const issue = validatePassword(password.newPassword)
  if (issue) {
    passwordError.value = issue
    return
  }
  if (!password.oldPassword || password.newPassword !== password.confirm) {
    passwordError.value = '请填写旧密码、8 至 128 字符的新密码，并确认两次一致。'
    return
  }
  busy.value = true
  passwordError.value = ''
  try {
    await changePassword({ oldPassword: password.oldPassword, newPassword: password.newPassword })
    notify('密码已修改，请重新登录')
    await router.replace('/login')
  } catch (problem) {
    if (problem.kind !== 'stale') passwordError.value = describeError(problem)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <section class="screen screen-form account-space">
    <StatusPanel
      v-if="!session.user"
      retry
      title="暂未读取账号资料"
      :message="session.detailsError"
      @retry="loadIdentity"
    />
    <template v-else>
      <section v-if="mode === 'edit' || mode === 'email'" class="account-block">
        <template v-if="mode === 'edit'">
        <AvatarEditor v-if="session.config?.avatarUpdateEnabled" v-model:busy="avatarBusy" :disabled="busy" />
        <p v-else class="notice account-avatar">
          <AppIcon name="info" />{{ session.config ? '当前环境暂未开放头像编辑' : '暂未读取头像功能状态' }}
          <button v-if="!session.config" type="button" class="text-button" @click="loadIdentity">重试</button>
        </p>
        </template>
        <form class="stack" @submit.prevent="saveProfile">
          <div v-if="mode === 'edit'" class="field">
            <label for="account-nickname">昵称</label
            ><input
              id="account-nickname"
              class="control"
              v-model="form.nickname"
              maxlength="30"
              :disabled="busy"
              required
            />
          </div>
          <div v-if="mode === 'email'" class="field">
            <label for="account-email">邮箱</label
            ><input
              id="account-email"
              class="control"
              v-model="form.email"
              type="email"
              autocomplete="email"
              maxlength="254"
              :disabled="busy"
              required
            />
          </div>
          <template v-if="changingEmail">
            <label class="field"
              >换绑验证 · 当前密码<input
                class="control"
                type="password"
                autocomplete="current-password"
                v-model="emailPassword"
                :disabled="busy"
                required
            /></label>
            <EmailVerification
              ref="verification"
              purpose="change-email"
              :email="form.email"
              :old-password="emailPassword"
              :disabled="busy"
            />
          </template>
          <div v-if="mode === 'edit'" class="field">
            <div class="bio-heading">
              <label for="account-bio">个人简介</label>
              <button type="button" class="text-button" :disabled="busy || !form.bio" @click="form.bio = ''">
                清空简介
              </button>
            </div>
            <textarea
              id="account-bio"
              v-model="form.bio"
              class="control bio-editor"
              rows="4"
              :maxlength="bioLimit * 2"
              :disabled="busy"
              :aria-invalid="bioLength > bioLimit || undefined"
              aria-describedby="bio-hint bio-count"
            />
            <div class="bio-meta meta">
              <p id="bio-hint">简介可能展示在公开个人资料中。留空保存即可清空。</p>
              <p id="bio-count" :class="{ 'bio-limit': bioLength > bioLimit }">
                {{ bioLength }} / {{ bioLimit }}
              </p>
            </div>
          </div>
          <p v-if="error" class="notice is-error" role="alert">{{ error }}</p>
          <AppButton type="submit" :busy="busy" :disabled="avatarBusy || (mode === 'edit' && bioLength > bioLimit)">{{
            busy ? '正在保存' : mode === 'email' ? '确认换绑' : '保存资料'
          }}</AppButton>
        </form>
      </section>
      <section v-if="mode === 'privacy'" class="account-block"><PrivacySettings /></section>
      <form v-if="mode === 'password'" class="stack account-block" @submit.prevent="savePassword">

        <p class="meta">新密码需 8–128 个字符，包含英文大小写字母和数字，不能含空白。</p>
        <div class="field">
          <label for="old-password">旧密码</label
          ><input
            id="old-password"
            class="control"
            v-model="password.oldPassword"
            type="password"
            autocomplete="current-password"
            required
          />
        </div>
        <div class="field">
          <label for="new-password">新密码</label
          ><input
            id="new-password"
            class="control"
            v-model="password.newPassword"
            type="password"
            minlength="8"
            autocomplete="new-password"
            required
          />
        </div>
        <div class="field">
          <label for="check-password">确认新密码</label
          ><input
            id="check-password"
            class="control"
            v-model="password.confirm"
            type="password"
            autocomplete="new-password"
            required
          />
        </div>
        <p v-if="passwordError" class="notice is-error" role="alert">{{ passwordError }}</p>
        <AppButton type="submit" variant="secondary" :disabled="busy || avatarBusy">修改密码</AppButton>
      </form>
    </template>
  </section>
</template>

<style scoped>
.bio-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}
.bio-heading .text-button {
  min-height: var(--touch);
}
.bio-editor {
  resize: vertical;
  min-height: 100px;
}
.bio-meta {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: baseline;
  gap: 4px 12px;
}
#bio-count {
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.bio-limit {
  color: var(--error);
}
</style>
