<template>
  <div class="overview-cockpit space-y-5 animate-fade-in">
    <!-- Skeleton State -->
    <div v-if="!globalStats" class="space-y-4">
      <div class="h-36 rounded-2xl bg-gray-200/70 dark:bg-gray-800/70 animate-pulse" />
      <div class="h-44 rounded-2xl bg-gray-200/70 dark:bg-gray-800/70 animate-pulse" />
    </div>

    <!-- Unified Travel Passport Stamp Card -->
    <section v-else class="passport-card">
      <div class="flex items-center gap-3.5">
        <div class="progress-orbit shrink-0" :style="{ '--progress': `${explorationPercentage * 3.6}deg` }">
          <div class="progress-orbit__inner">
            <strong>{{ explorationPercentage }}<small>%</small></strong>
            <span>已点亮</span>
          </div>
        </div>

        <div class="min-w-0 flex-1">
          <div class="flex items-center justify-between gap-1.5">
            <span class="passport-kicker truncate">足迹印鉴 · STAMP</span>
            <button
              v-if="(globalStats.country_count || 0) > 1 || currentLevel === 'country'"
              type="button"
              class="passport-country-pill shrink-0 whitespace-nowrap flex items-center gap-1 hover:brightness-105 transition-all"
              :title="currentLevel === 'country' ? '当前为全球地图，点击切回中国省份地图' : '点击切换至全球国家足迹地图'"
              @click="emit('change-level', currentLevel === 'country' ? 'province' : 'country')"
            >
              <Globe2 class="h-3 w-3 shrink-0" />
              <span>{{ Math.max(globalStats.country_count || 0, currentLevel === 'country' ? topRegions.length : 0) }} 国 · 全球</span>
            </button>
          </div>
          <h2 class="passport-heading mt-0.5">{{ currentLevel === 'country' ? '全球足迹概览' : '足迹概览' }}</h2>
          <p class="passport-sub mt-0.5">
            <template v-if="currentLevel === 'country'">
              探索世界 · 已点亮 <b>{{ Math.max(globalStats.country_count || 0, topRegions.length) }}</b> 个国家与地区
            </template>
            <template v-else>
              探索中国 · 已走过 <b>{{ globalStats.province_count || 0 }}</b> / 34 个省级行政区
            </template>
          </p>
        </div>
      </div>

      <!-- Interactive Level Metrics (Click to switch map level!) -->
      <div class="passport-metrics mt-3.5 pt-3 grid grid-cols-3 gap-1.5">
        <button
          type="button"
          class="metric-pill"
          :class="{ 'is-active': currentLevel === 'province' }"
          title="切换至省份地图"
          @click="emit('change-level', 'province')"
        >
          <span class="metric-value">{{ globalStats.province_count || 0 }}</span>
          <span class="metric-label">点亮省份</span>
        </button>

        <button
          type="button"
          class="metric-pill"
          :class="{ 'is-active': currentLevel === 'city' }"
          title="切换至城市地图"
          @click="emit('change-level', 'city')"
        >
          <span class="metric-value">{{ globalStats.city_count || 0 }}</span>
          <span class="metric-label">点亮城市</span>
        </button>

        <button
          type="button"
          class="metric-pill"
          :class="{ 'is-active': currentLevel === 'district' }"
          title="切换至区县地图"
          @click="emit('change-level', 'district')"
        >
          <span class="metric-value">{{ globalStats.district_count || 0 }}</span>
          <span class="metric-label">点亮区县</span>
        </button>
      </div>
    </section>

    <!-- Photo-Rich Top 5 Ranking (Hover syncs with Map!) -->
    <section class="overview-section">
      <div class="section-header mb-2.5 flex items-center justify-between">
        <h3 class="section-heading">
          <Trophy class="w-3.5 h-3.5 text-amber-500" />
          <span>热门打卡地</span>
        </h3>
        <span class="text-[11px] opacity-60">点击查看详情</span>
      </div>

      <div v-if="topRegions.length > 0" class="space-y-1.5">
        <div
          v-for="(item, index) in topRegions"
          :key="item.name"
          class="ranking-row flex items-center gap-2.5 cursor-pointer group rounded-xl p-2 focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:outline-none"
          role="button"
          tabindex="0"
          @click="emit('select-region', item.name, item.count)"
          @keydown.enter="emit('select-region', item.name, item.count)"
          @mouseenter="emit('hover-region', item.name)"
          @mouseleave="emit('hover-region', null)"
        >
          <span class="ranking-index shrink-0" :class="{ 'is-top': index < 3 }">
            {{ String(index + 1).padStart(2, '0') }}
          </span>

          <div class="ranking-thumb shrink-0 overflow-hidden rounded-lg">
            <img
              v-if="getRegionCover(item.name) && !failedRegionThumbs.has(item.name)"
              :src="getRegionCover(item.name)"
              :alt="item.name"
              loading="lazy"
              decoding="async"
              class="h-full w-full object-cover transition-transform duration-300 group-hover:scale-110"
              @error="failedRegionThumbs.add(item.name)"
            />
            <div v-else class="ranking-thumb-fallback">
              <MapPin class="h-3.5 w-3.5 opacity-60" />
            </div>
          </div>

          <div class="min-w-0 flex-1">
            <div class="flex items-baseline justify-between gap-2 text-xs mb-1">
              <span class="font-semibold truncate group-hover:text-primary-500 transition-colors">
                {{ item.name }}
              </span>
              <span class="overview-muted shrink-0 tabular-nums text-[11.5px]">
                {{ item.count.toLocaleString() }} 张
              </span>
            </div>
            <div class="ranking-bar-track">
              <div
                class="h-full rounded-full transition-all duration-700"
                :style="{
                  width: `${Math.max(6, (item.count / Math.max(topRegions[0].count, 1)) * 100)}%`,
                  backgroundColor: currentTheme.primary,
                }"
              />
            </div>
          </div>
        </div>
      </div>

      <div v-else class="py-3">
        <el-empty description="暂无打卡足迹记录" :image-size="52" />
      </div>
    </section>

    <!-- Humanized Trend Sparkline -->
    <section
      v-if="globalStats && (globalStats.province_count > 0 || globalStats.city_count > 0) && rawTimelineData.length > 0"
      class="overview-section"
    >
      <div class="flex items-center justify-between mb-2.5">
        <h3 class="section-heading">
          <TrendingUp class="w-3.5 h-3.5 text-primary-500" />
          <span>影像趋势</span>
        </h3>
        <div class="dimension-toggle">
          <button
            type="button"
            @click="trendDimension = 'year'; renderTrendChart()"
            :class="{ active: trendDimension === 'year' }"
          >
            年
          </button>
          <button
            type="button"
            @click="trendDimension = 'month'; renderTrendChart()"
            :class="{ active: trendDimension === 'month' }"
          >
            月
          </button>
        </div>
      </div>
      <div class="chart-card">
        <div ref="trendChartContainer" class="h-32 w-full"></div>
      </div>
    </section>

    <!-- Photo-Rich Recent Trips -->
    <section class="overview-section">
      <h3 class="section-heading mb-2.5">
        <MapPin class="w-3.5 h-3.5 text-primary-500" />
        <span>最近足迹</span>
      </h3>

      <div v-if="recentTrips.length > 0" class="space-y-2">
        <div
          v-for="(trip, index) in recentTrips"
          :key="`${trip.locationName}-${trip.startDate}-${index}`"
          class="recent-trip group flex items-center gap-3 p-2.5 rounded-xl cursor-pointer focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:outline-none"
          role="button"
          tabindex="0"
          @click="emit('click-location', trip.locationName, trip.level)"
          @keydown.enter="emit('click-location', trip.locationName, trip.level)"
        >
          <div class="trip-thumb shrink-0 overflow-hidden rounded-lg">
            <img
              v-if="trip.coverId && !failedTripThumbs.has(trip.coverId)"
              :src="thumbnailUrl(trip.coverId, 'small')"
              :alt="trip.locationName"
              loading="lazy"
              decoding="async"
              class="h-full w-full object-cover transition-transform duration-300 group-hover:scale-108"
              @error="failedTripThumbs.add(trip.coverId)"
            />
            <div v-else class="ranking-thumb-fallback">
              <Images class="h-3.5 w-3.5 opacity-60" />
            </div>
          </div>

          <div class="min-w-0 flex-1">
            <div class="text-xs font-semibold truncate group-hover:text-primary-500 transition-colors">
              {{ trip.locationName }}
            </div>
            <div class="overview-muted mt-0.5 text-[11px] tabular-nums">
              {{ trip.startDate }}
            </div>
          </div>

          <div class="trip-count-pill shrink-0 flex items-center gap-1 text-[11px] font-semibold tabular-nums">
            <Images class="w-3 h-3" />
            <span>{{ formatCompactCount(trip.photoCount) }}</span>
          </div>
        </div>
      </div>

      <div v-else class="py-2">
        <el-empty description="暂无最近访问记录" :image-size="52" />
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { echarts } from '@/utils/echarts'
import { injectTheme } from '@/composables/useTheme'
import { thumbnailUrl } from '@/utils/mediaUrl'
import { formatCompactCount } from '@/utils/locationPresentation'
import { MapPin, Trophy, TrendingUp, Images, Globe2 } from 'lucide-vue-next'
import type { LocationStatistics, TimelineNode } from '@/types/location'

