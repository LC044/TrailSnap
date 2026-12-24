<template>
  <StorySlide
    :chapter-index="9"
    chapter-code="10"
    eyebrow="年度足迹 · 1—12 月走过的地方"
    wide
    :bg-photo="activeHeroUrl"
    @enter="handleEnter"
  >
    <div class="flex flex-col gap-1.5 sm:gap-2.5">
      <!-- Top Row: Mode Switch + Photo Theme Pills + Natural Photo Search -->
      <div
        class="story-reveal flex flex-col lg:flex-row lg:items-center justify-between gap-1.5 sm:gap-2"
        style="--reveal-delay: 60ms"
      >
        <!-- Preset Theme Filters -->
        <div class="flex items-center gap-1.5 overflow-x-auto no-scrollbar">
          <button
            type="button"
            data-testid="trajectory-mode-chronological"
            class="shrink-0 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs ar-serif font-bold border transition-all"
            :class="viewMode === 'trajectory'
              ? 'bg-[#C84B3A] text-white border-[#C84B3A] shadow-md'
              : 'bg-white/80 dark:bg-black/50 text-gray-800 dark:text-gray-200 border-black/10 dark:border-white/15 hover:bg-white dark:hover:bg-black/70'"
            @click="switchToTrajectoryMode"
          >
            <Route class="w-3.5 h-3.5" />
            <span>1–12月足迹回放</span>
          </button>

          <button
            v-for="lens in vectorLenses"
            :key="lens.key"
            type="button"
            :data-testid="`vector-lens-${lens.key}`"
            class="shrink-0 inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs ar-serif border transition-all"
            :class="viewMode === 'lens' && activeLensKey === lens.key
              ? 'bg-[#181615] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#181615] border-transparent font-bold shadow-md'
              : 'bg-white/75 dark:bg-black/45 text-gray-700 dark:text-gray-300 border-black/10 dark:border-white/15 hover:bg-white dark:hover:bg-black/65'"
            @click="selectVectorLens(lens.key)"
          >
            <Sparkles class="w-3 h-3 text-amber-600 dark:text-amber-300" />
            <span>{{ lens.label }}</span>
          </button>
        </div>

        <!-- Natural Photo Search Capsule -->
        <form
          class="flex items-center gap-1.5 shrink-0 bg-white/85 dark:bg-black/55 border border-black/10 dark:border-white/15 rounded-full pl-3 pr-1.5 py-0.5 sm:py-1 shadow-sm backdrop-blur-md"
          @submit.prevent="submitVectorSearch"
        >
          <Search class="w-3.5 h-3.5 text-amber-700 dark:text-amber-300 shrink-0" />
          <input
            v-model="searchInput"
            type="text"
            data-testid="annual-vector-search-input"
            placeholder="搜照片：樱花 / 滑雪 / 海边…"
            class="flex-1 sm:w-44 bg-transparent text-xs ar-serif text-gray-900 dark:text-white placeholder-gray-400 dark:placeholder-gray-500 focus:outline-none"
          />
          <button
            v-if="searchInput || viewMode === 'search'"
            type="button"
            aria-label="清空搜索"
            class="p-1 text-gray-400 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200"
            @click="clearVectorSearch"
          >
            <X class="w-3 h-3" />
          </button>
          <button
            type="submit"
            data-testid="annual-vector-search-btn"
            :disabled="searching || !searchInput.trim()"
            class="px-2.5 py-1 rounded-full bg-[#181615] dark:bg-[#E8A558] text-[#F5EFE4] dark:text-[#141312] text-[11px] ar-serif font-bold disabled:opacity-45 transition-opacity"
          >
            {{ searching ? '搜索中' : '搜索' }}
          </button>
        </form>
      </div>

      <!-- Main 2-Column Cinema Stage: Left 7 Cols 60fps Trajectory Canvas + Right 5 Cols Polaroid / Vector Match Stage -->
      <div
        class="story-reveal grid grid-cols-1 lg:grid-cols-12 gap-2 sm:gap-3 items-stretch"
        style="--reveal-delay: 130ms"
      >
        <!-- Left: 60fps High-DPI China Cartographic Trajectory Stage -->
        <div
          ref="mapWrapEl"
          class="lg:col-span-7 relative h-[176px] sm:h-[300px] lg:h-[366px] rounded-2xl overflow-hidden bg-[#0D1017] text-[#F5EFE4] border border-amber-500/30 shadow-[0_22px_56px_rgba(0,0,0,0.5)] select-none"
        >
          <canvas
            ref="canvasEl"
            data-testid="annual-trajectory-canvas"
            class="block w-full h-full cursor-grab active:cursor-grabbing touch-none"
            @pointerdown="onPointerDown"
            @pointermove="onPointerMove"
            @pointerup="onPointerUp"
            @pointercancel="onPointerUp"
            @wheel.prevent="onWheel"
          />

          <!-- Top-Left Live Odometer HUD -->
          <div class="pointer-events-none absolute top-3 left-3.5 right-24 z-10 space-y-1">
            <div class="inline-flex flex-wrap items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-black/65 border border-amber-400/30 backdrop-blur-md text-[11px] ar-serif text-amber-300">
              <span>{{ hudEyebrow }}</span>
            </div>
            <div class="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 drop-shadow">
              <span class="ar-serif text-base sm:text-xl font-black text-white">
                {{ hudHeadline }}
              </span>
              <span
                v-if="viewMode === 'trajectory' && !filteredEmptyMonthNotice && liveCumulativeKm > 0"
                class="ar-serif text-xs sm:text-sm font-bold text-amber-300 tabular-nums"
              >
                旅程累计 {{ liveCumulativeKm.toLocaleString() }} 公里
              </span>
              <span
                v-else-if="viewMode !== 'trajectory' && matchedSearchCityCount > 0"
                class="ar-serif text-xs sm:text-sm font-bold text-amber-300"
              >
                共在 {{ matchedSearchCityCount }} 座城市拍到过
              </span>
            </div>
          </div>

          <!-- Top-Right Camera Lens Toggle (Follow vs Panorama) -->
          <div class="absolute top-3 right-3 z-10 flex items-center gap-1.5">
            <button
              v-if="viewMode === 'trajectory' && stops.length > 1"
              type="button"
              class="px-2.5 py-1 rounded-full bg-black/65 hover:bg-black/85 border border-white/15 text-[11px] ar-serif text-amber-200 backdrop-blur-md transition-colors"
              @click="toggleCameraFollow"
            >
              {{ cameraFollow ? '跟随路线' : '查看全国' }}
            </button>
          </div>

          <!-- Empty GPS Graceful Hint -->
          <div
            v-if="stops.length === 0"
            class="absolute inset-0 flex flex-col items-center justify-center bg-[#0D1017]/85 text-center px-6"
          >
            <p class="ar-serif text-sm text-amber-200">开启拍照定位后，这里会为你串联 1—12 月走过的足迹路线。</p>
          </div>
        </div>

        <!-- Right: Synchronized Stop Photo Card OR Theme/Search Results -->
        <div
          class="lg:col-span-5 rounded-2xl p-2.5 sm:p-3.5 bg-[#FAF6EC] dark:bg-[#161513] border border-black/10 dark:border-white/15 shadow-xl flex flex-col justify-between gap-2"
        >
          <!-- ====== MODE A: 1-12 MONTH CHRONOLOGICAL STOP CARD ====== -->
          <template v-if="viewMode === 'trajectory'">
            <div v-if="filteredEmptyMonthNotice" class="flex-1 flex flex-col items-center justify-center text-center px-3 py-6 space-y-2">
              <span class="ar-seal text-xs">{{ selectedMonth }}月 · 暂无记录</span>
              <h3 class="ar-serif text-base font-bold text-gray-900 dark:text-white">
                这个月没有留下出游或生活照片
              </h3>
              <p class="ar-serif text-xs text-gray-600 dark:text-gray-300 leading-relaxed">
                大概这段时间正忙着日常的工作与生活吧，留一点空白也挺好。
              </p>
              <button
                v-if="stops.length > 0"
                type="button"
                class="mt-1 px-3.5 py-1.5 rounded-full bg-[#181615] dark:bg-[#F5EFE4] text-[#F5EFE4] dark:text-[#181615] text-xs ar-serif font-bold"
                @click="resumePlaybackFromStart"
              >
                重新播放全年足迹
              </button>
            </div>

            <template v-else-if="displayCardPhoto">
              <div class="flex items-center justify-between gap-2">
                <div class="min-w-0">
                  <div class="ar-serif text-[11px] text-[#9A4B38] dark:text-amber-300">
                    {{ activeStop ? `第 ${String(activeStop.index + 1).padStart(2, '0')} / ${stops.length} 站 · ${activeStop.dateRangeLabel}` : `${selectedMonth}月精选` }}
                  </div>
                  <div class="ar-serif text-base sm:text-lg font-black text-gray-900 dark:text-white truncate">
                    {{ activeStop ? formatCity(activeStop.city, activeStop.index) : `${selectedMonth}月回忆` }}
                    <span v-if="activeStop?.district && !privacyMask" class="text-xs font-normal text-gray-600 dark:text-gray-400">
                      · {{ activeStop.district }}
                    </span>
                  </div>
                </div>
                <span
                  v-if="activeStop && activeStop.legDistanceKm > 0"
                  class="shrink-0 px-2 py-0.5 rounded bg-amber-500/15 border border-amber-600/30 text-[11px] ar-serif font-bold text-amber-900 dark:text-amber-200"
                >
                  +{{ activeStop.legDistanceKm.toLocaleString() }} 公里
                </span>
                <span
                  v-else-if="activeStop?.isFirstDiscovery"
                  class="shrink-0 ar-seal text-[10px]"
                >
                  今年初访
                </span>
              </div>

              <!-- Hero Curated Frame -->
              <div class="relative aspect-[16/9] sm:aspect-[16/10] rounded-xl overflow-hidden bg-black ring-1 ring-black/10 dark:ring-white/15">
                <img
                  :key="displayCardPhoto.id"
                  :src="resolveStoryMedia(displayCardPhoto.previewUrl)"
                  alt=""
                  class="w-full h-full object-cover transition-all duration-500"
                />
                <div class="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-black/25" />

                <!-- Clean Location / Month Tag (never mislabels photo subject) -->
                <div class="absolute top-2 left-2 right-2 flex items-center justify-between gap-1.5">
                  <span class="px-2.5 py-0.5 rounded-full bg-black/65 backdrop-blur-md text-[10px] ar-serif text-amber-200 border border-amber-400/30">
                    {{ !privacyMask && (activeStop?.city || displayCardPhoto.city) ? (activeStop?.city || displayCardPhoto.city) : `${selectedMonth}月精选` }}
                  </span>
                </div>

                <div class="absolute bottom-2 left-2.5 right-2.5 flex items-end justify-between gap-2 text-white">
                  <p class="ar-serif text-xs leading-snug line-clamp-2 drop-shadow">
                    “{{ displayCardPhoto.narrative || activeStop?.storyNote || '路上的风景，都被照片好好记了下来。' }}”
                  </p>
                  <span class="ar-date-burn text-[10px] shrink-0">{{ displayCardPhoto.dateLabel }}</span>
                </div>
              </div>

              <!-- Supporting Stop / Month Thumbnails -->
              <div class="flex items-center justify-between gap-2">
                <div class="flex items-center gap-1.5 overflow-x-auto no-scrollbar">
                  <button
                    v-for="(p, pIdx) in currentStopPhotos"
                    :key="p.id"
                    type="button"
                    class="w-11 h-8 sm:w-12 sm:h-9 rounded-md overflow-hidden shrink-0 border-2 transition-all bg-black"
                    :class="subPhotoIdx === pIdx ? 'border-[#C84B3A] dark:border-amber-400 scale-105' : 'border-transparent opacity-70 hover:opacity-100'"
                    @click="selectStopSubPhoto(pIdx)"
                  >
                    <img :src="resolveStoryMedia(p.thumbnailUrl)" alt="" class="w-full h-full object-cover" />
                  </button>
                </div>
                <span class="ar-serif text-[11px] text-gray-500 dark:text-gray-400 shrink-0">
                  本站精选 {{ activeStop?.curatedCount || currentStopPhotos.length }} 张
                </span>
              </div>
            </template>
          </template>

          <!-- ====== MODE B: THEME FILTER / PHOTO SEARCH GALLERY ====== -->
          <template v-else>
            <div class="flex items-center justify-between gap-2">
              <div class="min-w-0">
                <div class="ar-serif text-[11px] text-[#9A4B38] dark:text-amber-300">
                  {{ viewMode === 'lens' ? '主题照片精选' : '按画面内容查找' }}
                </div>
                <div class="ar-serif text-sm sm:text-base font-black text-gray-900 dark:text-white truncate">
                  找到 {{ vectorDisplayPhotos.length }} 张「{{ vectorActiveTitle }}」相关照片
                </div>
              </div>
              <button
                type="button"
                class="shrink-0 px-2.5 py-1 rounded-full bg-black/5 dark:bg-white/10 text-[11px] ar-serif font-bold text-gray-800 dark:text-gray-200 hover:bg-black/10 dark:hover:bg-white/20"
                @click="switchToTrajectoryMode"
              >
                ← 返回足迹
              </button>
            </div>

            <div v-if="vectorDisplayPhotos.length === 0 && !searching" class="flex-1 flex flex-col items-center justify-center text-center py-6 space-y-1.5">
              <p class="ar-serif text-xs text-gray-600 dark:text-gray-300">
                今年的精选照片里没有找到「{{ vectorActiveTitle }}」，换个词试试看吧：
              </p>
              <div class="flex flex-wrap justify-center gap-1.5 pt-1">
                <button
                  v-for="kw in ['樱花', '滑雪', '海边', '夜景', '小猫']"
                  :key="kw"
                  type="button"
                  class="px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-900 dark:text-amber-200 text-[11px] ar-serif"
                  @click="quickSearchKeyword(kw)"
                >
                  试试「{{ kw }}」
                </button>
              </div>
            </div>

            <template v-else-if="selectedVectorPhoto">
              <div class="relative aspect-[16/9] rounded-xl overflow-hidden bg-black ring-1 ring-black/10 dark:ring-white/15">
                <img
                  :key="selectedVectorPhoto.id"
                  :src="resolveStoryMedia(selectedVectorPhoto.previewUrl)"
                  alt=""
                  class="w-full h-full object-cover"
                />
                <div class="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-black/25" />
                <div class="absolute top-2 left-2 right-2 flex items-center justify-between">
                  <span class="px-2.5 py-0.5 rounded-full bg-black/65 text-[10px] ar-serif text-amber-200 border border-amber-400/30">
                    {{ !privacyMask && selectedVectorPhoto.city ? selectedVectorPhoto.city : vectorActiveTitle }}
                  </span>
                </div>
                <div class="absolute bottom-2 left-2.5 right-2.5 flex items-end justify-between gap-2 text-white">
                  <p class="ar-serif text-xs line-clamp-1">
                    {{ selectedVectorPhoto.narrative || vectorActiveSubtitle }}
                  </p>
                  <span class="ar-mono text-[10px] text-amber-200 shrink-0">
                    {{ selectedVectorPhoto.dateLabel }}
                  </span>
                </div>
              </div>

              <!-- 4-Col Contact Sheet of Vector-Matched Photos -->
              <div class="grid grid-cols-4 gap-1.5">
                <button
                  v-for="(vp, vIdx) in vectorDisplayPhotos.slice(0, 8)"
                  :key="vp.id"
                  type="button"
                  class="relative aspect-[4/3] rounded-md overflow-hidden bg-black border-2 transition-all"
                  :class="vectorPhotoIdx === vIdx ? 'border-[#C84B3A] dark:border-amber-400 scale-[1.03] z-10' : 'border-transparent opacity-75 hover:opacity-100'"
                  @click="vectorPhotoIdx = vIdx"
                >
                  <img :src="resolveStoryMedia(vp.thumbnailUrl)" alt="" class="w-full h-full object-cover" />
                  <span class="absolute bottom-0.5 right-0.5 px-1 rounded bg-black/65 text-[8px] ar-mono text-amber-200">
                    {{ vp.dateLabel }}
                  </span>
                </button>
              </div>
            </template>
          </template>
        </div>
      </div>

      <!-- Bottom Bar: Play/Pause + Speed + 1月..12月 Chronological Film Timeline Scrubber -->
      <div
        class="story-reveal rounded-2xl px-2.5 py-1.5 sm:px-3 sm:py-2 bg-[#161412] text-[#F5EFE4] border border-amber-500/25 shadow-lg flex flex-col sm:flex-row items-stretch sm:items-center gap-1.5 sm:gap-2"
        style="--reveal-delay: 200ms"
      >
        <!-- Playback Transport Controls -->
        <div class="flex items-center justify-between sm:justify-start gap-1.5 shrink-0">
          <button
            type="button"
            data-testid="trajectory-play-btn"
            class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#C84B3A] hover:bg-[#B53F2F] text-white text-xs ar-serif font-bold shadow transition-colors"
            @click="togglePlay"
          >
            <Pause v-if="isPlaying" class="w-3.5 h-3.5" />
            <Play v-else class="w-3.5 h-3.5 fill-current" />
            <span>{{ isPlaying ? '暂停播放' : '播放足迹' }}</span>
          </button>

          <button
            type="button"
            data-testid="trajectory-speed-btn"
            class="px-2.5 py-1 rounded-full bg-white/10 dark:bg-white/10 hover:bg-white/20 dark:hover:bg-white/20 text-[11px] ar-mono text-amber-200 transition-colors"
            @click="cycleSpeed"
          >
            {{ playSpeed }}×
          </button>
        </div>

        <!-- 1月 -> 12月 Interactive Film Month Strip -->
        <div class="flex-1 grid grid-cols-6 sm:grid-cols-12 gap-1">
          <button
            v-for="mc in monthChapters"
            :key="mc.month"
            type="button"
            :data-testid="`trajectory-month-btn-${mc.month}`"
            :title="`${mc.monthLabel}：${mc.headline}`"
            class="relative py-1 px-1 rounded-lg text-center transition-all border"
            :class="selectedMonth === mc.month && viewMode === 'trajectory'
              ? 'bg-amber-400 text-[#141312] border-amber-300 font-black shadow'
              : mc.curatedCount > 0
                ? 'bg-white/5 dark:bg-white/5 text-amber-100 border-white/10 hover:bg-white/15 dark:hover:bg-white/15'
                : 'bg-transparent text-gray-500 dark:text-gray-500 border-white/5 opacity-55 hover:opacity-85'"
            @click="seekToMonth(mc.month)"
          >
            <div class="text-[11px] ar-serif leading-tight">{{ mc.month }}月</div>
            <div class="text-[8px] ar-mono leading-none mt-0.5 opacity-80">
              {{ mc.curatedCount > 0 ? `${mc.curatedCount}张` : '—' }}
            </div>
          </button>
        </div>
      </div>
    </div>
  </StorySlide>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { Pause, Play, Route, Search, Sparkles, X } from 'lucide-vue-next'
