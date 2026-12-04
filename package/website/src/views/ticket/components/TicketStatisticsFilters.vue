<template>
  <div class="stats-filter-deck flex flex-wrap items-center gap-2 sm:gap-2.5">
    <!-- Transport Mode Quick Segmented Capsule -->
    <div
      class="inline-flex max-w-full items-center overflow-x-auto rounded-full border border-gray-200/85 bg-white/85 p-1 shadow-sm backdrop-blur-md ts-scrollbar-hidden dark:border-white/10 dark:bg-[#181e28]/90"
      role="group"
      aria-label="交通方式"
    >
      <button
        v-for="item in modeOptions"
        :key="item.key"
        type="button"
        :aria-pressed="transport === item.key"
        class="inline-flex h-7 shrink-0 items-center gap-1 rounded-full px-2.5 sm:px-3 text-xs font-medium transition-all duration-200"
        :class="
          transport === item.key
            ? 'bg-gray-900 text-white shadow-sm dark:bg-white dark:text-gray-900'
            : 'text-gray-600 hover:text-gray-900 dark:text-gray-300 dark:hover:text-white'
        "
        @click="transport = item.key"
      >
        <component :is="item.icon" v-if="item.icon" class="h-3 w-3 shrink-0" />
        <span>{{ item.label }}</span>
      </button>
    </div>

    <!-- Period & Passenger Selectors + Refresh -->
    <div class="flex flex-1 sm:flex-initial items-center gap-2 min-w-0">
      <el-select
        v-model="period"
        aria-label="时间范围"
        filterable
        size="default"
        class="stats-pill-select flex-1 sm:w-[136px] sm:flex-none"
      >
        <el-option label="全部时间" value="all" />
        <el-option
          v-for="year in years"
          :key="year"
          :label="`${year} 年`"
          :value="String(year)"
        />
        <el-option label="自定义范围" value="custom" />
      </el-select>

      <el-select
        v-model="passenger"
        aria-label="乘车人"
        placeholder="全部出行人"
        filterable
        size="default"
        class="stats-pill-select flex-1 sm:w-[138px] sm:flex-none"
      >
        <el-option label="全部出行人" value="" />
        <el-option
          v-for="name in passengers"
          :key="name"
          :label="name"
          :value="name"
        />
      </el-select>

      <button
        v-if="hasActiveFilter"
        type="button"
        class="inline-flex h-9 shrink-0 items-center gap-1 rounded-full border border-primary-500/30 bg-primary-50 px-2.5 text-xs font-medium text-primary-600 transition-colors hover:bg-primary-200/50 dark:bg-primary-900/20 dark:text-primary-400"
        title="重置筛选条件"
        @click="resetAll"
      >
        <RotateCcw class="h-3.5 w-3.5" />
        <span class="hidden md:inline">重置</span>
      </button>

      <button
        type="button"
        class="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-gray-200/85 bg-white/85 text-gray-600 shadow-sm transition-all hover:border-primary-500/40 hover:text-primary-600 active:scale-95 disabled:opacity-50 dark:border-white/10 dark:bg-[#181e28]/90 dark:text-gray-300 dark:hover:text-primary-400"
        aria-label="刷新统计"
        title="同步最新票据数据"
        :disabled="loading"
        @click="emit('refresh')"
      >
        <RefreshCw :class="{ 'animate-spin': loading }" class="h-4 w-4" />
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { RefreshCw, RotateCcw, TrainFront, Plane } from "lucide-vue-next";

defineProps<{
  years: number[];
  passengers: string[];
  loading?: boolean;
}>();

const period = defineModel<string>("period", { required: true });
const passenger = defineModel<string>("passenger", { required: true });
const transport = defineModel<string>("transport", { required: true });
const emit = defineEmits<{ refresh: [] }>();

const modeOptions = [
  { key: "all", label: "全部", icon: null },
  { key: "highspeed", label: "高铁", icon: TrainFront },
  { key: "normal", label: "普速", icon: TrainFront },
  { key: "flight", label: "飞机", icon: Plane },
] as const;

const hasActiveFilter = computed(
  () =>
    period.value !== "all" ||
    Boolean(passenger.value) ||
    transport.value !== "all",
);

function resetAll() {
  period.value = "all";
  passenger.value = "";
  transport.value = "all";
}
</script>

<style scoped>
.stats-pill-select :deep(.el-select__wrapper) {
  min-height: 36px;
  border-radius: 9999px;
  padding-inline: 12px;
  font-size: 12px;
  background: color-mix(in srgb, var(--ts-color-surface) 88%, transparent);
  box-shadow: 0 0 0 1px var(--ts-color-border) inset !important;
}
.stats-pill-select :deep(.el-select__wrapper:hover),
.stats-pill-select :deep(.el-select__wrapper.is-focused) {
  box-shadow: 0 0 0 1px var(--theme-primary) inset !important;
}
@media (max-width: 639px) {
  .stats-filter-deck {
    width: 100%;
  }
  .stats-filter-deck > div:first-child {
    width: 100%;
    justify-content: space-between;
  }
  .stats-filter-deck > div:last-child {
    width: 100%;
  }
}
</style>
