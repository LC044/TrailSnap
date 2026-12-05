<template>
  <section
    class="odyssey-hero-shell relative"
    aria-label="行旅票夹总览"
  >
    <div
      class="odyssey-hero hero-punch-mask relative overflow-hidden rounded-[24px] border border-gray-200/80 bg-white/92 backdrop-blur-xl transition-colors duration-300 dark:border-white/[0.08] dark:bg-[#151a23]/92"
    >
      <!-- Ambient Aurora & Coordinate Grid Backdrop (Clean, zero collision with top-right button) -->
      <div class="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
        <div class="odyssey-grid-bg absolute inset-0 opacity-[0.32] dark:opacity-[0.16]" />
        <div
          class="absolute -left-16 -top-20 h-60 w-60 rounded-full blur-3xl transition-opacity duration-500"
          :style="{ background: 'radial-gradient(circle, rgba(var(--theme-rgb), 0.18) 0%, transparent 70%)' }"
        />
        <div
          class="absolute -bottom-24 right-8 h-56 w-56 rounded-full blur-3xl"
          style="background: radial-gradient(circle, rgba(56, 189, 248, 0.1) 0%, transparent 72%)"
        />
      </div>

      <div class="relative z-10 p-4 sm:p-5 md:px-6 md:py-5">
        <!-- Top Editorial Row -->
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div class="min-w-0 flex-1">
            <div class="flex flex-wrap items-center gap-2">
              <span
                class="inline-flex items-center gap-1.5 rounded-full bg-primary-50 px-2.5 py-0.5 text-[11px] font-semibold text-primary-600 dark:bg-primary-900/20 dark:text-primary-400"
              >
                <Compass class="h-3 w-3" />
                {{ selectedYear ? `${selectedYear === 'unknown' ? '待补日期' : selectedYear + ' 年'}出行汇总` : '票夹汇总' }}
              </span>
              <span
                v-if="metrics.topCity"
                class="hidden sm:inline-flex items-center gap-1 rounded-full bg-gray-100/90 px-2.5 py-0.5 text-[11px] text-gray-600 dark:bg-white/[0.06] dark:text-gray-300"
              >
                <MapPin class="h-3 w-3 text-primary-500" />
                常去：{{ metrics.topCity }}
              </span>
            </div>

            <p class="mt-2 text-xs sm:text-sm leading-relaxed text-gray-600 dark:text-gray-300">
              <template v-if="tickets.length">
                共收录
                <strong class="font-semibold text-gray-900 dark:text-white">{{ formatNum(metrics.totalCount) }}</strong>
                张票据，走过
                <strong class="font-semibold text-gray-900 dark:text-white">{{ formatNum(metrics.cityCount) }}</strong>
                座城市 ·
                <span class="font-medium text-primary-600 dark:text-primary-400">{{ poeticScale }}</span>
              </template>
              <template v-else>
                记录每一次出发与抵达的车票和机票。
              </template>
            </p>
          </div>

          <!-- Right Quick Portal to Statistics -->
          <button
            type="button"
            class="group inline-flex shrink-0 items-center gap-2 rounded-full border border-gray-200/90 bg-white/90 px-3.5 py-1.5 text-xs font-medium text-gray-700 shadow-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-primary-500/50 hover:text-primary-600 active:scale-95 dark:border-white/10 dark:bg-white/[0.06] dark:text-gray-200 dark:hover:text-primary-400"
            @click="emit('openStatistics')"
          >
            <BarChart3 class="h-3.5 w-3.5 text-primary-500 transition-transform duration-200 group-hover:scale-110" />
            <span>出行统计</span>
            <ArrowUpRight class="h-3.5 w-3.5 opacity-60 transition-transform duration-200 group-hover:translate-x-0.5 group-hover:-translate-y-0.5" />
          </button>
        </div>

        <!-- 4-Column Odometer Telemetry Grid -->
        <div
          class="mt-4 grid grid-cols-2 md:grid-cols-4 gap-y-3 gap-x-2 rounded-2xl border border-gray-100 bg-gray-50/75 p-3 sm:p-4 dark:border-white/[0.06] dark:bg-black/20"
        >
          <!-- 1. Total Mileage -->
          <div class="min-w-0 px-1 sm:px-2">
            <div class="flex items-center gap-1.5 text-[11px] sm:text-xs text-gray-500 dark:text-gray-400">
              <Route class="h-3.5 w-3.5 shrink-0 text-sky-500" />
              <span class="truncate">累计里程</span>
            </div>
            <div class="mt-1 flex items-baseline gap-1 min-w-0">
              <span class="truncate font-mono text-lg sm:text-2xl md:text-[26px] font-bold tracking-tight text-gray-900 dark:text-white">
                {{ formatNum(animatedDistance) }}
              </span>
              <span class="shrink-0 text-[10px] sm:text-xs font-medium text-gray-400 dark:text-gray-500">km</span>
            </div>
            <div class="mt-1 truncate text-[11px] text-gray-400 dark:text-gray-500" :title="metrics.longestLabel">
              {{ metrics.longestLabel || '暂无里程记录' }}
            </div>
          </div>

          <!-- 2. Ticket Count + Integrated Transport Spectrum -->
          <div class="min-w-0 border-l border-gray-200/70 pl-3 sm:pl-4 dark:border-white/[0.07]">
            <div class="flex items-center justify-between gap-1 text-[11px] sm:text-xs text-gray-500 dark:text-gray-400">
              <span class="inline-flex items-center gap-1.5 min-w-0">
                <Ticket class="h-3.5 w-3.5 shrink-0 text-primary-500" />
                <span class="truncate">票据数量</span>
              </span>
              <!-- Mini Spectrum Bar -->
              <span
                v-if="metrics.totalCount > 0"
                class="hidden sm:flex h-1.5 w-14 shrink-0 overflow-hidden rounded-full bg-gray-200/80 dark:bg-white/10"
                aria-hidden="true"
              >
                <i
                  v-if="metrics.highspeedCount"
                  class="h-full bg-sky-500"
                  :style="{ width: `${(metrics.highspeedCount / metrics.totalCount) * 100}%` }"
                />
                <i
                  v-if="metrics.classicCount"
                  class="h-full bg-emerald-500"
                  :style="{ width: `${(metrics.classicCount / metrics.totalCount) * 100}%` }"
                />
                <i
                  v-if="metrics.flightCount"
                  class="h-full bg-indigo-500"
                  :style="{ width: `${(metrics.flightCount / metrics.totalCount) * 100}%` }"
                />
              </span>
            </div>
            <div class="mt-1 flex items-baseline gap-1 min-w-0">
              <span class="truncate font-mono text-lg sm:text-2xl md:text-[26px] font-bold tracking-tight text-gray-900 dark:text-white">
                {{ formatNum(animatedCount) }}
              </span>
              <span class="shrink-0 text-[10px] sm:text-xs font-medium text-gray-400 dark:text-gray-500">张</span>
            </div>
            <div class="mt-1 truncate text-[11px] text-gray-400 dark:text-gray-500">
              高铁 {{ metrics.highspeedCount }} · 普速 {{ metrics.classicCount }} · 机票 {{ metrics.flightCount }}
            </div>
          </div>

          <!-- 3. Cities Reached -->
          <div class="min-w-0 border-t border-gray-200/60 pt-2.5 md:border-t-0 md:border-l md:pt-0 md:pl-4 px-1 sm:px-2 dark:border-white/[0.07]">
            <div class="flex items-center gap-1.5 text-[11px] sm:text-xs text-gray-500 dark:text-gray-400">
              <Compass class="h-3.5 w-3.5 shrink-0 text-emerald-500" />
              <span class="truncate">到访城市</span>
            </div>
            <div class="mt-1 flex items-baseline gap-1 min-w-0">
              <span class="truncate font-mono text-lg sm:text-2xl md:text-[26px] font-bold tracking-tight text-gray-900 dark:text-white">
                {{ formatNum(animatedCities) }}
              </span>
              <span class="shrink-0 text-[10px] sm:text-xs font-medium text-gray-400 dark:text-gray-500">座</span>
            </div>
            <div class="mt-1 truncate text-[11px] text-gray-400 dark:text-gray-500">
              {{ metrics.linkedCount ? `已关联 ${metrics.linkedCount} 张至相册/回忆` : '可关联相册与回忆' }}
            </div>
          </div>

          <!-- 4. Hours in Transit -->
          <div class="min-w-0 border-l border-t border-gray-200/60 pt-2.5 pl-3 sm:pl-4 md:border-t-0 md:pt-0 dark:border-white/[0.07]">
            <div class="flex items-center gap-1.5 text-[11px] sm:text-xs text-gray-500 dark:text-gray-400">
              <Clock class="h-3.5 w-3.5 shrink-0 text-amber-500" />
              <span class="truncate">乘坐时长</span>
            </div>
            <div class="mt-1 flex items-baseline gap-1 min-w-0">
              <span class="truncate font-mono text-lg sm:text-2xl md:text-[26px] font-bold tracking-tight text-gray-900 dark:text-white">
                {{ formatNum(animatedHours) }}
              </span>
              <span class="shrink-0 text-[10px] sm:text-xs font-medium text-gray-400 dark:text-gray-500">小时</span>
            </div>
            <div class="mt-1 truncate text-[11px] text-gray-400 dark:text-gray-500">
              {{ metrics.totalSpend > 0 ? `累计票价 ¥${formatNum(Math.round(metrics.totalSpend))}` : '暂无票价记录' }}
            </div>
          </div>
        </div>

        <!-- ================= FULL-WIDTH ADAPTIVE YEAR TIMELINE ================= -->
        <div v-if="yearBuckets.length > 1" class="mt-3.5 min-w-0">
          <div class="flex items-center gap-1.5 min-w-0">
            <!-- Pinned Left: "All Years" Reset Pill (never scrolls out of reach!) -->
            <button
              type="button"
              role="tab"
              :aria-selected="!selectedYear"
              class="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-full px-3 text-xs font-medium transition-all duration-200"
              :class="
                !selectedYear
                  ? 'bg-gray-900 text-white shadow-sm dark:bg-white dark:text-gray-900'
                  : 'bg-gray-100/90 text-gray-600 hover:bg-gray-200/80 dark:bg-white/[0.06] dark:text-gray-300 dark:hover:bg-white/[0.12]'
              "
              @click="selectYear('')"
            >
              <span>全部年份</span>
              <span class="font-mono text-[10px] opacity-75">{{ tickets.length }}</span>
            </button>

            <!-- Scrollable Middle Track with Dynamic Edge Feathering & Wheel Pan -->
            <div
              ref="yearScrollRef"
              class="ts-scrollbar-hidden flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto py-0.5 scroll-smooth"
              :class="scrollMaskClass"
              role="tablist"
              aria-label="按年份快速浏览"
              @scroll.passive="updateScrollState"
              @wheel="onYearWheel"
            >
              <button
                v-for="bucket in yearBuckets"
                :key="bucket.year"
                :data-year-pill="bucket.year"
                type="button"
                role="tab"
                :aria-selected="selectedYear === bucket.year"
                class="group inline-flex h-7 shrink-0 items-center gap-1.5 rounded-full px-2.5 text-xs font-medium transition-all duration-200"
                :class="
                  selectedYear === bucket.year
                    ? 'bg-primary-600 text-white shadow-sm'
                    : 'bg-gray-100/90 text-gray-600 hover:bg-gray-200/80 dark:bg-white/[0.06] dark:text-gray-300 dark:hover:bg-white/[0.12]'
                "
                :title="bucket.isFuture ? `${bucket.label}年（未来待启程票据 ${bucket.count} 张）` : `${bucket.label}年（${bucket.count} 张）`"
                @click="selectYear(selectedYear === bucket.year ? '' : bucket.year)"
              >
                <!-- Mini Density Bar -->
                <span class="flex h-3.5 w-1 items-end overflow-hidden rounded-full bg-black/10 dark:bg-white/15" aria-hidden="true">
                  <span
                    class="w-full rounded-full transition-all duration-300"
                    :class="selectedYear === bucket.year ? 'bg-white' : 'bg-primary-500'"
                    :style="{ height: `${Math.max(22, Math.round((bucket.count / maxYearCount) * 100))}%` }"
                  />
                </span>
                <span class="font-mono">{{ bucket.label }}</span>
                <span
                  v-if="bucket.isFuture"
                  class="h-1.5 w-1.5 rounded-full bg-amber-400"
                  aria-label="待启程"
                />
                <span class="font-mono text-[10px] opacity-70">{{ bucket.count }}</span>
              </button>
            </div>

            <!-- Pinned Right Controls: Step Chevrons + Expand All Years Matrix Toggle -->
            <div
              v-if="hasYearOverflow || yearBuckets.length > 6"
              class="flex shrink-0 items-center gap-1 pl-0.5"
            >
              <div
                v-if="hasYearOverflow && !yearMatrixOpen"
                class="hidden sm:inline-flex items-center rounded-full border border-gray-200/80 bg-white/85 p-0.5 dark:border-white/10 dark:bg-white/[0.05]"
              >
                <button
                  type="button"
                  class="flex h-6 w-6 items-center justify-center rounded-full text-gray-500 transition-colors hover:bg-gray-100 hover:text-gray-900 disabled:opacity-30 dark:text-gray-400 dark:hover:bg-white/10 dark:hover:text-white"
                  aria-label="向左滚动年份"
                  :disabled="!canScrollLeft"
                  @click="scrollYearsBy(-260)"
                >
                  <ChevronLeft class="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  class="flex h-6 w-6 items-center justify-center rounded-full text-gray-500 transition-colors hover:bg-gray-100 hover:text-gray-900 disabled:opacity-30 dark:text-gray-400 dark:hover:bg-white/10 dark:hover:text-white"
                  aria-label="向右滚动年份"
                  :disabled="!canScrollRight"
                  @click="scrollYearsBy(260)"
                >
                  <ChevronRight class="h-3.5 w-3.5" />
                </button>
              </div>

              <button
                v-if="yearBuckets.length > 6"
                type="button"
                class="inline-flex h-7 items-center gap-1 rounded-full border border-gray-200/85 bg-white/90 px-2.5 text-[11px] font-medium text-gray-600 transition-all hover:border-primary-500/45 hover:text-primary-600 dark:border-white/10 dark:bg-white/[0.06] dark:text-gray-300 dark:hover:text-primary-400"
                :aria-expanded="yearMatrixOpen"
                @click="yearMatrixOpen = !yearMatrixOpen"
              >
                <CalendarRange class="h-3 w-3" />
                <span class="hidden sm:inline">{{ yearMatrixOpen ? '收起' : `${yearBuckets.length}年` }}</span>
                <ChevronDown
                  class="h-3 w-3 transition-transform duration-200"
                  :class="yearMatrixOpen && 'rotate-180'"
                />
              </button>
            </div>
          </div>

          <!-- Expandable Multi-Row Year Histogram Matrix (All Years at a Glance!) -->
          <Transition name="fade-slide">
            <div
              v-if="yearMatrixOpen"
              class="mt-3 rounded-2xl border border-gray-200/75 bg-gray-50/85 p-3 dark:border-white/[0.07] dark:bg-black/25"
            >
              <div class="mb-2 flex items-center justify-between text-[11px] text-gray-400 dark:text-gray-500">
                <span>全部年份（共 {{ yearBuckets.length }} 个年份）</span>
                <button
                  v-if="selectedYear"
                  type="button"
                  class="font-medium text-primary-600 hover:underline dark:text-primary-400"
                  @click="selectYear('')"
                >
                  查看全部
                </button>
              </div>

              <div class="grid grid-cols-3 gap-1.5 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8">
                <button
                  v-for="bucket in yearBuckets"
                  :key="`matrix-${bucket.year}`"
                  type="button"
                  class="group flex flex-col justify-between rounded-xl border px-2.5 py-2 text-left transition-all"
                  :class="
                    selectedYear === bucket.year
                      ? 'border-primary-500 bg-primary-50/90 text-primary-700 shadow-sm dark:border-primary-500 dark:bg-primary-900/30 dark:text-primary-300'
                      : 'border-gray-200/70 bg-white/90 text-gray-700 hover:border-primary-500/40 dark:border-white/[0.06] dark:bg-[#19202c] dark:text-gray-200'
                  "
                  @click="
                    selectYear(selectedYear === bucket.year ? '' : bucket.year);
                    yearMatrixOpen = false;
                  "
                >
                  <div class="flex items-center justify-between gap-1">
                    <span class="font-mono text-xs font-bold">{{ bucket.label }}</span>
                    <span class="font-mono text-[10px] text-gray-400 dark:text-gray-500">
                      {{ bucket.count }}张
                    </span>
                  </div>
                  <div class="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-gray-200/80 dark:bg-white/10">
                    <div
                      class="h-full rounded-full bg-primary-500 transition-all duration-300"
                      :style="{ width: `${Math.max(8, Math.round((bucket.count / maxYearCount) * 100))}%` }"
                    />
                  </div>
                </button>
              </div>
            </div>
          </Transition>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import {
  computed,
  ref,
  shallowRef,
  watch,
  nextTick,
  onMounted,
  onBeforeUnmount,
} from "vue";
import { useMediaQuery } from "@vueuse/core";
import {
  Compass,
  MapPin,
  BarChart3,
  ArrowUpRight,
  Route,
  Ticket,
  Clock,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  CalendarRange,
} from "lucide-vue-next";
import type { WalletTicket } from "@/types/ticketWallet";
import { normalizeTicketCity, transportKind } from "@/utils/ticketStatistics";
import { ticketStatisticsApi } from "@/api/ticketStatistics";

