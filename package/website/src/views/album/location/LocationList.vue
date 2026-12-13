<template>
  <div
    :class="[
      'location-list mx-auto w-full max-w-screen-2xl flex flex-col relative ts-browse-page px-[var(--ts-page-gutter)]',
      isFullStageView ? '!max-w-none !px-0 h-full min-h-0 !py-0' : '',
      viewMode === 'grid' ? 'location-list--grid h-full min-h-0' : '',
      isImmersiveMap ? 'location-immersive' : '',
      isChoroplethMap ? 'location-choropleth-mode' : '',
      isChoroplethMap && isMapDrawerCollapsed ? 'is-drawer-collapsed' : '',
      viewMode === 'trajectory' ? 'location-odyssey-mode' : '',
      viewMode === 'trajectory' && isOdysseyDrawerOpen ? 'has-odyssey-drawer' : '',
      viewMode === 'puzzle' ? 'location-puzzle-mode' : '',
      isDarkMode ? 'location-dark' : '',
    ]"
  >
    <!-- Desktop & Mobile Unified Top Navigation / Floating HUD -->
    <header
      :class="[
        'location-toolbar mx-auto w-full max-w-screen-2xl flex flex-col lg:flex-row justify-between items-stretch lg:items-center gap-2.5 lg:gap-4 flex-shrink-0 z-50 transition-all duration-300',
        isImmersiveMap ? 'ts-browse-header pb-0 lg:justify-end' : 'journal-index-header lg:justify-between',
        !isImmersiveMap && viewMode !== 'grid' ? 'mb-4 md:mb-6' : '',
      ]"
    >
      <!-- Desktop Left Title Group (Rendered only on non-immersive views; immersive views own their own panel/stage headers) -->
      <div
        v-if="!isImmersiveMap"
        class="location-toolbar-heading hidden lg:flex shrink-0 items-center justify-between gap-3 lg:w-auto"
      >
        <div class="location-title-group flex shrink-0 items-center gap-2">
          <h1 class="journal-page-title whitespace-nowrap">位置</h1>
          <p v-if="viewMode === 'grid' && !loading && locations.length" class="location-title-meta">
            <span>{{ locations.length }} {{ levelMeta.unit }}</span>
            <span class="location-title-meta-sep" aria-hidden="true"></span>
            <span>{{ formatCount(totalPhotoCount) }} 帧影像</span>
          </p>
        </div>
      </div>

      <!-- Mobile Single-Row Compact Control Dock (Zero Overflow, Single Row, Zero Duplicate Buttons!) -->
      <div class="location-mobile-dock flex w-full min-w-0 items-center gap-1 lg:hidden">
        <!-- Back to National Button when Drilled Down -->
        <button
          v-if="parentRegion"
          type="button"
          class="location-m-btn is-accent shrink-0"
          @click="stepBackRegion"
        >
          <ArrowLeft class="h-3.5 w-3.5 shrink-0" />
          <span class="truncate max-w-[68px]">{{ parentRegion }}</span>
        </button>

        <!-- 1. View Mode Trigger -->
        <button
          type="button"
          class="location-m-btn is-mode flex-1 min-w-0 justify-center"
          @click="openMobileSheet('view')"
        >
          <component :is="activeTabMeta.icon" class="h-3.5 w-3.5 text-primary-500 shrink-0" />
          <span class="truncate font-semibold">{{ activeTabMeta.label }}</span>
          <ChevronDown class="h-3 w-3 shrink-0 opacity-60" />
        </button>

        <span v-if="showLevelFilter && !parentRegion" class="location-m-sep" aria-hidden="true" />

        <!-- 2. Level Trigger -->
        <button
          v-if="showLevelFilter && !parentRegion"
          type="button"
          class="location-m-btn flex-1 min-w-0 justify-center"
          @click="openMobileSheet('level')"
        >
          <MapPin class="h-3.5 w-3.5 text-primary-500 shrink-0" />
          <span class="truncate">{{ currentLevelLabel }}</span>
          <ChevronDown class="h-3 w-3 shrink-0 opacity-60" />
        </button>

        <span class="location-m-sep" aria-hidden="true" />

        <!-- 3. Time Range Trigger -->
        <button
          type="button"
          class="location-m-btn flex-[1.15] min-w-0 justify-center"
          @click="openMobileSheet('time')"
        >
          <Calendar class="h-3.5 w-3.5 text-primary-500 shrink-0" />
          <span class="truncate">{{ yearFilterLabel }}</span>
          <ChevronDown class="h-3 w-3 shrink-0 opacity-60" />
        </button>

        <!-- Add Scene Quick Icon (Only on Scene Level) -->
        <button
          v-if="level === 'scene'"
          type="button"
          class="location-m-icon-btn shrink-0"
          title="新增景区"
          aria-label="新增景区"
          @click="editingScene = null; showAddScene = true"
        >
          <Plus class="h-3.5 w-3.5" />
        </button>

        <!-- 4. Single 3D Globe Pill -->
        <RouterLink
          to="/footprint"
          class="location-globe-pill shrink-0 flex items-center gap-1 rounded-full bg-primary-500 px-2.5 text-xs font-semibold text-white shadow-sm hover:bg-primary-600"
          title="3D 地球足迹"
        >
          <Globe2 class="h-3.5 w-3.5 shrink-0" />
          <span>3D</span>
        </RouterLink>
      </div>

      <!-- Desktop Floating Glass Action & Mode Dock -->
      <div
        v-glass-refraction
        :class="[
          'ts-liquid-glass ts-glass-toolbar location-toolbar-actions hidden lg:flex min-w-0 items-center',
          { 'is-dark': isDarkMode },
        ]"
      >
        <!-- Add Scene Action (Only when viewing Scenes) -->
        <button
          v-if="level === 'scene'"
          type="button"
          @click="editingScene = null; showAddScene = true"
          class="location-add-scene flex items-center justify-center gap-1.5 whitespace-nowrap rounded-full bg-primary-500 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition-all hover:bg-primary-600"
          title="新增景区"
        >
          <Plus class="w-3.5 h-3.5" />
          <span>新增景区</span>
        </button>

        <!-- Scene Check-in Filter -->
        <div
          v-if="level === 'scene'"
          data-testid="location-filter-desktop"
          class="location-seg-group flex items-center"
        >
          <button
            v-for="opt in filterOptions"
            :key="opt.value"
            type="button"
            @click="filterStatus = opt.value as any"
            :class="['location-seg-btn', { 'is-active text-primary-500': filterStatus === opt.value }]"
          >
            {{ opt.label }}
          </button>
        </div>

        <!-- Time Filter (Hidden on Choropleth Map & Unified Trajectory because both own their dedicated time capsules) -->
        <div
          v-show="!isChoroplethMap && viewMode !== 'trajectory'"
          ref="yearMenuRef"
          data-testid="location-year-desktop"
          class="location-year-control relative flex min-w-0"
        >
          <button
            type="button"
            @click="showYearMenu = !showYearMenu"
            class="location-dropdown-pill flex items-center gap-1.5 whitespace-nowrap"
          >
            <Calendar class="h-3.5 w-3.5 text-primary-500 shrink-0" />
            <span class="truncate">{{ yearFilterLabel }}</span>
            <ChevronDown class="h-3.5 w-3.5 shrink-0 opacity-70 transition-transform duration-200" :class="{ 'rotate-180': showYearMenu }" />
          </button>

          <div
            v-show="showYearMenu"
            :class="['ts-surface absolute top-full right-0 mt-2 z-[60] max-h-[75vh] overflow-y-auto py-1.5', isCustomRange ? 'w-[300px]' : 'w-36']"
          >
            <button
              type="button"
              @click="selectYear(null); showYearMenu = false"
              :class="['w-full px-3.5 py-2 text-left text-xs hover:bg-gray-100 dark:hover:bg-gray-700/70 transition-colors flex items-center justify-between', !selectedYear && !isCustomRange ? 'text-primary-500 font-semibold' : 'text-gray-700 dark:text-gray-200']"
            >
              <span>全部时间</span>
              <Check v-if="!selectedYear && !isCustomRange" class="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              @click="handleCustomRangeClick"
              :class="['w-full px-3.5 py-2 text-left text-xs hover:bg-gray-100 dark:hover:bg-gray-700/70 transition-colors flex items-center justify-between', isCustomRange ? 'text-primary-500 font-semibold' : 'text-gray-700 dark:text-gray-200']"
            >
              <span>自定义范围</span>
              <Check v-if="isCustomRange" class="h-3.5 w-3.5" />
            </button>
            <div v-if="isCustomRange" class="px-3 pb-2 pt-1">
              <UnifiedDatePicker
                v-model="dateRange"
                type="daterange"
                range-separator="至"
                start-placeholder="开始日期"
                end-placeholder="结束日期"
                value-format="YYYY-MM-DD"
                class="!w-[276px]"
                @change="handleDateRangeChange"
              />
            </div>
            <div class="h-px bg-gray-200/80 dark:bg-gray-700/80 mx-2 my-1"></div>
            <button
              v-for="year in availableYears"
              :key="year"
              type="button"
              @click="selectYear(year); showYearMenu = false"
              :class="['w-full px-3.5 py-1.5 text-left text-xs hover:bg-gray-100 dark:hover:bg-gray-700/70 transition-colors flex items-center justify-between tabular-nums', selectedYear === year ? 'text-primary-500 font-semibold' : 'text-gray-700 dark:text-gray-200']"
            >
              <span>{{ year }}年</span>
              <Check v-if="selectedYear === year" class="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        <!-- Level Switcher for Non-Choropleth Views (Grid / Stats / Scene); Choropleth Map places this cleanly at Bottom-Left -->
        <div
          v-if="!isChoroplethMap && showLevelFilter"
          data-testid="location-level-desktop"
          class="location-seg-group flex items-center"
        >
          <button
            v-for="opt in levelOptions"
            :key="opt.value"
            type="button"
            @click="changeLevel(opt.value)"
            :class="['location-seg-btn', { 'is-active text-primary-500': level === opt.value }]"
          >
            {{ opt.label }}
          </button>
          <button
            v-if="parentRegion"
            type="button"
            @click="parentRegion = undefined; fetchLocations()"
            class="location-seg-btn is-clear flex items-center gap-1"
            title="清除区域过滤"
          >
            <X class="w-3 h-3" />
            <span>{{ parentRegion }}</span>
          </button>
        </div>

        <span
          v-if="!isChoroplethMap && viewMode !== 'trajectory' && (showLevelFilter || level === 'scene' || showTopYearFilter)"
          class="location-dock-sep"
          aria-hidden="true"
        ></span>

        <!-- Streamlined View Switcher (3 labeled primary views + 4 ultra-compact icon pills that expand only when active!) -->
        <div class="location-mode-switcher flex items-center gap-0.5" role="tablist" aria-label="足迹浏览视图">
          <button
            v-for="tab in primaryModeTabs"
            :key="tab.id"
            type="button"
            role="tab"
            :title="tab.title"
            :aria-selected="activeModeTab === tab.id"
            :class="['location-mode-pill', { 'is-active': activeModeTab === tab.id }]"
            @click="switchModeTab(tab.id)"
          >
            <component :is="tab.icon" class="w-3.5 h-3.5 shrink-0" />
            <span>{{ tab.label }}</span>
          </button>

          <span class="mx-0.5 h-3.5 w-px bg-slate-400/25" aria-hidden="true" />

          <button
            v-for="tab in secondaryModeTabs"
            :key="tab.id"
            type="button"
            role="tab"
            :title="tab.title"
            :aria-label="tab.title"
            :aria-selected="activeModeTab === tab.id"
            :class="[
              'location-mode-pill',
              activeModeTab === tab.id ? 'is-active' : 'is-icon-only !px-2',
            ]"
            @click="switchModeTab(tab.id)"
          >
            <component :is="tab.icon" class="w-3.5 h-3.5 shrink-0" />
            <span v-if="activeModeTab === tab.id">{{ tab.label }}</span>
          </button>
        </div>

        <span class="location-dock-sep" aria-hidden="true"></span>

        <!-- Compact 3D Globe Entry -->
        <RouterLink
          to="/footprint"
          class="location-globe-cta flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-1.5 text-xs font-semibold text-white transition-all focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2 focus-visible:outline-none"
          title="打开 3D 地球沉浸式足迹"
          aria-label="3D 地球足迹"
        >
          <Globe2 class="h-3.5 w-3.5" />
          <span>3D</span>
        </RouterLink>
      </div>
    </header>

    <!-- Mobile Filter Dialog -->
    <ResponsiveDialog v-model="mobileSheetVisible" :title="mobileSheetTitle" glass max-width="28rem">
      <div v-if="activeMobileSheet === 'time'" class="location-sheet-options">
        <button type="button" :class="{ active: !selectedYear && !isCustomRange }" @click="selectYear(null); closeMobileSheet()">
          <span>全部时间</span><Check v-if="!selectedYear && !isCustomRange" class="h-5 w-5" />
        </button>
        <button type="button" :class="{ active: isCustomRange }" @click="handleCustomRangeClick">
          <span class="flex items-center gap-2"><Calendar class="h-4 w-4" />自定义范围</span><Check v-if="isCustomRange" class="h-5 w-5" />
        </button>
        <div v-if="isCustomRange" class="location-sheet-dates">
          <UnifiedDatePicker v-model="dateRangeStart" type="date" placeholder="开始日期" value-format="YYYY-MM-DD" class="!w-full" />
          <UnifiedDatePicker v-model="dateRangeEnd" type="date" placeholder="结束日期" value-format="YYYY-MM-DD" class="!w-full" />
        </div>
        <button v-for="year in availableYears" :key="`sheet-${year}`" type="button" :class="{ active: selectedYear === year }" @click="selectYear(year); closeMobileSheet()">
          <span>{{ year }}年</span><Check v-if="selectedYear === year" class="h-5 w-5" />
        </button>
      </div>

      <div v-else-if="activeMobileSheet === 'view'" class="location-view-bento">
        <button
          v-for="tab in modeTabs"
          :key="`sheet-view-${tab.id}`"
          type="button"
          :title="tab.title"
          :class="{ active: activeModeTab === tab.id }"
          @click="switchModeTab(tab.id); closeMobileSheet()"
        >
          <component :is="tab.icon" class="h-5 w-5" />
          <span>{{ tab.label }}</span>
          <Check v-if="activeModeTab === tab.id" class="location-view-check h-4 w-4" />
        </button>
      </div>

      <div v-else-if="activeMobileSheet === 'level'" class="location-sheet-options">
        <button v-for="opt in levelOptions" :key="`sheet-${opt.value}`" type="button" :class="{ active: level === opt.value }" @click="changeLevel(opt.value); closeMobileSheet()">
          <span>{{ opt.label }}</span><Check v-if="level === opt.value" class="h-5 w-5" />
        </button>
        <template v-if="level === 'scene'">
          <div class="my-2 h-px bg-gray-200 dark:bg-gray-700"></div>
          <button
            v-for="opt in filterOptions"
            :key="`sheet-scene-${opt.value}`"
            type="button"
            :class="{ active: filterStatus === opt.value }"
            @click="filterStatus = opt.value as any; closeMobileSheet()"
          >
            <span>景区筛选：{{ opt.label }}</span>
            <Check v-if="filterStatus === opt.value" class="h-5 w-5" />
          </button>
        </template>
      </div>

      <template #footer>
        <button type="button" class="ts-button ts-button-primary w-full" @click="closeMobileSheet">确定</button>
      </template>
    </ResponsiveDialog>

    <!-- Choropleth Footprint Map View -->
    <LocationMapView
      class="flex-1"
      v-if="isChoroplethMap"
      v-model:drawer-collapsed="isMapDrawerCollapsed"
      :statistics="statistics"
      :locations="locationsRaw"
      :level="level"
      :view-mode="viewMode"
      :start-date="dateRange?.[0]"
      :end-date="dateRange?.[1]"
      :parent-region="parentRegion"
      :selected-year="selectedYear"
      :is-custom-range="isCustomRange"
      :range-label="yearFilterLabel"
      :available-years="availableYears"
      @click-location="goToLocation"
      @select-year="selectYear"
      @apply-date-range="handleCustomDateApply"
      @switch-view="(mode) => viewMode = mode"
      @change-level="(lvl: string, viewState?: { zoom: number; center: number[]; parentRegion?: string }) => changeLevel(lvl as any, viewState)"
    />

    <!-- Photo Point Cluster / Scene Map View -->
    <LocationMap
      v-if="viewMode === 'map' && (level === 'photo-map' || level === 'scene')"
      :filter-status="filterStatus"
      :start-date="dateRange?.[0]"
      :end-date="dateRange?.[1]"
      class="flex-1 overflow-hidden shadow-sm"
    />

    <!-- Timeline View -->
    <LocationTimelineView
      v-if="viewMode === 'timeline'"
      :start-date="dateRange?.[0]"
      :end-date="dateRange?.[1]"
      :level="level"
      @click-photo="handlePhotoClick"
      class="flex-1"
    />

    <!-- Grid View -->
    <LocationListView
      ref="listViewRef"
      v-show="viewMode === 'grid'"
      :locations="locations"
      :loading="loading"
      :level="level"
      :statistics="statistics"
      :available-years="availableYears"
      :selected-year="selectedYear"
      :range-label="rangeLabel"
      :start-date="dateRange?.[0]"
      :end-date="dateRange?.[1]"
      :error="loadError"
      @click="goToLocation"
      @edit="handleEdit"
      @delete="handleDelete"
      @retry="fetchLocations"
    />

    <!-- Unified Trajectory View (Macro Cumulative Life Odyssey + Micro Segmented Trips & Street GPS) -->
    <LifeOdysseyView
      v-if="viewMode === 'trajectory'"
      v-model:drawer-open="isOdysseyDrawerOpen"
      :start-date="dateRange?.[0]"
      :end-date="dateRange?.[1]"
      class="flex-1"
    />

    <!-- Statistics View -->
    <LocationStatsView
      v-if="viewMode === 'statistics'"
      :locations="locations"
      :start-date="dateRange?.[0]"
      :end-date="dateRange?.[1]"
      :level="level"
      :parent-region="parentRegion"
      @narrow-range="handleNarrowRange"
      @go-location="goToLocation"
    />

    <!-- Puzzle View -->
    <LocationPuzzleView
      v-if="viewMode === 'puzzle'"
      :start-date="dateRange?.[0]"
      :end-date="dateRange?.[1]"
      class="flex-1"
    />

    <AddSceneDialog v-model="showAddScene" :edit-data="editingScene" @success="fetchLocations" />
    <PhotoLightbox
      v-if="lightboxImage"
      :photo="lightboxImage"
      :photos="lightboxPhotos"
      @close="lightboxImage = null; document.body.style.overflow = ''"
    />
  </div>
