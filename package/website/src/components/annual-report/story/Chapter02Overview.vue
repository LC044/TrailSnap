<template>
  <StorySlide
    :chapter-index="1"
    chapter-code="02"
    eyebrow="年度总览 · 这一年的相册记录"
    wide
    :bg-photo="heroBg"
    @enter="handleEnter"
  >
    <div class="flex flex-col gap-5 sm:gap-6">
      <!-- Darkroom Hanging Clothesline of Real Polaroid Prints -->
      <div v-if="hangingPhotos.length > 0" class="story-reveal relative pt-3 pb-1" style="--reveal-delay: 80ms">
        <!-- Hemp Rope Line -->
        <div class="pointer-events-none absolute top-4 inset-x-0 h-[1.5px] bg-gradient-to-r from-transparent via-amber-800/45 dark:via-amber-200/35 to-transparent" />

        <div class="grid grid-cols-3 sm:grid-cols-5 gap-2.5 sm:gap-4 px-1">
          <div
            v-for="(photo, idx) in hangingPhotos"
            :key="photo.id"
            class="ar-polaroid relative transition-all duration-500 hover:z-20 hover:!rotate-0 hover:-translate-y-1.5 cursor-pointer"
            :class="[idx >= 3 ? 'hidden sm:block' : '', tiltClasses[idx % tiltClasses.length]]"
          >
            <!-- Brass Clip Pin -->
            <span class="absolute -top-2.5 left-1/2 -translate-x-1/2 w-2.5 h-4 rounded-sm bg-amber-600 dark:bg-amber-500 shadow" />
            <div class="aspect-square overflow-hidden bg-gray-200 dark:bg-gray-800">
              <img
                :src="resolveStoryMedia(photo.previewUrl)"
                alt=""
                class="w-full h-full object-cover"
                loading="lazy"
              />
            </div>
            <div class="mt-1.5 flex items-center justify-between text-[10px] ar-mono text-[#5B534B]">
              <span>{{ photo.dateLabel || report.year }}</span>
              <span class="truncate max-w-[64px]">{{ photo.city || `#0${idx + 1}` }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Editorial Literary Manifesto & Counter -->
      <div class="story-reveal grid grid-cols-1 md:grid-cols-12 gap-4 items-end" style="--reveal-delay: 180ms">
        <div class="md:col-span-7 space-y-2">
          <div class="ar-serif text-xs sm:text-sm text-amber-800 dark:text-amber-300 tracking-wider">
            行影集已经陪伴了你 <strong class="ar-mono font-bold">{{ report.user.companionDaysTotal.toLocaleString() }}</strong> 天
            <template v-if="report.user.firstEverYear">
              · 相册里最早的照片拍于 <strong class="ar-mono">{{ report.user.firstEverYear }}</strong> 年
            </template>
          </div>
          <h2 class="ar-serif text-2xl sm:text-4xl font-bold text-gray-900 dark:text-white leading-snug">
            {{ report.year }} 年，你一共留下了
            <span class="ar-mono text-4xl sm:text-6xl font-black text-amber-700 dark:text-amber-300 tabular-nums mx-1">
              {{ animatedTotal.toLocaleString() }}
            </span>
            张照片和视频
          </h2>
        </div>

        <div class="md:col-span-5 text-left md:text-right space-y-1">
          <div class="flex flex-wrap md:justify-end gap-1.5">
            <div
              v-if="report.overview.yoyGrowthPct !== null && report.overview.yoyGrowthPct !== undefined"
              class="inline-block ar-seal text-xs"
            >
              {{ report.overview.yoyGrowthPct >= 0 ? `比去年多了 ${report.overview.yoyGrowthPct}%` : `去年留下了 ${report.overview.lastYearTotal.toLocaleString()} 张` }}
            </div>
            <span
              v-if="report.footprints.cityCount > 0"
              class="px-2.5 py-0.5 rounded bg-amber-500/15 border border-amber-700/30 dark:border-amber-300/30 text-amber-900 dark:text-amber-200 text-xs ar-serif font-bold"
            >
              走过了 {{ report.footprints.cityCount }} 座城市
            </span>
          </div>
          <p class="text-xs text-gray-600 dark:text-gray-300">
            一共占用了 <strong class="ar-mono text-gray-900 dark:text-white">{{ storageLabel }}</strong> 存储空间
          </p>
        </div>
      </div>

      <!-- Interactive 35mm Film Exposure Chapters (Replaces B2B 2x2 Cards!) -->
      <div
        class="story-reveal rounded-2xl p-4 sm:p-5 bg-[#171513] dark:bg-[#131210] text-[#F5EFE4] border border-amber-500/25 shadow-2xl space-y-3.5"
        style="--reveal-delay: 260ms"
      >
        <div class="flex items-center justify-between text-[11px] ar-serif text-amber-300/85">
          <span>今年的相册构成 · 点击切换查看</span>
          <span class="ar-mono">{{ report.year }}</span>
        </div>

        <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 sm:gap-3">
          <button
            v-for="(reel, idx) in filmReels"
            :key="reel.key"
            type="button"
            class="text-left p-3 rounded-xl border transition-all"
            :class="selectedReel === idx
              ? 'bg-amber-400/15 border-amber-400/70 shadow-md'
              : 'bg-white/5 dark:bg-white/5 border-white/10 hover:bg-white/10 dark:hover:bg-white/10'"
            @click="selectedReel = idx"
          >
            <div class="text-[10px] ar-mono text-amber-300/80">{{ reel.code }}</div>
            <div class="mt-1 ar-mono text-xl sm:text-2xl font-black tabular-nums text-white">
              {{ reel.value }}
              <span class="text-xs font-normal text-amber-200/75">{{ reel.unit }}</span>
            </div>
            <div class="mt-0.5 ar-serif text-xs text-amber-100/90">{{ reel.label }}</div>
          </button>
        </div>

        <!-- Poetic Whisper for Selected Film Reel -->
        <p class="ar-serif text-xs sm:text-sm text-amber-100/90 leading-relaxed pt-1 border-t border-white/10">
          “{{ filmReels[selectedReel]?.poem }}”
        </p>
      </div>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AnnualStoryReport } from '@/types/annualReport'