import { searchAnnualVectorMemories } from '@/api/annualReport'
import type {
  AnnualStoryReport,
  StoryPhotoCard,
  TrajectoryMonthChapter,
  TrajectoryStopItem,
} from '@/types/annualReport'
import { CHINA_PROVINCE_SHAPES } from '@/utils/lifeOdysseyChinaGeo'
import { cleanPlaceName, normalizeProvinceCanonical } from '@/utils/lifeOdysseyEngine'
import StorySlide from './StorySlide.vue'
import { resolveStoryMedia } from './storyHelpers'

const props = defineProps<{
  report: AnnualStoryReport
  privacyMask?: boolean
}>()

const emit = defineEmits<{
  enter: [index: number]
}>()

const mapWrapEl = ref<HTMLElement | null>(null)
const canvasEl = ref<HTMLCanvasElement | null>(null)

const traj = computed(() => props.report.trajectory)
const stops = computed<TrajectoryStopItem[]>(() => traj.value?.stops || [])
const monthChapters = computed<TrajectoryMonthChapter[]>(() => {
  if (traj.value?.months?.length === 12) return traj.value.months
  return Array.from({ length: 12 }, (_, idx) => ({
    month: idx + 1,
    monthLabel: `${idx + 1}月`,
    hasJourney: false,
    rawCount: 0,
    curatedCount: 0,
    filteredOutCount: 0,
    cities: [],
    headline: '留白',
    semanticTheme: '留白',
    photos: [],
  }))
})
const vectorLenses = computed(() => (traj.value?.vectorLenses || []).slice(0, 6))

