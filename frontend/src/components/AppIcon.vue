<script setup>
import { icons } from '../icons'
const paths = {
  undo: 'M9 5 3 11l6 6M3 11h11a6 6 0 0 1 6 6v2',
  dms: 'M21 11.5a9 9 0 0 1-13 8L3 21l1.4-5A9 9 0 1 1 21 11.5M8 12h.1m3.9 0h.1m3.9 0h.1',
  look: 'M11 3c.5 6 2 8 8 9-6 .7-7.5 3-8 9-.7-6-2.5-8.3-9-9 6.5-1 8.3-3 9-9M19 2v5m-2.5-2.5h5',
  add: 'M8 12h8m-4-4v8M9 3h6q6 0 6 6v6q0 6-6 6H9q-6 0-6-6V9q0-6 6-6',
  share: 'M20 12V4l-8 0m8 0L9 15M9 5H6q-3 0-3 3v10q0 3 3 3h10q3 0 3-3v-3',
  fold: 'M3 6h18M3 12h13M3 18h18',
  layers: 'M7 4h13v13M4 8h12v13H4z',
  more: 'M5 12h.1m6.9 0h.1m6.9 0h.1',
  globe: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2c-6 5-6 15 0 20 6-5 6-15 0-20',
  friends: 'M14 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 21a8 7 0 0 1 16 0M17 4a4 4 0 0 1 0 8m1 3q4 1 4 6',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 4v3',
  unlock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8-1',
  send: 'M3 10 21 3l-7 18-3-8-8-3Zm8 3L21 3',
  zoom: 'M4 9V4h5m6 0h5v5m0 6v5h-5M9 20H4v-5',
  sliders: 'M3 7h11m4 0h3M3 17h4m4 0h10M14 5v4h4V5zM7 15v4h4v-4z',
  camera: 'M3 7h4l2-3h6l2 3h4v13H3zM16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 6v6l4 2',
  logout: 'M11 4H4v16h7M9 12h12m-4-4 4 4-4 4',
  arrow: 'M4 12h16m-7-7 7 7-7 7',
  top: 'M12 21V4m-7 7 7-7 7 7',
  download: 'M12 3v12m-4-4 4 4 4-4M4 16v4h16v-4',
}
defineProps({ name: { type: String, required: true } })
</script>
<template>
  <svg
    class="icon"
    viewBox="0 0 24 24"
    aria-hidden="true"
    focusable="false"
    v-html="paths[name] ? `&lt;path d=&quot;${paths[name]}&quot;/&gt;` : icons[name]"
  />
</template>
