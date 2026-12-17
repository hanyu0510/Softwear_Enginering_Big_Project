<script setup>
import { computed, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/session'
import { describeError } from '../api/http'
import { fetchItem, itemPath, labelFor, ownsItem } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import {
  imageSearchLocation,
  itemBack,
  itemQuery,
  returnToList,
  wardrobeIntakeLocation,
} from '../router/wardrobe'
import { itemWarmthLabel } from '../itemWarmth'
import AppButton from '../components/AppButton.vue'
import AppImage from '../components/AppImage.vue'
import AppIcon from '../components/AppIcon.vue'
import ItemColorLabel from '../components/ItemColorLabel.vue'
import ItemPhotoSheet from '../components/ItemPhotoSheet.vue'
import ItemWishlistAction from '../components/ItemWishlistAction.vue'
import RemoveDialog from '../components/RemoveDialog.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const id = route.params.id
const { data: item, busy, error, failure, run } = useRequest((signal) => fetchItem(id, signal))
const { data: owner, error: permissionError, run: checkOwner } = useRequest(ownsItemRequest)
const missing = computed(() => failure.value?.status === 404)
const backLabel = computed(
  () =>
    ({ insights: '返回衣橱体检', wishlist: '返回心愿衣橱', recommendation: '返回推荐结果' })[
      route.query.from
    ] || '返回衣橱',
)
const shareLink = ref('')
async function sharePublicItem() {
  const href = router.resolve('/wardrobe/items/' + encodeURIComponent(id)).href
  const link = new URL(href, window.location.href).href
  try {
    await navigator.clipboard.writeText(link)
    notify('已复制公开衣物链接')
  } catch {
    shareLink.value = link
  }
}
const pending = ref(false)
const removing = ref(false)
const showRemoval = ref(false)
const showPhoto = ref(false)
const actionError = ref('')
const removeError = ref('')
let active = true
onScopeDispose(() => {
  active = false
})
watch(item, (value) => {
  if (value) checkOwner(value)
})
watch(showRemoval, (value) => {
  if (!value) removeError.value = ''
})
run()

function ownsItemRequest(signal, value) {
  return ownsItem(value, signal)
}

function itemLink(path) {
  return { path, query: itemQuery(route.query) }
}

const rows = computed(() => {
  const i = item.value
  const list = (key, values) => values?.map((value) => labelFor(key, value)).join('、')
  return [
    ['分类', labelFor('categories', i.category)],
    ['主色', i.color ? [i.color] : [], 'colors'],
    ['季节', list('seasons', i.season)],
    ['场合', list('occasions', i.occasion)],
    ['风格', list('styles', i.style)],
    ['保暖度', itemWarmthLabel(i.warmth, labelFor('warmthLevels', i.warmth))],
    ['可见性', labelFor('visibilities', i.visibility)],
    ...(i.colors?.length ? [['辅助配色', i.colors, 'colors']] : []),
    ...[
      ['材质', i.material],
      ['图案', i.pattern],
    ].filter(([, value]) => value?.trim()),
  ]
})
function photoReplaced(current) {
  item.value = current
  notify('衣物照片已更新')
}
async function favorite() {
  if (!owner.value || pending.value || removing.value) return
  pending.value = true
  actionError.value = ''
  try {
    item.value = await api(itemPath(id), { method: 'PATCH', body: { is_favorite: !item.value.is_favorite } })
  } catch (problem) {
    if (problem.kind !== 'stale') actionError.value = describeError(problem)
  } finally {
    pending.value = false
  }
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
  } finally {
    removing.value = false
  }
}
</script>
<template>
  <section v-if="busy || error" class="screen screen-form">
    <StatusPanel v-if="busy" loading title="正在读取衣物" />
    <StatusPanel v-else-if="missing" title="衣物已不存在或不可查看" :message="error">
      <RouterLink :to="itemBack(route)" class="button secondary">{{ backLabel }}</RouterLink>
    </StatusPanel>
    <StatusPanel v-else error retry title="无法读取衣物" :message="error" @retry="run" />
  </section>
  <article v-else-if="item" class="screen item-detail-layout">
    <AppImage class="item-detail-photo" :path="item.image_url || item.thumb_url" :alt="item.name" eager />
    <div>
      <div class="page-lead">
        <h1 class="display">{{ item.name }}</h1>
        <p class="tag" :class="item.verify_status === 'confirmed' ? 'success' : 'warning'">
          {{ labelFor('verifyStatuses', item.verify_status) }}
        </p>
      </div>
      <dl class="attributes" aria-label="衣物属性">
        <div v-for="[label, value, format] in rows" :key="label">
          <dt>{{ label }}</dt>
          <dd v-if="format === 'colors' && value.length" class="attribute-colors">
            <ItemColorLabel
              v-for="color in value"
              :key="color"
              :name="color"
              :label="labelFor('colors', color)"
            />
          </dd>
          <dd v-else>{{ format === 'colors' ? '未设置' : value || '未设置' }}</dd>
        </div>
      </dl>
      <div v-if="owner" class="actions">
        <RouterLink
          v-if="['pending', 'failed', 'recognizing'].includes(item.verify_status)"
          class="button primary"
          :to="itemLink('/wardrobe/recognition/' + id)"
        >
          {{
            item.verify_status === 'failed'
              ? '重新识图'
              : item.verify_status === 'recognizing'
                ? '核对识图状态'
                : '确认识图建议'
          }}
        </RouterLink>
        <RouterLink v-else :to="itemLink('/wardrobe/items/' + id + '/edit')" class="button primary"
          ><AppIcon name="edit" />编辑衣物</RouterLink
        >
        <RouterLink
          v-if="item.verify_status === 'failed'"
          :to="wardrobeIntakeLocation(route, '/manual', { failedItem: id })"
          class="button secondary"
          >手动完善信息</RouterLink
        >
        <AppButton
          v-if="item.verify_status === 'confirmed'"
          variant="secondary"
          :disabled="pending || removing"
          @click="showPhoto = true"
          ><AppIcon name="image" />更换照片</AppButton
        >
        <RouterLink
          v-if="item.image_url || item.thumb_url"
          :to="imageSearchLocation(route, { referenceItem: id })"
          class="button secondary"
        >
          <AppIcon name="search" />找相似
        </RouterLink>
        <button
          class="button secondary item-favorite"
          type="button"
          :disabled="pending || removing"
          :aria-pressed="item.is_favorite"
          aria-label="收藏衣物"
          @click="favorite"
        >
          <AppIcon name="heart" />{{ item.is_favorite ? '已收藏' : '收藏' }}
        </button>
        <AppButton v-if="item.visibility === 'public' && item.verify_status === 'confirmed'"
          variant="secondary" @click="sharePublicItem">复制公开衣物链接</AppButton>
        <input v-if="shareLink" class="control" readonly :value="shareLink" aria-label="公开衣物链接" @focus="$event.target.select()" />
        <AppButton variant="danger" :disabled="pending || removing" @click="showRemoval = true"
          >删除衣物</AppButton
        >
      </div>
      <ItemWishlistAction
        v-else-if="owner === false && item.visibility === 'public' && item.verify_status === 'confirmed'"
        :item-id="id"
      />
      <p v-else-if="permissionError" class="notice is-error section wrap" role="alert">
        {{ permissionError }} <button class="text-button" @click="checkOwner(item)">重试权限检查</button>
      </p>
      <p v-if="actionError" class="notice is-error section" role="alert">{{ actionError }}</p>
    </div>
    <ItemPhotoSheet
      v-if="owner && item.verify_status === 'confirmed'"
      v-model="showPhoto"
      :item="item"
      @replaced="photoReplaced"
    />
    <RemoveDialog
      v-model="showRemoval"
      title="删除衣物"
      :busy="removing"
      :error="removeError"
      @confirm="remove"
    >
      删除「{{ item.name }}」后，它将从衣橱和新的推荐候选中移除。历史穿搭仍可保留快照。
    </RemoveDialog>
  </article>
</template>

<style scoped>
.attribute-colors {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 14px;
}
.item-favorite[aria-pressed='true'] {
  background: var(--oat);
  color: var(--brand-pressed);
  border-color: var(--brand-pressed);
  font-weight: 650;
}
.item-favorite[aria-pressed='true'] .icon {
  fill: currentColor;
}
</style>
