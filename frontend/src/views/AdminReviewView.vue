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
  listReports,
  logoutAdmin,
} from '../api/admin'
import { describeError } from '../api/http'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import AdminAccountsPanel from '../components/AdminAccountsPanel.vue'
import AdminPostContent from '../components/AdminPostContent.vue'
import AppIcon from '../components/AppIcon.vue'
import AppButton from '../components/AppButton.vue'
import AppSheet from '../components/AppSheet.vue'
import StatusPanel from '../components/StatusPanel.vue'

const router = useRouter()
const route = useRoute()
const identity = useRequest(getAdminProfile)
const profile = identity.data
const isSuperAdmin = computed(() => profile.value?.role === 'super_admin')
const roleLabels = { super_admin: '超级管理员', admin: '普通管理员' }
const tab = computed(() => route.meta.adminSection)
const sections = [
  { key: 'reports', label: '举报审核', icon: 'flag' },
  { key: 'actions', label: '审核记录', icon: 'grid' },
  { key: 'accounts', label: '管理员账号', icon: 'user', superOnly: true },
  { key: 'settings', label: '账号设置', icon: 'settings' },
]
const navigation = computed(() => sections.filter(section => !section.superOnly || isSuperAdmin.value))
const title = computed(() => sections.find(section => section.key === tab.value)?.label)
const status = ref('pending')
const type = ref('')
const reportId = computed(() => typeof route.query.reportId === 'string' ? route.query.reportId : '')
const search = ref(reportId.value)
const page = ref(1)
const pageSize = 10
const states = { pending: '待处理', resolved: '已下架', rejected: '已驳回' }
const kinds = { post: '帖子', comment: '评论' }
const targetStates = { normal: '正常展示', hidden: '已下架', deleted: '已删除' }
const actionLabels = { resolve_report: '举报成立并下架', reject_report: '驳回举报' }
const isQueue = computed(() => tab.value === 'reports')
const isLogs = computed(() => tab.value === 'actions')
const isAccounts = computed(() => tab.value === 'accounts')
const { data, error, busy, run } = useRequest(signal => isQueue.value
  ? listReports({ status: status.value, targetType: type.value, page: page.value, pageSize }, signal)
  : listActions({ reportId: reportId.value, page: page.value, pageSize }, signal))

async function load() {
  if (!profile.value || !(isQueue.value || isLogs.value)) return
  const result = await run()
  if (result && !result.list.length && page.value > 1) page.value = Math.max(1, Math.ceil(result.total / pageSize))
}

watch([tab, status, type, reportId], () => { page.value = 1 }, { flush: 'sync' })
watch([profile, tab, status, type, reportId, page], load)
watch(reportId, value => { search.value = value })
identity.run()

async function filterLogs(value) {
  const id = value.trim()
  if (id === reportId.value) { page.value = 1; await load(); return }
  await router.replace({ path: '/admin/actions', query: id ? { reportId: id } : {} })
}

const sheet = ref(false)
const chosen = ref(null)
const decision = ref('')
const reason = ref('')
const decisionError = ref('')
const submitting = ref(false)
const decisionReview = ref(false)
const needsReadback = ref(false)
const leaving = ref(false)
const logoutError = ref('')