</template>

<script setup lang="ts">
import UnifiedDatePicker from '@/components/ui/UnifiedDatePicker.vue'
import { ref, onMounted, onBeforeUnmount, watch, computed, nextTick, defineAsyncComponent } from 'vue'
import ResponsiveDialog from '@/components/ui/ResponsiveDialog.vue'
import { useRouter } from 'vue-router'
import { injectTheme } from '@/composables/useTheme'
import { storeToRefs } from 'pinia'
import { useLocationStore } from '@/stores/locationStore'
import { locationService } from '@/api/location'
import { locationMetadataRevision } from '@/utils/locationMetadataCache'
import type { Location, LocationStatistics, Scene } from '@/types/location'
import type { Photo } from '@/types/album'
import { footprintApi } from '@/api/footprint'
import { resolveStopGeography } from '@/utils/lifeOdysseyEngine'
import { LayoutGrid, Map, MapPin, Images, Plus, ChevronDown, Calendar, Check, Clock, Route, BarChart3, Shapes, X, Globe2, ArrowLeft } from 'lucide-vue-next'
import { onClickOutside } from '@vueuse/core'
import { ElMessageBox, ElMessage } from 'element-plus'
import AddSceneDialog from './AddSceneDialog.vue'
import LocationListView from './LocationListView.vue'
const LocationMap = defineAsyncComponent(() => import('./LocationMap.vue'))
const LocationMapView = defineAsyncComponent(() => import('./LocationMapView.vue'))
const LocationTimelineView = defineAsyncComponent(() => import('./LocationTimelineView.vue'))
const LifeOdysseyView = defineAsyncComponent(() => import('./LifeOdysseyView.vue'))
const LocationStatsView = defineAsyncComponent(() => import('./LocationStatsView.vue'))
const LocationPuzzleView = defineAsyncComponent(() => import('./LocationPuzzleView.vue'))
import PhotoLightbox from '@/components/PhotoLightbox.vue'
import { formatCount, locationLevelMeta } from '@/utils/locationPresentation'

