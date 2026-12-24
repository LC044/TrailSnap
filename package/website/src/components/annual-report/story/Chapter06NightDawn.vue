<template>
  <StorySlide
    :chapter-index="5"
    chapter-code="06"
    eyebrow="最晚与最早 · 深夜没睡的时刻与清晨的阳光"
    wide
    :bg-photo="activeBg"
    @enter="emit('enter', $event)"
  >
    <div class="flex flex-col gap-4 sm:gap-5">
      <!-- Top Row: Title + Interactive Night / Dawn Toggle Switch -->
      <div class="story-reveal flex flex-col sm:flex-row sm:items-end justify-between gap-3" style="--reveal-delay: 80ms">
        <div>
          <h2 class="ar-serif text-2xl sm:text-4xl font-bold text-gray-900 dark:text-white leading-tight">
            {{ mode === 'night' ? '这么晚还没睡，还记得那天在做什么吗？' : '这么早就醒了，清晨的空气一定很舒服吧' }}
          </h2>
        </div>

        <!-- Tactile Celestial Switch -->
        <div class="inline-flex p-1 rounded-full bg-[#16151C] text-white border border-white/15 shadow-lg w-fit shrink-0">
          <button
            type="button"
            class="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-xs ar-serif font-bold transition-all"
            :class="mode === 'night' ? 'bg-indigo-500 text-white shadow' : 'text-gray-300 dark:text-gray-300 hover:text-white'"
            @click="mode = 'night'"
          >
            <MoonStar class="w-3.5 h-3.5" />
            <span>深夜拍的照片 ({{ report.circadian.lateNightCount }})</span>
          </button>
          <button
            type="button"
            class="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-xs ar-serif font-bold transition-all"
            :class="mode === 'dawn' ? 'bg-amber-500 text-gray-950 shadow' : 'text-gray-300 dark:text-gray-300 hover:text-white'"
            @click="mode = 'dawn'"
          >
            <Sunrise class="w-3.5 h-3.5" />
            <span>清晨拍的照片 ({{ report.circadian.earlyDawnCount }})</span>
          </button>
        </div>
      </div>

      <!-- Full-Stage Cinema Window Frame -->
      <div
        class="story-reveal relative rounded-3xl overflow-hidden shadow-2xl border transition-colors duration-700"
        :class="mode === 'night'
          ? 'bg-[#0D0E17] border-indigo-400/25 text-white'
          : 'bg-[#211915] border-amber-400/35 text-white'"
        style="--reveal-delay: 180ms"
      >
        <div v-if="currentPhoto" class="grid grid-cols-1 md:grid-cols-12 items-stretch min-h-[300px] sm:min-h-[350px]">
          <!-- Huge Atmospheric Photo Window (8 cols) -->
          <div class="md:col-span-8 relative min-h-[230px] overflow-hidden bg-black">
            <img
              :key="currentPhoto.id"
              :src="resolveStoryMedia(currentPhoto.previewUrl)"
              :alt="mode === 'night' ? '深夜拍的照片' : '清晨拍的照片'"
              class="w-full h-full object-cover transition-transform duration-1000 hover:scale-105"
              loading="lazy"
            />
            <div class="absolute inset-0 bg-gradient-to-t from-black/80 via-black/15 to-transparent" />
            <!-- Giant Translucent Clock Watermark -->
            <div class="absolute bottom-3 left-4 ar-mono text-4xl sm:text-6xl font-black tracking-tighter text-white/95 drop-shadow-lg">
              {{ currentPhoto.timeLabel }}
            </div>
          </div>

          <!-- Midnight / Dawn Story Card (4 cols) -->
          <div class="md:col-span-4 p-5 sm:p-6 flex flex-col justify-between gap-4">
            <div class="space-y-3">
              <div class="ar-serif text-xs tracking-wider" :class="mode === 'night' ? 'text-indigo-300' : 'text-amber-300'">
                {{ mode === 'night' ? '今年凌晨拍得最晚的一张' : '今年清晨拍得最早的一张' }}
              </div>
              <div class="ar-serif text-lg sm:text-xl font-bold leading-snug">
                {{ currentPhoto.dateLabel }} {{ currentPhoto.city ? `· ${currentPhoto.city}` : '' }}
              </div>
              <p class="ar-serif text-xs sm:text-sm text-gray-200 dark:text-gray-200 leading-relaxed">
                “{{ currentPhoto.narrative || defaultMonologue }}”
              </p>
            </div>

            <!-- Peek Card to Flip to the Opposite Hour -->
            <button
              v-if="otherPhoto"
              type="button"
              class="flex items-center gap-3 p-2.5 rounded-xl bg-white/10 dark:bg-white/10 hover:bg-white/20 dark:hover:bg-white/20 border border-white/15 text-left transition-all"
              @click="mode = mode === 'night' ? 'dawn' : 'night'"
            >
              <img :src="resolveStoryMedia(otherPhoto.thumbnailUrl)" alt="" class="w-10 h-10 rounded-lg object-cover shrink-0" />
              <div class="min-w-0">
                <div class="text-[11px] ar-serif text-amber-200/85">
                  看看{{ mode === 'night' ? '清晨最早拍下的一张' : '凌晨最晚拍下的一张' }} →
                </div>
                <div class="text-xs font-bold truncate">{{ otherPhoto.timeLabel }} · {{ otherPhoto.dateLabel }}</div>
              </div>
            </button>
          </div>
        </div>

        <div v-else class="p-10 text-center ar-serif text-sm text-gray-300 dark:text-gray-300">
          {{ mode === 'night' ? '今年你作息很规律，没有在凌晨熬夜拍过照片。' : '今年你没有在清晨五六点拍过照片，把早晨都留给了好睡眠。' }}
        </div>
      </div>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { MoonStar, Sunrise } from 'lucide-vue-next'
import type { AnnualStoryReport } from '@/types/annualReport'
import StorySlide from './StorySlide.vue'
import { resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
}>()

const emit = defineEmits<{
  enter: [index: number]
}>()

const nightPhoto = computed(() => props.report.circadian.latestNightPhoto)
const dawnPhoto = computed(() => props.report.circadian.earliestDawnPhoto)
const mode = ref<'night' | 'dawn'>(nightPhoto.value ? 'night' : 'dawn')

const currentPhoto = computed(() => (mode.value === 'night' ? nightPhoto.value : dawnPhoto.value))
const otherPhoto = computed(() => (mode.value === 'night' ? dawnPhoto.value : nightPhoto.value))
const activeBg = computed(() => (currentPhoto.value ? resolveStoryMedia(currentPhoto.value.previewUrl) : null))

const defaultMonologue = computed(() =>
  mode.value === 'night'
    ? `今年你在深夜一共拍过 ${props.report.circadian.lateNightCount} 张照片。安静的夜里，这张照片替你记下了当时的心情。`
    : `清晨 ${currentPhoto.value?.timeLabel || '06:00'}，很多人还没起床，你已经拍下了这一天最早的画面。`,
)
</script>