const ADMIN_SUFFIX_REGEX = /(省|市|自治区|特别行政区|回族自治区|壮族自治区|维吾尔自治区|自治州|地区|盟|县|区)$/

const props = withDefaults(defineProps<{
  globalStats: LocationStatistics | null
  currentLevel?: string
  topRegions: { name: string; count: number }[]
  regionCovers?: Record<string, string>
  recentTrips: TimelineNode[]
  rawTimelineData: any[]
}>(), {
  currentLevel: 'province',
  regionCovers: () => ({}),
})

const emit = defineEmits<{
  (e: 'select-region', name: string, count: number): void
  (e: 'hover-region', name: string | null): void
  (e: 'change-level', level: 'country' | 'province' | 'city' | 'district'): void
  (e: 'click-location', name: string, level?: string): void
}>()

const { isDarkMode, currentTheme } = injectTheme()
const isDark = isDarkMode

const failedRegionThumbs = reactive(new Set<string>())
const failedTripThumbs = reactive(new Set<string>())

const getRegionCover = (name: string): string => {
  const covers = props.regionCovers || {}
  if (covers[name]) return covers[name]
  const short = name.replace(ADMIN_SUFFIX_REGEX, '')
  if (covers[short]) return covers[short]
  return ''
}

const trendChartContainer = ref<HTMLElement | null>(null)
let trendChart: echarts.ECharts | null = null
const trendDimension = ref<'year' | 'month'>('year')
let resizeTimer: ReturnType<typeof setTimeout> | null = null

