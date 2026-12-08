<template>
  <div
    class="atlas-stage flex flex-col md:flex-row min-w-0"
    :class="large ? 'h-full min-h-0' : 'md:h-[510px]'"
  >
    <!-- ================= LEFT: CARTOGRAPHIC MAP CANVAS ================= -->
    <div
      ref="hostRef"
      class="atlas-canvas relative min-w-0 flex-1 overflow-hidden"
      :class="[
        large ? 'min-h-[260px] flex-1' : 'h-[350px] sm:h-[400px] md:h-full',
      ]"
    >
      <!-- Subtle Graticule Coordinate Backdrop -->
      <div class="atlas-graticule pointer-events-none absolute inset-0" aria-hidden="true" />

      <!-- Top-Left Compass & Active Selection Pill -->
      <div class="pointer-events-none absolute left-3.5 top-3.5 z-10 flex flex-wrap items-center gap-2">
        <!-- Route Density Lens Switcher (only in routes mode when many routes exist) -->
        <div
          v-if="mode === 'routes' && summary.routes.length > 15 && !selection"
          class="pointer-events-auto inline-flex items-center rounded-full border border-gray-200/80 bg-white/90 p-0.5 shadow-sm backdrop-blur-md dark:border-white/10 dark:bg-[#161c27]/90"
          role="group"
          aria-label="路线显示范围"
        >
          <button
            type="button"
            class="rounded-full px-2.5 py-0.5 text-[11px] font-medium transition-all"
            :class="
              routeLens === 'all'
                ? 'bg-gray-900 text-white dark:bg-white dark:text-gray-900'
                : 'text-gray-500 hover:text-gray-900 dark:text-gray-400 dark:hover:text-white'
            "
            @click="emit('update:routeLens', 'all')"
          >
            全部路线
          </button>
          <button
            type="button"
            class="rounded-full px-2.5 py-0.5 text-[11px] font-medium transition-all"
            :class="
              routeLens === 'trunk'
                ? 'bg-primary-600 text-white'
                : 'text-gray-500 hover:text-gray-900 dark:text-gray-400 dark:hover:text-white'
            "
            @click="emit('update:routeLens', 'trunk')"
          >
            仅看前 25 条高频路线
          </button>
        </div>

        <!-- Active Spotlight Chip on Map -->
        <button
          v-if="selection"
          type="button"
          class="pointer-events-auto inline-flex items-center gap-1.5 rounded-full bg-primary-600 px-3 py-1 text-xs font-semibold text-white shadow-md transition-transform hover:scale-[1.02] active:scale-95"
          @click="emit('clearSelection')"
        >
          <span>已选：{{ selectionTitle }}</span>
          <X class="h-3.5 w-3.5 opacity-85" />
        </button>
      </div>

      <!-- ECharts Map Instance or Loading/Error State -->
      <StatisticsChart
        v-if="ready"
        ref="chartRef"
        :option="mapOption"
        label="出行城市与路线地图"
        @item-select="emit('itemSelect', $event)"
        @viewport="emit('viewport', $event)"
      />
      <div
        v-else
        class="flex h-full w-full flex-col items-center justify-center gap-3 text-xs text-gray-500 dark:text-gray-400"
      >
        <template v-if="failed">
          <span>地图底图加载未响应</span>
          <button
            type="button"
            class="ts-button ts-button-secondary ts-button-sm"
            @click="emit('retry')"
          >
            重新加载底图
          </button>
        </template>
        <template v-else>
          <span
            class="h-6 w-6 animate-spin rounded-full border-2 border-gray-300 border-t-primary-500 dark:border-gray-700"
            role="status"
            aria-label="正在加载地图"
          />
          <span class="text-xs opacity-75">正在加载地图…</span>
        </template>
      </div>

      <!-- Bottom-Left Floating Glass Zoom & Viewport Capsule -->
      <div
        class="absolute bottom-11 left-3.5 z-10 flex flex-col overflow-hidden rounded-2xl border border-gray-200/85 bg-white/90 shadow-md backdrop-blur-md dark:border-white/10 dark:bg-[#181e28]/90"
      >
        <button
          type="button"
          class="flex h-9 w-9 items-center justify-center text-gray-600 transition-colors hover:bg-gray-100 hover:text-gray-900 dark:text-gray-300 dark:hover:bg-white/10 dark:hover:text-white"
          aria-label="放大一级"
          title="放大一级"
          @click="chartRef?.zoom(1.3)"
        >
          <Plus class="h-4 w-4" />
        </button>
        <div class="h-px bg-gray-200/80 dark:bg-white/10" />
        <button
          type="button"
          class="flex h-9 w-9 items-center justify-center text-gray-600 transition-colors hover:bg-gray-100 hover:text-gray-900 dark:text-gray-300 dark:hover:bg-white/10 dark:hover:text-white"
          aria-label="缩小一级"
          title="缩小一级"
          @click="chartRef?.zoom(1 / 1.3)"
        >
          <Minus class="h-4 w-4" />
        </button>
        <div class="h-px bg-gray-200/80 dark:bg-white/10" />
        <button
          type="button"
          class="flex h-9 w-9 items-center justify-center text-gray-600 transition-colors hover:bg-gray-100 hover:text-primary-600 dark:text-gray-300 dark:hover:bg-white/10 dark:hover:text-primary-400"
          aria-label="适配路线视野"
          title="适配当前航迹视野"
          @click="emit('fit')"
        >
          <LocateFixed class="h-4 w-4" />
        </button>
        <div class="h-px bg-gray-200/80 dark:bg-white/10" />
        <button
          type="button"
          class="flex h-9 w-9 items-center justify-center text-gray-600 transition-colors hover:bg-gray-100 hover:text-primary-600 dark:text-gray-300 dark:hover:bg-white/10 dark:hover:text-primary-400"
          aria-label="全国全景视角"
          title="复位全国全景"
          @click="emit('resetNational')"
        >
          <Globe2 class="h-4 w-4" />
        </button>
      </div>

      <!-- Bottom Status Telemetry Strip & Legend -->
      <div
        class="pointer-events-none absolute inset-x-3.5 bottom-2.5 z-10 flex flex-wrap items-center justify-between gap-2"
      >
        <div
          class="inline-flex items-center gap-3 rounded-full border border-gray-200/75 bg-white/85 px-3 py-1 font-mono text-[10px] sm:text-[11px] text-gray-600 shadow-sm backdrop-blur-md dark:border-white/10 dark:bg-[#161c27]/85 dark:text-gray-300"
        >
          <span><strong class="font-bold text-gray-900 dark:text-white">{{ summary.cityCount }}</strong> 城</span>
          <span class="opacity-30">|</span>
          <span><strong class="font-bold text-gray-900 dark:text-white">{{ summary.count }}</strong> 程</span>
          <span class="opacity-30">|</span>
          <span><strong class="font-bold text-gray-900 dark:text-white">{{ summary.routes.length }}</strong> 线</span>
        </div>

        <!-- Route Hierarchy Legend or Heat Legend -->
        <div
          v-if="mode === 'routes'"
          class="hidden sm:inline-flex items-center gap-3 rounded-full border border-gray-200/75 bg-white/85 px-3 py-1 text-[10px] text-gray-500 backdrop-blur-md dark:border-white/10 dark:bg-[#161c27]/85 dark:text-gray-400"
        >
          <span class="inline-flex items-center gap-1.5">
            <i class="h-1 w-3.5 rounded-full bg-primary-500" />高频路线
          </span>
          <span class="inline-flex items-center gap-1.5">
            <i class="h-0.5 w-3.5 rounded-full bg-primary-500/45" />常用路线
          </span>
          <span class="inline-flex items-center gap-1.5">
            <i class="h-px w-3.5 bg-slate-400/50" />低频路线
          </span>
        </div>

        <div
          v-else-if="mode === 'heat'"
          class="inline-flex items-center gap-2 rounded-full border border-gray-200/75 bg-white/85 px-3 py-1 font-mono text-[10px] text-gray-500 backdrop-blur-md dark:border-white/10 dark:bg-[#161c27]/85 dark:text-gray-400"
          aria-label="城市出行次数色阶"
        >
          <span>1次</span>
          <span
            class="h-1.5 w-16 rounded-full"
            :style="{
              background: `linear-gradient(90deg, rgba(${themeRgb}, 0.14), rgba(${themeRgb}, 0.92))`,
            }"
          />
          <span>{{ maxCityCount }}次</span>
        </div>
      </div>
    </div>

    <!-- ================= MOBILE QUICK SPOTLIGHT STRIP (when no selection) ================= -->
    <div
      v-if="!selection && summary.arrivals.length"
      class="flex items-center gap-1.5 overflow-x-auto border-t border-gray-100 bg-gray-50/70 px-3 py-2.5 md:hidden ts-scrollbar-hidden dark:border-white/[0.06] dark:bg-white/[0.02]"
      aria-label="快速聚焦热门城市"
    >
      <span class="shrink-0 text-[11px] font-medium text-gray-400 dark:text-gray-500">
        点选聚焦：
      </span>
      <button
        v-for="(city, idx) in summary.arrivals.slice(0, 10)"
        :key="city.name"
        type="button"
        class="inline-flex shrink-0 items-center gap-1 rounded-full border border-gray-200/85 bg-white px-2.5 py-1 text-xs font-medium text-gray-700 shadow-sm active:scale-95 dark:border-white/10 dark:bg-[#1b2230] dark:text-gray-200"
        @click="emit('choose', { type: 'city', name: city.name })"
      >
        <span class="font-mono text-[10px] text-primary-500">{{ String(idx + 1).padStart(2, '0') }}</span>
        <span>{{ city.name }}</span>
        <span class="font-mono text-[10px] text-gray-400 dark:text-gray-500">{{ city.count }}</span>
      </button>
    </div>

    <!-- ================= RIGHT / BOTTOM: ATLAS INSPECTOR DOCK ================= -->
    <!-- Case A: Active City or Corridor Spotlight Detail -->
    <aside
      v-if="selection"
      class="flex flex-col border-t border-gray-100 bg-gray-50/50 md:w-[315px] md:shrink-0 md:border-l md:border-t-0 dark:border-white/[0.07] dark:bg-white/[0.02]"
      :class="large ? 'max-h-[44%] md:max-h-none' : 'max-h-[320px] md:max-h-none'"
      aria-label="地图选择详情"
    >
      <!-- Inspector Header -->
      <div class="flex items-center gap-2 border-b border-gray-100 px-4 py-3 dark:border-white/[0.07]">
        <div class="min-w-0 flex-1">
          <div class="text-[10px] font-semibold text-primary-600 dark:text-primary-400">
            {{ selection.type === 'city' ? '已选城市' : '已选路线' }}
          </div>
          <h3 class="truncate text-sm font-bold text-gray-900 dark:text-white">
            {{ selectionTitle }}
          </h3>
        </div>
        <button
          type="button"
          class="md:hidden ts-icon-button ts-button-ghost ts-button-sm"
          :aria-label="detailOpen ? '收起明细' : '展开明细'"
          :aria-expanded="detailOpen"
          @click="detailOpen = !detailOpen"
        >
          <component :is="detailOpen ? ChevronDown : ChevronUp" class="h-4 w-4" />
        </button>
        <button
          type="button"
          class="ts-icon-button ts-button-ghost ts-button-sm"
          aria-label="取消地图选择"
          title="返回全国视野"
          @click="emit('clearSelection')"
        >
          <X class="h-4 w-4" />
        </button>
      </div>

      <!-- Inspector Body -->
      <div
        v-show="detailOpen"
        class="min-h-0 flex-1 overflow-y-auto p-3.5 space-y-3.5 overscroll-contain"
      >
        <!-- 4 Mini Glass Telemetry Tiles -->
        <div class="grid grid-cols-2 gap-2">
          <div class="rounded-xl border border-gray-200/70 bg-white p-2.5 dark:border-white/[0.06] dark:bg-[#19202c]">
            <div class="text-[10px] text-gray-400 dark:text-gray-500">行程频次</div>
            <div class="mt-0.5 font-mono text-base font-bold text-gray-900 dark:text-white">
              {{ nf(detail.count) }} <span class="text-[10px] font-normal text-gray-400 dark:text-gray-500">段</span>
            </div>
          </div>
          <div class="rounded-xl border border-gray-200/70 bg-white p-2.5 dark:border-white/[0.06] dark:bg-[#19202c]">
            <div class="text-[10px] text-gray-400 dark:text-gray-500">累计里程</div>
            <div class="mt-0.5 font-mono text-base font-bold text-gray-900 dark:text-white">
              {{ nf(detail.distance) }} <span class="text-[10px] font-normal text-gray-400 dark:text-gray-500">km</span>
            </div>
          </div>
          <div class="rounded-xl border border-gray-200/70 bg-white p-2.5 dark:border-white/[0.06] dark:bg-[#19202c]">
            <div class="text-[10px] text-gray-400 dark:text-gray-500">在途历时</div>
            <div class="mt-0.5 font-mono text-sm font-bold text-gray-900 dark:text-white">
              {{ formatTravelDuration(detail.duration) }}
            </div>
          </div>
          <div class="rounded-xl border border-gray-200/70 bg-white p-2.5 dark:border-white/[0.06] dark:bg-[#19202c]">
            <div class="text-[10px] text-gray-400 dark:text-gray-500">累计票面</div>
            <div class="mt-0.5 font-mono text-sm font-bold text-gray-900 dark:text-white">
              ¥{{ nf(detail.amount) }}
            </div>
          </div>
        </div>

        <!-- Ticket Stubs List -->
        <div>
          <div class="mb-2 flex items-center justify-between text-xs">
            <span class="font-semibold text-gray-700 dark:text-gray-200">
              关联票根档案
            </span>
            <span class="font-mono text-[11px] text-gray-400 dark:text-gray-500">
              {{ detail.tickets.length }} 张
            </span>
          </div>

          <ul class="space-y-2">
            <li
              v-for="ticket in detail.tickets"
              :key="ticket.key"
              class="rounded-xl border border-gray-200/75 bg-white p-2.5 transition-colors hover:border-primary-500/45 dark:border-white/[0.07] dark:bg-[#19202c]"
            >
              <RouterLink
                :to="ticketLink(ticket)"
                class="block space-y-1"
              >
                <div class="flex items-center justify-between gap-2">
                  <span class="rounded bg-primary-50 px-1.5 py-0.5 font-mono text-[11px] font-bold text-primary-600 dark:bg-primary-900/25 dark:text-primary-400">
                    {{ ticket.code || 'PASS' }}
                  </span>
                  <time class="font-mono text-[10px] text-gray-400 dark:text-gray-500">
                    {{ ticket.date_time?.replace('T', ' ').slice(0, 16) || '—' }}
                  </time>
                </div>
                <div class="text-xs font-bold text-gray-900 dark:text-white">
                  {{ ticket.from }} → {{ ticket.to }}
                </div>
                <div class="text-[11px] text-gray-500 dark:text-gray-400">
                  {{ [ticket.name, ticket.price !== null ? `¥${nf(ticket.price)}` : ''].filter(Boolean).join(' · ') }}
                </div>
              </RouterLink>

              <div v-if="ticket.memories.length" class="mt-1.5 flex flex-wrap gap-1 border-t border-gray-100 pt-1.5 dark:border-white/[0.06]">
                <RouterLink
                  v-for="memory in ticket.memories.slice(0, 2)"
                  :key="memory.id"
                  :to="contextLink(memory)"
                  class="truncate text-[11px] font-medium text-primary-600 hover:underline dark:text-primary-400"
                >
                  ✦ {{ memory.title }}
                </RouterLink>
              </div>
            </li>
          </ul>
        </div>
      </div>
    </aside>

    <!-- Case B: Desktop Default Atlas Leaderboard (Dual Mode: 常达城邦 | 黄金走廊) -->
    <aside
      v-else
      class="hidden md:flex md:w-[272px] md:shrink-0 md:flex-col border-l border-gray-100 bg-gray-50/40 dark:border-white/[0.07] dark:bg-white/[0.015]"
      aria-label="地图排行导览"
    >
      <div class="flex items-center justify-between border-b border-gray-100 px-4 py-3 dark:border-white/[0.07]">
        <div class="inline-flex rounded-lg bg-gray-200/65 p-0.5 dark:bg-white/[0.07]">
          <button
            type="button"
            class="rounded-md px-2.5 py-1 text-xs font-semibold transition-all"
            :class="
              sidebarTab === 'cities'
                ? 'bg-white text-gray-900 shadow-sm dark:bg-[#252e3d] dark:text-white'
                : 'text-gray-500 hover:text-gray-800 dark:text-gray-400'
            "
            @click="sidebarTab = 'cities'"
          >
            到达城市
          </button>
          <button
            type="button"
            class="rounded-md px-2.5 py-1 text-xs font-semibold transition-all"
            :class="
              sidebarTab === 'corridors'
                ? 'bg-white text-gray-900 shadow-sm dark:bg-[#252e3d] dark:text-white'
                : 'text-gray-500 hover:text-gray-800 dark:text-gray-400'
            "
            @click="sidebarTab = 'corridors'"
          >
            高频路线
          </button>
        </div>
        <span class="font-mono text-[10px] text-gray-400 dark:text-gray-500">前 10</span>
      </div>

      <div class="min-h-0 flex-1 overflow-y-auto p-3 space-y-1">
        <template v-if="sidebarTab === 'cities'">
          <button
            v-for="(city, index) in summary.arrivals.slice(0, 10)"
            :key="city.name"
            type="button"
            class="group flex w-full flex-col gap-1.5 rounded-xl px-2.5 py-2 text-left transition-colors hover:bg-white dark:hover:bg-white/[0.05]"
            :aria-label="`在地图选择${city.name}`"
            @click="emit('choose', { type: 'city', name: city.name })"
          >
            <div class="flex items-center gap-2 text-xs">
              <span
                class="flex h-[18px] w-5 shrink-0 items-center justify-center rounded font-mono text-[10px] font-bold"
                :class="rankBadgeClass(index)"
              >
                {{ String(index + 1).padStart(2, '0') }}
              </span>
              <span class="truncate font-semibold text-gray-800 group-hover:text-primary-600 dark:text-gray-200 dark:group-hover:text-primary-400">
                {{ city.name }}
              </span>
              <strong class="ml-auto shrink-0 font-mono text-[11px] font-semibold text-gray-500 dark:text-gray-400">
                {{ city.count }} 次
              </strong>
            </div>
            <div class="h-1 w-full overflow-hidden rounded-full bg-gray-200/70 dark:bg-white/[0.07]">
              <div
                class="h-full rounded-full bg-primary-500/80 transition-all duration-300 group-hover:bg-primary-500"
                :style="{ width: `${Math.max(6, Math.round((city.count / maxArrivalCount) * 100))}%` }"
              />
            </div>
          </button>
        </template>

        <template v-else>
          <button
            v-for="(route, index) in summary.routes.slice(0, 10)"
            :key="`${route.from}-${route.to}`"
            type="button"
            class="group flex w-full flex-col gap-1.5 rounded-xl px-2.5 py-2 text-left transition-colors hover:bg-white dark:hover:bg-white/[0.05]"
            :aria-label="`在地图查看${route.from}至${route.to}`"
            @click="
              emit('choose', {
                type: 'route',
                from: route.from,
                to: route.to,
                directional: !summary.mergeReturns,
              })
            "
          >
            <div class="flex items-center gap-2 text-xs">
              <span
                class="flex h-[18px] w-5 shrink-0 items-center justify-center rounded font-mono text-[10px] font-bold"
                :class="rankBadgeClass(index)"
              >
                {{ String(index + 1).padStart(2, '0') }}
              </span>
              <span class="truncate font-semibold text-gray-800 group-hover:text-primary-600 dark:text-gray-200 dark:group-hover:text-primary-400">
                {{ route.from }} {{ summary.mergeReturns ? '↔' : '→' }} {{ route.to }}
              </span>
              <strong class="ml-auto shrink-0 font-mono text-[11px] font-semibold text-gray-500 dark:text-gray-400">
                {{ route.count }} 次
              </strong>
            </div>
            <div class="h-1 w-full overflow-hidden rounded-full bg-gray-200/70 dark:bg-white/[0.07]">
              <div
                class="h-full rounded-full bg-primary-500/80 transition-all duration-300 group-hover:bg-primary-500"
                :style="{ width: `${Math.max(6, Math.round((route.count / maxRouteCount) * 100))}%` }"
              />
            </div>
          </button>
        </template>
      </div>
    </aside>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { EChartsCoreOption } from "echarts/core";
