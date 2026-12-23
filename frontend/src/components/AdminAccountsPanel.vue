<script setup>
import { computed, ref, watch } from 'vue'
import {
  adminSession,
  createAdmin,
  listAdmins,
  resetAdminPassword,
  updateAdminStatus,
} from '../api/admin'
import { describeError } from '../api/http'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import AdminSelect from './AdminSelect.vue'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppSheet from './AppSheet.vue'
import StatusPanel from './StatusPanel.vue'

const statusFilter = ref('')
const roleFilter = ref('')
const page = ref(1)
const pageSize = 10
const statusLabels = { active: '启用中', disabled: '已停用' }
const roleLabels = { super_admin: '超级管理员', admin: '普通管理员' }
const roleFilterOptions = [
  { value: '', label: '全部角色' },
  ...Object.entries(roleLabels).map(([value, label]) => ({ value, label })),
]
const statusFilterOptions = [
  { value: '', label: '全部状态' },
  ...Object.entries(statusLabels).map(([value, label]) => ({ value, label })),
]
const newRoleOptions = [
  { value: 'admin', label: '普通管理员' },
  { value: 'super_admin', label: '超级管理员' },
]
const roleSummaries = {
  super_admin: '拥有全平台总览、内容审核、用户治理、业务运营及管理员账号管理权限',
  admin: '拥有平台总览、内容审核、用户治理、业务运营及个人密码修改权限',
}

const { data, error, busy, run } = useRequest(signal =>
  listAdmins({ status: statusFilter.value, role: roleFilter.value, page: page.value, pageSize }, signal),
)

const accounts = computed(() => data.value?.list || [])
const stats = computed(() => {
  const rows = accounts.value
  return {
    total: data.value?.total ?? rows.length,
    superCount: rows.filter(row => row.role === 'super_admin').length,
    activeCount: rows.filter(row => row.status === 'active').length,
    disabledCount: rows.filter(row => row.status === 'disabled').length,
  }
})

async function load() {
  const result = await run()
  if (result && !result.list.length && page.value > 1) {
    page.value = Math.max(1, Math.ceil(result.total / pageSize))
  }
}

watch([statusFilter, roleFilter], () => { page.value = 1 }, { flush: 'sync' })
watch([statusFilter, roleFilter, page], load, { immediate: true })

// 新增管理员
const createSheet = ref(false)
const newUsername = ref('')
const newRole = ref('admin')
const newPassword = ref('')
const confirmPassword = ref('')
const createError = ref('')
const creating = ref(false)
const creatingPreview = ref(false)

function openCreate() {
  newUsername.value = newPassword.value = confirmPassword.value = createError.value = ''
  newRole.value = 'admin'
  creatingPreview.value = false
  createSheet.value = true
}

function reviewCreate() {
  const username = newUsername.value.trim()
  if (!username) { createError.value = '请输入管理员用户名。'; return }
  if (Array.from(newPassword.value).length < 8) { createError.value = '初始密码至少需要 8 位字符。'; return }
  if (newPassword.value !== confirmPassword.value) { createError.value = '两次输入的密码不一致。'; return }
  createError.value = ''
  creatingPreview.value = true
}

async function submitCreate() {
  if (creating.value || !creatingPreview.value) return
  creating.value = true
  createError.value = ''
  try {
    const created = await createAdmin(newUsername.value.trim(), newPassword.value, newRole.value)
    createSheet.value = false
    if (created?.username) notify(`${roleLabels[created.role] || '管理员'} ${created.username} 已创建`)
    await load()
  } catch (problem) {
    creatingPreview.value = false
    if (adminSession.token) createError.value = describeError(problem)
  } finally {
    creating.value = false
  }
}

// 启用/停用管理员
const togglingId = ref('')
const actionError = ref('')
const statusSheet = ref(false)
const selectedAccount = ref(null)
const nextStatus = ref('')

// 重置密码
const resetSheet = ref(false)
const resetTarget = ref(null)
const resetPasswordVal = ref('')
const resetPasswordConfirm = ref('')
const resetError = ref('')
const resetting = ref(false)