import StorySlide from './StorySlide.vue'
import { formatStorageBytes, formatVideoMinutes, resolveStoryMedia, useAnimatedNumber } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
}>()

const emit = defineEmits<{
  enter: [index: number]
}>()

const tiltClasses = ['-rotate-3', 'rotate-2', '-rotate-1', 'rotate-3', '-rotate-2']
const selectedReel = ref(0)

const isEntered = ref(false)
const totalTarget = computed(() => props.report.overview.totalAssets)
const animatedTotal = useAnimatedNumber(totalTarget, isEntered, 1300)

function handleEnter(idx: number) {
  isEntered.value = true
  emit('enter', idx)
}

const hangingPhotos = computed(() => {
  const base = props.report.overview.coverPhotos || []
  if (base.length <= 5) return base
  return [...base.slice(3), ...base.slice(0, 3)].slice(0, 5)
})
const heroBg = computed(() => {
  const p = hangingPhotos.value[1] || hangingPhotos.value[0]
  return p ? resolveStoryMedia(p.previewUrl) : null
})

const storageLabel = computed(() => formatStorageBytes(props.report.overview.totalSizeBytes))
const videoDurationLabel = computed(() => formatVideoMinutes(props.report.overview.videoDurationSec))

const filmReels = computed(() => [
  {
    key: 'camera',
    code: '01 · 相机拍摄',
    label: '日常实拍照片',
    value: props.report.overview.cameraPhotos.toLocaleString(),
    unit: '张',
    poem: '看到好看的风景、好吃的饭菜或是开心的一幕，随手拍下来，日子就有了具体的画面。',
  },
  {
    key: 'live',
    code: '02 · 动态瞬间',
    label: '实况照片',
    value: props.report.overview.livePhotos.toLocaleString(),
    unit: '张',
    poem: '按下快门前后的短短两三秒，把当时的风声、笑声和自然的小动作一起留了下来。',
  },
  {
    key: 'video',
    code: '03 · 视频记录',
    label: '生活视频',
    value: props.report.overview.videos.toLocaleString(),
    unit: '段',
    poem: `一共拍了 ${videoDurationLabel.value} 的视频，那些舍不得快进的时刻，随时都能再翻出来看看。`,
  },
  {
    key: 'saved',
    code: '04 · 截图与保存',
    label: '随手存下的图片',
    value: (props.report.overview.screenshots + props.report.overview.collections).toLocaleString(),
    unit: '张',
    poem: '随手截下的聊天记录、旅行攻略、歌单或是有趣的图片，也是这一年真实生活的一部分。',
  },
])
</script>
