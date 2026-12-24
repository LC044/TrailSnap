<template>
  <StorySlide
    :chapter-index="10"
    chapter-code="11"
    eyebrow="最远的一站 · 今年去过最远的地方"
    wide
    :bg-photo="activeBg"
    @enter="emit('enter', $event)"
  >
    <div class="flex flex-col items-center gap-3.5 sm:gap-4">
      <template v-if="report.footprints.farthestCity">
        <div class="story-reveal w-full flex flex-wrap items-end justify-between gap-2" style="--reveal-delay: 80ms">
          <h2 class="ar-serif text-xl sm:text-4xl font-bold text-gray-900 dark:text-white">
            <template v-if="report.footprints.homeCity">
              从{{ report.footprints.homeCity.replace(/市$/, '') }}出发，今年你最远去到了 <span class="ar-mono text-amber-700 dark:text-amber-300">{{ report.footprints.farthestDistanceKm.toLocaleString() }}</span> 公里外的{{ report.footprints.farthestCity }}
            </template>
            <template v-else>
              今年你去过最远的地方是{{ report.footprints.farthestCity }}，离家 <span class="ar-mono text-amber-700 dark:text-amber-300">{{ report.footprints.farthestDistanceKm.toLocaleString() }}</span> 公里
            </template>
          </h2>
          <button
            type="button"
            data-testid="flip-postcard-btn"
            class="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-[#181615] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#181615] text-xs ar-serif font-bold shadow-md hover:scale-105 transition-transform"
            @click="isFlipped = !isFlipped"
          >
            <RotateCw class="w-3.5 h-3.5" />
            <span>{{ isFlipped ? '翻回照片正面' : '翻到背面看看' }}</span>
          </button>
        </div>

        <!-- Tactile Vintage Airmail Postcard with Real CSS 3D Flip -->
        <div class="story-reveal w-full postcard-perspective" style="--reveal-delay: 180ms">
          <div class="postcard-flipper w-full" :class="{ 'is-flipped': isFlipped }">
            <!-- FRONT -->
            <div class="postcard-face ar-airmail-border rounded-2xl shadow-[0_28px_65px_rgba(0,0,0,0.42)]">
              <div class="relative rounded-xl overflow-hidden bg-black aspect-[16/9] max-h-[350px] w-full">
                <img
                  v-if="activePhoto"
                  :src="resolveStoryMedia(activePhoto.previewUrl)"
                  :alt="report.footprints.farthestCity"
                  class="w-full h-full object-cover"
                  loading="lazy"
                />
                <div class="absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-black/25" />

                <div class="absolute top-3 right-3.5 w-20 h-20 rounded-full border-2 border-dashed border-amber-200/80 flex flex-col items-center justify-center text-amber-100 rotate-12 bg-black/35 backdrop-blur-[2px]">
                  <span class="text-[8px] ar-serif tracking-wider">最远足迹</span>
                  <span class="ar-serif text-xs font-bold">{{ report.footprints.farthestCity }}</span>
                  <span class="text-[9px] ar-mono">{{ report.footprints.farthestDistanceKm }}公里</span>
                </div>

                <div class="absolute bottom-3 left-4 right-4 flex flex-wrap items-end justify-between gap-2 text-white">
                  <div>
                    <div class="ar-serif text-[11px] tracking-wider text-amber-300">
                      {{ (report.footprints.homeCity || '家').replace(/市$/, '') }} ➔ {{ report.footprints.farthestCity }}
                    </div>
                    <p class="ar-serif text-xs sm:text-base mt-0.5">
                      “{{ activePhoto?.narrative || '去过那么远的地方看过风景，每次翻到照片还是会觉得很开心。' }}”
                    </p>
                  </div>

                  <div v-if="farthestPhotos.length > 1" class="flex gap-1.5">
                    <button
                      v-for="(p, idx) in farthestPhotos"
                      :key="p.id"
                      type="button"
                      class="w-8 h-8 sm:w-9 sm:h-9 rounded-md overflow-hidden border-2 transition-all"
                      :class="activeIdx === idx ? 'border-amber-300 scale-105' : 'border-white/30 opacity-70'"
                      @click="activeIdx = idx"
                    >
                      <img :src="resolveStoryMedia(p.thumbnailUrl)" alt="" class="w-full h-full object-cover" loading="lazy" />
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <!-- BACK -->
            <div class="postcard-face postcard-back ar-airmail-border rounded-2xl shadow-[0_28px_65px_rgba(0,0,0,0.42)]">
              <div class="rounded-xl bg-[#FAF6EC] text-[#221E1B] p-4 sm:p-7 min-h-[280px] sm:min-h-[340px] grid grid-cols-1 md:grid-cols-12 gap-4 sm:gap-5 relative">
                <div class="md:col-span-7 md:border-r border-dashed border-[#C7BCA9] md:pr-6 flex flex-col justify-between gap-3">
                  <div class="space-y-2">
                    <div class="ar-serif text-xs tracking-wider text-[#9A4B38] font-bold">旅行纪念明信片</div>
                    <p class="ar-serif text-xs sm:text-base leading-loose text-[#26211D]">
                      致 {{ report.user.nickname }}：<br />
                      还记得 {{ formatChineseMonthDay(report.footprints.farthestFirstVisitDate) || `${report.year} 年` }} 去{{ report.footprints.farthestCity }}的那趟行程吗？你走了 {{ report.footprints.farthestDistanceKm.toLocaleString() }} 公里来到这里，把当时的风景、街巷和好心情都留在了相册里。希望新的一年也能去更多想去的地方看看。
                    </p>
                  </div>
                  <div class="ar-serif text-[11px] text-[#7A7064]">
                    拍摄地点 · {{ report.footprints.farthestProvince }} {{ report.footprints.farthestCity }}
                  </div>
                </div>

                <div class="md:col-span-5 flex flex-col justify-between items-end">
                  <div class="flex items-start gap-3">
                    <span class="ar-seal text-xs">远行纪念</span>
                    <div class="p-1.5 bg-white dark:bg-white border-2 border-dotted border-[#8C7F70] shadow-sm rotate-2">
                      <img
                        v-if="stampPhoto"
                        :src="resolveStoryMedia(stampPhoto.thumbnailUrl)"
                        alt="邮票"
                        class="w-12 h-14 sm:w-16 sm:h-20 object-cover"
                      />
                      <div class="text-[8px] ar-mono text-center text-[#4E463E] mt-0.5">CHINA · {{ report.year }}</div>
                    </div>
                  </div>

                  <div class="w-full space-y-1.5 pt-2">
                    <div class="border-b border-[#D5CBB8] pb-1 ar-serif text-xs text-[#595047]">
                      寄自：{{ report.footprints.farthestCity }}（离{{ (report.footprints.homeCity || '家').replace(/市$/, '') }} {{ report.footprints.farthestDistanceKm.toLocaleString() }} 公里）
                    </div>
                    <div class="border-b border-[#D5CBB8] pb-1 ar-serif text-xs text-[#595047]">
                      收件人：{{ report.user.nickname }}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </template>

      <template v-else>
        <div class="p-8 rounded-3xl bg-[#181614] text-[#F5EFE4] text-center space-y-2 max-w-lg">
          <h2 class="ar-serif text-2xl font-bold">{{ report.footprints.homeCity ? `在 ${report.footprints.homeCity} 度过的一年` : '平淡又踏实的一年' }}</h2>
          <p class="ar-serif text-xs sm:text-sm text-gray-300 dark:text-gray-300 leading-relaxed">
            今年你把大多数时间都留在了熟悉的生活圈里——好风景不一定在远方，也在每天下班路上的晚霞里。
          </p>
        </div>
      </template>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { RotateCw } from 'lucide-vue-next'
