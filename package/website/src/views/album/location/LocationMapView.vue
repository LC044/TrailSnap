<template>
  <div
    class="location-map-cockpit flex flex-col md:flex-row w-full h-full relative overflow-hidden"
    :style="isMobile ? { '--mobile-sheet-height': `${sheetHeight}px` } : {}"
  >
    <!-- Full-Bleed Cartographic Stage -->
    <div class="map-stage flex-1 min-h-0 relative overflow-hidden md:h-full">
      <!-- Subtle Archival Graticule & Compass Rings -->
      <div class="map-grid" aria-hidden="true" />
      <div class="map-compass-rings" aria-hidden="true"><span /><span /><span /></div>
      <div class="map-top-veil" aria-hidden="true" />

      <MapContainer
        ref="mapContainerRef"
        :level="level"
        :view-mode="viewMode"
        :start-date="startDate"
        :end-date="endDate"
        :parent-region="parentRegion"
        :selected-region="selectedRegion"
        :hovered-region="hoveredRegion"
        :show-route-points="showRoutePoints"
        :show-photo-pins="showPhotoPins"
        :region-covers="mergedRegionCovers"
        @change-level="(l, state) => emit('change-level', l, state)"
        @select-region="handleSelectRegion"
        @update-top-regions="(regions) => topRegions = regions"
        @update-world-covers="(covers) => worldCovers = covers"
      />

      <!-- Top-Left Unified Atlas Plaque & Breadcrumb (Desktop) -->
      <div class="atlas-hud-plaque hidden md:flex items-center gap-3">
        <template v-if="parentRegion">
          <button
            type="button"
            class="plaque-back-btn flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold transition-colors"
            @click="emit('change-level', level === 'district' ? 'city' : 'province', { zoom: 1.18, center: [] })"
          >
            <ArrowLeft class="h-3.5 w-3.5" />
            <span>全国</span>
          </button>
          <span class="h-4 w-px bg-gray-300/60 dark:bg-gray-600/60" aria-hidden="true" />
          <div class="min-w-0 pr-1">
            <div class="flex items-center gap-2">
              <h2 class="plaque-title truncate">{{ parentRegion }}</h2>
              <span class="plaque-badge">{{ level === 'city' ? '城市地图' : '区县地图' }}</span>
            </div>
            <p class="plaque-sub truncate">{{ mapSubtitle }}</p>
          </div>
        </template>

        <template v-else>
          <div class="min-w-0">
            <div class="plaque-eyebrow">
              <span class="plaque-dot" :class="{ 'is-playing': isPlaying }" aria-hidden="true" />
              <span>足迹舆图</span>
              <span class="plaque-sep" aria-hidden="true">·</span>
              <span>{{ isPlaying && selectedYear ? `正在巡游 ${selectedYear} 年` : (rangeLabel || '全部时间') }}</span>
            </div>
            <h2 class="plaque-title mt-0.5">{{ mapTitle }}</h2>
            <p class="plaque-sub mt-0.5 truncate">{{ mapSubtitle }}</p>
          </div>
        </template>
      </div>

      <!-- Unified Bottom HUD Row (Guarantees Zero Overlap Between Layer Dock & Time Capsule at Any Width!) -->
      <div class="map-bottom-hud">
        <!-- Bottom-Left Map Administrative Level & Visual Overlay Controls -->
        <div class="atlas-layer-dock shrink-0">
          <!-- Desktop Level Switcher (省份 / 城市 / 区县 / 景区) -->
          <div
            data-testid="location-level-desktop"
            class="layer-seg-group hidden lg:flex items-center"
            role="group"
            aria-label="地图行政层级"
          >
            <button
              v-for="opt in mapLevelOptions"
              :key="opt.value"
              type="button"
              :class="['layer-seg-btn', { 'is-active': level === opt.value }]"
              @click="emit('change-level', opt.value, { zoom: 1.18, center: [] })"
            >
              {{ opt.label }}
            </button>
          </div>

          <span class="layer-dock-divider hidden lg:block" aria-hidden="true" />

          <!-- Photo Pins & Flight Routes Toggles -->
          <div class="flex items-center gap-1">
            <button
              type="button"
              class="layer-toggle-pill"
              :class="{ 'is-active': showPhotoPins }"
              :aria-pressed="showPhotoPins"
              title="在地图上显示热门地点代表照片相框"
              @click="showPhotoPins = !showPhotoPins"
            >
              <ImageIcon class="h-3.5 w-3.5" />
              <span>相框</span>
            </button>

            <button
              type="button"
              class="layer-toggle-pill"
              :class="{ 'is-active': showRoutePoints }"
              :aria-pressed="showRoutePoints"
              title="显示或隐藏城市间旅行航迹线"
              @click="showRoutePoints = !showRoutePoints"
            >
              <Route class="h-3.5 w-3.5" />
              <span>航线</span>
            </button>
          </div>
        </div>

        <!-- Compact Spark-Bar Time Capsule (Desktop) -->
        <div
          v-if="timelineYears.length > 0"
          ref="timeCapsuleRef"
          class="journey-time-capsule hidden md:flex items-center gap-2 min-w-0"
          aria-label="足迹年份时光舱"
        >
          <button
            type="button"
            class="capsule-play-btn focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:outline-none"
            :class="{ 'is-playing': isPlaying }"
            :title="isPlaying ? '暂停年度足迹巡游' : '按年份播放足迹点亮过程'"
            @click="togglePlayback"
          >
            <Pause v-if="isPlaying" class="h-3.5 w-3.5" />
            <Play v-else class="h-3.5 w-3.5 fill-current ml-0.5" />
          </button>

          <button
            type="button"
            class="capsule-all-btn"
            :class="{ 'is-active': !selectedYear && !isCustomRange }"
            @click="stopPlayback(); emit('select-year', null)"
          >
            全部
          </button>

          <div ref="yearStripRef" class="capsule-year-strip flex-1 min-w-0 flex items-end gap-0.5 overflow-x-auto no-scrollbar py-0.5">
            <button
              v-for="item in timelineYears"
              :key="item.year"
              type="button"
              class="capsule-year-item shrink-0 focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:outline-none"
              :class="{ 'is-active': selectedYear === item.year }"
              :title="`${item.year} 年 · ${item.count.toLocaleString()} 张影像`"
              @click="stopPlayback(); emit('select-year', selectedYear === item.year ? null : item.year)"
            >
              <span class="capsule-spark-track" aria-hidden="true">
                <i class="capsule-spark-bar" :style="{ height: `${Math.round(4 + item.ratio * 18)}px` }" />
              </span>
              <span class="capsule-year-label">{{ item.year }}</span>
            </button>
          </div>

          <div class="relative shrink-0">
            <button
              type="button"
              class="capsule-date-btn"
              :class="{ 'is-active': isCustomRange || showDatePopover }"
              title="自定义日期范围"
              @click="showDatePopover = !showDatePopover"
            >
              <CalendarDays class="h-3.5 w-3.5" />
            </button>

            <div
              v-if="showDatePopover"
              class="ts-surface absolute bottom-full right-0 mb-3 z-50 w-[304px] p-3 rounded-2xl shadow-xl"
            >
              <div class="mb-2 flex items-center justify-between text-xs font-semibold text-gray-700 dark:text-gray-200">
                <span>自定义日期筛选</span>
                <button
                  v-if="isCustomRange"
                  type="button"
                  class="text-primary-500 hover:underline font-medium"
                  @click="localDateRange = null; emit('apply-date-range', null); showDatePopover = false"
                >
                  重置
                </button>
              </div>
              <UnifiedDatePicker
                v-model="localDateRange"
                type="daterange"
                range-separator="至"
                start-placeholder="开始日期"
                end-placeholder="结束日期"
                value-format="YYYY-MM-DD"
                class="!w-full"
                @change="onCustomDatePicked"
              />
            </div>
          </div>
        </div>
      </div>

      <!-- Desktop Floating Re-open Drawer Pill (When Right Drawer is Collapsed) -->
      <button
        v-if="drawerCollapsed"
        type="button"
        class="drawer-reopen-pill hidden md:flex items-center gap-1.5"
        title="展开足迹详情侧栏"
        @click="toggleDesktopDrawer(false)"
      >
        <ChevronLeft class="h-4 w-4 text-primary-500" />
        <span>{{ selectedRegion || '足迹概览' }}</span>
      </button>
    </div>

    <!-- Right Collapsible Floating Glass Drawer (Desktop) / 3-Stage Bottom Sheet (Mobile) -->
    <aside
      class="location-insight-panel fixed md:relative inset-x-0 bottom-[calc(var(--ts-tabbar-h)+var(--ts-safe-area-bottom))] md:inset-auto z-30 md:z-20 flex flex-col"
      :class="[
        `sheet-${sheetState}`,
        { '!transition-none': isDragging },
        { 'is-desktop-collapsed': drawerCollapsed },
      ]"
      :style="isMobile ? { height: `${sheetHeight}px` } : {}"
    >
      <!-- Desktop Collapse Ear Button -->
      <button
        type="button"
        class="drawer-collapse-ear hidden md:grid place-items-center"
        title="收起侧栏看全屏大图"
        aria-label="收起侧栏"
        @click="toggleDesktopDrawer(true)"
      >
        <ChevronRight class="h-4 w-4" />
      </button>

      <!-- Mobile Drag Handle -->
      <div
        class="md:hidden shrink-0 h-6 flex items-center justify-center cursor-grab active:cursor-grabbing touch-none select-none"
        @pointerdown="onHandlePointerDown"
        @click="onHandleClick"
        @keydown.enter="onHandleClick"
        @keydown.space.prevent="onHandleClick"
        role="button"
        tabindex="0"
        aria-label="拖动调整足迹面板高度"
      >
        <div class="w-9 h-1 rounded-full bg-gray-300 dark:bg-gray-600" />
      </div>

      <!-- Mobile Compact Collapsed Summary Bar -->
      <div class="sheet-mobile-bar flex items-center justify-between px-4 pb-2.5 md:hidden">
        <button type="button" class="min-w-0 text-left flex items-center gap-2" @click="onHandleClick">
          <span class="h-2 w-2 rounded-full bg-primary-500 shrink-0" />
          <span class="text-sm font-bold truncate">
            {{ selectedRegion || '足迹概览' }}
          </span>
          <span class="text-xs opacity-70 truncate tabular-nums">
            {{ selectedRegion ? `${selectedRegionCount.toLocaleString()} 张` : `${globalStats?.province_count || 0}省 · ${globalStats?.city_count || 0}城` }}
          </span>
        </button>

        <button
          v-if="timelineYears.length > 0"
          type="button"
          class="mobile-play-chip shrink-0 flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold"
          :class="{ 'is-playing': isPlaying }"
          @click.stop="togglePlayback"
        >
          <Pause v-if="isPlaying" class="h-3 w-3" />
          <Play v-else class="h-3 w-3 fill-current" />
          <span>{{ isPlaying && selectedYear ? `${selectedYear}年` : '巡游' }}</span>
        </button>
      </div>

      <!-- Mobile Quick Year Strip (Visible in Half / Full Sheet when browsing overview) -->
      <div
        v-if="timelineYears.length > 0 && sheetState !== 'collapsed'"
        class="md:hidden px-4 pb-2.5 flex items-center gap-1.5 overflow-x-auto no-scrollbar border-b border-gray-200/50 dark:border-gray-700/50"
      >
        <button
          type="button"
          class="mobile-year-pill shrink-0"
          :class="{ 'is-active': !selectedYear && !isCustomRange }"
          @click="stopPlayback(); emit('select-year', null)"
        >
          全部
        </button>
        <button
          v-for="item in timelineYears"
          :key="`m-yr-${item.year}`"
          type="button"
          class="mobile-year-pill shrink-0 tabular-nums"
          :class="{ 'is-active': selectedYear === item.year }"
          @click="stopPlayback(); emit('select-year', selectedYear === item.year ? null : item.year)"
        >
          {{ item.year }}
        </button>
      </div>

      <el-scrollbar class="sheet-scroll flex-1 min-h-0">
        <div class="p-4 md:p-4 space-y-5">
          <RegionDetailsPanel
            v-if="selectedRegion"
            :level="level"
            :selected-region="selectedRegion"
            :selected-region-count="selectedRegionCount"
            :region-cover-url="mergedRegionCovers[selectedRegion] || ''"
            :region-photos="regionPhotos"
            :region-time-span="regionTimeSpan"
            :region-first-visit="regionFirstVisit"
            :region-tags="regionTags"
            :region-sub-level="regionSubLevel"
            :region-explored-count="regionExploredCount"
            :region-total-count="regionTotalCount"
            :region-top-sub-regions="regionTopSubRegions"
            :region-recent-visits="regionRecentVisits"
            @clear-selection="clearSelection"
            @click-location="(name, overrideLevel) => emit('click-location', name, overrideLevel)"
            @change-level="(l, state) => emit('change-level', l, state)"
          />

          <GlobalOverviewPanel
            v-else
            :global-stats="globalStats"
            :current-level="level"
            :top-regions="topRegions"
            :region-covers="mergedRegionCovers"
            :recent-trips="recentTrips"
            :raw-timeline-data="rawTimelineData"
            @select-region="handleSelectRegion"
            @hover-region="(name) => hoveredRegion = name"
            @change-level="(lvl) => emit('change-level', lvl, { zoom: 1.18, center: [] })"
            @click-location="(name, overrideLevel) => emit('click-location', name, overrideLevel)"
          />
        </div>
      </el-scrollbar>
    </aside>
  </div>
