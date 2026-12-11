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

const maxCategoryCount = computed(() => {
  const list = data.value?.wardrobeCategories || []
  return Math.max(1, ...list.map(x => x.count))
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
        <p class="saas-sub">监控衣橱资产分布、AI 识图调用、推荐反馈满意度及社区推荐话题</p>
      </div>
      <AppButton variant="secondary" :busy="busy" @click="run"><AppIcon name="refresh" />刷新</AppButton>
    </div>

    <StatusPanel v-if="busy && !data" loading title="正在加载运营数据" />
    <StatusPanel v-else-if="error && !data" error title="运营数据加载失败" :message="error" retry @retry="run" />
    <template v-else-if="data">
      <div class="ops-kpis">
        <article class="kpi-card">
          <span class="kpi-label">衣橱单品 / 心愿单品</span>
          <strong class="kpi-num">{{ data.wardrobeSummary.itemsTotal }} / {{ data.wardrobeSummary.wishItemsTotal }}</strong>
          <span class="kpi-meta">已保存穿搭套装 {{ data.wardrobeSummary.savedOutfitsTotal }} 套</span>
        </article>
        <article class="kpi-card">
          <span class="kpi-label">AI 识图调用统计</span>
          <strong class="kpi-num">{{ data.aiSummary.recognitionCalls }}</strong>
          <span class="kpi-meta">累计批量识图任务 {{ data.aiSummary.recognitionBatches }} 批</span>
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
          <h3 class="card-title">全站衣橱单品品类分布</h3>
          <p class="card-desc">统计用户已入库衣物的品类结构，辅助推荐与运营决策</p>
          <div v-if="!data.wardrobeCategories.length" class="empty-hint">暂无衣橱单品数据</div>
          <div v-else class="dist-list">
            <div v-for="cat in data.wardrobeCategories" :key="cat.category" class="dist-row">
              <div class="dist-head">
                <span>{{ cat.category }}</span>
                <strong>{{ cat.count }} 件</strong>
              </div>
              <div class="dist-track">
                <span class="dist-bar" :style="{ width: Math.round(cat.count * 100 / maxCategoryCount) + '%' }" />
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
.saas-h2 { font-size: 1.1rem; font-weight: 700; color: #0f172a; margin: 0; }
.saas-sub { font-size: .82rem; color: #64748b; margin: 2px 0 0; }
.ops-kpis { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.kpi-card { display: grid; gap: 6px; padding: 18px 20px; background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; }
.kpi-label { font-size: .78rem; font-weight: 600; color: #64748b; }
.kpi-num { font-size: 1.65rem; font-weight: 700; color: #0f172a; font-variant-numeric: tabular-nums; }
.kpi-meta { font-size: .76rem; color: #64748b; }
.ops-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.saas-card { background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 18px 20px; display: grid; gap: 12px; align-content: start; }
.card-title { font-size: .95rem; font-weight: 700; color: #0f172a; margin: 0; }
.card-desc { font-size: .78rem; color: #64748b; margin: 0; }
.tag-form { display: flex; gap: 8px; }
.tag-form > .control { flex: 1; }
.tag-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.featured-chip { display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px; border-radius: 999px; background: #0f172a; color: #fff; font-size: .78rem; font-weight: 600; }
.chip-del { border: 0; background: transparent; color: #cbd5e1; font-size: .95rem; line-height: 1; padding: 0 2px; }
.chip-del:hover { color: #fff; }
.hot-chip { display: inline-flex; align-items: center; gap: 5px; padding: 4px 10px; border-radius: 999px; background: #f1f5f9; color: #334155; font-size: .78rem; }
.hot-chip b { color: #0f172a; }
.sub-block { padding-top: 12px; border-top: 1px solid #f1f5f9; display: grid; gap: 10px; }
.sub-title { font-size: .82rem; font-weight: 600; color: #475569; margin: 0; }
.empty-hint { font-size: .82rem; color: #94a3b8; }
.dist-list { display: grid; gap: 12px; }
.dist-row { display: grid; gap: 5px; }
.dist-head { display: flex; justify-content: space-between; font-size: .82rem; color: #334155; }
.dist-track { height: 8px; border-radius: 999px; background: #f1f5f9; overflow: hidden; }
.dist-bar { display: block; height: 100%; border-radius: 999px; background: #2563eb; }
@media (max-width: 820px) {
  .ops-kpis, .ops-grid { grid-template-columns: minmax(0, 1fr); }
}
</style>
