<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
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
const profile = ref(null)
const isSuperAdmin = computed(() => profile.value?.role === 'super_admin')
const roleLabels = { super_admin: '超级管理员', admin: '普通管理员' }
const tab = ref('reports')
const status = ref('pending')
const type = ref('')
const search = ref('')
const reportId = ref('')
const page = ref(1)
const pageSize = 10
const states = { pending: '待处理', resolved: '已下架', rejected: '已驳回' }
const kinds = { post: '帖子', comment: '评论' }
const isQueue = computed(() => tab.value === 'reports')
const isLogs = computed(() => tab.value === 'logs')
const isAccounts = computed(() => tab.value === 'accounts')
const { data, error, busy, run } = useRequest(signal => isQueue.value
  ? listReports({ status: status.value, targetType: type.value, page: page.value, pageSize }, signal)
  : listActions({ reportId: reportId.value, page: page.value, pageSize }, signal))

async function load() {
  if (isAccounts.value) return
  const result = await run()
  if (result && !result.list.length && page.value > 1) page.value = Math.max(1, Math.ceil(result.total / pageSize))
}

watch([tab, status, type, reportId], () => { page.value = 1 }, { flush: 'sync' })
watch([tab, status, type, reportId, page], load, { immediate: true })

const sheet = ref(false)
const chosen = ref(null)
const decision = ref('')
const reason = ref('')
const decisionError = ref('')
const submitting = ref(false)
const leaving = ref(false)
const logoutError = ref('')

function openReport(row) {
  chosen.value = row
  decision.value = reason.value = decisionError.value = ''
  sheet.value = true
}

function showLog(id) {
  sheet.value = false
  search.value = reportId.value = id
  tab.value = 'logs'
}

