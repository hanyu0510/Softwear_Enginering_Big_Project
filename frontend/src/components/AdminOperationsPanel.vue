<script setup>
import { computed, ref } from 'vue'
import { addFeaturedTag, adminSession, deleteFeaturedTag, getAdminOperations } from '../api/admin'
import { describeError } from '../api/http'
import { useRequest } from '../composables/useRequest'
import { notify } from '../composables/useFeedback'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import StatusPanel from './StatusPanel.vue'

const { data, error, busy, run } = useRequest(getAdminOperations)
run()

const newTag = ref('')
const savingTag = ref(false)
const tagError = ref('')

const categoryLabels = {
  tops: '上衣',
  bottoms: '下装',
  dress: '裙装',
  outerwear: '外套',
  shoes: '鞋履',
  bag: '包袋',
  accessory: '配饰',
  other: '其他',
}

const categoryStats = computed(() => {
  const list = data.value?.wardrobeCategories || []
  const total = list.reduce((sum, item) => sum + Number(item.count || 0), 0)
  if (!total) return []
  return list.map(item => {
    const pct = Number(((Number(item.count || 0) * 100) / total).toFixed(1))
    return {
      key: item.category,
      label: categoryLabels[item.category] || item.category || '其他',
      pct,
    }
  })
})

async function submitTag() {
  const clean = newTag.value.trim().replace(/^#+/, '')
  if (!clean || savingTag.value) return
  savingTag.value = true
  tagError.value = ''
  try {
    await addFeaturedTag(clean)
    newTag.value = ''
    notify(`已添加推荐话题 #${clean}`)
    await run()
  } catch (problem) {
    if (adminSession.token) tagError.value = describeError(problem)
  } finally {
    savingTag.value = false
  }
}

async function removeTag(tag) {
  try {
    await deleteFeaturedTag(tag)
    notify(`已移除推荐话题 #${tag}`)
    await run()
  } catch (problem) {
    if (adminSession.token) notify(describeError(problem))
  }
}
</script>

<template>
  <div class="saas-section">
    <div class="section-bar">
      <div>
        <h2 class="saas-h2">衣搭业务运营洞察</h2>
        <p class="saas-sub">监控社区推荐话题、热门标签、穿搭推荐满意度及衣橱品类结构占比</p>
      </div>
      <AppButton variant="secondary" :busy="busy" @click="run"><AppIcon name="refresh" />刷新</AppButton>
    </div>

    <StatusPanel v-if="busy && !data" loading title="正在加载运营数据" />
    <StatusPanel v-else-if="error && !data" error title="运营数据加载失败" :message="error" retry @retry="run" />
    <template v-else-if="data">
      <div class="ops-kpis">
        <article class="kpi-card">
          <span class="kpi-label">社区推荐与话题</span>
          <strong class="kpi-num">{{ data.featuredTags.length }} / {{ data.hotTags.length }}</strong>
          <span class="kpi-meta">主打推荐话题 {{ data.featuredTags.length }} 个 · 自然热门标签 {{ data.hotTags.length }} 个</span>
        </article>
        <article class="kpi-card">
          <span class="kpi-label">穿搭推荐好评率</span>
          <strong class="kpi-num">{{ data.recommendationSummary.likeRate !== null ? data.recommendationSummary.likeRate + '%' : '暂无反馈' }}</strong>
          <span class="kpi-meta">喜欢 {{ data.recommendationSummary.liked }} · 不喜欢 {{ data.recommendationSummary.disliked }}</span>
        </article>
      </div>

      <div class="ops-grid">
        <section class="saas-card">
          <h3 class="card-title">运营推荐话题管理</h3>
          <p class="card-desc">维护当季主打穿搭话题，供社区运营与首页标签栏对接</p>
          <form class="tag-form" @submit.prevent="submitTag">
            <input v-model="newTag" class="control" maxlength="32" placeholder="输入推荐话题，如 秋冬叠穿" />
            <AppButton type="submit" :busy="savingTag" :disabled="!newTag.trim()">添加</AppButton>
          </form>
          <p v-if="tagError" class="notice is-error wrap" role="alert">{{ tagError }}</p>
          <div v-if="!data.featuredTags.length" class="empty-hint">暂未配置运营推荐话题</div>
          <div v-else class="tag-chips">
            <span v-for="item in data.featuredTags" :key="item.tag" class="featured-chip">
              #{{ item.tag }}
              <button type="button" class="chip-del" :aria-label="'移除 ' + item.tag" @click="removeTag(item.tag)">×</button>
            </span>
          </div>

          <div class="sub-block">
            <h4 class="sub-title">社区自然热门标签 Top 12</h4>
            <div v-if="!data.hotTags.length" class="empty-hint">暂无帖子标签数据</div>
            <div v-else class="tag-chips">
              <span v-for="t in data.hotTags" :key="t.tag" class="hot-chip">
                #{{ t.tag }} <b>{{ t.count }}</b>
              </span>
            </div>
          </div>
        </section>

        <section class="saas-card">
          <h3 class="card-title">衣橱品类结构占比</h3>
          <p class="card-desc">以占比展示平台整体衣物构成，辅助推荐与运营决策</p>
          <div v-if="!categoryStats.length" class="empty-hint">暂无品类分布数据</div>
          <div v-else class="dist-list">
            <div v-for="cat in categoryStats" :key="cat.key" class="dist-row">
              <div class="dist-head">
                <span>{{ cat.label }}</span>
                <strong>{{ cat.pct }}%</strong>
              </div>
              <div class="dist-track">
                <span class="dist-bar" :style="{ width: Math.min(100, Math.max(2, cat.pct)) + '%' }" />
              </div>
            </div>
          </div>
        </section>
      </div>
    </template>
  </div>
</template>

<style scoped>
.saas-section { display: grid; gap: 18px; }
.section-bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.saas-h2 { font-size: 1.1rem; font-weight: 700; color: #1f141d; margin: 0; }
.saas-sub { font-size: .82rem; color: #7a6e78; margin: 2px 0 0; }
.ops-kpis { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.kpi-card {
  display: grid; gap: 6px; padding: 20px 22px; background: #fff;
  border: 1px solid rgba(38, 16, 34, .06); border-radius: 20px;
  box-shadow: 0 4px 20px rgba(38, 16, 34, .03);
}
.kpi-label { font-size: .78rem; font-weight: 600; color: #7a6e78; }
.kpi-num { font-size: 1.75rem; font-weight: 800; color: #261022; font-variant-numeric: tabular-nums; }
.kpi-meta { font-size: .76rem; color: #7a6e78; }
.ops-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.saas-card {
  background: #fff; border: 1px solid rgba(38, 16, 34, .06); border-radius: 20px;
  padding: 20px 22px; display: grid; gap: 12px; align-content: start;
  box-shadow: 0 4px 20px rgba(38, 16, 34, .03);
}
.card-title { font-size: .96rem; font-weight: 700; color: #1f141d; margin: 0; }
.card-desc { font-size: .78rem; color: #7a6e78; margin: 0; }
.tag-form { display: flex; gap: 8px; }
.tag-form > .control { flex: 1; }
.tag-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.featured-chip { display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; border-radius: 999px; background: #261022; color: #fff; font-size: .78rem; font-weight: 600; }
.chip-del { border: 0; background: transparent; color: #fbcfe8; font-size: .95rem; line-height: 1; padding: 0 2px; }
.chip-del:hover { color: #fff; }
.hot-chip { display: inline-flex; align-items: center; gap: 5px; padding: 5px 12px; border-radius: 999px; background: #f9e6f2; color: #9d174d; font-size: .78rem; font-weight: 500; }
.hot-chip b { color: #261022; }
.sub-block { padding-top: 12px; border-top: 1px solid #f4f1f7; display: grid; gap: 10px; }
.sub-title { font-size: .82rem; font-weight: 600; color: #5b4d58; margin: 0; }
.empty-hint { font-size: .82rem; color: #9b8e99; }
.dist-list { display: grid; gap: 12px; }
.dist-row { display: grid; gap: 5px; }
.dist-head { display: flex; justify-content: space-between; font-size: .82rem; color: #3f2d3c; }
.dist-track { height: 8px; border-radius: 999px; background: #f6f5f9; overflow: hidden; }
.dist-bar { display: block; height: 100%; border-radius: 999px; background: linear-gradient(90deg, #261022, #d9327a); }
@media (max-width: 820px) {
  .ops-grid { grid-template-columns: minmax(0, 1fr); gap: 12px; }
}
@media (max-width: 640px) {
  .saas-section { gap: 12px; }
  .section-bar { display: none; }
  .ops-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .kpi-card { padding: 12px 8px; border-radius: 16px; text-align: center; gap: 4px; }
  .kpi-label { font-size: .68rem; }
  .kpi-num { font-size: 1.2rem; }
  .kpi-meta { display: none; }
  .saas-card { padding: 16px; border-radius: 18px; }
}
</style>
