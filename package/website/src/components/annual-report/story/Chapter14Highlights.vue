<template>
  <StorySlide
    :chapter-index="13"
    chapter-code="14"
    eyebrow="难忘的一天 · 今年拍照最多的日子"
    wide
    :bg-photo="activeBg"
    @enter="emit('enter', $event)"
  >
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 lg:gap-5 items-center">
      <!-- Left 7 Cols: Photo Strip of Busiest Day -->
      <div class="lg:col-span-7 space-y-2.5">
        <div class="story-reveal space-y-1" style="--reveal-delay: 80ms">
          <div class="flex flex-wrap items-center gap-2">
            <span class="ar-seal text-xs">拍照最多的一天</span>
            <span v-if="h.dailyFramesCount > 0" class="ar-serif text-xs text-amber-800 dark:text-amber-300">
              · 全年记录了 {{ h.dailyFramesCount }} 张每日代表照片
            </span>
          </div>
          <h2 class="ar-serif text-xl sm:text-3xl font-bold text-gray-900 dark:text-white leading-snug">
            <template v-if="h.busiestDay">
              <span class="text-amber-700 dark:text-amber-300">{{ formatChineseMonthDay(h.busiestDay) }}</span> 那天，你一共拍了 <span class="ar-mono">{{ h.busiestDayCount }}</span> 张照片
            </template>
            <template v-else>
              那些开心和难忘的时刻，都被照片留了下来
            </template>
          </h2>
        </div>

        <!-- Photo Grid Strip with dark timestamp vignette protection -->
        <div class="story-reveal ar-film-strip rounded-2xl px-3.5" style="--reveal-delay: 160ms">
          <div class="flex items-center justify-between text-[10px] ar-serif text-amber-300/85 mb-1.5">
            <span>{{ formatChineseMonthDay(h.busiestDay) || report.year }} · 当天拍下的画面</span>
            <span>{{ (!privacyMask && h.busiestDayCity) ? h.busiestDayCity : '难忘的一天' }}</span>
          </div>
          <div class="grid grid-cols-2 gap-2.5">
            <div
              v-for="(photo, idx) in busiestPhotos"
              :key="photo.id"
              class="relative aspect-[16/10] rounded-[3px] overflow-hidden bg-black"
              :class="idx === 0 ? 'ring-2 ring-[#E05A47]' : ''"
            >
              <img :src="resolveStoryMedia(photo.previewUrl)" alt="" class="w-full h-full object-cover" loading="lazy" />
              <div class="pointer-events-none absolute inset-x-0 bottom-0 h-8 bg-gradient-to-t from-black/75 to-transparent" />
              <span v-if="idx === 0" class="absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded bg-[#C84B3A] text-white text-[9px] ar-serif">
                ★ 当天精选
              </span>
              <span class="absolute bottom-1 right-2 ar-date-burn text-[10px]">{{ photo.timeLabel }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Right 5 Cols: Travel Memories & Diary Notes -->
      <div class="lg:col-span-5 story-reveal" style="--reveal-delay: 240ms">
        <div class="rounded-2xl p-4 sm:p-5 bg-[#FAF6EC] dark:bg-[#191715] text-[#221E1B] dark:text-[#F2ECE1] border border-black/10 dark:border-white/15 shadow-xl space-y-3.5">
          <div class="flex items-center justify-between border-b border-dashed border-[#C7BCA9] dark:border-white/15 pb-2">
            <span class="ar-serif text-sm font-bold">今年的旅行与生活回忆</span>
            <span v-if="h.activeChapters[0]" class="ar-seal text-[11px]">《{{ h.activeChapters[0].title }}》</span>
          </div>

          <!-- Interactive Memory Journey Bookmarks -->
          <div v-if="h.featuredMemories.length > 0" class="space-y-2">
            <div class="ar-serif text-xs text-[#9A4B38] dark:text-amber-300 font-bold">
              今年留下的 {{ h.memoriesCount }} 段美好回忆
            </div>
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="(mem, mIdx) in h.featuredMemories.slice(0, 3)"
                :key="mem.id"
                type="button"
                class="px-2.5 py-1 rounded-lg text-xs ar-serif border transition-all text-left"
                :class="activeMemIdx === mIdx
                  ? 'bg-[#1D1A17] dark:bg-[#F2ECE1] text-[#F2ECE1] dark:text-[#1D1A17] border-transparent font-bold'
                  : 'bg-black/5 dark:bg-white/10 border-transparent opacity-80 hover:opacity-100'"
                @click="activeMemIdx = mIdx"
              >
                {{ maskMemoryTitle(mem.title) }}
              </button>
            </div>

            <div v-if="activeMemory" class="flex items-center gap-3 p-2.5 rounded-xl bg-black/5 dark:bg-white/5">
              <img
                v-if="activeMemory.coverUrl"
                :src="resolveStoryMedia(activeMemory.coverUrl)"
                alt=""
                class="w-12 h-12 rounded-lg object-cover shrink-0 bg-gray-300 dark:bg-gray-800"
                loading="lazy"
              />
              <div class="min-w-0">
                <div class="ar-serif text-xs font-bold truncate">{{ maskMemoryTitle(activeMemory.title) }}</div>
                <div class="ar-mono text-[10px] opacity-70 mt-0.5">{{ activeMemory.dateRange }}</div>
                <p v-if="activeMemory.story && !privacyMask" class="ar-serif text-[11px] opacity-85 line-clamp-1 mt-0.5">
                  {{ activeMemory.story }}
                </p>
              </div>
            </div>
          </div>

          <!-- Handwritten-Feel Diary Excerpt -->
          <div v-if="h.diaryCaptions.length > 0" class="pt-1 space-y-1">
            <div class="ar-serif text-xs font-bold text-[#9A4B38] dark:text-amber-300">随手写下的心情记录</div>
            <blockquote class="ar-serif text-xs leading-relaxed italic pl-3 border-l-2 border-[#C84B3A]">
              “{{ privacyMask ? '那天的阳光很好，沿途遇见的风景都被收进了相册。' : h.diaryCaptions[0].caption }}”
              <footer class="ar-serif text-[11px] not-italic opacity-70 mt-0.5">
                — {{ formatChineseMonthDay(h.diaryCaptions[0].day) }}
              </footer>
            </blockquote>
          </div>
        </div>
      </div>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AnnualStoryReport } from '@/types/annualReport'
import StorySlide from './StorySlide.vue'
import { formatChineseMonthDay, resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
  privacyMask?: boolean
}>()

const emit = defineEmits<{
  enter: [index: number]
}>()

const activeMemIdx = ref(0)
const h = computed(() => props.report.highlights)
const activeMemory = computed(() => h.value.featuredMemories[activeMemIdx.value] || h.value.featuredMemories[0])

const busiestPhotos = computed(() =>
  (h.value.busiestDayPhotos?.length ? h.value.busiestDayPhotos : props.report.overview.coverPhotos).slice(0, 4),
)
const activeBg = computed(() => (busiestPhotos.value[0] ? resolveStoryMedia(busiestPhotos.value[0].previewUrl) : null))

function maskMemoryTitle(title: string): string {
  if (!props.privacyMask || !title) return title
  const parts = title.split('·')
  return parts.length > 1 ? `${parts[0].trim()} · 出行回忆` : '一段美好回忆'
}
</script>