watch(createSheet, open => {
  if (!open) newPassword.value = confirmPassword.value = ''
})
watch(resetSheet, open => {
  if (!open) resetPasswordVal.value = resetPasswordConfirm.value = ''
})

function openReset(row) {
  if (row.isCurrent) return
  resetTarget.value = row
  resetPasswordVal.value = resetPasswordConfirm.value = resetError.value = ''
  resetSheet.value = true
}

async function submitReset() {
  if (resetting.value || !resetTarget.value) return
  if (Array.from(resetPasswordVal.value).length < 8) { resetError.value = '新密码至少需要 8 位字符。'; return }
  if (resetPasswordVal.value !== resetPasswordConfirm.value) { resetError.value = '两次输入的密码不一致。'; return }
  resetting.value = true
  resetError.value = ''
  try {
    await resetAdminPassword(resetTarget.value.id, resetPasswordVal.value)
    resetSheet.value = false
    notify(`已重置 ${resetTarget.value.username} 的密码并踢下其旧会话`)
  } catch (problem) {
    if (adminSession.token) resetError.value = describeError(problem)
  } finally {
    resetting.value = false
  }
}

function reviewStatus(row) {
  if (togglingId.value || row.isCurrent) return
  selectedAccount.value = row
  nextStatus.value = row.status === 'active' ? 'disabled' : 'active'
  actionError.value = ''
  statusSheet.value = true
}

async function toggleStatus() {
  const row = selectedAccount.value
  if (!statusSheet.value || !row) return
  if (togglingId.value || row.isCurrent) return
  togglingId.value = row.id
  actionError.value = ''
  try {
    const result = await updateAdminStatus(row.id, nextStatus.value)
    statusSheet.value = false
    if (result?.status === nextStatus.value) notify(result.status === 'disabled' ? `已停用管理员 ${row.username}` : `已启用管理员 ${row.username}`)
    await load()
  } catch (problem) {
    if (adminSession.token) actionError.value = describeError(problem)
    if (['network', 'protocol'].includes(problem.kind) || problem.status >= 500) {
      statusSheet.value = false
      await load()
    }
  } finally {
    togglingId.value = ''
  }
}

function initials(username) {
  const text = String(username || 'A').trim()
  return (Array.from(text)[0] || 'A').toUpperCase()
}

function when(value) {
  if (!value) return '从未登录'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}
</script>

