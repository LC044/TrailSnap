<template>
  <StorySlide
    :chapter-index="7"
    chapter-code="08"
    eyebrow="年度色彩 · 这一年照片里的主色调"
    wide
    :bg-photo="activeBg"
    @enter="handleEnter"
  >
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
      <!-- Left 6 Cols: Album Jacket + Spinning Colored Vinyl Turntable -->
      <div class="lg:col-span-6 flex flex-col items-center">
        <div class="story-reveal relative flex items-center justify-center w-full max-w-[360px] h-56 sm:h-[268px]" style="--reveal-delay: 100ms">
          <!-- Album Cover Sleeve -->
          <div class="relative z-20 w-44 h-44 sm:w-52 sm:h-52 rounded-xl overflow-hidden shadow-2xl border border-white/25 bg-gray-900 dark:bg-gray-900 -translate-x-7 sm:-translate-x-9">
            <img
              v-if="leadPhoto"
              :key="leadPhoto.id"
              :src="resolveStoryMedia(leadPhoto.previewUrl)"
              :alt="activeSwatch?.poeticName"
              class="w-full h-full object-cover"
              loading="lazy"
            />
            <div class="absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-black/20 p-3 flex flex-col justify-between text-white">
              <span class="ar-serif text-[10px] tracking-wider opacity-85">{{ report.year }} 年度色彩</span>
              <div>
                <div class="ar-serif text-lg font-black">{{ activeSwatch?.poeticName }}</div>
                <div class="ar-mono text-[10px] opacity-85">{{ activeSwatch?.hex }} · {{ activeSwatch?.ratio }}%</div>
              </div>
            </div>
          </div>

          <!-- Sliding Colored Vinyl Record Peeking Out -->
          <div
            class="ar-vinyl-disc ar-spin-slow absolute z-10 w-44 h-44 sm:w-52 sm:h-52 rounded-full ring-1 ring-black/15 dark:ring-white/20 translate-x-12 sm:translate-x-14 flex items-center justify-center"
          >
            <!-- Colored Center Vinyl Label -->
            <div
              class="w-16 h-16 sm:w-20 sm:h-20 rounded-full border-4 border-black/40 flex flex-col items-center justify-center text-white shadow-inner"
              :style="{ backgroundColor: activeSwatch?.hex || '#6A96C4' }"
            >
              <span class="w-2.5 h-2.5 rounded-full bg-[#121214]" />
              <span class="text-[8px] ar-mono mt-1 tracking-tighter drop-shadow">{{ activeSwatch?.enName }}</span>
            </div>
          </div>
        </div>

        <!-- Oil Paint / Pantone Swatch Selector Chips -->
        <div class="story-reveal mt-3 flex flex-wrap items-center justify-center gap-2" style="--reveal-delay: 200ms">
          <button
            v-for="(sw, idx) in palette"
            :key="sw.key"
            type="button"
            class="group inline-flex items-center gap-2 px-3 py-1.5 rounded-full border transition-all text-xs"
            :class="activeIdx === idx
              ? 'bg-[#181615] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#181615] border-transparent font-bold scale-105 shadow-lg'
              : 'bg-white/80 dark:bg-black/50 text-gray-800 dark:text-gray-200 border-gray-900/10 dark:border-white/15 hover:bg-white dark:hover:bg-black/70'"
            @click="selectSwatch(idx)"
          >
            <span class="w-3.5 h-3.5 rounded-full ring-1 ring-black/15" :style="{ backgroundColor: sw.hex }" />
            <span class="ar-serif">{{ sw.poeticName }}</span>
          </button>
        </div>
      </div>

      <!-- Right 6 Cols: Color Summary & Overlapping Polaroid Trio -->
      <div v-if="activeSwatch" class="lg:col-span-6 space-y-4">
        <div class="story-reveal space-y-1.5" style="--reveal-delay: 160ms">
          <div class="ar-serif text-xs tracking-wider text-amber-700 dark:text-amber-300">
            {{ report.spectrum.moodTitle }} · 来自今年 {{ report.spectrum.analyzedCount.toLocaleString() }} 张实拍照片的色彩分析
          </div>
          <h2 class="ar-serif text-2xl sm:text-4xl font-bold text-gray-900 dark:text-white leading-snug">
            「<span class="inline-flex items-center gap-2 border-b-4 pb-0.5" :style="{ borderColor: activeSwatch.hex }"><span class="w-3.5 h-3.5 rounded-full inline-block ring-1 ring-black/20 dark:ring-white/55" :style="{ backgroundColor: activeSwatch.hex }" />{{ activeSwatch.poeticName }}</span>」是你今年照片里出现最多的颜色
          </h2>
          <p class="ar-serif text-xs sm:text-sm text-gray-700 dark:text-gray-300 leading-relaxed">
            {{ activeSwatch.description }}——今年你有 <strong class="ar-mono">{{ activeSwatch.count }}</strong> 张照片都带着这种色调。
          </p>
        </div>

        <!-- Fan of 3 Polaroid Prints of This Exact Color -->
        <div class="story-reveal grid grid-cols-3 gap-3 pt-1" style="--reveal-delay: 260ms">
          <div
            v-for="(photo, pIdx) in activeSwatch.samplePhotos"
            :key="photo.id"
            class="ar-polaroid transition-transform duration-500 hover:z-20 hover:!rotate-0 hover:-translate-y-1"
            :class="pIdx === 0 ? '-rotate-2' : pIdx === 1 ? 'rotate-1' : 'rotate-3'"
          >
            <div class="aspect-[3/4] overflow-hidden bg-black">
              <img :src="resolveStoryMedia(photo.previewUrl)" alt="" class="w-full h-full object-cover" loading="lazy" />
            </div>
            <div class="mt-1.5 flex items-center justify-between text-[9px] ar-mono text-[#6E655C]">
              <span>{{ photo.dateLabel }}</span>
              <span class="w-2.5 h-2.5 rounded-full" :style="{ backgroundColor: activeSwatch.hex }" />
            </div>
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
import { resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
}>()

const emit = defineEmits<{
  enter: [index: number]
  accent: [hex: string]
}>()

const activeIdx = ref(0)
const palette = computed(() => props.report.spectrum.palette || [])
const activeSwatch = computed(() => palette.value[activeIdx.value] || palette.value[0])
const leadPhoto = computed(() => activeSwatch.value?.samplePhotos?.[0] || props.report.overview.coverPhotos?.[0])
const activeBg = computed(() => (leadPhoto.value ? resolveStoryMedia(leadPhoto.value.previewUrl) : null))

function selectSwatch(idx: number) {
  activeIdx.value = idx
  const sw = palette.value[idx]
  if (sw?.hex) emit('accent', sw.hex)
}

function handleEnter(idx: number) {
  emit('enter', idx)
  if (activeSwatch.value?.hex) emit('accent', activeSwatch.value.hex)
}
</script>
