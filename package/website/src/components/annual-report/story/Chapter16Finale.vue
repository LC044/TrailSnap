<template>
  <StorySlide
    :chapter-index="15"
    chapter-code="16"
    eyebrow="年度总结 · 你的 2026 相册关键词"
    wide
    :bg-photo="heroBg"
    @enter="emit('enter', $event)"
  >
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 lg:gap-6 items-center">
      <!-- Left 5 Cols: Live Tilted Art Poster Easel + Quick Cover Shuffle -->
      <div class="lg:col-span-5 flex flex-col items-center gap-2">
        <div
          class="story-reveal group relative w-60 sm:w-[272px] max-w-[272px] text-left transition-transform duration-500 -rotate-1 sm:-rotate-2 hover:rotate-0"
          style="--reveal-delay: 100ms"
        >
          <div
            class="cursor-pointer rounded-2xl p-3.5 bg-[#141312] text-[#F5EFE4] border border-amber-400/35 shadow-[0_26px_64px_rgba(0,0,0,0.6)] space-y-2.5"
            @click="emit('open-share')"
          >
            <div class="flex items-center justify-between text-[10px] ar-serif text-amber-300/85">
              <span>行影集 · {{ report.year }}</span>
              <span class="ar-mono">{{ report.year }} 年度报告</span>
            </div>

            <!-- 2x2 Scenic + Life Diverse Montage -->
            <div class="grid grid-cols-2 gap-1.5">
              <div
                v-for="(p, idx) in previewPhotos"
                :key="`${p.id}-${idx}`"
                class="aspect-square rounded overflow-hidden bg-gray-800 dark:bg-gray-800"
              >
                <img :src="resolveStoryMedia(p.thumbnailUrl)" alt="" class="w-full h-full object-cover" loading="lazy" />
              </div>
            </div>

            <div class="space-y-0.5">
              <div class="text-[10px] ar-serif text-amber-300">{{ report.user.nickname }} · 年度相册总结</div>
              <div class="ar-serif text-lg sm:text-xl font-black text-white">{{ report.persona.title }}</div>
              <p class="ar-serif text-[11px] text-amber-100/85 line-clamp-1 italic">“{{ wishText }}”</p>
            </div>

            <!-- Spectrum Accent Strip with subtle border so dark swatches remain visible -->
            <div v-if="report.spectrum.palette.length" class="flex h-2 rounded-full overflow-hidden ring-1 ring-white/25">
              <span
                v-for="sw in report.spectrum.palette"
                :key="sw.key"
                class="h-full"
                :style="{ backgroundColor: sw.hex, width: `${Math.max(12, sw.ratio)}%` }"
              />
            </div>

            <div class="flex items-center justify-between text-[11px] ar-serif text-amber-300 group-hover:underline">
              <span>点击生成年度分享海报（3 款样式可选） →</span>
            </div>
          </div>
        </div>

        <button
          v-if="allPool.length > 4"
          type="button"
          class="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-white/75 dark:bg-black/45 border border-black/10 dark:border-white/15 text-[11px] ar-serif text-gray-700 dark:text-gray-200 hover:bg-white dark:hover:bg-black/65 transition-colors"
          @click="shufflePreview"
        >
          <RefreshCw class="w-3 h-3 text-amber-600 dark:text-amber-300" />
          <span>换一组封面照片</span>
        </button>
      </div>

      <!-- Right 7 Cols: Collector Coronation Scroll & 2027 Letter -->
      <div class="lg:col-span-7 space-y-3.5">
        <div class="story-reveal space-y-1.5" style="--reveal-delay: 160ms">
          <div class="flex flex-wrap items-center gap-2">
            <span class="ar-seal text-xs">{{ report.persona.rarity }}</span>
            <span class="ar-mono text-xs text-gray-500 dark:text-gray-400">{{ report.persona.archetypeCode }}</span>
          </div>

          <h2 class="ar-serif text-3xl sm:text-5xl font-black text-gray-900 dark:text-white tracking-wide">
            {{ report.persona.title }}
          </h2>

          <p class="ar-serif text-xs sm:text-sm text-gray-700 dark:text-gray-200 leading-relaxed">
            {{ report.persona.summary }}
          </p>

          <!-- Poetic Literary Stamp Keywords -->
          <div class="flex flex-wrap gap-1.5 pt-0.5">
            <span
              v-for="kw in report.persona.keywords"
              :key="kw"
              class="px-2.5 py-0.5 rounded border border-amber-700/30 dark:border-amber-300/30 bg-amber-500/10 text-amber-900 dark:text-amber-200 text-xs ar-serif"
            >
              {{ kw }}
            </span>
          </div>
        </div>

        <!-- Ruled Letter-Paper Note to 2027 (No flat system emoji!) -->
        <div
          class="story-reveal p-3.5 sm:p-4 rounded-2xl bg-[#FAF6EC] dark:bg-[#191715] border border-black/10 dark:border-white/15 shadow-md space-y-2"
          style="--reveal-delay: 240ms"
        >
          <div class="flex items-center justify-between gap-2">
            <label for="annual-time-capsule-input" class="inline-flex items-center gap-1.5 ar-serif text-xs font-bold text-[#221E1B] dark:text-[#F2ECE1]">
              <Feather class="w-3.5 h-3.5 text-[#C84B3A] dark:text-amber-300 shrink-0" />
              <span>写给 {{ report.year + 1 }} 年的一句话（会印在分享海报上）</span>
            </label>
            <button
              type="button"
              class="inline-flex items-center gap-1 text-[11px] ar-serif text-[#9A4B38] dark:text-amber-300 hover:underline shrink-0"
              @click="cyclePresetWish"
            >
              <RefreshCw class="w-3 h-3" />
              <span>换一句寄语</span>
            </button>
          </div>
          <input
            id="annual-time-capsule-input"
            :value="wishText"
            type="text"
            maxlength="46"
            placeholder="写下一句留给明年的话…"
            class="w-full px-1 py-1.5 bg-transparent border-b border-dashed border-[#B8AD9B] dark:border-white/25 ar-serif text-xs sm:text-sm text-gray-900 dark:text-white focus:outline-none focus:border-[#C84B3A]"
            @input="onWishInput"
          />
        </div>

        <!-- Ceremonial CTA Buttons (Concise label fits 320px-390px cleanly!) -->
        <div class="story-reveal flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 pt-0.5" style="--reveal-delay: 320ms">
          <button
            type="button"
            data-testid="open-share-poster-btn"
            class="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-6 py-3 rounded-full bg-[#181615] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#181615] ar-serif font-bold text-sm sm:text-base shadow-2xl hover:scale-[1.02] active:scale-[0.98] transition-all"
            @click="emit('open-share')"
          >
            <Share2 class="w-4 h-4 shrink-0 text-amber-400 dark:text-[#C84B3A]" />
            <span>生成 {{ report.year }} 年度海报</span>
          </button>

          <div class="flex items-center justify-center gap-2 shrink-0">
            <button
              type="button"
              class="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-full bg-white/80 dark:bg-white/10 border border-gray-900/15 dark:border-white/15 ar-serif text-xs font-bold text-gray-800 dark:text-gray-200"
              @click="emit('replay')"
            >
              <RotateCcw class="w-3.5 h-3.5 shrink-0" />
              <span>再看一遍</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-full bg-white/80 dark:bg-white/10 border border-gray-900/15 dark:border-white/15 ar-serif text-xs font-bold text-gray-800 dark:text-gray-200"
              @click="emit('go-home')"
            >
              <Home class="w-3.5 h-3.5 shrink-0" />
              <span>返回相册</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { Feather, Home, RefreshCw, RotateCcw, Share2 } from 'lucide-vue-next'