type ViewMode = 'trajectory' | 'lens' | 'search'
const viewMode = ref<ViewMode>('trajectory')
const activeLensKey = ref<string>('')
const searchInput = ref('')
const searching = ref(false)
const customSearchQuery = ref('')
const customSearchResults = ref<StoryPhotoCard[]>([])
const vectorPhotoIdx = ref(0)

// Playback state: playCursor spans 0 .. Math.max(0, stops.length - 1)
const isPlaying = ref(false)
const playSpeed = ref<1 | 2>(1)
const playCursor = ref(0)
const selectedMonth = ref<number>(stops.value[0]?.month || 1)
const subPhotoIdx = ref(0)
const inspectEmptyMonth = ref<number | null>(null)
const cameraFollow = ref(true)

// Smooth spring camera state (in geographic degrees)
let camLng = 112.5
let camLat = 32.5
let camSpan = 26.0
let userPanOffsetLng = 0
let userPanOffsetLat = 0
let userZoomMul = 1.0

let isDragging = false
let lastPtrX = 0
let lastPtrY = 0
let rafId: number | null = null
let lastFrameTs = 0
let resizeObs: ResizeObserver | null = null

const currentStopIndex = computed(() => {
  if (!stops.value.length) return 0
  return Math.max(0, Math.min(stops.value.length - 1, Math.floor(playCursor.value + 0.02)))
})