type ModeTabId = 'map' | 'photo-map' | 'trajectory' | 'puzzle' | 'timeline' | 'statistics' | 'grid'
type AdminLevel = 'country' | 'province' | 'city' | 'district' | 'scene'

const router = useRouter()
const { isDarkMode } = injectTheme()
const locationStore = useLocationStore()
const { level, viewMode, filterStatus } = storeToRefs(locationStore)

const locationsRaw = ref<Location[]>([])
const statistics = ref<LocationStatistics | null>(null)
const loading = ref(true)
const loadError = ref(false)
const listViewRef = ref<{ scrollToTop: () => void } | null>(null)
const showAddScene = ref(false)
const editingScene = ref<Scene | null>(null)
const showYearMenu = ref(false)
const yearMenuRef = ref<HTMLElement | null>(null)
const selectedYear = ref<number | null>(null)
const availableYears = ref<number[]>([])
const dateRange = ref<[string, string] | null>(null)
const isCustomRange = ref(false)
const parentRegion = ref<string | undefined>(undefined)
const isMapDrawerCollapsed = ref(false)
const isOdysseyDrawerOpen = ref(false)
const lastAdminLevel = ref<AdminLevel>(
  level.value !== 'photo-map' ? (level.value as AdminLevel) : 'province',
)

