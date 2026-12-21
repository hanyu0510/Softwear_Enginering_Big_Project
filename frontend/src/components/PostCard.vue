<script setup>
import { restrictedLabel } from '../postVisibility'
import PublishedTime from './PublishedTime.vue'
import { ref, computed } from 'vue'
import { useRoute } from 'vue-router'
import { publicUserLocation } from '../router/community'
import { courseEnabled } from '../api/capabilities'
import AppIcon from './AppIcon.vue'
import AppImage from './AppImage.vue'
import PostActions from './PostActions.vue'
const props = defineProps({ post: { type: Object, required: true }, eager: Boolean, to: [String, Object] })
defineEmits(['update', 'unavailable'])
const destination = computed(() => props.to || '/posts/' + props.post.id)
const photo = computed(
  () => props.post.images?.[0]?.thumb_url || props.post.images?.[0]?.url || props.post.image_urls?.[0],
)
const route = useRoute()
const natural = ref(0)
function measure(e) {
  const image = e.target
  if (image.naturalHeight) natural.value = image.naturalWidth / image.naturalHeight
}
</script>
<template>
  <article class="post-card" :class="{ 'text-post': !photo }">
    <RouterLink
      v-if="photo"
      class="post-photo"
      @load.capture="measure"
      :data-cover="post.id"
      :to="destination"
      :style="{ '--photo-ratio': natural || post.images?.[0]?.aspect_ratio || 0.8 }"
      :aria-label="'查看' + post.title"
    >
      <AppImage :path="photo" :alt="post.title" :eager="eager" />
      <span v-if="(post.images || post.image_urls)?.length > 1" class="multi"><AppIcon name="layers" /></span>
    </RouterLink>
    <div class="post-card-content">
      <h2>
        <small v-if="restrictedLabel(post.visibility)" class="tag">{{ restrictedLabel(post.visibility) }}</small>
        <RouterLink :to="destination">{{ post.title || post.text?.slice(0, 32) }}</RouterLink>
      </h2>
      <p v-if="!photo && post.text" class="post-card-excerpt body-small">{{ post.text }}</p>
      <div v-if="post.author?.nickname || post.tags?.[0]" class="byline">
        <RouterLink
          v-if="post.author?.id && !courseEnabled"
          :to="publicUserLocation(post.author.id, route)"
          class="byline meta"
        >
          <AppImage v-if="post.author.avatar_url" class="avatar" :path="post.author.avatar_url" /><span>{{
            post.author.nickname
          }}</span>
        </RouterLink>
        <span v-else class="meta">{{ post.author?.nickname }}</span>
      </div>
      <PostActions :post="post" @update="$emit('update', $event)" @unavailable="$emit('unavailable')" />
      <PublishedTime :value="post.created_at" />
    </div>
  </article>
</template>
