<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  adminSession,
  changeAdminPassword,
  clearAdminSession,
  decideReport,
  getAdminProfile,
  listActions,
  listAuditLogs,
  listReports,
  logoutAdmin,
  restoreAdminComment,
  restoreAdminPost,
} from '../api/admin'
import { describeError } from '../api/http'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import AdminAccountsPanel from '../components/AdminAccountsPanel.vue'
import AdminBrandLogo from '../components/AdminBrandLogo.vue'
import AdminContentPanel from '../components/AdminContentPanel.vue'
import AdminDashboardPanel from '../components/AdminDashboardPanel.vue'
import AdminOperationsPanel from '../components/AdminOperationsPanel.vue'
import AdminPostContent from '../components/AdminPostContent.vue'
import AdminSelect from '../components/AdminSelect.vue'
import AdminUsersPanel from '../components/AdminUsersPanel.vue'
import AppButton from '../components/AppButton.vue'
import AppIcon from '../components/AppIcon.vue'
import AppSheet from '../components/AppSheet.vue'
import StatusPanel from '../components/StatusPanel.vue'

const router = useRouter()
const route = useRoute()
const sidebarCollapsed = ref(false)
const mobileMenuSheet = ref(false)
const identity = useRequest(getAdminProfile)
const profile = identity.data
const isSuperAdmin = computed(() => profile.value?.role === 'super_admin')
const roleLabels = { super_admin: '超级管理员', admin: '普通管理员' }
const tab = computed(() => route.meta.adminSection || 'dashboard')

const sections = [
  { key: 'dashboard', label: '数据总览', mobileLabel: '总览', icon: 'grid', mobilePrimary: true },
  { key: 'reports', label: '举报审核', mobileLabel: '审核', icon: 'bell', mobilePrimary: true },
  { key: 'content', label: '内容管理', mobileLabel: '内容', icon: 'image', mobilePrimary: true },
  { key: 'users', label: '用户治理', mobileLabel: '用户', icon: 'user', mobilePrimary: true },
  { key: 'operations', label: '运营洞察', mobileLabel: '运营', icon: 'sparkle', mobilePrimary: false },
  { key: 'actions', label: '审计日志', mobileLabel: '日志', icon: 'filter', mobilePrimary: false },
  { key: 'accounts', label: '管理员账号', mobileLabel: '账号', icon: 'check', superOnly: true, mobilePrimary: false },
  { key: 'settings', label: '账号设置', mobileLabel: '设置', icon: 'settings', mobilePrimary: true },
]
const navigation = computed(() => sections.filter(s => !s.superOnly || isSuperAdmin.value))
const mobilePrimaryNav = computed(() => navigation.value.filter(s => ['dashboard', 'reports', 'content', 'users'].includes(s.key)))
const mobileMoreNav = computed(() => navigation.value.filter(s => !['dashboard', 'reports', 'content', 'users'].includes(s.key)))
const isMoreActive = computed(() => mobileMoreNav.value.some(s => s.key === tab.value))
const currentSection = computed(() => sections.find(s => s.key === tab.value) || sections[0])

function goMobileSection(key) {
  mobileMenuSheet.value = false
  router.push('/admin/' + key)
}

// 举报审核与日志状态
const status = ref('pending')
const type = ref('')
const logMode = ref('audit') // 'audit' | 'reports'
const auditActionType = ref('')
const auditKeywordInput = ref('')
const auditKeyword = ref('')
const reportId = computed(() => typeof route.query.reportId === 'string' ? route.query.reportId : '')
const search = ref(reportId.value)
const page = ref(1)
const pageSize = 10

const states = { pending: '待处理', resolved: '已处置', rejected: '已驳回/忽略' }
const kinds = { post: '帖子', comment: '评论', user: '用户' }
const auditTypeLabels = {
  resolve_report: '举报成立处置',
  reject_report: '驳回/忽略举报',
  hide_post: '主动下架帖子',
  restore_post: '恢复帖子公开',
  feature_post: '设为精选帖子',
  unfeature_post: '取消精选帖子',
  restore_comment: '恢复评论公开',
  ban_user: '封禁用户账号',
  unban_user: '解除用户封禁',
  add_featured_tag: '新增推荐话题',
  remove_featured_tag: '移除推荐话题',
  create_admin: '新增管理员',
  disable_admin: '停用管理员',
  enable_admin: '启用管理员',
  reset_admin_password: '重置管理员密码',
  change_own_password: '修改本人密码',
}

const statusOptions = Object.entries(states).map(([value, label]) => ({ value, label }))
const kindOptions = [
  { value: '', label: '全部类型' },
  ...Object.entries(kinds).map(([value, label]) => ({ value, label })),
]
const auditTypeOptions = [
  { value: '', label: '全部操作' },
  ...Object.entries(auditTypeLabels).map(([value, label]) => ({ value, label })),
]

const moderationByType = {
  post: {
    resolveOption: '下架帖子',
    rejectOption: '驳回举报',
    rejectVerb: '驳回',
    confirmResolveTitle: '确认下架帖子？',
    confirmResolveHint: '下架后，普通用户将无法查看这篇帖子。',
    confirmResolveBtn: '确认下架',
    confirmRejectTitle: '确认驳回举报？',
    confirmRejectHint: '驳回后保留帖子当前的展示状态。',
    confirmRejectBtn: '确认驳回',
    resolvedToast: '举报成立，帖子已下架',
    rejectedToast: '举报已驳回',
    resolvedState: '已下架',
    rejectedState: '已驳回',
    hiddenTarget: '已下架',
    resolveAction: '举报成立并下架帖子',
    rejectAction: '驳回帖子举报',
    quickReasons: ['广告引流/外部导流', '内容违规/不友善', '经核实未发现违规，予以驳回'],
  },
  comment: {
    resolveOption: '删除评论',
    rejectOption: '忽略举报',
    rejectVerb: '忽略',
    confirmResolveTitle: '确认删除评论？',
    confirmResolveHint: '删除后，普通用户将无法查看这条评论及引用内容。',
    confirmResolveBtn: '确认删除',
    confirmRejectTitle: '确认忽略举报？',
    confirmRejectHint: '忽略后保留评论当前的展示状态。',
    confirmRejectBtn: '确认忽略',
    resolvedToast: '举报成立，评论已删除',
    rejectedToast: '已忽略该条评论举报',
    resolvedState: '已删除',
    rejectedState: '已忽略',
    hiddenTarget: '已删除',
    resolveAction: '举报成立并删除评论',
    rejectAction: '忽略评论举报',
    quickReasons: ['人身攻击/恶意辱骂', '垃圾广告评论', '经核实未违规，忽略举报'],
  },
  user: {
    resolveOption: '封禁用户',
    rejectOption: '忽略举报',
    rejectVerb: '忽略',
    confirmResolveTitle: '确认封禁用户？',
    confirmResolveHint: '封禁后，该用户将无法继续登录或发布内容。',
    confirmResolveBtn: '确认封禁',
    confirmRejectTitle: '确认忽略举报？',
    confirmRejectHint: '忽略后保留该用户当前的状态。',
    confirmRejectBtn: '确认忽略',
    resolvedToast: '举报成立，用户已封禁',
    rejectedToast: '已忽略该条用户举报',
    resolvedState: '已封禁',
    rejectedState: '已忽略',
    hiddenTarget: '已封禁',
    resolveAction: '举报成立并封禁用户',
    rejectAction: '忽略用户举报',
    quickReasons: ['多次违规发布广告或骚扰他人', '经核实证据不足，忽略举报'],
  },
}

