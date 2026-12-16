<script setup>
defineProps({
  light: { type: Boolean, default: false },
  compact: { type: Boolean, default: false },
})
</script>

<template>
  <span class="yida-logo" :class="{ 'is-light': light, 'is-compact': compact }" aria-label="YIDA">
    <svg v-if="compact" class="logo-svg is-compact" viewBox="0 0 42 36" role="img" aria-hidden="true">
      <path
        :fill="light ? '#FFFFFF' : '#251020'"
        d="M2 5h10.2l6.8 11.4L25.8 5H36L23.6 23.8V33h-9.2v-9.2L2 5Z"
      />
      <path
        fill="#F38BC0"
        d="M35.5 0.5C36.1 4.2 37.8 5.9 41.5 6.5C37.8 7.1 36.1 8.8 35.5 12.5C34.9 8.8 33.2 7.1 29.5 6.5C33.2 5.9 34.9 4.2 35.5 0.5Z"
      />
    </svg>
    <svg v-else class="logo-svg" viewBox="0 0 156 38" role="img" aria-hidden="true">
      <!-- Y -->
      <path
        :fill="light ? '#FFFFFF' : '#251020'"
        d="M2 7h10.5l7.1 11.6L26.7 7h10.4L24.2 25.4V35h-9.3v-9.6L2 7Z"
      />
      <!-- I -->
      <rect :fill="light ? '#FFFFFF' : '#251020'" x="42" y="7" width="9.4" height="28" />
      <!-- D -->
      <path
        :fill="light ? '#FFFFFF' : '#251020'"
        fill-rule="evenodd"
        d="M58.5 7h15.2c9.8 0 16.3 5.5 16.3 14s-6.5 14-16.3 14H58.5V7Zm9.4 7.5v13h5.3c4.7 0 7.4-2.4 7.4-6.5s-2.7-6.5-7.4-6.5h-5.3Z"
      />
      <!-- A -->
      <path
        :fill="light ? '#FFFFFF' : '#251020'"
        fill-rule="evenodd"
        d="M107.2 7h9.8l12.6 28h-10l-2.3-5.6h-10.6L104.4 35H94.6L107.2 7Zm2 15.6h5.6l-2.8-7.2-2.8 7.2Z"
      />
      <!-- 粉色四角星 -->
      <path
        fill="#F38BC0"
        d="M139.5 1C140.4 6.2 142.8 8.6 148 9.5C142.8 10.4 140.4 12.8 139.5 18C138.6 12.8 136.2 10.4 131 9.5C136.2 8.6 138.6 6.2 139.5 1Z"
      />
    </svg>
  </span>
</template>

<style scoped>
.yida-logo { display: inline-flex; align-items: center; line-height: 0; user-select: none; }
.logo-svg { height: 28px; width: auto; display: block; }
.logo-svg.is-compact { height: 26px; }
</style>