function openReport(row) {
  chosen.value = row
  decision.value = reason.value = decisionError.value = ''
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
    const result = await decideReport(chosen.value.id, decision.value, reason.value.trim())
    if (result?.id && ['resolved', 'rejected'].includes(result.status)) {
      notify(result.status === 'resolved' ? '举报成立，内容已下架' : '举报已驳回')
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
      decisionError.value = '举报或目标内容已不存在，请刷新列表。若举报仍待处理，可以记录理由后驳回。'
      await load()
    } else if (adminSession.token) {
      decisionReview.value = false
      const uncertain = ['network', 'protocol'].includes(problem.kind) || problem.status >= 500
      needsReadback.value = uncertain
      decisionError.value = uncertain ? '暂时无法确认是否已处理，请先核对审核记录。' : describeError(problem)
    }
  } finally { submitting.value = false }
}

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
  <section class="screen admin-desk">
    <div class="admin-heading">
      <div class="admin-title-group">
        <div><p class="meta admin-workspace">衣搭管理工作台</p><h1 class="display">{{ title }}</h1></div>
        <p v-if="profile" class="admin-identity wrap">
          <AppIcon name="user" /><span><strong>{{ profile.username }}</strong><small class="meta">{{ roleLabels[profile.role] || '管理员' }}</small></span>
        </p>
      </div>
      <div class="admin-head-actions">
        <AppButton variant="secondary" :busy="leaving" @click="signOut">退出管理端</AppButton>
      </div>
    </div>
    <p v-if="logoutError" class="notice is-error wrap" role="alert">{{ logoutError }}</p>

    <nav v-if="profile" class="admin-tabs" aria-label="管理端导航">
      <RouterLink v-for="entry in navigation" :key="entry.key" :to="'/admin/' + entry.key"
        :aria-current="entry.key === tab ? 'page' : undefined">
        <AppIcon :name="entry.icon" />{{ entry.label }}
      </RouterLink>
    </nav>
    <StatusPanel v-if="identity.busy.value" loading title="正在核对管理员身份" />
    <StatusPanel v-else-if="!profile" error retry title="暂时无法读取管理员身份"
      :message="identity.error.value" @retry="identity.run" />
    <StatusPanel v-else-if="isAccounts && !isSuperAdmin" title="需要超级管理员权限"
      message="当前账号可处理举报和查看审核记录。">
      <RouterLink to="/admin/reports" class="button secondary">返回举报审核</RouterLink>
    </StatusPanel>
    <AdminAccountsPanel v-else-if="isAccounts" />
    <section v-else-if="tab === 'settings'" class="admin-settings stack" aria-labelledby="admin-settings-heading">
      <h2 id="admin-settings-heading" class="section-title">当前账号</h2>
      <dl class="attributes">
        <div><dt>用户名</dt><dd class="wrap">{{ profile.username }}</dd></div>
        <div><dt>管理员角色</dt><dd>{{ roleLabels[profile.role] || '管理员' }}</dd></div>
        <div v-if="profile.lastLoginAt"><dt>最近登录</dt><dd>{{ when(profile.lastLoginAt) }}</dd></div>
        <div v-if="profile.createdAt"><dt>创建时间</dt><dd>{{ when(profile.createdAt) }}</dd></div>
      </dl>
      <p class="body-small muted">修改密码后，此账号需要重新登录管理端。</p>
      <AppButton variant="secondary" @click="openPasswordSheet">修改密码</AppButton>
    </section>
    <template v-else>
    <div class="admin-toolbar">
      <template v-if="isQueue">
        <div class="field"><label for="report-status">处理状态</label>
          <select id="report-status" v-model="status" class="control"><option v-for="(label, value) in states" :key="value" :value="value">{{ label }}</option></select>
        </div>
        <div class="field"><label for="report-kind">举报对象</label>
          <select id="report-kind" v-model="type" class="control"><option value="">全部类型</option><option v-for="(label, value) in kinds" :key="value" :value="value">{{ label }}</option></select>
        </div>
      </template>
      <form v-else class="admin-search" @submit.prevent="filterLogs(search)">
        <div class="field"><label for="log-search">按举报编号查询</label><input id="log-search" v-model="search" type="text" placeholder="输入举报编号" class="control"></div>
        <AppButton variant="secondary" type="submit">查询</AppButton>
        <button v-if="reportId" class="text-button" type="button" @click="filterLogs('')">清除</button>
      </form>
      <button type="button" class="icon-button admin-refresh" aria-label="刷新列表" title="刷新列表" :disabled="busy" @click="load"><AppIcon name="refresh" /></button>
    </div>

    <StatusPanel v-if="busy" loading title="正在读取列表" />
    <StatusPanel v-else-if="error" error title="列表加载失败" :message="error" retry @retry="load" />
    <StatusPanel v-else-if="!data?.list?.length" :title="isQueue ? '当前条件下暂无举报' : '暂无匹配的操作记录'" />
    <template v-else>
      <div class="admin-list-head"><h2 class="section-title">{{ isQueue ? states[status] + '举报' : '审核记录' }}</h2><span class="meta">共 {{ data.total }} 条</span></div>
      <ul v-if="isQueue" class="admin-list">
        <li v-for="row in data.list" :key="row.id" class="admin-row">
          <div class="admin-row-content">
            <div class="admin-row-meta"><span class="tag">{{ kinds[row.targetType] }}</span><span class="tag" :class="{ warning: row.status === 'pending' }">{{ states[row.status] }}</span><time class="meta" :datetime="row.createdAt">{{ when(row.createdAt) }}</time></div>
            <h3 class="admin-row-title wrap">{{ row.targetText || (row.targetStatus ? '无文字内容' : '原内容已删除') }}</h3>
            <p class="body-small muted wrap">举报理由：{{ row.reason }}</p>
          </div>
          <AppButton variant="secondary" @click="openReport(row)">{{ row.status === 'pending' ? '查看并处理' : '查看详情' }}<AppIcon name="next" /></AppButton>
        </li>
      </ul>
      <ul v-else class="admin-list">
        <li v-for="row in data.list" :key="row.id" class="admin-row">
          <div class="admin-row-content">
            <div class="admin-row-meta"><span class="tag">{{ kinds[row.targetType] }}</span><time class="meta" :datetime="row.createdAt">{{ when(row.createdAt) }}</time></div>
            <h3 class="section-title">{{ actionLabels[row.type] || '审核操作' }}</h3>
            <p v-if="row.detail?.reason" class="body-small wrap">处理理由：{{ row.detail.reason }}</p>
            <div class="admin-log-states" v-if="row.detail">
              <span v-if="states[row.detail.reportBefore] && states[row.detail.reportAfter]" class="tag">举报 · {{ states[row.detail.reportBefore] }} → {{ states[row.detail.reportAfter] }}</span>
              <span v-if="targetStates[row.detail.targetBefore] && targetStates[row.detail.targetAfter]" class="tag">内容 · {{ targetStates[row.detail.targetBefore] }} → {{ targetStates[row.detail.targetAfter] }}</span>
            </div>
            <dl class="admin-identifiers meta">
              <div><dt>处理人编号</dt><dd>{{ row.adminId }}</dd></div>
              <div><dt>举报编号</dt><dd>{{ row.reportId }}</dd></div>
              <div><dt>内容编号</dt><dd>{{ row.targetId }}</dd></div>
            </dl>
          </div>
        </li>
      </ul>
      <nav v-if="data.total > pageSize" class="admin-pagination" aria-label="列表翻页">
        <button class="text-button" :disabled="page <= 1" @click="page--">上一页</button>
        <span class="meta">第 {{ page }} / {{ Math.ceil(data.total / pageSize) }} 页</span>
        <button class="text-button" :disabled="!data.hasMore" @click="page++">下一页</button>
      </nav>
    </template>
    </template>

    <AppSheet v-model="sheet" title="举报详情" :locked="submitting">
      <div v-if="chosen" class="stack admin-detail">
        <div class="admin-row-meta"><span class="tag">{{ kinds[chosen.targetType] }}</span><span class="meta">{{ states[chosen.status] }} · {{ when(chosen.createdAt) }}</span></div>
        <AdminPostContent v-if="sheet && chosen.targetType === 'post' && chosen.targetStatus && chosen.targetStatus !== 'deleted'"
          :key="chosen.id" :report-id="chosen.id" :excerpt="chosen.targetText" />
        <div v-else><h3 class="subhead">{{ chosen.targetType === 'comment' ? '被举报的评论' : '被举报的内容' }}</h3><p class="admin-excerpt wrap">{{ chosen.targetText || (chosen.targetStatus ? '无文字内容' : '原内容已删除') }}</p></div>
        <div><h3 class="subhead">举报理由</h3><p class="body-small wrap">{{ chosen.reason }}</p></div>
        <dl class="admin-identifiers meta">
          <div><dt>举报编号</dt><dd>{{ chosen.id }}</dd></div>
          <div><dt>举报人编号</dt><dd>{{ chosen.reporterId || '未提供' }}</dd></div>
          <div><dt>所属帖子</dt><dd>{{ chosen.postId || '不可用' }}</dd></div>
        </dl>
        <form v-if="chosen.status === 'pending'" class="stack" @submit.prevent="decisionReview ? submit() : reviewDecision()">
          <fieldset v-if="!decisionReview" class="admin-options" :disabled="submitting || needsReadback">
            <legend class="subhead">处理结果</legend>
            <label><input v-model="decision" name="review-result" type="radio" value="resolve" required :disabled="!chosen.targetStatus || chosen.targetStatus === 'deleted'"> 举报成立并下架</label>
            <label><input v-model="decision" name="review-result" type="radio" value="reject" required> 驳回举报</label>
          </fieldset>
          <div v-if="!decisionReview" class="field"><label for="review-reason">处理理由</label><textarea id="review-reason" v-model="reason" class="control" required maxlength="500" rows="3" :disabled="submitting || needsReadback" placeholder="填写本次处理的依据" /></div>
          <div v-else class="notice review-confirmation">
            <strong>{{ decision === 'resolve' ? '确认下架' + kinds[chosen.targetType] + '？' : '确认驳回举报？' }}</strong>
            <p>{{ decision === 'resolve' ? '处理成立后，普通用户将无法查看这条内容。' : '驳回后保留内容当前的状态。' }}</p>
            <p class="wrap review-reason">{{ reason.trim() }}</p>
          </div>
          <p v-if="decisionError" class="notice is-error wrap" role="alert">{{ decisionError }}</p>
          <AppButton v-if="needsReadback" variant="secondary" @click="showLog(chosen.id)">核对审核记录</AppButton>
          <div v-else class="admin-confirm-actions">
            <AppButton v-if="decisionReview" variant="secondary" :disabled="submitting" @click="decisionReview = false">返回修改</AppButton>
            <AppButton type="submit" :variant="decisionReview && decision === 'resolve' ? 'danger' : 'primary'" :busy="submitting" :disabled="!decision || !reason.trim()">
              {{ decisionReview ? (decision === 'resolve' ? '确认下架' : '确认驳回') : '核对处理决定' }}
            </AppButton>
          </div>
        </form>
        <AppButton v-else variant="secondary" @click="showLog(chosen.id)">查看处置日志</AppButton>
      </div>
    </AppSheet>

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
  </section>