const isFullStageView = computed(() => (
  viewMode.value === 'map' || viewMode.value === 'trajectory' || viewMode.value === 'puzzle'
))
const isImmersiveMap = computed(() => (
  viewMode.value === 'map' || viewMode.value === 'trajectory' || viewMode.value === 'puzzle'
))
const isChoroplethMap = computed(() => (
  viewMode.value === 'map' && level.value !== 'photo-map' && level.value !== 'scene'
))

const primaryModeTabs = [
  { id: 'map' as ModeTabId, label: '地图', title: '地图视图', icon: Map },
  { id: 'trajectory' as ModeTabId, label: '轨迹', title: '轨迹视图', icon: Route },
  { id: 'grid' as ModeTabId, label: '列表', title: '网格视图', icon: LayoutGrid },
]

const secondaryModeTabs = [
  { id: 'photo-map' as ModeTabId, label: '照片点', title: '照片聚合地图', icon: Images },
  { id: 'puzzle' as ModeTabId, label: '拼图', title: '照片拼图', icon: Shapes },
  { id: 'timeline' as ModeTabId, label: '时间线', title: '时间轴视图', icon: Clock },
  { id: 'statistics' as ModeTabId, label: '统计', title: '统计视图', icon: BarChart3 },
]

const modeTabs = [...primaryModeTabs, ...secondaryModeTabs]

