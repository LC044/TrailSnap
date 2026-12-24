<template>
  <StorySlide
    :chapter-index="8"
    chapter-code="09"
    eyebrow="常拍画面 · 镜头里出现最多的内容"
    wide
    :bg-photo="activeBg"
    @enter="emit('enter', $event)"
  >
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-3.5 lg:gap-5 items-center">
      <!-- Left 5 Cols: Featured Scrapbook Polaroid (Compact on <lg so all 8 stamps fit!) -->
      <div class="lg:col-span-5 flex items-center justify-center lg:justify-start">
        <div
          v-if="featuredSubject"
          class="story-reveal ar-polaroid relative w-full max-w-[240px] sm:max-w-[270px] lg:max-w-[300px] !p-2.5 !pb-3.5 lg:!p-3 lg:!pb-5 -rotate-1 lg:-rotate-2 transition-transform duration-500 hover:rotate-0"
          style="--reveal-delay: 100ms"
        >
          <span class="ar-washi-tape" />
          <div class="relative aspect-[16/10] lg:aspect-[4/3] overflow-hidden bg-black">
            <img
              v-if="featuredSubject.coverPhoto"
              :key="featuredSubject.name"
              :src="resolveStoryMedia(featuredSubject.coverPhoto.previewUrl)"
              :alt="featuredSubject.name"
              class="w-full h-full object-cover"
              loading="lazy"
            />
            <div class="absolute top-2 left-2 px-2 py-0.5 bg-black/70 text-amber-200 text-[10px] ar-mono">
              TOP 0{{ activeIdx + 1 }}
            </div>
          </div>
          <div class="mt-2 flex items-baseline justify-between px-1">
            <span class="ar-serif text-base lg:text-lg font-bold text-[#1F1C19]">「{{ featuredSubject.name }}」</span>
            <span class="ar-mono text-xs font-bold text-[#9A4B38]">{{ featuredSubject.count }} 张 · {{ featuredSubject.ratio }}%</span>
          </div>
        </div>
      </div>

      <!-- Right 7 Cols: Reactive Story & 8 Subject Cards -->
      <div class="lg:col-span-7 space-y-2.5 sm:space-y-3.5">
        <div class="story-reveal space-y-1.5" style="--reveal-delay: 140ms">
          <div class="flex flex-wrap items-center gap-2">
            <span class="ar-seal text-xs">常拍的画面</span>
            <span
              v-if="report.subjects.moonCount > 0"
              class="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#131624] text-amber-200 border border-amber-300/30 text-xs ar-serif"
            >
              <span>🌙 有 {{ report.subjects.moonCount }} 个夜晚拍过月亮</span>
            </span>
            <span
              v-if="report.subjects.petCount > 0"
              class="px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-900 dark:text-amber-200 text-xs ar-serif"
            >
              🐾 宠物 {{ report.subjects.petCount }} 张
            </span>
          </div>

          <h2 class="ar-serif text-xl sm:text-3xl lg:text-4xl font-bold text-gray-900 dark:text-white leading-snug">
            {{ dynamicHeadline }}
          </h2>
          <p class="ar-serif text-xs sm:text-sm text-gray-700 dark:text-gray-300 leading-relaxed">
            {{ dynamicSubheadline }}
          </p>
        </div>

        <!-- 8 Specimen Stamps (Compact Polaroid-bordered stamps, guaranteed distinct photos!) -->
        <div v-if="topSubjects.length > 0" class="story-reveal grid grid-cols-4 gap-2 sm:gap-2.5" style="--reveal-delay: 220ms">
          <button
            v-for="(item, idx) in topSubjects"
            :key="item.name"
            type="button"
            class="group relative aspect-[4/3] rounded-lg overflow-hidden p-1 bg-[#FCF9F2] dark:bg-[#23201D] border transition-all text-left shadow-sm"
            :class="activeIdx === idx
              ? 'border-[#C84B3A] ring-2 ring-[#C84B3A]/40 scale-[1.03] z-10'
              : 'border-black/10 dark:border-white/15 opacity-85 hover:opacity-100'"
            @click="activeIdx = idx"
          >
            <div class="relative w-full h-full rounded-[4px] overflow-hidden bg-black">
              <img
                v-if="item.coverPhoto"
                :src="resolveStoryMedia(item.coverPhoto.thumbnailUrl)"
                :alt="item.name"
                class="w-full h-full object-cover transition-transform duration-500 group-hover:scale-110"
                loading="lazy"
              />
              <div class="absolute inset-0 bg-gradient-to-t from-black/85 via-black/15 to-transparent p-1.5 flex flex-col justify-between text-white">
                <span class="self-start px-1 py-0.5 rounded bg-black/45 ar-mono text-[8px] leading-none text-amber-200">0{{ idx + 1 }}</span>
                <div>
                  <div class="ar-serif text-[11px] sm:text-xs font-bold truncate">{{ item.name }}</div>
                  <div class="ar-mono text-[9px] text-gray-300 dark:text-gray-300">{{ item.count }}张</div>
                </div>
              </div>
            </div>
          </button>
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

const activeIdx = ref(0)
const topSubjects = computed(() => (props.report.subjects.topTags || []).slice(0, 8))
const featuredSubject = computed(() => topSubjects.value[activeIdx.value] || topSubjects.value[0])
const activeBg = computed(() =>
  featuredSubject.value?.coverPhoto ? resolveStoryMedia(featuredSubject.value.coverPhoto.previewUrl) : null,
)

const SUBJECT_POEMS: Record<string, [string, string]> = {
  儿童: ['镜头里最多的，是孩子成长的瞬间', '一点点长大的身影和开心的笑脸，怎么拍都看不够。'],
  猫: ['相册里存满了猫咪的照片', '不管是睡着的样子还是发呆的瞬间，每次看到都忍不住多拍几张。'],
  狗: ['相册里满是小狗的可爱身影', '每次摇着尾巴跑过来的样子，都是生活里最开心的时刻。'],
  人像: ['风景再好看，你最常拍的还是身边的人', '去哪里固然重要，但更重要的是当时陪在身边的人。'],
  自拍: ['记录下不同心情的自己', '每一个开心或值得纪念的当下，都值得留下一张自拍。'],
  风景: ['路上遇到好风景，你总会停下来拍一张', '山川、湖海与好天气，替忙碌的日常留出了透口气的空间。'],
  开阔风景: ['很喜欢拍开阔的天空与远景', '每次看到辽阔的风景，心情也会跟着舒展开来。'],
  山: ['今年去看了不少山里的风景', '一步步走到高处看到的画面，总让人觉得不虚此行。'],
  美食: ['认真拍下了每一顿好吃的', '热气腾腾的饭菜和甜点，藏着这一年最实在的快乐。'],
}

const dynamicHeadline = computed(() => {
  if (activeIdx.value === 0) return props.report.subjects.headline
  const name = featuredSubject.value?.name || ''
  return SUBJECT_POEMS[name]?.[0] || `你也很喜欢拍「${name}」，今年留下了 ${featuredSubject.value?.count || 0} 张`
})

const dynamicSubheadline = computed(() => {
  if (activeIdx.value === 0) return props.report.subjects.subheadline
  const name = featuredSubject.value?.name || ''
  return SUBJECT_POEMS[name]?.[1] || `在今年的相册里，「${name}」占了常见画面的 ${featuredSubject.value?.ratio || 0}%。`
})
</script>
