<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api, session } from '../api/session'
import { describeError } from '../api/http'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import AppButton from '../components/AppButton.vue'
import StatusPanel from '../components/StatusPanel.vue'
import TagPicker from '../components/TagPicker.vue'

const section = useRoute().params.section
const headings = { following: '关注', followers: '粉丝', preferences: '穿搭偏好' }
const paths = { following: '/me/following', followers: '/me/followers', preferences: '/me/style-preferences' }
const allowed = computed(() => !!paths[section])
const { data, error, busy, run } = useRequest((signal) => api(paths[section], { signal }))
const form = reactive({ styles: [], avoid_colors: [], notes: '' })
const saving = ref(false)
const failure = ref('')
async function load() {
  const result = await run()
  if (result && section === 'preferences') Object.assign(form, result)
}

watch(
  allowed,
  (value) => {
    if (value) load()
  },
  { immediate: true },
)

async function save() {
  saving.value = true
  failure.value = ''
  try {
    const payload = {
      ...form,
      avoid_colors: session.config?.colorPreferencesEnabled ? form.avoid_colors : [],
    }
    const result = await api(paths.preferences, { method: 'PUT', body: payload })
    Object.assign(form, result)
    notify('穿搭偏好已保存')
  } catch (problem) {
    if (problem.kind !== 'stale') failure.value = describeError(problem)
  } finally {
    saving.value = false
  }
}
</script>
<template>
  <section class="screen screen-form">
    <div class="page-lead">
      <h1 class="display">{{ headings[section] || '个人记录' }}</h1>
    </div>
    <StatusPanel v-if="!allowed" title="此列表暂未开放" />
    <StatusPanel v-else-if="busy" loading />
    <StatusPanel v-else-if="error" error retry :message="error" @retry="load" />
    <form v-else-if="section === 'preferences' && data" class="stack account-block" @submit.prevent="save">
      <TagPicker v-model="form.styles" label="常穿风格" :entries="session.dictionary?.styles" />
      <TagPicker
        v-if="session.config?.colorPreferencesEnabled"
        v-model="form.avoid_colors"
        label="想避开的颜色"
        :entries="session.dictionary?.colors"
      />
      <p v-else class="notice">颜色偏好待统一字典接入。</p>
      <div class="field">
        <label for="preferences-notes">其他偏好</label
        ><textarea id="preferences-notes" v-model="form.notes" class="control" maxlength="500" />
      </div>
      <AppButton type="submit" :busy="saving">保存偏好</AppButton>
    </form>
    <ul v-else-if="data?.list?.length" class="comment-list">
      <li v-for="row in data.list" :key="row.id">
        <strong>{{ row.nickname }}</strong>
      </li>
    </ul>
    <StatusPanel v-else title="暂无记录" />
    <p v-if="failure" class="notice is-error" role="alert">{{ failure }}</p>
  </section>
</template>
