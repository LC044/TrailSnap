<template>
  <div class="region-details space-y-4 animate-fade-in">
    <!-- Hero Cover Header Card -->
    <div class="region-hero relative overflow-hidden rounded-2xl">
      <img
        v-if="heroCover && !heroFailed"
        :src="heroCover"
        :alt="selectedRegion"
        class="region-hero__img"
        @error="heroFailed = true"
      />
      <div v-else class="region-hero__fallback" />
      <div class="region-hero__scrim" aria-hidden="true" />

      <!-- Top Bar Inside Hero -->
      <div class="relative z-10 flex items-center justify-between p-3">
        <span class="region-hero__badge">
          {{ levelBadgeLabel }}
        </span>
        <button
          type="button"
          @click="emit('clear-selection')"
          class="region-hero__close flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium transition-colors"
          aria-label="返回全国概览"
        >
          <X class="w-3.5 h-3.5" />
          <span>概览</span>
        </button>
      </div>

      <!-- Bottom Title & Stats Inside Hero -->
      <div class="relative z-10 px-3.5 pb-3.5 pt-6">
        <h2 class="region-hero__title">{{ selectedRegion }}</h2>
        <div class="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-white/85 tabular-nums">
          <span><span>照片数量</span> <b>{{ selectedRegionCount.toLocaleString() }}</b> 张</span>
          <template v-if="regionFirstVisit">
            <span class="opacity-50">·</span>
            <span><span>首次点亮</span> <span>{{ regionFirstVisit }}</span></span>
          </template>
        </div>
      </div>
    </div>

    <!-- Primary Actions Up-Front (Drill-down + Open All Photos) -->
    <div class="grid gap-2" :class="canDrillDown && level !== 'country' ? 'grid-cols-2' : 'grid-cols-1'">
      <button
        v-if="canDrillDown"
        type="button"
        @click="handleDrillDown"
        class="region-btn-primary flex items-center justify-center gap-1.5 rounded-xl py-2.5 px-3 text-xs font-semibold text-white transition-all"
      >
        <span>进入{{ level === 'country' ? '中国省份' : level === 'province' ? '城市' : '区县' }}地图</span>
        <ChevronRight class="w-3.5 h-3.5" />
      </button>

      <button
        v-if="level !== 'country'"
        type="button"
        @click="emit('click-location', selectedRegion, undefined)"
        class="region-btn-secondary flex items-center justify-center gap-1.5 rounded-xl py-2.5 px-3 text-xs font-semibold transition-all"
      >
        <Images class="w-3.5 h-3.5 text-primary-500" />
        <span>查看全部照片</span>
      </button>
    </div>

    <!-- Time Span & AI Scene Tags -->
    <div v-if="regionTimeSpan || regionTags.length > 0" class="flex flex-wrap items-center gap-1.5">
      <span v-if="regionTimeSpan" class="region-meta-chip">
        <Calendar class="w-3 h-3 text-primary-500" />
        <span>{{ regionTimeSpan }}</span>
      </span>
      <span
        v-for="tag in regionTags"
        :key="tag.name"
        class="region-tag-chip"
      >
        #{{ tag.name }}
      </span>
    </div>

    <!-- Sub-Region Exploration Progress -->
    <div v-if="regionSubLevel && regionTotalCount > 0" class="region-progress-card p-3.5 rounded-2xl">
      <div class="flex justify-between items-baseline mb-2">
        <div>
          <div class="text-xs font-bold">{{ selectedRegion }}探索进度</div>
          <div class="text-[11px] opacity-70 mt-0.5 tabular-nums">
            已点亮 {{ regionExploredCount }} / {{ regionTotalCount }} 个{{ regionSubLevel === 'city' ? '城市' : '区县' }}
          </div>
        </div>
        <div class="text-base font-extrabold text-primary-600 dark:text-primary-400 tabular-nums">
          {{ Math.round((regionExploredCount / regionTotalCount) * 100) }}%
        </div>
      </div>
      <div class="h-1.5 w-full bg-gray-200/80 dark:bg-gray-700/80 rounded-full overflow-hidden">
        <div
          class="h-full rounded-full transition-all duration-700"
          :style="{
            width: `${Math.round((regionExploredCount / regionTotalCount) * 100)}%`,
            backgroundColor: currentTheme.primary,
          }"
        />
      </div>
    </div>

    <!-- Featured Photo Contact Sheet -->
    <div v-if="regionPhotos.length > 0" class="space-y-2">
      <div class="flex items-center justify-between">
        <h3 class="section-title">精选光影</h3>
        <button
          v-if="level !== 'country'"
          type="button"
          @click="emit('click-location', selectedRegion, undefined)"
          class="text-xs font-medium text-primary-500 hover:underline flex items-center gap-0.5"
        >
          <span>全部</span>
          <ChevronRight class="w-3.5 h-3.5" />
        </button>
      </div>
      <div class="region-photo-grid">
        <div
          v-for="(photo, index) in regionPhotos"
          :key="photo.id"
          class="region-photo group relative overflow-hidden"
          :class="{ 'region-photo--lead': index === 0 }"
        >
          <el-image
            :src="photo.thumbnail || photo.url"
            :preview-src-list="regionPhotos.map(p => p.url)"
            :initial-index="index"
            fit="cover"
            preview-teleported
            lazy
            class="w-full h-full transition-transform duration-500 group-hover:scale-105 cursor-pointer"
          />
        </div>
      </div>
    </div>

    <!-- Sub-Region Top Check-ins -->
    <div v-if="regionSubLevel && regionTopSubRegions.length > 0" class="space-y-2">
      <h3 class="section-title flex items-center gap-1.5">
        <Trophy class="w-3.5 h-3.5 text-amber-500" />
        <span>辖区打卡排行</span>
      </h3>
      <div class="space-y-2">
        <div
          v-for="(item, index) in regionTopSubRegions"
          :key="item.name"
          class="sub-ranking-row flex items-center gap-2.5 cursor-pointer group rounded-xl p-1.5"
          @click="emit('click-location', item.name, regionSubLevel)"
        >
          <span class="ranking-index shrink-0" :class="{ 'is-top': index < 3 }">
            {{ String(index + 1).padStart(2, '0') }}
          </span>
          <div class="flex-1 min-w-0">
            <div class="flex justify-between text-xs mb-1">
              <span class="font-medium truncate group-hover:text-primary-500 transition-colors">{{ item.name }}</span>
              <span class="opacity-70 tabular-nums">{{ item.count.toLocaleString() }} 张</span>
            </div>
            <div class="ranking-bar-track">
              <div
                class="h-full rounded-full transition-all duration-700"
                :style="{
                  width: `${Math.max(6, (item.count / Math.max(regionTopSubRegions[0].count, 1)) * 100)}%`,
                  backgroundColor: currentTheme.primary,
                }"
              />
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Recent Visits with Thumbnails -->
    <div v-if="regionSubLevel && regionRecentVisits.length > 0" class="space-y-2">
      <h3 class="section-title flex items-center gap-1.5">
        <MapPin class="w-3.5 h-3.5 text-primary-500" />
        <span>最近去过</span>
      </h3>
      <div class="space-y-1.5">
        <div
          v-for="(trip, index) in regionRecentVisits"
          :key="`${trip.locationName}-${index}`"
          class="recent-visit-card flex items-center gap-2.5 p-2 rounded-xl cursor-pointer group"
          @click="emit('click-location', trip.locationName, trip.level)"
        >
          <div class="visit-thumb shrink-0 overflow-hidden rounded-lg">
            <img
              v-if="trip.coverId && !failedThumbs.has(trip.coverId)"
              :src="thumbnailUrl(trip.coverId, 'small')"
              :alt="trip.locationName"
              loading="lazy"
              decoding="async"
              class="h-full w-full object-cover"
              @error="failedThumbs.add(trip.coverId)"
            />
            <div v-else class="visit-thumb-fallback">
              <Images class="h-3.5 w-3.5 opacity-60" />
            </div>
          </div>
          <div class="min-w-0 flex-1">
            <div class="text-xs font-semibold truncate group-hover:text-primary-500 transition-colors">
              {{ trip.locationName }}
            </div>
            <div class="text-[11px] opacity-65 tabular-nums mt-0.5">{{ trip.startDate }}</div>
          </div>
          <span class="visit-count-pill tabular-nums">
            {{ formatCompactCount(trip.photoCount) }}
          </span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { injectTheme } from '@/composables/useTheme'