const activeStop = computed<TrajectoryStopItem | null>(() => {
  if (!stops.value.length) return null
  return stops.value[currentStopIndex.value] || stops.value[0]
})

watch(currentStopIndex, (idx) => {
  subPhotoIdx.value = 0
  const st = stops.value[idx]
  if (st && inspectEmptyMonth.value === null) {
    selectedMonth.value = st.month
  }
})

const filteredEmptyMonthNotice = computed<TrajectoryMonthChapter | null>(() => {
  if (inspectEmptyMonth.value === null) return null
  const mc = monthChapters.value.find(m => m.month === inspectEmptyMonth.value)
  return mc && mc.curatedCount === 0 ? mc : null
})

const currentStopPhotos = computed<StoryPhotoCard[]>(() => {
  if (activeStop.value?.photos?.length) return activeStop.value.photos
  const mc = monthChapters.value.find(m => m.month === selectedMonth.value)
  return mc?.photos || []
})

const displayCardPhoto = computed<StoryPhotoCard | null>(() => {
  return currentStopPhotos.value[subPhotoIdx.value] || currentStopPhotos.value[0] || activeStop.value?.heroPhoto || null
})

const activeLensObj = computed(() => vectorLenses.value.find(l => l.key === activeLensKey.value) || null)

const vectorDisplayPhotos = computed<StoryPhotoCard[]>(() => {
  if (viewMode.value === 'lens') return activeLensObj.value?.photos || []
  if (viewMode.value === 'search') return customSearchResults.value
  return []
})

const selectedVectorPhoto = computed<StoryPhotoCard | null>(() => {
  return vectorDisplayPhotos.value[vectorPhotoIdx.value] || vectorDisplayPhotos.value[0] || null
})