import {
  Plus,
  Minus,
  LocateFixed,
  Globe2,
  X,
  ChevronDown,
  ChevronUp,
} from "lucide-vue-next";
import StatisticsChart from "./StatisticsChart.vue";
import {
  formatTravelDuration,
  type TicketStatistics,
} from "@/utils/ticketStatistics";
import { ticketLink, contextLink, type WalletTicket } from "@/types/ticketWallet";
import type { MapSelection, MapViewport } from "@/utils/ticketMap";

const props = defineProps<{
  large?: boolean;
  ready: boolean;
  failed: boolean;
  mode: "routes" | "cities" | "heat";
  routeLens: "all" | "trunk";
  mapOption: EChartsCoreOption;
  summary: TicketStatistics;
  selection: MapSelection;
  selectionTitle: string;
  detail: {
    count: number;
    distance: number;
    duration: number;
    amount: number;
    tickets: WalletTicket[];
    cities: string[];
  };
  themeRgb: string;
}>();

const emit = defineEmits<{
  "update:routeLens": [lens: "all" | "trunk"];
  itemSelect: [item: { name: string; data: unknown; seriesType?: string }];
  viewport: [viewport: MapViewport];
  aspectChange: [aspect: number];
  fit: [];
  resetNational: [];
  clearSelection: [];
  choose: [selection: MapSelection];
  retry: [];
}>();