const activeModeTab = computed<ModeTabId>(() => {
  if (viewMode.value === 'map' && level.value === 'photo-map') return 'photo-map'
  return viewMode.value as ModeTabId
})

const activeTabMeta = computed(() => (
  modeTabs.find(t => t.id === activeModeTab.value) || modeTabs[0]
))

const switchModeTab = (tabId: ModeTabId) => {
  if (tabId === 'photo-map') {
    if (level.value !== 'photo-map') {
      lastAdminLevel.value = level.value as AdminLevel
    }
    viewMode.value = 'map'
    level.value = 'photo-map'
    fetchLocations()
    return
  }

  if (level.value === 'photo-map') {
    level.value = tabId === 'map' && lastAdminLevel.value === 'scene' ? 'province' : lastAdminLevel.value
  } else if (tabId === 'map' && level.value === 'scene') {
    // Switching explicitly back to '地图' from '照片点' or another mode shows the administrative map
  }
  viewMode.value = tabId
  fetchLocations()
}

const showLevelFilter = computed(() => (
  (viewMode.value === 'map' && level.value !== 'photo-map')
  || viewMode.value === 'grid'
  || viewMode.value === 'statistics'
  || viewMode.value === 'timeline'
))

const showTopYearFilter = computed(() => !isChoroplethMap.value && viewMode.value !== 'trajectory')

type MobileSheet = 'view' | 'time' | 'level'
const activeMobileSheet = ref<MobileSheet>('time')
const mobileSheetVisible = ref(false)

const mobileSheetTitle = computed(() => ({
  view: '切换浏览视图',
  time: '选择时间范围',
  level: '选择地图层级',
}[activeMobileSheet.value]))

const closeMobileSheet = () => { mobileSheetVisible.value = false }

const openMobileSheet = (sheet: MobileSheet) => {
  activeMobileSheet.value = sheet
  mobileSheetVisible.value = true
}

const stepBackRegion = () => {
  const upperLevel: AdminLevel = level.value === 'district' ? 'city' : 'province'
  changeLevel(upperLevel, { zoom: 1.2, center: [] })
}

const dateRangeStart = computed({
  get: () => dateRange.value?.[0] || '',
  set: (val) => {
    if (!dateRange.value) {
      dateRange.value = [val || '', '']
    } else {
      dateRange.value[0] = val || ''
    }
    if (!dateRange.value[0] && !dateRange.value[1]) {
      dateRange.value = null
    }
    handleMobileDateChange('start')
  },
})

const dateRangeEnd = computed({
  get: () => dateRange.value?.[1] || '',
  set: (val) => {
    if (!dateRange.value) {
      dateRange.value = ['', val || '']
    } else {
      dateRange.value[1] = val || ''
    }
    if (!dateRange.value[0] && !dateRange.value[1]) {
      dateRange.value = null
    }
    handleMobileDateChange('end')
  },
})

const filterOptions = [
  { label: '全部', value: 'all' },
  { label: '已打卡', value: 'checked' },
  { label: '未打卡', value: 'unchecked' },
]

// Ordered intuitively from macro to micro: 全球 → 省份 → 城市 → 区县 → 景区
const levelOptions: { label: string; value: AdminLevel }[] = [
  { label: '全球', value: 'country' },
  { label: '省份', value: 'province' },
  { label: '城市', value: 'city' },
  { label: '区县', value: 'district' },
  { label: '景区', value: 'scene' },
]

const locations = computed(() => {
  if (level.value !== 'scene' || filterStatus.value === 'all') {
    return locationsRaw.value
  }
  return locationsRaw.value.filter(loc => {
    const count = (loc as any).count !== undefined ? (loc as any).count : (loc as any).photo_count
    return filterStatus.value === 'checked' ? count > 0 : count === 0
  })
})

const levelMeta = computed(() => locationLevelMeta(level.value))
const totalPhotoCount = computed(() => locations.value.reduce((sum, loc) => sum + (loc.count || 0), 0))

const rangeLabel = computed(() => {
  if (selectedYear.value) return `${selectedYear.value}年`
  if (isCustomRange.value) {
    const [start, end] = dateRange.value || []
    if (start && end) return `${start.replaceAll('-', '.')} — ${end.replaceAll('-', '.')}`
    return '自定义范围'
  }
  return '全部时间'
})

const yearFilterLabel = computed(() => {
  if (selectedYear.value) return `${selectedYear.value}年`
  if (!isCustomRange.value) return '全部时间'
  const [start, end] = dateRange.value || []
  if (!start || !end) return '自定义范围'
  const format = (value: string) => value.slice(5).replace('-', '.')
  return start.slice(0, 4) === end.slice(0, 4)
    ? `${format(start)}–${format(end)}`
    : `${start.slice(0, 4)}–${end.slice(0, 4)}`
})

onClickOutside(yearMenuRef, (event) => {
  const target = event.target as HTMLElement | null
  if (target?.closest('.el-picker__popper')) return
  showYearMenu.value = false
})

const currentLevelLabel = computed(() => {
  if (level.value === 'photo-map') return '照片点'
  return levelOptions.find(opt => opt.value === level.value)?.label || '城市'
})

