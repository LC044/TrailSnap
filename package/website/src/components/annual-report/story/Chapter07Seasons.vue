<template>
  <StorySlide
    :chapter-index="6"
    chapter-code="07"
    eyebrow="四季回忆 · 春夏秋冬的不同风景"
    wide
    :bg-photo="activeBg"
    @enter="emit('enter', $event)"
  >
    <div class="flex flex-col gap-3.5 sm:gap-4">
      <div class="story-reveal flex flex-wrap items-baseline justify-between gap-2" style="--reveal-delay: 80ms">
        <h2 class="ar-serif text-2xl sm:text-3xl font-bold text-gray-900 dark:text-white">
          一年四季里，你在 <span class="text-amber-700 dark:text-amber-300">{{ report.seasons.favoriteSeason }}天</span> 拍下的照片最多
        </h2>
        <span class="text-xs ar-serif text-gray-600 dark:text-gray-300">点击切换春夏秋冬</span>
      </div>

      <!-- Oriental Accordion Folding Screen (Desktop: Horizontal Accordion; Mobile: Tabs + Magazine Collage) -->
      <!-- Mobile Season Selector -->
      <div class="flex sm:hidden gap-1.5 story-reveal" style="--reveal-delay: 120ms">
        <button
          v-for="item in report.seasons.items"
          :key="item.key"
          type="button"
          class="flex-1 py-1.5 rounded-xl ar-serif text-xs font-bold border transition-all"
          :class="selectedKey === item.key
            ? 'bg-[#1A1816] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#1A1816] border-transparent shadow'
            : 'bg-white/75 dark:bg-black/45 text-gray-700 dark:text-gray-200 border-gray-900/10 dark:border-white/15'"
          @click="selectSeason(item.key, item.dominantHex)"
        >
          {{ item.name }} · {{ item.cameraCount > 0 ? item.cameraCount : item.photoCount }}
        </button>
      </div>

      <!-- Desktop 4-Panel Folding Screen -->
      <div class="story-reveal hidden sm:flex h-[390px] gap-2.5 w-full" style="--reveal-delay: 160ms">
        <div
          v-for="item in report.seasons.items"
          :key="item.key"
          class="relative rounded-2xl overflow-hidden border border-black/15 dark:border-white/15 shadow-xl cursor-pointer transition-all duration-700 ease-out"
          :class="selectedKey === item.key ? 'flex-[4.6]' : 'flex-[0.85] hover:flex-[1.05]'"
          @click="selectSeason(item.key, item.dominantHex)"
        >
          <!-- Collapsed Vertical Bookmark State -->
          <template v-if="selectedKey !== item.key">
            <img
              v-if="item.photos[0]"
              :src="resolveStoryMedia(item.photos[0].previewUrl)"
              alt=""
              class="w-full h-full object-cover brightness-[0.55] transition-transform duration-700 hover:scale-105"
              loading="lazy"
            />
            <div v-else class="w-full h-full bg-[#1C1A18]" />
            <div class="absolute inset-0 bg-gradient-to-b from-black/50 via-transparent to-black/75 flex flex-col items-center justify-between py-5 text-white">
              <span class="ar-serif text-2xl font-black">{{ item.name }}</span>
              <span class="ar-serif ar-vertical-poem text-xs text-white/85">{{ item.title.replace(' · ', '') }}</span>
              <span class="ar-mono text-[11px] text-amber-200">{{ item.cameraCount > 0 ? item.cameraCount : item.photoCount }}张</span>
            </div>
          </template>

          <!-- Expanded Season Magazine Collage -->
          <template v-else>
            <div class="w-full h-full grid grid-cols-12 gap-2 p-3 bg-[#171514] text-white">
              <!-- Hero Photo (7 cols) -->
              <div class="col-span-7 relative rounded-xl overflow-hidden bg-black">
                <img
                  v-if="item.photos[0]"
                  :src="resolveStoryMedia(item.photos[0].previewUrl)"
                  alt=""
                  class="w-full h-full object-cover"
                  loading="lazy"
                />
                <div class="absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-black/25" />
                <div class="absolute top-3 left-3 flex items-center gap-2">
                  <span class="px-2.5 py-0.5 rounded bg-black/60 ar-serif text-xs text-amber-200 border border-amber-300/30">
                    {{ item.title }} ({{ item.monthsLabel }})
                  </span>
                  <span v-if="item.topCity" class="px-2 py-0.5 rounded bg-white/15 dark:bg-white/15 text-[11px]">
                    {{ item.topCity }}
                  </span>
                </div>
                <div class="absolute bottom-3 left-3.5 right-3.5">
                  <p class="ar-serif text-sm text-white/95 leading-snug">“{{ item.poem }}”</p>
                  <div class="mt-1.5 flex flex-wrap gap-1.5">
                    <span v-for="t in item.topTags" :key="t" class="text-[10px] ar-mono text-amber-300/90">#{{ t }}</span>
                  </div>
                </div>
              </div>

              <!-- Supporting Photo Stack (5 cols, flex-1 adapts cleanly if < 4 photos) -->
              <div v-if="item.photos.length > 1" class="col-span-5 flex flex-col gap-2">
                <div
                  v-for="sub in item.photos.slice(1, 4)"
                  :key="sub.id"
                  class="relative flex-1 min-h-0 rounded-xl overflow-hidden bg-gray-900 dark:bg-gray-900"
                >
                  <img :src="resolveStoryMedia(sub.previewUrl)" alt="" class="w-full h-full object-cover" loading="lazy" />
                  <span class="absolute bottom-1.5 right-2 text-[10px] ar-date-burn">{{ sub.dateLabel }}</span>
                </div>
              </div>
            </div>
          </template>
        </div>
      </div>

      <!-- Mobile Magazine Collage -->
      <div v-if="currentSeason" class="sm:hidden rounded-2xl p-3 bg-[#171514] text-white space-y-2.5 shadow-xl">
        <div class="flex items-center justify-between">
          <span class="ar-serif text-base font-bold text-amber-200">{{ currentSeason.title }}</span>
          <span v-if="currentSeason.topCity" class="text-xs text-gray-300 dark:text-gray-300">{{ currentSeason.topCity }}</span>
        </div>
        <div v-if="currentSeason.photos.length" class="grid grid-cols-2 gap-2">
          <div
            v-for="p in currentSeason.photos.slice(0, 4)"
            :key="p.id"
            class="relative aspect-[4/3] rounded-xl overflow-hidden bg-black"
          >
            <img :src="resolveStoryMedia(p.previewUrl)" alt="" class="w-full h-full object-cover" loading="lazy" />
          </div>
        </div>
        <p class="ar-serif text-xs text-gray-200 dark:text-gray-200">“{{ currentSeason.poem }}”</p>
      </div>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { AnnualStoryReport } from '@/types/annualReport'
import StorySlide from './StorySlide.vue'
import { resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
}>()

const emit = defineEmits<{
  enter: [index: number]
  accent: [hex: string]
}>()

const defaultKey = computed(() => {
  const fav = props.report.seasons.items.find(it => it.name === props.report.seasons.favoriteSeason && it.photos.length > 0)
  return fav?.key || props.report.seasons.items.find(it => it.photos.length > 0)?.key || 'spring'
})

const selectedKey = ref(defaultKey.value)
watch(defaultKey, (v) => {
  selectedKey.value = v
})

const currentSeason = computed(() =>
  props.report.seasons.items.find(it => it.key === selectedKey.value) || props.report.seasons.items[0],
)

const activeBg = computed(() => {
  const p = currentSeason.value?.photos?.[0]
  return p ? resolveStoryMedia(p.previewUrl) : null
})

function selectSeason(key: string, hex: string) {
  selectedKey.value = key
  if (hex) emit('accent', hex)
}
</script>