import { thumbnailUrl } from '@/utils/mediaUrl'
import { formatCompactCount } from '@/utils/locationPresentation'
import { MapPin, X, ChevronRight, Trophy, Images, Calendar } from 'lucide-vue-next'
import type { AlbumImage } from '@/types/album'
import type { TimelineNode } from '@/types/location'

const props = withDefaults(defineProps<{
  level: string
  selectedRegion: string
  selectedRegionCount: number
  regionCoverUrl?: string
  regionPhotos: AlbumImage[]
  regionTimeSpan: string
  regionFirstVisit: string
  regionTags: { name: string; count: number }[]
  regionSubLevel: string
  regionExploredCount: number
  regionTotalCount: number
  regionTopSubRegions: { name: string; count: number }[]
  regionRecentVisits: TimelineNode[]
}>(), {
  regionCoverUrl: '',
})

const emit = defineEmits<{
  (e: 'clear-selection'): void
  (e: 'click-location', name: string, level?: string): void
  (e: 'change-level', level: string, viewState: { zoom: number; center: number[]; parentRegion?: string }): void
}>()

const { currentTheme } = injectTheme()
const heroFailed = ref(false)
const failedThumbs = reactive(new Set<string>())

watch(() => props.selectedRegion, () => {
  heroFailed.value = false
})

const heroCover = computed(() => {
  const lead = props.regionPhotos[0]
  return lead?.thumbnail || lead?.url || props.regionCoverUrl || ''
})