<template>
  <div class="accounts-panel stack">
    <section class="account-summary" aria-label="管理员概览">
      <article class="summary-card">
        <span class="kpi-label">管理员总数</span>
        <strong class="summary-value">{{ stats.total }}</strong>
        <p class="kpi-meta">超级管理员 {{ stats.superCount }} 位</p>
      </article>
      <article class="summary-card">
        <span class="kpi-label">启用中账号</span>
        <strong class="summary-value is-success">{{ stats.activeCount }}</strong>
        <p class="kpi-meta">本页可正常登录处理审核</p>
      </article>
      <article class="summary-card">
        <span class="kpi-label">已停用账号</span>
        <strong class="summary-value is-danger">{{ stats.disabledCount }}</strong>
        <p class="kpi-meta">停用后在线会话立即失效</p>
      </article>
    </section>

    <div class="admin-toolbar-card">
      <div class="admin-toolbar-filters">
        <div class="field">
          <label for="admin-role-filter">管理员角色</label>
          <AdminSelect id="admin-role-filter" v-model="roleFilter" :options="roleFilterOptions" />
        </div>
        <div class="field">
          <label for="admin-status-filter">账号状态</label>
          <AdminSelect id="admin-status-filter" v-model="statusFilter" :options="statusFilterOptions" />
        </div>
      </div>
      <div class="accounts-actions">
        <AppButton type="button" @click="openCreate">+ 新增管理员</AppButton>
        <button type="button" class="icon-button admin-refresh" aria-label="刷新列表" title="刷新列表" :disabled="busy" @click="load">
          <AppIcon name="refresh" />
        </button>
      </div>
    </div>

    <p v-if="actionError && !statusSheet" class="notice is-error wrap accounts-notice" role="alert">{{ actionError }}</p>

    <StatusPanel v-if="busy" loading title="正在读取管理员列表" />
    <StatusPanel v-else-if="error" error title="管理员列表加载失败" :message="error" retry @retry="load" />
    <StatusPanel v-else-if="!accounts.length" title="当前条件下暂无管理员账号" />
    <template v-else>
      <ul class="account-grid" :class="{ 'is-single': accounts.length === 1 }">
        <li v-for="row in accounts" :key="row.id" class="account-card" :class="{ 'is-disabled-card': row.status === 'disabled' }">
          <div class="account-card-head">
            <div class="admin-member-avatar" :class="{ 'is-super': row.role === 'super_admin' }" aria-hidden="true">
              {{ initials(row.username) }}
            </div>
            <div class="account-heading">
              <div class="account-name-row">
                <h3 class="account-name wrap">{{ row.username }}</h3>
                <span v-if="row.isCurrent" class="pill is-blue">当前登录</span>
              </div>
              <div class="admin-row-meta">
                <span class="pill" :class="{ 'is-super': row.role === 'super_admin' }">{{ roleLabels[row.role] || '普通管理员' }}</span>
                <span class="pill" :class="row.status === 'active' ? 'is-active' : 'is-disabled'">{{ statusLabels[row.status] }}</span>
              </div>
            </div>
          </div>

          <p class="account-scope">{{ roleSummaries[row.role] || roleSummaries.admin }}</p>

          <dl class="account-meta-grid">
            <div>
              <dt>创建时间</dt>
              <dd>{{ when(row.createdAt) }}</dd>
            </div>
            <div>
              <dt>最近登录</dt>
              <dd>{{ when(row.lastLoginAt) }}</dd>
            </div>
          </dl>

          <div class="account-card-foot">
            <span class="account-id wrap">{{ row.id }}</span>
            <div v-if="!row.isCurrent" class="card-foot-btns">
              <AppButton variant="secondary" @click="openReset(row)">重置密码</AppButton>
              <AppButton
                :variant="row.status === 'active' ? 'danger' : 'primary'"
                :busy="togglingId === row.id"
                :disabled="Boolean(togglingId)"
                @click="reviewStatus(row)"
              >
                {{ row.status === 'active' ? '停用' : '启用' }}
              </AppButton>
            </div>
            <span v-else class="kpi-meta">当前会话不可停用</span>
          </div>
        </li>
      </ul>
      <nav v-if="data.total > pageSize" class="admin-pagination" aria-label="列表翻页">
        <button class="text-button" :disabled="page <= 1" @click="page--">上一页</button>
        <span class="kpi-meta">第 {{ page }} / {{ Math.ceil(data.total / pageSize) }} 页</span>
        <button class="text-button" :disabled="!data.hasMore" @click="page++">下一页</button>
      </nav>
    </template>

    <AppSheet v-model="createSheet" title="新增管理员" :locked="creating">
      <form class="stack" @submit.prevent="creatingPreview ? submitCreate() : reviewCreate()">
        <p class="body-small muted">普通管理员可审核举报、巡查内容和治理用户；超级管理员额外拥有管理员账号管理权限。</p>
        <template v-if="!creatingPreview">
          <div class="field">
            <label for="new-admin-username">管理员用户名</label>
            <input id="new-admin-username" v-model="newUsername" class="control" required maxlength="64" :disabled="creating" placeholder="例如 reviewer_2">
          </div>
          <div class="field">
            <label for="new-admin-role">账号角色</label>
            <AdminSelect id="new-admin-role" v-model="newRole" :options="newRoleOptions" :disabled="creating" />
          </div>
          <div class="field">
            <label for="new-admin-password">初始密码（至少 8 位）</label>
            <input id="new-admin-password" v-model="newPassword" class="control" type="password" autocomplete="new-password" required minlength="8" maxlength="256" :disabled="creating" placeholder="输入初始密码">
          </div>
          <div class="field">
            <label for="new-admin-password-confirm">确认密码</label>
            <input id="new-admin-password-confirm" v-model="confirmPassword" class="control" type="password" autocomplete="new-password" required minlength="8" maxlength="256" :disabled="creating" placeholder="再次输入初始密码">
          </div>
        </template>
        <p v-else class="notice wrap">创建「{{ newUsername.trim() }}」并授予{{ roleLabels[newRole] }}权限？</p>
        <p v-if="createError" class="notice is-error wrap" role="alert">{{ createError }}</p>
        <div class="admin-account-confirm">
          <AppButton v-if="creatingPreview" variant="secondary" :disabled="creating" @click="creatingPreview = false">返回修改</AppButton>
          <AppButton type="submit" :busy="creating">{{ creatingPreview ? '确认创建' : '下一步' }}</AppButton>
        </div>
      </form>
    </AppSheet>

    <AppSheet v-model="resetSheet" title="重置管理员密码" :locked="resetting">
      <form v-if="resetTarget" class="stack" @submit.prevent="submitReset">
        <p class="wrap">为 <strong>{{ resetTarget.username }}</strong> 设置临时新密码，提交后其现有会话将立即下线。</p>
        <div class="field">
          <label for="reset-admin-pw">新密码（至少 8 位）</label>
          <input id="reset-admin-pw" v-model="resetPasswordVal" class="control" type="password" autocomplete="new-password" required minlength="8" maxlength="256" placeholder="输入临时新密码">
        </div>
        <div class="field">
          <label for="reset-admin-pw2">确认新密码</label>
          <input id="reset-admin-pw2" v-model="resetPasswordConfirm" class="control" type="password" autocomplete="new-password" required minlength="8" maxlength="256" placeholder="再次输入新密码">
        </div>
        <p v-if="resetError" class="notice is-error wrap" role="alert">{{ resetError }}</p>
        <AppButton type="submit" class="full" :busy="resetting">确认重置密码</AppButton>
      </form>
    </AppSheet>

    <AppSheet v-model="statusSheet" :title="nextStatus === 'disabled' ? '停用管理员' : '启用管理员'" :locked="!!togglingId">
      <div v-if="selectedAccount" class="stack">
        <p class="wrap"><strong>{{ selectedAccount.username }}</strong> · {{ roleLabels[selectedAccount.role] }}</p>
        <p class="body-small">{{ nextStatus === 'disabled' ? '停用后，该账号无法继续登录或使用管理端。' : '启用后，该账号可重新登录，并按原角色使用管理端。' }}</p>
        <p v-if="actionError" class="notice is-error wrap" role="alert">{{ actionError }}</p>
        <div class="admin-account-confirm">
          <AppButton variant="secondary" :disabled="!!togglingId" @click="statusSheet = false">取消</AppButton>
          <AppButton :variant="nextStatus === 'disabled' ? 'danger' : 'primary'" :busy="!!togglingId" @click="toggleStatus">
            {{ nextStatus === 'disabled' ? '确认停用' : '确认启用' }}
          </AppButton>
        </div>
      </div>
    </AppSheet>
  </div>