let locationRequest = 0
const fetchLocations = async () => {
  const req = ++locationRequest
  loading.value = true
  loadError.value = false
  try {
    const startDate = dateRange.value?.[0] || undefined
    const endDate = dateRange.value?.[1] || undefined

    if (level.value === 'photo-map') {
      const result = await locationService.getLocations('city', 0, 10000, startDate, endDate)
      if (req === locationRequest) locationsRaw.value = result
      return
    }

    if (level.value === 'country') {
      try {
        const result = await locationService.getLocations('country', 0, 1000, startDate, endDate)
        if (req === locationRequest && result.length) {
          locationsRaw.value = result
          return
        }
      } catch {
        /* fallback to footprint overview when running server has not been restarted yet */
      }
      const fp = await footprintApi.overview(selectedYear.value).catch(() => null)
      if (req === locationRequest) {
        const grouped = new Map<string, { count: number; coverId: string | null }>()
        for (const c of fp?.cities || []) {
          const g = resolveStopGeography(c.lat, c.lng, c.province || '', c.country || '')
          const cname = g.isDomestic ? '中国' : g.country
          const prev = grouped.get(cname)
          if (prev) {
            prev.count += c.photo_count || 0
            if (!prev.coverId && c.cover_id) prev.coverId = c.cover_id
          } else {
            grouped.set(cname, { count: c.photo_count || 0, coverId: c.cover_id || null })
          }
        }
        locationsRaw.value = [...grouped.entries()]
          .sort((a, b) => b[1].count - a[1].count)
          .map(([name, info]) => ({
            name,
            level: 'country' as const,
            count: info.count,
            cover: info.coverId ? ({ id: info.coverId } as any) : null,
          }))
      }
      return
    }

    if (level.value === 'scene') {
      const scenes = await locationService.getScenesList(0, 1000, startDate, endDate)
      if (req === locationRequest) {
        locationsRaw.value = scenes.map(s => ({
          ...s,
          count: s.photo_count || 0,
          level: 'scene' as const,
        })) as any[]
      }
    } else {
      const result = await locationService.getLocations(level.value, 0, 10000, startDate, endDate)
      if (req === locationRequest) locationsRaw.value = result
    }
  } catch (e) {
    console.error(e)
    if (req === locationRequest) loadError.value = true
  } finally {
    if (req === locationRequest) loading.value = false
  }
}

let metadataRequest = 0
const fetchStatistics = async () => {
  const req = ++metadataRequest
  try {
    const result = await locationService.getStatistics()
    if (req === metadataRequest) statistics.value = result
  } catch (e) {
    console.error(e)
  }
}

let yearsRequest = 0
const fetchYears = async () => {
  const req = ++yearsRequest
  try {
    const result = await locationService.getYears()
    if (req === yearsRequest) availableYears.value = result
  } catch (e) {
    console.error(e)
  }
}

const selectYear = (year: number | null) => {
  selectedYear.value = year
  isCustomRange.value = false
  dateRange.value = year ? [`${year}-01-01`, `${year}-12-31`] : null
  fetchLocations()
}

const handleCustomRangeClick = () => {
  const alreadyCustom = isCustomRange.value
  isCustomRange.value = true
  selectedYear.value = null
  if (!alreadyCustom) dateRange.value = null
  fetchLocations()
}

const handleCustomDateApply = (val: [string, string] | null) => {
  dateRange.value = val
  handleDateRangeChange(val)
}

const handleMobileDateChange = (type: 'start' | 'end') => {
  if (dateRange.value) {
    const startYear = dateRange.value[0]?.substring(0, 4) || ''
    const endYear = dateRange.value[1]?.substring(0, 4) || ''
    if (dateRange.value[0] === `${startYear}-01-01` && dateRange.value[1] === `${endYear}-12-31` && startYear === endYear && startYear) {
      selectedYear.value = parseInt(startYear)
      isCustomRange.value = false
    } else {
      selectedYear.value = null
      isCustomRange.value = true
    }
  } else {
    selectedYear.value = null
  }
  if (type === 'end') {
    fetchLocations()
  }
}

const handleDateRangeChange = (val: [string, string] | null) => {
  const startYear = val?.[0]?.substring(0, 4) || ''
  const endYear = val?.[1]?.substring(0, 4) || ''
  if (val && val[0] && val[1]) {
    if (val[0] === `${startYear}-01-01` && val[1] === `${endYear}-12-31` && startYear === endYear && startYear) {
      selectedYear.value = parseInt(startYear)
      isCustomRange.value = false
    } else {
      selectedYear.value = null
      isCustomRange.value = true
    }
  } else {
    selectedYear.value = null
    isCustomRange.value = false
  }
  showYearMenu.value = false
  fetchLocations()
}

const handleNarrowRange = (start: string, end: string, year?: number) => {
  dateRange.value = [start, end]
  if (year) {
    selectedYear.value = year
    isCustomRange.value = false
  } else {
    const startYear = start.substring(0, 4)
    const endYear = end.substring(0, 4)
    if (start === `${startYear}-01-01` && end === `${endYear}-12-31` && startYear === endYear && startYear) {
      selectedYear.value = parseInt(startYear)
      isCustomRange.value = false
    } else {
      selectedYear.value = null
      isCustomRange.value = true
    }
  }
  showYearMenu.value = false
  viewMode.value = 'grid'
  fetchLocations()
}

const changeLevel = (newLevel: AdminLevel, viewState?: { zoom: number; center: number[]; parentRegion?: string }) => {
  if (level.value === newLevel && !viewState?.parentRegion && !parentRegion.value) return
  lastAdminLevel.value = newLevel
  level.value = newLevel
  parentRegion.value = viewState?.parentRegion || undefined
  fetchLocations()
}

const goToLocation = (name: string, overrideLevel?: string, sceneId?: string) => {
  const query: Record<string, string> = { level: overrideLevel || level.value }
  if (sceneId) query.sceneId = sceneId
  if (dateRange.value) {
    query.startDate = dateRange.value[0]
    query.endDate = dateRange.value[1]
  }
  router.push({
    name: 'LocationDetail',
    params: { name },
    query,
  })
}

const handleEdit = async (loc: Location) => {
  if (!loc.id) return
  try {
    const scene = await locationService.getScene(loc.id)
    editingScene.value = scene
    showAddScene.value = true
  } catch (e) {
    console.error(e)
  }
}

const lightboxImage = ref<Photo | null>(null)
const lightboxPhotos = ref<Photo[]>([])

const handlePhotoClick = (photo: Photo, contextPhotos: Photo[]) => {
  lightboxPhotos.value = contextPhotos
  lightboxImage.value = photo
  document.body.style.overflow = 'hidden'
}

