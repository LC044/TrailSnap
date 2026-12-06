<template>
  <AppPage size="wide" class="ticket-dashboard ts-page-content pb-12">
    <!-- ================= 1. EDITORIAL HEADER & FILTER DECK ================= -->
    <header class="mb-5 flex flex-wrap items-center justify-between gap-4">
      <div class="flex items-center gap-3 min-w-0">
        <BackButton label="返回列表" @click="goBack" />
        <div class="min-w-0">
          <h1 class="journal-page-title">出行概览</h1>
        </div>
      </div>

      <TicketStatisticsFilters
        v-model:period="period"
        v-model:passenger="passenger"
        v-model:transport="transport"
        :years="years"
        :passengers="passengers"
        :loading="store.loading"
        @refresh="refresh"
      />
    </header>

    <!-- Custom Date Range Bar -->
    <Transition name="fade-slide">
      <div
        v-if="period === 'custom'"
        class="mb-5 flex flex-wrap items-center gap-3 rounded-2xl border border-gray-200/80 bg-white/85 px-4 py-3 shadow-sm backdrop-blur-md dark:border-white/[0.08] dark:bg-[#161c26]/90"
      >
        <span class="text-xs font-medium text-gray-500 dark:text-gray-400">
          自定义统计区间：
        </span>
        <UnifiedDatePicker
          v-model="dateRange"
          type="daterange"
          value-format="YYYY-MM-DD"
          range-separator="至"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          aria-label="自定义日期范围"
          class="w-full sm:w-[290px]"
        />
      </div>
    </Transition>

    <!-- Error Banner -->
    <div
      v-if="store.error"
      class="ts-surface mb-5 flex items-center justify-between gap-3 p-4 text-sm"
      role="alert"
    >
      <span>{{ store.error }}</span>
      <button
        class="ts-button ts-button-secondary ts-button-sm"
        @click="refresh"
      >
        重试
      </button>
    </div>

    <!-- Loading Skeleton -->
    <div
      v-if="store.loading && !store.items.length"
      class="grid gap-4 sm:grid-cols-2 xl:grid-cols-5"
      role="status"
      aria-label="正在加载统计"
    >
      <div
        v-for="n in 5"
        :key="n"
        class="h-36 animate-pulse rounded-[24px] bg-white/70 dark:bg-white/[0.04]"
      />
    </div>

    <template v-else>
      <!-- ================= 2. THE GRAND ODYSSEY BENTO MONUMENT ================= -->
      <section
        class="mb-5 grid grid-cols-1 gap-4 xl:grid-cols-12"
        :aria-busy="store.loading"
        aria-label="核心出行指标"
      >
        <!-- Flagship Hero Card: Total Mileage & Cosmic Scale Gauge -->
        <div
          data-testid="metric-distance"
          class="odyssey-flagship relative overflow-hidden rounded-[26px] border border-gray-200/85 bg-white/95 p-5 sm:p-6 shadow-[0_8px_30px_rgb(15_23_42/0.05)] xl:col-span-5 flex flex-col justify-between dark:border-white/[0.08] dark:bg-[#151b25]/95 dark:shadow-[0_16px_42px_rgb(0_0_0/0.35)]"
        >
          <!-- Ambient Glow & Grid -->
          <div class="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
            <div class="flagship-grid absolute inset-0 opacity-35 dark:opacity-15" />
            <div
              class="absolute -right-14 -top-16 h-52 w-52 rounded-full blur-3xl"
              :style="{ background: `radial-gradient(circle, rgba(${currentTheme.rgb}, 0.24) 0%, transparent 70%)` }"
            />
          </div>

          <div class="relative z-10">
            <div class="flex items-center justify-between gap-2">
              <div class="inline-flex items-center gap-2">
                <span class="flex h-8 w-8 items-center justify-center rounded-xl bg-primary-50 text-primary-600 dark:bg-primary-900/25 dark:text-primary-400">
                  <Route class="h-4 w-4" />
                </span>
                <h2 class="text-xs font-semibold tracking-wide text-gray-500 dark:text-gray-400">
                  累计里程
                </h2>
              </div>
              <span
                v-if="equatorLaps >= 0.1"
                class="rounded-full bg-primary-50 px-2.5 py-0.5 font-mono text-[11px] font-bold text-primary-600 dark:bg-primary-900/25 dark:text-primary-400"
              >
                绕地球赤道 {{ equatorLaps.toFixed(2) }} 圈
              </span>
            </div>

            <div class="mt-4 flex items-baseline gap-2">
              <span class="metric-value font-mono text-3xl sm:text-4xl md:text-[42px] font-black leading-none tracking-tight text-gray-900 dark:text-white">
                {{ formatNumber(animatedDistance) }}
              </span>
              <span class="font-mono text-sm font-medium text-gray-400 dark:text-gray-500">
                km
              </span>
            </div>
          </div>

          <!-- Cosmic Scale Progress Track (Earth / Moon / Round-Trip) -->
          <div class="relative z-10 mt-6 rounded-2xl border border-gray-100 bg-gray-50/85 p-3.5 dark:border-white/[0.06] dark:bg-black/25">
            <div class="flex items-center justify-between text-[11px]">
              <span class="font-medium text-gray-600 dark:text-gray-300">
                {{ cosmicScale.title }}
              </span>
              <span class="font-mono font-bold text-primary-600 dark:text-primary-400">
                {{ cosmicScale.percentText }}
              </span>
            </div>

            <div class="relative my-2.5 h-2 w-full overflow-hidden rounded-full bg-gray-200/80 dark:bg-white/10">
              <div
                class="h-full rounded-full transition-all duration-700 ease-out"
                :style="{
                  width: `${cosmicScale.barPercent}%`,
                  background: `linear-gradient(90deg, ${currentTheme.primary}, ${currentTheme.secondary})`,
                }"
              />
            </div>

            <div class="flex items-center justify-between font-mono text-[10px] text-gray-400 dark:text-gray-500">
              <span>{{ cosmicScale.leftLabel }}</span>
              <span>{{ cosmicScale.rightLabel }}</span>
            </div>
          </div>
        </div>

        <!-- 4 Companion Telemetry Bento Tiles -->
        <div class="grid grid-cols-2 gap-3.5 sm:gap-4 xl:col-span-7">
          <!-- 1. Trips Count -->
          <div
            data-testid="metric-count"
            class="group relative flex flex-col justify-between overflow-hidden rounded-[24px] border border-gray-200/85 bg-white/95 p-4 sm:p-5 shadow-[0_4px_20px_rgb(15_23_42/0.03)] transition-all hover:border-gray-300 dark:border-white/[0.08] dark:bg-[#151b25]/95 dark:hover:border-white/[0.15]"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="text-xs font-medium text-gray-500 dark:text-gray-400">行程段数</span>
              <span class="flex h-7 w-7 items-center justify-center rounded-lg bg-sky-500/10 text-sky-600 dark:bg-sky-400/15 dark:text-sky-300">
                <Tickets class="h-3.5 w-3.5" />
              </span>
            </div>
            <div class="my-3 flex items-baseline gap-1.5">
              <span class="metric-value font-mono text-2xl sm:text-3xl font-extrabold tracking-tight text-gray-900 dark:text-white">
                {{ formatNumber(animatedCount) }}
              </span>
              <span class="text-xs text-gray-400 dark:text-gray-500">段</span>
            </div>
            <div class="border-t border-gray-100 pt-2 text-[11px] text-gray-500 dark:border-white/[0.06] dark:text-gray-400">
              出行 <strong>{{ summary.days }}</strong> 天 · 单程平均 <strong>{{ avgDistance }}</strong> km
            </div>
          </div>

          <!-- 2. Transit Hours -->
          <div
            data-testid="metric-duration"
            class="group relative flex flex-col justify-between overflow-hidden rounded-[24px] border border-gray-200/85 bg-white/95 p-4 sm:p-5 shadow-[0_4px_20px_rgb(15_23_42/0.03)] transition-all hover:border-gray-300 dark:border-white/[0.08] dark:bg-[#151b25]/95 dark:hover:border-white/[0.15]"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="text-xs font-medium text-gray-500 dark:text-gray-400">乘坐时长</span>
              <span class="flex h-7 w-7 items-center justify-center rounded-lg bg-amber-500/10 text-amber-600 dark:bg-amber-400/15 dark:text-amber-300">
                <Clock class="h-3.5 w-3.5" />
              </span>
            </div>
            <div class="my-3 flex items-baseline gap-1.5">
              <span class="metric-value font-mono text-2xl sm:text-3xl font-extrabold tracking-tight text-gray-900 dark:text-white">
                {{ formatNumber(animatedHours) }}
              </span>
              <span class="text-xs text-gray-400 dark:text-gray-500">小时</span>
            </div>
            <div class="border-t border-gray-100 pt-2 text-[11px] text-gray-500 dark:border-white/[0.06] dark:text-gray-400">
              约合 <strong>{{ transitDays }}</strong> 天在路上
            </div>
          </div>

          <!-- 3. Cities Covered -->
          <div
            data-testid="metric-cities"
            class="group relative flex flex-col justify-between overflow-hidden rounded-[24px] border border-gray-200/85 bg-white/95 p-4 sm:p-5 shadow-[0_4px_20px_rgb(15_23_42/0.03)] transition-all hover:border-gray-300 dark:border-white/[0.08] dark:bg-[#151b25]/95 dark:hover:border-white/[0.15]"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="text-xs font-medium text-gray-500 dark:text-gray-400">覆盖城市</span>
              <span class="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600 dark:bg-emerald-400/15 dark:text-emerald-300">
                <MapPin class="h-3.5 w-3.5" />
              </span>
            </div>
            <div class="my-3 flex items-baseline gap-1.5">
              <span class="metric-value font-mono text-2xl sm:text-3xl font-extrabold tracking-tight text-gray-900 dark:text-white">
                {{ formatNumber(animatedCities) }}
              </span>
              <span class="text-xs text-gray-400 dark:text-gray-500">座</span>
            </div>
            <div class="truncate border-t border-gray-100 pt-2 text-[11px] text-gray-500 dark:border-white/[0.06] dark:text-gray-400">
              <template v-if="summary.arrivals[0]">
                去得最多：<strong>{{ summary.arrivals[0].name }}</strong> ({{ summary.arrivals[0].count }}次)
              </template>
              <template v-else>暂无城市记录</template>
            </div>
          </div>

          <!-- 4. Ticket Fare -->
          <div
            data-testid="metric-amount"
            class="group relative flex flex-col justify-between overflow-hidden rounded-[24px] border border-gray-200/85 bg-white/95 p-4 sm:p-5 shadow-[0_4px_20px_rgb(15_23_42/0.03)] transition-all hover:border-gray-300 dark:border-white/[0.08] dark:bg-[#151b25]/95 dark:hover:border-white/[0.15]"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="text-xs font-medium text-gray-500 dark:text-gray-400">票面金额</span>
              <span class="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-500/10 text-indigo-600 dark:bg-indigo-400/15 dark:text-indigo-300">
                <Wallet class="h-3.5 w-3.5" />
              </span>
            </div>
            <div class="my-3 flex items-baseline gap-1 min-w-0">
              <span class="metric-value truncate font-mono text-xl sm:text-2xl md:text-[28px] font-extrabold tracking-tight text-gray-900 dark:text-white">
                {{ formattedAmount }}
              </span>
              <span class="shrink-0 text-xs text-gray-400 dark:text-gray-500">元</span>
            </div>
            <div class="truncate border-t border-gray-100 pt-2 text-[11px] text-gray-500 dark:border-white/[0.06] dark:text-gray-400">
              单程均价 <strong>¥{{ avgFare }}</strong> · 公里成本 <strong>¥{{ costPerKm }}</strong>
            </div>
          </div>
        </div>
      </section>

      <!-- ================= 3. CARTOGRAPHIC ROUTE ATLAS ================= -->
      <TicketRouteExplorer
        ref="routeExplorer"
        v-model:selection="mapSelection"
        :summary="summary"
      >
        <template #filters>
          <TicketStatisticsFilters
            v-model:period="period"
            v-model:passenger="passenger"
            v-model:transport="transport"
            :years="years"
            :passengers="passengers"
            :loading="store.loading"
            @refresh="refresh"
          />
          <UnifiedDatePicker
            v-if="period === 'custom'"
            v-model="dateRange"
            type="daterange"
            value-format="YYYY-MM-DD"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            aria-label="自定义日期范围"
            class="w-full sm:w-[270px]"
          />
        </template>
      </TicketRouteExplorer>

      <!-- ================= 4. RHYTHM TREND + 3D MODE SPECTRUM ================= -->
      <div class="mb-5 grid grid-cols-1 gap-5 xl:grid-cols-12">
        <!-- Monthly Trend Card (7 cols) -->
        <section
          class="overflow-hidden rounded-[24px] border border-gray-200/85 bg-white/95 p-5 sm:p-6 shadow-[0_6px_24px_rgb(15_23_42/0.04)] xl:col-span-7 dark:border-white/[0.08] dark:bg-[#151b25]/95"
        >
          <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 class="text-base font-bold tracking-tight text-gray-900 dark:text-white">
                出行趋势
              </h2>
              <p v-if="peakMonthLabel" class="mt-0.5 text-xs text-gray-400 dark:text-gray-500">
                最高月份：{{ peakMonthLabel }}
              </p>
            </div>

            <div
              class="inline-flex items-center rounded-xl bg-gray-100/90 p-0.5 dark:bg-white/[0.06]"
              role="group"
              aria-label="趋势指标"
            >
              <button
                v-for="item in trendMetrics"
                :key="item.key"
                type="button"
                :aria-pressed="trendMetric === item.key"
                class="rounded-[9px] px-3 py-1.5 text-xs font-semibold transition-all"
                :class="
                  trendMetric === item.key
                    ? 'bg-white text-primary-600 shadow-sm dark:bg-[#242c3a] dark:text-primary-400'
                    : 'text-gray-500 hover:text-gray-800 dark:text-gray-400'
                "
                @click="trendMetric = item.key"
              >
                {{ item.label }}
              </button>
            </div>
          </div>

          <div class="h-[250px] w-full">
            <StatisticsChart :option="trendOption" label="月度出行趋势" />
          </div>
        </section>

        <!-- Transport Mode Spectrum Card (5 cols) -->
        <section
          class="flex flex-col justify-between overflow-hidden rounded-[24px] border border-gray-200/85 bg-white/95 p-5 sm:p-6 shadow-[0_6px_24px_rgb(15_23_42/0.04)] xl:col-span-5 dark:border-white/[0.08] dark:bg-[#151b25]/95"
        >
          <div>
            <h2 class="text-base font-bold tracking-tight text-gray-900 dark:text-white">
              交通方式
            </h2>
            <p class="mt-0.5 text-xs text-gray-400 dark:text-gray-500">
              按行程段数、里程与票价统计
            </p>
          </div>

          <div class="mt-3 flex flex-col sm:flex-row items-center gap-4">
            <!-- Donut Plot -->
            <div class="relative h-[175px] w-[175px] shrink-0">
              <StatisticsChart :option="modeOption" label="交通方式分布" />
              <div class="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                <strong class="font-mono text-2xl font-black text-gray-900 dark:text-white">
                  {{ formatNumber(summary.count) }}
                </strong>
                <span class="text-[10px] text-gray-400 dark:text-gray-500">总行程段</span>
              </div>
            </div>

            <!-- 3-Dimension Mode Cards -->
            <ul class="w-full flex-1 space-y-2.5">
              <li
                v-for="(mode, index) in summary.modes"
                :key="mode.key"
                class="rounded-xl border border-gray-100 bg-gray-50/75 px-3 py-2.5 transition-colors hover:border-gray-200 dark:border-white/[0.06] dark:bg-white/[0.03]"
              >
                <div class="flex items-center justify-between text-xs">
                  <span class="inline-flex items-center gap-2 font-semibold text-gray-800 dark:text-gray-200">
                    <i
                      class="h-2.5 w-2.5 rounded-full"
                      :style="{ background: palette[index] }"
                    />
                    {{ mode.label }}
                  </span>
                  <span class="font-mono font-bold text-gray-900 dark:text-white">
                    {{ mode.count }} 段
                    <small class="ml-1 font-normal text-gray-400 dark:text-gray-500">
                      ({{ percentage(mode.count, summary.count) }}%)
                    </small>
                  </span>
                </div>
                <div class="mt-1 flex items-center justify-between font-mono text-[10px] text-gray-400 dark:text-gray-500">
                  <span>{{ formatNumber(Math.round(mode.distance)) }} km</span>
                  <span>¥{{ formatNumber(Math.round(mode.amount)) }}</span>
                </div>
              </li>
            </ul>
          </div>
        </section>
      </div>

      <!-- ================= 5. DUAL CORRIDOR & CITY LEADERBOARD ================= -->
      <section
        class="mb-5 overflow-hidden rounded-[24px] border border-gray-200/85 bg-white/95 p-5 sm:p-6 shadow-[0_6px_24px_rgb(15_23_42/0.04)] dark:border-white/[0.08] dark:bg-[#151b25]/95"
      >
        <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div class="flex items-center gap-2">
            <div class="inline-flex rounded-xl bg-gray-100/90 p-0.5 dark:bg-white/[0.06]">
              <button
                type="button"
                :aria-pressed="rankingTab === 'routes'"
                class="rounded-[9px] px-3.5 py-1.5 text-xs sm:text-sm font-bold transition-all"
                :class="
                  rankingTab === 'routes'
                    ? 'bg-white text-gray-900 shadow-sm dark:bg-[#242c3a] dark:text-white'
                    : 'text-gray-500 hover:text-gray-800 dark:text-gray-400'
                "
                @click="rankingTab = 'routes'"
              >
                高频路线
              </button>
              <button
                type="button"
                :aria-pressed="rankingTab === 'cities'"
                class="rounded-[9px] px-3.5 py-1.5 text-xs sm:text-sm font-bold transition-all"
                :class="
                  rankingTab === 'cities'
                    ? 'bg-white text-gray-900 shadow-sm dark:bg-[#242c3a] dark:text-white'
                    : 'text-gray-500 hover:text-gray-800 dark:text-gray-400'
                "
                @click="rankingTab = 'cities'"
              >
                到达城市
              </button>
            </div>
            <span class="hidden md:inline text-xs text-gray-400 dark:text-gray-500">
              · 点击可在上方地图中高亮查看
            </span>
          </div>

          <el-checkbox
            v-if="rankingTab === 'routes'"
            v-model="mergeReturns"
            size="small"
          >
            往返方向合并统计
          </el-checkbox>
        </div>

        <ol
          v-if="rankingRows.length"
          class="grid grid-cols-1 gap-2.5 md:grid-cols-2 md:gap-x-6"
        >
          <li v-for="(row, index) in rankingRows" :key="row.name">
            <button
              type="button"
              class="group flex w-full items-center gap-3 rounded-2xl border px-3.5 py-2.5 text-left transition-all"
              :class="
                sameMapSelection(mapSelection, row.selection)
                  ? 'border-primary-500 bg-primary-50/60 dark:border-primary-500 dark:bg-primary-900/20'
                  : 'border-gray-100 bg-gray-50/60 hover:border-gray-200 hover:bg-white dark:border-white/[0.05] dark:bg-white/[0.02] dark:hover:bg-white/[0.05]'
              "
              :aria-label="`在地图查看${row.name}`"
              :aria-pressed="sameMapSelection(mapSelection, row.selection)"
              @click="selectRanking(row)"
            >
              <span
                class="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg font-mono text-[11px] font-bold"
                :class="medalClass(index)"
              >
                {{ String(index + 1).padStart(2, '0') }}
              </span>

              <div class="min-w-0 flex-1">
                <div class="flex items-center justify-between gap-2 text-xs sm:text-sm">
                  <span class="truncate font-semibold text-gray-900 group-hover:text-primary-600 dark:text-white dark:group-hover:text-primary-400">
                    {{ row.name }}
                  </span>
                  <strong class="shrink-0 font-mono text-xs font-bold text-gray-800 dark:text-gray-200">
                    {{ row.count }} <small class="font-normal text-gray-400 dark:text-gray-500">次</small>
                  </strong>
                </div>
                <div class="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-gray-200/70 dark:bg-white/[0.08]">
                  <div
                    class="h-full rounded-full transition-all duration-500"
                    :style="{
                      width: `${percentage(row.count, rankingRows[0]!.count)}%`,
                      background:
                        index === 0
                          ? `linear-gradient(90deg, ${currentTheme.primary}, ${currentTheme.secondary})`
                          : `rgba(${currentTheme.rgb}, 0.72)`,
                    }"
                  />
                </div>
              </div>
            </button>
          </li>
        </ol>
        <div v-else class="py-12 text-center text-xs text-gray-400 dark:text-gray-500">
          当前筛选下暂无排行数据
        </div>

        <div class="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-gray-100 pt-3.5 text-xs text-gray-500 dark:border-white/[0.06] dark:text-gray-400">
          <div class="flex items-center gap-5">
            <span>累计出发天数 <strong class="font-mono text-gray-900 dark:text-white">{{ summary.days }}</strong> 天</span>
            <span>有效核算票根 <strong class="font-mono text-gray-900 dark:text-white">{{ summary.ticketCount }}</strong> 张</span>
          </div>
          <span v-if="mapSelection" class="text-primary-600 dark:text-primary-400 font-medium">
            当前已在地图聚焦选中项
          </span>
        </div>
      </section>

      <!-- ================= 6. EDITORIAL TRIO: CHRONOTYPE + SEATS + MEDALS ================= -->
      <div class="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <!-- Card 1: Biological Travel Clock Heatmap -->
        <section
          class="flex flex-col justify-between overflow-hidden rounded-[24px] border border-gray-200/85 bg-white/95 p-5 sm:p-6 shadow-[0_6px_24px_rgb(15_23_42/0.04)] dark:border-white/[0.08] dark:bg-[#151b25]/95"
        >
          <div class="mb-3 flex items-start justify-between gap-2">
            <div>
              <h2 class="text-base font-bold tracking-tight text-gray-900 dark:text-white">
                出发时段
              </h2>
              <p class="mt-0.5 text-xs text-gray-400 dark:text-gray-500">
                {{ chronotypeSummary }}
              </p>
            </div>
            <Flame class="h-4 w-4 shrink-0 text-primary-500 opacity-80" />
          </div>

          <div class="w-full overflow-x-auto">
            <table class="w-full border-separate border-spacing-1.5 table-fixed" aria-label="星期与出发时段分布">
              <thead>
                <tr>
                  <th class="w-9 text-left font-normal text-[10px] text-gray-400 dark:text-gray-500" />
                  <th
                    v-for="day in weekdays"
                    :key="day"
                    scope="col"
                    class="pb-1 text-center font-mono text-[11px] font-medium text-gray-400 dark:text-gray-500"
                  >
                    {{ day }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(label, slot) in timeSlots" :key="label">
                  <th
                    scope="row"
                    class="pr-1 text-left text-[11px] font-medium text-gray-500 dark:text-gray-400"
                  >
                    {{ label }}
                  </th>
                  <td v-for="(day, index) in weekdays" :key="day" class="p-0">
                    <span
                      class="flex h-8 items-center justify-center rounded-lg font-mono text-[11px] font-semibold transition-transform hover:scale-105"
                      :style="heatStyle(summary.heatmap[slot]![index]!)"
                      :title="`周${day} ${label}：${summary.heatmap[slot]![index]} 次`"
                    >
                      {{ summary.heatmap[slot]![index] || '' }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <!-- Card 2: Cabin & Seat Preferences -->
        <section
          class="flex flex-col justify-between overflow-hidden rounded-[24px] border border-gray-200/85 bg-white/95 p-5 sm:p-6 shadow-[0_6px_24px_rgb(15_23_42/0.04)] dark:border-white/[0.08] dark:bg-[#151b25]/95"
        >
          <div class="mb-3 flex items-start justify-between gap-2">
            <div>
              <h2 class="text-base font-bold tracking-tight text-gray-900 dark:text-white">
                席别偏好
              </h2>
              <p class="mt-0.5 text-xs text-gray-400 dark:text-gray-500">
                火车座位与卧铺统计
              </p>
            </div>
            <Armchair class="h-4 w-4 shrink-0 text-primary-500 opacity-80" />
          </div>

          <ul
            v-if="summary.seats.length"
            class="my-auto max-h-[190px] space-y-3 overflow-y-auto pr-1"
          >
            <li
              v-for="seat in summary.seats"
              :key="seat.name"
              class="space-y-1"
            >
              <div class="flex items-center justify-between text-xs">
                <span class="font-semibold text-gray-700 dark:text-gray-200">
                  {{ seat.name }}
                </span>
                <span class="font-mono text-[11px] text-gray-500 dark:text-gray-400">
                  {{ seat.count }} 张 · <strong>{{ percentage(seat.count, seatTotal) }}%</strong>
                </span>
              </div>
              <div class="h-2 w-full overflow-hidden rounded-full bg-gray-100 dark:bg-white/[0.07]">
                <div
                  class="h-full rounded-full transition-all duration-500"
                  :style="{
                    width: `${percentage(seat.count, seatTotal)}%`,
                    background: `rgba(${currentTheme.rgb}, 0.8)`,
                  }"
                />
              </div>
            </li>
          </ul>
          <div v-else class="my-auto py-8 text-center text-xs text-gray-400 dark:text-gray-500">
            暂无铁路席别记录
          </div>
        </section>

        <!-- Card 3: Legendary Odyssey Record Medals -->
        <section
          class="flex flex-col justify-between overflow-hidden rounded-[24px] border border-gray-200/85 bg-white/95 p-5 sm:p-6 shadow-[0_6px_24px_rgb(15_23_42/0.04)] dark:border-white/[0.08] dark:bg-[#151b25]/95"
        >
          <div class="mb-3 flex items-start justify-between gap-2">
            <div>
              <h2 class="text-base font-bold tracking-tight text-gray-900 dark:text-white">
                旅途纪录
              </h2>
              <p class="mt-0.5 text-xs text-gray-400 dark:text-gray-500">
                单程距离、时长与车次之最
              </p>
            </div>
            <Trophy class="h-4 w-4 shrink-0 text-amber-500" />
          </div>

          <div class="my-auto space-y-2.5">
            <!-- Record 1: Longest Distance -->
            <component
              :is="summary.longestDistance ? RouterLink : 'div'"
              v-bind="summary.longestDistance ? { to: ticketLink(summary.longestDistance.ticket) } : {}"
              class="block rounded-2xl border border-gray-100 bg-gray-50/80 p-3 transition-colors hover:border-primary-500/40 dark:border-white/[0.06] dark:bg-white/[0.03]"
            >
              <div class="flex items-center justify-between text-[11px] text-gray-400 dark:text-gray-500">
                <span>最远单程</span>
                <span v-if="summary.longestDistance?.ticket.code" class="font-mono font-bold text-primary-600 dark:text-primary-400">
                  {{ summary.longestDistance.ticket.code }}
                </span>
              </div>
              <div class="mt-1 flex items-baseline justify-between gap-2">
                <strong class="truncate text-sm font-bold text-gray-900 dark:text-white" :title="longestRoute">
                  {{ longestRoute }}
                </strong>
                <span class="shrink-0 font-mono text-xs font-bold text-gray-700 dark:text-gray-200">
                  {{ summary.longestDistance ? `${formatNumber(summary.longestDistance.distance)} km` : '—' }}
                </span>
              </div>
            </component>

            <!-- Record 2: Longest Duration -->
            <component
              :is="summary.longestDuration ? RouterLink : 'div'"
              v-bind="summary.longestDuration ? { to: ticketLink(summary.longestDuration.ticket) } : {}"
              class="block rounded-2xl border border-gray-100 bg-gray-50/80 p-3 transition-colors hover:border-primary-500/40 dark:border-white/[0.06] dark:bg-white/[0.03]"
            >
              <div class="flex items-center justify-between text-[11px] text-gray-400 dark:text-gray-500">
                <span>最久乘坐</span>
                <span v-if="summary.longestDuration" class="truncate max-w-[140px]">
                  {{ summary.longestDuration.from }} → {{ summary.longestDuration.to }}
                </span>
              </div>
              <div class="mt-1 flex items-baseline justify-between gap-2">
                <strong class="text-sm font-bold text-gray-900 dark:text-white">
                  {{ formatTravelDuration(summary.longestDuration?.duration || 0) }}
                </strong>
                <span v-if="summary.longestDuration?.ticket.code" class="font-mono text-xs font-semibold text-gray-500 dark:text-gray-400">
                  {{ summary.longestDuration.ticket.code }}
                </span>
              </div>
            </component>

            <!-- Record 3: Most Frequent Train/Flight Code -->
            <div
              class="rounded-2xl border border-gray-100 bg-gray-50/80 p-3 dark:border-white/[0.06] dark:bg-white/[0.03]"
            >
              <div class="flex items-center justify-between text-[11px] text-gray-400 dark:text-gray-500">
                <span>最常乘车次/航班</span>
                <span>高频班次</span>
              </div>
              <div class="mt-1 flex items-baseline justify-between gap-2">
                <strong class="font-mono text-sm font-bold text-gray-900 dark:text-white">
                  {{ summary.codes[0]?.name || '—' }}
                </strong>
                <span class="font-mono text-xs font-bold text-primary-600 dark:text-primary-400">
                  {{ summary.codes[0] ? `共 ${summary.codes[0].count} 次` : '—' }}
                </span>
              </div>
            </div>
          </div>
        </section>
      </div>
    </template>
  </AppPage>
</template>

<script setup lang="ts">
import { computed, ref, shallowRef, watch, onMounted, onBeforeUnmount } from "vue";
import { RouterLink } from "vue-router";
import type { EChartsCoreOption } from "echarts/core";
import {
  Route,
  MapPin,
  Clock,
  Tickets,
  Wallet,
  Flame,
  Armchair,
  Trophy,
} from "lucide-vue-next";
import AppPage from "@/components/ui/AppPage.vue";
import BackButton from "@/components/ui/BackButton.vue";
import UnifiedDatePicker from "@/components/ui/UnifiedDatePicker.vue";
import StatisticsChart from "./components/StatisticsChart.vue";
import TicketRouteExplorer from "./components/TicketRouteExplorer.vue";
import TicketStatisticsFilters from "./components/TicketStatisticsFilters.vue";
import { sameMapSelection, type MapSelection } from "@/utils/ticketMap";
import { useTicketWalletStore } from "@/stores/ticketWalletStore";
import { injectTheme } from "@/composables/useTheme";
import { useAppBack } from "@/composables/useAppBack";
import { ticketLink } from "@/types/ticketWallet";
import { ticketStatisticsApi } from "@/api/ticketStatistics";
import {
  aggregateTicketStatistics,
  formatTravelDuration,
  ticketDate,
  transportKinds,
  type TrendMetric,
} from "@/utils/ticketStatistics";

const store = useTicketWalletStore();
const { currentTheme, isDarkMode } = injectTheme();
const goBack = useAppBack("/ticket");

const period = ref("all");
const passenger = ref("");
const transport = ref("all");
const dateRange = ref<[string, string] | null>(null);

const trendMetrics = [
  { key: "count", label: "次数" },
  { key: "distance", label: "里程" },
  { key: "amount", label: "金额" },
] as const;
const trendMetric = ref<TrendMetric>("count");
const rankingTab = ref<"routes" | "cities">("routes");
const mergeReturns = ref(true);
const mapSelection = ref<MapSelection>(null);
const routeExplorer = ref<InstanceType<typeof TicketRouteExplorer>>();

function selectRanking(row: { selection: MapSelection }) {
  mapSelection.value = sameMapSelection(mapSelection.value, row.selection)
    ? null
    : row.selection;
  routeExplorer.value?.focus();
}

const stations = shallowRef(new Map<string, string>());

const years = computed(() =>
  [
    ...new Set(
      store.items
        .map((item) => ticketDate(item.date_time)?.year)
        .filter((year): year is number => !!year),
    ),
  ].sort((a, b) => b - a),
);

const passengers = computed(() =>
  [...new Set(store.items.map((item) => item.name).filter(Boolean))].sort(
    (a, b) => a.localeCompare(b, "zh-CN"),
  ),
);

const summary = computed(() =>
  aggregateTicketStatistics(
    store.items,
    {
      year: /^\d{4}$/.test(period.value) ? Number(period.value) : null,
      start: period.value === "custom" ? dateRange.value?.[0] : undefined,
      end: period.value === "custom" ? dateRange.value?.[1] : undefined,
      passenger: passenger.value,
      transport: transport.value,
    },
    store.stats,
    stations.value,
    mergeReturns.value,
  ),
);

const formatNumber = (value: number) =>
  value.toLocaleString("zh-CN", { maximumFractionDigits: 1 });

const percentage = (value: number, total: number) =>
  total > 0 ? Math.round((value / total) * 1000) / 10 : 0;

// Derived Storytelling Telemetry
const equatorLaps = computed(() => summary.value.distance / 40075);

const cosmicScale = computed(() => {
  const km = summary.value.distance;
  const EARTH_CIRCUMFERENCE = 40075;
  const EARTH_TO_MOON = 384400;
  const EARTH_MOON_ROUNDTRIP = 768800;

  if (km > EARTH_TO_MOON) {
    const pct = Math.min(100, (km / EARTH_MOON_ROUNDTRIP) * 100);
    return {
      title: "地月往返距离进度（已超过单程地月距离）",
      percentText: `${((km / EARTH_MOON_ROUNDTRIP) * 100).toFixed(1)}%`,
      barPercent: Math.max(4, pct),
      leftLabel: "地球出发",
      rightLabel: "地月往返 768,800 km",
    };
  }
  if (km > EARTH_CIRCUMFERENCE) {
    const pct = Math.min(100, (km / EARTH_TO_MOON) * 100);
    return {
      title: "地月单程距离进度",
      percentText: `${pct.toFixed(1)}%`,
      barPercent: Math.max(4, pct),
      leftLabel: "地球",
      rightLabel: "月球 384,400 km",
    };
  }
  const pct = Math.min(100, (km / EARTH_CIRCUMFERENCE) * 100);
  return {
    title: "绕地球赤道一周进度",
    percentText: `${pct.toFixed(1)}%`,
    barPercent: Math.max(3, pct),
    leftLabel: "0 km",
    rightLabel: "赤道一周 40,075 km",
  };
});

const avgDistance = computed(() =>
  summary.value.count > 0
    ? Math.round(summary.value.distance / summary.value.count).toLocaleString("zh-CN")
    : "0",
);

const transitDays = computed(() =>
  (summary.value.duration / 60 / 24).toFixed(1),
);

const formattedAmount = computed(() =>
  summary.value.amount.toLocaleString("zh-CN", {
    maximumFractionDigits: 2,
  }),
);

const avgFare = computed(() =>
  summary.value.ticketCount > 0
    ? Math.round(summary.value.amount / summary.value.ticketCount).toLocaleString("zh-CN")
    : "0",
);

const costPerKm = computed(() =>
  summary.value.distance > 0
    ? (summary.value.amount / summary.value.distance).toFixed(2)
    : "0.00",
);

// Smooth Odometer Tweening on Filter Change
const reducedMotion = ref(false);
const animatedDistance = ref(0);
const animatedCount = ref(0);
const animatedHours = ref(0);
const animatedCities = ref(0);

let rafId = 0;
function runOdometer() {
  cancelAnimationFrame(rafId);
  const tDist = summary.value.distance;
  const tCnt = summary.value.count;
  const tHrs = Math.round((summary.value.duration / 60) * 10) / 10;
  const tCit = summary.value.cityCount;

  if (reducedMotion.value) {
    animatedDistance.value = tDist;
    animatedCount.value = tCnt;
    animatedHours.value = tHrs;
    animatedCities.value = tCit;
    return;
  }

  const sDist = animatedDistance.value;
  const sCnt = animatedCount.value;
  const sHrs = animatedHours.value;
  const sCit = animatedCities.value;
  const start = performance.now();
  const dur = 540;

  const step = (now: number) => {
    const p = Math.min(1, (now - start) / dur);
    const e = 1 - Math.pow(1 - p, 3);
    animatedDistance.value = Math.round(sDist + (tDist - sDist) * e);
    animatedCount.value = Math.round(sCnt + (tCnt - sCnt) * e);
    animatedHours.value = Math.round((sHrs + (tHrs - sHrs) * e) * 10) / 10;
    animatedCities.value = Math.round(sCit + (tCit - sCit) * e);
    if (p < 1) rafId = requestAnimationFrame(step);
  };
  rafId = requestAnimationFrame(step);
}

watch(
  () => [
    summary.value.distance,
    summary.value.count,
    summary.value.duration,
    summary.value.cityCount,
  ],
  runOdometer,
  { immediate: true },
);

// Peak Month Insight
const peakMonthLabel = computed(() => {
  const metric = trendMetric.value;
  let bestMonth = "";
  let bestVal = 0;
  for (const row of summary.value.months) {
    const sum = transportKinds.reduce(
      (acc, m) => acc + row.modes[m.key][metric],
      0,
    );
    if (sum > bestVal) {
      bestVal = sum;
      bestMonth = row.month;
    }
  }
  if (!bestMonth || bestVal <= 0) return "";
  const unit = metric === "count" ? "段" : metric === "distance" ? "km" : "元";
  return `${bestMonth.replace("-", ".")}（单月 ${formatNumber(Math.round(bestVal * 10) / 10)} ${unit}）`;
});

const rankingRows = computed(() =>
  (rankingTab.value === "routes"
    ? summary.value.routes.map((route) => ({
        name: `${route.from} ${mergeReturns.value ? "↔" : "→"} ${route.to}`,
        count: route.count,
        selection: {
          type: "route",
          from: route.from,
          to: route.to,
          directional: !mergeReturns.value,
        } as MapSelection,
      }))
    : summary.value.arrivals.map((city) => ({
        ...city,
        selection: { type: "city", name: city.name } as MapSelection,
      }))
  ).slice(0, 8),
);

function medalClass(index: number) {
  if (index === 0)
    return "bg-amber-500/15 text-amber-600 dark:bg-amber-400/20 dark:text-amber-300";
  if (index === 1)
    return "bg-slate-400/20 text-slate-600 dark:bg-slate-400/20 dark:text-slate-300";
  if (index === 2)
    return "bg-orange-500/15 text-orange-600 dark:bg-orange-400/20 dark:text-orange-300";
  return "bg-gray-200/70 text-gray-500 dark:bg-white/[0.06] dark:text-gray-400";
}

const seatTotal = computed(() =>
  summary.value.seats.reduce((sum, seat) => sum + seat.count, 0),
);

const longestRoute = computed(() => {
  const row = summary.value.longestDistance;
  return row ? `${row.from} → ${row.to}` : "—";
});

const weekdays = ["一", "二", "三", "四", "五", "六", "日"];
const timeSlots = ["凌晨", "上午", "下午", "夜间"];

const chronotypeSummary = computed(() => {
  let maxVal = 0;
  let bestSlot = 0;
  let bestDay = 0;
  summary.value.heatmap.forEach((row, sIdx) => {
    row.forEach((cnt, dIdx) => {
      if (cnt > maxVal) {
        maxVal = cnt;
        bestSlot = sIdx;
        bestDay = dIdx;
      }
    });
  });
  if (!maxVal) return "星期与出发时段分布";
  return `周${weekdays[bestDay]}${timeSlots[bestSlot]}出发最多（${maxVal}次）`;
});

const heatMax = computed(() => Math.max(1, ...summary.value.heatmap.flat()));
const heatStyle = (count: number) => ({
  background: `rgba(${currentTheme.value.rgb}, ${count ? 0.14 + (count / heatMax.value) * 0.78 : 0.05})`,
  color:
    count / heatMax.value > 0.52 ? "#fff" : "var(--ts-color-text-secondary)",
});

const palette = computed(() => [
  currentTheme.value.primary,
  currentTheme.value.name === "emerald" ? "#f59e0b" : "#10b981",
  currentTheme.value.name === "violet" ? "#f59e0b" : "#8b5cf6",
]);

const textColor = computed(() => (isDarkMode.value ? "#94a3b8" : "#64748b"));
const gridColor = computed(() =>
  isDarkMode.value ? "rgba(148, 163, 184, 0.12)" : "rgba(148, 163, 184, 0.18)",
);

const commonOption = computed(() => ({
  animation: !reducedMotion.value,
  color: palette.value,
  textStyle: {
    fontFamily: "var(--ts-font-sans)",
    color: textColor.value,
  },
  backgroundColor: "transparent",
  tooltip: {
    confine: true,
    backgroundColor: isDarkMode.value
      ? "rgba(22, 28, 39, 0.95)"
      : "rgba(255, 255, 255, 0.96)",
    borderColor: isDarkMode.value
      ? "rgba(255, 255, 255, 0.1)"
      : "rgba(15, 23, 42, 0.08)",
    borderRadius: 12,
    padding: [8, 12],
    textStyle: {
      color: isDarkMode.value ? "#f1f5f9" : "#1e293b",
      fontSize: 12,
    },
  },
}));

const trendOption = computed<EChartsCoreOption>(() => {
  const rows = summary.value.months;
  const metric = trendMetric.value;
  const zoom = rows.length > 24;
  return {
    ...commonOption.value,
    tooltip: {
      ...commonOption.value.tooltip,
      trigger: "axis",
      axisPointer: {
        type: "shadow",
        shadowStyle: {
          color: `rgba(${currentTheme.value.rgb}, 0.06)`,
        },
      },
    },
    legend: {
      top: 0,
      right: 0,
      itemWidth: 8,
      itemHeight: 8,
      icon: "circle",
      textStyle: { color: textColor.value, fontSize: 11 },
    },
    grid: {
      left: 46,
      right: 12,
      top: 38,
      bottom: zoom ? 54 : 26,
    },
    xAxis: {
      type: "category",
      data: rows.map((row) => row.month),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        color: textColor.value,
        fontSize: 10,
        formatter: (month: string) =>
          period.value !== "all" && period.value !== "custom"
            ? `${Number(month.slice(5))}月`
            : month.replace("-", "."),
      },
    },
    yAxis: {
      type: "value",
      minInterval: metric === "count" ? 1 : undefined,
      axisLabel: { color: textColor.value, fontSize: 10 },
      splitLine: { lineStyle: { color: gridColor.value, type: "dashed" } },
      name: metric === "distance" ? "km" : metric === "amount" ? "元" : "",
      nameTextStyle: { color: textColor.value, fontSize: 10 },
    },
    dataZoom: zoom
      ? [
          {
            type: "slider",
            height: 14,
            bottom: 2,
            startValue: Math.max(0, rows.length - 24),
            endValue: rows.length - 1,
            borderColor: "transparent",
            backgroundColor: isDarkMode.value
              ? "rgba(255,255,255,0.04)"
              : "rgba(15,23,42,0.04)",
            fillerColor: `rgba(${currentTheme.value.rgb}, 0.22)`,
            handleSize: "90%",
            showDetail: false,
          },
          { type: "inside" },
        ]
      : [],
    series: transportKinds.map((mode, idx) => ({
      name: mode.label,
      type: "bar",
      stack: "transport",
      barMaxWidth: 20,
      itemStyle: {
        borderRadius: idx === transportKinds.length - 1 ? [4, 4, 0, 0] : [1, 1, 0, 0],
      },
      data: rows.map(
        (row) => Math.round(row.modes[mode.key][metric] * 100) / 100,
      ),
    })),
    graphic: summary.value.count
      ? []
      : [
          {
            type: "text",
            left: "center",
            top: "middle",
            style: { text: "暂无数据", fill: textColor.value, fontSize: 13 },
          },
        ],
  };
});

