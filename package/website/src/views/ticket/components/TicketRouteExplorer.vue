<template>
  <section
    ref="card"
    class="route-explorer mb-5 overflow-hidden rounded-[26px] border border-gray-200/85 bg-white/95 shadow-[0_8px_30px_rgb(15_23_42/0.05)] backdrop-blur-xl dark:border-white/[0.08] dark:bg-[#151a23]/95 dark:shadow-[0_16px_44px_rgb(0_0_0/0.35)]"
  >
    <!-- Top Atlas Header Bar -->
    <div
      class="flex flex-wrap items-center justify-between gap-3 border-b border-gray-100 px-4 py-3.5 sm:px-6 dark:border-white/[0.07]"
    >
      <div class="flex items-center gap-2.5 min-w-0">
        <span
          class="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-primary-600 dark:bg-primary-900/25 dark:text-primary-400"
        >
          <MapIcon class="h-4 w-4" />
        </span>
        <div class="min-w-0">
          <h2 class="truncate text-sm sm:text-base font-bold tracking-tight text-gray-900 dark:text-white">
            出行路线
          </h2>
          <p class="hidden sm:block text-[11px] text-gray-400 dark:text-gray-500">
            点击地图上的城市、路线或右侧列表，查看对应票据明细
          </p>
        </div>
      </div>

      <div class="flex items-center gap-2">
        <!-- Map Layer Mode Switcher -->
        <div
          class="inline-flex items-center rounded-xl bg-gray-100/90 p-0.5 dark:bg-white/[0.06]"
          role="group"
          aria-label="地图视图模式"
        >
          <button
            v-for="tab in tabs"
            :key="tab.key"
            type="button"
            :aria-pressed="mode === tab.key"
            class="rounded-[9px] px-3 py-1.5 text-xs font-semibold transition-all duration-200"
            :class="
              mode === tab.key
                ? 'bg-white text-primary-600 shadow-sm dark:bg-[#242c3a] dark:text-primary-400'
                : 'text-gray-500 hover:text-gray-800 dark:text-gray-400 dark:hover:text-gray-200'
            "
            @click="mode = tab.key"
          >
            {{ tab.label }}
          </button>
        </div>

        <button
          type="button"
          class="inline-flex h-8 w-8 items-center justify-center rounded-xl border border-gray-200/85 bg-white text-gray-600 shadow-sm transition-all hover:border-primary-500/45 hover:text-primary-600 dark:border-white/10 dark:bg-white/[0.05] dark:text-gray-300 dark:hover:text-primary-400"
          aria-label="全屏沉浸式地图"
          title="全屏展开图谱"
          @click="expanded = true"
        >
          <Maximize2 class="h-4 w-4" />
        </button>
      </div>
    </div>

    <!-- Inline Atlas Stage -->
    <TicketAtlasStage
      v-if="!expanded"
      v-model:route-lens="routeLens"
      :ready="ready"
      :failed="failed"
      :mode="mode"
      :map-option="mapOption"
      :summary="summary"
      :selection="selection"
      :selection-title="selectionTitle"
      :detail="detail"
      :theme-rgb="currentTheme.rgb"
      @item-select="clicked"
      @viewport="viewport = $event"
      @aspect-change="mapAspect = $event"
      @fit="fit"
      @reset-national="viewport = nationalViewport()"
      @clear-selection="emit('update:selection', null)"
      @choose="choose"
      @retry="loadMap"
    />

    <!-- Fullscreen Expanded Atlas Dialog -->
    <ResponsiveDialog
      v-model="expanded"
      title="出行路线"
      max-width="min(1560px, 96vw)"
      mobile-mode="fullscreen"
      mobile-back
      :glass="false"
      panel-class="route-map-dialog"
      history
    >
      <div class="expanded-toolbar mb-3 flex flex-wrap items-center justify-between gap-2.5 shrink-0">
        <slot name="filters" />
        <div
          class="inline-flex items-center rounded-xl bg-gray-100/90 p-0.5 dark:bg-white/[0.06]"
          aria-label="放大地图视图"
        >
          <button
            v-for="tab in tabs"
            :key="tab.key"
            type="button"
            :aria-pressed="mode === tab.key"
            class="rounded-[9px] px-3 py-1.5 text-xs font-semibold transition-all"
            :class="
              mode === tab.key
                ? 'bg-white text-primary-600 shadow-sm dark:bg-[#242c3a] dark:text-primary-400'
                : 'text-gray-500 hover:text-gray-800 dark:text-gray-400'
            "
            @click="mode = tab.key"
          >
            {{ tab.label }}
          </button>
        </div>
      </div>

      <div class="min-h-0 flex-1 overflow-hidden rounded-2xl border border-gray-200/80 dark:border-white/10">
        <TicketAtlasStage
          v-if="expanded"
          v-model:route-lens="routeLens"
          large
          :ready="ready"
          :failed="failed"
          :mode="mode"
          :map-option="mapOption"
          :summary="summary"
          :selection="selection"
          :selection-title="selectionTitle"
          :detail="detail"
          :theme-rgb="currentTheme.rgb"
          @item-select="clicked"
          @viewport="viewport = $event"
          @aspect-change="mapAspect = $event"
          @fit="fit"
          @reset-national="viewport = nationalViewport()"
          @clear-selection="emit('update:selection', null)"
          @choose="choose"
          @retry="loadMap"
        />
      </div>
    </ResponsiveDialog>
  </section>