const props = defineProps<{
  tickets: WalletTicket[];
  statsMap: Record<string, { distance_km: number; duration_minutes: number }>;
  selectedYear: string;
}>();

const emit = defineEmits<{
  "update:selectedYear": [year: string];
  openStatistics: [];
}>();

const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
const currentRealYear = new Date().getFullYear();

// Load cached station-to-prefecture-city dictionary so city count matches /statistics!
const stationCityMap = shallowRef<ReadonlyMap<string, string>>(new Map());
let disposed = false;

const yearScrollRef = ref<HTMLElement | null>(null);
const canScrollLeft = ref(false);
const canScrollRight = ref(false);
const yearMatrixOpen = ref(false);
let scrollResizeObserver: ResizeObserver | null = null;

const hasYearOverflow = computed(
  () => canScrollLeft.value || canScrollRight.value,
);

const scrollMaskClass = computed(() => {
  if (canScrollLeft.value && canScrollRight.value) return "year-mask-both";
  if (canScrollLeft.value) return "year-mask-left";
  if (canScrollRight.value) return "year-mask-right";
  return "";
});

function updateScrollState() {
  const el = yearScrollRef.value;
  if (!el) {
    canScrollLeft.value = false;
    canScrollRight.value = false;
    return;
  }
  canScrollLeft.value = el.scrollLeft > 4;
  canScrollRight.value = el.scrollLeft + el.clientWidth < el.scrollWidth - 4;
}

