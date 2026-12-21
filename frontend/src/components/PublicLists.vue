<script setup>
import { computed, ref, onMounted, onScopeDispose } from 'vue'
import { publicList } from '../api/profile'
import { useRequest } from '../composables/useRequest'
import PublicUserRow from './PublicUserRow.vue'
import PostCard from './PostCard.vue'
import AppButton from './AppButton.vue'
import StatusPanel from './StatusPanel.vue'
import { postLocation } from '../router/community'

const props = defineProps({ id: String })
const labels = { following: '关注列表', followers: '粉丝列表', favorites: '收藏列表', likes: '点赞列表' }
const section = ref('')
const isPostList = computed(() => ['favorites', 'likes'].includes(section.value))
const postListLabel = computed(() => section.value === 'likes' ? '点赞' : '收藏')
const keyword = ref('')
const page = ref(1)
const size = 8
let applied = ''
const { data, error, failure, busy, run, cancel } = useRequest(signal => {
  const request = publicList(props.id, section.value, { page: page.value, pageSize: size, keyword: applied }, signal)
  return request
})
const privateList = computed(() => failure.value?.status === 403 && failure.value.code === 40301)
function load(number = page.value) {
  cancel()
  page.value = number
  return run()
}
function select(key) {
  cancel()
  section.value = key === section.value ? '' : key
  keyword.value = applied = ''
  if (section.value) load(1)
}
// The public profile has no privacy flags. Revalidate the open list after returning to the tab.
function refreshVisible() {
  if (!document.hidden && section.value) load()
}
onMounted(() => document.addEventListener('visibilitychange', refreshVisible))
onScopeDispose(() => document.removeEventListener('visibilitychange', refreshVisible))
function search() {
  applied = keyword.value.trim()
  load(1)
}
</script>
<template>
  <section class="section stack">
    <nav class="actions" aria-label="公开列表">
      <AppButton v-for="(label,key) in labels" :key="key" :aria-expanded="key === section"
        :variant="key === section ? 'primary' : 'secondary'" @click="select(key)">{{ label }}</AppButton>
    </nav>
    <form v-if="isPostList" class="actions" @submit.prevent="search">
      <input class="control" style="flex:1;min-width:0" v-model="keyword" maxlength="100" :placeholder="`搜索${postListLabel}的帖子`" :aria-label="`${postListLabel}关键词`">
      <AppButton type="submit" :busy="busy">搜索</AppButton>
    </form>
    <StatusPanel v-if="busy" loading title="正在读取列表" />
    <StatusPanel v-else-if="error" retry :title="privateList ? '对方未公开该列表' : failure?.status === 403 ? '无权查看该列表' : failure?.status === 404 ? '用户或内容不可用' : '读取失败'" :message="privateList ? '' : error" @retry="load()" />
    <template v-else-if="data">
      <p v-if="!data.list.length" class="meta">暂无匹配内容</p>
      <div v-else-if="isPostList" class="favorites">
        <PostCard v-for="post in data.list" :key="post.id" :post="post" :to="postLocation(post.id, { returnTo: $route.fullPath })"
          @update="patch => Object.assign(post,patch)" @unavailable="load()" />
      </div>
      <PublicUserRow v-else v-for="user in data.list" :key="user.id" :user="user" :refresh="() => load()" />
      <nav class="spread" v-if="page > 1 || data.total > size">
        <AppButton variant="secondary" :disabled="page === 1" @click="load(page-1)">上一页</AppButton>
        第 {{ page }} 页
        <AppButton variant="secondary" :disabled="page*size >= data.total" @click="load(page+1)">下一页</AppButton>
      </nav>
    </template>
  </section>
</template>
<style scoped>
.favorites { display:grid; grid-template-columns:repeat(auto-fill,minmax(min(190px,100%),1fr)); gap:12px }
</style>
