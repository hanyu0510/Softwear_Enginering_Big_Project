<script setup>
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { getDashboard } from '../api/admin'
import { useRequest } from '../composables/useRequest'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import StatusPanel from './StatusPanel.vue'

const router = useRouter()
const { data, error, busy, run } = useRequest(getDashboard)
run()

const kpis = computed(() => data.value?.kpis || {})
const trend = computed(() => data.value?.dailyTrend || [])
const maxTrend = computed(() => {
  const vals = trend.value.flatMap(d => [d.posts, d.reports])
  return Math.max(1, ...vals)
})
const typeStats = computed(() => {
  const raw = data.value?.reportsByType || { post: 0, comment: 0, user: 0 }
  const total = Math.max(1, raw.post + raw.comment + raw.user)
  return [
    { key: 'post', label: '帖子举报', count: raw.post, pct: Math.round(raw.post * 100 / total) },
    { key: 'comment', label: '评论举报', count: raw.comment, pct: Math.round(raw.comment * 100 / total) },
    { key: 'user', label: '用户举报', count: raw.user, pct: Math.round(raw.user * 100 / total) },
  ]
})
const kindLabels = { post: '帖子', comment: '评论', user: '用户' }

function when(value) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', { hour12: false })
}
</script>

<template>
  <div class="saas-section">
    <div class="section-bar">
      <div>
        <h2 class="saas-h2">平台运行总览</h2>
        <p class="saas-sub">实时聚合社区内容、举报队列、衣橱资产与管理员运行指标</p>
      </div>
      <AppButton variant="secondary" :busy="busy" @click="run">
        <AppIcon name="refresh" />刷新数据
      </AppButton>
    </div>

    <StatusPanel v-if="busy && !data" loading title="正在加载总览数据" />
    <StatusPanel v-else-if="error && !data" error title="总览加载失败" :message="error" retry @retry="run" />
    <template v-else-if="data">
      <section class="kpi-grid" aria-label="核心指标">
        <article class="kpi-card is-alert" @click="router.push('/admin/reports')">
          <span class="kpi-label">待处理举报</span>
          <strong class="kpi-num">{{ kpis.reportsPending }}</strong>
          <span class="kpi-meta">今日已处置 {{ kpis.reportsHandledToday }} 条 · 点击前往审核 →</span>
        </article>
        <article class="kpi-card" @click="router.push('/admin/users')">
          <span class="kpi-label">注册用户</span>
          <strong class="kpi-num">{{ kpis.usersTotal }}</strong>
          <span class="kpi-meta">已封禁 {{ kpis.usersBanned }} 人 · 管理员 {{ kpis.adminsActive }}/{{ kpis.adminsTotal }}</span>
        </article>
        <article class="kpi-card" @click="router.push('/admin/content')">
          <span class="kpi-label">社区内容</span>
          <strong class="kpi-num">{{ kpis.postsTotal }}</strong>
          <span class="kpi-meta">正常 {{ kpis.postsNormal }} · 精选 {{ kpis.postsFeatured }} · 已下架 {{ kpis.postsHidden }}</span>
        </article>
        <article class="kpi-card" @click="router.push('/admin/operations')">
          <span class="kpi-label">衣橱与穿搭</span>
          <strong class="kpi-num">{{ kpis.itemsTotal }}</strong>
          <span class="kpi-meta">单品总数 · 已保存穿搭 {{ kpis.savedOutfitsTotal }} 套</span>
        </article>
      </section>

      <div class="dash-two-col">
        <section class="saas-card">
          <div class="card-head">
            <div>
              <h3 class="card-title">近 7 日发帖与举报趋势</h3>
              <p class="card-desc">柱状高度按近 7 日峰值归一化展示</p>
            </div>
            <div class="legend">
              <span><i class="dot is-dark" />发帖</span>
              <span><i class="dot is-blue" />举报</span>
            </div>
          </div>
          <div class="bar-chart">
            <div v-for="day in trend" :key="day.date" class="bar-col">
              <div class="bar-pair">
                <div class="bar-track">
                  <span class="bar-fill is-dark" :style="{ height: Math.max(4, Math.round(day.posts * 100 / maxTrend)) + '%' }" :title="`发帖 ${day.posts}`" />
                </div>
                <div class="bar-track">
                  <span class="bar-fill is-blue" :style="{ height: Math.max(4, Math.round(day.reports * 100 / maxTrend)) + '%' }" :title="`举报 ${day.reports}`" />
                </div>
              </div>
              <span class="bar-label">{{ day.label }}</span>
              <span class="bar-nums">{{ day.posts }}/{{ day.reports }}</span>
            </div>
          </div>
        </section>

        <section class="saas-card">
          <div class="card-head">
            <div>
              <h3 class="card-title">举报对象分布</h3>
              <p class="card-desc">累计成立 {{ kpis.reportsResolved }} · 驳回/忽略 {{ kpis.reportsRejected }}</p>
            </div>
          </div>
          <div class="dist-list">
            <div v-for="item in typeStats" :key="item.key" class="dist-row">
              <div class="dist-head">
                <span>{{ item.label }}</span>
                <strong>{{ item.count }} 条（{{ item.pct }}%）</strong>
              </div>
              <div class="dist-track">
                <span class="dist-bar" :style="{ width: item.pct + '%' }" />
              </div>
            </div>
          </div>
        </section>
      </div>

      <section class="saas-card">
        <div class="card-head">
          <div>
            <h3 class="card-title">最新待处理举报</h3>
            <p class="card-desc">展示最近 5 条待审记录，含重复举报聚合计数</p>
          </div>
          <AppButton variant="secondary" @click="router.push('/admin/reports')">进入审核队列</AppButton>
        </div>
        <p v-if="!data.recentPending.length" class="empty-hint">当前没有待处理举报，社区运行良好。</p>
        <ul v-else class="compact-list">
          <li v-for="row in data.recentPending" :key="row.id" class="compact-row">
            <div class="compact-main">
              <div class="pill-row">
                <span class="pill">{{ kindLabels[row.targetType] || row.targetType }}</span>
                <span v-if="row.duplicateCount > 1" class="pill is-warn">同目标 {{ row.duplicateCount }} 条举报</span>
                <span class="muted-ts">{{ when(row.createdAt) }}</span>
              </div>
              <p class="compact-title wrap">{{ row.targetSummary || row.targetId }}</p>
              <p class="compact-reason wrap">举报理由：{{ row.reason }}</p>
            </div>
            <AppButton variant="secondary" @click="router.push('/admin/reports')">去处理</AppButton>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>