const handleDelete = async (loc: Location) => {
  if (!loc.id) return
  try {
    await ElMessageBox.confirm(
      `确定要删除景区 "${loc.name}" 吗？此操作不可撤销。`,
      '确认删除',
      {
        confirmButtonText: '删除',
        cancelButtonText: '取消',
        type: 'warning',
        confirmButtonClass: 'el-button--danger',
      },
    )
    loading.value = true
    await locationService.deleteScene(loc.id)
    ElMessage.success('删除成功')
    await fetchLocations()
  } catch (e: any) {
    if (e !== 'cancel') {
      console.error(e)
      ElMessage.error(e.response?.data?.detail || '删除失败')
    }
  } finally {
    loading.value = false
  }
}

watch(level, (newLvl) => {
  if (newLvl !== 'photo-map') {
    lastAdminLevel.value = newLvl as AdminLevel
  }
})

watch(viewMode, (newMode) => {
  if (newMode !== 'map' && level.value === 'photo-map') {
    level.value = lastAdminLevel.value
  }
  if (newMode === 'grid' && locationsRaw.value.length === 0) {
    void fetchLocations()
  }
})

watch(locationMetadataRevision, () => {
  fetchStatistics()
  fetchYears()
})

watch(
  [level, filterStatus, selectedYear, () => dateRange.value?.[0], () => dateRange.value?.[1]],
  () => {
    if (viewMode.value !== 'grid') return
    nextTick(() => listViewRef.value?.scrollToTop())
  },
)

onBeforeUnmount(() => {
  ++locationRequest
  ++metadataRequest
  ++yearsRequest
})

onMounted(() => {
  fetchStatistics()
  fetchYears()
  if (viewMode.value === 'grid') {
    fetchLocations()
  }
})
</script>

<style scoped>
/* Classic Gray-White Album (Daylight), Warm Parchment & Obsidian Star-Chart (Darkroom) Tokens */
:global(:root) {
  --location-bg: #f5f6f8;
  --location-panel: rgba(255, 255, 255, 0.9);
  --location-control: rgba(255, 255, 255, 0.86);
  --location-text: #111827;
  --location-muted: #64748b;
  --location-map-area: #e2e8f0;
  --location-map-border: #cbd5e1;
  --location-shadow: rgba(15, 23, 42, 0.08);
}

:global(html[data-theme-skin="warm"]:not(.dark)) {
  --location-bg: #f1eee8;
  --location-panel: rgba(252, 250, 246, 0.88);
  --location-control: rgba(255, 254, 251, 0.86);
  --location-text: #1c1917;
  --location-muted: #6b665e;
  --location-map-area: #e6e1d6;
  --location-map-border: #cfc8ba;
  --location-shadow: rgba(28, 25, 23, 0.1);
}

:global(html.dark),
.location-dark {
  --location-bg: #090c12;
  --location-panel: rgba(15, 20, 30, 0.88);
  --location-control: rgba(20, 27, 40, 0.86);
  --location-text: #f1f5f9;
  --location-muted: #8b9bb0;
  --location-map-area: #141c28;
  --location-map-border: rgba(148, 163, 184, 0.22);
  --location-shadow: rgba(0, 0, 0, 0.44);
}

.location-immersive {
  padding: 0;
  overflow: hidden;
  background: var(--location-bg);
  isolation: isolate;
}

.location-immersive .location-toolbar {
  position: absolute;
  inset: 0 0 auto 0;
  width: 100%;
  max-width: none;
  padding: 14px 20px 0;
  pointer-events: none;
  transition: padding 300ms cubic-bezier(0.22, 1, 0.36, 1);
}

/* Align floating top dock strictly within the map/canvas stage alongside side panels */
@media (min-width: 768px) and (max-width: 1023px) {
  .location-trajectory-mode .location-toolbar {
    padding-left: 328px;
  }
  .location-puzzle-mode .location-toolbar {
    padding-right: 332px;
  }
}

@media (min-width: 1024px) {
  .location-choropleth-mode:not(.is-drawer-collapsed) .location-toolbar {
    padding-right: 386px;
  }
  .location-odyssey-mode.has-odyssey-drawer .location-toolbar {
    padding-right: 372px;
  }
  .location-trajectory-mode .location-toolbar {
    padding-left: 332px;
  }
  .location-puzzle-mode .location-toolbar {
    padding-right: 336px;
  }
}

@media (min-width: 1280px) {
  .location-puzzle-mode .location-toolbar {
    padding-right: 356px;
  }
}

@media (min-width: 1536px) {
  .location-trajectory-mode .location-toolbar {
    padding-left: 368px;
  }
  .location-puzzle-mode .location-toolbar {
    padding-right: 400px;
  }
}

.location-immersive .location-toolbar > * {
  pointer-events: auto;
}

.location-toolbar-actions.ts-glass-toolbar {
  gap: 6px;
  padding: 5px 6px;
  border-radius: 999px;
  --glass-tint: var(--location-control);
  border: 1px solid rgba(var(--theme-rgb), 0.18);
  box-shadow: 0 12px 32px var(--location-shadow), inset 0 1px 0 rgba(255, 255, 255, 0.25);
}

.location-dock-sep {
  width: 1px;
  height: 18px;
  margin-inline: 2px;
  background: rgba(148, 163, 184, 0.26);
  flex-shrink: 0;
}

.location-seg-group {
  gap: 2px;
  padding: 2px;
  border-radius: 999px;
  background: rgba(148, 163, 184, 0.12);
}

.location-seg-btn {
  height: 30px;
  padding: 0 11px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--location-muted);
  transition: all 180ms ease;
  white-space: nowrap;
}

.location-seg-btn:hover {
  color: var(--location-text);
}

.location-seg-btn.is-active {
  background: var(--location-control);
  color: var(--theme-primary);
  font-weight: 600;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
}

.location-seg-btn.is-clear {
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.1);
}

.location-dropdown-pill {
  height: 32px;
  padding: 0 12px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--location-text);
  background: rgba(148, 163, 184, 0.12);
  transition: background-color 180ms ease;
}

