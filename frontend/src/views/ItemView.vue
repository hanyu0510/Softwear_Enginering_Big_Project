<script setup>
import { computed, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/session'
import { describeError } from '../api/http'
import { itemPath, labelFor, ownsItem } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import { itemBack, itemQuery, returnToList } from '../router/wardrobe'
import AppButton from '../components/AppButton.vue'
import AppImage from '../components/AppImage.vue'
import AppIcon from '../components/AppIcon.vue'
import RemoveDialog from '../components/RemoveDialog.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const id = route.params.id
const { data: item, busy, error, failure, run } = useRequest(signal => api(itemPath(id), { signal }))
const { data: owner, error: permissionError, run: checkOwner } = useRequest(ownsItemRequest)
const missing = computed(() => failure.value?.status === 404)
const pending = ref(false)
const removing = ref(false)
const showRemoval = ref(false)
const actionError = ref('')
const removeError = ref('')
let active = true
onScopeDispose(() => { active = false })
watch(item, value => { if (value) checkOwner(value) })
watch(showRemoval, value => { if (!value) removeError.value = '' })
run()

function ownsItemRequest(signal, value) { return ownsItem(value, signal) }

function itemLink(path) { return { path, query: itemQuery(route.query) } }

const rows = computed(() => {
  const i = item.value
  const list = (key,values) => values.map(value => labelFor(key,value)).join('、') || '未设置'
  return [['分类',labelFor('categories',i.category)],['颜色',i.color],['季节',list('seasons',i.season)],['场合',list('occasions',i.occasion)],['风格',list('styles',i.style)],['保暖度',labelFor('warmthLevels',i.warmth)],['可见性',labelFor('visibilities',i.visibility)]]
})
async function favorite() {
  if (!owner.value || pending.value || removing.value) return
  pending.value = true
  actionError.value = ''
  try { item.value = await api(itemPath(id), { method:'PATCH', body:{is_favorite:!item.value.is_favorite} }) }
  catch (problem) { if (problem.kind !== 'stale') actionError.value = describeError(problem) }
  finally { pending.value = false }
}

async function remove() {
  if (!owner.value || !showRemoval.value || removing.value || pending.value) return
  removing.value = true
  removeError.value = ''
  try {
    await api(itemPath(id), { method: 'DELETE' })
    if (active) {
      showRemoval.value = false
      notify('衣物已删除')
      await returnToList(router, itemBack(route))
    }
  } catch (problem) {
    if (active && problem.kind !== 'stale') removeError.value = describeError(problem)
  } finally { removing.value = false }
}
</script>
<template>
  <section v-if="busy || error" class="screen screen-form">
    <StatusPanel v-if="busy" loading title="正在读取衣物" />
    <StatusPanel v-else-if="missing" title="衣物已不存在或不可查看" :message="error">
      <RouterLink :to="itemBack(route)" class="button secondary">{{ route.query.from === 'insights' ? '返回衣橱体检' : '返回衣橱' }}</RouterLink>
    </StatusPanel>
    <StatusPanel v-else error retry title="无法读取衣物" :message="error" @retry="run" />
  </section>
  <article v-else-if="item" class="screen item-detail-layout">
    <AppImage class="item-detail-photo" :path="item.image_url" :alt="item.name" eager />
    <div><div class="page-lead"><h1 class="display">{{ item.name }}</h1><p class="tag" :class="item.verify_status === 'confirmed' ? 'success' : 'warning'">{{ labelFor('verifyStatuses',item.verify_status) }}</p></div>
      <dl class="attributes"><div v-for="[label,value] in rows" :key="label"><dt>{{ label }}</dt><dd>{{ value || '未设置' }}</dd></div></dl>
      <div v-if="owner" class="actions">
        <RouterLink v-if="item.verify_status === 'pending'" class="button primary" :to="itemLink('/wardrobe/recognition/' + id)">确认识图建议</RouterLink>
        <RouterLink v-else :to="itemLink('/wardrobe/items/' + id + '/edit')" class="button primary"><AppIcon name="edit" />编辑衣物</RouterLink>
        <button class="icon-button" type="button" :disabled="pending || removing" :aria-pressed="item.is_favorite" :aria-label="item.is_favorite ? '取消收藏衣物' : '收藏衣物'" @click="favorite"><AppIcon name="heart" /></button>
        <AppButton variant="danger" :disabled="pending || removing" @click="showRemoval = true">删除衣物</AppButton>
      </div>
      <p v-else-if="permissionError" class="notice is-error section wrap" role="alert">
        {{ permissionError }} <button class="text-button" @click="checkOwner(item)">重试权限检查</button>
      </p>
      <p v-if="actionError" class="notice is-error section" role="alert">{{ actionError }}</p>
    </div>
    <RemoveDialog v-model="showRemoval" title="删除衣物" :busy="removing" :error="removeError" @confirm="remove">
      删除「{{ item.name }}」后，它将从衣橱和新的推荐候选中移除。历史穿搭仍可保留快照。
    </RemoveDialog>
  </article>
</template>