const vectorActiveTitle = computed(() => {
  if (viewMode.value === 'lens') return activeLensObj.value?.label || '主题精选'
  return customSearchQuery.value || searchInput.value
})

const vectorActiveSubtitle = computed(() => {
  if (viewMode.value === 'lens') return activeLensObj.value?.subtitle || ''
  return `今年拍下的「${customSearchQuery.value}」相关照片`
})

const activeHeroUrl = computed(() => {
  const p = viewMode.value === 'trajectory' ? displayCardPhoto.value : selectedVectorPhoto.value
  return p ? resolveStoryMedia(p.previewUrl) : null
})

const liveCumulativeKm = computed(() => {
  if (!stops.value.length) return props.report.footprints.photoTrajectoryKm || 0
  if (viewMode.value !== 'trajectory') return traj.value.trajectoryDistanceKm
  const i0 = Math.floor(playCursor.value)
  const i1 = Math.min(stops.value.length - 1, i0 + 1)
  const frac = playCursor.value - i0
  const km0 = stops.value[i0]?.cumulativeDistanceKm || 0
  const km1 = stops.value[i1]?.cumulativeDistanceKm || km0
  return Math.round(km0 + (km1 - km0) * frac)
})

const matchedSearchCityCount = computed(() => {
  const cities = new Set(
    vectorDisplayPhotos.value.map(p => p.city).filter((c): c is string => Boolean(c)),
  )
  return cities.size
})

const hudEyebrow = computed(() => {
  if (viewMode.value !== 'trajectory') {
    return '按画面查看足迹'
  }
  if (filteredEmptyMonthNotice.value) {
    return `${selectedMonth.value}月 · 足迹记录`
  }
  const st = activeStop.value
  if (!st) return `${props.report.year} 年度足迹`
  return `${st.monthLabel} · 第 ${st.index + 1} 站`
})

const hudHeadline = computed(() => {
  if (viewMode.value !== 'trajectory') {
    return `拍到「${vectorActiveTitle.value}」的城市`
  }
  if (filteredEmptyMonthNotice.value) {
    return `${selectedMonth.value}月 · 暂无出游照片`
  }
  const st = activeStop.value
  if (!st) return `走过 ${props.report.footprints.provinceCount} 省 · ${props.report.footprints.cityCount} 城`
  if (st.index > 0) {
    const prev = stops.value[st.index - 1]
    if (prev && prev.city !== st.city) {
      return `${formatCity(prev.city, prev.index)} ➔ ${formatCity(st.city, st.index)}`
    }
  }
  return formatCity(st.city, st.index)
})

function formatCity(city: string, idx = 0): string {
  if (!props.privacyMask) return cleanPlaceName(city)
  if (city === props.report.footprints.homeCity) return '常驻城市'
  return `城市 ${String((idx % 9) + 1).padStart(2, '0')}`
}

function selectStopSubPhoto(idx: number) {
  subPhotoIdx.value = idx
  isPlaying.value = false
}

function switchToTrajectoryMode() {
  viewMode.value = 'trajectory'
  inspectEmptyMonth.value = null
  requestDraw()
}

function selectVectorLens(key: string) {
  isPlaying.value = false
  viewMode.value = 'lens'
  activeLensKey.value = key
  vectorPhotoIdx.value = 0
  cameraFollow.value = false
  requestDraw()
}

async function submitVectorSearch() {
  const q = searchInput.value.trim()
  if (!q) return
  isPlaying.value = false
  searching.value = true
  viewMode.value = 'search'
  customSearchQuery.value = q
  vectorPhotoIdx.value = 0
  cameraFollow.value = false
  try {
    const resp = await searchAnnualVectorMemories(props.report.year, q, 12)
    customSearchResults.value = resp.results || []
  } catch {
    customSearchResults.value = []
  } finally {
    searching.value = false
    requestDraw()
  }
}

function quickSearchKeyword(kw: string) {
  searchInput.value = kw
  submitVectorSearch()
}

function clearVectorSearch() {
  searchInput.value = ''
  customSearchQuery.value = ''
  customSearchResults.value = []
  switchToTrajectoryMode()
}

function toggleCameraFollow() {
  cameraFollow.value = !cameraFollow.value
  userPanOffsetLng = 0
  userPanOffsetLat = 0
  userZoomMul = 1.0
  requestDraw()
}

function togglePlay() {
  if (!stops.value.length) return
  viewMode.value = 'trajectory'
  inspectEmptyMonth.value = null
  if (isPlaying.value) {
    isPlaying.value = false
  } else {
    if (playCursor.value >= stops.value.length - 1 - 0.02) {
      playCursor.value = 0
    }
    isPlaying.value = true
    lastFrameTs = performance.now()
    ensureAnimationLoop()
  }
}

function resumePlaybackFromStart() {
  inspectEmptyMonth.value = null
  playCursor.value = 0
  isPlaying.value = true
  lastFrameTs = performance.now()
  ensureAnimationLoop()
}

function cycleSpeed() {
  playSpeed.value = playSpeed.value === 1 ? 2 : 1
}

function seekToMonth(month: number) {
  viewMode.value = 'trajectory'
  selectedMonth.value = month
  const mc = monthChapters.value.find(m => m.month === month)
  if (!mc || mc.curatedCount === 0) {
    isPlaying.value = false
    inspectEmptyMonth.value = month
    requestDraw()
    return
  }
  inspectEmptyMonth.value = null
  if (mc.firstStopIndex !== null && mc.firstStopIndex !== undefined) {
    playCursor.value = mc.firstStopIndex
  } else {
    const hitIdx = stops.value.findIndex(s => s.month >= month)
    if (hitIdx >= 0) playCursor.value = hitIdx
  }
  subPhotoIdx.value = 0
  requestDraw()
}

function handleEnter(idx: number) {
  emit('enter', idx)
  if (stops.value.length > 1 && viewMode.value === 'trajectory' && inspectEmptyMonth.value === null) {
    if (playCursor.value >= stops.value.length - 1 - 0.05) {
      playCursor.value = 0
    }
    isPlaying.value = true
    lastFrameTs = performance.now()
    ensureAnimationLoop()
  } else {
    requestDraw()
  }
}

