<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { labelFor } from '../api/wardrobe'
import { wishlistItemLocation } from '../router/wardrobe'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppImage from './AppImage.vue'
import ItemColorLabel from './ItemColorLabel.vue'

const props = defineProps({ wish: { type: Object, required: true }, busy: Boolean, needsReview: Boolean })
defineEmits(['copy', 'remove', 'reviewed'])
const route = useRoute()
const name = computed(() => props.wish.snapshot?.name || '衣物名称不可用')
const color = computed(() => props.wish.snapshot?.color)
const image = computed(() => props.wish.available
  ? props.wish.snapshot?.thumb_url || props.wish.snapshot?.image_url : undefined)
</script>

<template>
  <article class="item-card wish-card" :aria-labelledby="wish.id + '-name'">
    <RouterLink v-if="wish.available" :to="wishlistItemLocation(route.query, wish.source_item_id)"
      :aria-label="'查看原衣物 ' + name">
      <AppImage class="item-image" :path="image" />
    </RouterLink>
    <div v-else class="item-image wish-unavailable">
      <AppIcon name="image" />
      <span class="body-small">原衣物暂不可用</span>
    </div>
    <div class="item-card-copy">
      <h2 :id="wish.id + '-name'">{{ name }}</h2>
      <p class="wish-attributes meta wrap">
        <span>{{ labelFor('categories', wish.snapshot?.category) }}</span>
        <ItemColorLabel v-if="color" :name="labelFor('colors', color)" />
      </p>
      <p class="meta">{{ wish.available ? '来自他人分享' : '以下是加入心愿时的信息' }}</p>
      <p v-if="needsReview" class="body-small muted">请先确认上次是否复制成功。</p>
    </div>
    <div class="wish-actions">
      <AppButton v-if="needsReview && wish.available" variant="secondary" :disabled="busy"
        @click="$emit('reviewed')">已核对，继续</AppButton>
      <AppButton v-else variant="secondary" :disabled="busy || !wish.available"
        @click="$emit('copy')">{{ wish.available ? '复制到我的衣橱' : '暂不可复制' }}</AppButton>
      <button v-if="needsReview && !wish.available" type="button" class="text-button" :disabled="busy"
        @click="$emit('reviewed')">已核对，继续</button>
      <button type="button" class="text-button" :disabled="busy" :aria-label="'移出心愿 ' + name"
        @click="$emit('remove')">移出心愿</button>
    </div>
  </article>
</template>

<style scoped>
.wish-card { display: grid; grid-template-rows: auto 1fr auto; align-self: stretch; border: 1px solid var(--line); }
.wish-card .item-image { aspect-ratio: 5 / 4; height: auto; }
.wish-card :deep(img) { object-fit: contain; }
.wish-unavailable { display: grid; align-content: center; justify-items: center; gap: 5px; padding: 8px; text-align: center; color: var(--muted); background: var(--paper); border-bottom: 1px solid var(--line); }
.wish-attributes { display: flex; flex-wrap: wrap; gap: 2px 8px; }
.wish-actions { display: grid; grid-template-columns: minmax(0, 1fr); gap: 2px; padding: 0 9px 8px; }
.wish-actions .button { width: 100%; min-width: 0; padding-inline: 6px; white-space: normal; }
.wish-actions .text-button { justify-self: start; min-height: var(--touch); color: var(--muted); font-size: .8125rem; }
</style>
