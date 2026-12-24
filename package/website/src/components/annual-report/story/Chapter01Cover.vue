<template>
  <StorySlide
    :chapter-index="0"
    chapter-code="01"
    eyebrow="年度封面 · 这一年的相册回忆"
    hide-header
    wide
    :bg-photo="heroBg"
    @enter="emit('enter', $event)"
  >
    <!-- Shutter Flash Effect on Start -->
    <div
      v-if="flashing"
      class="pointer-events-none fixed inset-0 z-50 bg-amber-50 dark:bg-amber-100 animate-shutter-flash"
    />

    <div class="relative w-full py-2 sm:py-4 flex flex-col justify-between gap-5 sm:gap-7">
      <!-- Top Literary Issue Header -->
      <div class="story-reveal flex items-center justify-between gap-3 border-b border-gray-900/15 dark:border-white/15 pb-2.5" style="--reveal-delay: 60ms">
        <div class="flex items-center gap-2.5">
          <span class="ar-seal text-[11px]">{{ report.year }} 年度回忆</span>
          <span class="ar-serif text-xs tracking-[0.08em] text-gray-600 dark:text-gray-300">
            行影集 · 个人相册年度报告
          </span>
        </div>
        <span class="ar-serif text-xs tracking-[0.08em] text-gray-600 dark:text-gray-300 hidden sm:inline">
          翻开这一年的生活记录
        </span>
      </div>

      <!-- Main Editorial Magazine Spread -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-8 items-center">
        <!-- Left Column: Poetic Masthead & Personal Collector Signature -->
        <div class="lg:col-span-7 flex flex-col items-start text-left space-y-4 sm:space-y-5">
          <div class="story-reveal flex items-start gap-4" style="--reveal-delay: 140ms">
            <div>
              <div class="ar-serif text-xs tracking-[0.16em] text-amber-700 dark:text-amber-300/90 mb-1">
                属于 {{ report.user.nickname }} 的年度相册回顾
              </div>
              <div class="flex items-baseline gap-3">
                <span class="ar-serif text-5xl sm:text-7xl md:text-8xl font-black tracking-tight text-gray-900 dark:text-white leading-none">
                  {{ report.year }}
                </span>
                <span class="ar-serif text-xl sm:text-2xl font-semibold tracking-[0.1em] text-amber-800 dark:text-amber-200">
                  年度相册报告
                </span>
              </div>
            </div>
          </div>

          <h1
            class="story-reveal ar-serif text-2xl sm:text-4xl font-bold text-gray-900 dark:text-white leading-[1.35] tracking-wide"
            style="--reveal-delay: 220ms"
          >
            这一年走过的路、见过的人，<br />
            <span class="inline-block font-semibold text-[#9A4B38] dark:text-amber-200 border-b-2 border-amber-500/45 pb-0.5">
              照片都替你好好记着。
            </span>
          </h1>

          <p
            class="story-reveal text-xs sm:text-sm text-gray-600 dark:text-gray-300 max-w-md leading-relaxed"
            style="--reveal-delay: 300ms"
          >
            从年初到岁末，你在相册里一共留下了
            <strong class="ar-mono text-gray-900 dark:text-white">{{ report.overview.totalAssets.toLocaleString() }}</strong>
            张照片与视频。那些旅途中的风景、深夜没睡的时刻与重要的人，我们帮你整理好了，一起翻翻看这一年是怎么度过的吧。
          </p>

          <!-- Collector Identity & Primary Start CTA -->
          <div class="story-reveal pt-1 flex flex-wrap items-center gap-3" style="--reveal-delay: 380ms">
            <div class="inline-flex items-center gap-3 pr-4 py-1.5 pl-1.5 rounded-full bg-white/80 dark:bg-black/55 border border-gray-900/10 dark:border-white/15 backdrop-blur-md shadow-sm">
              <img
                :src="avatarSrc"
                :alt="report.user.nickname"
                class="w-10 h-10 rounded-full object-cover ring-1 ring-amber-500/60"
                @error="avatarErr = true"
              />
              <div>
                <div class="text-[11px] ar-serif text-gray-500 dark:text-gray-400">历年相册累计</div>
                <div class="ar-serif text-sm font-bold text-gray-900 dark:text-white">
                  {{ report.user.nickname }} · 共 {{ report.user.lifetimePhotos.toLocaleString() }} 张
                </div>
              </div>
            </div>

            <button
              type="button"
              data-testid="start-annual-story-btn"
              class="group relative inline-flex items-center gap-2.5 px-5 py-3 rounded-full bg-[#181615] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#181615] font-bold text-sm shadow-2xl hover:scale-[1.03] active:scale-[0.97] transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500"
              @click="triggerShutterStart"
            >
              <span class="w-3 h-3 rounded-full bg-[#C84B3A] ring-4 ring-[#C84B3A]/25 group-hover:scale-110 transition-transform" />
              <span class="ar-serif tracking-[0.06em]">开启我的 {{ report.year }} 回忆</span>
              <ArrowDown class="w-4 h-4 transition-transform group-hover:translate-y-0.5" />
            </button>
          </div>
        </div>

        <!-- Right Column: 3D Tilted 35mm Negative Film Strip + Vertical Classical Poem -->
        <div class="lg:col-span-5 relative flex items-center justify-center">
          <div
            v-if="filmFrames.length > 0"
            class="story-reveal w-full overflow-hidden rounded-xl ar-film-strip film-edge-mask -rotate-2 hover:rotate-0 transition-transform duration-700"
            style="--reveal-delay: 260ms"
          >
            <div class="film-track flex gap-3 px-3">
              <div
                v-for="(photo, idx) in filmFrames"
                :key="`${photo.id}-${idx}`"
                class="w-36 sm:w-44 shrink-0 flex flex-col gap-1"
              >
                <div class="flex items-center justify-between text-[9px] ar-mono text-amber-400/85 px-0.5">
                  <span>#{{ String((idx % 6) + 1).padStart(2, '0') }}</span>
                  <span>{{ photo.dateLabel || report.year }}</span>
                </div>
                <div class="aspect-[4/3] rounded-[3px] overflow-hidden bg-black">
                  <img
                    :src="resolveStoryMedia(photo.previewUrl)"
                    alt=""
                    class="w-full h-full object-cover hover:scale-105 transition-transform duration-500"
                    loading="eager"
                  />
                </div>
                <div class="text-[9px] ar-serif text-amber-300/80 px-0.5 truncate">
                  {{ photo.city || `${report.year} 精选回忆` }}
                </div>
              </div>
            </div>
          </div>

          <!-- Hanging Vertical Literary Couplet (Desktop Accent) -->
          <div
            class="story-reveal hidden xl:flex flex-col items-center gap-2 ml-4 py-3 px-2 border-l border-gray-900/15 dark:border-white/15 text-gray-600 dark:text-gray-300"
            style="--reveal-delay: 420ms"
          >
            <span class="ar-serif ar-vertical-poem text-xs">走过的日子 · 都有迹可循</span>
          </div>
        </div>
      </div>

      <!-- Bottom Film Footnote -->
      <div class="story-reveal flex items-center justify-between text-[11px] ar-serif text-gray-500 dark:text-gray-400 pt-1" style="--reveal-delay: 500ms">
        <span>向下滑动翻阅 · 共 16 页</span>
        <span>行影集 · {{ report.year }} 年度相册报告</span>
      </div>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowDown } from 'lucide-vue-next'
