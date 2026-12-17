<script setup>
import { useRoute } from 'vue-router'
import { wardrobeBack, savedOutfitsBack, wishlistLocation } from '../router/wardrobe'

const route = useRoute()
</script>

<template>
  <nav class="wardrobe-section-nav" aria-label="衣橱分区">
    <RouterLink :to="wardrobeBack(route)">我的衣物</RouterLink>
    <RouterLink :to="savedOutfitsBack(route)">已保存穿搭</RouterLink>
    <RouterLink :to="wishlistLocation(route.query)">心愿衣橱</RouterLink>
  </nav>
</template>

<style scoped>
.wardrobe-section-nav {
  display: flex;
  gap: 10px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--line);
}
.wardrobe-section-nav a {
  display: grid;
  place-items: center;
  min-height: var(--touch);
  padding-inline: 14px;
  border-bottom: 2px solid transparent;
  color: var(--muted);
}
.wardrobe-section-nav a[aria-current='page'] {
  border-color: var(--brand);
  color: var(--brand-pressed);
  font-weight: 650;
}
</style>