const explorationPercentage = computed(() =>
  Math.min(Math.round(((props.globalStats?.province_count || 0) / 34) * 100), 100),
)

const renderTrendChart = () => {
  if (!trendChartContainer.value || props.rawTimelineData.length === 0) return
  if (trendChart) trendChart.dispose()

  trendChart = echarts.init(trendChartContainer.value)

  const dataMap: Record<string, number> = {}
  props.rawTimelineData.forEach((item) => {
    const key = trendDimension.value === 'year'
      ? `${item.year}`
      : `${item.year}.${String(item.month).padStart(2, '0')}`
    dataMap[key] = (dataMap[key] || 0) + item.count
  })

  let keys = Object.keys(dataMap).sort()
  if (trendDimension.value === 'month' && keys.length > 12) {
    keys = keys.slice(-12)
  }

  const counts = keys.map(k => dataMap[k])
  const axisColor = isDark.value ? '#8b9bb0' : '#78716c'

  const option = {
    tooltip: {
      trigger: 'axis',
      padding: [6, 10],
      borderRadius: 10,
      backgroundColor: isDark.value ? 'rgba(15, 23, 42, 0.92)' : 'rgba(255, 254, 251, 0.95)',
      borderColor: isDark.value ? 'rgba(148, 163, 184, 0.22)' : 'rgba(28, 25, 23, 0.1)',
      textStyle: { color: isDark.value ? '#f1f5f9' : '#1c1917', fontSize: 12 },
      formatter: (items: any) => {
        const pt = Array.isArray(items) ? items[0] : items
        if (!pt) return ''
        return `<div style="font-weight:600">${pt.axisValue}</div><div>收录 <b>${Number(pt.value || 0).toLocaleString()}</b> 张</div>`
      },
    },
    grid: { left: 4, right: 8, top: 10, bottom: 18, containLabel: true },
    xAxis: {
      type: 'category',
      data: keys,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: axisColor, fontSize: 10, hideOverlap: true },
    },
    yAxis: {
      type: 'value',
      splitNumber: 3,
      splitLine: {
        lineStyle: {
          type: 'dashed',
          color: isDark.value ? 'rgba(148, 163, 184, 0.14)' : 'rgba(120, 113, 108, 0.14)',
        },
      },
      axisLabel: {
        color: axisColor,
        fontSize: 10,
        formatter: (val: number) => formatCompactCount(val),
      },
    },
    series: [{
      name: '照片数量',
      data: counts,
      type: 'line',
      smooth: 0.36,
      showSymbol: counts.length <= 8,
      symbol: 'circle',
      symbolSize: 5,
      lineStyle: { width: 2, color: currentTheme.value.primary },
      itemStyle: { color: currentTheme.value.primary },
      areaStyle: {
        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
          { offset: 0, color: `rgba(${currentTheme.value.rgb}, 0.28)` },
          { offset: 1, color: `rgba(${currentTheme.value.rgb}, 0.0)` },
        ]),
      },
    }],
  }

  trendChart.setOption(option)
}