/* ==================== 60FPS HIGH-DPI CARTOGRAPHIC CANVAS ENGINE ==================== */

function computeFullBounds(): { lng: number; lat: number; span: number } {
  const pts = stops.value
  if (!pts.length) return { lng: 108.5, lat: 33.5, span: 28.0 }
  let minLng = Infinity
  let maxLng = -Infinity
  let minLat = Infinity
  let maxLat = -Infinity
  for (const s of pts) {
    if (s.lng < minLng) minLng = s.lng
    if (s.lng > maxLng) maxLng = s.lng
    if (s.lat < minLat) minLat = s.lat
    if (s.lat > maxLat) maxLat = s.lat
  }
  const lngSpan = Math.max(7.5, (maxLng - minLng) * 1.55)
  const latSpan = Math.max(6.5, (maxLat - minLat) * 1.65)
  return {
    lng: (minLng + maxLng) / 2,
    lat: (minLat + maxLat) / 2 + 0.35,
    span: Math.min(42, Math.max(lngSpan, latSpan * 1.35)),
  }
}

function quadBezierPoint(
  x0: number,
  y0: number,
  cx: number,
  cy: number,
  x1: number,
  y1: number,
  t: number,
): [number, number] {
  const mt = 1 - t
  return [
    mt * mt * x0 + 2 * mt * t * cx + t * t * x1,
    mt * mt * y0 + 2 * mt * t * cy + t * t * y1,
  ]
}

function controlPointForLeg(
  x0: number,
  y0: number,
  x1: number,
  y1: number,
  legIdx: number,
): [number, number] {
  const mx = (x0 + x1) / 2
  const my = (y0 + y1) / 2
  const dx = x1 - x0
  const dy = y1 - y0
  const len = Math.hypot(dx, dy)
  if (len < 4) return [mx, my]
  const sign = legIdx % 2 === 0 ? -1 : 1
  const bend = Math.min(48, len * 0.18) * sign
  return [mx - (dy / len) * bend, my + (dx / len) * bend]
}

