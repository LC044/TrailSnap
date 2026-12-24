<template>
  <div
    class="ar-atelier annual-story-root relative w-full h-[100dvh] overflow-hidden bg-[#F2ECE1] dark:bg-[#090A0D] text-gray-900 dark:text-white font-sans"
    data-testid="annual-report-2026"
  >
    <!-- Dynamic Ambient Cinema Light Orbs -->
    <div class="pointer-events-none absolute inset-0 overflow-hidden z-0" aria-hidden="true">
      <div
        class="ambient-orb absolute -top-28 -left-24 w-[28rem] h-[28rem] sm:w-[38rem] sm:h-[38rem] rounded-full blur-[110px] opacity-30 dark:opacity-25 transition-colors duration-1000"
        :style="{ backgroundColor: activeAccentHex }"
      />
      <div
        class="ambient-orb absolute -bottom-32 -right-24 w-[26rem] h-[26rem] sm:w-[36rem] sm:h-[36rem] rounded-full blur-[120px] opacity-20 dark:opacity-20 transition-colors duration-1000"
        style="background-color: #C98243"
      />
      <div class="film-grain absolute inset-0 opacity-[0.04] dark:opacity-[0.06]" />
    </div>

    <!-- Top Story Progress Segments (16 Chapters) -->
    <div
      v-if="!loading && !loadError && report && report.hasAnyPhotos"
      class="fixed top-0 inset-x-0 z-40 px-3 sm:px-6 pt-2 pointer-events-auto"
      style="padding-top: calc(var(--ts-safe-area-top, 0px) + 8px)"
    >
      <div class="max-w-5xl mx-auto flex items-center gap-1" role="tablist" aria-label="年度报告章节进度">
        <button
          v-for="ch in STORY_CHAPTERS"
          :key="ch.id"
          type="button"
          role="tab"
          :aria-selected="currentChapter === ch.index"
          :aria-label="`第 ${ch.code} 页：${ch.shortTitle}`"
          :title="`${ch.code} · ${ch.shortTitle}`"
          class="group flex-1 py-1.5 focus-visible:outline-none"
          @click="scrollToChapter(ch.index)"
        >
          <span
            class="block h-1 rounded-full transition-all duration-300"
            :class="ch.index < currentChapter
              ? 'bg-[#9A4B38]/75 dark:bg-[#E8A558]/80'
              : ch.index === currentChapter
                ? 'bg-[#C84B3A] dark:bg-amber-300 scale-y-150'
                : 'bg-gray-400/35 dark:bg-white/20 group-hover:bg-gray-500/60 dark:group-hover:bg-white/40'"
          />
        </button>
      </div>

      <!-- Floating Top Glass Toolbar -->
      <div class="max-w-5xl mx-auto mt-2 flex items-center justify-between gap-2">
        <!-- Left: Back + Year Switcher -->
        <div class="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            aria-label="返回"
            class="w-9 h-9 shrink-0 rounded-full flex items-center justify-center bg-white/75 dark:bg-gray-900/75 border border-gray-200/80 dark:border-white/15 text-gray-800 dark:text-gray-100 backdrop-blur-md shadow-sm hover:bg-white dark:hover:bg-gray-800 transition-colors"
            @click="handleBack"
          >
            <ArrowLeft class="w-4 h-4" />
          </button>

          <!-- Year Dropdown -->
          <div class="relative shrink-0">
            <button
              type="button"
              data-testid="annual-year-selector"
              aria-haspopup="listbox"
              :aria-expanded="showYearMenu"
              class="whitespace-nowrap inline-flex items-center gap-1 h-9 px-2.5 sm:px-3 rounded-full bg-white/75 dark:bg-gray-900/75 border border-gray-200/80 dark:border-white/15 text-xs font-bold text-gray-800 dark:text-gray-100 backdrop-blur-md shadow-sm hover:bg-white dark:hover:bg-gray-800 transition-colors"
              @click="toggleYearMenu"
            >
              <span>{{ selectedYear }}<span class="hidden xs:inline sm:inline"> 年度</span></span>
              <ChevronDown class="w-3.5 h-3.5 opacity-75 shrink-0" />
            </button>

            <div
              v-if="showYearMenu"
              role="listbox"
              class="absolute left-0 mt-1.5 w-44 max-h-64 overflow-y-auto rounded-2xl p-1.5 bg-white/95 dark:bg-gray-900/95 border border-gray-200 dark:border-white/15 shadow-xl backdrop-blur-xl z-50"
            >
              <button
                v-for="yr in availableYears"
                :key="yr.year"
                type="button"
                role="option"
                :aria-selected="yr.year === selectedYear"
                class="w-full flex items-center justify-between px-3 py-2 rounded-xl text-xs transition-colors"
                :class="yr.year === selectedYear
                  ? 'bg-amber-500/15 text-amber-900 dark:text-amber-200 font-bold'
                  : 'text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-white/10'"
                @click="selectYear(yr.year)"
              >
                <span>{{ yr.year }} 年</span>
                <span class="font-mono text-[11px] text-gray-400 dark:text-gray-400">{{ yr.photoCount.toLocaleString() }} 张</span>
              </button>
            </div>
          </div>
        </div>

        <!-- Right: Quick Trajectory + Chapter TOC + Soundscape + DarkMode + Share -->
        <div class="flex items-center gap-1 sm:gap-1.5 shrink-0">
          <button
            v-if="report?.trajectory?.stops?.length && currentChapter !== 9"
            type="button"
            data-testid="topbar-trajectory-btn"
            class="hidden md:inline-flex items-center gap-1.5 h-9 px-3 rounded-full bg-amber-500/15 hover:bg-amber-500/25 border border-amber-700/30 dark:border-amber-300/30 text-xs ar-serif font-bold text-[#9A4B38] dark:text-amber-200 backdrop-blur-md shadow-sm transition-colors"
            @click="scrollToChapter(9)"
          >
            <Route class="w-3.5 h-3.5 shrink-0" />
            <span>1–12月足迹</span>
          </button>

          <!-- Chapter Directory Popover -->
          <div class="relative shrink-0">
            <button
              type="button"
              data-testid="chapter-toc-btn"
              aria-label="打开章节目录"
              :aria-expanded="showTocMenu"
              class="whitespace-nowrap inline-flex items-center gap-1.5 h-9 px-2.5 sm:px-3 rounded-full bg-white/75 dark:bg-gray-900/75 border border-gray-200/80 dark:border-white/15 text-xs font-semibold text-gray-800 dark:text-gray-100 backdrop-blur-md shadow-sm hover:bg-white dark:hover:bg-gray-800 transition-colors"
              @click="toggleTocMenu"
            >
              <List class="w-3.5 h-3.5 text-[#9A4B38] dark:text-[#E8A558] shrink-0" />
              <span class="font-mono">{{ String(currentChapter + 1).padStart(2, '0') }}/16</span>
              <span class="hidden sm:inline text-gray-600 dark:text-gray-300">{{ STORY_CHAPTERS[currentChapter]?.shortTitle }}</span>
            </button>

            <div
              v-if="showTocMenu"
              class="fixed left-3 right-3 top-[4.75rem] sm:absolute sm:left-auto sm:right-0 sm:top-auto sm:mt-1.5 sm:w-64 max-h-[70dvh] overflow-y-auto rounded-2xl p-2 bg-white/95 dark:bg-gray-900/95 border border-gray-200 dark:border-white/15 shadow-2xl backdrop-blur-xl z-50"
            >
              <div class="px-2.5 py-1.5 text-[11px] font-mono uppercase tracking-wider text-gray-400 dark:text-gray-500">
                16 页年度报告目录
              </div>
              <button
                v-for="ch in STORY_CHAPTERS"
                :key="ch.id"
                type="button"
                class="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-xl text-xs text-left transition-colors"
                :class="currentChapter === ch.index
                  ? 'bg-amber-500/15 text-amber-900 dark:text-amber-200 font-bold'
                  : 'text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-white/10'"
                @click="jumpFromToc(ch.index)"
              >
                <span class="font-mono text-[11px] opacity-70">{{ ch.code }}</span>
                <span class="truncate">{{ ch.shortTitle }}</span>
              </button>
            </div>
          </div>

          <!-- Ambient Soundscape Button -->
          <button
            type="button"
            :aria-label="soundPlaying ? '关闭氛围音乐' : '开启氛围音乐'"
            :title="soundPlaying ? '关闭氛围配乐' : '开启治愈氛围配乐'"
            class="w-9 h-9 rounded-full flex items-center justify-center bg-white/75 dark:bg-gray-900/75 border border-gray-200/80 dark:border-white/15 backdrop-blur-md shadow-sm hover:bg-white dark:hover:bg-gray-800 transition-colors"
            :class="soundPlaying ? 'text-amber-700 dark:text-amber-300 ring-2 ring-amber-400/50' : 'text-gray-700 dark:text-gray-200'"
            @click="toggleSound"
          >
            <Volume2 v-if="soundPlaying" class="w-4 h-4 animate-pulse" />
            <VolumeX v-else class="w-4 h-4" />
          </button>

          <!-- Light / Dark Mode Switch -->
          <button
            type="button"
            :aria-label="isDarkMode ? '切换浅色模式' : '切换深色模式'"
            class="w-9 h-9 rounded-full flex items-center justify-center bg-white/75 dark:bg-gray-900/75 border border-gray-200/80 dark:border-white/15 text-gray-700 dark:text-gray-200 backdrop-blur-md shadow-sm hover:bg-white dark:hover:bg-gray-800 transition-colors"
            @click="toggleDarkMode"
          >
            <Sun v-if="isDarkMode" class="w-4 h-4 text-amber-300" />
            <Moon v-else class="w-4 h-4" />
          </button>

          <!-- Instant Share Poster Studio Trigger -->
          <button
            type="button"
            data-testid="top-share-poster-btn"
            class="whitespace-nowrap shrink-0 inline-flex items-center gap-1.5 h-9 px-3 sm:px-3.5 rounded-full bg-[#181615] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#181615] ar-serif text-xs font-bold shadow-md hover:scale-[1.02] active:scale-[0.98] transition-all"
            @click="showShareModal = true"
          >
            <Share2 class="w-3.5 h-3.5 shrink-0 text-amber-400 dark:text-[#C84B3A]" />
            <span>生成海报</span>
          </button>
        </div>
      </div>
    </div>

    <!-- ================= LOADING STATE (Darkroom Developing) ================= -->
    <div
      v-if="loading"
      class="relative z-10 w-full h-full flex flex-col items-center justify-center text-center px-6 gap-4"
    >
      <div class="w-16 h-16 rounded-2xl bg-white/80 dark:bg-gray-900/80 border border-gray-200 dark:border-white/15 shadow-xl flex items-center justify-center">
        <Loader2 class="w-8 h-8 text-amber-600 dark:text-amber-300 animate-spin" />
      </div>
      <div class="space-y-1">
        <p class="text-base font-bold text-gray-900 dark:text-white">
          正在整理你的 {{ selectedYear }} 年度相册回忆…
        </p>
        <p class="text-xs text-gray-500 dark:text-gray-400">
          汇总拍照日历 · 年度色彩 · 走过的城市 · 出行与合影
        </p>
      </div>
    </div>

    <!-- ================= ERROR STATE ================= -->
    <div
      v-else-if="loadError"
      class="relative z-10 w-full h-full flex flex-col items-center justify-center text-center px-6 gap-4"
    >
      <p class="text-base font-semibold text-gray-800 dark:text-gray-200">
        年度报告加载失败，请稍后重试
      </p>
      <div class="flex items-center gap-3">
        <button
          type="button"
          class="px-5 py-2.5 rounded-full bg-gray-900 dark:bg-white text-white dark:text-gray-900 text-xs font-bold"
          @click="loadReport(selectedYear)"
        >
          重新加载
        </button>
        <button
          type="button"
          class="px-5 py-2.5 rounded-full bg-white dark:bg-gray-800 border border-gray-200 dark:border-white/15 text-xs font-semibold text-gray-700 dark:text-gray-200"
          @click="handleBack"
        >
          返回相册
        </button>
      </div>
    </div>

    <!-- ================= EMPTY YEAR FALLBACK ================= -->
    <div
      v-else-if="report && !report.hasAnyPhotos"
      class="relative z-10 w-full h-full flex flex-col items-center justify-center text-center px-6 gap-5"
    >
      <div class="w-16 h-16 rounded-3xl bg-white/85 dark:bg-gray-900/80 border border-gray-200 dark:border-white/15 flex items-center justify-center shadow-lg">
        <Film class="w-8 h-8 text-[#C84B3A] dark:text-[#E8A558]" />
      </div>
      <div class="space-y-1.5 max-w-md">
        <h1 class="text-2xl font-bold text-gray-900 dark:text-white">
          {{ selectedYear }} 年还没有留下照片
        </h1>
        <p class="text-sm text-gray-600 dark:text-gray-300 leading-relaxed">
          这一年暂时没有找到照片。你可以切换查看其他有照片的年份，或者回到相册上传新的照片。
        </p>
      </div>
      <div class="flex flex-wrap items-center justify-center gap-2.5">
        <button
          v-for="yr in nonEmptyYears.slice(0, 4)"
          :key="yr.year"
          type="button"
          class="px-4 py-2 rounded-full bg-[#181615] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#181615] text-xs font-bold shadow hover:opacity-90 transition-opacity"
          @click="selectYear(yr.year)"
        >
          查看 {{ yr.year }} 年报 ({{ yr.photoCount.toLocaleString() }} 张)
        </button>
        <button
          type="button"
          class="px-4 py-2 rounded-full bg-white dark:bg-gray-800 border border-gray-200 dark:border-white/15 text-xs font-semibold text-gray-700 dark:text-gray-200"
          @click="handleBack"
        >
          返回相册
        </button>
      </div>
    </div>

    <!-- ================= 16-PAGE IMMERSIVE STORY SCROLLER ================= -->
    <main
      v-else-if="report"
      ref="scrollerEl"
      class="story-scroller relative z-10 w-full h-[100dvh] overflow-y-auto snap-y snap-mandatory scroll-smooth"
      @click="closePopovers"
    >
      <!-- 01. Cover -->
      <Chapter01Cover
        :report="report"
        @enter="onChapterEnter"
        @start="handleStartStory"
        @play-trajectory="scrollToChapter(9)"
      />

      <!-- 02. Chronicle Overview -->
      <Chapter02Overview :report="report" @enter="onChapterEnter" />

      <!-- 03. First & Last Frame -->
      <Chapter03Bookends :report="report" @enter="onChapterEnter" />

      <!-- 04. 365-Day Light Matrix & Shutter Gap -->
      <Chapter04Rhythm :report="report" @enter="onChapterEnter" />

      <!-- 05. 24-Hour Circadian Dial -->
      <Chapter05Circadian :report="report" @enter="onChapterEnter" />

      <!-- 06. Midnight Darkroom & Early Dawn -->
      <Chapter06NightDawn :report="report" @enter="onChapterEnter" />

      <!-- 07. Four Seasons Interactive Gallery -->
      <Chapter07Seasons :report="report" @enter="onChapterEnter" @accent="onCustomAccent" />

      <!-- 08. Annual Color Spectrum -->
      <Chapter08Spectrum :report="report" @enter="onChapterEnter" @accent="onCustomAccent" />

      <!-- 09. Visual Subject Universe -->
      <Chapter09Subjects :report="report" @enter="onChapterEnter" />

      <!-- 10. 1-12 Month Dynamic Trajectory & 512-Dim Vector Search -->
      <Chapter10Footprints :report="report" :privacy-mask="privacyMask" @enter="onChapterEnter" />

      <!-- 11. Farthest Horizon Postcard -->
      <Chapter11Farthest :report="report" @enter="onChapterEnter" />

      <!-- 12. Rail & Cloud Dual-Engine Odyssey -->
      <Chapter12Journey :report="report" :privacy-mask="privacyMask" @enter="onChapterEnter" />

      <!-- 13. Companions & Relationships -->
      <Chapter13Companions
        :report="report"
        :privacy-mask="privacyMask"
        @enter="onChapterEnter"
        @toggle-privacy="privacyMask = !privacyMask"
      />

      <!-- 14. Busiest Day & Memory Chapters -->
      <Chapter14Highlights :report="report" :privacy-mask="privacyMask" @enter="onChapterEnter" />

      <!-- 15. Camera Gear Faith & AI Masterpiece Hall -->
      <Chapter15Craft :report="report" @enter="onChapterEnter" />

      <!-- 16. Finale: Persona Coronation, Time Capsule & Share Studio -->
      <Chapter16Finale
        :report="report"
        v-model:wish-text="wishText"
        @enter="onChapterEnter"
        @open-share="showShareModal = true"
        @replay="scrollToChapter(0)"
        @go-home="router.push('/')"
      />
    </main>

    <!-- Desktop Quick Prev / Next Chevrons -->
    <div
      v-if="!loading && !loadError && report && report.hasAnyPhotos"
      class="hidden lg:flex flex-col gap-2 fixed right-6 bottom-6 z-30"
    >
      <button
        type="button"
        aria-label="上一页"
        :disabled="currentChapter <= 0"
        class="w-10 h-10 rounded-full flex items-center justify-center bg-white/80 dark:bg-gray-900/80 border border-gray-200 dark:border-white/15 text-gray-800 dark:text-gray-100 shadow-md backdrop-blur-md disabled:opacity-35 hover:bg-white dark:hover:bg-gray-800 transition-all"
        @click="scrollToChapter(currentChapter - 1)"
      >
        <ChevronUp class="w-5 h-5" />
      </button>
      <button
        type="button"
        aria-label="下一页"
        :disabled="currentChapter >= STORY_CHAPTERS.length - 1"
        class="w-10 h-10 rounded-full flex items-center justify-center bg-white/80 dark:bg-gray-900/80 border border-gray-200 dark:border-white/15 text-gray-800 dark:text-gray-100 shadow-md backdrop-blur-md disabled:opacity-35 hover:bg-white dark:hover:bg-gray-800 transition-all"
        @click="scrollToChapter(currentChapter + 1)"
      >
        <ChevronDown class="w-5 h-5" />
      </button>
    </div>

    <!-- 3-Template HD Share Poster Studio Modal -->
    <SharePosterStudio
      v-if="report"
      v-model="showShareModal"
      :report="report"
      :wish-text="wishText"
      :privacy-mask="privacyMask"
      @toggle-privacy="privacyMask = !privacyMask"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowLeft,
  ChevronDown,
  ChevronUp,
  Film,
  List,
  Loader2,
  Moon,
  Route,
  Share2,
  Sun,
  Volume2,
  VolumeX,
} from 'lucide-vue-next'
import { getAnnualReportYears, getAnnualStoryReport } from '@/api/annualReport'
import type { AnnualStoryReport, YearAvailabilityItem } from '@/types/annualReport'
import { injectTheme } from '@/composables/useTheme'
import { useAnnualSoundscape } from '@/composables/useAnnualSoundscape'
import { STORY_CHAPTERS } from '@/components/annual-report/story/storyHelpers'
import '@/components/annual-report/story/annualAtelier.css'