import type { AnnualStoryReport } from '@/types/annualReport'
import StorySlide from './StorySlide.vue'
import { resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
}>()

const emit = defineEmits<{
  enter: [index: number]
  start: []
  'play-trajectory': []
}>()

const avatarErr = ref(false)
const flashing = ref(false)

watch(() => props.report.user.avatarUrl, () => {
  avatarErr.value = false
})

const avatarSrc = computed(() =>
  avatarErr.value ? '/avatar.png' : resolveStoryMedia(props.report.user.avatarUrl, '/avatar.png'),
)

const heroBg = computed(() => {
  const first = props.report.overview.coverPhotos?.[0]
  return first ? resolveStoryMedia(first.previewUrl) : null
})

const filmFrames = computed(() => {
  const base = (props.report.overview.coverPhotos || []).slice(0, 6)
  if (!base.length) return []
  return [...base, ...base]
})

function triggerShutterStart() {
  flashing.value = true
  window.setTimeout(() => {
    flashing.value = false
    emit('start')
  }, 220)
}
</script>

<style scoped>
.film-edge-mask {
  mask-image: linear-gradient(90deg, transparent 0%, black 8%, black 92%, transparent 100%);
  -webkit-mask-image: linear-gradient(90deg, transparent 0%, black 8%, black 92%, transparent 100%);
}

.film-track {
  width: max-content;
  animation: filmGlide 26s linear infinite;
}

@keyframes filmGlide {
  0% { transform: translateX(0); }
  100% { transform: translateX(-50%); }
}

.animate-shutter-flash {
  animation: shutterFlash 240ms ease-out forwards;
}

@keyframes shutterFlash {
  0% { opacity: 0.92; }
  100% { opacity: 0; }
}

@media (prefers-reduced-motion: reduce) {
  .film-track,
  .animate-shutter-flash {
    animation: none !important;
  }
}
</style>