function drawCartography(nowTs: number) {
  const canvas = canvasEl.value
  const wrap = mapWrapEl.value
  if (!canvas || !wrap) return
  const rect = wrap.getBoundingClientRect()
  if (rect.width < 20 || rect.height < 20) return

  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  const targetW = Math.round(rect.width * dpr)
  const targetH = Math.round(rect.height * dpr)
  if (canvas.width !== targetW || canvas.height !== targetH) {
    canvas.width = targetW
    canvas.height = targetH
  }

  const ctx = canvas.getContext('2d')
  if (!ctx) return
  ctx.save()
  ctx.scale(dpr, dpr)
  const W = rect.width
  const H = rect.height

  // 1. Update target camera smoothly
  const fullB = computeFullBounds()
  let targetLng = fullB.lng
  let targetLat = fullB.lat
  let targetSpan = fullB.span

  if (viewMode.value === 'trajectory' && cameraFollow.value && stops.value.length > 0) {
    const i0 = Math.floor(playCursor.value)
    const i1 = Math.min(stops.value.length - 1, i0 + 1)
    const frac = playCursor.value - i0
    const s0 = stops.value[i0]
    const s1 = stops.value[i1] || s0
    targetLng = s0.lng + (s1.lng - s0.lng) * frac
    targetLat = s0.lat + (s1.lat - s0.lat) * frac + 0.3
    const legDeg = Math.hypot(s1.lng - s0.lng, s1.lat - s0.lat)
    targetSpan = Math.max(10.5, Math.min(fullB.span, legDeg * 2.1 + 7.5))
  }

  targetLng += userPanOffsetLng
  targetLat += userPanOffsetLat
  targetSpan = Math.max(4.5, Math.min(54, targetSpan * userZoomMul))

  const smooth = isPlaying.value ? 0.085 : 0.18
  camLng += (targetLng - camLng) * smooth
  camLat += (targetLat - camLat) * smooth
  camSpan += (targetSpan - camSpan) * smooth

  const cosLat = Math.cos((camLat * Math.PI) / 180) || 0.85
  const pxPerDegLng = (W / camSpan) * cosLat
  const pxPerDegLat = W / camSpan

  const project = (lng: number, lat: number): [number, number] => [
    W * 0.54 + (lng - camLng) * pxPerDegLng,
    H * 0.59 - (lat - camLat) * pxPerDegLat,
  ]

  // 2. Deep Darkroom Starlight Background + Subtle Reticle Graticule
  const bgGrad = ctx.createRadialGradient(W * 0.5, H * 0.5, 20, W * 0.5, H * 0.5, Math.max(W, H) * 0.75)
  bgGrad.addColorStop(0, '#141923')
  bgGrad.addColorStop(1, '#0B0E14')
  ctx.fillStyle = bgGrad
  ctx.fillRect(0, 0, W, H)

  ctx.strokeStyle = 'rgba(232, 165, 88, 0.06)'
  ctx.lineWidth = 1
  for (let gLng = 75; gLng <= 135; gLng += 10) {
    const [gx] = project(gLng, camLat)
    if (gx >= 0 && gx <= W) {
      ctx.beginPath()
      ctx.moveTo(gx, 0)
      ctx.lineTo(gx, H)
      ctx.stroke()
    }
  }
  for (let gLat = 15; gLat <= 55; gLat += 10) {
    const [, gy] = project(camLng, gLat)
    if (gy >= 0 && gy <= H) {
      ctx.beginPath()
      ctx.moveTo(0, gy)
      ctx.lineTo(W, gy)
      ctx.stroke()
    }
  }

  // Determine which provinces & cities are currently illuminated
  const reachedStopCap = viewMode.value === 'trajectory'
    ? Math.min(stops.value.length - 1, Math.ceil(playCursor.value))
    : stops.value.length - 1

  const activeProvinces = new Set<string>()
  if (viewMode.value === 'trajectory') {
    for (let i = 0; i <= reachedStopCap; i++) {
      const p = stops.value[i]?.province
      if (p) activeProvinces.add(normalizeProvinceCanonical(p))
    }
  } else {
    for (const vp of vectorDisplayPhotos.value) {
      if (vp.province) activeProvinces.add(normalizeProvinceCanonical(vp.province))
    }
  }

  // 3. Render China Provinces
  for (const prov of CHINA_PROVINCE_SHAPES) {
    const isLit = activeProvinces.has(prov.name)
    ctx.beginPath()
    for (const ring of prov.rings) {
      for (let i = 0; i < ring.length; i++) {
        const [px, py] = project(ring[i][0], ring[i][1])
        if (i === 0) ctx.moveTo(px, py)
        else ctx.lineTo(px, py)
      }
      ctx.closePath()
    }
    ctx.fillStyle = isLit ? 'rgba(232, 165, 88, 0.16)' : 'rgba(28, 35, 49, 0.72)'
    ctx.fill()
    ctx.strokeStyle = isLit ? 'rgba(232, 165, 88, 0.52)' : 'rgba(65, 78, 104, 0.45)'
    ctx.lineWidth = isLit ? 1.15 : 0.7
    ctx.stroke()
  }

  // 4. Render Trajectory Arcs & Glowing Comet OR Vector Match Pins
  if (viewMode.value === 'trajectory' && stops.value.length > 0) {
    const fullLegs = Math.floor(playCursor.value)
    const frac = playCursor.value - fullLegs

    // Completed legs
    for (let i = 0; i < fullLegs && i < stops.value.length - 1; i++) {
      const a = stops.value[i]
      const b = stops.value[i + 1]
      if (a.city === b.city && Math.hypot(a.lng - b.lng, a.lat - b.lat) < 0.05) continue
      const [x0, y0] = project(a.lng, a.lat)
      const [x1, y1] = project(b.lng, b.lat)
      const [cx, cy] = controlPointForLeg(x0, y0, x1, y1, i)
      ctx.beginPath()
      ctx.moveTo(x0, y0)
      ctx.quadraticCurveTo(cx, cy, x1, y1)
      ctx.strokeStyle = 'rgba(232, 165, 88, 0.52)'
      ctx.lineWidth = 1.9
      ctx.stroke()
    }

    // Active partial leg + glowing comet head
    let cometXY: [number, number] = project(stops.value[0].lng, stops.value[0].lat)
    if (fullLegs < stops.value.length - 1) {
      const a = stops.value[fullLegs]
      const b = stops.value[fullLegs + 1]
      const [x0, y0] = project(a.lng, a.lat)
      const [x1, y1] = project(b.lng, b.lat)
      const [cx, cy] = controlPointForLeg(x0, y0, x1, y1, fullLegs)

      if (frac > 0.005) {
        ctx.beginPath()
        ctx.moveTo(x0, y0)
        const steps = 22
        for (let s = 1; s <= steps; s++) {
          const t = (s / steps) * frac
          const [bx, by] = quadBezierPoint(x0, y0, cx, cy, x1, y1, t)
          ctx.lineTo(bx, by)
        }
        ctx.strokeStyle = '#F6B95E'
        ctx.lineWidth = 2.8
        ctx.shadowColor = '#E8A558'
        ctx.shadowBlur = 10
        ctx.stroke()
        ctx.shadowBlur = 0
      }
      cometXY = quadBezierPoint(x0, y0, cx, cy, x1, y1, frac)
    } else {
      const last = stops.value[stops.value.length - 1]
      cometXY = project(last.lng, last.lat)
    }

    // Visited City Nodes (deduplicated per city so labels stay crisp)
    const cityProjected = new Map<string, { x: number; y: number; idx: number; city: string }>()
    for (let i = 0; i <= Math.min(stops.value.length - 1, fullLegs + (frac > 0.85 ? 1 : 0)); i++) {
      const st = stops.value[i]
      const [sx, sy] = project(st.lng, st.lat)
      cityProjected.set(st.city, { x: sx, y: sy, idx: i, city: st.city })
    }

    const hudExclusionBoxes: Array<[number, number, number, number]> = [
      [0, 0, Math.min(W * 0.78, 415), 96],
      [W - 110, 0, W, 48],
    ]
    const placedBoxes: Array<[number, number, number, number]> = [...hudExclusionBoxes]
    ctx.font = '600 11px "Noto Serif SC", serif'

    for (const node of cityProjected.values()) {
      ctx.beginPath()
      ctx.arc(node.x, node.y, 3.4, 0, Math.PI * 2)
      ctx.fillStyle = '#F5C469'
      ctx.fill()
      ctx.strokeStyle = '#141312'
      ctx.lineWidth = 1
      ctx.stroke()

      const lbl = formatCity(node.city, node.idx)
      const tw = ctx.measureText(lbl).width
      const candidates: Array<[number, number]> = [
        [node.x + 7, node.y + 4],
        [node.x + 7, node.y - 7],
        [node.x - tw - 7, node.y + 4],
        [node.x - tw / 2, node.y + 15],
      ]
      for (const [lx, ly] of candidates) {
        const box: [number, number, number, number] = [lx - 3, ly - 12, lx + tw + 4, ly + 4]
        const overlaps = placedBoxes.some(
          b => !(box[2] < b[0] || box[0] > b[2] || box[3] < b[1] || box[1] > b[3]),
        )
        if (!overlaps && lx > 6 && lx + tw < W - 6 && ly > 16 && ly < H - 8) {
          placedBoxes.push(box)
          ctx.fillStyle = 'rgba(245, 239, 228, 0.9)'
          ctx.fillText(lbl, lx, ly)
          break
        }
      }
    }

    // Incandescent Comet Head + Pulsing Sonar Ring
    const pulse = (Math.sin(nowTs * 0.005) + 1) * 0.5
    const halo = ctx.createRadialGradient(cometXY[0], cometXY[1], 1, cometXY[0], cometXY[1], 16 + pulse * 6)
    halo.addColorStop(0, 'rgba(255, 245, 210, 0.95)')
    halo.addColorStop(0.4, 'rgba(232, 165, 88, 0.55)')
    halo.addColorStop(1, 'rgba(200, 75, 58, 0)')
    ctx.beginPath()
    ctx.arc(cometXY[0], cometXY[1], 16 + pulse * 6, 0, Math.PI * 2)
    ctx.fillStyle = halo
    ctx.fill()

    ctx.beginPath()
    ctx.arc(cometXY[0], cometXY[1], 4.5, 0, Math.PI * 2)
    ctx.fillStyle = '#FFF9E6'
    ctx.fill()
    ctx.strokeStyle = '#C84B3A'
    ctx.lineWidth = 1.8
    ctx.stroke()
  } else if (viewMode.value !== 'trajectory') {
    // Vector Search / Lens Mode: Illuminate ONLY matching cities with golden sonar beacons
    const matchedCities = new Set(
      vectorDisplayPhotos.value.map(p => p.city).filter((c): c is string => Boolean(c)),
    )
    const drawn = new Set<string>()
    const pulse = (Math.sin(nowTs * 0.004) + 1) * 0.5
    ctx.font = 'bold 11px "Noto Serif SC", serif'

    const placedVecBoxes: Array<[number, number, number, number]> = [
      [0, 0, Math.min(W * 0.78, 415), 80],
      [W - 110, 0, W, 48],
    ]

    for (const st of stops.value) {
      if (drawn.has(st.city)) continue
      drawn.add(st.city)
      const isHit = matchedCities.has(st.city)
      const [sx, sy] = project(st.lng, st.lat)
      if (isHit) {
        ctx.beginPath()
        ctx.arc(sx, sy, 9 + pulse * 5, 0, Math.PI * 2)
        ctx.fillStyle = 'rgba(232, 165, 88, 0.25)'
        ctx.fill()
      }
      ctx.beginPath()
      ctx.arc(sx, sy, isHit ? 4.5 : 2.5, 0, Math.PI * 2)
      ctx.fillStyle = isHit ? '#FCD34D' : 'rgba(160, 174, 192, 0.35)'
      ctx.fill()
      if (isHit) {
        const lbl = formatCity(st.city, st.index)
        const tw = ctx.measureText(lbl).width
        const candidates: Array<[number, number]> = [
          [sx + 8, sy + 4],
          [sx - tw - 8, sy + 4],
          [sx - tw / 2, sy + 16],
          [sx + 8, sy - 8],
        ]
        for (const [lx, ly] of candidates) {
          const box: [number, number, number, number] = [lx - 3, ly - 12, lx + tw + 4, ly + 4]
          const overlaps = placedVecBoxes.some(
            b => !(box[2] < b[0] || box[0] > b[2] || box[3] < b[1] || box[1] > b[3]),
          )
          if (!overlaps && lx > 6 && lx + tw < W - 6 && ly > 16 && ly < H - 8) {
            placedVecBoxes.push(box)
            ctx.fillStyle = '#FFF5DC'
            ctx.fillText(lbl, lx, ly)
            break
          }
        }
      }
    }
  }

  ctx.restore()
}