const chartRef = ref<InstanceType<typeof StatisticsChart>>();
const hostRef = ref<HTMLElement>();
const detailOpen = ref(true);
const sidebarTab = ref<"cities" | "corridors">("cities");

watch(
  () => props.selection,
  () => {
    detailOpen.value = true;
  },
);

let sizeObserver: ResizeObserver | undefined;
onMounted(() => {
  if (hostRef.value) {
    sizeObserver = new ResizeObserver(([entry]) => {
      if (entry && entry.contentRect.height > 0) {
        emit("aspectChange", entry.contentRect.width / entry.contentRect.height);
      }
    });
    sizeObserver.observe(hostRef.value);
  }
});
onBeforeUnmount(() => sizeObserver?.disconnect());

const maxCityCount = computed(() =>
  Math.max(1, ...props.summary.cities.map((c) => c.count)),
);
const maxArrivalCount = computed(() =>
  Math.max(1, ...props.summary.arrivals.map((c) => c.count)),
);
const maxRouteCount = computed(() =>
  Math.max(1, ...props.summary.routes.map((r) => r.count)),
);

const nf = (value: number) =>
  value.toLocaleString("zh-CN", { maximumFractionDigits: 2 });

function rankBadgeClass(index: number) {
  if (index === 0)
    return "bg-amber-500/15 text-amber-600 dark:bg-amber-400/20 dark:text-amber-300";
  if (index === 1)
    return "bg-slate-400/20 text-slate-600 dark:bg-slate-400/20 dark:text-slate-300";
  if (index === 2)
    return "bg-orange-500/15 text-orange-600 dark:bg-orange-400/20 dark:text-orange-300";
  return "bg-gray-100 text-gray-400 dark:bg-white/[0.05] dark:text-gray-500";
}
</script>

<style scoped>
.atlas-canvas {
  background: radial-gradient(
    ellipse 85% 80% at 50% 50%,
    rgba(var(--theme-rgb), 0.045) 0%,
    transparent 75%
  );
}
:global(html.dark) .atlas-canvas {
  background: radial-gradient(
    ellipse 85% 80% at 50% 50%,
    rgba(var(--theme-rgb), 0.09) 0%,
    rgba(9, 13, 22, 0.45) 100%
  );
}
.atlas-graticule {
  background-image:
    linear-gradient(to right, rgba(148, 163, 184, 0.1) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(148, 163, 184, 0.1) 1px, transparent 1px);
  background-size: 44px 44px;
  mask-image: radial-gradient(ellipse 90% 85% at 50% 50%, #000 45%, transparent 100%);
  -webkit-mask-image: radial-gradient(ellipse 90% 85% at 50% 50%, #000 45%, transparent 100%);
}
:global(html.dark) .atlas-graticule {
  opacity: 0.45;
}
</style>
