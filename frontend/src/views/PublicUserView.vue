<script setup>
import PublicLists from '../components/PublicLists.vue'
import ReportDialog from '../components/ReportDialog.vue'
import { openConversation, chatPath } from '../api/messages'
import { describeError } from '../api/http'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchPosts, fetchPublicUser } from '../api/community'
import { fetchProfilePosts } from '../api/profile'
import { session } from '../api/session'
import { useRequest } from '../composables/useRequest'
import { postLocation, publicUserBack } from '../router/community'
import { pageNumber, pageQuery } from '../router/profile'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AppImage from '../components/AppImage.vue'
import FollowUserButton from '../components/FollowUserButton.vue'
import PostCard from '../components/PostCard.vue'
import StatusPanel from '../components/StatusPanel.vue'

const route = useRoute()
const router = useRouter()
const id = route.params.id
const own = computed(() => id === session.user?.id)
const page = computed(() => pageNumber(route.query.page))
const supportedAuthor = Array.from(id).length <= 32
const pageSize = 8
const report = ref(null)
const opening = ref(false)
const problem = ref('')
async function chat() {
  if (opening.value || own.value || !session.user) return
  opening.value = true
  problem.value = ''
  const path = route.path
  try {
    const conversation = await openConversation(id)
    if (route.path === path) await router.push(chatPath(conversation.id))
  } catch (e) {
    problem.value = describeError(e)
  } finally {
    opening.value = false
  }
}
const profile = useRequest((signal) => fetchPublicUser(id, signal))
const user = profile.data
const works = useRequest((signal, number) =>
  own.value
    ? fetchProfilePosts('posts', { page: number, pageSize }, signal)
    : fetchPosts({ page: number, pageSize, authorId: id, sort: 'newest' }, signal),
)
const worksData = works.data
const last = computed(() => Math.max(1, Math.ceil((worksData.value?.total || 0) / pageSize)))
const followingCount = computed(
  () => user.value?.following_count ?? (own.value ? session.user?.following_count : null),
)

profile.run()
watch(
  [page, () => user.value?.id],
  ([number, userId]) => {
    if (userId && (supportedAuthor || own.value)) works.run(number)
  },
  { immediate: true },
)

function go(number) {
  return router.replace({ path: route.path, query: { returnTo: route.query.returnTo, ...pageQuery(number) } })
}
</script>