function tickFrame(ts: number) {
  if (!lastFrameTs) lastFrameTs = ts
  const dtSec = Math.min(0.08, (ts - lastFrameTs) / 1000)
  lastFrameTs = ts

  if (isPlaying.value && viewMode.value === 'trajectory' && stops.value.length > 1) {
    const stopsPerSec = playSpeed.value === 1 ? 0.62 : 1.25
    playCursor.value += dtSec * stopsPerSec
    if (playCursor.value >= stops.value.length - 1) {
      playCursor.value = stops.value.length - 1
      isPlaying.value = false
    }
  }

  drawCartography(ts)

  if (isPlaying.value) {
    rafId = requestAnimationFrame(tickFrame)
  } else {
    rafId = null
  }
}

function ensureAnimationLoop() {
  if (rafId === null) {
    rafId = requestAnimationFrame(tickFrame)
  }
}

function requestDraw() {
  if (rafId === null) {
    rafId = requestAnimationFrame((ts) => {
      rafId = null
      drawCartography(ts)
    })
  }
}

function onPointerDown(e: PointerEvent) {
  isDragging = true
  lastPtrX = e.clientX
  lastPtrY = e.clientY
  ;(e.currentTarget as HTMLElement)?.setPointerCapture?.(e.pointerId)
}

function onPointerMove(e: PointerEvent) {
  if (!isDragging || !mapWrapEl.value) return
  const dx = e.clientX - lastPtrX
  const dy = e.clientY - lastPtrY
  lastPtrX = e.clientX
  lastPtrY = e.clientY
  const W = mapWrapEl.value.clientWidth || 600
  const degPerPx = camSpan / W
  userPanOffsetLng -= dx * degPerPx
  userPanOffsetLat += dy * degPerPx
  requestDraw()
}

function onPointerUp() {
  isDragging = false
}

function onWheel(e: WheelEvent) {
  const factor = e.deltaY > 0 ? 1.12 : 0.89
  userZoomMul = Math.max(0.35, Math.min(2.4, userZoomMul * factor))
  requestDraw()
}

watch(
  () => [props.report.year, props.privacyMask, stops.value.length],
  () => {
    playCursor.value = 0
    selectedMonth.value = stops.value[0]?.month || 1
    inspectEmptyMonth.value = null
    const fb = computeFullBounds()
    camLng = fb.lng
    camLat = fb.lat
    camSpan = fb.span
    nextTick(requestDraw)
  },
  { immediate: true },
)

onMounted(() => {
  if (typeof ResizeObserver !== 'undefined' && mapWrapEl.value) {
    resizeObs = new ResizeObserver(() => requestDraw())
    resizeObs.observe(mapWrapEl.value)
  }
  nextTick(requestDraw)
})

onUnmounted(() => {
  if (rafId !== null) cancelAnimationFrame(rafId)
  resizeObs?.disconnect()
})
</script>