</template>

<script setup lang="ts">
import UnifiedDatePicker from '@/components/ui/UnifiedDatePicker.vue'
import { useAnchoredSheet } from '@/composables/useAnchoredSheet'
import { computed, ref, onMounted, onUnmounted, watch } from 'vue'
import { onClickOutside } from '@vueuse/core'
import { locationService } from '@/api/location'
import { footprintApi } from '@/api/footprint'
import { resolveStopGeography } from '@/utils/lifeOdysseyEngine'
import { albumService } from '@/api/album'
import type { Location, LocationStatistics, TimelineNode } from '@/types/location'
import type { AlbumImage } from '@/types/album'
import { mapPhotoToImage } from '@/stores/photoStore'
import request from '@/utils/request'

import MapContainer from './components/MapContainer.vue'
import GlobalOverviewPanel from './components/GlobalOverviewPanel.vue'
import RegionDetailsPanel from './components/RegionDetailsPanel.vue'
import {
  ArrowLeft,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Image as ImageIcon,
  Pause,
  Play,
  Route,
} from 'lucide-vue-next'

const ADMIN_SUFFIX_REGEX = /(省|市|自治区|特别行政区|回族自治区|壮族自治区|维吾尔自治区|自治州|地区|盟|县|区)$/

const buildNameMap = (geoJson: any): Record<string, string> => {
  const nameMap: Record<string, string> = {}
  if (geoJson?.features) {
    geoJson.features.forEach((f: any) => {
      const fullName = f.properties?.name
      if (fullName) {
        nameMap[fullName] = fullName
        const shortName = fullName.replace(ADMIN_SUFFIX_REGEX, '')
        if (shortName && shortName !== fullName) {
          nameMap[shortName] = fullName
        }
      }
    })
  }
  return nameMap
}

