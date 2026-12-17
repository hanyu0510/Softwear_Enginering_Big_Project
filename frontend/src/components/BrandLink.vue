<script setup>
defineProps({ to: { type: String, default: '/home' } })
</script>
<template>
  <RouterLink :to="to" class="wordmark" aria-label="衣搭首页"
    ><span class="logo" aria-label="衣搭 YIDA"
      ><svg viewBox="0 0 125 42">
        <path
          fill="currentColor"
          fill-rule="evenodd"
          d="M1 5h12l7 12 8-12h11L24 26v12H14V26zm40 0h10v33H41zm15 0h14C94 5 94 38 70 38H56zm10 8v17h4C81 30 81 13 70 13zM84 38 97 5h12l13 33h-11l-2-6H96l-2 6zm15-14h7l-3.5-10z"
        />
        <path fill="#ee92ce" d="M117 0q1 7 8 8-7 1-8 8-1-7-8-8 7-1 8-8" /></svg></span
  ></RouterLink>
</template>
