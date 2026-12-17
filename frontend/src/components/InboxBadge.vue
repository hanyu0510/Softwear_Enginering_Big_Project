<script setup>
import { session } from '../api/session'
</script>
<template>
  <span v-if="session.interactionUnread || session.dmUnread" class="inbox-marker">
    <span v-if="session.interactionUnread" aria-label="互动未读">互动 {{ session.interactionUnread }}</span>
    <span v-if="session.dmUnread" aria-label="私信未读">私信 {{ session.dmUnread }}</span>
  </span>
</template>
<style scoped>
.inbox-marker { display:flex; flex-wrap:wrap; gap:4px; font-size:11px; color:var(--brand-pressed) }
@media (max-width: 980px) {
  .inbox-marker { position:absolute; top:3px; left:calc(50% + 10px); width:7px; height:7px; background:var(--brand-pressed); border-radius:50% }
  .inbox-marker span { position:absolute; clip-path:inset(100%); white-space:nowrap }
}
</style>
