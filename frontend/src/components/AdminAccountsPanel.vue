<script setup>
import { ref, watch } from 'vue'
import {
  adminSession,
  createAdmin,
  listAdmins,
  updateAdminStatus,
} from '../api/admin'
import { describeError } from '../api/http'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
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

const { data, error, busy, run } = useRequest(signal =>
  listAdmins({ status: statusFilter.value, role: roleFilter.value, page: page.value, pageSize }, signal),
)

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

watch(createSheet, open => {
  if (!open) newPassword.value = confirmPassword.value = ''
})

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

function when(value) {
  if (!value) return '从未登录'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}
</script>

<template>
  <div class="accounts-panel">
    <div class="admin-toolbar">
      <div class="field">
        <label for="admin-role-filter">管理员角色</label>
        <select id="admin-role-filter" v-model="roleFilter" class="control">
          <option value="">全部角色</option>
          <option v-for="(label, value) in roleLabels" :key="value" :value="value">{{ label }}</option>
        </select>
      </div>
      <div class="field">
        <label for="admin-status-filter">账号状态</label>
        <select id="admin-status-filter" v-model="statusFilter" class="control">
          <option value="">全部状态</option>
          <option v-for="(label, value) in statusLabels" :key="value" :value="value">{{ label }}</option>
        </select>
      </div>
      <div class="accounts-actions">
        <AppButton type="button" @click="openCreate">新增管理员</AppButton>
      </div>
      <button type="button" class="icon-button admin-refresh" aria-label="刷新列表" title="刷新列表" :disabled="busy" @click="load">
        <AppIcon name="refresh" />
      </button>
    </div>

    <p v-if="actionError && !statusSheet" class="notice is-error wrap accounts-notice" role="alert">{{ actionError }}</p>

    <StatusPanel v-if="busy" loading title="正在读取管理员列表" />
    <StatusPanel v-else-if="error" error title="管理员列表加载失败" :message="error" retry @retry="load" />
    <StatusPanel v-else-if="!data?.list?.length" title="当前条件下暂无管理员账号" />
    <template v-else>
      <div class="admin-list-head">
        <h2 class="section-title">管理员账号</h2>
        <span class="meta">共 {{ data.total }} 个</span>
      </div>
      <ul class="admin-list">
        <li v-for="row in data.list" :key="row.id" class="admin-row">
          <div class="admin-row-content">
            <div class="admin-row-meta">
              <span class="tag" :class="{ 'is-super': row.role === 'super_admin' }">{{ roleLabels[row.role] || '普通管理员' }}</span>
              <span class="tag" :class="{ 'is-disabled': row.status === 'disabled' }">{{ statusLabels[row.status] }}</span>
              <span v-if="row.isCurrent" class="tag is-current">当前登录</span>
            </div>
            <h3 class="admin-row-title wrap">{{ row.username }}</h3>
            <p class="meta wrap">
              创建时间：{{ when(row.createdAt) }}　最近登录：{{ when(row.lastLoginAt) }}
            </p>
          </div>
          <AppButton
            v-if="!row.isCurrent"
            variant="secondary"
            :busy="togglingId === row.id"
            :disabled="Boolean(togglingId)"
            @click="reviewStatus(row)"
          >
            {{ row.status === 'active' ? '停用账号' : '启用账号' }}
          </AppButton>
        </li>
      </ul>
      <nav v-if="data.total > pageSize" class="admin-pagination" aria-label="列表翻页">
        <button class="text-button" :disabled="page <= 1" @click="page--">上一页</button>
        <span class="meta">第 {{ page }} / {{ Math.ceil(data.total / pageSize) }} 页</span>
        <button class="text-button" :disabled="!data.hasMore" @click="page++">下一页</button>
      </nav>
    </template>

    <AppSheet v-model="createSheet" title="新增管理员" :locked="creating">
      <form class="stack" @submit.prevent="creatingPreview ? submitCreate() : reviewCreate()">
        <p class="body-small muted">普通管理员仅可审核举报和查看操作日志；超级管理员还可管理所有管理员账号。</p>
        <template v-if="!creatingPreview">
        <div class="field">
          <label for="new-admin-username">管理员用户名</label>
          <input id="new-admin-username" v-model="newUsername" class="control" required maxlength="64" :disabled="creating" placeholder="例如 reviewer_2">
        </div>
        <div class="field">
          <label for="new-admin-role">账号角色</label>
          <select id="new-admin-role" v-model="newRole" class="control" :disabled="creating">
            <option value="admin">普通管理员（仅审核举报与查看日志）</option>
            <option value="super_admin">超级管理员（含账号管理权限）</option>
          </select>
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
.admin-toolbar { display: flex; align-items: end; flex-wrap: wrap; gap: 12px; margin: 20px 0 28px; }
.admin-toolbar > .field { flex: 0 1 180px; }
.accounts-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.admin-refresh { margin-left: auto; }
.accounts-notice { margin-bottom: 16px; }
.admin-list-head, .admin-row-meta, .admin-pagination { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.admin-list-head { justify-content: space-between; margin: 0 0 12px; }
.admin-list { margin: 0; padding: 0; list-style: none; border: 1px solid var(--line); border-radius: var(--radius-panel); background: var(--white); }
.admin-row { display: flex; align-items: center; justify-content: space-between; gap: 24px; padding: 20px 24px; }
.admin-row + .admin-row { border-top: 1px solid var(--line); }
.admin-row-content { display: grid; min-width: 0; flex: 1; gap: 8px; }
.admin-row-title { font-size: 1.1rem; line-height: 1.45; }
.admin-row .button { flex: none; }
.admin-pagination { justify-content: center; margin-top: 16px; }
.tag.is-disabled { opacity: .65; }
.tag.is-super { background: var(--brand-pressed); color: var(--white); }
.tag.is-current { background: var(--brand); color: var(--white); }
.admin-account-confirm { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
@media (max-width: 600px) {
  .admin-toolbar > .field { flex: 1 1 120px; }
  .accounts-actions { flex: 1 1 100%; }
  .admin-row { display: grid; gap: 8px; padding: 16px; }
  .admin-row .button { justify-self: end; }
  .admin-account-confirm > .button { flex: 1 1 110px; }
}
</style>