const props = withDefaults(defineProps<{
  level: string
  viewMode: string
  startDate?: string
  endDate?: string
  parentRegion?: string
  selectedYear?: number | null
  isCustomRange?: boolean
  rangeLabel?: string
  availableYears?: number[]
  statistics?: LocationStatistics | null
  locations?: Location[]
  drawerCollapsed?: boolean
}>(), {
  isCustomRange: false,
  rangeLabel: '全部时间',
  locations: () => [],
  drawerCollapsed: false,
})

const emit = defineEmits<{
  (e: 'update:drawerCollapsed', collapsed: boolean): void
  (e: 'click-location', name: string, level?: string): void
  (e: 'change-level', level: string, viewState: { zoom: number; center: number[]; parentRegion?: string }): void
  (e: 'select-year', year: number | null): void
  (e: 'apply-date-range', val: [string, string] | null): void
  (e: 'switch-view', mode: 'map' | 'statistics' | 'trajectory'): void
}>()

const mapLevelOptions = [
  { label: '全球', value: 'country' },
  { label: '省份', value: 'province' },
  { label: '城市', value: 'city' },
  { label: '区县', value: 'district' },
  { label: '景区', value: 'scene' },
]

const mapContainerRef = ref<InstanceType<typeof MapContainer> | null>(null)
const timeCapsuleRef = ref<HTMLElement | null>(null)
const yearStripRef = ref<HTMLElement | null>(null)
const showRoutePoints = ref(true)
const showPhotoPins = ref(true)
const hoveredRegion = ref<string | null>(null)
const showDatePopover = ref(false)
const localDateRange = ref<[string, string] | null>(
  props.startDate && props.endDate ? [props.startDate, props.endDate] : null,
)

