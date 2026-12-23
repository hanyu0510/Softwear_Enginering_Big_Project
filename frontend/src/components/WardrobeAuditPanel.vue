<script setup>
import { computed, nextTick, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { describeError } from '../api/http'
import {
  cleanupWardrobeUploads, fetchItem, fetchWardrobeAudit, fetchWardrobeItems, ignoreWardrobeDuplicate,
  mergeWardrobeDuplicate,
} from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { insightItemLocation, insightsLocation, recognitionItemLocation, wardrobeIntakeLocation } from '../router/wardrobe'
import { canCleanupUpload, canMergeDuplicate } from '../wardrobeAuditAvailability'
import AppButton from './AppButton.vue'
import AppImage from './AppImage.vue'
import StatusPanel from './StatusPanel.vue'
import WardrobeAuditGarments from './WardrobeAuditGarments.vue'
import WardrobeMergeSheet from './WardrobeMergeSheet.vue'
import WardrobeOrphanUploads from './WardrobeOrphanUploads.vue'

const sections = [
  { key: 'duplicates', field: 'duplicatePairs', title: '疑似重复衣物', unit: '组', empty: '本次未发现疑似重复的衣物。' },
  { key: 'attributes', field: 'incompleteItems', title: '属性待完善', unit: '件', empty: '本次未发现缺少检查项的衣物。' },
  { key: 'recognition', field: 'abnormalItems', title: '识图异常', unit: '件', empty: '本次未发现识图异常。' },
  { key: 'images', field: 'brokenImages', title: '图片异常', unit: '件', empty: '本次未发现缺失的原图或缩略图。' },
  { key: 'uploads', field: 'orphanUploads', title: '未使用的上传图片', unit: '张', empty: '本次未发现未关联的上传图片。' },
]
const fieldLabels = { category: '分类', color: '主色', season: '季节', occasion: '场合', warmth: '保暖度' }
const matchLabels = { exact: '原图相同', similar: '图片外观相似' }
const route = useRoute()
const router = useRouter()
const { data, busy, error, run } = useRequest(fetchWardrobeAudit)
const section = computed(() => sections.find(entry => entry.key === route.query.audit) || sections[0])
const recognitionContext = computed(() => ({ query: { ...route.query, from: 'insights' } }))
const rows = computed(() => data.value?.[section.value.field] ?? [])
const hasIssues = computed(() => sections.some(entry => data.value.summary[entry.field]))
const page = computed(() => data.value?.page || 1)
const pages = computed(() => Math.ceil(data.value.summary[section.value.field] / (data.value.pageSize || 50)))
const checkedAt = computed(() => new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'medium', timeStyle: 'short',
}).format(new Date(data.value.generatedAt)))
const detailHeading = ref()
const pending = ref('')
const feedback = ref('')
const feedbackError = ref(false)
const ignoreError = ref('')
const attemptedPair = shallowRef(null)
const mergePair = shallowRef(null)
const mergeOpen = ref(false)
const cleanupOpen = ref(false)
const dialogError = ref('')
const unavailable = computed(() => busy.value || !!error.value || !!pending.value)
const mergeAvailable = computed(() => !busy.value && !error.value && !!mergePair.value && canMergeDuplicate(mergePair.value))
let active = true
onScopeDispose(() => { active = false })
watch(mergeOpen, value => { if (!value) dialogError.value = '' })
watch(cleanupOpen, value => { if (!value) dialogError.value = '' })
run()

const pairKey = pair => pair.left.id + ':' + pair.right.id
const needsReadback = problem => problem.kind === 'network' || problem.kind === 'protocol' ||
  problem.status === 408 || problem.status >= 500

async function selectSection(key) {
  await router.replace(insightsLocation(route.query, key))
  if (page.value > 1) await run(1, true)
  await nextTick()
  detailHeading.value?.focus()
}

function rowNote(entry) {
  if (section.value.key === 'attributes') return '待补充：' + entry.missingFields.map(field => fieldLabels[field] || field).join('、')
  if (section.value.key === 'recognition') return entry.reason
  return [entry.missingOriginal && '原图缺失', entry.missingThumbnail && '缩略图缺失'].filter(Boolean).join('、')
}

