<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { publicUserLocation } from '../router/community'
import { courseEnabled } from '../api/capabilities'
import AppImage from './AppImage.vue'
import PostActions from './PostActions.vue'
const props = defineProps({ post: { type: Object, required: true }, eager: Boolean, to: [String, Object] })
defineEmits(['update', 'unavailable'])
const destination = computed(() => props.to || '/posts/' + props.post.id)
const photo = computed(() => props.post.images?.[0]?.thumb_url || props.post.images?.[0]?.url || props.post.image_urls?.[0])
const route = useRoute()
</script>
<template>
  <article class="post-card" :class="{ 'text-post': !photo }">
    <RouterLink v-if="photo" class="post-photo" :to="destination" :style="{ '--photo-ratio': post.images?.[0]?.aspect_ratio || 0.8 }" :aria-label="'查看' + post.title">
      <AppImage :path="photo" :alt="post.title" :eager="eager" />
    </RouterLink>
    <div class="post-card-content">
      <h2><RouterLink :to="destination">{{ post.title }}</RouterLink></h2>
      <p v-if="!photo && post.text" class="post-card-excerpt body-small">{{ post.text }}</p>
      <div v-if="post.author?.nickname || post.tags?.[0]" class="byline">
        <RouterLink v-if="post.author?.id && !courseEnabled" :to="publicUserLocation(post.author.id, route)" class="byline meta">
          <AppImage v-if="post.author.avatar_url" class="avatar" :path="post.author.avatar_url" /><span>{{ post.author.nickname }}</span>
        </RouterLink>
        <span v-else class="meta">{{ post.author?.nickname }}</span>
        <RouterLink v-if="post.tags?.[0] && !courseEnabled" :to="{ path: '/home', query: { tag: post.tags[0] } }" class="tag card-tag">#{{ post.tags[0] }}</RouterLink>
        <span v-else-if="post.tags?.[0]" class="meta">{{ post.tags[0] }}</span>
      </div>
      <PostActions :post="post" @update="$emit('update', $event)" @unavailable="$emit('unavailable')" />
    </div>
  </article>
</template>

<style scoped>
.post-card { border: 1px solid var(--line); border-radius: var(--radius); }
.post-card-content { min-width: 0; }
.text-post .post-card-content { padding-top: 12px; }
.text-post h2 a { min-height: 2.25rem; }
.card-tag { max-width: 100%; overflow-wrap: anywhere; color: var(--brand-pressed); }
.post-card .byline a { min-width: 0; }
</style>
