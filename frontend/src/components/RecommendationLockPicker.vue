<script setup>
import { computed, ref, watch } from 'vue'
import { labelFor } from '../api/wardrobe'
import { recommendationLockLimit } from '../recommendationConditions'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppImage from './AppImage.vue'
import AppSheet from './AppSheet.vue'
import SavedOutfitPicker from './SavedOutfitPicker.vue'
import StatusPanel from './StatusPanel.vue'

const props = defineProps({
  excludeAccessories: Boolean,
  mixed: Boolean,
  selected: { type: Array, required: true },
  wishes: { type: Array, required: true },
  wishBusy: Boolean,
  wishError: String,
})
const emit = defineEmits(['confirm', 'retry'])
const open = defineModel({ type: Boolean, default: false })
const source = ref('owned')
const filter = ref('')
const pending = ref([])
watch(open, (value) => {
  if (value) {
    pending.value = [...props.selected]
    filter.value = ''
  }
})
function toggle(item) {
  const index = pending.value.findIndex((x) => x.source === item.source && x.id === item.id)
  if (index !== -1) pending.value.splice(index, 1)
  else if (pending.value.length < recommendationLockLimit) pending.value.push(item)
}
function confirm() {
  emit('confirm', [...pending.value])
  open.value = false
}
const ownedIds = computed(() =>
  pending.value.filter((item) => item.source === 'owned').map((item) => item.id),
)
const wishIds = computed(() => pending.value.filter((item) => item.source === 'wish').map((item) => item.id))
const displayedWishes = computed(() => {
  const keyword = filter.value.trim().toLowerCase()
  return props.wishes.filter((wish) => !keyword || wish.snapshot?.name?.toLowerCase().includes(keyword))
})
watch(
  () => props.mixed,
  (mixed) => {
    if (!mixed) source.value = 'owned'
  },
)

function wishDisabled(wish) {
  return (
    !wish.available ||
    (props.excludeAccessories && wish.snapshot?.category === 'accessory') ||
    !wish.snapshot?.category ||
    (pending.value.length >= recommendationLockLimit && !wishIds.value.includes(wish.id))
  )
}
</script>

<template>
  <AppSheet v-model="open" title="指定想搭配的衣物">
    <div class="stack">
      <div v-if="mixed" class="choice-wrap" role="group" aria-label="指定衣物的来源">
        <button type="button" class="choice" :aria-pressed="source === 'owned'" @click="source = 'owned'">
          <span>我的衣橱</span>
        </button>
        <button type="button" class="choice" :aria-pressed="source === 'wish'" @click="source = 'wish'">
          <span>心愿衣橱</span>
        </button>
      </div>
      <SavedOutfitPicker
        v-show="source === 'owned'"
        :active="open && source === 'owned'"
        :selected-ids="ownedIds"
        :selection-limit="recommendationLockLimit - wishIds.length"
        require-category
        :exclude-accessories="excludeAccessories"
        @select="item => { toggle({ source: 'owned', id: item.id, category: item.category, name: item.name, thumb: item.thumb_url || item.image_url }) }"
      />
      <template v-if="source === 'wish'">
        <StatusPanel v-if="wishBusy" loading title="正在读取心愿衣橱" />
        <StatusPanel
          v-else-if="wishError"
          error
          retry
          title="心愿衣橱暂不可用"
          :message="wishError"
          @retry="emit('retry')"
        />
        <p v-else-if="!wishes.length" class="body-small muted">心愿衣橱为空，仍可指定本人衣物。</p>
        <template v-else>
          <input
            v-if="wishes.length > 4"
            v-model="filter"
            class="control"
            type="search"
            aria-label="搜索心愿名称"
            placeholder="搜索当前心愿衣物"
          />
          <ul v-if="displayedWishes.length" class="recommend-wish-cards">
            <li v-for="wish in displayedWishes" :key="wish.id">
              <button
                type="button"
                class="recommend-wish-card"
                :aria-pressed="wishIds.includes(wish.id)"
                :disabled="wishDisabled(wish)"
                @click="
                  toggle({
                    source: 'wish',
                    id: wish.id,
                    category: wish.snapshot.category,
                    name: wish.snapshot.name,
                    thumb: wish.snapshot.thumb_url || wish.snapshot.image_url,
                  })
                "
              >
                <span class="recommend-wish-photo">
                  <AppImage
                    :path="wish.available ? wish.snapshot?.thumb_url || wish.snapshot?.image_url : undefined"
                  />
                  <span v-if="wishIds.includes(wish.id)" class="recommend-wish-mark"
                    ><AppIcon name="check" />已选</span
                  >
                </span>
                <span class="recommend-wish-copy">
                  <strong>{{ wish.snapshot?.name || '心愿衣物' }}</strong>
                  <small>{{
                    !wish.available
                      ? '原衣物暂不可用'
                      : !wish.snapshot?.category
                        ? '来源衣物缺少分类'
                        : labelFor('categories', wish.snapshot.category)
                  }}</small>
                </span>
              </button>
            </li>
          </ul>
          <p v-else class="body-small muted">没有名称匹配的心愿衣物。</p>
        </template>
      </template>
      <div class="actions" aria-label="指定衣物预览">
        <button
          v-for="item in pending"
          :key="item.source + item.id"
          class="text-button"
          @click="toggle(item)"
          :aria-label="'移除' + item.name"
        >
          <AppImage v-if="item.thumb" class="avatar medium" :path="item.thumb" />{{ item.name }} ×
        </button>
      </div>
      <div class="recommend-lock-footer">
        <p class="body-small muted" role="status">
          已指定 {{ pending.length }} / {{ recommendationLockLimit }} 件
        </p>
        <button type="button" class="text-button" @click="pending = []">清空</button
        ><button type="button" class="text-button" @click="open = false">取消</button
        ><AppButton @click="confirm">完成选择</AppButton>
      </div>
    </div>
  </AppSheet>
</template>

<style scoped>
.recommend-wish-cards {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  list-style: none;
  padding: 0;
  margin: 0;
}
.recommend-wish-card {
  display: grid;
  grid-template-rows: auto 1fr;
  width: 100%;
  height: 100%;
  padding: 4px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  text-align: start;
  background: var(--white);
}
.recommend-wish-card[aria-pressed='true'] {
  border-color: var(--brand);
  background: var(--oat);
}
.recommend-wish-card:disabled {
  color: var(--muted);
}
.recommend-wish-card .image-frame {
  aspect-ratio: 1.2;
  border-radius: 5px;
}
.recommend-wish-card :deep(img) {
  object-fit: contain;
}
.recommend-wish-photo {
  position: relative;
}
.recommend-wish-mark {
  position: absolute;
  inset: 5px 5px auto auto;
  display: inline-flex;
  gap: 3px;
  align-items: center;
  padding: 2px 6px;
  border-radius: 4px;
  color: var(--white);
  background: var(--brand-pressed);
  font-size: 0.75rem;
}
.recommend-wish-mark .icon {
  width: 13px;
  height: 13px;
}
.recommend-wish-copy {
  display: grid;
  align-content: start;
  gap: 2px;
  padding: 5px;
  overflow-wrap: anywhere;
  font-size: 0.875rem;
}
.recommend-lock-footer {
  position: sticky;
  bottom: 0;
  z-index: 1;
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 0;
  border-top: 1px solid var(--line);
  background: var(--white);
}
</style>
