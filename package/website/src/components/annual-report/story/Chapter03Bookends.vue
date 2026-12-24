<template>
  <StorySlide
    :chapter-index="2"
    chapter-code="03"
    eyebrow="一头一尾 · 今年的第一张与最近一张照片"
    wide
    :bg-photo="heroBg"
    @enter="emit('enter', $event)"
  >
    <div class="flex flex-col gap-4 sm:gap-6">
      <div class="story-reveal flex flex-col sm:flex-row sm:items-end justify-between gap-2" style="--reveal-delay: 80ms">
        <div>
          <h2 class="ar-serif text-2xl sm:text-4xl font-bold text-gray-900 dark:text-white leading-tight">
            还记得年初拍下的第一张照片吗？
          </h2>
          <p class="text-xs sm:text-sm text-gray-600 dark:text-gray-300 mt-1">
            从今年第一张照片到最近一张，跨过了
            <strong class="ar-mono text-amber-700 dark:text-amber-300">{{ report.bookends.spanDays }}</strong>
            天 · 点击照片可切换查看
          </p>
        </div>
        <span class="ar-serif text-xs text-amber-700 dark:text-amber-300 tracking-wider">
          跨越 {{ report.bookends.spanDays }} 天
        </span>
      </div>

      <!-- Overlapping Staggered Film Prints Stage -->
      <div class="story-reveal relative grid grid-cols-1 md:grid-cols-12 gap-3.5 sm:gap-5 items-center py-0.5" style="--reveal-delay: 180ms">
        <!-- Print A: First Shutter -->
        <article
          v-if="firstPhoto"
          class="md:col-span-6 ar-polaroid relative cursor-pointer transition-all duration-500 !pb-4 sm:!pb-6"
          :class="focused === 'first' ? 'z-20 md:scale-[1.02] md:-rotate-1' : 'z-10 opacity-90 md:-rotate-2 hover:opacity-100'"
          @click="focused = 'first'"
        >
          <span class="ar-washi-tape" />
          <div class="relative aspect-[16/9] sm:aspect-[16/10] max-h-[180px] sm:max-h-none overflow-hidden bg-black">
            <img
              :src="resolveStoryMedia(firstPhoto.previewUrl)"
              :alt="`${report.year} 第一张照片`"
              class="w-full h-full object-cover"
              loading="lazy"
            />
            <div class="absolute top-2.5 left-2.5 px-2.5 py-0.5 bg-black/70 text-amber-200 text-[11px] ar-serif">
              今年第一张
            </div>
            <!-- Authentic 90s Analog Quartz Date Burn -->
            <div class="absolute bottom-2.5 right-3 ar-date-burn text-xs sm:text-sm">
              '{{ formatQuartzDate(firstPhoto.takenAt) }}
            </div>
          </div>
          <div class="mt-3 space-y-1 px-1">
            <div class="flex items-center justify-between text-[11px] ar-mono text-[#6E655C]">
              <span>{{ firstPhoto.takenAt }}</span>
              <span>{{ firstPhoto.city || firstPhoto.camera || '年初' }}</span>
            </div>
            <p class="ar-serif text-xs sm:text-sm text-[#231F1C] line-clamp-2 leading-relaxed">
              “{{ firstPhoto.narrative || `这是你在 ${report.year} 年拍下的第一张照片，这一年的故事就从这里开始了。` }}”
            </p>
          </div>
        </article>

        <!-- Print B: Latest Frame -->
        <article
          v-if="lastPhoto"
          class="md:col-span-6 ar-polaroid relative cursor-pointer transition-all duration-500 !pb-4 sm:!pb-6"
          :class="focused === 'last' ? 'z-20 md:scale-[1.02] md:rotate-1' : 'z-10 opacity-90 md:rotate-2 hover:opacity-100'"
          @click="focused = 'last'"
        >
          <span class="ar-washi-tape" />
          <div class="relative aspect-[16/9] sm:aspect-[16/10] max-h-[180px] sm:max-h-none overflow-hidden bg-black">
            <img
              :src="resolveStoryMedia(lastPhoto.previewUrl)"
              :alt="`${report.year} 最近一张照片`"
              class="w-full h-full object-cover"
              loading="lazy"
            />
            <div class="absolute top-2.5 left-2.5 px-2.5 py-0.5 bg-black/70 text-amber-200 text-[11px] ar-serif">
              最近一张
            </div>
            <div class="absolute bottom-2.5 right-3 ar-date-burn text-xs sm:text-sm">
              '{{ formatQuartzDate(lastPhoto.takenAt) }}
            </div>
          </div>
          <div class="mt-3 space-y-1 px-1">
            <div class="flex items-center justify-between text-[11px] ar-mono text-[#6E655C]">
              <span>{{ lastPhoto.takenAt }}</span>
              <span>{{ lastPhoto.city || lastPhoto.camera || '最近' }}</span>
            </div>
            <p class="ar-serif text-xs sm:text-sm text-[#231F1C] line-clamp-2 leading-relaxed">
              “{{ lastPhoto.narrative || '不知不觉一年快要走完，好在当时的画面被你留了下来。' }}”
            </p>
          </div>
        </article>
      </div>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AnnualStoryReport } from '@/types/annualReport'
import StorySlide from './StorySlide.vue'
import { resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
}>()

const emit = defineEmits<{
  enter: [index: number]
}>()

const focused = ref<'first' | 'last'>('first')
const firstPhoto = computed(() => props.report.bookends.firstPhoto)
const lastPhoto = computed(() => props.report.bookends.lastPhoto)

const heroBg = computed(() => {
  const active = focused.value === 'first' ? firstPhoto.value : lastPhoto.value
  return active ? resolveStoryMedia(active.previewUrl) : null
})

function formatQuartzDate(takenAt?: string | null): string {
  if (!takenAt) return '26 01 01'
  const datePart = takenAt.split(' ')[0] || ''
  const [y, m, d] = datePart.split('-')
  if (!y || !m || !d) return '26 01 01'
  return `${y.slice(-2)} ${m} ${d}`
}
</script>