const canDrillDown = computed(() =>
  (props.level === 'country' && props.selectedRegion === '中国') ||
  props.level === 'province' ||
  props.level === 'city',
)

const handleDrillDown = () => {
  if (props.level === 'country') {
    emit('change-level', 'province', { zoom: 1.28, center: [104.5, 35.6] })
    return
  }
  emit('change-level', props.level === 'province' ? 'city' : 'district', {
    zoom: 0.92,
    center: [],
    parentRegion: props.selectedRegion,
  })
}

const levelBadgeLabel = computed(() => {
  const map: Record<string, string> = {
    country: '国家 / 地区',
    province: '省级图鉴',
    city: '城市图鉴',
    district: '区县图鉴',
    scene: '景区图鉴',
  }
  return map[props.level] || '区域图鉴'
})
</script>

<style scoped>
.region-hero {
  min-height: 138px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  border: 1px solid rgba(var(--theme-rgb), 0.22);
  box-shadow: 0 10px 26px var(--location-shadow);
}

.region-hero__img,
.region-hero__fallback {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.region-hero__fallback {
  background: linear-gradient(135deg, var(--theme-primary), #1e293b);
}

.region-hero__scrim {
  position: absolute;
  inset: 0;
  background: linear-gradient(
    to bottom,
    rgba(9, 12, 18, 0.34) 0%,
    rgba(9, 12, 18, 0.18) 38%,
    rgba(9, 12, 18, 0.78) 100%
  );
}

.region-hero__badge {
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 600;
  color: #ffffff;
  background: rgba(255, 255, 255, 0.2);
  border: 1px solid rgba(255, 255, 255, 0.24);
  -webkit-backdrop-filter: blur(8px);
  backdrop-filter: blur(8px);
}

.region-hero__close {
  color: #ffffff;
  background: rgba(15, 23, 42, 0.45);
  border: 1px solid rgba(255, 255, 255, 0.22);
  -webkit-backdrop-filter: blur(8px);
  backdrop-filter: blur(8px);
}
.region-hero__close:hover {
  background: rgba(15, 23, 42, 0.72);
}

.region-hero__title {
  font-family: var(--lm-font-display, "Songti SC", "SimSun", Georgia, serif);
  font-size: 23px;
  font-weight: 700;
  line-height: 1.15;
  letter-spacing: -0.02em;
  color: #ffffff;
  text-shadow: 0 2px 10px rgba(0, 0, 0, 0.35);
}

/* Up-Front Action Buttons */
.region-btn-primary {
  background: var(--theme-primary);
  box-shadow: 0 6px 16px -4px rgba(var(--theme-rgb), 0.6);
}
.region-btn-primary:hover {
  filter: brightness(1.07);
  transform: translateY(-0.5px);
}

.region-btn-secondary {
  color: var(--location-text);
  background: var(--location-control);
  border: 1px solid rgba(var(--theme-rgb), 0.22);
}
.region-btn-secondary:hover {
  border-color: rgba(var(--theme-rgb), 0.45);
  background: rgba(var(--theme-rgb), 0.08);
}

.region-meta-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 500;
  color: var(--location-muted);
  background: var(--location-control);
  border: 1px solid rgba(148, 163, 184, 0.18);
}

.region-tag-chip {
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.1);
}

.region-progress-card {
  background:
    radial-gradient(120% 90% at 100% 0%, rgba(var(--theme-rgb), 0.12), transparent 65%),
    var(--location-control);
  border: 1px solid rgba(var(--theme-rgb), 0.18);
}

.section-title {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--location-text);
}

.region-photo-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  grid-auto-rows: 74px;
  gap: 6px;
}

.region-photo {
  border-radius: 12px;
  border: 1px solid rgba(var(--theme-rgb), 0.14);
}

.region-photo--lead {
  grid-column: span 2;
  grid-row: span 2;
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

.ranking-bar-track {
  height: 4px;
  overflow: hidden;
  border-radius: 999px;
  background: rgba(148, 163, 184, 0.16);
}

.sub-ranking-row:hover {
  background: rgba(var(--theme-rgb), 0.06);
}

.recent-visit-card {
  border: 1px solid rgba(var(--theme-rgb), 0.12);
  background: var(--location-control);
  transition: border-color 160ms ease;
}
.recent-visit-card:hover {
  border-color: rgba(var(--theme-rgb), 0.34);
}

.visit-thumb {
  width: 36px;
  height: 36px;
  background: rgba(148, 163, 184, 0.14);
}
.visit-thumb-fallback {
  display: grid;
  width: 100%;
  height: 100%;
  place-items: center;
  color: var(--location-muted);
}

.visit-count-pill {
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.12);
}

.animate-fade-in {
  animation: fadeIn 0.24s ease-out;
}
@keyframes fadeIn {
  from { opacity: 0; transform: translateY(4px); }
  to { opacity: 1; transform: translateY(0); }
}
</style>