function rowImage(entry) {
  return (!entry.missingThumbnail && entry.item.thumb_url) || (!entry.missingOriginal && entry.item.image_url) || undefined
}

function showFeedback(text, problem = false) {
  feedback.value = text
  feedbackError.value = problem
}

async function recheck() {
  showFeedback('')
  ignoreError.value = ''
  await run(1, true)
}

async function ignore(pair) {
  if (unavailable.value) return
  pending.value = 'ignore'
  attemptedPair.value = pairKey(pair)
  ignoreError.value = ''
  showFeedback('')
  try {
    await ignoreWardrobeDuplicate(pair.left.id, pair.right.id)
    if (!active) return
    const result = await run()
    showFeedback(result ? '已忽略这组重复提示，两件衣物均保留。' : '已忽略这组提示，请重新检查以更新列表。', !result)
  } catch (problem) {
    if (active && problem.kind !== 'stale') ignoreError.value = describeError(problem)
  } finally {
    pending.value = ''
  }
}

function previewMerge(pair) {
  dialogError.value = ''
  mergePair.value = pair
  mergeOpen.value = true
}

function readMergeOutcome(keepId, removeId) {
  const readback = [run(), fetchWardrobeItems({ page: 1, pageSize: 24 }), fetchItem(keepId)]
  if (removeId) readback.push(fetchItem(removeId))
  return Promise.allSettled(readback)
}

async function merge(keepId, removeId) {
  if (unavailable.value || !mergeAvailable.value || !mergeOpen.value) return
  const { left, right } = mergePair.value
  if (!data.value.duplicatePairs.some(pair => pairKey(pair) === pairKey(mergePair.value))) return
  if (keepId === removeId || ![keepId, removeId].every(id => id === left.id || id === right.id)) return
  pending.value = 'merge'
  dialogError.value = ''
  showFeedback('')
  try {
    const kept = await mergeWardrobeDuplicate(keepId, removeId)
    if (!active) return
    mergeOpen.value = false
    const [audit, list, item] = await readMergeOutcome(keepId)
    const read = audit.value && list.status === 'fulfilled' && item.status === 'fulfilled'
    const name = item.value?.name || kept.name
    showFeedback(read ? `合并完成，已保留「${name}」。` : `已合并并保留「${name}」，部分读取未完成，请重新检查。`, !read)
  } catch (problem) {
    if (!active || problem.kind === 'stale') return
    if (!needsReadback(problem)) { dialogError.value = describeError(problem); return }
    mergeOpen.value = false
    const [audit, , kept, removed] = await readMergeOutcome(keepId, removeId)
    const confirmed = audit.value && kept.status === 'fulfilled' && removed.reason?.status === 404
    showFeedback(confirmed ? `已回读，保留「${kept.value.name}」，另一件已不可查看。`
      : `未能确认合并结果，已尝试重新读取。请核对衣橱后再决定是否操作。${describeError(problem)}`, !confirmed)
  } finally {
    pending.value = ''
  }
}

async function cleanup(fileIds) {
  if (unavailable.value || !cleanupOpen.value || !fileIds.length || fileIds.length > 100) return
  const allowedIds = new Set(data.value.orphanUploads.filter(canCleanupUpload).map(file => file.fileId))
  if (new Set(fileIds).size !== fileIds.length || fileIds.some(id => !allowedIds.has(id))) return
  pending.value = 'cleanup'
  dialogError.value = ''
  showFeedback('')
  try {
    const result = await cleanupWardrobeUploads(fileIds)
    if (!active) return
    cleanupOpen.value = false
    const audit = await run()
    const removed = result.removedFileIds.length
    showFeedback(audit ? `服务端已清理 ${removed} 张上传图片，检查结果已更新。`
      : `服务端已清理 ${removed} 张上传图片，请重新检查以更新列表。`, !audit)
  } catch (problem) {
    if (!active || problem.kind === 'stale') return
    if (!needsReadback(problem)) { dialogError.value = describeError(problem); return }
    cleanupOpen.value = false
    await run()
    showFeedback(`未能确认清理结果，已尝试重新读取。请核对当前列表后再决定是否操作。${describeError(problem)}`, true)
  } finally {
    pending.value = ''
  }
}
</script>