const moderationFor = targetType => moderationByType[targetType] || moderationByType.post
const reportStateLabel = (state, targetType) => {
  if (state === 'pending') return '待处理'
  const copy = moderationFor(targetType)
  if (state === 'resolved') return copy.resolvedState
  if (state === 'rejected') return copy.rejectedState
  return states[state] || state
}
const targetStateLabel = (state, targetType) => {
  if (state === 'normal' || state === 'active') return '正常'
  if (state === 'hidden' || state === 'banned') return moderationFor(targetType).hiddenTarget
  if (state === 'deleted') return '已删除'
  return ''
}
const actionLabel = row => {
  const copy = moderationFor(row?.targetType)
  if (row?.type === 'resolve_report') return copy.resolveAction
  if (row?.type === 'reject_report') return copy.rejectAction
  return auditTypeLabels[row?.actionType] || '管理操作'
}

const isQueue = computed(() => tab.value === 'reports')
const isLogs = computed(() => tab.value === 'actions')

const { data, error, busy, run } = useRequest(signal => {
  if (isQueue.value) {
    return listReports({ status: status.value, targetType: type.value, page: page.value, pageSize }, signal)
  }
  if (reportId.value || logMode.value === 'reports') {
    return listActions({ reportId: reportId.value, page: page.value, pageSize }, signal)
  }
  return listAuditLogs({ actionType: auditActionType.value, keyword: auditKeyword.value, page: page.value, pageSize }, signal)
})

async function load() {
  if (!profile.value || !(isQueue.value || isLogs.value)) return
  const result = await run()
  if (result && !result.list.length && page.value > 1) page.value = Math.max(1, Math.ceil(result.total / pageSize))
}

watch(reportId, value => {
  search.value = value
  if (value) logMode.value = 'reports'
}, { immediate: true })
watch([tab, status, type, reportId, logMode, auditActionType, auditKeyword], () => { page.value = 1 }, { flush: 'sync' })
watch([profile, tab, status, type, reportId, logMode, auditActionType, auditKeyword, page], load)
identity.run()

async function filterLogs(value) {
  const id = value.trim()
  if (id === reportId.value) { page.value = 1; await load(); return }
  await router.replace({ path: '/admin/actions', query: id ? { reportId: id } : {} })
}