import Chapter01Cover from '@/components/annual-report/story/Chapter01Cover.vue'
import Chapter02Overview from '@/components/annual-report/story/Chapter02Overview.vue'
import Chapter03Bookends from '@/components/annual-report/story/Chapter03Bookends.vue'
import Chapter04Rhythm from '@/components/annual-report/story/Chapter04Rhythm.vue'
import Chapter05Circadian from '@/components/annual-report/story/Chapter05Circadian.vue'
import Chapter06NightDawn from '@/components/annual-report/story/Chapter06NightDawn.vue'
import Chapter07Seasons from '@/components/annual-report/story/Chapter07Seasons.vue'
import Chapter08Spectrum from '@/components/annual-report/story/Chapter08Spectrum.vue'
import Chapter09Subjects from '@/components/annual-report/story/Chapter09Subjects.vue'
import Chapter10Footprints from '@/components/annual-report/story/Chapter10Footprints.vue'
import Chapter11Farthest from '@/components/annual-report/story/Chapter11Farthest.vue'
import Chapter12Journey from '@/components/annual-report/story/Chapter12Journey.vue'
import Chapter13Companions from '@/components/annual-report/story/Chapter13Companions.vue'
import Chapter14Highlights from '@/components/annual-report/story/Chapter14Highlights.vue'
import Chapter15Craft from '@/components/annual-report/story/Chapter15Craft.vue'
import Chapter16Finale from '@/components/annual-report/story/Chapter16Finale.vue'
import SharePosterStudio from '@/components/annual-report/story/SharePosterStudio.vue'