onClickOutside(timeCapsuleRef, (event) => {
  const target = event.target as HTMLElement | null
  if (target?.closest('.el-picker__popper')) return
  showDatePopover.value = false
})

const onCustomDatePicked = (val: [string, string] | null) => {
  stopPlayback()
  emit('apply-date-range', val)
  showDatePopover.value = false
}

const toggleDesktopDrawer = (collapsed: boolean) => {
  emit('update:drawerCollapsed', collapsed)
  window.setTimeout(() => {
    mapContainerRef.value?.resizeMap()
  }, 320)
}

const worldCovers = ref<Record<string, string>>({})

// Build cover lookup table from already-fetched locations (zero extra API calls) + world country covers
const regionCovers = computed<Record<string, string>>(() => {
  const map: Record<string, string> = {}
  for (const loc of props.locations || []) {
    if (!loc?.name || !loc.cover) continue
    const mapped = mapPhotoToImage(loc.cover)
    const url = mapped.thumbnail || mapped.url
    if (!url) continue
    map[loc.name] = url
    const short = loc.name.replace(ADMIN_SUFFIX_REGEX, '')
    if (short && !map[short]) {
      map[short] = url
    }
  }
  return map
})

const mergedRegionCovers = computed<Record<string, string>>(() => ({
  ...worldCovers.value,
  ...regionCovers.value,
}))

const selectedRegion = ref<string | null>(null)
const selectedRegionCount = ref(0)
const regionPhotos = ref<AlbumImage[]>([])
const regionTimeSpan = ref<string>('')
const regionFirstVisit = ref<string>('')
const regionTags = ref<{ name: string; count: number }[]>([])
const globalStats = computed(() => props.statistics ?? null)

const mapTitle = computed(() => {
  if (selectedRegion.value) return selectedRegion.value
  if (props.level === 'country') {
    return props.selectedYear ? `${props.selectedYear} 年全球足迹` : '全球足迹地图'
  }
  if (props.selectedYear) return `${props.selectedYear} 年足迹`
  return '足迹地图'
})

const mapSubtitle = computed(() => {
  if (selectedRegion.value) return `${selectedRegionCount.value.toLocaleString()} 张影像`
  const stats = props.statistics
  if (!stats) return '正在整理足迹版图…'
  if (props.level === 'country') {
    const worldCount = Math.max(stats.country_count || 0, topRegions.value.length)
    return `已点亮 ${worldCount} 个国家/地区 · ${stats.province_count || 0} 省 · ${stats.city_count || 0} 城`
  }
  return `已点亮 ${stats.province_count || 0} 省 · ${stats.city_count || 0} 城 · ${stats.district_count || 0} 区县`
})

const topRegions = ref<{ name: string; count: number }[]>([])
const recentTrips = ref<TimelineNode[]>([])
const rawTimelineData = ref<any[]>([])
const isPlaying = ref(false)
let playbackTimer: ReturnType<typeof setInterval> | null = null

const timelineYears = computed(() => {
  const locationYears = new Set(props.availableYears || [])
  const totals = new Map<number, number>()
  rawTimelineData.value.forEach((item) => {
    const year = Number(item.year)
    if (!Number.isFinite(year) || !locationYears.has(year)) return
    totals.set(year, (totals.get(year) || 0) + Number(item.count || 0))
  })
  locationYears.forEach((year) => {
    if (!totals.has(year)) totals.set(year, 0)
  })
  const max = Math.max(...totals.values(), 1)
  return [...totals.entries()]
    .sort(([a], [b]) => a - b)
    .map(([year, count]) => ({
      year,
      count,
      ratio: Math.min(1, Math.max(0.08, Math.sqrt(count / max))),
    }))
})

const stopPlayback = () => {
  isPlaying.value = false
  if (playbackTimer) clearInterval(playbackTimer)
  playbackTimer = null
}

const togglePlayback = () => {
  if (isPlaying.value) {
    stopPlayback()
    return
  }
  if (!timelineYears.value.length) return
  isPlaying.value = true
  let index = Math.max(timelineYears.value.findIndex(item => item.year === props.selectedYear), -1)
  const advance = () => {
    index = (index + 1) % timelineYears.value.length
    emit('select-year', timelineYears.value[index].year)
  }
  advance()
  playbackTimer = setInterval(advance, 1800)
}

const regionPhotoCache = new Map<string, { photos: AlbumImage[]; count: number; timeSpan: string; firstVisit: string; tags: { name: string; count: number }[] }>()
const regionSubDataCache = new Map<string, { subLevel: string; exploredCount: number; totalCount: number; topSubRegions: { name: string; count: number }[]; recentVisits: TimelineNode[] }>()

const regionSubLevel = ref<string>('')
const regionExploredCount = ref(0)
const regionTotalCount = ref(0)
const regionTopSubRegions = ref<{ name: string; count: number }[]>([])
const regionRecentVisits = ref<TimelineNode[]>([])