</template>

<script setup lang="ts">
import {
  computed,
  ref,
  shallowRef,
  watch,
  onMounted,
  onBeforeUnmount,
} from "vue";
import { useMediaQuery } from "@vueuse/core";
import type { EChartsCoreOption } from "echarts/core";
import { Maximize2, Map as MapIcon } from "lucide-vue-next";
import ResponsiveDialog from "@/components/ui/ResponsiveDialog.vue";
import TicketAtlasStage from "./TicketAtlasStage.vue";
import { injectTheme } from "@/composables/useTheme";
import { echarts } from "@/utils/echarts";
import { ticketStatisticsApi } from "@/api/ticketStatistics";
import {
  normalizeTicketCity,
  type TicketStatistics,
} from "@/utils/ticketStatistics";
import {
  featureCenter,
  fitMapViewport,
  nationalViewport,
  mapSelectionDetail,
  sameMapSelection,
  directionalMapRoutes,
  type MapSelection,
  type MapViewport,
} from "@/utils/ticketMap";

const props = defineProps<{
  summary: TicketStatistics;
  selection: MapSelection;
}>();

const emit = defineEmits<{ "update:selection": [value: MapSelection] }>();

const { currentTheme, isDarkMode } = injectTheme();
const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");

const card = ref<HTMLElement | null>(null);
const expanded = ref(false);
const mode = ref<"routes" | "cities" | "heat">("routes");
const routeLens = ref<"all" | "trunk">("all");

const tabs = [
  { key: "routes", label: "路线" },
  { key: "cities", label: "城市" },
  { key: "heat", label: "热力" },
] as const;

const coordinates = shallowRef(new Map<string, [number, number]>());
const featureNames = shallowRef(new Map<string, string>());
const ready = ref(false);
const failed = ref(false);
const viewport = ref<MapViewport>(nationalViewport());
const mapAspect = ref(1.8);

const detail = computed(() =>
  mapSelectionDetail(props.summary, props.selection),
);

const selectionTitle = computed(() =>
  !props.selection
    ? ""
    : props.selection.type === "city"
      ? props.selection.name
      : `${props.selection.from} ${props.selection.directional ? "→" : "↔"} ${props.selection.to}`,
);

let disposed = false;
let pending = false;
const abort = new AbortController();

const mappedCities = computed(() =>
  props.summary.cities.filter((city) => coordinates.value.has(city.name)),
);

function fit() {
  const cities = props.selection
    ? detail.value.cities
    : props.summary.cities.map((city) => city.name);
  viewport.value = fitMapViewport(
    cities.flatMap((name) => {
      const point = coordinates.value.get(name);
      return point ? [point] : [];
    }),
    mapAspect.value,
  );
}

function choose(selection: MapSelection) {
  emit(
    "update:selection",
    sameMapSelection(props.selection, selection) ? null : selection,
  );
}

watch(
  () => props.selection,
  () => {
    fit();
  },
  { flush: "post" },
);

watch(
  () => props.summary,
  () => {
    if (
      props.selection &&
      (!mapSelectionDetail(props.summary, props.selection).count ||
        (props.selection.type === "route" &&
          props.selection.directional === props.summary.mergeReturns))
    ) {
      emit("update:selection", null);
    }
    fit();
  },
  { flush: "post" },
);

