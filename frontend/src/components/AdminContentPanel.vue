<script setup>
import { ref, watch } from 'vue'
import {
  adminSession,
  featureAdminPost,
  hideAdminPost,
  listAdminPosts,
  restoreAdminPost,
} from '../api/admin'
import { describeError } from '../api/http'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import AdminSelect from './AdminSelect.vue'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppSheet from './AppSheet.vue'
import StatusPanel from './StatusPanel.vue'

const status = ref('all')
const featured = ref('')
const statusOptions = [
  { value: 'all', label: '全部状态' },
  { value: 'normal', label: '正常展示' },
  { value: 'hidden', label: '已下架' },
]
const featuredOptions = [
  { value: '', label: '全部内容' },
  { value: 'true', label: '仅看精选' },
  { value: 'false', label: '非精选' },
]
const keywordInput = ref('')
const keyword = ref('')
const page = ref(1)
const pageSize = 10

const { data, error, busy, run } = useRequest(signal =>
  listAdminPosts({
    status: status.value,
    featured: featured.value === '' ? undefined : featured.value === 'true',
    keyword: keyword.value,
    page: page.value,
    pageSize,
  }, signal),
)

async function load() {
  const result = await run()
  if (result && !result.list.length && page.value > 1) {
    page.value = Math.max(1, Math.ceil(result.total / pageSize))
  }
}

watch([status, featured, keyword], () => { page.value = 1 }, { flush: 'sync' })
watch([status, featured, keyword, page], load, { immediate: true })

// 下架 / 恢复抽屉
const sheet = ref(false)
const actionMode = ref('hide') // 'hide' | 'restore'
const targetPost = ref(null)
const reason = ref('')
const actionError = ref('')
const submitting = ref(false)
const quickReasons = {
  hide: ['广告引流/推广', '内容违规/不友善', '低质灌水/重复发布'],
  restore: ['复核未发现违规，恢复展示', '误下架撤销'],
}

function openAction(row, mode) {
  targetPost.value = row
  actionMode.value = mode
  reason.value = ''
  actionError.value = ''
  sheet.value = true
}

async function submitAction() {
  if (submitting.value || !targetPost.value) return
  if (!reason.value.trim()) { actionError.value = '请填写操作理由。'; return }
  submitting.value = true
  actionError.value = ''
  try {
    if (actionMode.value === 'hide') {
      await hideAdminPost(targetPost.value.id, reason.value.trim())
      notify('帖子已主动下架')
    } else {
      await restoreAdminPost(targetPost.value.id, reason.value.trim())
      notify('帖子已恢复公开展示')
    }
    sheet.value = false
    await load()
  } catch (problem) {
    if (adminSession.token) actionError.value = describeError(problem)
  } finally {
    submitting.value = false
  }
}

const featuringId = ref('')
async function toggleFeatured(row) {
  if (featuringId.value || row.status !== 'normal') return
  featuringId.value = row.id
  try {
    await featureAdminPost(row.id, !row.isFeatured)
    notify(row.isFeatured ? '已取消精选标记' : '已设为社区精选穿搭')
    await load()
  } catch (problem) {
    if (adminSession.token) notify(describeError(problem))
  } finally {
    featuringId.value = ''
  }
}

function when(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}
</script>