const fetchGlobalData = async () => {
  try {
    const [trips, timelineData] = await Promise.all([
      locationService.getTimelineNodes(0, 4),
      albumService.getTimelineStats(),
    ])
    if (trips?.nodes) {
      recentTrips.value = trips.nodes
    }
    if (timelineData?.timeline) {
      const locationYears = new Set(props.availableYears || [])
      rawTimelineData.value = locationYears.size
        ? timelineData.timeline.filter((item: any) => locationYears.has(Number(item.year)))
        : timelineData.timeline
    }
  } catch (e) {
    console.error('Failed to fetch global stats', e)
  }
}

const fetchRegionSubData = async (name: string) => {
  if (props.level !== 'province' && props.level !== 'city') {
    regionSubLevel.value = ''
    return
  }

  const subLevel = props.level === 'province' ? 'city' : 'district'
  regionSubLevel.value = subLevel

  const cacheKey = `sub_${name}_${subLevel}_${props.startDate || ''}_${props.endDate || ''}`
  const cached = regionSubDataCache.get(cacheKey)
  if (cached) {
    regionExploredCount.value = cached.exploredCount
    regionTotalCount.value = cached.totalCount
    regionTopSubRegions.value = cached.topSubRegions
    regionRecentVisits.value = cached.recentVisits
    return
  }

  regionExploredCount.value = 0
  regionTotalCount.value = 0
  regionTopSubRegions.value = []
  regionRecentVisits.value = []

  try {
    const geoParams: Record<string, string> = { level: subLevel, v: '2', parent: name }
    const geoRes = await request.get('/api/medias/geojson', { params: geoParams })
    const subGeoJson = geoRes.data ?? geoRes

    let subDistribution = await locationService.getDistribution(
      subLevel as 'city' | 'province' | 'district' | 'scene',
      props.startDate,
      props.endDate,
    )

    const nameMap = buildNameMap(subGeoJson)
    const validNames = new Set(Object.keys(nameMap))
    subDistribution = subDistribution.filter(item =>
      validNames.has(item.name) || [...validNames].some(v => v.includes(item.name)),
    )

    regionTotalCount.value = subGeoJson.features?.length || 0
    regionExploredCount.value = subDistribution.filter(d => d.count > 0).length
    regionTopSubRegions.value = [...subDistribution].sort((a, b) => b.count - a.count).slice(0, 5)

    let recentVisits: TimelineNode[] = []
    try {
      const trips = await locationService.getTimelineNodes(0, 30, props.startDate, props.endDate, subLevel)
      if (trips?.nodes) {
        recentVisits = trips.nodes
          .filter((node: TimelineNode) => validNames.has(node.locationName) || [...validNames].some(v => v.includes(node.locationName)))
          .slice(0, 3)
      }
    } catch {
      /* non-critical */
    }
    regionRecentVisits.value = recentVisits

    regionSubDataCache.set(cacheKey, {
      subLevel,
      exploredCount: regionExploredCount.value,
      totalCount: regionTotalCount.value,
      topSubRegions: regionTopSubRegions.value,
      recentVisits,
    })
  } catch (e) {
    console.error('Failed to fetch sub-region data', e)
    regionSubLevel.value = ''
  }
}

const handleSelectRegion = async (name: string, count: number) => {
  if (!name) {
    clearSelection()
    return
  }
  selectedRegion.value = name
  selectedRegionCount.value = count
  if (props.drawerCollapsed && !isMobile.value) {
    toggleDesktopDrawer(false)
  }

  const cacheKey = `${name}_${props.level}_${props.startDate || ''}_${props.endDate || ''}`
  const cached = regionPhotoCache.get(cacheKey)
  if (cached) {
    regionPhotos.value = cached.photos
    regionTimeSpan.value = cached.timeSpan
    regionFirstVisit.value = cached.firstVisit
    regionTags.value = cached.tags
    fetchRegionSubData(name)
    return
  }

  regionTimeSpan.value = ''
  regionFirstVisit.value = ''
  regionTags.value = []
  try {
    let rawPhotos: any[] = []
    if (props.level === 'country') {
      const fp = await footprintApi.overview(props.selectedYear ?? null).catch(() => null)
      const matchingCities = (fp?.cities || [])
        .filter(c => {
          const g = resolveStopGeography(c.lat, c.lng, c.province || '', c.country || '')
          return (g.isDomestic ? '中国' : g.country) === name
        })
        .sort((a, b) => (b.photo_count || 0) - (a.photo_count || 0))
        .slice(0, 3)
      const batches = await Promise.all(
        matchingCities.map(c => footprintApi.photos(c.id, props.selectedYear ?? null, 0).catch(() => [])),
      )
      rawPhotos = batches.flat().slice(0, 20)
    } else {
      const photosResponse = await locationService.getLocationPhotos(
        name,
        props.level as 'country' | 'city' | 'province' | 'district' | 'scene',
        0,
        20,
        props.startDate,
        props.endDate,
      )
      rawPhotos = Array.isArray(photosResponse) ? photosResponse : (photosResponse as any).items || []
    }

    if (rawPhotos.length > 0) {
      const times = rawPhotos.map((p: any) => new Date(p.photo_time).getTime()).filter((t: number) => !isNaN(t))
      if (times.length > 0) {
        const minDate = new Date(Math.min(...times))
        const maxDate = new Date(Math.max(...times))
        regionFirstVisit.value = `${minDate.getFullYear()}年${minDate.getMonth() + 1}月${minDate.getDate()}日`
        if (minDate.getFullYear() === maxDate.getFullYear() && minDate.getMonth() === maxDate.getMonth()) {
          regionTimeSpan.value = `${minDate.getFullYear()}年${minDate.getMonth() + 1}月`
        } else {
          regionTimeSpan.value = `${minDate.getFullYear()}.${minDate.getMonth() + 1} — ${maxDate.getFullYear()}.${maxDate.getMonth() + 1}`
        }
      }
    }

    const tagCount: Record<string, number> = {}
    rawPhotos.forEach((p: any) => {
      p.metadata_info?.tags?.forEach((t: any) => {
        tagCount[t.tag_name] = (tagCount[t.tag_name] || 0) + 1
      })
    })
    regionTags.value = Object.entries(tagCount)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 4)
      .map(t => ({ name: t[0], count: t[1] }))

    const photos = rawPhotos.slice(0, 6).map(mapPhotoToImage)
    regionPhotos.value = photos

    regionPhotoCache.set(cacheKey, {
      photos,
      count,
      timeSpan: regionTimeSpan.value,
      firstVisit: regionFirstVisit.value,
      tags: regionTags.value,
    })
  } catch (e) {
    console.error('Failed to fetch region photos', e)
  }

  fetchRegionSubData(name)
}