watch(() => props.rawTimelineData, () => {
  nextTick(() => { renderTrendChart() })
}, { deep: true })

watch([isDark, currentTheme], () => {
  renderTrendChart()
}, { deep: true })

const handleResize = () => {
  if (resizeTimer) clearTimeout(resizeTimer)
  resizeTimer = setTimeout(() => { trendChart?.resize() }, 200)
}

onMounted(() => {
  window.addEventListener('resize', handleResize)
  if (props.rawTimelineData.length > 0) {
    nextTick(() => { renderTrendChart() })
  }
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  if (resizeTimer) clearTimeout(resizeTimer)
  trendChart?.dispose()
})
</script>

<style scoped>
.overview-cockpit {
  color: var(--location-text);
}

.overview-muted {
  color: var(--location-muted);
}

/* Unified Passport Stamp Card */
.passport-card {
  position: relative;
  overflow: hidden;
  padding: 14px;
  border-radius: 18px;
  border: 1px solid rgba(var(--theme-rgb), 0.22);
  background:
    radial-gradient(110% 90% at 100% 0%, rgba(var(--theme-rgb), 0.13), transparent 62%),
    var(--location-control);
  box-shadow: 0 6px 20px var(--location-shadow), inset 0 1px 0 rgba(255, 255, 255, 0.24);
}

.passport-kicker {
  font-size: 9.5px;
  font-weight: 700;
  letter-spacing: 0.14em;
  color: var(--theme-primary);
}

.passport-country-pill {
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 650;
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.12);
}

.passport-heading {
  font-family: var(--lm-font-display, "Songti SC", "SimSun", Georgia, serif);
  font-size: 18px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--location-text);
}