<style scoped>
.saas-section { display: grid; gap: 20px; }
.section-bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.saas-h2 { font-size: 1.15rem; font-weight: 700; color: #0f172a; margin: 0; }
.saas-sub { font-size: .82rem; color: #64748b; margin: 2px 0 0; }
.kpi-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
.kpi-card { display: grid; gap: 6px; padding: 18px 20px; background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; cursor: pointer; transition: border-color .15s, box-shadow .15s; }
.kpi-card:hover { border-color: #94a3b8; box-shadow: 0 4px 12px rgba(15, 23, 42, .05); }
.kpi-card.is-alert { border-left: 3px solid #2563eb; }
.kpi-label { font-size: .78rem; font-weight: 600; color: #64748b; }
.kpi-num { font-size: 1.85rem; line-height: 1.1; font-weight: 700; color: #0f172a; font-variant-numeric: tabular-nums; }
.kpi-card.is-alert .kpi-num { color: #2563eb; }
.kpi-meta { font-size: .75rem; color: #64748b; }

.dash-two-col { display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr); gap: 16px; }
.saas-card { background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 18px 20px; display: grid; gap: 16px; }
.card-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.card-title { font-size: .95rem; font-weight: 700; color: #0f172a; margin: 0; }
.card-desc { font-size: .78rem; color: #64748b; margin: 2px 0 0; }
.legend { display: flex; gap: 12px; font-size: .75rem; color: #64748b; }
.legend span { display: inline-flex; align-items: center; gap: 5px; }
.dot { width: 8px; height: 8px; border-radius: 2px; display: inline-block; }
.dot.is-dark, .bar-fill.is-dark { background: #0f172a; }
.dot.is-blue, .bar-fill.is-blue { background: #2563eb; }

.bar-chart { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 8px; align-items: end; padding-top: 8px; }
.bar-col { display: grid; justify-items: center; gap: 6px; }
.bar-pair { display: flex; align-items: end; gap: 4px; height: 110px; }
.bar-track { width: 12px; height: 100%; background: #f1f5f9; border-radius: 4px; display: flex; align-items: end; overflow: hidden; }
.bar-fill { width: 100%; border-radius: 4px; transition: height .2s ease; }
.bar-label { font-size: .72rem; color: #475569; font-variant-numeric: tabular-nums; }
.bar-nums { font-size: .68rem; color: #94a3b8; font-variant-numeric: tabular-nums; }

.dist-list { display: grid; gap: 14px; align-content: center; }
.dist-row { display: grid; gap: 6px; }
.dist-head { display: flex; justify-content: space-between; font-size: .82rem; color: #334155; }
.dist-track { height: 8px; border-radius: 999px; background: #f1f5f9; overflow: hidden; }
.dist-bar { display: block; height: 100%; border-radius: 999px; background: #0f172a; }

.empty-hint { font-size: .85rem; color: #64748b; padding: 12px 0; }
.compact-list { list-style: none; margin: 0; padding: 0; border-top: 1px solid #e2e8f0; }
.compact-row { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 14px 0; border-bottom: 1px solid #f1f5f9; }
.compact-row:last-child { border-bottom: 0; padding-bottom: 0; }
.compact-main { display: grid; gap: 4px; min-width: 0; flex: 1; }
.pill-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.pill { font-size: .72rem; font-weight: 600; padding: 2px 8px; border-radius: 999px; background: #f1f5f9; color: #334155; }
.pill.is-warn { background: #fef3c7; color: #b45309; }
.muted-ts { font-size: .72rem; color: #94a3b8; }
.compact-title { font-size: .9rem; font-weight: 600; color: #0f172a; }
.compact-reason { font-size: .8rem; color: #b91c1c; }

@media (max-width: 960px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .dash-two-col { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 600px) {
  .kpi-card { padding: 14px; }
  .kpi-num { font-size: 1.45rem; }
  .compact-row { display: grid; gap: 10px; }
  .compact-row > .button { width: 100%; }
}
</style>
