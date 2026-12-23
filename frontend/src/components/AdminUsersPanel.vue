<script setup>
import { ref, watch } from 'vue'
import { adminSession, banAdminUser, listAdminUsers, unbanAdminUser } from '../api/admin'
import { describeError } from '../api/http'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import AdminSelect from './AdminSelect.vue'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppSheet from './AppSheet.vue'
import StatusPanel from './StatusPanel.vue'

const status = ref('')
const statusOptions = [
  { value: '', label: '全部状态' },
  { value: 'active', label: '正常' },
  { value: 'banned', label: '已封禁' },
]
const keywordInput = ref('')
const keyword = ref('')
const page = ref(1)
const pageSize = 10

const { data, error, busy, run } = useRequest(signal =>
  listAdminUsers({ status: status.value, keyword: keyword.value, page: page.value, pageSize }, signal),
)

async function load() {
  const result = await run()
  if (result && !result.list.length && page.value > 1) {
    page.value = Math.max(1, Math.ceil(result.total / pageSize))
  }
}

watch([status, keyword], () => { page.value = 1 }, { flush: 'sync' })
watch([status, keyword, page], load, { immediate: true })

const sheet = ref(false)
const mode = ref('ban')
const targetUser = ref(null)
const reason = ref('')
const actionError = ref('')
const submitting = ref(false)
const quickReasons = {
  ban: ['多次发布违规广告引流', '恶意人身攻击/骚扰他人', '社区举报核实违规封禁'],
  unban: ['申诉通过，恢复账号正常使用', '误封解除'],
}

function openAction(row, nextMode) {
  targetUser.value = row
  mode.value = nextMode
  reason.value = ''
  actionError.value = ''
  sheet.value = true
}

async function submit() {
  if (submitting.value || !targetUser.value) return
  if (!reason.value.trim()) { actionError.value = '请填写操作理由。'; return }
  submitting.value = true
  actionError.value = ''
  try {
    if (mode.value === 'ban') {
      await banAdminUser(targetUser.value.id, reason.value.trim())
      notify(`已封禁用户 ${targetUser.value.nickname} 并撤销其在线会话`)
    } else {
      await unbanAdminUser(targetUser.value.id, reason.value.trim())
      notify(`已解除用户 ${targetUser.value.nickname} 的封禁`)
    }
    sheet.value = false
    await load()
  } catch (problem) {
    if (adminSession.token) actionError.value = describeError(problem)
  } finally {
    submitting.value = false
  }
}

function when(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}
</script>