<template>
  <section class="screen public-profile">
    <StatusPanel v-if="profile.busy.value && !user" loading title="正在读取公开资料" />
    <StatusPanel
      v-else-if="profile.error.value && !user"
      error
      retry
      title="公开资料暂不可用"
      :message="profile.error.value"
      @retry="profile.run"
    >
      <RouterLink :to="publicUserBack(route)" class="button secondary">返回原页面</RouterLink>
    </StatusPanel>
    <template v-else-if="user">
      <header class="public-profile-hero">
        <AppImage v-if="user.avatar_url" class="avatar public-profile-avatar" :path="user.avatar_url" eager />
        <span v-else class="public-profile-avatar avatar-empty"><AppIcon name="user" /></span>
        <div>
          <p v-if="own" class="meta">我的公开主页</p>
          <h1 class="display wrap">{{ user.nickname }}</h1>
          <p class="body-small muted wrap">{{ user.bio || '还没有填写公开简介。' }}</p>
          <dl class="public-counts">
            <div>
              <dt>关注</dt>
              <dd>{{ typeof followingCount === 'number' ? followingCount : '未公开' }}</dd>
            </div>
            <div>
              <dt>粉丝</dt>
              <dd>{{ user.follower_count ?? '未公开' }}</dd>
            </div>
            <div>
              <dt>公开作品</dt>
              <dd>{{ user.post_count ?? '—' }}</dd>
            </div>
          </dl>
        </div>
        <RouterLink v-if="own" to="/profile" class="button secondary">返回我的</RouterLink>
        <FollowUserButton v-else-if="session.user" :user="user" :refresh="profile.run" />
        <p v-if="profile.error.value" class="notice is-error wrap" role="alert">
          {{ profile.error.value }}
          <button type="button" class="text-button" @click="profile.run()">重试资料读取</button>
        </p>
      </header>
      <template v-if="session.user && !own">
        <div class="social-links actions">
          <AppButton :busy="opening" @click="chat">发私信</AppButton>
          <AppButton variant="quiet" @click="report = { type: 'user', id }">举报用户</AppButton>
        </div>
        <p v-if="problem" class="notice is-error">{{ problem }}</p>
        <ReportDialog v-model="report" @unavailable="profile.run()" />
        <PublicLists :id="id" />
      </template>
      <section class="section stack" aria-labelledby="public-works">
        <h2 id="public-works" class="section-title">公开作品</h2>
        <StatusPanel
          v-if="!own && !supportedAuthor"
          title="暂时无法加载该用户的作品"
          message="目前无法展示作品列表。你仍可查看公开资料和关注此用户。"
        >
          <RouterLink :to="publicUserBack(route)" class="button secondary">返回原页面</RouterLink>
        </StatusPanel>
        <StatusPanel v-else-if="works.busy.value" loading title="正在读取公开作品" />
        <StatusPanel
          v-else-if="works.error.value"
          error
          retry
          title="作品加载失败"
          :message="works.error.value"
          @retry="works.run(page)"
        />
        <StatusPanel v-else-if="!worksData?.list.length" title="暂无公开作品" />
        <template v-else>
          <ul class="public-works">
            <li v-for="post in worksData.list" :key="post.id">
              <PostCard
                :post="post"
                :to="postLocation(post.id, { returnTo: route.fullPath })"
                @update="(patch) => Object.assign(post, patch)"
                @unavailable="works.run(page)"
              />
            </li>
          </ul>
          <nav v-if="last > 1" class="spread" aria-label="作品分页">
            <AppButton variant="secondary" :disabled="page <= 1" @click="go(page - 1)">上一页</AppButton>
            <span class="meta">第 {{ page }} / {{ last }} 页</span>
            <AppButton variant="secondary" :disabled="page >= last" @click="go(page + 1)">下一页</AppButton>
          </nav>
        </template>
      </section>
      <section class="section border-section stack" aria-labelledby="public-wardrobe">
        <h2 id="public-wardrobe" class="section-title">公开衣物</h2>
        <p class="body-small muted">公开衣物列表暂未开放。通过合法公开衣物详情仍可加入心愿。</p>
      </section>
    </template>
  </section>
</template>

<style scoped>
.public-profile-hero {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 16px;
  align-items: center;
  padding: clamp(14px, 3vw, 30px);
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
}
.public-profile-avatar {
  width: clamp(58px, 10vw, 98px);
  aspect-ratio: 1;
  height: auto;
  border-radius: 50%;
}
.avatar-empty {
  display: grid;
  place-items: center;
  background: var(--oat);
  color: var(--brand-pressed);
}
.public-counts {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 18px;
  margin: 10px 0 0;
}
.public-counts div {
  display: flex;
  align-items: baseline;
  gap: 5px;
}
.public-counts dt {
  font-size: 0.8125rem;
  color: var(--muted);
}
.public-counts dd {
  margin: 0;
  font-weight: 600;
}
.public-profile-hero > .notice {
  grid-column: 1 / -1;
}
.public-works {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(145px, 100%), 1fr));
  gap: 10px;
  list-style: none;
  margin: 0;
  padding: 0;
}
@media (max-width: 580px) {
  .public-profile-hero {
    grid-template-columns: auto minmax(0, 1fr);
    gap: 10px;
  }
  .public-profile-hero > .button,
  .public-profile-hero :deep(.follow-control) {
    grid-column: 2;
  }
}
</style>
