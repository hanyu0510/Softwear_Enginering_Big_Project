<script setup>
import { ref } from 'vue'
import { fetchPrivacy, privacyFields, savePrivacy } from '../api/profile'
import { describeError } from '../api/http'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import AppButton from './AppButton.vue'

const draft = ref(null)
const saving = ref(false)
const problem = ref('')
function settings(data) {
  const result = {}
  for (const key of Object.keys(privacyFields)) {
    if (typeof data?.[key] !== 'boolean') throw Error('隐私设置不完整，请重新读取')
    result[key] = data[key]
  }
  return result
}
const { busy, error, run } = useRequest(async signal => settings(await fetchPrivacy(signal)))
async function load() { draft.value = await run() }
load()
async function save() {
  if (!draft.value || saving.value) return
  saving.value = true
  problem.value = ''
  try {
    draft.value = settings(await savePrivacy(settings(draft.value)))
    notify('隐私设置已保存')
  } catch (e) { problem.value = describeError(e) }
  finally { saving.value = false }
}
</script>
<template>
  <section class="section stack border-section">
    <h2 class="section-title">隐私管理</h2>
    <p v-if="busy">正在读取设置…</p>
    <p v-else-if="error" class="notice is-error">{{ error }} <button class="text-button" @click="load">重试</button></p>
    <template v-else-if="draft">
      <label v-for="(label,key) in privacyFields" :key="key" class="spread">
        公开我的{{ label }}<input type="checkbox" role="switch" v-model="draft[key]" :disabled="saving">
      </label>
      <p v-if="problem" class="notice is-error" role="alert">{{ problem }}</p>
      <AppButton variant="secondary" :busy="saving" @click="save">保存隐私设置</AppButton>
    </template>
  </section>
</template>
<style scoped>
label { min-height:44px; cursor:pointer }
input { width:20px; height:20px; accent-color:var(--brand) }
</style>