import type { AnnualStoryReport } from '@/types/annualReport'
import StorySlide from './StorySlide.vue'
import { formatChineseMonthDay, resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
}>()

const emit = defineEmits<{
  enter: [index: number]
}>()

const isFlipped = ref(false)
const activeIdx = ref(0)
const farthestPhotos = computed(() => props.report.footprints.farthestPhotos || [])
const activePhoto = computed(() => farthestPhotos.value[activeIdx.value] || farthestPhotos.value[0] || props.report.overview.coverPhotos[0])
const stampPhoto = computed(() => farthestPhotos.value[1] || activePhoto.value)
const activeBg = computed(() => (activePhoto.value ? resolveStoryMedia(activePhoto.value.previewUrl) : null))
</script>

<style scoped>
.postcard-perspective {
  perspective: 1400px;
}
.postcard-flipper {
  display: grid;
  transform-style: preserve-3d;
  transition: transform 700ms cubic-bezier(0.22, 1, 0.36, 1);
}
.postcard-flipper.is-flipped {
  transform: rotateY(180deg);
}
.postcard-face {
  grid-area: 1 / 1;
  backface-visibility: hidden;
  -webkit-backface-visibility: hidden;
}
.postcard-back {
  transform: rotateY(180deg);
}
@media (prefers-reduced-motion: reduce) {
  .postcard-flipper {
    transition: none !important;
  }
}
</style>
