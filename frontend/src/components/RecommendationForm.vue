<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { fetchRecentRecommendations, generateRecommendation, parseScene } from '../api/recommendation'
import { recommendationDraft as draft } from '../composables/useRecommendationDraft'
import { useRequest } from '../composables/useRequest'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppSheet from './AppSheet.vue'
import RecommendationParsed from './RecommendationParsed.vue'
import StatusPanel from './StatusPanel.vue'

const router = useRouter()
const sceneChoices = ['日常通勤', '公园野餐拍照', '周末咖啡馆']
const styleChoices = ['美拉德', '极简', '复古']
const validation = ref('')
const sceneInput = ref()
const confirmRetry = ref(false)
const showRecent = ref(false)
const body = computed(() => ({ sceneText: draft.sceneText.trim(), styleText: draft.styleText.trim() }))
const preview = useRequest((signal, input) => parseScene(input, signal))
const generate = useRequest((signal, input) => generateRecommendation({ ...input, wardrobeScope: 'owned' }, signal))
const history = useRequest(fetchRecentRecommendations)
const recent = computed(() => history.data.value?.list || [])
const dateFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })

watch(body, () => { preview.cancel(); validation.value = '' })
watch(showRecent, open => { if (!open) history.cancel() })

function validInput() {
  if (body.value.sceneText || body.value.styleText) return true
  validation.value = '请填写场景或风格，至少一项。'
  sceneInput.value?.focus()
  return false
}

function inspectScene() {
  if (!generate.busy.value && validInput()) preview.run(body.value)
}

function submit() {
  if (generate.busy.value || !validInput()) return
  if (draft.uncertain) confirmRetry.value = true
  else create()
}

async function create() {
  if (generate.busy.value) return
  confirmRetry.value = false
  preview.cancel()
  const result = await generate.run(body.value)
  if (generate.failure.value?.kind === 'uncertain') draft.uncertain = true
  if (result) {
    draft.uncertain = false
    await router.push('/outfit/results/' + encodeURIComponent(result.id))
  }
}

function checkRecent() {
  showRecent.value = true
  history.run()
}

function formatted(value) {
  const date = new Date(value)
  return Number.isFinite(date.getTime()) ? dateFormat.format(date) : ''
}
</script>

<template>
  <form class="recommend-form" novalidate @submit.prevent="submit">
    <div class="stack">
      <div class="field">
        <label for="scene">今天有什么安排？</label>
        <textarea id="scene" ref="sceneInput" v-model="draft.sceneText" class="control" placeholder="例如：公园野餐拍照" maxlength="300"
          :disabled="generate.busy.value" :aria-invalid="!!validation" :aria-describedby="validation ? 'recommend-input-error' : undefined" />
        <div class="choice-wrap">
          <button v-for="word in sceneChoices" :key="word" type="button" class="choice" :aria-pressed="draft.sceneText === word"
            :disabled="generate.busy.value" @click="draft.sceneText = draft.sceneText === word ? '' : word"><span>{{ word }}</span></button>
        </div>
      </div>
      <div class="field">
        <label for="outfit-style">想穿什么风格？</label>
        <input id="outfit-style" v-model="draft.styleText" class="control" placeholder="例如：美拉德" maxlength="300" :disabled="generate.busy.value">
        <div class="choice-wrap">
          <button v-for="word in styleChoices" :key="word" type="button" class="choice" :aria-pressed="draft.styleText === word"
            :disabled="generate.busy.value" @click="draft.styleText = draft.styleText === word ? '' : word"><span>{{ word }}</span></button>
        </div>
      </div>
      <div class="actions">
        <AppButton variant="secondary" :disabled="generate.busy.value" @click="inspectScene">查看场景解析</AppButton>
      </div>
      <p v-if="preview.busy.value" class="meta" role="status">正在解析场景</p>
      <p v-else-if="preview.error.value" class="notice is-error wrap" role="alert">{{ preview.error.value }}</p>
      <RecommendationParsed v-else-if="preview.data.value" :parsed="preview.data.value" />
      <p v-if="validation" id="recommend-input-error" class="notice is-error wrap" role="alert">{{ validation }}</p>
      <p v-if="generate.error.value && generate.failure.value?.kind !== 'uncertain'" class="notice is-error wrap" role="alert">{{ generate.error.value }}</p>
      <div v-if="draft.uncertain" class="notice stack" role="status">
        <p>暂时无法确认是否已生成搭配。输入已保留，可先核对最近结果，避免重复生成。</p>
        <AppButton variant="secondary" @click="checkRecent">核对最近结果</AppButton>
      </div>
      <AppButton type="submit" class="full" :busy="generate.busy.value">
        <AppIcon name="sparkle" />{{ generate.busy.value ? '正在生成搭配' : draft.uncertain ? '重新生成' : '生成搭配' }}
      </AppButton>
    </div>
    <AppSheet v-model="showRecent" title="最近的推荐结果">
      <StatusPanel v-if="history.busy.value" loading title="正在读取最近结果" />
      <StatusPanel v-else-if="history.error.value" error retry title="最近结果加载失败" :message="history.error.value" @retry="history.run" />
      <ul v-else-if="recent.length" class="recommend-history">
        <li v-for="item in recent" :key="item.id">
          <RouterLink :to="'/outfit/results/' + encodeURIComponent(item.id)" class="text-button">
            {{ item.sceneText || item.styleText || '搭配建议' }} · {{ formatted(item.createdAt) }}
          </RouterLink>
        </li>
      </ul>
      <p v-else class="body-small muted">暂无最近结果。</p>
    </AppSheet>
    <AppSheet v-model="confirmRetry" title="确认重新生成？">
      <p class="body-small">上一条请求可能已经生成。继续提交可能新增一条推荐记录。</p>
      <div class="actions">
        <AppButton variant="secondary" autofocus @click="confirmRetry = false">返回调整</AppButton>
        <AppButton @click="create">确认重新生成</AppButton>
      </div>
    </AppSheet>
  </form>
</template>