<template>
  <div class="saas-section">
    <div class="saas-toolbar">
      <div class="field">
        <label for="content-status">帖子状态</label>
        <AdminSelect id="content-status" v-model="status" :options="statusOptions" />
      </div>
      <div class="field">
        <label for="content-featured">精选标记</label>
        <AdminSelect id="content-featured" v-model="featured" :options="featuredOptions" />
      </div>
      <form class="search-form" @submit.prevent="keyword = keywordInput.trim()">
        <div class="field">
          <label for="content-search">关键词 / 作者</label>
          <input id="content-search" v-model="keywordInput" class="control" placeholder="搜索标题、正文或作者昵称" />
        </div>
        <AppButton variant="secondary" type="submit">搜索</AppButton>
        <button v-if="keyword" type="button" class="text-button" @click="keywordInput = keyword = ''">清除</button>
      </form>
      <button type="button" class="icon-button refresh-btn" aria-label="刷新" :disabled="busy" @click="load">
        <AppIcon name="refresh" />
      </button>
    </div>

    <StatusPanel v-if="busy" loading title="正在读取帖子列表" />
    <StatusPanel v-else-if="error" error title="加载失败" :message="error" retry @retry="load" />
    <StatusPanel v-else-if="!data?.list?.length" title="当前条件下暂无帖子" />
    <template v-else>
      <div class="list-meta">
        <h2 class="saas-h2">社区内容巡查</h2>
        <span class="saas-sub">共 {{ data.total }} 篇 · 支持主动下架、误下架恢复与精选推荐</span>
      </div>
      <div class="saas-table-card">
        <ul class="saas-list">
          <li v-for="row in data.list" :key="row.id" class="saas-row">
            <div class="row-body">
              <div class="pill-row">
                <span class="pill" :class="row.status === 'normal' ? 'is-ok' : 'is-err'">
                  {{ row.status === 'normal' ? '正常展示' : '已下架' }}
                </span>
                <span v-if="row.isFeatured" class="pill is-blue">★ 精选推荐</span>
                <span v-if="row.pendingReports > 0" class="pill is-warn">{{ row.pendingReports }} 条待审举报</span>
                <span class="muted-ts">{{ row.authorNickname }} · {{ when(row.createdAt) }}</span>
              </div>
              <h3 class="row-title wrap">{{ row.title || '无标题帖子' }}</h3>
              <p class="row-desc wrap">{{ row.text || '无正文文字' }}</p>
              <p class="row-stats">图片 {{ row.imageCount }} 张 · 点赞 {{ row.likeCount }} · 评论 {{ row.commentCount }} · ID: {{ row.id }}</p>
            </div>
            <div class="row-actions">
              <AppButton
                v-if="row.status === 'normal'"
                variant="secondary"
                :busy="featuringId === row.id"
                @click="toggleFeatured(row)"
              >
                {{ row.isFeatured ? '取消精选' : '设为精选' }}
              </AppButton>
              <AppButton
                v-if="row.status === 'normal'"
                variant="danger"
                @click="openAction(row, 'hide')"
              >
                主动下架
              </AppButton>
              <AppButton
                v-else
                variant="primary"
                @click="openAction(row, 'restore')"
              >
                恢复公开
              </AppButton>
            </div>
          </li>
        </ul>
      </div>
      <nav v-if="data.total > pageSize" class="pager" aria-label="翻页">
        <button class="text-button" :disabled="page <= 1" @click="page--">上一页</button>
        <span class="saas-sub">第 {{ page }} / {{ Math.ceil(data.total / pageSize) }} 页</span>
        <button class="text-button" :disabled="!data.hasMore" @click="page++">下一页</button>
      </nav>
    </template>

    <AppSheet v-model="sheet" :title="actionMode === 'hide' ? '主动下架帖子' : '恢复帖子公开'" :locked="submitting">
      <form v-if="targetPost" class="stack" @submit.prevent="submitAction">
        <p class="wrap"><strong>{{ targetPost.title || targetPost.id }}</strong></p>
        <p class="body-small muted">
          {{ actionMode === 'hide' ? '下架后普通用户将无法查看该帖，并自动取消精选标记，操作将写入审计日志。' : '恢复后该帖将重新在社区公开展示，操作将写入审计日志。' }}
        </p>
        <div class="quick-chips">
          <button
            v-for="tpl in quickReasons[actionMode]"
            :key="tpl"
            type="button"
            class="chip-btn"
            @click="reason = tpl"
          >
            {{ tpl }}
          </button>
        </div>
        <div class="field">
          <label for="content-action-reason">操作理由</label>
          <textarea id="content-action-reason" v-model="reason" class="control" rows="3" required maxlength="500" placeholder="填写本次处置依据" />
        </div>
        <p v-if="actionError" class="notice is-error wrap" role="alert">{{ actionError }}</p>
        <AppButton type="submit" class="full" :variant="actionMode === 'hide' ? 'danger' : 'primary'" :busy="submitting">
          {{ actionMode === 'hide' ? '确认下架' : '确认恢复' }}
        </AppButton>
      </form>
    </AppSheet>
  </div>
