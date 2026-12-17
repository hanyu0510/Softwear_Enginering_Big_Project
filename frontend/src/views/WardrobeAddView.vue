<script setup>
import { useRoute } from 'vue-router'
import { courseEnabled } from '../api/capabilities'
import { useRecognitionQuota } from '../composables/useRecognitionQuota'
import { wardrobeIntakeLocation } from '../router/wardrobe'
import AppIcon from '../components/AppIcon.vue'
import RecognitionQuotaCard from '../components/RecognitionQuotaCard.vue'
import ItemFormView from './ItemFormView.vue'

const route = useRoute()
const quota = courseEnabled ? null : useRecognitionQuota()
const options = [
  {
    path: '/recognize',
    icon: 'sparkle',
    label: '智能识图',
    description: '拍摄一件衣物，识图后核对和编辑属性。',
  },
  {
    path: '/batch',
    icon: 'grid',
    label: '批量识图',
    description: '用一张合照识别多件衣物，挑选需要入库的单品。',
  },
  {
    path: '/manual',
    icon: 'edit',
    label: '手动添加',
    description: '上传照片，自行填写分类、颜色和其他属性。',
  },
]
</script>

<template>
  <ItemFormView v-if="courseEnabled" />
  <section v-else class="screen intake">
    <header class="page-lead">
      <h1 class="display">添加衣物</h1>
      <p class="body-small muted">按照片和衣物数量选择录入方式。</p>
    </header>
    <div class="intake-layout">
      <ul class="intake-options">
        <li v-for="entry in options" :key="entry.path">
          <RouterLink :to="wardrobeIntakeLocation(route, entry.path)" class="intake-option">
            <span class="option-icon"><AppIcon :name="entry.icon" /></span>
            <div>
              <h2 class="section-title">{{ entry.label }}</h2>
              <p class="body-small muted">{{ entry.description }}</p>
            </div>
            <AppIcon name="next" />
          </RouterLink>
        </li>
      </ul>
      <RecognitionQuotaCard :quota="quota.data.value" :state="quota.state.value" @refresh="quota.run" />
    </div>
  </section>
</template>

<style scoped>
.intake-layout {
  display: grid;
  gap: 16px;
  align-items: start;
}
.intake-options {
  display: grid;
  gap: 9px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.intake-option {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  min-height: 88px;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-panel);
  background: var(--white);
}
.intake-option:hover {
  background: var(--paper);
  border-color: var(--control);
}
.intake-option p {
  margin-top: 3px;
}
.option-icon {
  display: grid;
  place-items: center;
  width: 38px;
  aspect-ratio: 1;
  border-radius: 50%;
  color: var(--brand-pressed);
  background: var(--oat);
}
@media (min-width: 760px) {
  .intake-layout {
    grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr);
  }
}
</style>