const route = useRoute()
const router = useRouter()
const { currentTheme, isDarkMode, setMode } = injectTheme()
const { isPlaying: soundPlaying, toggle: toggleSound } = useAnnualSoundscape()

const queryYear = Number.parseInt(String(route.query.year ?? ''), 10)
const selectedYear = ref<number>(Number.isFinite(queryYear) && queryYear >= 1970 && queryYear <= 2100 ? queryYear : 2026)
const availableYears = ref<YearAvailabilityItem[]>([{ year: 2026, photoCount: 0, cameraCount: 0 }])

const loading = ref(true)
const loadError = ref(false)
const report = ref<AnnualStoryReport | null>(null)
const scrollerEl = ref<HTMLElement | null>(null)

const currentChapter = ref(0)
const customAccentHex = ref<string | null>(null)
const showYearMenu = ref(false)
const showTocMenu = ref(false)
const showShareModal = ref(false)
const privacyMask = ref(false)

const DEFAULT_WISH = '希望新的一年，也能多去看看外面的世界，多拍下开心的小事。'
const wishText = ref<string>(
  localStorage.getItem(`trailsnap:annual-wish-v2:${selectedYear.value}`) || DEFAULT_WISH,
)

watch(wishText, (val) => {
  try {
    localStorage.setItem(`trailsnap:annual-wish-v2:${selectedYear.value}`, val)
  } catch {
    // ignore storage quota errors
  }
})