</template>

<style scoped>
.saas-section { display: grid; gap: 16px; }
.saas-toolbar {
  display: flex; align-items: end; flex-wrap: wrap; gap: 12px;
  padding: 16px 20px; background: #fff;
  border: 1px solid rgba(38, 16, 34, .06); border-radius: 20px;
  box-shadow: 0 4px 20px rgba(38, 16, 34, .03);
}
.saas-toolbar > .field { flex: 0 1 150px; }
.search-form { display: flex; align-items: end; gap: 8px; flex: 1 1 260px; }
.search-form > .field { flex: 1; }
.refresh-btn { margin-left: auto; border-radius: 50%; background: #f6f5f9; }
.list-meta { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding: 0 4px; }
.saas-h2 { font-size: 1.05rem; font-weight: 700; color: #1f141d; margin: 0; }
.saas-sub { font-size: .8rem; color: #7a6e78; }
.saas-table-card {
  background: #fff; border: 1px solid rgba(38, 16, 34, .06);
  border-radius: 20px; overflow: hidden;
  box-shadow: 0 4px 20px rgba(38, 16, 34, .03);
}
.saas-list { list-style: none; margin: 0; padding: 0; }
.saas-row { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 18px 22px; border-bottom: 1px solid #f4f1f7; }
.saas-row:last-child { border-bottom: 0; }
.saas-row:hover { background: #fbf9fc; }
.row-body { display: grid; gap: 6px; min-width: 0; flex: 1; }
.pill-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.pill { font-size: .72rem; font-weight: 600; padding: 3px 10px; border-radius: 999px; background: #f6f5f9; color: #4a3a47; }
.pill.is-ok { background: #ecfdf5; color: #047857; }
.pill.is-err { background: #fdf2f8; color: #be185d; }
.pill.is-blue { background: #f9e6f2; color: #9d174d; }
.pill.is-warn { background: #fff7ed; color: #c2410c; }
.muted-ts { font-size: .74rem; color: #9b8e99; }
.row-title { font-size: .98rem; font-weight: 700; color: #1f141d; margin: 0; }
.row-desc { font-size: .84rem; color: #5b4d58; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.row-stats { font-size: .74rem; color: #9b8e99; }
.row-actions { display: flex; gap: 8px; flex: none; }
.pager { display: flex; align-items: center; justify-content: center; gap: 12px; }
.quick-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip-btn { padding: 6px 12px; font-size: .76rem; border-radius: 999px; border: 0; background: #f6f5f9; color: #4a3a47; font-weight: 500; }
.chip-btn:hover { background: #f9e6f2; color: #9d174d; }
@media (max-width: 720px) {
  .saas-section { gap: 12px; }
  .saas-toolbar {
    display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
    padding: 12px 14px; gap: 10px; border-radius: 16px;
  }
  .saas-toolbar > .field { flex: none; min-width: 0; }
  .search-form { grid-column: 1 / -1; display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: end; gap: 8px; }
  .search-form > .text-button { grid-column: 1 / -1; justify-self: start; min-height: 28px; }
  .refresh-btn { display: none; }
  .saas-table-card { background: transparent; border: 0; box-shadow: none; overflow: visible; }
  .saas-list { display: grid; gap: 10px; }
  .saas-row {
    display: grid; gap: 12px; padding: 15px 16px;
    background: #fff; border: 1px solid rgba(38, 16, 34, .06);
    border-radius: 18px; box-shadow: 0 2px 12px rgba(38, 16, 34, .04);
  }
  .row-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .row-actions > .button { width: 100%; }
}
</style>