.location-dropdown-pill:hover {
  background: rgba(var(--theme-rgb), 0.12);
}

/* Primary Labeled Mode Pills */
.location-mode-pill {
  display: inline-flex;
  align-items: center;
  gap: 4.5px;
  height: 30px;
  padding: 0 9.5px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 500;
  color: var(--location-muted);
  white-space: nowrap;
  transition: color 180ms ease, background-color 180ms ease, box-shadow 180ms ease, transform 160ms ease;
}

.location-mode-pill:hover {
  color: var(--location-text);
  background: rgba(148, 163, 184, 0.1);
}

.location-mode-pill.is-active {
  color: var(--theme-primary);
  font-weight: 650;
  background: rgba(var(--theme-rgb), 0.14);
  box-shadow: inset 0 0 0 1px rgba(var(--theme-rgb), 0.28);
}

.location-globe-cta {
  height: 32px;
  background: linear-gradient(135deg, var(--theme-primary), color-mix(in srgb, var(--theme-primary) 78%, #0f172a));
  box-shadow: 0 6px 16px -4px rgba(var(--theme-rgb), 0.55), inset 0 1px 0 rgba(255, 255, 255, 0.25);
}

.location-globe-cta:hover {
  filter: brightness(1.07);
  transform: translateY(-0.5px);
}

/* Compact medium desktop adaptation so labels never wrap or collide with side panels */
@media (min-width: 1024px) and (max-width: 1380px) {
  .location-toolbar-actions.ts-glass-toolbar {
    gap: 4px;
    padding: 4px 5px;
  }
  .location-mode-pill {
    padding: 0 7.5px;
    font-size: 11.5px;
    gap: 3.5px;
  }
  .location-dropdown-pill {
    padding: 0 10px;
    font-size: 12px;
  }
  .location-globe-cta {
    padding: 0 10px;
    font-size: 11.5px;
  }
}

/* Mobile Single-Row Compact Control Dock */
.location-mobile-dock {
  padding: 4px;
  border-radius: 999px;
  background: var(--location-control);
  border: 1px solid rgba(var(--theme-rgb), 0.18);
  box-shadow: 0 8px 24px var(--location-shadow), inset 0 1px 0 rgba(255, 255, 255, 0.24);
  -webkit-backdrop-filter: blur(14px);
  backdrop-filter: blur(14px);
}

.location-m-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 32px;
  padding: 0 8px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 500;
  color: var(--location-text);
  background: transparent;
  transition: background-color 160ms ease, transform 140ms ease;
}

.location-m-btn:active {
  transform: scale(0.97);
  background: rgba(var(--theme-rgb), 0.1);
}

.location-m-btn.is-accent {
  color: var(--theme-primary);
  font-weight: 600;
  background: rgba(var(--theme-rgb), 0.1);
}

.location-m-sep {
  width: 1px;
  height: 15px;
  flex-shrink: 0;
  background: rgba(148, 163, 184, 0.26);
}

.location-m-icon-btn {
  display: grid;
  width: 32px;
  height: 32px;
  place-items: center;
  border-radius: 999px;
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.12);
}

.location-globe-pill {
  height: 32px;
  box-shadow: 0 4px 12px -3px rgba(var(--theme-rgb), 0.55);
}

.location-view-bento {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  padding: 10px 0 4px;
}

.location-view-bento button {
  position: relative;
  display: flex;
  min-height: 68px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid var(--ts-color-border);
  border-radius: 16px;
  color: var(--ts-color-text);
  background: var(--ts-color-surface);
  font-size: 13px;
  font-weight: 550;
  transition: border-color 160ms ease, background-color 160ms ease;
}

.location-view-bento button.active {
  border-color: var(--theme-primary);
  color: var(--theme-primary);
  font-weight: 650;
  background: rgba(var(--theme-rgb), 0.08);
}

.location-view-check {
  position: absolute;
  top: 8px;
  right: 8px;
}

.location-title-meta {
  display: none;
  align-items: center;
  gap: 8px;
  margin-left: 8px;
  padding-left: 14px;
  border-left: 1px solid var(--ts-color-divider);
  color: var(--ts-color-text-secondary);
  font-size: 12px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.location-title-meta-sep {
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: var(--ts-color-text-tertiary);
}

@media (min-width: 1440px) {
  .location-title-meta { display: flex; }
}

.location-list--grid {
  overflow: hidden;
}

.location-list--grid .location-toolbar {
  position: relative;
}

.location-list--grid .location-toolbar::after {
  position: absolute;
  right: 0;
  bottom: -14px;
  left: 0;
  height: 14px;
  content: '';
  pointer-events: none;
  background: linear-gradient(to bottom, var(--ts-color-page), transparent);
}

@media (max-width: 1023px) {
  .location-immersive .location-toolbar {
    padding: calc(var(--ts-safe-area-top, 0px) + 10px) 12px 0;
  }
}

.location-sheet-options { padding: 8px 0; }
.location-sheet-options > button {
  display: flex;
  width: 100%;
  min-height: 46px;
  align-items: center;
  justify-content: space-between;
  padding: 0 12px;
  border-bottom: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 8px;
  color: var(--ts-color-text);
  font-size: 14.5px;
}
.location-sheet-options > button.active {
  color: var(--theme-primary);
  font-weight: 600;
  background: rgba(var(--theme-rgb), 0.08);
}
.location-sheet-dates {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  padding: 10px 0 4px;
}
</style>

<style>
html.dark .el-image-viewer__wrapper .el-image-viewer__btn {
  color: #e5e7eb;
  background-color: rgba(31, 41, 55, 0.6);
  border-color: rgba(75, 85, 99, 0.4);
}
html.dark .el-image-viewer__wrapper .el-image-viewer__btn:hover {
  background-color: rgba(31, 41, 55, 0.9);
}
html.dark .el-image-viewer__wrapper .el-image-viewer__mask {
  background: rgba(15, 23, 42, 0.9);
}
</style>