.passport-sub {
  font-size: 11.5px;
  color: var(--location-muted);
}
.passport-sub b {
  color: var(--location-text);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.progress-orbit {
  display: grid;
  width: 68px;
  height: 68px;
  place-items: center;
  border-radius: 999px;
  background: conic-gradient(var(--theme-primary) var(--progress), rgba(148, 163, 184, 0.18) 0);
}

.progress-orbit__inner {
  display: flex;
  width: 54px;
  height: 54px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  background: var(--location-panel);
}

.progress-orbit__inner strong {
  font-size: 15px;
  font-weight: 800;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}
.progress-orbit__inner strong small {
  font-size: 10px;
  font-weight: 600;
}
.progress-orbit__inner span {
  margin-top: 2px;
  font-size: 9px;
  color: var(--location-muted);
}

.passport-metrics {
  border-top: 1px dashed rgba(148, 163, 184, 0.26);
}

.metric-pill {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 7px 6px;
  border-radius: 12px;
  background: rgba(148, 163, 184, 0.07);
  border: 1px solid transparent;
  transition: all 160ms ease;
}

.metric-pill:hover {
  background: rgba(var(--theme-rgb), 0.08);
  border-color: rgba(var(--theme-rgb), 0.2);
}

.metric-pill.is-active {
  background: rgba(var(--theme-rgb), 0.12);
  border-color: rgba(var(--theme-rgb), 0.3);
}

.metric-value {
  font-family: var(--lm-font-display, "Songti SC", "SimSun", Georgia, serif);
  font-size: 19px;
  font-weight: 700;
  line-height: 1.05;
  font-variant-numeric: tabular-nums;
  color: var(--location-text);
}

.metric-pill.is-active .metric-value {
  color: var(--theme-primary);
}

.metric-label {
  margin-top: 2px;
  font-size: 10px;
  font-weight: 500;
  color: var(--location-muted);
}

/* Section Headings */
.section-heading {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  font-weight: 700;
  color: var(--location-text);
}

/* Ranking Rows with Cover Thumbnails */
.ranking-row {
  border: 1px solid transparent;
  transition: background-color 160ms ease, border-color 160ms ease, transform 160ms ease;
}

.ranking-row:hover {
  border-color: rgba(var(--theme-rgb), 0.22);
  background: rgba(var(--theme-rgb), 0.06);
  transform: translateX(2px);
}

.ranking-index {
  width: 20px;
  font-size: 11px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--location-muted);
  text-align: center;
}

.ranking-index.is-top {
  color: var(--theme-primary);
}

.ranking-thumb {
  width: 36px;
  height: 36px;
  background: rgba(148, 163, 184, 0.14);
  box-shadow: inset 0 0 0 1px rgba(148, 163, 184, 0.16);
}

.ranking-thumb-fallback {
  display: grid;
  width: 100%;
  height: 100%;
  place-items: center;
  color: var(--location-muted);
}

.ranking-bar-track {
  height: 4px;
  overflow: hidden;
  border-radius: 999px;
  background: rgba(148, 163, 184, 0.16);
}

/* Sparkline Trend Card */
.dimension-toggle {
  display: inline-flex;
  padding: 2px;
  border-radius: 999px;
  background: rgba(148, 163, 184, 0.14);
}
.dimension-toggle button {
  padding: 2px 9px;
  border-radius: 999px;
  color: var(--location-muted);
  font-size: 10.5px;
  font-weight: 600;
}
.dimension-toggle button.active {
  color: #fff;
  background: var(--theme-primary);
}

.chart-card {
  padding: 8px 6px 2px;
  border-radius: 16px;
  border: 1px solid rgba(var(--theme-rgb), 0.14);
  background: var(--location-control);
}

/* Recent Trips with Photo Thumbnails */
.recent-trip {
  border: 1px solid rgba(var(--theme-rgb), 0.12);
  background: var(--location-control);
  transition: border-color 160ms ease, transform 160ms ease;
}

.recent-trip:hover {
  border-color: rgba(var(--theme-rgb), 0.34);
  transform: translateY(-1px);
}

.trip-thumb {
  width: 40px;
  height: 40px;
  background: rgba(148, 163, 184, 0.14);
}

.trip-count-pill {
  padding: 3px 8px;
  border-radius: 999px;
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.12);
}

.animate-fade-in {
  animation: fadeIn 0.25s ease-out;
}
@keyframes fadeIn {
  from { opacity: 0; transform: translateY(4px); }
  to { opacity: 1; transform: translateY(0); }
}
</style>