<template>
  <div class="audit-panel stack" :aria-busy="busy || !!pending || undefined">
    <div class="audit-toolbar">
      <div>
        <h2 class="section-title">整理检查</h2>
        <p v-if="data" class="meta">
          检查范围 {{ data.summary.totalItems }} 件衣物 · 最近检查
          <time :datetime="data.generatedAt">{{ checkedAt }}</time>
        </p>
      </div>
      <AppButton variant="secondary" :busy="busy" :disabled="!!pending" @click="recheck">重新检查</AppButton>
    </div>
    <p v-if="feedback" class="notice wrap" :class="{ 'is-error': feedbackError }"
      :role="feedbackError ? 'alert' : 'status'">{{ feedback }}</p>
    <StatusPanel v-if="busy && !data" loading title="正在检查衣橱" />
    <StatusPanel v-else-if="error" error retry title="无法读取整理检查" :message="error" @retry="recheck" />
    <template v-else-if="data">
      <div class="audit-counts" aria-label="检查结果分类">
        <button v-for="entry in sections" :key="entry.key" type="button" class="audit-count"
          :aria-pressed="section.key === entry.key" aria-controls="wardrobe-audit-details" :disabled="unavailable"
          @click="selectSection(entry.key)">
          <span class="body-small wrap">{{ entry.title }}</span>
          <span class="audit-number">{{ data.summary[entry.field] }} <small>{{ entry.unit }}</small></span>
        </button>
      </div>
      <StatusPanel v-if="!hasIssues" title="目前没有待整理项目" message="本次检查的各类问题均未发现记录。" />
      <section v-else id="wardrobe-audit-details" class="audit-details stack" aria-labelledby="wardrobe-audit-heading">
        <h3 id="wardrobe-audit-heading" ref="detailHeading" tabindex="-1" class="section-title">{{ section.title }}</h3>
        <div v-if="pages > 1" class="spread" aria-label="检查结果翻页">
          <AppButton variant="secondary" :disabled="unavailable || page <= 1" @click="run(page - 1, true)">上一页</AppButton>
          <span>第 {{ page }} / {{ pages }} 页</span>
          <AppButton variant="secondary" :disabled="unavailable || page >= pages" @click="run(page + 1, true)">下一页</AppButton>
        </div>
        <p v-if="!rows.length" class="audit-empty body-small muted">{{ section.empty }}</p>
        <template v-else-if="section.key === 'duplicates'">
          <p class="body-small muted">选择「不是重复」后只忽略这一组提示，两件衣物及其属性都会保留。</p>
          <article v-for="pair in rows" :key="pairKey(pair)" class="audit-pair stack" aria-label="疑似重复衣物对比">
            <p v-if="matchLabels[pair.matchType]" class="audit-reason tag">{{ matchLabels[pair.matchType] }}</p>
            <WardrobeAuditGarments :pair="pair">
              <template #default="{ item }">
                <RouterLink :to="insightItemLocation(route.query, item.id)" class="audit-link" :aria-label="'查看衣物详情 ' + item.name">查看衣物详情</RouterLink>
              </template>
            </WardrobeAuditGarments>
            <p v-if="ignoreError && attemptedPair === pairKey(pair)" class="notice is-error wrap" role="alert">{{ ignoreError }}</p>
            <div class="actions">
              <AppButton variant="secondary" :disabled="unavailable" :busy="pending === 'ignore' && attemptedPair === pairKey(pair)"
                @click="ignore(pair)">不是重复</AppButton>
              <AppButton variant="secondary" :disabled="unavailable" @click="previewMerge(pair)">
                {{ canMergeDuplicate(pair) ? '查看并合并' : '查看合并方案' }}
              </AppButton>
            </div>
          </article>
        </template>
        <WardrobeOrphanUploads v-else-if="section.key === 'uploads'" v-model="cleanupOpen" :files="rows"
          :busy="pending === 'cleanup'" :unavailable="unavailable" :error="dialogError" @confirm="cleanup" />
        <template v-else>
          <p v-if="section.key === 'recognition'" class="body-small muted">识图失败时可重新识图或手动补充，识别超时可重新读取衣物状态。</p>
          <p v-if="section.key === 'images'" class="body-small muted">已确认的衣物可在详情页更换照片。</p>
          <ul class="audit-items">
            <li v-for="entry in rows" :key="entry.item.id">
              <AppImage :path="rowImage(entry)" />
              <div>
                <p class="body-small wrap">{{ entry.item.name }}</p>
                <p class="meta wrap">{{ rowNote(entry) }}</p>
              </div>
              <div v-if="section.key === 'recognition'" class="audit-recognition-links">
                <RouterLink :to="insightItemLocation(route.query, entry.item.id)" class="audit-link">查看衣物</RouterLink>
                <RouterLink :to="recognitionItemLocation(recognitionContext, entry.item.id)" class="audit-link">
                  {{ entry.item.verify_status === 'failed' ? '重新识图' : '核对识图状态' }}
                </RouterLink>
                <RouterLink v-if="entry.item.verify_status === 'failed'"
                  :to="wardrobeIntakeLocation(recognitionContext, '/manual', { failedItem: entry.item.id })"
                  class="audit-link">手动完善</RouterLink>
              </div>
              <RouterLink v-else-if="section.key === 'attributes' && entry.item.verify_status !== 'pending'"
                :to="insightItemLocation(route.query, entry.item.id, true)" class="audit-link"
                :aria-label="'补充属性 ' + entry.item.name">补充属性</RouterLink>
              <RouterLink v-else :to="insightItemLocation(route.query, entry.item.id)" class="audit-link"
                :aria-label="'查看衣物详情 ' + entry.item.name">查看衣物详情</RouterLink>
            </li>
          </ul>
        </template>
      </section>
      <WardrobeMergeSheet v-model="mergeOpen" :pair="mergePair" :available="mergeAvailable"
        :busy="pending === 'merge'" :error="dialogError" @confirm="merge" />
    </template>
  </div>
