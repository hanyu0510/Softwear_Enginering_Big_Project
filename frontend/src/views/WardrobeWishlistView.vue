<script setup>
import { computed, onScopeDispose, ref, shallowRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError, describeError } from '../api/http'
import { session } from '../api/session'
import { copyWishlistItem, fetchItem, fetchWardrobeItems, fetchWishlist, removeWishlistItem } from '../api/wardrobe'
import { useRequest } from '../composables/useRequest'
import { wardrobeBack, wishlistItemLocation } from '../router/wardrobe'
import AppButton from '../components/AppButton.vue'
import StatusPanel from '../components/StatusPanel.vue'
import WardrobeSectionNav from '../components/WardrobeSectionNav.vue'
import WishlistActionSheet from '../components/WishlistActionSheet.vue'
import WishlistItemCard from '../components/WishlistItemCard.vue'

const route = useRoute()
const router = useRouter()
const shared = ref('')
const linkError = ref('')
function openSharedItem() {
  try {
    const url = new URL(shared.value.trim())
    const match = /^#\/wardrobe\/items\/([\w-]+)(?:\?.*)?$/.exec(url.hash)
    if (url.origin === location.origin && match) {
      linkError.value = ''
      return router.push(wishlistItemLocation(route.query, match[1]))
    }
  } catch { /* No navigation for malformed links. */ }
  linkError.value = '请粘贴本站的衣物详情链接。'
}
const viewer = session.user?.id
const storageKey = viewer && 'yida.wishlist.copy-pending.' + viewer
const pendingCopies = ref(readPendingCopies())
const { data, busy, error, run } = useRequest(fetchWishlist)
const unavailable = computed(() => data.value?.list.filter(wish => !wish.available).length || 0)
const sheetOpen = ref(false)
const mode = ref('')
const selection = shallowRef(null)
const working = ref(false)
const actionError = ref('')
const feedback = ref('')
const createdItem = shallowRef(null)
const selectedWish = computed(() => {
  if (!selection.value) return null
  return data.value?.list.find(wish => wish.id === selection.value.id) || { ...selection.value, available: false }
})
let active = true
onScopeDispose(() => { active = false })
run()

function readPendingCopies() {
  try {
    const ids = storageKey && JSON.parse(sessionStorage.getItem(storageKey))
    return new Set(Array.isArray(ids) ? ids.filter(id => typeof id === 'string') : [])
  } catch { return new Set() }
}

function setPending(id, unresolved) {
  if (unresolved) pendingCopies.value.add(id)
  else pendingCopies.value.delete(id)
  if (!storageKey) return
  try {
    if (pendingCopies.value.size) sessionStorage.setItem(storageKey, JSON.stringify([...pendingCopies.value]))
    else sessionStorage.removeItem(storageKey)
  } catch { /* The current view still guards the pending operation. */ }
}

function openAction(action, wish) {
  if (working.value || busy.value || error.value) return
  mode.value = action
  selection.value = wish
  actionError.value = ''
  sheetOpen.value = true
}

async function copy(wish) {
  if (!wish.available || pendingCopies.value.has(wish.id)) return
  setPending(wish.id, true)
  try {
    const item = await copyWishlistItem(wish.id)
    if (!item?.id) throw new ApiError('protocol', '复制响应缺少新衣物编号')
    setPending(wish.id, false)
    if (!active) return
    sheetOpen.value = false
    const [, inventory, detail] = await Promise.allSettled([
      run(), fetchWardrobeItems({ page: 1, pageSize: 8 }), fetchItem(item.id),
    ])
    if (!active) return
    createdItem.value = detail.value || item
    feedback.value = inventory.status === 'fulfilled' && detail.status === 'fulfilled'
      ? '已复制到我的衣橱。' : '已收到复制确认，部分衣橱数据读取未完成。请打开新衣物核对。'
  } catch (problem) {
    const unknown = ['network', 'protocol', 'stale'].includes(problem.kind) || problem.status === 408 || problem.status >= 500
    if (!unknown) setPending(wish.id, false)
    if (!active || problem.kind === 'stale') return
    if (unknown) {
      sheetOpen.value = false
      await Promise.allSettled([run(), fetchWardrobeItems({ page: 1, pageSize: 8 })])
      if (active) feedback.value = '复制结果暂未确认。请先在我的衣物中核对，再决定是否复制。'
    } else {
      actionError.value = describeError(problem)
      if (problem.status === 404 || problem.status === 409) await run()
    }
  }
}