// 导出当前日志 CSV
function exportLogsCsv() {
  const rows = data.value?.list || []
  if (!rows.length) { notify('当前没有可导出的记录'); return }
  const isReportMode = Boolean(reportId.value || logMode.value === 'reports')
  const headers = ['记录编号', '操作类型', '对象类型', '对象编号', '操作人', '详情/理由', '操作时间']
  const escape = v => `"${String(v ?? '').replace(/"/g, '""')}"`
  const lines = [headers.join(',')]
  for (const row of rows) {
    const typeText = isReportMode ? actionLabel(row) : (auditTypeLabels[row.actionType] || row.actionType)
    const detailText = row.detail?.reason || JSON.stringify(row.detail || {})
    lines.push([
      row.id, typeText, kinds[row.targetType] || row.targetType, row.targetId,
      row.adminUsername || row.adminId, detailText, row.createdAt,
    ].map(escape).join(','))
  }
  const blob = new Blob(['\ufeff' + lines.join('\n')], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `yida-admin-logs-${new Date().toISOString().slice(0, 10)}.csv`
  link.click()
  URL.revokeObjectURL(url)
  notify(`已导出 ${rows.length} 条日志 CSV`)
}

// 举报详情抽屉
const sheet = ref(false)
const chosen = ref(null)
const chosenCopy = computed(() => moderationFor(chosen.value?.targetType))
const decision = ref('')
const reason = ref('')
const resolveDuplicates = ref(true)
const decisionError = ref('')
const submitting = ref(false)
const decisionReview = ref(false)
const needsReadback = ref(false)
const restoring = ref(false)

function openReport(row) {
  chosen.value = row
  decision.value = reason.value = decisionError.value = ''
  resolveDuplicates.value = (row.duplicateCount || 1) > 1
  decisionReview.value = false
  needsReadback.value = false
  sheet.value = true
}

function showLog(id) {
  sheet.value = false
  router.push({ path: '/admin/actions', query: { reportId: id } })
}

function reviewDecision() {
  if (needsReadback.value) return
  if (!decision.value || !reason.value.trim()) { decisionError.value = '请选择处理结果并填写理由。'; return }
  decisionError.value = ''
  decisionReview.value = true
}

async function submit() {
  if (submitting.value || !decisionReview.value || !decision.value || !chosen.value) return
  if (!reason.value.trim()) { decisionError.value = '请填写处理理由。'; return }
  submitting.value = true
  decisionError.value = ''
  try {
    const batch = (chosen.value.duplicateCount || 1) > 1 && resolveDuplicates.value
    const result = await decideReport(chosen.value.id, decision.value, reason.value.trim(), batch)
    if (result?.id && ['resolved', 'rejected'].includes(result.status)) {
      const extra = result.affectedCount > 1 ? `（已联动归档同目标 ${result.affectedCount} 条举报）` : ''
      notify((result.status === 'resolved' ? chosenCopy.value.resolvedToast : chosenCopy.value.rejectedToast) + extra)
      showLog(result.id)
    } else {
      decisionReview.value = false
      needsReadback.value = true
      decisionError.value = '暂时无法确认处理结果，请先核对审核记录。'
    }
  } catch (problem) {
    if (problem.code === 40901) {
      notify('这条举报已被处理，列表已刷新')
      showLog(chosen.value.id)
    } else if (problem.code === 40401) {
      decisionError.value = `举报或目标内容已不存在，请刷新列表。若举报仍待处理，可以记录理由后${chosenCopy.value.rejectVerb}。`
      await load()
    } else if (adminSession.token) {
      decisionReview.value = false
      const uncertain = ['network', 'protocol'].includes(problem.kind) || problem.status >= 500
      needsReadback.value = uncertain
      decisionError.value = uncertain ? '暂时无法确认是否已处理，请先核对审核记录。' : describeError(problem)
    }
  } finally { submitting.value = false }
}

async function restoreTarget() {
  if (!chosen.value || restoring.value) return
  restoring.value = true
  decisionError.value = ''
  try {
    if (chosen.value.targetType === 'post') {
      await restoreAdminPost(chosen.value.targetId, '复核撤销下架，恢复公开')
      notify('已撤销下架，帖子恢复公开')
    } else if (chosen.value.targetType === 'comment') {
      await restoreAdminComment(chosen.value.targetId, '复核撤销删除，恢复评论')
      notify('已恢复该评论公开展示')
    }
    sheet.value = false
    await load()
  } catch (problem) {
    if (adminSession.token) decisionError.value = describeError(problem)
  } finally {
    restoring.value = false
  }
}

// 退出与改密
const leaving = ref(false)
const logoutError = ref('')
async function signOut() {
  leaving.value = true
  logoutError.value = ''
  try {
    await logoutAdmin()
    await router.replace('/admin/login')
  } catch (problem) { if (adminSession.token) logoutError.value = describeError(problem) }
  finally { leaving.value = false }
}

const passwordSheet = ref(false)
const oldPassword = ref('')
const nextPassword = ref('')
const nextPasswordConfirm = ref('')
const passwordError = ref('')
const changingPassword = ref(false)
const passwordReview = ref(false)

function openPasswordSheet() {
  oldPassword.value = nextPassword.value = nextPasswordConfirm.value = passwordError.value = ''
  passwordReview.value = false
  passwordSheet.value = true
}

function reviewPassword() {
  if (!oldPassword.value) { passwordError.value = '请输入当前密码。'; return }
  if (Array.from(nextPassword.value).length < 8) { passwordError.value = '新密码至少需要 8 位字符。'; return }
  if (nextPassword.value !== nextPasswordConfirm.value) { passwordError.value = '两次输入的新密码不一致。'; return }
  if (oldPassword.value === nextPassword.value) { passwordError.value = '新密码不能与原密码相同。'; return }
  passwordError.value = ''
  passwordReview.value = true
}

async function submitPassword() {
  if (changingPassword.value || !passwordReview.value) return
  changingPassword.value = true
  passwordError.value = ''
  try {
    await changeAdminPassword(oldPassword.value, nextPassword.value)
    passwordSheet.value = false
    clearAdminSession(false)
    notify('密码已修改，请使用新密码重新登录')
    await router.replace('/admin/login')
  } catch (problem) {
    passwordReview.value = false
    if (adminSession.token) passwordError.value = describeError(problem)
  } finally {
    changingPassword.value = false
  }
}

watch(passwordSheet, open => {
  if (!open) oldPassword.value = nextPassword.value = nextPasswordConfirm.value = ''
})

function when(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}
</script>

<template>
  <div class="yida-console" :class="{ 'is-collapsed': sidebarCollapsed }">
    <!-- 桌面端悬浮白色侧边栏（对齐衣搭最新设计语言：圆角白卡 + 深梅紫选中圆标 + 樱花粉点缀） -->
    <aside v-if="profile" class="yida-sidebar" aria-label="管理端导航">
      <div class="sidebar-top">
        <div class="sidebar-brand">
          <AdminBrandLogo :compact="sidebarCollapsed" />
        </div>
        <nav class="sidebar-nav">
          <RouterLink
            v-for="entry in navigation"
            :key="entry.key"
            :to="'/admin/' + entry.key"
            class="sidebar-link"
            :title="entry.label"
            :aria-current="entry.key === tab ? 'page' : undefined"
          >
            <span class="nav-icon-circle"><AppIcon :name="entry.icon" /></span>
            <span v-if="!sidebarCollapsed" class="nav-label">{{ entry.label }}</span>
          </RouterLink>
        </nav>
      </div>
      <div class="sidebar-foot">
        <div v-if="!sidebarCollapsed" class="sidebar-user">
          <span class="sidebar-avatar">{{ (Array.from(String(profile.username || 'A'))[0] || 'A').toUpperCase() }}</span>
          <div class="min-w-0">
            <strong class="truncate">{{ profile.username }}</strong>
            <small>{{ roleLabels[profile.role] || '管理员' }}</small>
          </div>
        </div>
        <button type="button" class="collapse-btn" @click="sidebarCollapsed = !sidebarCollapsed">
          <AppIcon :name="sidebarCollapsed ? 'next' : 'back'" />
          <span v-if="!sidebarCollapsed">收起侧栏</span>
        </button>
        <button type="button" class="sidebar-logout" :disabled="leaving" @click="signOut">
          {{ sidebarCollapsed ? '退出' : '退出管理端' }}
        </button>
      </div>
    </aside>

    <!-- 右侧主工作区 -->
    <div class="saas-main">
      <header class="saas-topbar">
        <div class="topbar-left">
          <AdminBrandLogo compact class="mobile-topbar-logo" />
          <h1 class="topbar-title">{{ currentSection.label }}</h1>
          <span class="breadcrumb">YIDA 运营管理工作台</span>
        </div>
        <div v-if="profile" class="topbar-right">
          <span class="role-pill desktop-role" :class="{ 'is-super': isSuperAdmin }">
            {{ profile.username }} · {{ roleLabels[profile.role] || '管理员' }}
          </span>
          <button type="button" class="mobile-profile-btn" @click="mobileMenuSheet = true">
            <span class="mobile-avatar" :class="{ 'is-super': isSuperAdmin }">
              {{ (Array.from(String(profile.username || 'A'))[0] || 'A').toUpperCase() }}
            </span>
            <span>{{ isSuperAdmin ? '超管' : '管理' }}</span>
          </button>
        </div>
      </header>

      <div class="saas-content">
        <p v-if="logoutError" class="notice is-error wrap" role="alert">{{ logoutError }}</p>

        <StatusPanel v-if="identity.busy.value" loading title="正在核对管理员身份" />
        <StatusPanel v-else-if="!profile" error retry title="暂时无法读取管理员身份"
          :message="identity.error.value" @retry="identity.run" />
        <StatusPanel v-else-if="tab === 'accounts' && !isSuperAdmin" title="需要超级管理员权限"
          message="当前账号为普通管理员，无法管理管理员账号。">
          <RouterLink to="/admin/dashboard" class="button secondary">返回数据总览</RouterLink>
        </StatusPanel>

        <!-- 模块 1：数据总览 -->
        <AdminDashboardPanel v-else-if="tab === 'dashboard'" />
        <!-- 模块 2：主动内容巡查 -->
        <AdminContentPanel v-else-if="tab === 'content'" />
        <!-- 模块 3：用户治理 -->
        <AdminUsersPanel v-else-if="tab === 'users'" />
        <!-- 模块 4：衣搭业务运营 -->
        <AdminOperationsPanel v-else-if="tab === 'operations'" />
        <!-- 模块 5：管理员账号管理 -->
        <AdminAccountsPanel v-else-if="tab === 'accounts'" />

        <!-- 账号设置 -->
        <section v-else-if="tab === 'settings'" class="settings-grid" aria-labelledby="admin-settings-heading">
          <article class="saas-card stack">
            <div class="settings-head">
              <div class="settings-avatar" :class="{ 'is-super': isSuperAdmin }">
                {{ (Array.from(String(profile.username || 'A'))[0] || 'A').toUpperCase() }}
              </div>
              <div>
                <h2 id="admin-settings-heading" class="card-h2">{{ profile.username }}</h2>
                <span class="role-pill" :class="{ 'is-super': isSuperAdmin }">{{ roleLabels[profile.role] || '管理员' }}</span>
              </div>
            </div>
            <dl class="settings-dl">
              <div><dt>账号编号</dt><dd class="wrap">{{ profile.id }}</dd></div>
              <div><dt>角色权限</dt><dd>{{ roleLabels[profile.role] || '管理员' }}</dd></div>
              <div v-if="profile.lastLoginAt"><dt>最近登录</dt><dd>{{ when(profile.lastLoginAt) }}</dd></div>
              <div v-if="profile.createdAt"><dt>创建时间</dt><dd>{{ when(profile.createdAt) }}</dd></div>
            </dl>
          </article>
          <article class="saas-card stack">
            <h2 class="card-h2">安全与会话管理</h2>
            <p class="saas-sub">
              {{ isSuperAdmin
                ? '当前为超级管理员，拥有全部 5 大管理模块权限。'
                : '当前为普通管理员，可执行总览查看、内容审核、用户治理与运营洞察。' }}
            </p>
            <div class="security-box">
              <div>
                <strong>登录密码</strong>
                <p class="saas-sub">修改密码后将立即吊销当前会话，需用新密码重新登录。</p>
              </div>
              <AppButton variant="secondary" @click="openPasswordSheet">修改密码</AppButton>
            </div>
          </article>
        </section>

        <!-- 举报审核 & 审计日志 -->
        <template v-else>
          <div class="saas-toolbar" :class="{ 'is-log-toolbar': !isQueue }">
            <template v-if="isQueue">
              <div class="field">
                <label for="report-status">处理状态</label>
                <AdminSelect id="report-status" v-model="status" :options="statusOptions" />
              </div>
              <div class="field">
                <label for="report-kind">举报对象</label>
                <AdminSelect id="report-kind" v-model="type" :options="kindOptions" />
              </div>
              <button type="button" class="icon-button refresh-btn" aria-label="刷新列表" :disabled="busy" @click="load">
                <AppIcon name="refresh" />
              </button>
            </template>
            <template v-else>
              <div class="log-toolbar-top">
                <div class="log-mode-switch">
                  <button type="button" :class="{ active: logMode === 'audit' && !reportId }" @click="logMode = 'audit'; if (reportId) filterLogs('')">全量审计日志</button>
                  <button type="button" :class="{ active: logMode === 'reports' || Boolean(reportId) }" @click="logMode = 'reports'">举报处置明细</button>
                </div>
                <div class="log-toolbar-actions">
                  <AppButton variant="secondary" @click="exportLogsCsv">导出 CSV</AppButton>
                  <button type="button" class="icon-button refresh-btn" aria-label="刷新列表" :disabled="busy" @click="load">
                    <AppIcon name="refresh" />
                  </button>
                </div>
              </div>
              <div v-if="logMode === 'audit' && !reportId" class="log-toolbar-filters">
                <div class="field log-type-field">
                  <label for="audit-type">操作类型</label>
                  <AdminSelect id="audit-type" v-model="auditActionType" :options="auditTypeOptions" />
                </div>
                <form class="search-form log-search-form" @submit.prevent="auditKeyword = auditKeywordInput.trim()">
                  <div class="field">
                    <label for="audit-kw">关键词</label>
                    <input id="audit-kw" v-model="auditKeywordInput" class="control" placeholder="操作人 / 对象编号 / 理由">
                  </div>
                  <AppButton variant="secondary" type="submit">筛选</AppButton>
                  <button v-if="auditKeyword" type="button" class="text-button clear-btn" @click="auditKeywordInput = auditKeyword = ''">清除</button>
                </form>
              </div>
              <form v-else class="log-toolbar-filters" @submit.prevent="filterLogs(search)">
                <div class="field log-id-field">
                  <label for="log-search">按举报编号查询</label>
                  <input id="log-search" v-model="search" class="control" placeholder="输入举报编号">
                </div>
                <AppButton variant="secondary" type="submit">查询</AppButton>
                <button v-if="reportId" type="button" class="text-button clear-btn" @click="filterLogs('')">清除</button>
              </form>
            </template>
          </div>

          <StatusPanel v-if="busy" loading title="正在读取数据" />
          <StatusPanel v-else-if="error" error title="加载失败" :message="error" retry @retry="load" />
          <StatusPanel v-else-if="!data?.list?.length" :title="isQueue ? '当前条件下暂无举报' : '暂无匹配的操作记录'" />
          <template v-else>
            <div class="list-head">
              <h2 class="card-h2">{{ isQueue ? states[status] + '举报' : (logMode === 'audit' && !reportId ? '全链路管理审计日志' : '举报处置记录') }}</h2>
              <span class="saas-sub">共 {{ data.total }} 条</span>
            </div>

            <div class="saas-table-card">
              <ul v-if="isQueue" class="saas-list">
                <li v-for="row in data.list" :key="row.id" class="saas-row">
                  <div class="row-body">
                    <div class="pill-row">
                      <span class="pill">{{ kinds[row.targetType] || row.targetType }}</span>
                      <span class="pill" :class="row.status === 'pending' ? 'is-warn' : row.status === 'resolved' ? 'is-ok' : ''">{{ reportStateLabel(row.status, row.targetType) }}</span>
                      <span v-if="row.status === 'pending' && row.duplicateCount > 1" class="pill is-err">同目标 {{ row.duplicateCount }} 条待审</span>
                      <time class="muted-ts" :datetime="row.createdAt">{{ when(row.createdAt) }}</time>
                    </div>
                    <h3 class="row-title wrap">{{ row.targetText || (row.targetStatus ? '无文字内容' : '原内容已删除') }}</h3>
                    <p class="row-reason wrap">举报理由：{{ row.reason }} · 举报人：{{ row.reporterNickname || row.reporterId }}</p>
                  </div>
                  <AppButton variant="secondary" @click="openReport(row)">
                    {{ row.status === 'pending' ? '查看并处理' : '查看详情' }}<AppIcon name="next" />
                  </AppButton>
                </li>
              </ul>

              <ul v-else class="saas-list">
                <li v-for="row in data.list" :key="row.id" class="saas-row">
                  <div class="row-body">
                    <div class="pill-row">
                      <span class="pill">{{ kinds[row.targetType] || row.targetType }}</span>
                      <span class="pill is-blue">{{ row.adminUsername || row.adminId }}</span>
                      <time class="muted-ts" :datetime="row.createdAt">{{ when(row.createdAt) }}</time>
                    </div>
                    <h3 class="row-title">{{ actionLabel(row) }}</h3>
                    <p v-if="row.detail?.reason" class="row-desc wrap">操作理由：{{ row.detail.reason }}</p>
                    <div v-if="row.detail" class="pill-row">
                      <span v-if="states[row.detail.reportBefore] && states[row.detail.reportAfter]" class="pill">
                        举报 · {{ reportStateLabel(row.detail.reportBefore, row.targetType) }} → {{ reportStateLabel(row.detail.reportAfter, row.targetType) }}
                      </span>
                      <span v-if="targetStateLabel(row.detail.targetBefore, row.targetType) && targetStateLabel(row.detail.targetAfter, row.targetType)" class="pill">
                        对象 · {{ targetStateLabel(row.detail.targetBefore, row.targetType) }} → {{ targetStateLabel(row.detail.targetAfter, row.targetType) }}
                      </span>
                    </div>
                    <p class="row-ids">对象编号：{{ row.targetId }}<template v-if="row.reportId || row.detail?.reportId"> · 举报编号：{{ row.reportId || row.detail?.reportId }}</template></p>
                  </div>
                </li>
              </ul>
            </div>

            <nav v-if="data.total > pageSize" class="pager" aria-label="列表翻页">
              <button class="text-button" :disabled="page <= 1" @click="page--">上一页</button>
              <span class="saas-sub">第 {{ page }} / {{ Math.ceil(data.total / pageSize) }} 页</span>
              <button class="text-button" :disabled="!data.hasMore" @click="page++">下一页</button>
            </nav>
          </template>
        </template>
      </div>
    </div>

    <!-- 举报详情抽屉 -->
    <AppSheet v-model="sheet" title="举报详情" :locked="submitting">
      <div v-if="chosen" class="stack admin-detail">
        <div class="pill-row">
          <span class="pill">{{ kinds[chosen.targetType] || chosen.targetType }}</span>
          <span class="pill is-warn">{{ reportStateLabel(chosen.status, chosen.targetType) }}</span>
          <span class="muted-ts">{{ when(chosen.createdAt) }}</span>
        </div>
        <AdminPostContent v-if="sheet && chosen.targetType === 'post' && chosen.targetStatus && chosen.targetStatus !== 'deleted'"
          :key="chosen.id" :report-id="chosen.id" :excerpt="chosen.targetText" />
        <div v-else>
          <h3 class="subhead">{{ chosen.targetType === 'comment' ? '被举报的评论' : chosen.targetType === 'user' ? '被举报的用户' : '被举报的内容' }}</h3>
          <p class="admin-excerpt wrap">{{ chosen.targetText || (chosen.targetStatus ? '无文字内容' : '原内容已删除') }}</p>
        </div>
        <div><h3 class="subhead">举报理由</h3><p class="body-small wrap">{{ chosen.reason }}</p></div>
        <p class="row-ids">举报编号：{{ chosen.id }} · 举报人：{{ chosen.reporterNickname || chosen.reporterId }}</p>

        <form v-if="chosen.status === 'pending'" class="stack" @submit.prevent="decisionReview ? submit() : reviewDecision()">
          <fieldset v-if="!decisionReview" class="admin-options" :disabled="submitting || needsReadback">
            <legend class="subhead">处理结果</legend>
            <label :class="{ 'is-selected': decision === 'resolve', 'is-disabled': !chosen.targetStatus || chosen.targetStatus === 'deleted' }">
              <input v-model="decision" name="review-result" type="radio" value="resolve" required :disabled="!chosen.targetStatus || chosen.targetStatus === 'deleted'"> {{ chosenCopy.resolveOption }}
            </label>
            <label :class="{ 'is-selected': decision === 'reject' }">
              <input v-model="decision" name="review-result" type="radio" value="reject" required> {{ chosenCopy.rejectOption }}
            </label>
          </fieldset>

          <template v-if="!decisionReview">
            <label v-if="(chosen.duplicateCount || 1) > 1" class="dup-check">
              <input v-model="resolveDuplicates" type="checkbox">
              <span>联动处置同一目标的全部 {{ chosen.duplicateCount }} 条待审举报</span>
            </label>
            <div class="quick-chips">
              <button v-for="tpl in chosenCopy.quickReasons" :key="tpl" type="button" class="chip-btn" @click="reason = tpl">{{ tpl }}</button>
            </div>
            <div class="field">
              <label for="review-reason">处理理由</label>
              <textarea id="review-reason" v-model="reason" class="control" required maxlength="500" rows="3" :disabled="submitting || needsReadback" placeholder="填写本次处理的依据" />
            </div>
          </template>
          <div v-else class="notice review-confirmation">
            <strong>{{ decision === 'resolve' ? chosenCopy.confirmResolveTitle : chosenCopy.confirmRejectTitle }}</strong>
            <p>{{ decision === 'resolve' ? chosenCopy.confirmResolveHint : chosenCopy.confirmRejectHint }}</p>
            <p class="wrap review-reason">{{ reason.trim() }}</p>
          </div>
          <p v-if="decisionError" class="notice is-error wrap" role="alert">{{ decisionError }}</p>
          <AppButton v-if="needsReadback" variant="secondary" @click="showLog(chosen.id)">核对审核记录</AppButton>
          <div v-else class="admin-confirm-actions">
            <AppButton v-if="decisionReview" variant="secondary" :disabled="submitting" @click="decisionReview = false">返回修改</AppButton>
            <AppButton type="submit" :variant="decisionReview && decision === 'resolve' ? 'danger' : 'primary'" :busy="submitting" :disabled="!decision || !reason.trim()">
              {{ decisionReview ? (decision === 'resolve' ? chosenCopy.confirmResolveBtn : chosenCopy.confirmRejectBtn) : '核对处理决定' }}
            </AppButton>
          </div>
        </form>
        <div v-else class="resolved-actions">
          <AppButton variant="secondary" @click="showLog(chosen.id)">查看处置日志</AppButton>
          <AppButton
            v-if="chosen.targetStatus === 'hidden' && (chosen.targetType === 'post' || chosen.targetType === 'comment')"
            variant="primary"
            :busy="restoring"
            @click="restoreTarget"
          >
            撤销处置并恢复公开
          </AppButton>
        </div>
      </div>
    </AppSheet>

    <!-- 修改密码抽屉 -->
    <AppSheet v-model="passwordSheet" title="修改我的密码" :locked="changingPassword">
      <form class="stack" @submit.prevent="passwordReview ? submitPassword() : reviewPassword()">
        <p class="body-small muted">修改成功后会撤销当前登录会话，需要使用新密码重新登录。</p>
        <template v-if="!passwordReview">
          <div class="field">
            <label for="old-admin-password">当前密码</label>
            <input id="old-admin-password" v-model="oldPassword" class="control" type="password" autocomplete="current-password" required maxlength="256" :disabled="changingPassword" placeholder="输入当前密码">
          </div>
          <div class="field">
            <label for="next-admin-password">新密码（至少 8 位）</label>
            <input id="next-admin-password" v-model="nextPassword" class="control" type="password" autocomplete="new-password" required minlength="8" maxlength="256" :disabled="changingPassword" placeholder="输入新密码">
          </div>
          <div class="field">
            <label for="next-admin-password-confirm">确认新密码</label>
            <input id="next-admin-password-confirm" v-model="nextPasswordConfirm" class="control" type="password" autocomplete="new-password" required minlength="8" maxlength="256" :disabled="changingPassword" placeholder="再次输入新密码">
          </div>
        </template>
        <p v-else class="notice">确认修改当前管理员的密码？</p>
        <p v-if="passwordError" class="notice is-error wrap" role="alert">{{ passwordError }}</p>
        <div class="admin-confirm-actions">
          <AppButton v-if="passwordReview" variant="secondary" :disabled="changingPassword" @click="passwordReview = false">返回修改</AppButton>
          <AppButton type="submit" :busy="changingPassword">{{ passwordReview ? '确认修改' : '下一步' }}</AppButton>
        </div>
      </form>
    </AppSheet>

    <!-- 手机端「更多功能」原生菜单抽屉 -->
    <AppSheet v-model="mobileMenuSheet" title="更多管理功能">
      <div v-if="profile" class="mobile-more-sheet">
        <div class="mobile-more-user">
          <span class="sidebar-avatar">{{ (Array.from(String(profile.username || 'A'))[0] || 'A').toUpperCase() }}</span>
          <div>
            <strong>{{ profile.username }}</strong>
            <small>{{ roleLabels[profile.role] || '管理员' }} · YIDA 管理台</small>
          </div>
        </div>
        <div class="mobile-more-grid">
          <button
            v-for="entry in mobileMoreNav"
            :key="'more-' + entry.key"
            type="button"
            class="mobile-more-card"
            :class="{ 'is-active': entry.key === tab }"
            @click="goMobileSection(entry.key)"
          >
            <span class="mobile-more-icon"><AppIcon :name="entry.icon" /></span>
            <span>{{ entry.label }}</span>
          </button>
        </div>
        <button type="button" class="mobile-more-logout" :disabled="leaving" @click="mobileMenuSheet = false; signOut()">
          退出管理端登录
        </button>
      </div>
    </AppSheet>

    <!-- 手机端原生底部 TabBar（4 核心项 + 更多抽屉） -->
    <nav v-if="profile" class="admin-mobile-nav" aria-label="移动端管理导航">
      <RouterLink
        v-for="entry in mobilePrimaryNav"
        :key="'mob-' + entry.key"
        :to="'/admin/' + entry.key"
        class="admin-mobile-tab"
        :aria-current="entry.key === tab ? 'page' : undefined"
      >
        <span class="mob-tab-icon"><AppIcon :name="entry.icon" /></span>
        <span>{{ entry.mobileLabel }}</span>
      </RouterLink>
      <button
        type="button"
        class="admin-mobile-tab"
        :aria-current="isMoreActive ? 'page' : undefined"
        @click="mobileMenuSheet = true"
      >
        <span class="mob-tab-icon"><AppIcon name="settings" /></span>
        <span>更多</span>
      </button>
    </nav>
  </div>
</template>

<style scoped>
/* 对齐衣搭新版全站视觉：柔雾浅紫灰底 #F6F5F9 + 悬浮纯白圆角侧栏 + 深梅紫 #261022 + 樱花粉 #F9E6F2 / #D9327A */
.yida-console {
  display: grid;
  grid-template-columns: 232px minmax(0, 1fr);
  gap: 20px;
  padding: 16px 24px 16px 16px;
  min-height: 100vh;
  background: #f6f5f9;
  color: #1f141d;
  transition: grid-template-columns .2s ease;
}
.yida-console.is-collapsed {
  grid-template-columns: 84px minmax(0, 1fr);
}

.yida-sidebar {
  position: sticky;
  top: 16px;
  height: calc(100vh - 32px);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 22px 14px 16px;
  background: #fff;
  color: #1f141d;
  border-radius: 24px;
  border: 1px solid rgba(38, 16, 34, .05);
  box-shadow: 0 6px 24px rgba(38, 16, 34, .04);
  overflow-y: auto;
}
.sidebar-brand { display: flex; align-items: center; justify-content: center; gap: 6px; padding: 2px 6px 20px; }
.yida-wordmark { display: inline-flex; align-items: flex-start; gap: 2px; }
.wordmark-text { font-size: 1.45rem; font-weight: 900; letter-spacing: .03em; color: #261022; line-height: 1; }
.wordmark-star { color: #d9327a; font-size: .8rem; line-height: 1; margin-top: -2px; }
.brand-tag { font-size: .7rem; font-weight: 600; padding: 2px 8px; border-radius: 999px; background: #f9e6f2; color: #9d174d; }

.sidebar-nav { display: grid; gap: 6px; }
.sidebar-link {
  display: flex; align-items: center; gap: 10px;
  padding: 6px 10px; border-radius: 999px;
  font-size: .9rem; font-weight: 500; color: #3f2d3c;
  border: 1px solid transparent;
  transition: background .15s, border-color .15s, color .15s;
}
.yida-console.is-collapsed .sidebar-link { justify-content: center; padding: 6px; }
.nav-icon-circle {
  width: 34px; height: 34px; border-radius: 50%; flex: none;
  display: grid; place-items: center;
  color: #3f2d3c; background: transparent;
  transition: background .15s, color .15s;
}
.nav-icon-circle .icon { width: 18px; height: 18px; }
.sidebar-link:hover { background: #f9f6fb; color: #261022; }
.sidebar-link[aria-current=page] {
  background: #fff;
  border-color: rgba(157, 23, 77, .28);
  color: #261022;
  font-weight: 700;
  box-shadow: 0 2px 10px rgba(38, 16, 34, .05);
}
.sidebar-link[aria-current=page] .nav-icon-circle {
  background: #261022;
  color: #fff;
}

.sidebar-foot { padding-top: 14px; border-top: 1px solid #f2eff5; display: grid; gap: 8px; }
.sidebar-user { display: flex; align-items: center; gap: 10px; padding: 6px 8px; border-radius: 14px; background: #f6f5f9; }
.sidebar-avatar { width: 32px; height: 32px; border-radius: 50%; display: flex; align-items: center; justify-content: center; line-height: 1; padding: 0; background: #261022; color: #fff; font-weight: 700; font-size: .82rem; flex: none; }
.sidebar-user strong { display: block; font-size: .84rem; color: #1f141d; }
.sidebar-user small { display: block; font-size: .72rem; color: #7a6e78; }
.collapse-btn {
  width: 100%; display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  padding: 8px 12px; border-radius: 999px;
  border: 1px solid rgba(157, 23, 77, .28); background: #fff;
  color: #3f2d3c; font-size: .8rem; font-weight: 600;
}
.collapse-btn .icon { width: 15px; height: 15px; }
.collapse-btn:hover { background: #f9e6f2; color: #261022; }
.sidebar-logout {
  width: 100%; padding: 8px 12px; border-radius: 999px;
  border: 0; background: #f6f5f9; color: #7a6e78; font-size: .8rem; font-weight: 600;
}
.sidebar-logout:hover { background: #fdf2f8; color: #be185d; }

.saas-main { min-width: 0; display: flex; flex-direction: column; }
.saas-topbar {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 8px 4px 18px;
}
.topbar-left { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.topbar-title { font-size: 1.45rem; font-weight: 800; color: #1f141d; margin: 0; letter-spacing: -.01em; }
.breadcrumb { font-size: .82rem; color: #7a6e78; font-weight: 500; }
.topbar-right { display: flex; align-items: center; gap: 10px; }
.role-pill { font-size: .78rem; font-weight: 600; padding: 6px 14px; border-radius: 999px; background: #f9e6f2; color: #9d174d; }
.role-pill.is-super { background: #261022; color: #fff; }
.topbar-signout { display: none; border: 1px solid rgba(38, 16, 34, .16); background: #fff; color: #261022; border-radius: 999px; padding: 6px 14px; font-size: .78rem; font-weight: 600; }

.mobile-subnav { display: none; }
.saas-content { width: 100%; max-width: 1200px; margin: 0 auto; padding: 0 4px 48px; display: grid; gap: 18px; }

.saas-toolbar {
  display: flex; align-items: end; flex-wrap: wrap; gap: 12px;
  padding: 16px 20px; background: #fff;
  border: 1px solid rgba(38, 16, 34, .06); border-radius: 20px;
  box-shadow: 0 4px 20px rgba(38, 16, 34, .03);
}
.saas-toolbar.is-log-toolbar { display: grid; gap: 14px; align-items: stretch; }
.log-toolbar-top { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.log-toolbar-actions { display: flex; align-items: center; gap: 8px; }
.log-toolbar-filters { display: flex; align-items: flex-end; gap: 12px; flex-wrap: wrap; }
.log-type-field { flex: 0 0 190px; }
.log-id-field { flex: 1 1 280px; }
.log-search-form { flex: 1 1 320px; display: flex; align-items: flex-end; gap: 10px; }
.log-search-form > .field { flex: 1; min-width: 0; }
.clear-btn { height: 42px; min-height: 42px; }
.log-toolbar-actions .refresh-btn { margin-left: 0; width: 42px; height: 42px; min-width: 42px; min-height: 42px; }
.saas-toolbar > .field { flex: 0 1 180px; }
.search-form { display: flex; align-items: flex-end; gap: 10px; flex: 1 1 240px; }
.search-form > .field { flex: 1; }
.refresh-btn { margin-left: auto; border-radius: 50%; background: #f6f5f9; width: 42px; height: 42px; min-width: 42px; min-height: 42px; }
.refresh-btn:hover { background: #f9e6f2; color: #261022; }

.log-mode-switch { display: inline-flex; padding: 4px; border-radius: 999px; background: #f6f5f9; align-self: center; }
.log-mode-switch button { padding: 8px 16px; border-radius: 999px; border: 0; background: transparent; font-size: .82rem; font-weight: 600; color: #7a6e78; }
.log-mode-switch button.active { background: #261022; color: #fff; }

.list-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; padding: 0 4px; }
.card-h2 { font-size: 1.05rem; font-weight: 700; color: #1f141d; margin: 0; }
.saas-sub { font-size: .8rem; color: #7a6e78; margin: 0; }

.saas-table-card {
  background: #fff; border: 1px solid rgba(38, 16, 34, .06);
  border-radius: 20px; overflow: hidden;
  box-shadow: 0 4px 20px rgba(38, 16, 34, .03);
}
.saas-list { list-style: none; margin: 0; padding: 0; }
.saas-row { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 18px 22px; border-bottom: 1px solid #f4f1f7; transition: background .15s; }
.saas-row:last-child { border-bottom: 0; }
.saas-row:hover { background: #fbf9fc; }
.row-body { display: grid; gap: 6px; min-width: 0; flex: 1; }
.pill-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.pill { font-size: .73rem; font-weight: 600; padding: 3px 10px; border-radius: 999px; background: #f6f5f9; color: #4a3a47; }
.pill.is-ok { background: #ecfdf5; color: #047857; }
.pill.is-warn { background: #fff7ed; color: #c2410c; }
.pill.is-err { background: #fdf2f8; color: #be185d; }
.pill.is-blue { background: #f9e6f2; color: #9d174d; }
.muted-ts { font-size: .74rem; color: #9b8e99; }
.row-title { font-size: .98rem; font-weight: 700; color: #1f141d; margin: 0; }
.row-reason { font-size: .82rem; color: #be185d; margin: 0; }
.row-desc { font-size: .84rem; color: #5b4d58; margin: 0; }
.row-ids { font-size: .74rem; color: #9b8e99; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; margin: 0; }
.pager { display: flex; align-items: center; justify-content: center; gap: 12px; }

.settings-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }
.saas-card {
  background: #fff; border: 1px solid rgba(38, 16, 34, .06);
  border-radius: 20px; padding: 24px;
  box-shadow: 0 4px 20px rgba(38, 16, 34, .03);
}
.settings-head { display: flex; align-items: center; gap: 14px; }
.settings-avatar { width: 50px; height: 50px; border-radius: 50%; display: flex; align-items: center; justify-content: center; line-height: 1; padding: 0; font-weight: 700; font-size: 1.15rem; background: #f9e6f2; color: #9d174d; flex: none; }
.settings-avatar.is-super { background: #261022; color: #fff; }
.settings-dl { display: grid; gap: 10px; padding: 14px 16px; border-radius: 14px; background: #f6f5f9; margin: 0; }
.settings-dl > div { display: flex; justify-content: space-between; gap: 12px; font-size: .85rem; }
.settings-dl dt { color: #7a6e78; }
.settings-dl dd { margin: 0; font-weight: 600; color: #1f141d; text-align: right; }
.security-box { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 16px; border-radius: 14px; background: #f6f5f9; flex-wrap: wrap; }

.admin-excerpt { background: #f6f5f9; border-radius: 14px; padding: 14px; white-space: pre-wrap; }
.admin-options { margin: 0; padding: 0; border: 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.admin-options label { display: flex; gap: 8px; align-items: center; min-height: 46px; padding: 0 14px; border: 1px solid #e7e1eb; border-radius: 14px; background: #fff; font-weight: 500; }
.admin-options label.is-selected { border-color: #261022; background: #f9e6f2; color: #261022; font-weight: 700; }
.admin-options label.is-disabled { opacity: .5; }
.dup-check { display: flex; align-items: center; gap: 8px; font-size: .84rem; color: #1f141d; padding: 10px 14px; border-radius: 12px; background: #f9e6f2; }
.quick-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip-btn { padding: 6px 12px; font-size: .78rem; border-radius: 999px; border: 0; background: #f6f5f9; color: #4a3a47; font-weight: 500; }
.chip-btn:hover { background: #f9e6f2; color: #9d174d; }
.admin-confirm-actions, .resolved-actions { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
.review-confirmation { display: grid; gap: 5px; }
.review-reason { white-space: pre-wrap; }
.admin-mobile-nav { display: none; }

/* 统一按钮与表单控件为衣搭胶囊风格，彻底移除 TDesign ::after 方形边框 */
.yida-console :deep(.brand-button.t-button) {
  border-radius: 999px !important;
  min-height: 42px;
  height: 42px;
  padding-inline: 18px;
  font-size: .86rem;
  font-weight: 600;
  border-width: 1px;
  border-style: solid;
  box-shadow: none;
}
.yida-console :deep(.brand-button.t-button::after),
.yida-console :deep(.t-button::after) {
  display: none !important;
  border: 0 !important;
}
.yida-console :deep(.brand-button.t-button.primary) { background: #261022; border-color: #261022; color: #fff; }
.yida-console :deep(.brand-button.t-button.primary:hover) { background: #3b1935; border-color: #3b1935; }
.yida-console :deep(.brand-button.t-button.secondary) { border-color: rgba(38, 16, 34, .16); color: #261022; background: #fff; }
.yida-console :deep(.brand-button.t-button.secondary:hover) { background: #f9e6f2; border-color: rgba(217, 50, 122, .32); }
.yida-console :deep(.brand-button.t-button.danger) { background: #be185d; border-color: #be185d; color: #fff; }
.yida-console :deep(.brand-button.t-button.danger:hover) { background: #9d174d; border-color: #9d174d; }
.yida-console :deep(.control) {
  height: 42px;
  border-radius: 12px;
  border-color: transparent;
  background: #f6f5f9;
  color: #2c1e2a;
  font-size: .86rem;
  font-weight: 400;
}
.yida-console :deep(.control::placeholder) { color: #9b8e99; }
.yida-console :deep(textarea.control) { height: auto; }
.yida-console :deep(.control:focus) { background: #fff; border-color: rgba(217, 50, 122, .5); outline: none; box-shadow: 0 0 0 3px rgba(217, 50, 122, .12); }
.yida-console :deep(.field) { display: grid; gap: 6px; margin: 0; }
.yida-console :deep(.field label) { font-size: .76rem; font-weight: 500; color: #7a6e78; letter-spacing: .02em; line-height: 1.2; }

.mobile-topbar-logo { display: none; }
.mobile-profile-btn { display: none; }
.mobile-more-sheet { display: grid; gap: 16px; }
.mobile-more-user { display: flex; align-items: center; gap: 12px; padding: 12px 14px; border-radius: 16px; background: #f6f5f9; }
.mobile-more-user strong { display: block; font-size: .92rem; color: #1f141d; }
.mobile-more-user small { display: block; font-size: .75rem; color: #7a6e78; }
.mobile-more-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.mobile-more-card {
  display: flex; align-items: center; gap: 10px; padding: 14px 14px;
  border-radius: 16px; border: 1px solid rgba(38, 16, 34, .08); background: #fff;
  color: #1f141d; font-size: .88rem; font-weight: 600; text-align: left;
}
.mobile-more-card.is-active { border-color: #261022; background: #f9e6f2; color: #261022; }
.mobile-more-icon { width: 34px; height: 34px; border-radius: 50%; flex: none; display: grid; place-items: center; background: #f6f5f9; color: #261022; }
.mobile-more-card.is-active .mobile-more-icon { background: #261022; color: #fff; }
.mobile-more-icon .icon { width: 17px; height: 17px; }
.mobile-more-logout {
  width: 100%; padding: 12px; border-radius: 999px; border: 0;
  background: #fdf2f8; color: #be185d; font-size: .88rem; font-weight: 600;
}

@media (max-width: 900px) {
  .yida-console, .yida-console.is-collapsed { grid-template-columns: minmax(0, 1fr); padding: 0; gap: 0; }
  .yida-sidebar { display: none; }
  .saas-topbar {
    position: sticky; top: 0; z-index: 8;
    padding: 10px 16px; min-height: 56px;
    background: rgba(255, 255, 255, .92);
    backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px);
    border-bottom: 1px solid rgba(38, 16, 34, .06);
  }
  .topbar-left { align-items: center; gap: 8px; }
  .mobile-topbar-logo { display: inline-flex; }
  .topbar-title { font-size: 1.08rem; font-weight: 700; }
  .breadcrumb, .desktop-role { display: none; }
  .mobile-profile-btn {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 4px 10px 4px 4px; border-radius: 999px;
    border: 1px solid rgba(38, 16, 34, .1); background: #fff;
    font-size: .76rem; font-weight: 600; color: #261022;
  }
  .mobile-avatar {
    width: 24px; height: 24px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center; line-height: 1; padding: 0;
    background: #f9e6f2; color: #9d174d; font-size: .72rem; font-weight: 700;
  }
  .mobile-avatar.is-super { background: #261022; color: #fff; }
  .saas-content { padding: 14px 14px calc(92px + var(--safe-bottom)); gap: 14px; }
  .settings-grid { grid-template-columns: minmax(0, 1fr); gap: 12px; }
  .admin-mobile-nav {
    position: fixed; inset: auto 0 0 0; z-index: 10;
    display: grid; grid-template-columns: repeat(5, minmax(0, 1fr));
    padding: 6px 8px calc(6px + var(--safe-bottom));
    border-top: 1px solid rgba(38, 16, 34, .06);
    background: rgba(255, 255, 255, .96);
    backdrop-filter: blur(14px); -webkit-backdrop-filter: blur(14px);
    box-shadow: 0 -4px 20px rgba(38, 16, 34, .04);
  }
  .admin-mobile-tab {
    display: grid; justify-items: center; align-content: center; gap: 3px;
    padding: 4px 2px; border: 0; background: transparent;
    color: #7a6e78; font-size: .68rem; font-weight: 600;
  }
  .mob-tab-icon {
    width: 32px; height: 28px; border-radius: 999px;
    display: grid; place-items: center; transition: background .15s, color .15s;
  }
  .mob-tab-icon .icon { width: 18px; height: 18px; }
  .admin-mobile-tab[aria-current=page] { color: #261022; font-weight: 700; }
  .admin-mobile-tab[aria-current=page] .mob-tab-icon { background: #261022; color: #fff; }
}
@media (max-width: 640px) {
  .yida-console :deep(.button) { min-height: 40px; padding: 0 14px; font-size: .84rem; }
  .yida-console :deep(.control) { height: 40px; font-size: .85rem; }
  .yida-console :deep(.field label) { font-size: .74rem; color: #7a6e78; }
  .saas-toolbar {
    display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
    padding: 12px 14px; gap: 10px; border-radius: 16px;
  }
  .saas-toolbar.is-log-toolbar { grid-template-columns: minmax(0, 1fr); }
  .log-toolbar-top { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; }
  .log-toolbar-actions { display: grid; grid-template-columns: minmax(0, 1fr); }
  .log-toolbar-filters { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; }
  .log-type-field, .log-id-field { flex: none; }
  .log-search-form { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: end; gap: 8px; }
  .saas-toolbar > .field { flex: none; min-width: 0; }
  .log-mode-switch { grid-column: 1 / -1; display: grid; grid-template-columns: 1fr 1fr; width: 100%; }
  .search-form { grid-column: 1 / -1; display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: end; gap: 8px; }
  .search-form > .text-button { grid-column: 1 / -1; justify-self: start; min-height: 28px; }
  .saas-toolbar > .button { grid-column: 1 / -1; width: 100%; }
  .refresh-btn { display: none; }
  .saas-table-card { background: transparent; border: 0; box-shadow: none; overflow: visible; }
  .saas-list { display: grid; gap: 10px; }
  .saas-row {
    display: grid; gap: 12px; padding: 15px 16px;
    background: #fff; border: 1px solid rgba(38, 16, 34, .06);
    border-radius: 18px; box-shadow: 0 2px 12px rgba(38, 16, 34, .04);
  }
  .saas-row > .button { width: 100%; }
  .saas-card { padding: 18px 16px; border-radius: 18px; }
  .admin-options { grid-template-columns: minmax(0, 1fr); }
}
</style>