</template>

<style scoped>
.audit-toolbar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px 16px; }
.audit-toolbar .meta { margin-top: 4px; }
.audit-counts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.audit-count { display: grid; gap: 4px; min-height: 70px; padding: 10px 12px; text-align: left; border: 1px solid var(--line); border-radius: var(--radius); background: var(--white); color: var(--ink); }
.audit-count[aria-pressed="true"] { border-color: var(--brand); background: var(--oat); color: var(--brand-pressed); }
.audit-number { font: 1.45rem/1.2 var(--serif); }
.audit-number small { font: .775rem var(--sans); }
.audit-details { min-width: 0; padding-top: 4px; }
.audit-details h3 { scroll-margin-top: calc(var(--top) + 14px); }
.audit-pair, .audit-empty { border: 1px solid var(--line); border-radius: var(--radius-panel); background: var(--white); }
.audit-empty { padding: clamp(10px, 2vw, 18px); }
.audit-pair { padding: clamp(8px, 1.6vw, 14px); gap: 7px; }
.audit-reason { justify-self: start; }
.audit-items { display: grid; gap: 8px; list-style: none; padding: 0; margin: 0; }
.audit-items li { display: grid; grid-template-columns: 56px minmax(0, 1fr) auto; align-items: center; gap: 10px; padding: 8px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--white); }
.audit-items .image-frame { height: 56px; }
.audit-link { display: inline-flex; align-items: center; min-height: var(--touch); width: fit-content; font-size: .8125rem; color: var(--brand-pressed); text-decoration: underline; text-underline-offset: .2em; }
.audit-recognition-links { display: flex; flex-wrap: wrap; gap: 0 10px; }
@media (max-width: 650px) {
  .audit-items li:has(.audit-recognition-links) { grid-template-columns: 56px minmax(0, 1fr); }
  .audit-recognition-links { grid-column: 2; }
}
@media (min-width: 700px) {
  .audit-counts { grid-template-columns: repeat(5, minmax(0, 1fr)); }
}
</style>