</template>

<style scoped>
.accounts-panel { gap: 16px; }
.account-summary { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.summary-card {
  display: grid; gap: 6px; padding: 18px 22px;
  border: 1px solid rgba(38, 16, 34, .06); border-radius: 20px; background: #fff;
  box-shadow: 0 4px 20px rgba(38, 16, 34, .03);
}
.kpi-label { font-size: .78rem; font-weight: 600; color: #7a6e78; }
.kpi-meta { font-size: .76rem; color: #7a6e78; }
.summary-value { font-size: 1.8rem; line-height: 1.1; font-weight: 800; color: #261022; font-variant-numeric: tabular-nums; }
.summary-value.is-success { color: #047857; }
.summary-value.is-danger { color: #be185d; }

.admin-toolbar-card {
  display: flex; align-items: end; justify-content: space-between; flex-wrap: wrap; gap: 12px;
  padding: 16px 20px; border: 1px solid rgba(38, 16, 34, .06); border-radius: 20px; background: #fff;
  box-shadow: 0 4px 20px rgba(38, 16, 34, .03);
}
.admin-toolbar-filters { display: flex; flex-wrap: wrap; gap: 12px; flex: 1 1 300px; }
.admin-toolbar-filters > .field { flex: 1 1 150px; max-width: 210px; }
.accounts-actions { display: flex; align-items: center; gap: 8px; }
.admin-refresh { border-radius: 50%; background: #f6f5f9; }
.accounts-notice { margin: 0; }

.account-grid { margin: 0; padding: 0; list-style: none; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.account-grid.is-single { grid-template-columns: minmax(0, 1fr); }
.account-card {
  display: grid; gap: 14px; padding: 22px;
  border: 1px solid rgba(38, 16, 34, .06); border-radius: 20px; background: #fff;
  box-shadow: 0 4px 20px rgba(38, 16, 34, .03);
  transition: border-color .15s, box-shadow .15s;
}
.account-card:hover { border-color: rgba(217, 50, 122, .28); box-shadow: 0 8px 24px rgba(38, 16, 34, .06); }
.account-card.is-disabled-card { background: #faf8fb; }

.account-card-head { display: flex; align-items: center; gap: 12px; }
.admin-member-avatar {
  width: 46px; height: 46px; flex: 0 0 46px;
  margin: 0; padding: 0; border: 0; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  line-height: 1; text-align: center;
  font-weight: 700; font-size: 1.05rem;
  font-family: ui-sans-serif, system-ui, -apple-system, sans-serif;
  background: #f9e6f2; color: #9d174d;
}
.admin-member-avatar.is-super { background: #261022; color: #fff; }
.account-heading { display: grid; gap: 4px; min-width: 0; flex: 1; }
.account-name-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.account-name { font-size: 1.05rem; font-weight: 700; color: #1f141d; margin: 0; }
.admin-row-meta { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.account-scope { font-size: .8rem; color: #7a6e78; margin: 0; }

.account-meta-grid { margin: 0; padding: 12px 14px; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px 14px; border-radius: 14px; background: #f6f5f9; }
.account-meta-grid dt { font-size: .72rem; color: #7a6e78; }
.account-meta-grid dd { margin: 2px 0 0; font-size: .82rem; color: #1f141d; font-weight: 500; }

.account-card-foot { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding-top: 12px; border-top: 1px solid #f4f1f7; flex-wrap: wrap; }
.account-id { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .74rem; color: #9b8e99; }
.card-foot-btns { display: flex; gap: 8px; }
.admin-pagination { display: flex; align-items: center; justify-content: center; gap: 12px; }

.pill { font-size: .72rem; font-weight: 600; padding: 3px 10px; border-radius: 999px; background: #f6f5f9; color: #4a3a47; }
.pill.is-active { background: #ecfdf5; color: #047857; }
.pill.is-disabled { background: #fdf2f8; color: #be185d; }
.pill.is-super { background: #261022; color: #fff; }
.pill.is-blue { background: #f9e6f2; color: #9d174d; }
.admin-account-confirm { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }

@media (max-width: 780px) {
  .account-grid { grid-template-columns: minmax(0, 1fr); gap: 12px; }
  .account-summary { gap: 8px; }
  .summary-card { padding: 12px 8px; text-align: center; border-radius: 16px; gap: 4px; }
  .summary-card .kpi-label { font-size: .7rem; }
  .summary-card .kpi-meta { display: none; }
  .summary-value { font-size: 1.3rem; }
}
@media (max-width: 640px) {
  .accounts-panel { gap: 12px; }
  .admin-toolbar-card { padding: 12px 14px; border-radius: 16px; gap: 10px; }
  .admin-toolbar-filters { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; flex: 1 1 100%; }
  .admin-toolbar-filters > .field { max-width: none; }
  .accounts-actions { width: 100%; }
  .accounts-actions > .button { flex: 1; }
  .admin-refresh { display: none; }
  .account-card { padding: 16px; border-radius: 18px; gap: 12px; }
  .account-meta-grid { padding: 10px 12px; border-radius: 12px; }
  .card-foot-btns { width: 100%; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