const clearSelection = () => {
  mapContainerRef.value?.clearSelection()
  selectedRegion.value = null
  regionPhotos.value = []
  regionSubLevel.value = ''
  regionExploredCount.value = 0
  regionTotalCount.value = 0
  regionTopSubRegions.value = []
  regionRecentVisits.value = []
}

/* ----------------------- Mobile 3-Stage Bottom Sheet ----------------------- */
const COLLAPSED_H = 66
const HALF_H = 264
const expandedH = () => Math.min(Math.round(window.innerHeight * 0.76), window.innerHeight - 180)
const isMobile = ref(window.innerWidth < 768)
const sheetMotion = useAnchoredSheet(COLLAPSED_H, () => [COLLAPSED_H, HALF_H, Math.max(HALF_H, expandedH())], isMobile)
const sheetHeight = sheetMotion.height
const isDragging = sheetMotion.dragging
const onHandlePointerDown = sheetMotion.start
const onHandleClick = sheetMotion.toggle

const sheetState = computed<'collapsed' | 'half' | 'full'>(() => {
  if (sheetHeight.value < (COLLAPSED_H + HALF_H) / 2) return 'collapsed'
  if (sheetHeight.value < (HALF_H + expandedH()) / 2) return 'half'
  return 'full'
})

const updateIsMobile = () => { isMobile.value = window.innerWidth < 768 }
const onWindowResize = () => {
  updateIsMobile()
  sheetMotion.resize()
}

watch(selectedRegion, (v) => {
  if (isMobile.value) {
    sheetMotion.settle(v ? HALF_H : COLLAPSED_H)
  }
})

watch([() => props.level, () => props.parentRegion], ([, newParent], [oldLevel]) => {
  if (!newParent && selectedRegion.value && oldLevel !== props.level) {
    clearSelection()
  }
})

watch([() => props.startDate, () => props.endDate], ([s, e]) => {
  localDateRange.value = s && e ? [s, e] : null
})

watch(() => props.availableYears, () => {
  if (!rawTimelineData.value.length && (props.availableYears?.length || 0) > 0) {
    fetchGlobalData()
  }
})

watch(timelineYears, () => {
  requestAnimationFrame(() => {
    if (yearStripRef.value) {
      yearStripRef.value.scrollLeft = yearStripRef.value.scrollWidth
    }
  })
})

onMounted(() => {
  updateIsMobile()
  window.addEventListener('resize', onWindowResize)
  fetchGlobalData()
})

onUnmounted(() => {
  stopPlayback()
  window.removeEventListener('resize', onWindowResize)
})
</script>

<style scoped>
.location-map-cockpit {
  color: var(--location-text);
  background: var(--location-bg);
}

.map-stage {
  background:
    radial-gradient(circle at 46% 48%, rgba(var(--theme-rgb), 0.1), transparent 48%),
    radial-gradient(circle at 50% 50%, transparent 55%, rgba(0, 0, 0, 0.035) 100%),
    var(--location-bg);
}

