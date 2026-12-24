<template>
  <StorySlide
    :chapter-index="12"
    chapter-code="13"
    eyebrow="身边的人 · 今年同框最多的家人与朋友"
    wide
    :bg-photo="activeBg"
    @enter="emit('enter', $event)"
  >
    <template #header-extra>
      <button
        type="button"
        class="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] ar-serif font-bold border border-gray-900/15 dark:border-white/15 bg-white/80 dark:bg-black/50 text-gray-800 dark:text-gray-200"
        @click="emit('toggle-privacy')"
      >
        <component :is="privacyMask ? EyeOff : Eye" class="w-3.5 h-3.5 text-amber-600 dark:text-amber-300" />
        <span>{{ privacyMask ? '已开启隐私保护' : '隐藏姓名与照片' }}</span>
      </button>
    </template>

    <div class="flex flex-col gap-4 sm:gap-5">
      <template v-if="companions.length > 0 && activePerson">
        <div class="story-reveal flex flex-col sm:flex-row sm:items-end justify-between gap-3" style="--reveal-delay: 80ms">
          <div class="space-y-1">
            <h2 class="ar-serif text-2xl sm:text-4xl font-bold text-gray-900 dark:text-white leading-snug">
              今年，你的镜头里出现最多的人是「<span class="text-amber-800 dark:text-amber-300">{{ displayName(activePerson.name) }}</span>」
            </h2>
            <p class="ar-serif text-xs sm:text-sm text-gray-700 dark:text-gray-300">
              相册里一共记录了 {{ report.companions.namedPeopleCount }} 位家人与朋友 · 和 TA 在 {{ activePerson.activeDays }} 天里留下了 {{ activePerson.photoCount }} 张照片
              <template v-if="activePerson.citiesTogether.length > 0">
                · 一起去过
                <strong class="text-amber-800 dark:text-amber-200">
                  {{ privacyMask ? `${activePerson.citiesTogether.length} 座城市` : activePerson.citiesTogether.join('、') }}
                </strong>
              </template>
            </p>
          </div>

          <!-- Portrait Film Medallion Strip -->
          <div class="flex items-center gap-2 overflow-x-auto pb-1 no-scrollbar shrink-0">
            <button
              v-for="(person, idx) in companions"
              :key="person.name"
              type="button"
              class="inline-flex items-center gap-2 p-1 pr-3 rounded-full border transition-all shrink-0"
              :class="selectedIdx === idx
                ? 'bg-[#181615] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#181615] border-transparent shadow-lg scale-105'
                : 'bg-white/80 dark:bg-black/50 text-gray-800 dark:text-gray-200 border-gray-900/10 dark:border-white/15'"
              @click="selectedIdx = idx"
            >
              <div class="w-8 h-8 rounded-full overflow-hidden ring-1 ring-amber-500/60 shrink-0 bg-gray-300 dark:bg-gray-800">
                <FaceThumbnail
                  v-if="person.avatarFace && !privacyMask"
                  :face="{ photo_id: person.avatarFace.photoId, face_rect: person.avatarFace.faceRect ?? null }"
                  :alt="displayName(person.name)"
                  class="w-full h-full"
                />
                <div v-else class="w-full h-full flex items-center justify-center text-xs ar-serif font-bold bg-[#9A4B38] text-white">
                  {{ displayName(person.name).slice(0, 1) }}
                </div>
              </div>
              <span class="ar-serif text-xs font-bold">{{ displayName(person.name) }}</span>
            </button>
          </div>
        </div>

        <!-- Scrapbook Polaroid Trio (Horizontal snap on mobile so zero vertical overflow!) -->
        <div class="story-reveal flex sm:grid sm:grid-cols-3 gap-4 sm:gap-5 overflow-x-auto sm:overflow-visible snap-x snap-mandatory pt-2 pb-1 no-scrollbar" style="--reveal-delay: 180ms">
          <div
            v-for="(photo, pIdx) in activePerson.samplePhotos"
            :key="photo.id"
            class="ar-polaroid relative min-w-[230px] sm:min-w-0 snap-center transition-transform duration-500 hover:z-20 hover:!rotate-0 hover:-translate-y-1.5"
            :class="pIdx === 0 ? 'sm:-rotate-2' : pIdx === 1 ? 'sm:rotate-1' : 'sm:rotate-3'"
          >
            <span class="ar-washi-tape" />
            <div class="relative aspect-[4/3] sm:aspect-square overflow-hidden bg-[#1D1A18]">
              <img
                :src="resolveStoryMedia(photo.previewUrl)"
                :alt="displayName(activePerson.name)"
                class="w-full h-full object-cover transition-all duration-500"
                :class="privacyMask ? 'blur-xl scale-110 opacity-40 grayscale' : ''"
                loading="lazy"
              />
              <!-- Frosted Privacy Protection Overlay when Privacy Mask ON -->
              <div
                v-if="privacyMask"
                class="absolute inset-0 flex flex-col items-center justify-center p-4 text-center bg-[#1A1715]/45 backdrop-blur-md"
              >
                <span class="px-2.5 py-1 rounded border border-[#E8A558]/60 text-[#F5EFE4] text-xs ar-serif tracking-wider">
                  已开启隐私保护
                </span>
                <span class="mt-1.5 text-[10px] ar-mono text-amber-200/75">{{ photo.dateLabel }}</span>
              </div>
              <template v-else>
                <div class="pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-black/65 to-transparent" />
                <span class="absolute bottom-2 right-2.5 ar-date-burn text-xs">{{ photo.dateLabel }}</span>
              </template>
            </div>
            <div class="mt-2.5 flex items-center justify-between text-xs px-0.5">
              <span class="ar-serif font-bold text-[#231F1C]">
                {{ pIdx === 0 && activePerson.firstTogetherDate
                  ? `今年最早 · ${activePerson.firstTogetherDate}`
                  : (!privacyMask && photo.city ? photo.city : displayName(activePerson.name)) }}
              </span>
              <span class="ar-mono text-[10px] text-[#7A7064]">#0{{ pIdx + 1 }}</span>
            </div>
          </div>
        </div>
      </template>

      <template v-else>
        <div class="p-8 rounded-3xl bg-[#181614] text-[#F5EFE4] text-center space-y-2 max-w-lg mx-auto">
          <h2 class="ar-serif text-2xl font-bold">还没有标记常拍的家人和朋友</h2>
          <p class="ar-serif text-xs sm:text-sm text-gray-300 dark:text-gray-300 leading-relaxed">
            在「人物相册」里给熟悉的面孔加上名字，下次打开年度报告时，就能看到你们这一年一起拍下的照片了。
          </p>
        </div>
      </template>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { Eye, EyeOff } from 'lucide-vue-next'
import FaceThumbnail from '@/components/FaceThumbnail.vue'
import type { AnnualStoryReport } from '@/types/annualReport'
import StorySlide from './StorySlide.vue'
import { maskPersonName, resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
  privacyMask?: boolean
}>()

const emit = defineEmits<{
  enter: [index: number]
  'toggle-privacy': []
}>()

const selectedIdx = ref(0)
const companions = computed(() => props.report.companions.topCompanions || [])
const activePerson = computed(() => companions.value[selectedIdx.value] || companions.value[0])
const activeBg = computed(() => {
  const p = activePerson.value?.samplePhotos?.[0]
  return p && !props.privacyMask ? resolveStoryMedia(p.previewUrl) : null
})

function displayName(raw: string): string {
  return maskPersonName(raw, Boolean(props.privacyMask))
}
</script>

<style scoped>
.no-scrollbar {
  scrollbar-width: none;
}
.no-scrollbar::-webkit-scrollbar {
  display: none;
}
</style>
