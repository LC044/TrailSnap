<template>
  <RouterLink :to="link" class="lm-tile lm-tile--frame">
    <span class="lm-tile-art" aria-hidden="true">
      <img v-if="framePhoto" :src="thumbnailUrl(framePhoto)" alt="" loading="lazy" @error="failedPhoto = framePhoto" />
      <i v-else></i><i></i><i></i>
    </span>
    <span class="lm-tile-body">
      <span class="lm-tile-top">
        <span class="lm-tile-icon"><Film class="h-4 w-4" /></span>
        <span class="lm-tile-tag" :class="{ 'is-done': frameReady }">{{ frameReady ? '今日已显影' : '35MM DAILY' }}</span>
      </span>
      <span class="lm-tile-text">
        <strong>一日一帧</strong>
        <span>{{ frameReady ? '今天的光影已收入胶片卷' : '每天定格一帧，连缀成年度电影' }}</span>
      </span>
      <ArrowUpRight class="lm-tile-arrow" aria-hidden="true" />
    </span>
  </RouterLink>
</template>

<script setup lang="ts">
import { computed, onActivated, onMounted, ref } from 'vue'
import { ArrowUpRight, Film } from 'lucide-vue-next'
import { dailyFrameApi } from '@/api/dailyFrame'
import { useDataRevisionStore } from '@/stores/dataRevisionStore'
import { thumbnailUrl } from '@/utils/mediaUrl'
import type { DailyFrame } from '@/types/dailyFrame'

const revisionStore = useDataRevisionStore()
const frame = ref<DailyFrame | null>(null)
const day = ref('')
const failedPhoto = ref<string | null>(null)
const frameReady = computed(() => Boolean(frame.value?.available && !frame.value.removed))
const framePhoto = computed(() => frameReady.value && frame.value?.photo_id !== failedPhoto.value ? frame.value?.photo_id ?? null : null)
const link = computed(() => frameReady.value || !day.value ? '/daily-frame' : `/daily-frame?day=${day.value}`)

let loading = false
let loadedAt = 0
let syncedPhotosRev = -1
const DAILY_FRAME_CACHE_TTL_MS = 60 * 1000
async function load(force = false) {
  if (loading) return
  const targetRev = revisionStore.revisions.photos
  const withinFallbackTtl = revisionStore.sseConnected || (Date.now() - loadedAt < DAILY_FRAME_CACHE_TTL_MS)
  if (!force && loadedAt > 0 && syncedPhotosRev === targetRev && withinFallbackTtl) return
  loading = true
  try {
    const settings = await dailyFrameApi.settings()
    day.value = settings.initialized ? settings.today || '' : ''
    frame.value = day.value ? await dailyFrameApi.day(day.value) : null
    loadedAt = Date.now()
    syncedPhotosRev = targetRev
  } catch {
    // The calendar link is still available if the daily frame request fails.
  } finally {
    loading = false
  }
}

onMounted(() => void load())
onActivated(() => void load())
</script>