const modeOption = computed<EChartsCoreOption>(() => ({
  ...commonOption.value,
  series: [
    {
      type: "pie",
      stillShowZeroSum: false,
      radius: ["68%", "88%"],
      center: ["50%", "50%"],
      avoidLabelOverlap: true,
      label: { show: false },
      emphasis: { scaleSize: 4 },
      emptyCircleStyle: { color: gridColor.value },
      itemStyle: {
        borderRadius: 5,
        borderColor: isDarkMode.value ? "#151b25" : "#ffffff",
        borderWidth: 3,
      },
      data: summary.value.modes.map((mode, index) => ({
        name: mode.label,
        value: mode.count,
        itemStyle: { color: palette.value[index] },
      })),
    },
  ],
}));

let disposed = false;
async function refresh() {
  await store.fetch();
}

onMounted(() => {
  reducedMotion.value = window.matchMedia(
    "(prefers-reduced-motion: reduce)",
  ).matches;
  void store.fetch();
  void ticketStatisticsApi
    .stationCitiesCached()
    .then((data) => {
      if (!disposed) stations.value = data;
    })
    .catch(() => {});
});

onBeforeUnmount(() => {
  disposed = true;
  cancelAnimationFrame(rafId);
});
</script>

<style scoped>
.ticket-dashboard {
  color: var(--ts-color-text);
}
.flagship-grid {
  background-image:
    linear-gradient(to right, rgba(148, 163, 184, 0.14) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(148, 163, 184, 0.14) 1px, transparent 1px);
  background-size: 26px 26px;
  mask-image: radial-gradient(ellipse 85% 80% at 35% 30%, #000 30%, transparent 100%);
  -webkit-mask-image: radial-gradient(ellipse 85% 80% at 35% 30%, #000 30%, transparent 100%);
}
</style>