</template>

<style scoped>
.admin-desk { max-width: 1080px; padding-bottom: 64px; }
.admin-heading, .admin-list-head, .admin-row-meta, .admin-pagination { display: flex; align-items: center; gap: 12px; }
.admin-title-group, .admin-head-actions { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.tag.is-super { background: var(--brand-pressed); color: var(--white); }
.admin-heading, .admin-list-head { justify-content: space-between; }
.admin-heading { align-items: end; flex-wrap: wrap; margin: 12px 0 18px; }
.admin-heading .display { margin: 0; }
.admin-workspace { margin-bottom: 3px; font-weight: 600; }
.admin-identity { display: flex; align-items: center; gap: 8px; padding: 7px 10px; border-radius: var(--radius); background: var(--oat); font-size: .875rem; }
.admin-identity small { display: block; }
.admin-tabs { display: flex; flex-wrap: wrap; gap: 4px; padding: 4px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--white); }
.admin-tabs a { display: inline-flex; align-items: center; gap: 6px; padding: 7px 12px; min-height: var(--touch); border-radius: 5px; color: var(--muted); font-size: .875rem; }
.admin-tabs a[aria-current=page] { font-weight: 700; color: var(--brand-pressed); background: var(--oat); }
.admin-tabs .icon, .admin-identity .icon { width: 16px; height: 16px; flex: none; }
.admin-settings { width: min(100%, 540px); margin-top: 18px; padding: 16px; border-radius: var(--radius-panel); border: 1px solid var(--line); background: var(--white); }
.admin-settings > .button { justify-self: start; }
.admin-toolbar { display: flex; align-items: end; flex-wrap: wrap; gap: 12px; margin: 20px 0 28px; }
.admin-toolbar > .field { flex: 0 1 180px; }
.admin-refresh { margin-left: auto; }
.admin-search { display: flex; align-items: end; flex-wrap: wrap; gap: 8px; }
.admin-list-head { margin: 0 0 12px; }
.admin-list { margin: 0; padding: 0; list-style: none; border: 1px solid var(--line); border-radius: var(--radius-panel); background: var(--white); }
.admin-row { display: flex; align-items: center; justify-content: space-between; gap: 24px; padding: 20px 24px; }
.admin-row + .admin-row { border-top: 1px solid var(--line); }
.admin-row-content { display: grid; min-width: 0; flex: 1; gap: 8px; }
.admin-row-title { font-size: 1.1rem; line-height: 1.45; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.admin-row .button { flex: none; }
.admin-pagination { justify-content: center; margin-top: 16px; }
.admin-detail .subhead { margin: 0 0 5px; }
.admin-excerpt { background: var(--paper); border-radius: var(--radius); padding: 12px; white-space: pre-wrap; }
.admin-options { margin: 0; padding: 0; border: 0; display: flex; flex-wrap: wrap; gap: 4px 20px; }
.admin-options label { display: flex; gap: 6px; align-items: center; min-height: 44px; }
.admin-options input { accent-color: var(--brand); }
.admin-confirm-actions { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
.review-confirmation { display: grid; gap: 5px; }
.admin-log-states { display: flex; gap: 5px; flex-wrap: wrap; }
.admin-identifiers { display: grid; gap: 4px; margin: 0; }
.admin-identifiers > div { display: grid; gap: 4px; grid-template-columns: 5.6em minmax(0,1fr); }
.admin-identifiers dd { margin: 0; overflow-wrap: anywhere; }
.review-reason { white-space: pre-wrap; }
@media (max-width: 600px) {
  .admin-toolbar > .field { flex: 1 1 92px; }
  .admin-row { display: grid; gap: 8px; padding: 16px; }
  .admin-row .button { justify-self: end; }
  .admin-search { flex: 1; }
  .admin-search .field { flex: 1 1 130px; }
  .admin-confirm-actions > .button { flex: 1 1 110px; }
}
</style>