import type { AnnualStoryReport } from '@/types/annualReport'
import StorySlide from './StorySlide.vue'
import { resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
  wishText: string
}>()

const emit = defineEmits<{
  enter: [index: number]
  'update:wishText': [val: string]
  'open-share': []
  replay: []
  'go-home': []
}>()

const previewOffset = ref(0)
const allPool = computed(() => {
  const pool = props.report.persona.posterPhotos?.length
    ? props.report.persona.posterPhotos
    : props.report.overview.coverPhotos
  return pool || []
})

const previewPhotos = computed(() => {
  const list = allPool.value
  if (!list.length) return []
  const off = previewOffset.value % list.length
  return [...list.slice(off), ...list.slice(0, off)].slice(0, 4)
})

function shufflePreview() {
  if (allPool.value.length > 1) {
    previewOffset.value = (previewOffset.value + 2) % allPool.value.length
  }
}

const heroBg = computed(() => (previewPhotos.value[0] ? resolveStoryMedia(previewPhotos.value[0].previewUrl) : null))

const PRESET_WISHES = [
  '希望新的一年，也能多去看看外面的世界，多拍下开心的小事。',
  '愿 2027 年平安顺遂，想去的地方都能去成，想见的人都在身边。',
  '好好吃饭，好好生活，把平凡的日子过得热气腾腾。',
  '明年也要多出去走走，多和家人朋友拍些好看的合照。',
  '日子不紧不慢，愿新的一年眼里总有好风景。',
]

function cyclePresetWish() {
  const curIdx = PRESET_WISHES.indexOf(props.wishText)
  const nextIdx = curIdx >= 0 ? (curIdx + 1) % PRESET_WISHES.length : 1
  emit('update:wishText', PRESET_WISHES[nextIdx])
}

function onWishInput(e: Event) {
  emit('update:wishText', (e.target as HTMLInputElement).value)
}
</script>
