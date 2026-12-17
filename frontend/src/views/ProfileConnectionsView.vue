<script setup>
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchProfileConnections } from '../api/profile'
import { useRequest } from '../composables/useRequest'
import { pageNumber, pageQuery } from '../router/profile'
import AppButton from '../components/AppButton.vue'
import PublicUserRow from '../components/PublicUserRow.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const path = route.path
const section = path.endsWith('/followers') ? 'followers' : 'following'
const title = section === 'followers' ? '我的粉丝' : '我的关注'
const page = computed(() => pageNumber(route.query.page))
const pageSize = 12
const { data, busy, error, run } = useRequest((signal, number) =>
  fetchProfileConnections(section, { page: number, pageSize }, signal),
)
const last = computed(() => Math.max(1, Math.ceil((data.value?.total || 0) / pageSize)))
function go(number) {
  return router.replace({ path, query: pageQuery(number) })
}
async function load() {
  const number = page.value
  const result = await run(number)
  if (result && route.path === path && page.value === number && number > last.value) await go(last.value)
}
watch(page, load, { immediate: true })
</script>

<template>
  <section class="screen narrow">
    <header class="page-lead">
      <h1 class="display">{{ title }}</h1>
      <p v-if="data && !error" class="meta">共 {{ data.total }} 人</p>
    </header>
    <nav class="underline-nav" aria-label="关注与粉丝">
      <RouterLink to="/profile/following" :aria-current="section === 'following' ? 'page' : undefined"
        >关注</RouterLink
      >
      <RouterLink to="/profile/followers" :aria-current="section === 'followers' ? 'page' : undefined"
        >粉丝</RouterLink
      >
    </nav>
    <StatusPanel v-if="busy && !data" loading title="正在读取用户列表" />
    <StatusPanel v-else-if="error" error retry title="列表暂不可用" :message="error" @retry="load" />
    <StatusPanel
      v-else-if="!data?.list.length"
      :title="section === 'following' ? '还没有关注的人' : '还没有粉丝'"
    >
      <RouterLink to="/home" class="button secondary">前往社区</RouterLink>
    </StatusPanel>
    <template v-else>
      <div class="connection-list account-block" :aria-busy="busy || undefined">
        <PublicUserRow v-for="user in data.list" :key="user.id" :user="user" :refresh="load" />
      </div>
      <nav v-if="last > 1" class="section spread" aria-label="用户列表分页">
        <AppButton variant="secondary" :disabled="busy || page <= 1" @click="go(page - 1)">上一页</AppButton>
        <span class="meta">第 {{ page }} / {{ last }} 页</span>
        <AppButton variant="secondary" :disabled="busy || page >= last" @click="go(page + 1)"
          >下一页</AppButton
        >
      </nav>
    </template>
  </section>
</template>

<style scoped>
.connection-list {
  margin-top: 12px;
}
.underline-nav a {
  display: grid;
  place-items: center;
  min-height: var(--touch);
  padding-inline: 10px;
}
.underline-nav a[aria-current='page'] {
  border-bottom: 2px solid var(--brand);
  color: var(--brand-pressed);
}
</style>