/* Delicate Cartographic Latitude / Longitude Graticule */
.map-grid {
  position: absolute;
  inset: 0;
  pointer-events: none;
  opacity: 0.36;
  background-image:
    linear-gradient(rgba(120, 113, 108, 0.12) 1px, transparent 1px),
    linear-gradient(90deg, rgba(120, 113, 108, 0.12) 1px, transparent 1px);
  background-size: 72px 72px;
  mask-image: radial-gradient(circle at 48% 50%, #000 18%, transparent 82%);
}

/* Subtle Astrolabe Compass Rings */
.map-compass-rings {
  position: absolute;
  left: 48%;
  top: 50%;
  width: min(640px, 68vmin);
  height: min(640px, 68vmin);
  transform: translate(-50%, -50%);
  pointer-events: none;
  z-index: 1;
}

.map-compass-rings span {
  position: absolute;
  border-radius: 999px;
  border: 1px dashed rgba(var(--theme-rgb), 0.14);
}
.map-compass-rings span:nth-child(1) { inset: 0; }
.map-compass-rings span:nth-child(2) { inset: 18%; border-style: solid; border-color: rgba(var(--theme-rgb), 0.08); }
.map-compass-rings span:nth-child(3) { inset: 36%; }

.map-top-veil {
  position: absolute;
  z-index: 4;
  inset: 0 0 auto;
  height: 88px;
  pointer-events: none;
  background: linear-gradient(
    to bottom,
    color-mix(in srgb, var(--location-bg) 82%, transparent) 0%,
    transparent 100%
  );
}

/* Top-Left Unified Atlas Plaque */
.atlas-hud-plaque {
  position: absolute;
  z-index: 16;
  top: 14px;
  left: 20px;
  max-width: min(280px, 36vw);
  padding: 8px 14px 9px;
  border-radius: 18px;
  border: 1px solid rgba(var(--theme-rgb), 0.18);
  background: var(--location-control);
  box-shadow: 0 10px 28px var(--location-shadow), inset 0 1px 0 rgba(255, 255, 255, 0.3);
  -webkit-backdrop-filter: blur(16px) saturate(135%);
  backdrop-filter: blur(16px) saturate(135%);
  transition: top 240ms ease;
}

@media (min-width: 768px) and (max-width: 1420px) {
  .atlas-hud-plaque {
    top: 58px;
  }
}

.plaque-eyebrow {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.06em;
  color: var(--location-muted);
}

.plaque-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: var(--theme-primary);
  box-shadow: 0 0 0 3px rgba(var(--theme-rgb), 0.15);
}

.plaque-dot.is-playing {
  animation: pulse-ring 1.4s ease-in-out infinite;
}

.plaque-title {
  font-family: var(--lm-font-display, "Songti SC", "SimSun", Georgia, serif);
  font-size: 19px;
  font-weight: 700;
  letter-spacing: -0.02em;
  line-height: 1.2;
  color: var(--location-text);
  white-space: nowrap;
}

.plaque-sub {
  font-size: 11.5px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  color: var(--location-muted);
}

.plaque-badge {
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 600;
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.12);
}

.plaque-back-btn {
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.12);
}
.plaque-back-btn:hover {
  background: rgba(var(--theme-rgb), 0.2);
}

/* Unified Bottom Flexbox HUD (Collision-Proof Across All Viewport Sizes) */
.map-bottom-hud {
  position: absolute;
  z-index: 15;
  left: 20px;
  right: 72px;
  bottom: 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  pointer-events: none;
}

.map-bottom-hud > * {
  pointer-events: auto;
}

/* Bottom-Left Map Administrative Level & Overlay Controls */
.atlas-layer-dock {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 6px;
  border-radius: 999px;
  border: 1px solid rgba(var(--theme-rgb), 0.18);
  background: var(--location-control);
  box-shadow: 0 10px 26px var(--location-shadow), inset 0 1px 0 rgba(255, 255, 255, 0.24);
  -webkit-backdrop-filter: blur(14px);
  backdrop-filter: blur(14px);
}

.layer-seg-group {
  gap: 2px;
}

.layer-seg-btn {
  height: 28px;
  padding: 0 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 500;
  color: var(--location-muted);
  transition: all 160ms ease;
}

.layer-seg-btn:hover {
  color: var(--location-text);
}

.layer-seg-btn.is-active {
  color: #ffffff;
  font-weight: 600;
  background: var(--theme-primary);
  box-shadow: 0 2px 8px -2px rgba(var(--theme-rgb), 0.65);
}

.layer-dock-divider {
  width: 1px;
  height: 16px;
  background: rgba(148, 163, 184, 0.28);
}

.layer-toggle-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 28px;
  padding: 0 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 550;
  color: var(--location-muted);
  transition: all 160ms ease;
}

.layer-toggle-pill:hover {
  color: var(--location-text);
  background: rgba(148, 163, 184, 0.1);
}

.layer-toggle-pill.is-active {
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.13);
}

/* Bottom Compact Spark-Bar Time Capsule */
.journey-time-capsule {
  flex: 0 1 560px;
  padding: 5px 9px;
  border-radius: 999px;
  border: 1px solid rgba(var(--theme-rgb), 0.2);
  background: var(--location-control);
  box-shadow: 0 14px 36px var(--location-shadow), inset 0 1px 0 rgba(255, 255, 255, 0.28);
  -webkit-backdrop-filter: blur(16px) saturate(135%);
  backdrop-filter: blur(16px) saturate(135%);
}

.capsule-play-btn {
  display: grid;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  place-items: center;
  border-radius: 999px;
  color: #ffffff;
  background: var(--theme-primary);
  box-shadow: 0 6px 16px -4px rgba(var(--theme-rgb), 0.68);
  transition: transform 160ms ease, filter 160ms ease;
}
.capsule-play-btn:hover {
  filter: brightness(1.08);
  transform: scale(1.04);
}
.capsule-play-btn.is-playing {
  animation: pulse-ring 1.8s ease-in-out infinite;
}

.capsule-all-btn {
  height: 28px;
  padding: 0 10px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--location-muted);
  transition: all 160ms ease;
  flex-shrink: 0;
}
.capsule-all-btn:hover {
  color: var(--location-text);
}
.capsule-all-btn.is-active {
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.14);
}

.capsule-year-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  padding: 2px 4.5px;
  border-radius: 10px;
  color: var(--location-muted);
  transition: color 160ms ease, background-color 160ms ease;
}

.capsule-year-item:hover {
  color: var(--location-text);
  background: rgba(148, 163, 184, 0.1);
}

.capsule-year-item.is-active {
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.12);
}

.capsule-spark-track {
  display: flex;
  align-items: flex-end;
  justify-content: center;
  height: 22px;
  width: 12px;
}