async function remove(wish) {
  try {
    await removeWishlistItem(wish.id)
    setPending(wish.id, false)
    if (!active) return
    sheetOpen.value = false
    const result = await run()
    if (active) feedback.value = result ? '已移出心愿。' : '已移出心愿，请重试读取以更新列表。'
  } catch (problem) {
    if (active && problem.kind !== 'stale') actionError.value = describeError(problem)
  }
}

async function confirm() {
  const wish = selectedWish.value
  if (!sheetOpen.value || !wish || working.value || busy.value || error.value) return
  if (mode.value === 'review') {
    setPending(wish.id, false)
    sheetOpen.value = false
    return
  }
  working.value = true
  actionError.value = ''
  feedback.value = ''
  createdItem.value = null
  try { await (mode.value === 'copy' ? copy(wish) : remove(wish)) }
  finally { working.value = false }
}
</script>

<template>
  <section class="screen wardrobe-screen">
    <header class="wardrobe-banner compact-banner">
      <div>
        <h1 class="display">心愿衣橱</h1>
        <p class="body-small muted">留住喜欢的公开衣物，需要时复制到自己的衣橱。</p>
      </div>
    </header>
    <WardrobeSectionNav />
    <details class="wish-add">
      <summary class="text-button">从公开衣物链接添加</summary>
      <p class="meta">请好友在已公开的衣物详情中复制链接。打开后可确认是否加入心愿。</p>
      <form class="actions" @submit.prevent="openSharedItem">
        <input class="control" v-model="shared" aria-label="公开衣物链接" placeholder="粘贴衣物详情链接" @input="linkError = ''" />
        <AppButton type="submit" :disabled="!shared.trim()">查看衣物</AppButton>
      </form>
      <p v-if="linkError" role="alert" class="notice is-error">{{ linkError }}</p>
    </details>

    <div v-if="feedback" class="wish-result notice" role="status">
      <p>{{ feedback }}</p>
      <RouterLink v-if="createdItem" :to="wishlistItemLocation(route.query, createdItem.id)" class="button secondary">查看新衣物</RouterLink>
      <RouterLink v-else-if="pendingCopies.size" to="/wardrobe" class="button secondary">去我的衣物核对</RouterLink>
    </div>
    <StatusPanel v-if="busy && !data" loading title="正在读取心愿衣橱" />
    <StatusPanel v-else-if="error" error retry title="无法读取心愿衣橱" :message="error" @retry="run" />
    <template v-else-if="data">
      <div class="wish-toolbar spread">
        <p class="body-small muted">共 {{ data.total }} 件<span v-if="unavailable">，{{ unavailable }} 件暂不可用</span></p>
        <AppButton variant="secondary" :busy="busy" :disabled="working" @click="run">刷新</AppButton>
      </div>
      <p v-if="pendingCopies.size && !feedback" class="wish-result notice body-small">
        有待核对的复制记录。<RouterLink to="/wardrobe" class="text-button">去我的衣物核对</RouterLink>
      </p>
      <div v-if="data.list.length" class="wardrobe-grid" aria-label="心愿衣物">
        <WishlistItemCard v-for="wish in data.list" :key="wish.id" :wish="wish" :busy="busy || working"
          :needs-review="pendingCopies.has(wish.id)" @copy="openAction('copy', wish)"
          @remove="openAction('remove', wish)" @reviewed="openAction('review', wish)" />
      </div>
      <StatusPanel v-else title="心愿衣橱还是空的" message="已有公开衣物链接时，可以从详情加入心愿。公开衣物浏览入口暂未开放。">
        <RouterLink :to="wardrobeBack(route)" class="button secondary">返回我的衣物</RouterLink>
      </StatusPanel>
    </template>
    <WishlistActionSheet v-model="sheetOpen" :wish="selectedWish" :mode="mode" :busy="working"
      :error="actionError" @confirm="confirm" />
  </section>
</template>

<style scoped>
.wish-add { margin-bottom: 12px; }
.wish-add summary { cursor: pointer; }
.wish-add .actions { margin-top: 10px; }
.wish-add input { flex: 1 1 170px; min-width: 0; }
.wish-toolbar { margin-bottom: 12px; }
.wish-result { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 12px; margin-bottom: 12px; }
</style>