const nonEmptyYears = computed(() => availableYears.value.filter(y => y.photoCount > 0))

const activeAccentHex = computed(() => {
  if (customAccentHex.value && (currentChapter.value === 6 || currentChapter.value === 7)) {
    return customAccentHex.value
  }
  return STORY_CHAPTERS[currentChapter.value]?.accentHex || currentTheme.value.primary
})

function onChapterEnter(idx: number) {
  currentChapter.value = idx
  if (idx !== 6 && idx !== 7) {
    customAccentHex.value = null
  }
}

function onCustomAccent(hex: string) {
  customAccentHex.value = hex
}

function scrollToChapter(idx: number) {
  const clamped = Math.max(0, Math.min(STORY_CHAPTERS.length - 1, idx))
  currentChapter.value = clamped
  const container = scrollerEl.value
  if (!container) return
  const targetSlide = container.querySelector<HTMLElement>(`[data-chapter-index="${clamped}"]`)
  if (targetSlide) {
    targetSlide.scrollIntoView({ behavior: 'smooth', block: 'start' })
  } else {
    container.scrollTo({ top: clamped * container.clientHeight, behavior: 'smooth' })
  }
}

function handleStartStory() {
  scrollToChapter(1)
}

function toggleYearMenu() {
  showTocMenu.value = false
  showYearMenu.value = !showYearMenu.value
}