<template>
  <div class="saas-section">
    <div class="saas-toolbar">
      <div class="field">
        <label for="user-status">账号状态</label>
        <AdminSelect id="user-status" v-model="status" :options="statusOptions" />
      </div>
      <form class="search-form" @submit.prevent="keyword = keywordInput.trim()">
        <div class="field">
          <label for="user-search">搜索用户</label>
          <input id="user-search" v-model="keywordInput" class="control" placeholder="输入昵称、邮箱或用户编号" />
        </div>
        <AppButton variant="secondary" type="submit">搜索</AppButton>
        <button v-if="keyword" type="button" class="text-button" @click="keywordInput = keyword = ''">清除</button>
      </form>
      <button type="button" class="icon-button refresh-btn" aria-label="刷新" :disabled="busy" @click="load">
        <AppIcon name="refresh" />
      </button>
    </div>

    <StatusPanel v-if="busy" loading title="正在读取用户列表" />
    <StatusPanel v-else-if="error" error title="用户列表加载失败" :message="error" retry @retry="load" />
    <StatusPanel v-else-if="!data?.list?.length" title="当前条件下暂无用户" />
    <template v-else>
      <div class="list-meta">
        <h2 class="saas-h2">社区用户管理</h2>
        <span class="saas-sub">共 {{ data.total }} 位用户 · 封禁将自动撤销该用户的在线登录会话</span>
      </div>
      <div class="saas-table-card">
        <ul class="saas-list">
          <li v-for="row in data.list" :key="row.id" class="saas-row">
            <div class="row-body">
              <div class="pill-row">
                <span class="pill" :class="row.status === 'banned' ? 'is-err' : 'is-ok'">
                  {{ row.status === 'banned' ? '已封禁' : '正常' }}
                </span>
                <span v-if="row.reportedCount > 0" class="pill is-warn">累计被举报 {{ row.reportedCount }} 次</span>
                <span class="muted-ts">注册于 {{ when(row.createdAt) }}</span>
              </div>
              <h3 class="row-title wrap">{{ row.nickname }} <small class="email-text">{{ row.email || '未绑定邮箱' }}</small></h3>
              <p class="row-stats">发帖 {{ row.postCount }} 篇 · 衣橱单品 {{ row.itemCount }} 件 · ID: {{ row.id }}</p>
              <p v-if="row.status === 'banned' && row.bannedReason" class="ban-note wrap">
                封禁原因：{{ row.bannedReason }}（{{ when(row.bannedAt) }}）
              </p>
            </div>
            <div class="row-actions">
              <AppButton v-if="row.status !== 'banned'" variant="danger" @click="openAction(row, 'ban')">封禁账号</AppButton>
              <AppButton v-else variant="primary" @click="openAction(row, 'unban')">解除封禁</AppButton>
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

    <AppSheet v-model="sheet" :title="mode === 'ban' ? '封禁用户账号' : '解除用户封禁'" :locked="submitting">
      <form v-if="targetUser" class="stack" @submit.prevent="submit">
        <p class="wrap"><strong>{{ targetUser.nickname }}</strong>（{{ targetUser.email || targetUser.id }}）</p>
        <p class="body-small muted">
          {{ mode === 'ban' ? '封禁后会立即吊销该用户在 auth_sessions 中的全部登录会话，并记录审计日志。' : '解封后该用户账号恢复为 active 状态，可重新登录。' }}
        </p>
        <div class="quick-chips">
          <button v-for="tpl in quickReasons[mode]" :key="tpl" type="button" class="chip-btn" @click="reason = tpl">
            {{ tpl }}
          </button>
        </div>
        <div class="field">
          <label for="user-action-reason">操作理由</label>
          <textarea id="user-action-reason" v-model="reason" class="control" rows="3" required maxlength="500" placeholder="填写封禁或解封依据" />
        </div>
        <p v-if="actionError" class="notice is-error wrap" role="alert">{{ actionError }}</p>
        <AppButton type="submit" class="full" :variant="mode === 'ban' ? 'danger' : 'primary'" :busy="submitting">
          {{ mode === 'ban' ? '确认封禁' : '确认解封' }}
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
.row-body { display: grid; gap: 5px; min-width: 0; flex: 1; }
.pill-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.pill { font-size: .72rem; font-weight: 600; padding: 3px 10px; border-radius: 999px; background: #f6f5f9; color: #4a3a47; }
.pill.is-ok { background: #ecfdf5; color: #047857; }
.pill.is-err { background: #fdf2f8; color: #be185d; }
.pill.is-warn { background: #f9e6f2; color: #9d174d; }
.muted-ts { font-size: .74rem; color: #9b8e99; }
.row-title { font-size: .98rem; font-weight: 700; color: #1f141d; margin: 0; }
.email-text { font-weight: 400; font-size: .82rem; color: #7a6e78; margin-left: 6px; }
.row-stats { font-size: .76rem; color: #7a6e78; }
.ban-note { font-size: .78rem; color: #be185d; background: #fdf2f8; padding: 8px 12px; border-radius: 10px; }
.row-actions { flex: none; }
.pager { display: flex; align-items: center; justify-content: center; gap: 12px; }
.quick-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip-btn { padding: 6px 12px; font-size: .76rem; border-radius: 999px; border: 0; background: #f6f5f9; color: #4a3a47; font-weight: 500; }
.chip-btn:hover { background: #f9e6f2; color: #9d174d; }
@media (max-width: 720px) {
  .saas-section { gap: 12px; }
  .saas-toolbar {
    display: grid; grid-template-columns: minmax(0, 1fr);
    padding: 12px 14px; gap: 10px; border-radius: 16px;
  }
  .saas-toolbar > .field { flex: none; }
  .search-form { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: end; gap: 8px; }
  .search-form > .text-button { grid-column: 1 / -1; justify-self: start; min-height: 28px; }
  .refresh-btn { display: none; }
  .saas-table-card { background: transparent; border: 0; box-shadow: none; overflow: visible; }
  .saas-list { display: grid; gap: 10px; }
  .saas-row {
    display: grid; gap: 12px; padding: 15px 16px;
    background: #fff; border: 1px solid rgba(38, 16, 34, .06);
    border-radius: 18px; box-shadow: 0 2px 12px rgba(38, 16, 34, .04);
  }
  .row-actions > .button { width: 100%; }
}
</style>
