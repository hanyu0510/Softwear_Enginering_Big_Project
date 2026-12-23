<script setup>
import { usePostAccess } from '../composables/usePostAccess'
import { restrictedLabel } from '../postVisibility'
import { commentThreads } from '../commentThreads'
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
  setCommentLike,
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
import AppSheet from '../components/AppSheet.vue'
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
const order = ref('newest')
const liking = ref(new Set())
const likeProblem = ref('')
function changeOrder() {
  clearComments()
  locating.value = false
  targetHint.value = ''
  loadComments(1)
}
async function toggleLike(entry) {
  if (needLogin() || liking.value.has(entry.id)) return
  const viewer = session.viewerVersion
  const page = comments.value
  liking.value.add(entry.id)
  likeProblem.value = ''
  try {
    const result = await setCommentLike(entry.id, !entry.is_liked)
    if (!active || viewer !== session.viewerVersion) return
    if (page !== comments.value || loadingComments.value) {
      if (comments.value?.list.some(row => row.id === entry.id) && !loadingComments.value)
        await loadComments()
    } else if (order.value === 'hot') {
      await loadComments(1, entry.id)
    } else {
      comments.value = { ...page, list: page.list.map(row => row.id !== entry.id ? row :
        { ...row, is_liked: result.is_liked, like_count: result.like_count }) }
    }
  } catch (problem) {
    if (viewer !== session.viewerVersion || !active) return
    likeProblem.value = describeError(problem)
    if (problem.status === 404) await refresh()
  } finally {
    liking.value.delete(entry.id)
  }
}
const expanded = ref(new Set())
const pinned = ref('')
const threads = computed(() => commentThreads(comments.value?.list || [], expanded.value, pinned.value))
function toggleThread(entry) {
  if (entry.focused) pinned.value = ''
  else if (expanded.value.has(entry.thread)) expanded.value.delete(entry.thread)
  else expanded.value.add(entry.thread)
}
const {
  data: comments,
  busy: loadingComments,
  error: commentsError,
  failure: commentReadFailure,
  run: readComments,
  cancel: clearComments,
} = useRequest((signal, page, commentId) =>
  fetchComments(id, { page, commentId, sort: order.value, pageSize: commentsPageSize }, signal),
)
const unavailable = computed(
  () => readFailure.value?.status === 404 || commentReadFailure.value?.status === 404,
)
const owner = computed(() => !!session.user?.id && post.value?.author?.id === session.user.id)
const commentCount = computed(() => comments.value?.total ?? post.value?.comment_count)
const current = ref(0)
const input = ref()
// Mobile browsers can resize just the visual viewport while the keyboard is open.
const viewport = window.visualViewport
const keyboardFit = ref({})
function fitKeyboard() {
  keyboardFit.value = viewport && viewport.scale === 1 && document.activeElement === input.value
    ? { '--visible-height': viewport.height + 'px', '--visible-top': viewport.offsetTop + 'px' }
    : {}
}
viewport?.addEventListener('resize', fitKeyboard)
viewport?.addEventListener('scroll', fitKeyboard)
onScopeDispose(() => {
  viewport?.removeEventListener('resize', fitKeyboard)
  viewport?.removeEventListener('scroll', fitKeyboard)
})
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
usePostAccess(() => {
  if (!sending.value) refresh()
})
refresh()
async function loadComments(page = commentsPage.value, focus = '') {
  commentsPage.value = page
  const requested = focus || (locating.value && target) || undefined
  const result = await readComments(page, requested)
  if (!result) {
    if ([403, 404].includes(commentReadFailure.value?.status)) {
      post.value = null
      updateFeed(id, null)
    }
    return
  }
  const last = Math.max(1, Math.ceil(result.total / commentsPageSize))
  if (!requested && page > last) return loadComments(last)
  commentsPage.value = result.page
  expanded.value.clear()
  pinned.value = result.targetFound ? requested : ''
  if (locating.value) {
    locating.value = false
    await locate(result)
  } else if (focus) {
    targetHint.value = result.targetFound ? '' : '评论已删除或暂不可见。'
    await nextTick()
    const item = Array.from(document.querySelectorAll('[data-comment-id]')).find(el => el.dataset.commentId === focus)
    if (item) {
      item.classList.add('located-comment')
      item.scrollIntoView({ block: 'center' })
      item.focus({ preventScroll: true })
    }
  }
  return result
}
async function refresh() {
  const result = await run()
  if (result) await loadComments()
  else if ([403, 404].includes(readFailure.value?.status)) {
    clearComments()
    post.value = null
    updateFeed(id, null)
  }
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
const actionEntry = ref(null)
async function chooseCommentAction(action) {
  const entry = actionEntry.value
  actionEntry.value = null
  await nextTick()
  if (!entry || !active) return
  if (action === 'report') openReport('comment', entry.id)
  else if (ownComment(entry)) confirmCommentRemoval(entry)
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
  try {
    const created = await addComment(id, parent ? { text: content, parent_id: parent.id } : { text: content })
    if (!active) return
    text.value = ''
    cancelReply()
    await Promise.all([loadComments(1, created?.id), run()])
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
  }
}
async function checkComment() {
  order.value = 'newest'
  commentChecked.value = !!(await loadComments(1))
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
    :style="keyboardFit"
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
      <StatusPanel v-if="unavailable" title="帖子已不可用" message="帖子可能已删除、下架或不在可见范围内。">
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
            <small v-if="restrictedLabel(post.visibility)" class="tag">{{ restrictedLabel(post.visibility) }}</small>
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
            <details class="post-menu">
              <summary>更多操作</summary>
              <div class="actions post-tools" role="group" aria-label="帖子操作">
              <SharePost v-if="!courseEnabled && session.token" :post-id="id" />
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
            </details>
          </div>
          <section class="section border-section">
            <p v-if="targetHint" class="notice" role="status">{{ targetHint }}</p>
            <p v-if="markError" class="notice is-error">
              {{ markError }} <button class="text-button" @click="markLocated">重试标记已读</button>
            </p>
            <p v-if="likeProblem" class="notice is-error" role="alert">{{ likeProblem }}</p>
            <h2 ref="discussion" class="section-title post-discussion" tabindex="-1">
              评论 {{ commentCount }}
              <select v-model="order" aria-label="评论排序" :disabled="sending" @change="changeOrder">
                <option value="newest">最新</option>
                <option value="hot">最热</option>
                <option value="oldest">最早</option>
              </select>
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
              <li v-for="entry in threads" :key="entry.id" tabindex="-1" :data-comment-id="entry.id" :class="{nested: entry.nested}">
                <AppImage class="avatar" :path="entry.author?.avatar_url" />
                <div class="comment-content">
                  <div class="comment-byline">
                    <RouterLink
                      v-if="entry.author?.id && !courseEnabled"
                      :to="publicUserLocation(entry.author.id, route)"
                    >{{ entry.author.nickname }}</RouterLink>
                    <span v-else>{{ entry.author?.nickname }}</span>
                    <span v-if="courseEnabled && entry.id.startsWith('course_note_')" class="tag">课程样本评论</span>
                  </div>
                  <p v-if="entry.context && entry.reply_to" class="meta context">
                    {{ entry.reply_to.excerpt }}
                    <button type="button" class="text-button" :disabled="sending || loadingComments"
                      @click="loadComments(1, entry.parent_id)">查看原评论</button>
                  </p>
                  <p class="comment-copy"><span v-if="entry.parent_id && entry.reply_to" class="reply-name">@{{ entry.reply_to.nickname }} </span><span v-else-if="entry.parent_id" class="meta">原评论已不可用 · </span>{{ entry.text }}</p>
                  <div class="comment-tools">
                    <PublishedTime :value="entry.created_at" />
                    <button type="button" class="text-button" :disabled="sending || commentUnknown"
                      @click="selectReply(entry)">回复</button>
                    <button class="comment-like" type="button" :aria-pressed="!!entry.is_liked"
                      :aria-label="entry.is_liked ? '取消点赞评论' : '点赞评论'"
                      :disabled="loadingComments || liking.has(entry.id)" @click="toggleLike(entry)">
                      <AppIcon name="heart" />{{ entry.like_count || '' }}
                    </button>
                  </div>
                  <button v-if="entry.toggle" class="text-button thread-toggle" type="button"
                    @click="toggleThread(entry)">{{ entry.toggle }}</button>
                </div>
                <button type="button" class="comment-more icon-button" aria-label="更多评论操作"
                  aria-haspopup="dialog" :aria-expanded="actionEntry?.id === entry.id" @click="actionEntry = entry">
                  <AppIcon name="more" />
                </button>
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
                >较早评论</AppButton
              >
              <p class="meta">第 {{ comments.page }} 页</p>
              <AppButton
                variant="secondary"
                :disabled="loadingComments || sending || !comments.hasMore"
                @click="loadComments(comments.page + 1)"
                >较新评论</AppButton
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
              @focus="needLogin(); fitKeyboard()" @blur="keyboardFit = {}"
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
      <AppSheet title="评论操作" :model-value="!!actionEntry" @update:model-value="actionEntry = null">
        <div v-if="actionEntry" class="comment-options">
          <button type="button" @click="chooseCommentAction('report')">举报评论</button>
          <button v-if="ownComment(actionEntry)" type="button" class="comment-delete"
            :disabled="removingComment" @click="chooseCommentAction('delete')">删除评论</button>
          <button type="button" @click="actionEntry = null">取消</button>
        </div>
      </AppSheet>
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

.post-menu summary { cursor:pointer; padding:12px 0; font-size:14px; color:var(--muted) }
.post-discussion { display:flex; align-items:baseline; gap:12px; font-size:17px }
.post-discussion select,.comment-like {
  margin-left:auto; background:transparent; color:var(--muted);
  font-size:13px; font-weight:400; border:none; cursor:pointer; min-height:36px
}
.comment-like { display:flex; align-items:center; gap:4px; justify-content:center; min-width:38px }
.comment-like :deep(svg) { width:18px; height:18px }
.comment-like[aria-pressed=true] { color:#cb356e }
.comment-like[aria-pressed=true] :deep(svg) { fill:currentColor }
.comment-list { gap:0; margin:4px 0 12px; padding:0 }
.yida .story-scroll .comment-list li {
  position:relative; display:grid; grid-template-columns:36px minmax(0,1fr);
  align-items:start; gap:10px; padding:16px 0 0; border:0; overflow-wrap:anywhere;
}
.yida .story-scroll .comment-list li.nested {
  margin-left:clamp(28px,10vw,46px); grid-template-columns:26px minmax(0,1fr); gap:8px; padding-top:6px;
}
.comment-list li > .avatar { width:36px; height:36px }
.comment-list li.nested > .avatar { width:26px; height:26px }
.comment-byline { padding-right:40px; font-size:13px; color:var(--muted); line-height:22px }
.comment-byline a { color:inherit }
.comment-list .comment-copy { font-size:15px; line-height:1.55; margin:2px 0 0; white-space:pre-wrap }
.nested .comment-copy { font-size:14px }
.reply-name { margin-right:5px; color:#943467; font-weight:500 }
.comment-list .context { border-left:2px solid var(--oat); padding-left:8px; font-size:13px }
.comment-more.icon-button {
  position:absolute; right:-6px; top:6px; width:40px; height:40px; color:var(--muted); background:transparent;
}
.nested .comment-more { top:-3px }
.comment-more :deep(.icon) { stroke-width:3.2 }
.comment-more:hover { background:var(--oat) }
.comment-options { display:grid }
.comment-options button { background:none; border:none; min-height:50px; cursor:pointer; font-size:15px }
.comment-options button + button { border-top:1px solid var(--line) }
.comment-options .comment-delete { color:var(--error) }
.comment-tools { display:flex; align-items:center; gap:14px; margin:0 }
.yida .story-scroll .comment-tools .text-button,.thread-toggle {
  color:var(--muted); font-size:13px; min-height:36px; min-width:40px; padding:0;
}
.thread-toggle { display:inline-flex; align-items:center; gap:8px }
.thread-toggle::before { content:''; width:22px; height:1px; background:var(--line) }
@media(max-width:760px) {
  .yida .story-close { background:white; box-shadow:0 2px 12px #29102018; border-radius:50% }
  .yida .story-mask { top:var(--visible-top,0); height:var(--visible-height,100dvh) }
  .yida .story-mask .story-card { height:100%; scroll-padding-block:56px 112px }
  .post-tools :is(a,button) { font-size:14px; min-height:42px; padding-inline:10px }
  .yida .story-dock { max-height:50dvh; overflow-y:auto; overscroll-behavior:contain }
  .yida .story-dock :deep(.reaction-bar .reaction) { min-height:38px; height:38px }
  .story-dock .comment-form :deep(.button), .story-dock #comment-text { min-height:40px; height:40px; padding-block:0 }
  #comment-text { font-size:16px; scroll-margin-bottom:24px }
}
</style>