async function submit() {
  if (submitting.value || !decision.value || !chosen.value) return
  if (!reason.value.trim()) { decisionError.value = '请填写处理理由。'; return }
  submitting.value = true
  decisionError.value = ''
  try {
    await decideReport(chosen.value.id, decision.value, reason.value.trim())
    sheet.value = false
    notify(decision.value === 'resolve' ? '举报成立，内容已下架' : '举报已驳回')
    await load()
  } catch (problem) {
    if (problem.code === 40901) {
      sheet.value = false
      notify('这条举报已被处理，列表已刷新')
      await load()
    } else if (problem.code === 40401) {
      decisionError.value = '举报或目标内容已不存在，请刷新列表。若举报仍待处理，可以记录理由后驳回。'
      await load()
    } else if (adminSession.token) decisionError.value = describeError(problem)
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

function openPasswordSheet() {
  oldPassword.value = nextPassword.value = nextPasswordConfirm.value = passwordError.value = ''
  passwordSheet.value = true
}

async function submitPassword() {
  if (changingPassword.value) return
  if (!oldPassword.value) { passwordError.value = '请输入当前密码。'; return }
  if (nextPassword.value.length < 8) { passwordError.value = '新密码至少需要 8 位字符。'; return }
  if (nextPassword.value !== nextPasswordConfirm.value) { passwordError.value = '两次输入的新密码不一致。'; return }
  if (oldPassword.value === nextPassword.value) { passwordError.value = '新密码不能与原密码相同。'; return }
  changingPassword.value = true
  passwordError.value = ''
  try {
    await changeAdminPassword(oldPassword.value, nextPassword.value)
    passwordSheet.value = false
    clearAdminSession(false)
    notify('密码已修改，请使用新密码重新登录')
    await router.replace('/admin/login')
  } catch (problem) {
    if (adminSession.token) passwordError.value = describeError(problem)
  } finally {
    changingPassword.value = false
  }
}

onMounted(async () => {
  try {
    profile.value = await getAdminProfile()
  } catch {
    profile.value = null
  }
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
        <h1 class="display">社区审核</h1>
        <span v-if="profile" class="tag" :class="{ 'is-super': isSuperAdmin }">
          {{ profile.username }} · {{ roleLabels[profile.role] || '管理员' }}
        </span>
      </div>
      <div class="admin-head-actions">
        <button class="text-button" type="button" @click="openPasswordSheet">修改密码</button>
        <button class="text-button" type="button" :disabled="leaving" @click="signOut">退出管理端</button>
      </div>
    </div>
    <p v-if="logoutError" class="notice is-error wrap" role="alert">{{ logoutError }}</p>

    <nav class="admin-tabs" aria-label="审核工作区">
      <button type="button" :aria-pressed="isQueue" @click="tab = 'reports'">举报列表</button>
      <button type="button" :aria-pressed="isLogs" @click="tab = 'logs'">操作日志</button>
      <button v-if="isSuperAdmin" type="button" :aria-pressed="isAccounts" @click="tab = 'accounts'">管理员账号</button>
    </nav>
    <AdminAccountsPanel v-if="isSuperAdmin && isAccounts" />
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
      <form v-else class="admin-search" @submit.prevent="reportId = search.trim()">
        <div class="field"><label for="log-search">按举报编号查询</label><input id="log-search" v-model="search" type="search" placeholder="输入举报编号" class="control" @search="!search && (reportId = '')"></div>
        <AppButton variant="secondary" type="submit">查询</AppButton>
        <button v-if="reportId" class="text-button" type="button" @click="search = reportId = ''">清除</button>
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
            <div class="admin-row-meta"><span class="tag">{{ kinds[row.targetType] }}</span><time class="meta" :datetime="row.createdAt">{{ when(row.createdAt) }}</time></div>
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
            <h3 class="section-title">{{ row.type === 'resolve_report' ? '举报成立并下架' : '驳回举报' }}</h3>
            <p class="body-small wrap">处理理由：{{ row.detail.reason }}</p>
            <p class="meta wrap">举报编号：{{ row.reportId }}　处理人：{{ row.adminId }}</p>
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
        <p class="meta wrap">举报编号：{{ chosen.id }}<br>所属帖子：{{ chosen.postId || '不可用' }}</p>
        <form v-if="chosen.status === 'pending'" class="stack" @submit.prevent="submit">
          <fieldset class="admin-options" :disabled="submitting">
            <legend class="subhead">处理结果</legend>
            <label><input v-model="decision" name="review-result" type="radio" value="resolve" required :disabled="!chosen.targetStatus || chosen.targetStatus === 'deleted'"> 举报成立并下架</label>
            <label><input v-model="decision" name="review-result" type="radio" value="reject" required> 驳回举报</label>
          </fieldset>
          <div class="field"><label for="review-reason">处理理由</label><textarea id="review-reason" v-model="reason" class="control" required maxlength="500" rows="2" :disabled="submitting" placeholder="填写本次处理的依据" /></div>
          <p v-if="decisionError" class="notice is-error wrap" role="alert">{{ decisionError }}</p>
          <AppButton type="submit" class="full" :busy="submitting" :disabled="!decision || !reason.trim()">{{ decision === 'resolve' ? '确认下架' : decision === 'reject' ? '确认驳回' : '提交处理结果' }}</AppButton>
        </form>
        <AppButton v-else variant="secondary" @click="showLog(chosen.id)">查看处置日志</AppButton>
      </div>
    </AppSheet>

    <AppSheet v-model="passwordSheet" title="修改我的密码" :locked="changingPassword">
      <form class="stack" @submit.prevent="submitPassword">
        <p class="body-small muted">修改成功后会撤销当前登录会话，需要使用新密码重新登录。</p>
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
        <p v-if="passwordError" class="notice is-error wrap" role="alert">{{ passwordError }}</p>
        <AppButton type="submit" class="full" :busy="changingPassword">确认修改</AppButton>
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
.admin-heading { margin: 12px 0 24px; }
.admin-heading .display { margin: 0; }
.admin-tabs { display: flex; gap: 28px; border-bottom: 1px solid var(--line); }
.admin-tabs button { padding: 10px 0; min-height: 44px; color: var(--muted); border: 0; border-bottom: 2px solid transparent; background: transparent; }
.admin-tabs button[aria-pressed=true] { font-weight: 700; color: var(--brand-pressed); border-bottom-color: var(--brand-pressed); }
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
@media (max-width: 600px) {
  .admin-toolbar > .field { flex: 1 1 92px; }
  .admin-row { display: grid; gap: 8px; padding: 16px; }
  .admin-row .button { justify-self: end; }
  .admin-search { flex: 1; }
  .admin-search .field { flex: 1 1 130px; }
}
</style>