function toggleTocMenu() {
  showYearMenu.value = false
  showTocMenu.value = !showTocMenu.value
}

function closePopovers() {
  showYearMenu.value = false
  showTocMenu.value = false
}

function jumpFromToc(idx: number) {
  showTocMenu.value = false
  scrollToChapter(idx)
}

function toggleDarkMode() {
  setMode(isDarkMode.value ? 'light' : 'dark')
}

function handleBack() {
  if (window.history.length > 1) {
    router.back()
  } else {
    router.push('/')
  }
}

async function selectYear(year: number) {
  showYearMenu.value = false
  if (year === selectedYear.value && report.value) return
  selectedYear.value = year
  wishText.value = localStorage.getItem(`trailsnap:annual-wish-v2:${year}`) || DEFAULT_WISH
  router.replace({ query: { ...route.query, year: String(year) } })
  await loadReport(year)
}

async function loadReport(year: number) {
  loading.value = true
  loadError.value = false
  currentChapter.value = 0
  try {
    const data = await getAnnualStoryReport(year)
    report.value = data
  } catch (err) {
    console.error('Failed to load annual story report:', err)
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function handleKeydown(e: KeyboardEvent) {
  if (showShareModal.value) {
    if (e.key === 'Escape') showShareModal.value = false
    return
  }
  const tag = (e.target as HTMLElement | null)?.tagName
  if (tag === 'INPUT' || tag === 'TEXTAREA') return

  if (e.key === 'ArrowDown' || e.key === 'PageDown' || e.key === ' ') {
    e.preventDefault()
    scrollToChapter(currentChapter.value + 1)
  } else if (e.key === 'ArrowUp' || e.key === 'PageUp') {
    e.preventDefault()
    scrollToChapter(currentChapter.value - 1)
  } else if (e.key === 'Home') {
    e.preventDefault()
    scrollToChapter(0)
  } else if (e.key === 'End') {
    e.preventDefault()
    scrollToChapter(STORY_CHAPTERS.length - 1)
  } else if (e.key === 'Escape') {
    closePopovers()
  }
}

onMounted(async () => {
  window.addEventListener('keydown', handleKeydown)
  try {
    const yrs = await getAnnualReportYears()
    if (yrs?.years?.length) {
      availableYears.value = yrs.years
      if (!route.query.year) {
        selectedYear.value = yrs.defaultYear || 2026
      }
    }
  } catch {
    // Fallback cleanly to 2026
  }
  await loadReport(selectedYear.value)
})

onUnmounted(() => {
  window.removeEventListener('keydown', handleKeydown)
})
</script>

<style scoped>
.story-scroller {
  scrollbar-width: none;
}
.story-scroller::-webkit-scrollbar {
  display: none;
}

.film-grain {
  background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 180 180' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E");
  background-size: 180px 180px;
}

@media (prefers-reduced-motion: reduce) {
  .story-scroller {
    scroll-behavior: auto !important;
  }
}
</style>
