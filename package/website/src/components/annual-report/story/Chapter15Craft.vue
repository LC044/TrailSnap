<template>
  <StorySlide
    :chapter-index="14"
    chapter-code="15"
    eyebrow="年度精选 · 今年拍得最好的几张照片"
    wide
    :bg-photo="activeBg"
    @enter="emit('enter', $event)"
  >
    <div class="relative grid grid-cols-1 lg:grid-cols-12 gap-5 lg:gap-6 items-center">
      <!-- Ceiling Gallery Spotlight Cone -->
      <div
        class="pointer-events-none absolute -top-16 left-1/3 -translate-x-1/2 w-96 h-96 bg-gradient-to-b from-amber-200/25 via-amber-100/10 to-transparent blur-2xl"
        aria-hidden="true"
      />

      <!-- Left 7 Cols: Framed Gallery Masterpiece Exhibit -->
      <div class="lg:col-span-7 flex flex-col items-center gap-3">
        <div v-if="activeMasterpiece" class="story-reveal ar-museum-frame w-full max-w-xl" style="--reveal-delay: 100ms">
          <div class="relative aspect-[16/10] overflow-hidden bg-black">
            <img
              :key="activeMasterpiece.id"
              :src="resolveStoryMedia(activeMasterpiece.previewUrl)"
              alt="年度精选照片"
              class="w-full h-full object-cover"
              loading="lazy"
            />
          </div>
          <div class="pt-2.5 px-1 flex items-center justify-between text-[11px] text-[#4A443D]">
            <span class="ar-serif italic line-clamp-1">“{{ activeMasterpiece.narrative || c.quoteOfTheYear }}”</span>
            <span class="ar-serif text-[11px] shrink-0 ml-2">
              精选 0{{ mpIdx + 1 }} · {{ activeMasterpiece.dateLabel }}
            </span>
          </div>
        </div>

        <!-- 6 Finalist Prints Selector -->
        <div v-if="masterpieces.length > 1" class="story-reveal flex items-center gap-2" style="--reveal-delay: 200ms">
          <button
            v-for="(mp, idx) in masterpieces"
            :key="mp.id"
            type="button"
            class="w-9 h-9 sm:w-10 sm:h-10 rounded overflow-hidden border-2 transition-all"
            :class="mpIdx === idx ? 'border-amber-500 scale-110 shadow-lg' : 'border-transparent opacity-55 hover:opacity-100'"
            @click="mpIdx = idx"
          >
            <img :src="resolveStoryMedia(mp.thumbnailUrl)" alt="" class="w-full h-full object-cover" loading="lazy" />
          </button>
        </div>
      </div>

      <!-- Right 5 Cols: Photo Details & Camera Devices -->
      <div class="lg:col-span-5 story-reveal" style="--reveal-delay: 180ms">
        <div class="rounded-2xl p-5 bg-gradient-to-br from-[#231F1B] to-[#151311] text-[#F5EFE4] border border-amber-400/35 shadow-2xl space-y-3.5">
          <div class="flex items-center justify-between text-[11px] ar-serif text-amber-300">
            <span>年度精选照片 0{{ mpIdx + 1 }} / 0{{ masterpieces.length }}</span>
            <span>{{ activeMasterpiece?.dateLabel || report.year }}</span>
          </div>

          <h2 class="ar-serif text-xl sm:text-2xl font-bold leading-snug text-white">
            {{ activeMasterpiece?.city ? `在 ${activeMasterpiece.city} 拍下的这一幕` : '今年相册里很值得重温的一幕' }}
          </h2>

          <p class="ar-serif text-xs sm:text-sm text-amber-100/90 leading-relaxed">
            “{{ activeMasterpiece?.narrative || c.quoteOfTheYear }}”
          </p>

          <div v-if="activeMasterpiece?.camera || activeMasterpiece?.focalLength" class="ar-serif text-xs text-amber-300/85">
            拍摄设备：{{ activeMasterpiece?.camera || '手机 / 相机' }}
            {{ activeMasterpiece?.focalLength ? `· ${activeMasterpiece.focalLength}` : '' }}
          </div>

          <!-- Camera Devices & Focal Habits -->
          <div class="pt-3 border-t border-white/15 space-y-2.5">
            <div class="text-[11px] ar-serif text-amber-300/85">
              今年常用的拍摄设备
            </div>
            <div v-if="c.topCameras.length > 0" class="flex flex-wrap gap-1.5">
              <span
                v-for="cam in c.topCameras.slice(0, 3)"
                :key="cam.label"
                class="px-2.5 py-1 rounded bg-white/10 dark:bg-white/10 border border-white/15 text-xs ar-mono text-amber-100"
              >
                {{ cam.label }} · {{ cam.count }}张
              </span>
            </div>

            <!-- Focal Length Distribution -->
            <div v-if="c.focalBuckets.length > 0" class="pt-1 space-y-1">
              <div class="flex items-center justify-between text-[11px] ar-serif text-gray-300 dark:text-gray-300">
                <span>最常用的视角 · {{ c.favoriteFocalLabel }}</span>
                <span class="ar-mono">{{ c.focalBuckets[0].ratio }}%</span>
              </div>
              <div class="flex h-1.5 rounded-full overflow-hidden bg-white/10 dark:bg-white/10">
                <span
                  v-for="(fb, fIdx) in c.focalBuckets"
                  :key="fb.key"
                  class="h-full"
                  :class="fIdx === 0 ? 'bg-amber-400' : fIdx === 1 ? 'bg-amber-600/80' : 'bg-amber-800/60'"
                  :style="{ width: `${Math.max(10, fb.ratio)}%` }"
                  :title="`${fb.label}: ${fb.ratio}%`"
                />
              </div>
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
}>()

const mpIdx = ref(0)
const c = computed(() => props.report.craft)
const masterpieces = computed(() =>
  c.value.masterpieces?.length ? c.value.masterpieces : props.report.overview.coverPhotos.slice(0, 6),
)
const activeMasterpiece = computed(() => masterpieces.value[mpIdx.value] || masterpieces.value[0])
const activeBg = computed(() =>
  activeMasterpiece.value ? resolveStoryMedia(activeMasterpiece.value.previewUrl) : null,
)
</script>