async function loadMap() {
  if (disposed || pending) return;
  pending = true;
  failed.value = false;
  try {
    const map = await ticketStatisticsApi.map(abort.signal);
    if (disposed) return;
    if (!map.features?.length) throw Error("Empty map");
    echarts.registerMap(
      "ticket-route-explorer",
      map as Parameters<typeof echarts.registerMap>[1],
    );
    const points = new Map<string, [number, number]>();
    const names = new Map<string, string>();
    for (const feature of map.features) {
      const center = featureCenter(feature);
      const original = feature.properties?.name || feature.properties?.fullname;
      if (center && original) {
        const name = normalizeTicketCity(original);
        points.set(name, center);
        names.set(name, original);
      }
    }
    coordinates.value = points;
    featureNames.value = names;
    ready.value = true;
    fit();
  } catch {
    if (!disposed) failed.value = true;
  } finally {
    pending = false;
  }
}

function clicked(item: { name: string; data: unknown; seriesType?: string }) {
  const route = (item.data as { selection?: MapSelection } | undefined)
    ?.selection;
  if (route) return choose(route);
  const name = normalizeTicketCity(item.name);
  if (props.summary.cities.some((city) => city.name === name)) {
    choose({ type: "city", name });
  }
}

// 3-Tier Hierarchical Cartography Engine
const mapOption = computed<EChartsCoreOption>(() => {
  const dark = isDarkMode.value;
  const colour = currentTheme.value.primary;
  const secondary = currentTheme.value.secondary;
  const rgb = currentTheme.value.rgb;

  const selectedCities = new Set(props.selection ? detail.value.cities : []);
  const totalRoutes = props.summary.routes.length;
  const denseNetwork = totalRoutes > 90;

  // Gradient stroke for Golden Trunk Corridors
  const trunkGradient = new echarts.graphic.LinearGradient(0, 0, 1, 1, [
    { offset: 0, color: colour },
    { offset: 1, color: dark ? secondary : colour },
  ]);

  // Stratified Routes: Capillary (background) -> Regional (mid) -> Golden Trunk (foreground)
  const sourceRoutes =
    !props.selection && routeLens.value === "trunk"
      ? props.summary.routes.slice(0, 25)
      : props.summary.routes;

  const maxRouteCount = Math.max(1, sourceRoutes[0]?.count || 1);

  const capillaryLines: Record<string, unknown>[] = [];
  const trunkLines: Record<string, unknown>[] = [];
  const activeRouteLookup = new Map<
    string,
    { coords: [[number, number], [number, number]]; selection: MapSelection }
  >();

  sourceRoutes.forEach((route, idx) => {
    const fromName = normalizeTicketCity(route.from);
    const toName = normalizeTicketCity(route.to);
    const from = coordinates.value.get(fromName);
    const to = coordinates.value.get(toName);
    if (!from || !to || fromName === toName) return;

    const selection: MapSelection = {
      type: "route",
      from: route.from,
      to: route.to,
      directional: props.summary.mergeReturns === false,
    };

    const isSelectedMatch =
      !props.selection ||
      (props.selection.type === "city"
        ? fromName === props.selection.name || toName === props.selection.name
        : sameMapSelection(props.selection, selection));

    const isTrunk =
      idx < 22 || route.count >= Math.max(6, maxRouteCount * 0.22);
    const isMedium = !isTrunk && (idx < 80 || route.count >= 3);

    let width: number;
    let opacity: number;

    if (props.selection) {
      width = isSelectedMatch
        ? Math.min(4.8, 1.8 + Math.sqrt(route.count) * 0.55)
        : 0.55;
      opacity = isSelectedMatch ? 0.9 : 0.045;
    } else if (routeLens.value === "trunk") {
      width = Math.min(4.8, 1.8 + Math.sqrt(route.count) * 0.52);
      opacity = 0.82;
    } else if (isTrunk) {
      width = Math.min(4.2, 1.8 + Math.sqrt(route.count) * 0.45);
      opacity = dark ? 0.86 : 0.8;
    } else if (isMedium) {
      width = denseNetwork ? 1.25 : 1.55;
      opacity = denseNetwork ? (dark ? 0.34 : 0.3) : 0.48;
    } else {
      width = denseNetwork ? 0.75 : 1.0;
      opacity = denseNetwork ? (dark ? 0.18 : 0.15) : 0.28;
    }

    const lineItem = {
      name: `${route.from} ${props.summary.mergeReturns ? "↔" : "→"} ${route.to}`,
      coords: [from, to] as [[number, number], [number, number]],
      value: route.count,
      selection,
      lineStyle: {
        width,
        opacity,
        color:
          isTrunk || (props.selection && isSelectedMatch)
            ? trunkGradient
            : dark
              ? `rgba(${rgb}, 0.85)`
              : colour,
      },
    };

    if (isTrunk || (props.selection && isSelectedMatch)) {
      trunkLines.push(lineItem);
    } else {
      capillaryLines.push(lineItem);
    }

    if (isSelectedMatch && (props.selection || idx < 28)) {
      const key = `${route.from}|${route.to}`;
      activeRouteLookup.set(key, { coords: [from, to], selection });
    }
  });

  // Hub & City Beacon Nodes
  const hubCities: Record<string, unknown>[] = [];
  const regularCities: Record<string, unknown>[] = [];

  mappedCities.value.forEach((city, index) => {
    const active = !props.selection || selectedCities.has(city.name);
    const isHub = props.selection ? active : index < 8;
    const node = {
      name: city.name,
      value: [...coordinates.value.get(city.name)!, city.count],
      itemStyle: {
        opacity: active ? 1 : 0.14,
      },
      label: {
        show: props.selection ? active : index < 10,
      },
    };
    if (isHub && active) hubCities.push(node);
    else regularCities.push(node);
  });

  // Choropleth Regions for Heat Mode
  const maxCityVal = Math.max(
    1,
    ...props.summary.cities.map((city) => city.count),
  );
  const regions = props.summary.cities.flatMap((city) => {
    const name = featureNames.value.get(city.name);
    if (!name) return [];
    const ratio = city.count / maxCityVal;
    return [
      {
        name,
        itemStyle: {
          areaColor:
            mode.value === "heat"
              ? `rgba(${rgb}, ${0.14 + Math.pow(ratio, 0.72) * 0.78})`
              : dark
                ? `rgba(${rgb}, 0.06)`
                : `rgba(${rgb}, 0.045)`,
        },
      },
    ];
  });

  // Calm, Focused Comet Shuttles (only on trunk corridors or active selection!)
  const flowLines = [...directionalMapRoutes(props.summary)]
    .sort((a, b) => b.count - a.count)
    .flatMap((flow) => {
      const direct = activeRouteLookup.get(`${flow.from}|${flow.to}`);
      const reverseMatch = props.summary.mergeReturns
        ? activeRouteLookup.get(`${flow.to}|${flow.from}`)
        : undefined;
      const base = direct || reverseMatch;
      if (!base) return [];
      const isReversed = !direct && Boolean(reverseMatch);
      return [
        {
          name: `${flow.from} → ${flow.to}`,
          value: flow.count,
          coords: isReversed
            ? ([base.coords[1], base.coords[0]] as [
                [number, number],
                [number, number],
              ])
            : base.coords,
          lineStyle: { curveness: isReversed ? -0.17 : 0.17 },
        },
      ];
    })
    .slice(0, props.selection ? 60 : 32);

  return {
    animation: false,
    tooltip: {
      confine: true,
      backgroundColor: dark ? "rgba(22, 28, 39, 0.94)" : "rgba(255, 255, 255, 0.96)",
      borderColor: dark ? "rgba(255, 255, 255, 0.12)" : "rgba(15, 23, 42, 0.08)",
      borderRadius: 12,
      padding: [8, 12],
      textStyle: { color: dark ? "#f1f5f9" : "#1e293b", fontSize: 12 },
      formatter: (item: { name: string; value?: number | number[] }) => {
        const count =
          (Array.isArray(item.value) ? item.value[2] : item.value) ??
          props.summary.cities.find(
            (city) => city.name === normalizeTicketCity(item.name),
          )?.count;
        const name = echarts.format.encodeHTML(item.name || "");
        return Number.isFinite(count)
          ? `<div style="font-weight:700">${name}</div><div style="margin-top:2px;opacity:0.8;font-family:monospace">${count} 次行程</div>`
          : name;
      },
    },
    geo: {
      map: "ticket-route-explorer",
      roam: true,
      center: viewport.value.center,
      zoom: viewport.value.zoom,
      layoutCenter: ["50%", "50%"],
      layoutSize: "100%",
      scaleLimit: { min: 0.7, max: 14 },
      selectedMode: false,
      label: { show: false },
      regions,
      itemStyle: {
        areaColor: dark ? "#182130" : "#f8fafc",
        borderColor: dark ? "rgba(148, 163, 184, 0.22)" : "rgba(100, 116, 139, 0.22)",
        borderWidth: 0.65,
        shadowColor: dark ? "rgba(0, 0, 0, 0.45)" : `rgba(${rgb}, 0.08)`,
        shadowBlur: 16,
      },
      emphasis: {
        label: { show: false },
        itemStyle: { areaColor: `rgba(${rgb}, 0.22)` },
      },
    },
    series: [
      // Layer 1: Delicate Capillary & Regional Web
      {
        id: "capillary-routes",
        type: "lines",
        coordinateSystem: "geo",
        lineStyle: { curveness: 0.17, cap: "round" },
        data: mode.value === "routes" ? capillaryLines : [],
        emphasis: { lineStyle: { width: 3.2, opacity: 0.92 } },
        z: 2,
      },
      // Layer 2: Radiant Golden Trunk Corridors
      {
        id: "trunk-routes",
        type: "lines",
        coordinateSystem: "geo",
        lineStyle: { curveness: 0.17, cap: "round" },
        data: mode.value === "routes" ? trunkLines : [],
        emphasis: { lineStyle: { width: 5.5, opacity: 1 } },
        z: 4,
      },
      // Layer 3: Regular Visited City Dots
      {
        id: "regular-cities",
        type: "effectScatter",
        coordinateSystem: "geo",
        showEffectOn: "emphasis",
        symbolSize: (value: number[]) =>
          3.5 + Math.min(7, Math.sqrt(value[2]) * 0.95),
        label: { show: false },
        itemStyle: {
          color: colour,
          borderColor: dark ? "#0f172a" : "#ffffff",
          borderWidth: 1,
        },
        data: mode.value === "heat" ? [] : regularCities,
        z: 5,
      },
      // Layer 4: Major Hub Beacons with Halo Labels & Gentle Ripple
      {
        id: "hub-cities",
        type: "effectScatter",
        coordinateSystem: "geo",
        showEffectOn: reducedMotion.value ? "emphasis" : "render",
        rippleEffect: {
          period: 4.5,
          scale: 2.6,
          brushType: "stroke",
        },
        symbolSize: (value: number[]) =>
          6.5 + Math.min(10, Math.sqrt(value[2]) * 1.25),
        label: {
          position: "right",
          distance: 5,
          formatter: "{b}",
          fontSize: 11,
          fontWeight: 600,
          color: dark ? "#f8fafc" : "#1e293b",
          textBorderColor: dark ? "rgba(15, 23, 42, 0.9)" : "rgba(255, 255, 255, 0.95)",
          textBorderWidth: 3,
        },
        labelLayout: { hideOverlap: true },
        itemStyle: {
          color: colour,
          borderColor: dark ? "#ffffff" : "#ffffff",
          borderWidth: 1.5,
          shadowBlur: 8,
          shadowColor: `rgba(${rgb}, 0.55)`,
        },
        data: mode.value === "heat" ? [] : hubCities,
        z: 6,
        zlevel: 2,
      },
      // Layer 5: Focused Comet Shuttles on Trunk / Selected Corridors
      {
        id: "route-flow-arrows",
        type: "lines",
        coordinateSystem: "geo",
        silent: true,
        zlevel: 1,
        lineStyle: { width: 0, curveness: 0.17 },
        effect: {
          show: !reducedMotion.value && mode.value === "routes",
          period: 4.8,
          trailLength: 0.22,
          symbol: "arrow",
          symbolSize: 5.5,
          color: dark ? "#ffffff" : colour,
        },
        data: mode.value === "routes" && !reducedMotion.value ? flowLines : [],
      },
    ],
  };
});

onMounted(() => {
  void loadMap();
});

onBeforeUnmount(() => {
  disposed = true;
  abort.abort();
});

defineExpose({
  focus: () =>
    card.value?.scrollIntoView({
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "auto"
        : "smooth",
      block: "center",
    }),
});
</script>

<style scoped>
:global(.route-map-dialog .responsive-dialog-body) {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
@media (min-width: 768px) {
  :global(.route-map-dialog) {
    height: min(90dvh, 1000px);
  }
}
</style>