.capsule-spark-bar {
  display: block;
  width: 4px;
  border-radius: 999px;
  background: rgba(var(--theme-rgb), 0.35);
  transition: height 240ms ease, background-color 180ms ease, transform 180ms ease;
}

.capsule-year-item:hover .capsule-spark-bar,
.capsule-year-item.is-active .capsule-spark-bar {
  background: var(--theme-primary);
  transform: scaleX(1.25);
}

.capsule-year-label {
  font-size: 10.5px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
}

.capsule-date-btn {
  display: grid;
  width: 30px;
  height: 30px;
  place-items: center;
  border-radius: 999px;
  color: var(--location-muted);
  transition: all 160ms ease;
}
.capsule-date-btn:hover,
.capsule-date-btn.is-active {
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.14);
}

/* Right Collapsible Floating Glass Inspector Drawer */
@media (min-width: 768px) {
  .location-insight-panel {
    width: 356px;
    height: calc(100% - 28px);
    margin: 14px 14px 14px 0;
    border-radius: 22px;
    border: 1px solid rgba(var(--theme-rgb), 0.18);
    background:
      radial-gradient(120% 44% at 100% 0%, rgba(var(--theme-rgb), 0.1), transparent 62%),
      var(--location-panel);
    box-shadow: 0 20px 48px var(--location-shadow), inset 0 1px 0 rgba(255, 255, 255, 0.22);
    -webkit-backdrop-filter: blur(18px) saturate(135%);
    backdrop-filter: blur(18px) saturate(135%);
    transition:
      width 300ms cubic-bezier(0.22, 1, 0.36, 1),
      margin-right 300ms cubic-bezier(0.22, 1, 0.36, 1),
      opacity 220ms ease;
  }

  .location-insight-panel.is-desktop-collapsed {
    width: 0;
    margin-right: 0;
    opacity: 0;
    border-width: 0;
    pointer-events: none;
    overflow: hidden;
  }
}

.drawer-collapse-ear {
  position: absolute;
  left: -13px;
  top: 50%;
  transform: translateY(-50%);
  z-index: 25;
  width: 26px;
  height: 52px;
  border-radius: 999px;
  border: 1px solid rgba(var(--theme-rgb), 0.2);
  color: var(--location-muted);
  background: var(--location-control);
  box-shadow: -4px 6px 18px var(--location-shadow);
  -webkit-backdrop-filter: blur(12px);
  backdrop-filter: blur(12px);
  transition: color 160ms ease, transform 160ms ease;
}

.drawer-collapse-ear:hover {
  color: var(--theme-primary);
  transform: translateY(-50%) scale(1.05);
}

.drawer-reopen-pill {
  position: absolute;
  z-index: 16;
  top: 14px;
  right: 20px;
  height: 36px;
  padding: 0 13px 0 9px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--location-text);
  border: 1px solid rgba(var(--theme-rgb), 0.22);
  background: var(--location-control);
  box-shadow: 0 10px 26px var(--location-shadow);
  -webkit-backdrop-filter: blur(14px);
  backdrop-filter: blur(14px);
  transition: transform 160ms ease, border-color 160ms ease;
}

.drawer-reopen-pill:hover {
  border-color: rgba(var(--theme-rgb), 0.45);
  transform: translateX(-2px);
}

.no-scrollbar::-webkit-scrollbar { display: none; }
.no-scrollbar { -ms-overflow-style: none; scrollbar-width: none; }

@keyframes pulse-ring {
  0%, 100% { box-shadow: 0 0 0 0 rgba(var(--theme-rgb), 0.48); }
  50% { box-shadow: 0 0 0 6px rgba(var(--theme-rgb), 0); }
}

/* Mobile Sheet Styling */
@media (max-width: 767px) {
  .map-top-veil { height: 92px; }

  .location-insight-panel {
    border-top: 1px solid rgba(var(--theme-rgb), 0.2);
    border-radius: 22px 22px 0 0;
    background: var(--location-panel);
    box-shadow: 0 -14px 38px var(--location-shadow);
    -webkit-backdrop-filter: blur(18px) saturate(135%);
    backdrop-filter: blur(18px) saturate(135%);
    transition: height 280ms cubic-bezier(0.22, 1, 0.36, 1);
  }

  .location-insight-panel.sheet-collapsed .sheet-scroll {
    display: none;
  }

  .map-bottom-hud {
    left: 12px;
    right: auto;
    bottom: calc(var(--mobile-sheet-height, 66px) + 14px);
    transition: bottom 280ms ease;
  }

  .atlas-layer-dock {
    padding: 3px 5px;
  }

  .mobile-play-chip {
    color: var(--theme-primary);
    background: rgba(var(--theme-rgb), 0.12);
  }
  .mobile-play-chip.is-playing {
    color: #fff;
    background: var(--theme-primary);
  }

  .mobile-year-pill {
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 11.5px;
    font-weight: 600;
    color: var(--location-muted);
    background: rgba(148, 163, 184, 0.1);
  }
  .mobile-year-pill.is-active {
    color: #fff;
    background: var(--theme-primary);
  }
}

.location-insight-panel :deep(.text-gray-900),
.location-insight-panel :deep(.text-gray-800),
.location-insight-panel :deep(.text-gray-700) { color: var(--location-text) !important; }
.location-insight-panel :deep(.text-gray-600),
.location-insight-panel :deep(.text-gray-500),
.location-insight-panel :deep(.text-gray-400) { color: var(--location-muted) !important; }
</style>
