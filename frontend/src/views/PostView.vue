<script setup>
import PublishedTime from '../components/PublishedTime.vue'
import { computed, inject, nextTick, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { onBeforeRouteLeave } from 'vue-router'
import FollowUserButton from '../components/FollowUserButton.vue'
import SharePost from '../components/SharePost.vue'
import { fetchNotifications, readNotification } from '../api/profile'
import { session } from '../api/session'
import {
  addComment,
  fetchComments,
  fetchPost,
  postPath,
  postWriteUncertain,
  removeComment,
  removePost,
} from '../api/community'
import { describeError } from '../api/http'
import { courseEnabled } from '../api/capabilities'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import { postBack, postQuery, publicUserLocation } from '../router/community'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AppImage from '../components/AppImage.vue'
import PostActions from '../components/PostActions.vue'
import RemoveDialog from '../components/RemoveDialog.vue'
import ReportDialog from '../components/ReportDialog.vue'
import StatusPanel from '../components/StatusPanel.vue'

const updateFeed = inject('updateFeed', () => {})
const route = useRoute()
const router = useRouter()
const id = route.params.id
const base = postPath(id)
const { data: post, busy, error, failure: readFailure, run } = useRequest((signal) => fetchPost(id, signal))
const commentsPageSize = 100
const commentsPage = ref(1)
const {
  data: comments,
  busy: loadingComments,
  error: commentsError,
  failure: commentReadFailure,
  run: readComments,
  cancel: clearComments,
} = useRequest((signal, page, commentId) =>
  fetchComments(id, { page, commentId, pageSize: commentsPageSize }, signal),
)
const unavailable = computed(
  () => readFailure.value?.status === 404 || commentReadFailure.value?.status === 404,
)
const owner = computed(() => !!session.user?.id && post.value?.author?.id === session.user.id)
const commentCount = computed(() => comments.value?.total ?? post.value?.comment_count)
const current = ref(0)
const input = ref()
const text = ref('')
const failure = ref('')
const sending = ref(false)
const report = ref(null)
const deleting = ref(false)
const showRemoval = ref(false)
const deleteError = ref('')
const replyTarget = ref(null)
const replyUnavailable = ref(false)
const commentToRemove = ref(null)
const showCommentRemoval = ref(false)
const removingComment = ref(false)
const commentDeleteError = ref('')
const discussion = ref()
const commentUnknown = ref(false)
const commentChecked = ref(false)
let active = true
const gallery = computed(() =>
  post.value?.images?.length ? post.value.images.map((image) => image.url) : post.value?.image_urls || [],
)
watch(showRemoval, (open) => {
  if (!open) deleteError.value = ''
})
watch(showCommentRemoval, (open) => {
  if (!open) {
    commentDeleteError.value = ''
    commentToRemove.value = null
  }
})
onScopeDispose(() => {
  active = false
})
const target = typeof route.query.commentId === 'string' ? route.query.commentId : ''
const locating = ref(route.query.discussion === '1')
const targetHint = ref('')
const markError = ref('')
const marking = ref(false)
let receipt = null
async function markLocated() {
  if (!receipt || marking.value) return
  marking.value = true
  markError.value = ''
  try {
    await readNotification(receipt.id)
    if (session.notificationTarget === receipt) session.notificationTarget = null
    receipt = null
    const counts = await fetchNotifications({ page: 1, pageSize: 1 }).catch(() => null)
    session.interactionUnread = counts?.unreadCount ?? null
  } catch (e) {
    markError.value = describeError(e)
  } finally {
    marking.value = false
  }
}
async function locate(result) {
  await nextTick()
  if (!active || !discussion.value) return
  const match =
    target &&
    result.targetFound &&
    result.targetCommentId === target &&
    Array.from(document.querySelectorAll('[data-comment-id]')).find((el) => el.dataset.commentId === target)
  const element = match || discussion.value
  element.scrollIntoView({ block: 'center' })
  element.focus({ preventScroll: true })
  if (target && !match) {
    targetHint.value = '该评论已删除、下架或不可查看，已返回评论区。'
    return
  }
  if (match) match.classList.add('located-comment')
  const pending = session.notificationTarget
  if (pending && pending.id === route.query.notice && pending.post === id && pending.comment === target) {
    receipt = pending
    await markLocated()
  }
}
refresh()
async function loadComments(page = commentsPage.value) {
  commentsPage.value = page
  const result = await readComments(page, locating.value && target ? target : undefined)
  if (!result) return
  if (locating.value) {
    locating.value = false
    commentsPage.value = result.page
    await locate(result)
    return result
  }
  const lastPage = Math.max(1, Math.ceil(result.total / commentsPageSize))
  if (page > lastPage) return loadComments(lastPage)
  return result
}
async function refresh() {
  const result = await run()
  if (result) await loadComments()
  else if (readFailure.value?.status === 404) clearComments()
}
function openReport(type, targetId) {
  if (needLogin()) return
  report.value = { type, id: targetId }
}
function reportUnavailable(target) {
  if (target.type === 'post') refresh()
  else loadComments()
}
async function remove() {
  if (!owner.value || !showRemoval.value || deleting.value) return
  deleting.value = true
  deleteError.value = ''
  try {
    await removePost(id)
    if (active) {
      showRemoval.value = false
      updateFeed(id, null)
      notify('帖子已删除')
      await router.replace(postBack(route))
    }
  } catch (problem) {
    if (active && problem.kind !== 'stale') {
      deleteError.value = describeError(problem)
      if (problem.status === 404) await refresh()
    }
  } finally {
    deleting.value = false
  }
}
function turn(offset) {
  current.value = (current.value + offset + gallery.value.length) % gallery.value.length
}
function focusComment() {
  if (needLogin()) return
  input.value?.focus()
  input.value?.scrollIntoView({ block: 'center' })
}
async function selectReply(entry) {
  if (needLogin()) return
  replyTarget.value = { id: entry.id, nickname: entry.author?.nickname }
  replyUnavailable.value = false
  failure.value = ''
  await nextTick()
  focusComment()
}
function cancelReply() {
  replyTarget.value = null
  replyUnavailable.value = false
  failure.value = ''
}
function ownComment(entry) {
  return !!session.user?.id && entry.author?.id === session.user.id
}
function confirmCommentRemoval(entry) {
  if (!ownComment(entry)) return
  commentToRemove.value = entry
  showCommentRemoval.value = true
}
async function deleteComment() {
  const entry = commentToRemove.value
  if (!entry || !ownComment(entry) || removingComment.value) return
  removingComment.value = true
  commentDeleteError.value = ''
  try {
    await removeComment(entry.id)
    if (!active) return
    showCommentRemoval.value = false
    if (replyTarget.value?.id === entry.id) cancelReply()
    notify('评论已删除')
    await refresh()
  } catch (problem) {
    if (!active || problem.kind === 'stale') return
    commentDeleteError.value = describeError(problem)
    if (problem.status === 404) await refresh()
  } finally {
    removingComment.value = false
  }
}
async function comment() {
  if (needLogin()) return
  if (sending.value || replyUnavailable.value || commentUnknown.value) return
  const content = text.value.trim()
  if (!content) {
    failure.value = '请先填写评论内容'
    focusComment()
    return
  }
  const parent = replyTarget.value
  sending.value = true
  failure.value = ''
  let posted = false
  try {
    await addComment(id, parent ? { text: content, parent_id: parent.id } : { text: content })
    if (!active) return
    posted = true
    text.value = ''
    cancelReply()
    const [result] = await Promise.all([loadComments(), run()])
    if (result?.hasMore) await loadComments(Math.ceil(result.total / commentsPageSize))
  } catch (error) {
    if (!active || error.kind === 'stale') return
    failure.value = describeError(error)
    if (postWriteUncertain(error)) {
      commentUnknown.value = true
      commentChecked.value = false
    } else if (error.status === 404) await refresh()
    else if (parent && error.status === 400) {
      replyUnavailable.value = true
      await refresh()
    }
  } finally {
    sending.value = false
    if (posted && active) {
      await nextTick()
      focusComment()
    }
  }
}
async function checkComment() {
  const result = await loadComments()
  if (result?.hasMore)
    commentChecked.value = !!(await loadComments(Math.ceil(result.total / commentsPageSize)))
  else commentChecked.value = !!result
}
function clearCommentUnknown(retry) {
  if (!retry) {
    text.value = ''
    cancelReply()
  }
  commentUnknown.value = false
  commentChecked.value = false
  failure.value = ''
}
const zoom = ref(),
  panel = ref()
function needLogin() {
  if (session.token) return false
  router.push({ path: '/login', query: { next: route.fullPath } })
  return true
}
function closeStory() {
  const back = postBack(route)
  if (history.state?.back === router.resolve(back).fullPath) router.back()
  else router.replace(back)
}
function animateCover(reverse = false) {
  const cover = document.querySelector('[data-cover="' + CSS.escape(id) + '"]')
  const detail = panel.value?.querySelector('.gallery')
  if (!cover || !detail || matchMedia('(prefers-reduced-motion: reduce)').matches) return
  const a = cover.getBoundingClientRect(),
    b = detail.getBoundingClientRect()
  if (a.bottom < 0 || a.top > innerHeight || !b.width || !b.height) return
  const frames = [
    {
      transform:
        'translate(' +
        (a.x - b.x) +
        'px,' +
        (a.y - b.y) +
        'px) scale(' +
        a.width / b.width +
        ',' +
        a.height / b.height +
        ')',
      borderRadius: '18px',
    },
    { transform: 'none' },
  ]
  const clone = detail.cloneNode(true)
  Object.assign(clone.style, {
    position: 'fixed',
    inset: 'auto',
    top: b.y + 'px',
    left: b.x + 'px',
    width: b.width + 'px',
    height: b.height + 'px',
    transformOrigin: '0 0',
    pointerEvents: 'none',
    zIndex: 105,
    overflow: 'hidden',
    background: '#f3f2f7',
  })
  clone.setAttribute('aria-hidden', 'true')
  document.querySelector('.yida').append(clone)
  const image = clone.querySelector('img')
  if (!image && cover.querySelector('img')) clone.replaceChildren(cover.querySelector('img').cloneNode())
  const fx = clone.animate(reverse ? frames.reverse() : frames, {
    duration: 360,
    easing: 'cubic-bezier(.22,.75,.24,1)',
  })
  const cleanup = () => clone.remove()
  fx.onfinish = fx.oncancel = cleanup
  return fx
}
let opening
watch(
  post,
  async (result) => {
    if (result) {
      await nextTick()
      opening = animateCover()
      panel.value?.focus({ preventScroll: true })
    }
  },
  { once: true },
)
onBeforeRouteLeave((to) => {
  opening?.cancel()
  if (to.path === '/home') animateCover(true)
})
onScopeDispose(() => opening?.cancel())
</script>

<template>
  <div
    class="story-mask"
    ref="panel"
    tabindex="-1"
    role="dialog"
    aria-modal="true"
    aria-label="帖子详情"
    @click.self="closeStory"
    @keydown.esc="!$event.target.closest('dialog') && closeStory()"
  >
    <button class="icon-button story-close" aria-label="关闭帖子" @click="closeStory">
      <AppIcon name="close" />
    </button>
    <section v-if="unavailable || error || (busy && !post)" class="screen narrow">
      <StatusPanel v-if="unavailable" title="帖子已不可用" message="帖子可能已删除或下架。">
        <button type="button" class="button secondary" @click="closeStory">返回上一页</button>
      </StatusPanel>
      <StatusPanel v-else-if="error" error retry title="帖子加载失败" :message="error" @retry="refresh" />
      <StatusPanel v-else loading title="正在读取帖子" />
    </section>
    <article v-else-if="post" class="story-card" :class="{ words: !gallery.length }">
      <div v-if="gallery.length" class="gallery">
        <AppImage
          :key="current"
          @click="zoom.showModal()"
          class="gallery-frame"
          :path="gallery[current]"
          :alt="post.title"
          eager
        />
        <button class="icon-button enlarge" aria-label="放大图片" @click="zoom.showModal()">
          <AppIcon name="zoom" />
        </button>
        <dialog ref="zoom" class="enlarged" @click="zoom.close()">
          <AppImage :path="gallery[current]" :alt="post.title" />
        </dialog>
        <div v-if="gallery.length > 1" class="gallery-controls">
          <button class="icon-button" type="button" aria-label="上一张图片" @click="turn(-1)">
            <AppIcon name="back" /></button
          ><span class="meta">{{ current + 1 }} / {{ gallery.length }}</span
          ><button class="icon-button" type="button" aria-label="下一张图片" @click="turn(1)">
            <AppIcon name="next" />
          </button>
        </div>
      </div>
      <div class="story-side">
        <header class="story-author spread">
          <div class="byline">
            <RouterLink v-if="post.author?.id" :to="publicUserLocation(post.author.id, route)"
              ><AppImage class="avatar medium" :path="post.author.avatar_url"
            /></RouterLink>
            <div>
              <RouterLink
                v-if="post.author?.id && !courseEnabled"
                :to="publicUserLocation(post.author.id, route)"
                class="body-small text-button"
                >{{ post.author.nickname }}</RouterLink
              >
              <strong v-else class="body-small">{{ post.author?.nickname }}</strong>
              <PublishedTime :value="post.created_at" />
              <p v-if="courseEnabled && post.id.startsWith('course_')" class="meta">课程样本帖子</p>
            </div>
          </div>
          <FollowUserButton
            v-if="post.author && !owner && session.token"
            :user="post.author"
            :refresh="refresh"
          />
          <button v-else-if="!session.token" class="button primary" @click="needLogin">关注</button>
        </header>
        <div class="story-scroll">
          <div class="detail-text">
            <h1 class="display wrap">{{ post.title }}</h1>
            <p class="post-body wrap">{{ post.text }}</p>
            <div v-if="post.tags?.length" class="actions">
              <RouterLink
                v-for="tag in post.tags"
                :key="tag"
                class="tag"
                :to="{ path: '/home', query: { tag } }"
                >#{{ tag }}</RouterLink
              >
            </div>
            <div v-if="post.outfit_id" class="post-outfit-link">
              <RouterLink
                v-if="owner"
                :to="'/wardrobe/outfits/' + encodeURIComponent(post.outfit_id)"
                class="button secondary"
                >查看关联的已保存穿搭</RouterLink
              >
              <span v-else class="tag">关联已保存穿搭</span>
              <p v-if="!owner" class="meta">穿搭详情目前仅向作者开放，可查看帖子中的照片和说明。</p>
            </div>
            <div class="actions post-tools" role="group" aria-label="帖子操作">
              <template v-if="owner">
                <RouterLink
                  class="button secondary"
                  :to="{ path: base + '/edit', query: postQuery(route.query) }"
                  >编辑帖子</RouterLink
                >
                <AppButton variant="danger" @click="showRemoval = true">删除帖子</AppButton>
              </template>
              <button type="button" class="text-button" @click="openReport('post', id)">举报帖子</button>
            </div>
          </div>
          <section class="section border-section">
            <SharePost v-if="!courseEnabled && session.token" :post-id="id" />
            <p v-if="targetHint" class="notice" role="status">{{ targetHint }}</p>
            <p v-if="markError" class="notice is-error">
              {{ markError }} <button class="text-button" @click="markLocated">重试标记已读</button>
            </p>
            <h2 ref="discussion" class="section-title post-discussion" tabindex="-1">
              评论 {{ commentCount }}
            </h2>
            <StatusPanel
              v-if="(loadingComments && !comments) || commentsError"
              :loading="loadingComments"
              :error="!!commentsError"
              :retry="!!commentsError"
              :message="commentsError"
              @retry="loadComments()"
            />
            <ul v-else-if="comments?.list.length" class="comment-list">
              <li v-for="entry in comments.list" :key="entry.id" tabindex="-1" :data-comment-id="entry.id">
                <div class="byline comment-byline">
                  <AppImage class="avatar" :path="entry.author?.avatar_url" />
                  <RouterLink
                    v-if="entry.author?.id && !courseEnabled"
                    :to="publicUserLocation(entry.author.id, route)"
                    class="body-small text-button"
                    >{{ entry.author.nickname }}</RouterLink
                  >
                  <strong v-else class="body-small">{{ entry.author?.nickname }}</strong>
                  <PublishedTime :value="entry.created_at" />
                  <span v-if="courseEnabled && entry.id.startsWith('course_note_')" class="tag"
                    >课程样本评论</span
                  >
                </div>
                <p v-if="entry.reply_to" class="meta comment-reply">
                  回复 {{ entry.reply_to.nickname }}：{{ entry.reply_to.excerpt || entry.reply_to.text }}
                </p>
                <p v-else-if="entry.parent_id" class="meta comment-reply">原评论已不可用</p>
                <p>{{ entry.text }}</p>
                <div class="actions comment-tools">
                  <button
                    type="button"
                    class="text-button"
                    :disabled="sending || commentUnknown"
                    @click="selectReply(entry)"
                  >
                    回复
                  </button>
                  <button type="button" class="text-button" @click="openReport('comment', entry.id)">
                    举报评论
                  </button>
                  <button
                    v-if="ownComment(entry)"
                    type="button"
                    class="text-button comment-delete"
                    :disabled="removingComment"
                    @click="confirmCommentRemoval(entry)"
                  >
                    删除评论
                  </button>
                </div>
              </li>
            </ul>
            <p v-else class="muted body-small">还没有评论。</p>
            <nav
              v-if="!commentsError && comments?.total > commentsPageSize"
              class="spread"
              aria-label="评论分页"
            >
              <AppButton
                variant="secondary"
                :disabled="loadingComments || sending || comments.page <= 1"
                @click="loadComments(comments.page - 1)"
                >上一页</AppButton
              >
              <p class="meta">第 {{ comments.page }} 页</p>
              <AppButton
                variant="secondary"
                :disabled="loadingComments || sending || !comments.hasMore"
                @click="loadComments(comments.page + 1)"
                >下一页</AppButton
              >
            </nav>
          </section>
        </div>
        <footer class="story-dock">
          <div class="story-reactions">
            <PostActions
              :post="{ ...post, comment_count: commentCount }"
              detail
              @update="
                (patch) => {
                  post = { ...post, ...patch }
                  updateFeed(id, patch)
                }
              "
              @comment="focusComment"
              @unavailable="refresh"
            />
          </div>
          <form class="comment-form" @submit.prevent="comment">
            <div v-if="commentUnknown" class="notice stack">
              <p>暂时无法确认是否已发送。原文已保留，请先核对最新评论，避免重复发送。</p>
              <div class="actions">
                <AppButton variant="secondary" :busy="loadingComments" @click="checkComment"
                  >核对最新评论</AppButton
                >
                <AppButton v-if="commentChecked" variant="secondary" @click="clearCommentUnknown(false)"
                  >已找到，清除草稿</AppButton
                >
                <AppButton v-if="commentChecked" variant="secondary" @click="clearCommentUnknown(true)"
                  >未找到，继续编辑</AppButton
                >
              </div>
            </div>
            <div v-if="replyTarget" class="spread comment-reply-target">
              <p class="meta wrap" role="status">
                {{
                  replyUnavailable
                    ? '原评论已不可回复。可取消回复，保留输入的文字。'
                    : '正在回复 ' + (replyTarget.nickname || '此条评论')
                }}
              </p>
              <button
                class="text-button"
                type="button"
                :disabled="sending || commentUnknown"
                @click="cancelReply"
              >
                取消回复
              </button>
            </div>
            <label for="comment-text" class="visually-hidden">{{
              replyTarget ? '回复内容' : '发表你的评论'
            }}</label
            ><input
              id="comment-text"
              @focus="needLogin"
              ref="input"
              v-model="text"
              class="control"
              placeholder="分享你喜欢的搭配细节"
              maxlength="500"
              :disabled="sending || commentUnknown"
            />
            <AppButton type="submit" :busy="sending" :disabled="replyUnavailable || commentUnknown"
              >发送</AppButton
            >
            <p v-if="failure" class="form-error wrap" role="alert">{{ failure }}</p>
          </form>
        </footer>
      </div>
      <RemoveDialog
        v-model="showRemoval"
        title="删除帖子"
        :busy="deleting"
        :error="deleteError"
        @confirm="remove"
      >
        删除「{{ post.title }}」后，其他用户也无法浏览这条帖子。
      </RemoveDialog>
      <RemoveDialog
        v-model="showCommentRemoval"
        title="删除评论"
        :busy="removingComment"
        :error="commentDeleteError"
        @confirm="deleteComment"
      >
        删除后，这条评论将不再显示。已有回复仍会保留。
      </RemoveDialog>
      <ReportDialog v-model="report" @unavailable="reportUnavailable" />
    </article>
  </div>
</template>

<style scoped>
.comment-byline { flex-wrap: wrap; }
.comment-byline .body-small { min-width: 0; overflow-wrap: anywhere; }

.located-comment {
  animation: locate 3s ease-out;
}
@keyframes locate {
  from {
    background: var(--oat);
    box-shadow: inset 4px 0 var(--brand);
  }
  to {
    background: transparent;
  }
}
.post-discussion {
  scroll-margin-top: calc(var(--top, 56px) + 12px);
}
.post-outfit-link {
  margin-top: 8px;
}
.post-outfit-link .meta {
  margin-top: 4px;
}
</style>