function scrollYearsBy(delta: number) {
  yearScrollRef.value?.scrollBy({
    left: delta,
    behavior: reducedMotion.value ? "auto" : "smooth",
  });
}

function onYearWheel(e: WheelEvent) {
  const el = yearScrollRef.value;
  if (!el || el.scrollWidth <= el.clientWidth) return;
  if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
    e.preventDefault();
    el.scrollLeft += e.deltaY;
    updateScrollState();
  }
}

function selectYear(year: string) {
  emit("update:selectedYear", year);
}

watch(
  () => props.selectedYear,
  async (yr) => {
    await nextTick();
    updateScrollState();
    if (!yr || !yearScrollRef.value) return;
    const target = yearScrollRef.value.querySelector<HTMLElement>(
      `[data-year-pill="${CSS.escape(yr)}"]`,
    );
    target?.scrollIntoView({
      behavior: reducedMotion.value ? "auto" : "smooth",
      inline: "center",
      block: "nearest",
    });
  },
);

const yearBuckets = computed(() => {
  const counts = new Map<string, number>();
  for (const t of props.tickets) {
    const year = t.date_time?.slice(0, 4);
    const key = year && /^\d{4}$/.test(year) ? year : "unknown";
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  return [...counts.entries()]
    .sort(([a], [b]) => {
      if (a === "unknown") return 1;
      if (b === "unknown") return -1;
      return b.localeCompare(a);
    })
    .map(([year, count]) => ({
      year,
      label: year === "unknown" ? "待补日期" : year,
      count,
      isFuture: year !== "unknown" && Number(year) > currentRealYear + 1,
    }));
});

watch(
  () => yearBuckets.value.length,
  async () => {
    await nextTick();
    updateScrollState();
  },
);

const maxYearCount = computed(() =>
  Math.max(1, ...yearBuckets.value.map((b) => b.count)),
);

const scopedTickets = computed(() => {
  if (!props.selectedYear) return props.tickets;
  if (props.selectedYear === "unknown") {
    return props.tickets.filter(
      (t) => !t.date_time || !/^\d{4}$/.test(t.date_time.slice(0, 4)),
    );
  }
  return props.tickets.filter(
    (t) => t.date_time?.slice(0, 4) === props.selectedYear,
  );
});

const metrics = computed(() => {
  let distance = 0;
  let durationMinutes = 0;
  let totalSpend = 0;
  let highspeedCount = 0;
  let classicCount = 0;
  let flightCount = 0;
  let linkedCount = 0;
  let longestKm = 0;
  let longestLabel = "";

  const cities = new Map<string, number>();
  const sMap = stationCityMap.value;

  for (const item of scopedTickets.value) {
    const stat = props.statsMap[item.key];
    const km = Math.max(0, Number(item.distance || stat?.distance_km || 0));
    const mins = Math.max(
      0,
      Number(item.duration || stat?.duration_minutes || 0),
    );
    distance += km;
    durationMinutes += mins;
    if (item.price && item.price > 0) totalSpend += Number(item.price);

    if (km > longestKm && item.from && item.to) {
      longestKm = km;
      longestLabel = `最远 ${item.from} → ${item.to}`;
    }

    const kind = transportKind(item);
    if (kind === "flight") flightCount++;
    else if (kind === "highspeed") highspeedCount++;
    else classicCount++;

    if (item.albums?.length || item.memories?.length) linkedCount++;

    const fromRaw = item.from?.trim() || "";
    const toRaw = item.to?.trim() || "";
    if (fromRaw && toRaw && fromRaw !== toRaw) {
      const c1 = normalizeTicketCity(fromRaw, sMap);
      const c2 = normalizeTicketCity(toRaw, sMap);
      if (c1) cities.set(c1, (cities.get(c1) || 0) + 1);
      if (c2 && c2 !== c1) cities.set(c2, (cities.get(c2) || 0) + 1);
    }
  }

  let topCity = "";
  let topCityCount = 0;
  for (const [city, cnt] of cities.entries()) {
    if (cnt > topCityCount) {
      topCityCount = cnt;
      topCity = city;
    }
  }

  return {
    totalCount: scopedTickets.value.length,
    distance: Math.round(distance),
    hours: Math.round((durationMinutes / 60) * 10) / 10,
    cityCount: cities.size,
    topCity,
    totalSpend,
    highspeedCount,
    classicCount,
    flightCount,
    linkedCount,
    longestLabel,
  };
});

const poeticScale = computed(() => {
  const km = metrics.value.distance;
  if (km >= 384400) return `相当于地月距离的 ${(km / 384400).toFixed(2)} 倍`;
  if (km >= 40075) return `相当于绕地球赤道 ${(km / 40075).toFixed(2)} 圈`;
  if (km >= 8000) return `约绕地球赤道 ${(km / 40075).toFixed(2)} 圈`;
  if (km >= 1318) return `约等于 ${(km / 1318).toFixed(1)} 趟京沪高铁`;
  if (km > 0) return `累计 ${km.toLocaleString("zh-CN")} 公里`;
  return "记录每一次出发与抵达";
});

// Smooth odometer number tweening
const animatedDistance = ref(0);
const animatedCount = ref(0);
const animatedCities = ref(0);
const animatedHours = ref(0);

let rafId = 0;
function animateMetrics() {
  cancelAnimationFrame(rafId);
  const targetDist = metrics.value.distance;
  const targetCnt = metrics.value.totalCount;
  const targetCities = metrics.value.cityCount;
  const targetHrs = metrics.value.hours;

  if (reducedMotion.value) {
    animatedDistance.value = targetDist;
    animatedCount.value = targetCnt;
    animatedCities.value = targetCities;
    animatedHours.value = targetHrs;
    return;
  }

  const startDist = animatedDistance.value;
  const startCnt = animatedCount.value;
  const startCities = animatedCities.value;
  const startHrs = animatedHours.value;
  const startTime = performance.now();
  const duration = 520;

  const tick = (now: number) => {
    const progress = Math.min(1, (now - startTime) / duration);
    const eased = 1 - Math.pow(1 - progress, 3);
    animatedDistance.value = Math.round(
      startDist + (targetDist - startDist) * eased,
    );
    animatedCount.value = Math.round(startCnt + (targetCnt - startCnt) * eased);
    animatedCities.value = Math.round(
      startCities + (targetCities - startCities) * eased,
    );
    animatedHours.value =
      Math.round((startHrs + (targetHrs - startHrs) * eased) * 10) / 10;
    if (progress < 1) {
      rafId = requestAnimationFrame(tick);
    }
  };
  rafId = requestAnimationFrame(tick);
}

watch(metrics, animateMetrics, { immediate: true });

onMounted(() => {
  void ticketStatisticsApi
    .stationCitiesCached()
    .then((map) => {
      if (!disposed) stationCityMap.value = map;
    })
    .catch(() => {});

  nextTick(() => {
    updateScrollState();
    if (typeof ResizeObserver !== "undefined" && yearScrollRef.value) {
      scrollResizeObserver = new ResizeObserver(() => updateScrollState());
      scrollResizeObserver.observe(yearScrollRef.value);
    }
  });
});

onBeforeUnmount(() => {
  disposed = true;
  cancelAnimationFrame(rafId);
  scrollResizeObserver?.disconnect();
});

function formatNum(n: number) {
  return n.toLocaleString("zh-CN");
}
</script>

<style scoped>
.odyssey-hero-shell {
  filter: drop-shadow(0 8px 28px rgb(15 23 42 / 0.05));
}
:global(html.dark) .odyssey-hero-shell {
  filter: drop-shadow(0 14px 40px rgb(0 0 0 / 0.32));
}

/* True transparent semicircular punch notches on Desktop — zero color mismatch on Warm/Gradient skins! */
@media (min-width: 768px) {
  .hero-punch-mask {
    -webkit-mask-image:
      radial-gradient(circle 8px at 0px 50%, transparent 95%, #000 100%),
      radial-gradient(circle 8px at 100% 50%, transparent 95%, #000 100%);
    -webkit-mask-composite: source-in;
    mask-image:
      radial-gradient(circle 8px at 0px 50%, transparent 95%, #000 100%),
      radial-gradient(circle 8px at 100% 50%, transparent 95%, #000 100%);
    mask-composite: intersect;
  }
}

.odyssey-grid-bg {
  background-image:
    linear-gradient(to right, rgba(148, 163, 184, 0.14) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(148, 163, 184, 0.14) 1px, transparent 1px);
  background-size: 28px 28px;
  mask-image: radial-gradient(ellipse 85% 80% at 50% 40%, #000 35%, transparent 100%);
  -webkit-mask-image: radial-gradient(ellipse 85% 80% at 50% 40%, #000 35%, transparent 100%);
}

/* Smooth Alpha Feathering on Horizontal Year Ribbon so pills NEVER clip mid-digit! */
.year-mask-right {
  -webkit-mask-image: linear-gradient(to right, #000 calc(100% - 36px), transparent 100%);
  mask-image: linear-gradient(to right, #000 calc(100% - 36px), transparent 100%);
}
.year-mask-left {
  -webkit-mask-image: linear-gradient(to right, transparent 0%, #000 36px);
  mask-image: linear-gradient(to right, transparent 0%, #000 36px);
}
.year-mask-both {
  -webkit-mask-image: linear-gradient(
    to right,
    transparent 0%,
    #000 32px,
    #000 calc(100% - 32px),
    transparent 100%
  );
  mask-image: linear-gradient(
    to right,
    transparent 0%,
    #000 32px,
    #000 calc(100% - 32px),
    transparent 100%
  );
}
</style>
