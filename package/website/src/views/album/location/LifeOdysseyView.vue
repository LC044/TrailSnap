<template>
  <div
    ref="rootEl"
    class="life-odyssey relative flex h-full w-full flex-col overflow-hidden select-none md:flex-row"
    :class="[
      isDarkMode ? 'odyssey-dark' : 'odyssey-light',
      standalone ? 'odyssey-standalone' : 'odyssey-embedded',
      pureImmersion ? 'odyssey-immersion' : '',
    ]"
    :style="themeStyle"
    data-testid="life-odyssey-view"
  >
    <!-- ==================== STREET-LEVEL TILE MAP SUB-MODE (OPTIONAL) ==================== -->
    <div v-if="streetMapActive" class="relative flex h-full w-full flex-1 overflow-hidden">
      <LocationTrajectoryView
        :start-date="filterStartDate || startDate"
        :end-date="filterEndDate || endDate"
        level="city"
        view-mode="trajectory"
        class="h-full w-full flex-1"
      />
      <button
        type="button"
        class="odyssey-glass absolute left-3 top-14 z-40 flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold shadow-xl transition-transform hover:scale-[1.02] active:scale-95 md:left-[332px] md:top-4 2xl:left-[368px]"
        @click="streetMapActive = false"
      >
        <Sparkles class="h-3.5 w-3.5 text-amber-400" />
        <span>返回星轨累积视图</span>
      </button>
    </div>

    <!-- ==================== MAIN CARTOGRAPHIC STAGE ==================== -->
    <div v-show="!streetMapActive" ref="stageEl" class="odyssey-stage relative min-h-0 flex-1 overflow-hidden">
      <!-- High-DPI 60fps Multi-Layer Cartographic Canvas -->
      <canvas
        ref="canvasEl"
        class="block h-full w-full cursor-grab touch-none active:cursor-grabbing"
        aria-label="人生累积动态足迹路线地图"
        @pointerdown="onCanvasPointerDown"
        @pointermove="onCanvasPointerMove"
        @pointerup="onCanvasPointerUp"
        @pointercancel="onCanvasPointerUp"
        @mouseleave="hoveredCityKey = null"
        @wheel.prevent="onCanvasWheel"
      />

      <!-- Subtle Cinema Edge Vignette -->
      <div class="stage-vignette pointer-events-none absolute inset-0" aria-hidden="true" />

      <!-- ============ PURE IMMERSION FLOATING MINI PILL ============ -->
      <Transition name="odyssey-pop">
        <div
          v-if="pureImmersion"
          class="odyssey-glass absolute bottom-4 left-1/2 z-40 flex -translate-x-1/2 items-center gap-2 rounded-full px-3 py-1.5 shadow-xl"
        >
          <button
            type="button"
            class="grid h-7 w-7 place-items-center rounded-full bg-primary-500 text-white"
            :title="isPlaying ? '暂停' : '播放'"
            @click="togglePlay"
          >
            <Pause v-if="isPlaying" class="h-3.5 w-3.5" />
            <Play v-else class="ml-0.5 h-3.5 w-3.5 fill-current" />
          </button>
          <span class="font-mono text-xs font-bold tabular-nums">{{ activeStop?.dateLabel || '' }}</span>
          <span v-if="activeStop" class="max-w-[110px] truncate text-xs opacity-80">{{ activeStop.shortCity }}</span>
          <span class="h-3.5 w-px bg-gray-400/30" />
          <button
            type="button"
            class="flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold transition-colors hover:bg-gray-400/15"
            @click="pureImmersion = false"
          >
            <Eye class="h-3.5 w-3.5 text-primary-500" />
            <span>退出纯享</span>
            <kbd class="ml-0.5 hidden rounded bg-gray-500/20 px-1 text-[10px] sm:inline">Esc</kbd>
          </button>
        </div>
      </Transition>

      <!-- ============ STANDALONE TOP ORBITAL BAR (/life-odyssey) ============ -->
      <header
        v-if="standalone && !pureImmersion"
        class="pointer-events-none absolute inset-x-0 top-0 z-30 flex items-center justify-between gap-2 px-3 pt-3 md:px-5 md:pt-4"
      >
        <div class="odyssey-glass pointer-events-auto flex items-center gap-2 rounded-full px-3 py-1.5">
          <RouterLink
            to="/album/location"
            class="flex items-center gap-1.5 rounded-full px-2 py-1 text-xs font-semibold transition-colors hover:bg-black/5 dark:hover:bg-white/10"
            title="返回位置图鉴"
          >
            <ArrowLeft class="h-3.5 w-3.5" />
            <span class="hidden sm:inline">位置图鉴</span>
          </RouterLink>
          <span class="h-3.5 w-px bg-gray-400/30" aria-hidden="true" />
          <div class="flex items-center gap-1.5 pr-1">
            <span class="live-dot" :class="{ 'is-playing': isPlaying }" aria-hidden="true" />
            <span class="text-xs font-bold tracking-wide">人生行迹</span>
          </div>
        </div>

        <div class="pointer-events-auto flex items-center gap-1.5">
          <!-- Single Streamlined Top-Right Action Capsule (Lens moved to bottom playback bar to keep top airy!) -->
          <div class="odyssey-glass flex items-center gap-0.5 rounded-full p-1">
            <!-- Granular UI Visibility Popover -->
            <div ref="viewMenuRef" class="relative">
              <button
                type="button"
                class="lens-pill !h-[28px] !px-2.5"
                :class="{ 'is-active': showViewMenu }"
                title="自定义显示或隐藏页面面板"
                aria-label="界面显示设置"
                :aria-expanded="showViewMenu"
                @click="showViewMenu = !showViewMenu"
              >
                <SlidersHorizontal class="h-3.5 w-3.5" />
                <span class="hidden sm:inline">显示</span>
              </button>

              <Transition name="odyssey-pop">
                <div
                  v-if="showViewMenu"
                  class="odyssey-glass absolute right-0 top-full z-50 mt-2 w-56 rounded-2xl p-2.5 shadow-2xl"
                >
                  <div class="mb-1.5 flex items-center justify-between px-1.5">
                    <span class="text-[11px] font-bold tracking-wider uppercase opacity-70">界面元素开关</span>
                    <button
                      type="button"
                      class="text-[11px] font-semibold text-primary-500 hover:underline"
                      @click="applyMinimalPreset"
                    >
                      极简模式
                    </button>
                  </div>

                  <div class="space-y-0.5">
                    <button
                      v-for="opt in visibilityToggleItems"
                      :key="opt.key"
                      type="button"
                      class="flex w-full items-center justify-between rounded-xl px-2.5 py-1.5 text-left text-xs transition-colors hover:bg-gray-400/15"
                      :aria-pressed="opt.active"
                      @click="opt.toggle()"
                    >
                      <span>{{ opt.label }}</span>
                      <span
                        class="inline-flex h-4 w-7 items-center rounded-full p-0.5 transition-colors"
                        :class="opt.active ? 'bg-primary-500 justify-end' : 'bg-gray-400/35 justify-start'"
                      >
                        <i class="block h-3 w-3 rounded-full bg-white shadow-sm" />
                      </span>
                    </button>
                  </div>

                  <div class="mt-2 border-t border-gray-400/20 pt-2">
                    <button
                      type="button"
                      class="flex w-full items-center justify-center gap-1.5 rounded-xl bg-primary-500/15 py-1.5 text-xs font-semibold text-primary-500 transition-colors hover:bg-primary-500/25"
                      @click="showViewMenu = false; pureImmersion = true"
                    >
                      <EyeOff class="h-3.5 w-3.5" />
                      <span>一键纯享视野（隐藏全部面板）</span>
                    </button>
                  </div>
                </div>
              </Transition>
            </div>

            <button
              type="button"
              class="icon-pill !h-[28px] !w-[28px]"
              title="纯享沉浸视野（隐藏全部浮层，按 Esc 恢复）"
              aria-label="纯享沉浸视野"
              @click="pureImmersion = true"
            >
              <EyeOff class="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              class="icon-pill !h-[28px] !w-[28px]"
              :title="isDarkMode ? '切换为羊皮卷日间模式' : '切换为星图暗夜模式'"
              :aria-label="isDarkMode ? '切换日间模式' : '切换暗夜模式'"
              @click="toggleThemeMode"
            >
              <Sun v-if="isDarkMode" class="h-3.5 w-3.5" />
              <Moon v-else class="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              class="icon-pill !h-[28px] !w-[28px]"
              title="生成人生足迹纪念海报"
              aria-label="生成人生足迹纪念海报"
              @click="exportOdysseyPoster"
            >
              <Download class="h-3.5 w-3.5" />
            </button>
            <RouterLink
              to="/footprint"
              class="icon-pill !h-[28px] !w-[28px]"
              title="前往 3D 地球足迹"
              aria-label="3D 地球足迹"
            >
              <Globe2 class="h-3.5 w-3.5" />
            </RouterLink>
            <button
              type="button"
              class="lens-pill !h-[28px] !px-2.5 hidden md:inline-flex"
              :class="{ 'is-active': showDesktopDrawer }"
              title="展开或收起人生编年志侧栏"
              aria-label="展开或收起人生编年志侧栏"
              @click="toggleDrawer"
            >
              <PanelRight class="h-3.5 w-3.5" />
              <span>编年志</span>
            </button>
          </div>
        </div>
      </header>

      <!-- ============ TOP-LEFT CUMULATIVE LIFE ODOMETER HUD (COLLAPSIBLE & HIDEABLE) ============ -->
      <section
        v-if="!pureImmersion && uiPanels.hud"
        class="odyssey-glass absolute inset-x-3 z-20 flex flex-col rounded-2xl transition-all duration-200 md:right-auto md:left-5"
        :class="[
          standalone ? 'top-14 md:top-16' : 'top-[calc(var(--ts-safe-area-top,0px)+3.5rem)] lg:top-4',
          hudCollapsed ? 'gap-1.5 px-3 py-2 md:w-[340px]' : 'odyssey-hud-plaque gap-2.5 p-3 md:p-3.5',
        ]"
        aria-label="人生累积足迹仪表盘"
      >
        <!-- Macro vs Micro Scale Mode Bar: 人生累积 ⇄ 分段旅程 (+ 街道底图) — always accessible -->
        <div class="flex items-center justify-between gap-1.5">
          <div class="flex items-center gap-0.5 rounded-full bg-gray-400/15 p-0.5 text-[11px] font-semibold">
            <button
              type="button"
              class="rounded-full px-2.5 py-0.5 transition-all"
              :class="trajectoryScale === 'life' ? 'bg-primary-500 text-white shadow-sm' : 'opacity-75 hover:opacity-100'"
              @click="switchToLifeScale"
            >
              人生累积
            </button>
            <button
              type="button"
              class="rounded-full px-2.5 py-0.5 transition-all"
              :class="trajectoryScale === 'journey' ? 'bg-primary-500 text-white shadow-sm' : 'opacity-75 hover:opacity-100'"
              :disabled="!odyssey.journeys.length"
              @click="switchToJourneyScale()"
            >
              分段旅程 <span class="opacity-80">{{ odyssey.journeys.length }}</span>
            </button>
          </div>

          <div class="flex items-center gap-1">
            <RouterLink
              v-if="trajectoryScale === 'journey' && focusedJourney && !odyssey.isDemo"
              :to="{ path: '/ticket', query: { start: focusedJourney.startIso, end: focusedJourney.endIso } }"
              class="flex items-center gap-1 rounded-full bg-primary-500/15 px-2 py-0.5 text-[10.5px] font-semibold text-primary-500 transition-colors hover:bg-primary-500/25"
              title="查看该段旅程时间范围内的相关火车票/机票"
            >
              <Ticket class="h-3 w-3" />
              <span>票据</span>
            </RouterLink>
            <button
              v-if="!standalone || !odyssey.isDemo"
              type="button"
              class="flex items-center gap-1 rounded-full bg-gray-400/15 px-2 py-0.5 text-[10.5px] font-semibold transition-colors hover:bg-gray-400/25"
              title="切换至天地图街道级精细底图查看街巷轨迹"
              @click="streetMapActive = true"
            >
              <MapIcon class="h-3 w-3 text-primary-500" />
              <span>街道图</span>
            </button>
            <button
              type="button"
              class="grid h-6 w-6 shrink-0 place-items-center rounded-full opacity-70 transition-colors hover:bg-gray-400/20 hover:opacity-100"
              :title="hudCollapsed ? '展开统计详情与筛选' : '收起统计详情'"
              :aria-label="hudCollapsed ? '展开统计卡片' : '折叠统计面板'"
              :aria-expanded="!hudCollapsed"
              @click="hudCollapsed = !hudCollapsed"
            >
              <ChevronDown v-if="hudCollapsed" class="h-3.5 w-3.5" />
              <ChevronUp v-else class="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        <!-- Compact Summary Row when HUD is Collapsed (Default on Mobile to keep map stage clean) -->
        <div v-if="hudCollapsed" class="min-w-0">
          <div v-if="trajectoryScale === 'journey' && focusedJourney" class="flex items-center justify-between gap-1">
            <button
              type="button"
              class="grid h-5 w-5 shrink-0 place-items-center rounded-full hover:bg-gray-400/20 disabled:opacity-30"
              :disabled="focusedJourney.index <= 0"
              aria-label="上一段旅程"
              @click="selectJourneyByIndex(focusedJourney.index - 1)"
            >
              <ChevronLeft class="h-3.5 w-3.5" />
            </button>
            <div class="flex min-w-0 flex-1 items-center justify-center gap-1.5 text-xs">
              <span class="truncate font-bold">{{ focusedJourney.title }}</span>
              <span class="shrink-0 font-mono text-[11px] tabular-nums opacity-75">
                {{ focusedJourney.index + 1 }}/{{ odyssey.journeys.length }} · {{ formatCompactKm(focusedJourney.distanceKm) }}
              </span>
            </div>
            <button
              type="button"
              class="grid h-5 w-5 shrink-0 place-items-center rounded-full hover:bg-gray-400/20 disabled:opacity-30"
              :disabled="focusedJourney.index >= odyssey.journeys.length - 1"
              aria-label="下一段旅程"
              @click="selectJourneyByIndex(focusedJourney.index + 1)"
            >
              <ChevronRight class="h-3.5 w-3.5" />
            </button>
          </div>
          <div v-else class="flex items-center justify-between gap-2 text-xs">
            <div class="flex min-w-0 items-center gap-1.5">
              <span class="font-mono font-extrabold tabular-nums">{{ activeStop?.dateLabel || '—' }}</span>
              <span v-if="activeStop" class="truncate font-semibold text-primary-500">{{ activeStop.shortCity }}</span>
            </div>
            <div class="flex shrink-0 items-center gap-1.5 text-[11px] font-medium tabular-nums opacity-80">
              <span>{{ formatCompactKm(liveStats.distanceKm) }}</span>
              <span>·</span>
              <span>{{ liveStats.cities }}城</span>
              <span v-if="odyssey.stops.length">· {{ currentStopNumber }}/{{ odyssey.stops.length }}站</span>
            </div>
          </div>
        </div>

        <template v-else>

        <!-- Dataset / Persona & Time Range Switcher Row -->
        <div class="flex items-center justify-between gap-1.5">
          <!-- Left: Dataset / Persona Switcher -->
          <div ref="personaMenuRef" class="relative min-w-0 flex-1">
            <button
              type="button"
              class="persona-trigger flex w-full min-w-0 items-center justify-between gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold transition-all"
              :class="odyssey.isDemo ? 'is-demo' : 'is-real'"
              @click="showPersonaMenu = !showPersonaMenu; showTimeMenu = false"
            >
              <span class="flex min-w-0 items-center gap-1.5">
                <Sparkles class="h-3 w-3 shrink-0" />
                <span class="truncate">{{ activeSourceLabel }}</span>
              </span>
              <ChevronDown class="h-3 w-3 shrink-0 opacity-75 transition-transform" :class="{ 'rotate-180': showPersonaMenu }" />
            </button>

            <!-- Dropdown Menu for Real Library + 3 Demo Personas -->
            <Transition name="odyssey-pop">
              <div
                v-if="showPersonaMenu"
                class="odyssey-glass absolute left-0 top-full z-50 mt-2 w-72 rounded-2xl p-2 shadow-2xl"
              >
                <div class="px-2.5 py-1 text-[10px] font-bold tracking-wider uppercase opacity-60">
                  数据源与沉浸剧本切换
                </div>

                <button
                  type="button"
                  class="persona-option"
                  :class="{ 'is-selected': activeSourceId === 'real' }"
                  :disabled="!hasRealData && !loadingReal"
                  @click="selectSource('real')"
                >
                  <div class="min-w-0 flex-1 text-left">
                    <div class="flex items-center gap-1.5 text-xs font-semibold">
                      <span>我的真实图库足迹</span>
                      <span v-if="hasRealData" class="rounded-full bg-primary-500/15 px-1.5 py-0.5 text-[10px] text-primary-500">
                        {{ realRawStops.length }} 站
                      </span>
                    </div>
                    <p class="mt-0.5 truncate text-[11px] opacity-65">
                      {{
                        loadingReal
                          ? '正在读取照片库定位记录…'
                          : hasRealData
                            ? '基于你的 GPS 照片按真实拍摄时序累积生成'
                            : '当前图库暂无足够定位照片，可直接体验下方剧本'
                      }}
                    </p>
                  </div>
                  <Check v-if="activeSourceId === 'real'" class="h-4 w-4 shrink-0 text-primary-500" />
                </button>

                <div class="my-1.5 h-px bg-gray-400/20" />

                <button
                  v-for="persona in DEMO_PERSONAS"
                  :key="persona.id"
                  type="button"
                  class="persona-option"
                  :class="{ 'is-selected': activeSourceId === persona.id }"
                  @click="selectSource(persona.id)"
                >
                  <div class="min-w-0 flex-1 text-left">
                    <div class="flex items-center gap-1.5 text-xs font-semibold">
                      <span class="truncate">{{ persona.name }}</span>
                    </div>
                    <p class="mt-0.5 truncate text-[11px] opacity-65">{{ persona.badge }} · {{ persona.stops.length }} 次驻足</p>
                  </div>
                  <Check v-if="activeSourceId === persona.id" class="h-4 w-4 shrink-0 text-primary-500" />
                </button>
              </div>
            </Transition>
          </div>

          <!-- Right: Scope Toggle (全球 / 仅国内) + Interactive Time-Range Selector (hidden on embedded mobile where LocationList top dock already owns time filtering) -->
          <div class="flex shrink-0 items-center gap-1">
            <button
              type="button"
              class="scope-toggle-pill flex items-center gap-1 rounded-full px-2 py-1 text-[11px] font-semibold transition-all"
              :class="{ 'is-domestic-only': geoScope === 'domestic' }"
              :title="geoScope === 'global' ? '当前显示全球足迹（点击切换为仅看国内）' : '当前已剔除国外轨迹（点击恢复全球视野）'"
              @click="toggleGeoScope"
            >
              <Globe2 class="h-3 w-3 shrink-0" />
              <span>{{ geoScope === 'global' ? '全球' : '仅国内' }}</span>
            </button>

          <div v-if="standalone || !isMobileViewport" ref="timeMenuRef" class="relative shrink-0">
            <div class="flex items-center">
              <button
                type="button"
                class="time-range-trigger flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold transition-all"
                :class="{ 'is-filtered': hasActiveDateFilter }"
                title="筛选与裁剪时间范围"
                aria-label="选择时间范围"
                :aria-expanded="showTimeMenu"
                @click="showTimeMenu = !showTimeMenu; showPersonaMenu = false"
              >
                <Calendar class="h-3 w-3 shrink-0" />
                <span class="max-w-[104px] truncate tabular-nums">{{ activeRangeLabel }}</span>
                <ChevronDown v-if="!hasActiveDateFilter" class="h-3 w-3 shrink-0 opacity-70 transition-transform" :class="{ 'rotate-180': showTimeMenu }" />
              </button>
              <button
                v-if="hasActiveDateFilter"
                type="button"
                class="ml-0.5 grid h-5 w-5 place-items-center rounded-full bg-primary-500/15 text-primary-500 transition-colors hover:bg-primary-500/25"
                title="重置为全部时间"
                aria-label="清除时间范围筛选"
                @click.stop="clearDateFilter"
              >
                <X class="h-3 w-3" />
              </button>
            </div>

            <!-- Time Range Popover Panel -->
            <Transition name="odyssey-pop">
              <div
                v-if="showTimeMenu"
                class="odyssey-glass absolute right-0 top-full z-50 mt-2 w-[min(328px,calc(100vw-24px))] rounded-2xl p-3 shadow-2xl"
              >
                <div class="flex items-center justify-between">
                  <span class="text-[11px] font-bold tracking-wider uppercase opacity-70">时光区间筛选</span>
                  <button
                    v-if="hasActiveDateFilter"
                    type="button"
                    class="text-[11px] font-semibold text-primary-500 hover:underline"
                    @click="clearDateFilter"
                  >
                    重置全部时间
                  </button>
                </div>

                <!-- 1. Quick Relative Presets -->
                <div class="mt-2 flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    class="range-chip"
                    :class="{ 'is-active': !hasActiveDateFilter }"
                    @click="clearDateFilter()"
                  >
                    全部时间
                  </button>
                  <button
                    v-for="preset in quickSpanPresets"
                    :key="preset.label"
                    type="button"
                    class="range-chip"
                    :class="{ 'is-active': isMatchingRange(preset.start, preset.end) }"
                    @click="applyDateRange(preset.start, preset.end)"
                  >
                    {{ preset.label }}
                  </button>
                </div>

                <!-- 2. Life Era Chapter Slices -->
                <div v-if="fullOdyssey.eras.length > 1" class="mt-3">
                  <div class="mb-1.5 text-[10px] font-semibold opacity-60">按人生章节截取</div>
                  <div class="grid grid-cols-1 gap-1">
                    <button
                      v-for="era in fullOdyssey.eras"
                      :key="`slice-era-${era.index}`"
                      type="button"
                      class="flex items-center justify-between rounded-xl px-2.5 py-1.5 text-left text-xs transition-colors hover:bg-gray-400/15"
                      :class="{ 'bg-primary-500/15 font-semibold text-primary-500': isMatchingEra(era) }"
                      @click="applyEraFilter(era)"
                    >
                      <span class="flex min-w-0 items-center gap-1.5">
                        <i class="era-dot shrink-0" :style="{ '--era-color': era.colorAccent }" />
                        <span class="truncate">{{ era.title }}</span>
                      </span>
                      <span class="shrink-0 font-mono text-[10.5px] opacity-70">
                        {{ era.startYear === era.endYear ? `${era.startYear}` : `${era.startYear}–${era.endYear}` }}
                      </span>
                    </button>
                  </div>
                </div>

                <!-- 3. Quick Year Click / Span Grid -->
                <div v-if="fullOdyssey.years.length > 0" class="mt-3">
                  <div class="mb-1.5 flex items-center justify-between text-[10px] opacity-60">
                    <span class="font-semibold">按年份区间（点选起始年与结束年）</span>
                    <span v-if="pendingStartYear" class="text-primary-500 font-semibold">再点选结束年份…</span>
                  </div>
                  <div class="flex flex-wrap gap-1">
                    <button
                      v-for="yr in fullOdyssey.years"
                      :key="`yr-chip-${yr}`"
                      type="button"
                      class="year-chip tabular-nums"
                      :class="{
                        'is-endpoint': isYearEndpoint(yr),
                        'is-in-span': isYearInActiveSpan(yr),
                      }"
                      @click="onYearChipClick(yr)"
                    >
                      {{ yr }}
                    </button>
                  </div>
                </div>

                <!-- 4. Exact Date Range Picker -->
                <div class="mt-3 border-t border-gray-400/20 pt-2.5">
                  <div class="mb-1.5 text-[10px] font-semibold opacity-60">精确起止日期</div>
                  <UnifiedDatePicker
                    :model-value="pickerModelValue"
                    type="daterange"
                    range-separator="至"
                    start-placeholder="开始日期"
                    end-placeholder="结束日期"
                    value-format="YYYY-MM-DD"
                    aria-label="选择足迹起止日期"
                    @change="onExactDateRangePicked"
                  />
                </div>
              </div>
            </Transition>
          </div>
          </div>
        </div>

        <!-- Poetic Dynamic Headline OR Focused Single-Journey Switcher -->
        <div v-if="trajectoryScale === 'journey' && focusedJourney" class="min-w-0 rounded-xl bg-gray-400/10 p-2">
          <div class="flex items-center justify-between gap-1">
            <button
              type="button"
              class="grid h-6 w-6 shrink-0 place-items-center rounded-full hover:bg-gray-400/20 disabled:opacity-30"
              :disabled="focusedJourney.index <= 0"
              title="上一段旅程"
              @click="selectJourneyByIndex(focusedJourney.index - 1)"
            >
              <ChevronLeft class="h-3.5 w-3.5" />
            </button>
            <div class="min-w-0 flex-1 text-center">
              <div class="truncate text-xs font-bold">{{ focusedJourney.title }}</div>
              <div class="truncate font-mono text-[10.5px] opacity-70">
                {{ focusedJourney.dateRangeLabel }} · 第 {{ focusedJourney.index + 1 }}/{{ odyssey.journeys.length }} 段
              </div>
            </div>
            <button
              type="button"
              class="grid h-6 w-6 shrink-0 place-items-center rounded-full hover:bg-gray-400/20 disabled:opacity-30"
              :disabled="focusedJourney.index >= odyssey.journeys.length - 1"
              title="下一段旅程"
              @click="selectJourneyByIndex(focusedJourney.index + 1)"
            >
              <ChevronRight class="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        <div v-else class="min-w-0">
          <div class="flex items-baseline justify-between gap-2">
            <div class="flex min-w-0 items-center gap-2">
              <span class="font-mono text-base font-extrabold tracking-tight tabular-nums md:text-xl">
                {{ activeStop?.spanDateLabel || '—' }}
              </span>
              <span v-if="currentEra" class="era-chip hidden max-w-[136px] truncate sm:inline-flex" :style="{ '--era-color': currentEra.colorAccent }">
                <i class="era-dot shrink-0" />
                <span class="truncate">{{ currentEra.title }}</span>
              </span>
            </div>
            <span class="shrink-0 text-[11px] font-medium tabular-nums opacity-75">
              <template v-if="odyssey.stops.length">
                第 <strong>{{ currentStopNumber }}</strong> / {{ odyssey.stops.length }} 站
              </template>
              <template v-else>0 站</template>
            </span>
          </div>
          <p class="mt-0.5 max-w-[260px] truncate text-xs font-medium opacity-85 md:max-w-[300px]">
            {{ odyssey.title }}
          </p>
        </div>

        <!-- 4-Column Telemetry (Adapts between Life Cumulative vs Focused Journey!) -->
        <div v-if="trajectoryScale === 'journey' && focusedJourney" class="grid grid-cols-4 gap-2 border-t border-gray-400/20 pt-2 text-center">
          <div class="min-w-0">
            <div class="text-xs font-bold tabular-nums md:text-sm">{{ formatCompactKm(focusedJourney.distanceKm) }}</div>
            <div class="text-[10px] opacity-65">本段里程</div>
          </div>
          <div class="min-w-0">
            <div class="text-xs font-bold tabular-nums md:text-sm">{{ focusedJourney.stopCount }}</div>
            <div class="text-[10px] opacity-65">停留节点</div>
          </div>
          <div class="min-w-0">
            <div class="text-xs font-bold tabular-nums md:text-sm">
              {{ fineGpsLoading ? '…' : (fineGpsPoints.length || focusedJourney.stopCount) }}
            </div>
            <div class="text-[10px] opacity-65">{{ fineGpsPoints.length ? 'GPS轨迹点' : '路线节点' }}</div>
          </div>
          <div class="min-w-0">
            <div class="text-xs font-bold tabular-nums md:text-sm">{{ focusedJourney.photoCount.toLocaleString() }}</div>
            <div class="text-[10px] opacity-65">本段影像</div>
          </div>
        </div>

        <div v-else class="grid grid-cols-4 gap-2 border-t border-gray-400/20 pt-2 text-center">
          <div class="min-w-0">
            <div class="text-xs font-bold tabular-nums md:text-sm">{{ formatCompactKm(liveStats.distanceKm) }}</div>
            <div class="text-[10px] opacity-65">累计里程</div>
          </div>
          <div class="min-w-0">
            <div class="text-xs font-bold tabular-nums md:text-sm">
              <template v-if="liveStats.countries > 1">
                {{ liveStats.countries }}国·{{ liveStats.provinces }}省
              </template>
              <template v-else>{{ liveStats.provinces }}</template>
            </div>
            <div class="text-[10px] opacity-65">{{ liveStats.countries > 1 ? '国家与省域' : '点亮省域' }}</div>
          </div>
          <div class="min-w-0">
            <div class="text-xs font-bold tabular-nums md:text-sm">{{ liveStats.cities }}</div>
            <div class="text-[10px] opacity-65">人生城市</div>
          </div>
          <div class="min-w-0">
            <div class="text-xs font-bold tabular-nums md:text-sm">{{ liveStats.photos.toLocaleString() }}</div>
            <div class="text-[10px] opacity-65">定格影像</div>
          </div>
        </div>
        </template>
      </section>

      <!-- (Embedded second top-right floating toolbar intentionally removed so LocationList's top dock stays uncluttered!) -->

      <!-- ============ SPATIAL HOVER TOOLTIP (DESKTOP) ============ -->
      <Transition name="odyssey-fade">
        <div
          v-if="hoveredCityInfo"
          class="odyssey-glass pointer-events-none absolute z-30 hidden max-w-[220px] items-center gap-2.5 rounded-xl p-2 shadow-xl md:flex"
          :style="{ transform: `translate3d(${hoverPos.x}px, ${hoverPos.y}px, 0)` }"
        >
          <img :src="hoveredCityInfo.coverUrl" alt="" class="h-10 w-10 shrink-0 rounded-lg object-cover" />
          <div class="min-w-0">
            <div class="flex items-center gap-1.5">
              <strong class="truncate text-xs">{{ hoveredCityInfo.city }}</strong>
              <span class="rounded-full bg-primary-500/15 px-1.5 py-0.2 text-[10px] font-semibold text-primary-500">
                {{ hoveredCityInfo.visits }}次
              </span>
            </div>
            <p class="truncate text-[10px] opacity-70">
              {{ hoveredCityInfo.firstYear === hoveredCityInfo.lastYear ? `${hoveredCityInfo.firstYear} 年` : `${hoveredCityInfo.firstYear}–${hoveredCityInfo.lastYear} 年` }}
              · {{ hoveredCityInfo.photos }} 张影像
            </p>
          </div>
        </div>
      </Transition>

      <!-- ============ EMPTY RANGE NOTICE OVERLAY ============ -->
      <Transition name="odyssey-pop">
        <div
          v-if="hasActiveDateFilter && odyssey.stops.length === 0"
          class="odyssey-glass absolute left-1/2 top-1/2 z-30 flex w-[min(340px,calc(100vw-32px))] -translate-x-1/2 -translate-y-1/2 flex-col items-center gap-2.5 rounded-2xl p-5 text-center shadow-2xl"
          role="status"
        >
          <Calendar class="h-7 w-7 text-primary-500 opacity-85" />
          <div class="text-sm font-bold">该时间段内暂无足迹记录</div>
          <p class="text-xs opacity-70">
            当前筛选范围（{{ activeRangeLabel }}）没有匹配的旅行站点，可调整起止日期或恢复全周期视图。
          </p>
          <button
            type="button"
            class="mt-1 rounded-full bg-primary-500 px-4 py-1.5 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-primary-600"
            @click="clearDateFilter"
          >
            恢复全部时间
          </button>
        </div>
      </Transition>

      <!-- ============ FLOATING RIGHT ZOOM & CAMERA CONTROLS ============ -->
      <div
        v-if="!pureImmersion && effectiveZoomControls"
        class="odyssey-glass absolute right-3 z-20 flex flex-col gap-1 rounded-2xl p-1 transition-all md:right-5"
        :class="effectivePulseWaveform ? 'bottom-44 md:bottom-48' : 'bottom-24 md:bottom-24'"
        aria-label="地图视角缩放控制"
      >
        <button type="button" class="icon-pill" title="放大视角" aria-label="放大视角" @click="zoomBy(1.32)">
          <Plus class="h-4 w-4" />
        </button>
        <button type="button" class="icon-pill" title="缩小视角" aria-label="缩小视角" @click="zoomBy(1 / 1.32)">
          <Minus class="h-4 w-4" />
        </button>
        <span class="mx-1 h-px bg-gray-400/25" />
        <button
          type="button"
          class="icon-pill"
          title="适配完整人生足迹视野"
          aria-label="复位全景视野"
          @click="fitAllStops(true)"
        >
          <LocateFixed class="h-4 w-4" />
        </button>
      </div>

      <!-- ============ UNIFIED BOTTOM STACK: ARRIVAL POSTCARD + LIFE PULSE TIMELINE DOCK ============ -->
      <div
        v-if="!pureImmersion"
        class="pointer-events-none absolute inset-x-2.5 bottom-2.5 z-20 flex flex-col items-start gap-2.5 md:inset-x-5 md:bottom-4"
      >
        <!-- Floating Live Arrival Polaroid Postcard (Optional & directly dismissible!) -->
        <Transition name="postcard-slide">
          <div
            v-if="activeStop && uiPanels.postcard"
            class="arrival-postcard odyssey-glass pointer-events-auto relative hidden w-[312px] items-center gap-3 rounded-2xl p-2.5 pr-7 sm:flex md:w-[348px]"
          >
            <button
              type="button"
              class="absolute right-2 top-2 grid h-5 w-5 place-items-center rounded-full opacity-50 transition-opacity hover:bg-gray-400/20 hover:opacity-100"
              title="隐藏抵达相卡（可在右上角「显示」中重新开启）"
              aria-label="隐藏抵达相卡"
              @click="uiPanels.postcard = false"
            >
              <X class="h-3 w-3" />
            </button>
            <div class="relative h-16 w-20 shrink-0 overflow-hidden rounded-xl shadow-md">
              <img :src="activeStop.coverUrl" :alt="activeStop.shortCity" class="h-full w-full object-cover" />
              <span class="absolute bottom-1 right-1 rounded-md bg-black/65 px-1.5 py-0.5 text-[10px] font-semibold text-white backdrop-blur-sm">
                {{ activeStop.photoCount }} 张
              </span>
            </div>

            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-1.5">
                <span
                  class="arrival-badge"
                  :class="{
                    'is-migration': activeStop.isBaseMigration,
                    'is-province': !activeStop.isBaseMigration && (activeStop.isNewCountry || activeStop.isNewProvince),
                    'is-first': !activeStop.isBaseMigration && !activeStop.isNewCountry && !activeStop.isNewProvince && activeStop.isFirstDiscovery,
                    'is-revisit': !activeStop.isFirstDiscovery,
                  }"
                >
                  <template v-if="activeStop.isBaseMigration">🏠 主场迁徙</template>
                  <template v-else-if="activeStop.isNewCountry">🌏 首登{{ activeStop.country }}</template>
                  <template v-else-if="activeStop.isNewProvince">✦ 首登{{ activeStop.shortProvince }}</template>
                  <template v-else-if="activeStop.isFirstDiscovery">✦ 初遇新城</template>
                  <template v-else-if="activeStop.isHomeBase">⚓ 归航主场</template>
                  <template v-else>↻ 第 {{ activeStop.visitNumber }} 次重逢</template>
                </span>

                <span v-if="previousStop && activeStop.legDistanceKm > 0" class="truncate text-[10px] tabular-nums opacity-65">
                  {{ activeStop.dateLabel.slice(5) }} · {{ previousStop.shortCity }} → {{ activeStop.shortCity }} ({{ activeStop.legDistanceKm }} km)
                </span>
                <span v-else class="truncate font-mono text-[10px] tabular-nums opacity-65">
                  {{ activeStop.spanDateLabel }}
                </span>
              </div>

              <div class="mt-0.5 flex items-baseline justify-between gap-2">
                <h3 class="truncate text-sm font-bold">{{ activeStop.shortCity }}</h3>
                <div class="flex shrink-0 items-center gap-2">
                  <button
                    v-if="trajectoryScale === 'life' && activeStopJourney && activeStopJourney.stopCount > 1"
                    type="button"
                    class="text-[11px] font-semibold text-amber-500 hover:underline dark:text-amber-300"
                    @click="selectJourneyByIndex(activeStop.journeyIndex)"
                  >
                    本段行程 →
                  </button>
                  <button
                    v-if="!odyssey.isDemo"
                    type="button"
                    class="text-[11px] font-semibold text-primary-500 hover:underline"
                    @click="openCityAlbum(activeStop)"
                  >
                    相册 →
                  </button>
                </div>
              </div>

              <p class="mt-0.5 line-clamp-2 text-[11px] leading-snug opacity-80">
                {{ activeStop.note }}
              </p>
            </div>
          </div>
        </Transition>

        <!-- Bottom Cumulative Life Pulse Timeline Dock -->
        <section
          v-if="odyssey.stops.length > 0"
          class="pulse-dock odyssey-glass pointer-events-auto flex w-full flex-col gap-2 rounded-2xl px-3 py-2.5 md:px-4 md:py-3"
          aria-label="人生远行脉搏与累积时间轴"
        >
        <!-- MOBILE STREAMLINED PLAYER (< 768px): Single row + slim scrubber, zero wrapping or cluttered pills -->
        <template v-if="isMobileViewport">
          <!-- Slim Touch Scrubber (Default on mobile) OR Optional Expanded Waveform -->
          <div v-if="!effectivePulseWaveform" class="flex items-center gap-2.5">
            <div
              class="relative flex h-5 flex-1 cursor-pointer items-center touch-none"
              role="slider"
              tabindex="0"
              aria-label="拖动回溯或推进人生累积时间线"
              :aria-valuemin="1"
              :aria-valuemax="odyssey.stops.length"
              :aria-valuenow="currentStopNumber"
              @pointerdown="onSlimScrubberPointerDown"
              @keydown.left.prevent="stepBy(-1)"
              @keydown.right.prevent="stepBy(1)"
            >
              <div class="relative h-1.5 w-full overflow-hidden rounded-full bg-gray-400/25">
                <div
                  class="h-full rounded-full bg-gradient-to-r from-primary-500 via-amber-400 to-primary-400"
                  :style="{ width: `${scrubberProgressPct}%` }"
                />
              </div>
              <span
                class="pointer-events-none absolute top-1/2 -translate-x-1/2 -translate-y-1/2 block h-3 w-3 rounded-full border-2 border-white bg-amber-400 shadow"
                :style="{ left: `${scrubberProgressPct}%` }"
              />
            </div>
            <button
              v-if="playhead < maxPlayhead"
              type="button"
              class="shrink-0 rounded-full bg-primary-500/15 px-2 py-0.5 text-[11px] font-semibold text-primary-500 transition-colors active:bg-primary-500/25"
              @click="jumpToFullCumulative"
            >
              展至今日
            </button>
          </div>

          <template v-else>
            <div
              ref="scrubberEl"
              class="pulse-waveform relative flex h-10 w-full cursor-pointer items-end gap-[2px] pt-1.5 touch-none"
              role="slider"
              tabindex="0"
              aria-label="拖动回溯或推进人生累积时间线"
              :aria-valuemin="1"
              :aria-valuemax="odyssey.stops.length"
              :aria-valuenow="currentStopNumber"
              @pointerdown="onScrubberPointerDown"
              @keydown.left.prevent="stepBy(-1)"
              @keydown.right.prevent="stepBy(1)"
            >
              <div class="pointer-events-none absolute inset-x-0 bottom-0 h-[3px] overflow-hidden rounded-full bg-gray-400/20">
                <div
                  class="h-full rounded-full bg-gradient-to-r from-primary-500 via-amber-400 to-primary-400"
                  :style="{ width: `${scrubberProgressPct}%` }"
                />
              </div>
              <div
                v-for="bar in pulseBars"
                :key="`m-${bar.stop.id}`"
                class="pulse-bar-slot group relative flex h-full flex-1 items-end justify-center pb-[4px]"
              >
                <span
                  class="pulse-bar w-full max-w-[8px] rounded-t-full transition-opacity duration-150"
                  :class="{
                    'is-reached': bar.stop.index <= activeStopIndex,
                    'is-current': bar.stop.index === activeStopIndex,
                    'is-discovery': bar.stop.isFirstDiscovery && !bar.stop.isHomeBase,
                    'is-home': bar.stop.isHomeBase,
                  }"
                  :style="{ height: `${bar.heightPct}%` }"
                />
              </div>
              <div
                class="playhead-handle pointer-events-none absolute bottom-[-2px] z-10 -translate-x-1/2"
                :style="{ left: `${scrubberProgressPct}%` }"
              >
                <span class="block h-3.5 w-3.5 rounded-full border-2 border-white bg-amber-400 shadow-md" />
              </div>
            </div>

            <div v-if="odyssey.eras.length > 0" class="flex items-center gap-1.5 overflow-x-auto no-scrollbar">
              <button
                v-for="era in odyssey.eras"
                :key="`m-era-${era.index}`"
                type="button"
                class="era-ribbon flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1 text-left text-[11px] transition-all"
                :class="{ 'is-active': currentEra?.index === era.index }"
                :style="{ '--era-color': era.colorAccent }"
                @click="jumpToEra(era)"
              >
                <i class="era-dot shrink-0" />
                <span class="max-w-[132px] truncate font-semibold">{{ era.title }}</span>
              </button>
            </div>
          </template>

          <!-- Single-Row Mobile Controls (Never wraps!) -->
          <div class="flex items-center justify-between gap-1.5">
            <div class="flex items-center gap-1">
              <button
                type="button"
                class="play-orb flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-white shadow-md transition-transform active:scale-95"
                :aria-label="isPlaying ? '暂停放映' : '播放累积人生轨迹'"
                @click="togglePlay"
              >
                <Pause v-if="isPlaying" class="h-3.5 w-3.5" />
                <Play v-else class="ml-0.5 h-3.5 w-3.5 fill-current" />
              </button>
              <button
                type="button"
                class="step-icon-btn"
                :disabled="playhead <= 0"
                aria-label="上一站"
                @click="stepBy(-1)"
              >
                <SkipBack class="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                class="step-icon-btn"
                :disabled="playhead >= maxPlayhead"
                aria-label="下一站"
                @click="stepBy(1)"
              >
                <SkipForward class="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                class="control-chip tabular-nums"
                title="切换放映速度"
                @click="cycleSpeed"
              >
                {{ playbackSpeed }}×
              </button>
            </div>

            <div class="flex items-center gap-1.5">
              <button
                type="button"
                class="control-chip"
                :class="{ 'is-active': mobileDrawerOpen }"
                @click="mobileDrawerOpen = true"
              >
                <BookOpen class="h-3 w-3 text-primary-500" />
                <span>编年志</span>
              </button>

              <!-- Consolidated Mobile View / Lens / Action Popover -->
              <div ref="mobileSettingsMenuRef" class="relative">
                <button
                  type="button"
                  class="step-icon-btn"
                  :class="{ 'bg-primary-500/15 text-primary-500': mobileSettingsOpen || cameraFollow || visualLens !== 'odyssey' || geoScope === 'domestic' }"
                  aria-label="轨迹视图设置"
                  :aria-expanded="mobileSettingsOpen"
                  @click="mobileSettingsOpen = !mobileSettingsOpen"
                >
                  <SlidersHorizontal class="h-3.5 w-3.5" />
                </button>

                <Transition name="odyssey-pop">
                  <div
                    v-if="mobileSettingsOpen"
                    class="odyssey-glass absolute bottom-full right-0 z-50 mb-2.5 w-64 rounded-2xl p-3 shadow-2xl"
                  >
                    <div class="mb-1.5 text-[11px] font-bold tracking-wider uppercase opacity-65">轨迹风格</div>
                    <div class="grid grid-cols-3 gap-1 rounded-xl bg-gray-400/15 p-0.5 text-[11px] font-semibold">
                      <button
                        v-for="item in lensOptions"
                        :key="`m-lens-${item.id}`"
                        type="button"
                        class="rounded-[10px] py-1 text-center transition-all"
                        :class="visualLens === item.id ? 'bg-primary-500 text-white shadow-sm' : 'opacity-75'"
                        @click="visualLens = item.id"
                      >
                        {{ item.label }}
                      </button>
                    </div>

                    <div class="mt-2.5 grid grid-cols-2 gap-1.5 text-xs font-semibold">
                      <button
                        type="button"
                        class="flex items-center justify-center gap-1.5 rounded-xl py-1.5 transition-colors"
                        :class="cameraFollow ? 'bg-primary-500/18 text-primary-500' : 'bg-gray-400/12'"
                        @click="toggleCameraFollow"
                      >
                        <Video class="h-3.5 w-3.5" />
                        <span>{{ cameraFollow ? '追光跟拍' : '全局视野' }}</span>
                      </button>
                      <button
                        type="button"
                        class="flex items-center justify-center gap-1.5 rounded-xl py-1.5 transition-colors"
                        :class="geoScope === 'domestic' ? 'bg-amber-500/20 text-amber-500 dark:text-amber-300' : 'bg-gray-400/12'"
                        @click="toggleGeoScope"
                      >
                        <Globe2 class="h-3.5 w-3.5" />
                        <span>{{ geoScope === 'global' ? '全球范围' : '仅看国内' }}</span>
                      </button>
                    </div>

                    <div class="mt-2.5 space-y-0.5 border-t border-gray-400/20 pt-2">
                      <button
                        type="button"
                        class="flex w-full items-center justify-between rounded-xl px-2 py-1.5 text-left text-xs transition-colors hover:bg-gray-400/15"
                        :aria-pressed="mobileShowWaveform"
                        @click="mobileShowWaveform = !mobileShowWaveform"
                      >
                        <span>时间脉搏与章节带</span>
                        <span
                          class="inline-flex h-4 w-7 items-center rounded-full p-0.5 transition-colors"
                          :class="mobileShowWaveform ? 'bg-primary-500 justify-end' : 'bg-gray-400/35 justify-start'"
                        >
                          <i class="block h-3 w-3 rounded-full bg-white shadow-sm" />
                        </span>
                      </button>
                      <button
                        type="button"
                        class="flex w-full items-center justify-between rounded-xl px-2 py-1.5 text-left text-xs transition-colors hover:bg-gray-400/15"
                        :aria-pressed="uiPanels.cityLabels"
                        @click="uiPanels.cityLabels = !uiPanels.cityLabels"
                      >
                        <span>地图城市文字标注</span>
                        <span
                          class="inline-flex h-4 w-7 items-center rounded-full p-0.5 transition-colors"
                          :class="uiPanels.cityLabels ? 'bg-primary-500 justify-end' : 'bg-gray-400/35 justify-start'"
                        >
                          <i class="block h-3 w-3 rounded-full bg-white shadow-sm" />
                        </span>
                      </button>
                      <button
                        type="button"
                        class="flex w-full items-center justify-between rounded-xl px-2 py-1.5 text-left text-xs transition-colors hover:bg-gray-400/15"
                        :aria-pressed="mobileShowZoom"
                        @click="mobileShowZoom = !mobileShowZoom"
                      >
                        <span>右下缩放按钮</span>
                        <span
                          class="inline-flex h-4 w-7 items-center rounded-full p-0.5 transition-colors"
                          :class="mobileShowZoom ? 'bg-primary-500 justify-end' : 'bg-gray-400/35 justify-start'"
                        >
                          <i class="block h-3 w-3 rounded-full bg-white shadow-sm" />
                        </span>
                      </button>
                    </div>

                    <div class="mt-2 grid grid-cols-3 gap-1.5 border-t border-gray-400/20 pt-2 text-[11px] font-semibold">
                      <button
                        type="button"
                        class="flex items-center justify-center gap-1 rounded-xl bg-gray-400/12 py-1.5 transition-colors active:bg-gray-400/25"
                        @click="fitAllStops(true); mobileSettingsOpen = false"
                      >
                        <LocateFixed class="h-3 w-3" />
                        <span>复位</span>
                      </button>
                      <button
                        type="button"
                        class="flex items-center justify-center gap-1 rounded-xl bg-gray-400/12 py-1.5 transition-colors active:bg-gray-400/25"
                        @click="mobileSettingsOpen = false; exportOdysseyPoster()"
                      >
                        <Download class="h-3 w-3" />
                        <span>海报</span>
                      </button>
                      <button
                        type="button"
                        class="flex items-center justify-center gap-1 rounded-xl bg-primary-500/15 py-1.5 text-primary-500 transition-colors active:bg-primary-500/25"
                        @click="mobileSettingsOpen = false; pureImmersion = true"
                      >
                        <EyeOff class="h-3 w-3" />
                        <span>纯享</span>
                      </button>
                    </div>
                  </div>
                </Transition>
              </div>
            </div>
          </div>
        </template>

        <!-- DESKTOP FULL TRANSPORT & PULSE WAVEFORM DOCK (>= 768px) -->
        <template v-else>
        <!-- Top Transport Control Row -->
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <!-- Play / Pause Primary Orb -->
            <button
              type="button"
              class="play-orb flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-white shadow-md transition-transform active:scale-95"
              :title="isPlaying ? '暂停人生放映 (Space)' : '播放累积人生轨迹 (Space)'"
              :aria-label="isPlaying ? '暂停放映' : '播放累积人生轨迹'"
              @click="togglePlay"
            >
              <Pause v-if="isPlaying" class="h-4 w-4" />
              <Play v-else class="ml-0.5 h-4 w-4 fill-current" />
            </button>

            <!-- Step Backward / Forward -->
            <div class="flex items-center gap-0.5">
              <button
                type="button"
                class="step-icon-btn"
                :disabled="playhead <= 0"
                title="上一站"
                aria-label="上一站"
                @click="stepBy(-1)"
              >
                <SkipBack class="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                class="step-icon-btn"
                :disabled="playhead >= maxPlayhead"
                title="下一站"
                aria-label="下一站"
                @click="stepBy(1)"
              >
                <SkipForward class="h-3.5 w-3.5" />
              </button>
            </div>

            <!-- Speed Pill -->
            <button
              type="button"
              class="control-chip tabular-nums"
              title="切换放映速度"
              @click="cycleSpeed"
            >
              {{ playbackSpeed }}×
            </button>

            <!-- Camera Follow Mode Toggle -->
            <button
              type="button"
              class="control-chip"
              :class="{ 'is-active': cameraFollow }"
              title="切换追光跟拍镜头与全局视野"
              @click="toggleCameraFollow"
            >
              <Video class="h-3 w-3" />
              <span>{{ cameraFollow ? '追光跟拍' : '全局视野' }}</span>
            </button>

            <!-- Visual Lens Selector (Unified in bottom transport bar — desktop segmented, mobile compact cycler!) -->
            <div class="lens-seg-desktop items-center gap-0.5 rounded-full bg-gray-400/15 p-0.5" role="group" aria-label="轨迹叙事透镜">
              <button
                v-for="item in lensOptions"
                :key="`bot-lens-${item.id}`"
                type="button"
                class="rounded-full px-2.5 py-0.5 text-[11px] font-semibold transition-all"
                :class="visualLens === item.id ? 'bg-primary-500 text-white shadow-sm' : 'opacity-75 hover:opacity-100'"
                :title="item.desc"
                @click="visualLens = item.id"
              >
                {{ item.label }}
              </button>
            </div>
            <button
              type="button"
              class="control-chip lens-cycle-mobile"
              title="切换轨迹视觉透镜"
              @click="cycleVisualLens"
            >
              <Layers class="h-3 w-3 text-primary-500" />
              <span>{{ currentLensLabel }}</span>
            </button>
          </div>

          <!-- Right Quick Action: Show All, Fold Waveform & Embedded View Controls -->
          <div class="flex items-center gap-1">
            <!-- Slim progress slider when pulse waveform is folded -->
            <div
              v-if="!uiPanels.pulseWaveform"
              ref="slimScrubberEl"
              class="slim-scrubber-desktop h-5 w-28 cursor-pointer items-center px-1 xl:w-44"
              title="拖动调整时间进度"
              @pointerdown="onSlimScrubberPointerDown"
            >
              <div class="relative h-1.5 w-full overflow-hidden rounded-full bg-gray-400/25">
                <div
                  class="h-full rounded-full bg-gradient-to-r from-primary-500 to-amber-400"
                  :style="{ width: `${scrubberProgressPct}%` }"
                />
              </div>
            </div>

            <button
              v-if="playhead < maxPlayhead"
              type="button"
              class="control-chip"
              title="直接展开至今完整累积足迹"
              @click="jumpToFullCumulative"
            >
              <span>展至今日</span>
            </button>
            <button
              type="button"
              class="control-chip"
              :title="uiPanels.pulseWaveform ? '收起脉搏波形与章节带' : '展开脉搏波形与章节带'"
              @click="uiPanels.pulseWaveform = !uiPanels.pulseWaveform"
            >
              <ChevronDown v-if="uiPanels.pulseWaveform" class="h-3 w-3" />
              <ChevronUp v-else class="h-3 w-3" />
              <span class="hidden sm:inline">{{ uiPanels.pulseWaveform ? '精简' : '展开' }}</span>
            </button>

            <!-- Embedded Mode View Customizer & Poster -->
            <template v-if="!standalone">
              <div ref="embeddedViewMenuRef" class="relative">
                <button
                  type="button"
                  class="control-chip"
                  :class="{ 'is-active': showViewMenu }"
                  title="自定义显示或隐藏页面元素"
                  @click="showViewMenu = !showViewMenu"
                >
                  <SlidersHorizontal class="h-3 w-3" />
                  <span class="hidden sm:inline">显示</span>
                </button>
                <Transition name="odyssey-pop">
                  <div
                    v-if="showViewMenu"
                    class="odyssey-glass absolute bottom-full right-0 z-50 mb-2 w-56 rounded-2xl p-2.5 shadow-2xl"
                  >
                    <div class="mb-1.5 flex items-center justify-between px-1.5">
                      <span class="text-[11px] font-bold tracking-wider uppercase opacity-70">界面元素开关</span>
                      <button
                        type="button"
                        class="text-[11px] font-semibold text-primary-500 hover:underline"
                        @click="applyMinimalPreset"
                      >
                        极简模式
                      </button>
                    </div>
                    <div class="space-y-0.5">
                      <button
                        v-for="opt in visibilityToggleItems"
                        :key="`emb-${opt.key}`"
                        type="button"
                        class="flex w-full items-center justify-between rounded-xl px-2.5 py-1.5 text-left text-xs transition-colors hover:bg-gray-400/15"
                        :aria-pressed="opt.active"
                        @click="opt.toggle()"
                      >
                        <span>{{ opt.label }}</span>
                        <span
                          class="inline-flex h-4 w-7 items-center rounded-full p-0.5 transition-colors"
                          :class="opt.active ? 'bg-primary-500 justify-end' : 'bg-gray-400/35 justify-start'"
                        >
                          <i class="block h-3 w-3 rounded-full bg-white shadow-sm" />
                        </span>
                      </button>
                    </div>
                    <div class="mt-2 border-t border-gray-400/20 pt-2">
                      <button
                        type="button"
                        class="flex w-full items-center justify-center gap-1.5 rounded-xl bg-primary-500/15 py-1.5 text-xs font-semibold text-primary-500 transition-colors hover:bg-primary-500/25"
                        @click="showViewMenu = false; pureImmersion = true"
                      >
                        <EyeOff class="h-3.5 w-3.5" />
                        <span>一键纯享视野</span>
                      </button>
                    </div>
                  </div>
                </Transition>
              </div>
              <button
                type="button"
                class="step-icon-btn"
                title="生成人生足迹纪念海报"
                aria-label="生成纪念海报"
                @click="exportOdysseyPoster"
              >
                <Download class="h-3.5 w-3.5" />
              </button>
            </template>

            <!-- Single Unified Chronicle Button (opens side drawer on desktop, modal sheet on mobile — never duplicated!) -->
            <button
              v-if="!standalone"
              type="button"
              class="control-chip"
              :class="{ 'is-active': showDesktopDrawer || mobileDrawerOpen }"
              title="展开或收起人生编年志"
              @click="onResponsiveChronicleClick"
            >
              <PanelRight class="h-3 w-3" />
              <span>编年志</span>
            </button>
            <button
              v-else
              type="button"
              class="control-chip chronicle-mobile-only"
              @click="mobileDrawerOpen = true"
            >
              <BookOpen class="h-3 w-3 text-primary-500" />
              <span>编年志</span>
            </button>
          </div>
        </div>

        <!-- Interactive Life Pulse Waveform Scrubber (Collapsible) -->
        <div
          v-if="uiPanels.pulseWaveform"
          ref="scrubberEl"
          class="pulse-waveform relative flex h-11 w-full cursor-pointer items-end gap-[2px] pt-2 touch-none"
          role="slider"
          tabindex="0"
          aria-label="拖动回溯或推进人生累积时间线"
          :aria-valuemin="1"
          :aria-valuemax="odyssey.stops.length"
          :aria-valuenow="currentStopNumber"
          @pointerdown="onScrubberPointerDown"
          @keydown.left.prevent="stepBy(-1)"
          @keydown.right.prevent="stepBy(1)"
        >
          <!-- Continuous Progress Glow Rail -->
          <div class="pointer-events-none absolute inset-x-0 bottom-0 h-[3px] overflow-hidden rounded-full bg-gray-400/20">
            <div
              class="h-full rounded-full bg-gradient-to-r from-primary-500 via-amber-400 to-primary-400"
              :style="{ width: `${scrubberProgressPct}%` }"
            />
          </div>

          <!-- Individual Stop Pulse Bars (Height = Venture Radius from Home Base) -->
          <div
            v-for="bar in pulseBars"
            :key="bar.stop.id"
            class="pulse-bar-slot group relative flex h-full flex-1 items-end justify-center pb-[4px]"
            :title="`${bar.stop.spanDateLabel} · ${bar.stop.shortCity}（${bar.stop.isFirstDiscovery ? '初遇' : `第${bar.stop.visitNumber}次`}）`"
          >
            <span
              class="pulse-bar w-full max-w-[8px] rounded-t-full transition-opacity duration-150"
              :class="{
                'is-reached': bar.stop.index <= activeStopIndex,
                'is-current': bar.stop.index === activeStopIndex,
                'is-discovery': bar.stop.isFirstDiscovery && !bar.stop.isHomeBase,
                'is-home': bar.stop.isHomeBase,
              }"
              :style="{ height: `${bar.heightPct}%` }"
            />
          </div>

          <!-- Playhead Thumb Indicator -->
          <div
            class="playhead-handle pointer-events-none absolute bottom-[-2px] z-10 -translate-x-1/2"
            :style="{ left: `${scrubberProgressPct}%` }"
          >
            <span class="block h-3.5 w-3.5 rounded-full border-2 border-white bg-amber-400 shadow-md" />
          </div>
        </div>

        <!-- Era Chapter Ribbons Row (Collapsible with Waveform) -->
        <div v-if="uiPanels.pulseWaveform && odyssey.eras.length > 0" class="flex items-center gap-1 overflow-x-auto no-scrollbar">
          <button
            v-for="era in odyssey.eras"
            :key="era.index"
            type="button"
            class="era-ribbon flex min-w-0 items-center justify-between gap-2 rounded-lg px-2.5 py-1 text-left text-[11px] transition-all"
            :class="{ 'is-active': currentEra?.index === era.index }"
            :style="{
              flex: `${Math.max(1, era.endIndex - era.startIndex + 1)} 1 0%`,
              '--era-color': era.colorAccent,
            }"
            @click="jumpToEra(era)"
          >
            <span class="flex min-w-0 items-center gap-1.5 font-semibold">
              <i class="era-dot shrink-0" />
              <span class="truncate">{{ era.title }}</span>
            </span>
            <span class="hidden shrink-0 font-mono text-[10px] opacity-65 sm:inline">
              {{ era.startYear === era.endYear ? era.startYear : `${era.startYear}–${era.endYear}` }}
            </span>
          </button>
        </div>
        </template>
        </section>
      </div>
    </div>

    <!-- ==================== RIGHT LIFE CHRONICLE DRAWER (DESKTOP) ==================== -->
    <aside
      v-if="!pureImmersion && !streetMapActive"
      class="chronicle-drawer hidden flex-col border-l transition-all duration-300 md:flex"
      :class="showDesktopDrawer ? 'md:w-[330px] xl:w-[356px]' : 'md:w-0 md:overflow-hidden md:border-l-0'"
      aria-label="人生行迹编年志"
    >
      <div class="flex h-full w-[330px] flex-col xl:w-[356px]">
        <!-- Drawer Header -->
        <div class="flex items-start justify-between gap-2 border-b border-gray-400/15 px-4 pb-3 pt-4">
          <div class="min-w-0">
            <div class="flex items-center gap-1.5 text-[10px] font-bold tracking-widest uppercase text-primary-500">
              <Sparkles class="h-3 w-3" />
              <span>LIFE CHRONICLE · 人生行迹志</span>
            </div>
            <h2 class="mt-1 truncate text-base font-bold">{{ odyssey.title }}</h2>
            <p class="mt-0.5 line-clamp-2 text-xs opacity-70">{{ odyssey.subtitle }}</p>
          </div>
          <button
            type="button"
            class="icon-pill shrink-0"
            title="收起编年志侧栏"
            aria-label="收起编年志侧栏"
            @click="toggleDrawer"
          >
            <X class="h-4 w-4" />
          </button>
        </div>

        <!-- 2x2 Life Superlatives Bento Grid -->
        <div class="grid grid-cols-2 gap-2 border-b border-gray-400/15 p-3.5">
          <button
            type="button"
            class="superlative-card text-left"
            @click="focusCityByName(odyssey.superlatives.homeBaseCity)"
          >
            <span class="sup-tag">🏠 岁月主场</span>
            <strong class="mt-0.5 block truncate text-sm">{{ odyssey.superlatives.homeBaseCity }}</strong>
            <small class="block truncate text-[10px] opacity-65">
              {{ odyssey.superlatives.homeBaseVisits }} 次归航 · {{ odyssey.superlatives.homeBasePhotos }} 张
            </small>
          </button>

          <button
            v-if="odyssey.superlatives.farthestStop"
            type="button"
            class="superlative-card text-left"
            @click="seekToStop(odyssey.superlatives.farthestStop.index, true)"
          >
            <span class="sup-tag">🧭 最远地平线</span>
            <strong class="mt-0.5 block truncate text-sm">{{ odyssey.superlatives.farthestStop.shortCity }}</strong>
            <small class="block truncate text-[10px] opacity-65">
              {{ odyssey.superlatives.farthestStop.monthLabel }} · 远征边界
            </small>
          </button>

          <button
            v-if="odyssey.superlatives.mostRevisitedAwayCity"
            type="button"
            class="superlative-card text-left"
            @click="focusCityByName(odyssey.superlatives.mostRevisitedAwayCity.city)"
          >
            <span class="sup-tag">🔁 念念不忘</span>
            <strong class="mt-0.5 block truncate text-sm">{{ odyssey.superlatives.mostRevisitedAwayCity.city }}</strong>
            <small class="block truncate text-[10px] opacity-65">
              重逢 {{ odyssey.superlatives.mostRevisitedAwayCity.visits }} 次 · 跨 {{ odyssey.superlatives.mostRevisitedAwayCity.lastYear - odyssey.superlatives.mostRevisitedAwayCity.firstYear + 1 }} 年
            </small>
          </button>

          <button
            v-if="odyssey.superlatives.longestSingleLeg"
            type="button"
            class="superlative-card text-left"
            @click="seekToStop(odyssey.superlatives.longestSingleLeg.stopIndex, true)"
          >
            <span class="sup-tag">🚀 最长单程跨越</span>
            <strong class="mt-0.5 block truncate text-sm">
              {{ odyssey.superlatives.longestSingleLeg.fromCity }} → {{ odyssey.superlatives.longestSingleLeg.toCity }}
            </strong>
            <small class="block truncate text-[10px] opacity-65">
              单次 {{ odyssey.superlatives.longestSingleLeg.distanceKm.toLocaleString() }} km
            </small>
          </button>
        </div>

        <!-- Primary Drawer Mode Switcher: 足迹编年 vs 分段旅程 -->
        <div class="grid grid-cols-2 gap-1 border-b border-gray-400/15 px-3.5 py-2">
          <button
            type="button"
            class="rounded-lg py-1.5 text-xs font-semibold transition-all"
            :class="drawerTab === 'stops' ? 'bg-primary-500 text-white shadow-sm' : 'bg-gray-400/10 opacity-75 hover:opacity-100'"
            @click="drawerTab = 'stops'"
          >
            足迹编年 ({{ odyssey.stops.length }})
          </button>
          <button
            type="button"
            class="rounded-lg py-1.5 text-xs font-semibold transition-all"
            :class="drawerTab === 'journeys' ? 'bg-primary-500 text-white shadow-sm' : 'bg-gray-400/10 opacity-75 hover:opacity-100'"
            @click="drawerTab = 'journeys'"
          >
            分段旅程 ({{ odyssey.journeys.length }})
          </button>
        </div>

        <!-- TAB A: Segmented Trips / Journeys Archive -->
        <div v-if="drawerTab === 'journeys'" class="custom-scrollbar min-h-0 flex-1 space-y-2 overflow-y-auto px-3.5 py-3">
          <button
            v-if="trajectoryScale === 'journey'"
            type="button"
            class="flex w-full items-center justify-between rounded-xl border border-primary-500/35 bg-primary-500/10 px-3 py-2 text-xs font-semibold text-primary-500 transition-colors hover:bg-primary-500/20"
            @click="switchToLifeScale"
          >
            <span>← 返回全部人生累积总览</span>
            <span>{{ odyssey.stops.length }} 站</span>
          </button>

          <button
            v-for="journey in reversedJourneys"
            :key="journey.key"
            type="button"
            class="chronicle-row flex w-full items-start gap-3 rounded-xl border border-gray-400/15 p-2.5 text-left transition-all"
            :class="{ 'is-current': trajectoryScale === 'journey' && focusedJourney?.index === journey.index }"
            @click="selectJourneyByIndex(journey.index)"
          >
            <img :src="journey.coverUrl" alt="" loading="lazy" class="h-14 w-14 shrink-0 rounded-xl object-cover shadow-sm" />
            <div class="min-w-0 flex-1">
              <div class="flex items-start justify-between gap-1.5">
                <strong class="truncate text-xs">{{ journey.title }}</strong>
                <span class="shrink-0 rounded-full bg-primary-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-primary-500 tabular-nums">
                  {{ journey.photoCount }} 张
                </span>
              </div>
              <div class="mt-0.5 font-mono text-[10.5px] opacity-65">
                {{ journey.dateRangeLabel }}
                <template v-if="journey.distanceKm > 0"> · {{ journey.distanceKm.toLocaleString() }} km</template>
              </div>
              <div class="mt-1 flex items-center gap-1 overflow-hidden text-[10.5px] opacity-75">
                <span class="truncate">{{ journey.locations.slice(0, 4).join(' → ') }}</span>
              </div>
            </div>
          </button>
        </div>

        <!-- TAB B: Filter Tabs & Chronological Stop Story List -->
        <template v-else>
        <div class="flex items-center justify-between gap-1 border-b border-gray-400/15 px-3.5 py-2">
          <div class="flex items-center gap-1" role="tablist" aria-label="足迹编年筛选">
            <button
              v-for="f in chronicleFilters"
              :key="f.id"
              type="button"
              role="tab"
              :aria-selected="chronicleFilter === f.id"
              class="filter-tab"
              :class="{ 'is-active': chronicleFilter === f.id }"
              @click="chronicleFilter = f.id"
            >
              {{ f.label }}
            </button>
          </div>
          <span class="text-[10px] tabular-nums opacity-60">{{ filteredStops.length }} 站</span>
        </div>

        <!-- Scrollable Chronological Stop Story List -->
        <div ref="chronicleListEl" class="custom-scrollbar min-h-0 flex-1 overflow-y-auto px-3.5 py-3">
          <div class="relative space-y-2.5 before:absolute before:bottom-3 before:left-[15px] before:top-3 before:w-px before:bg-gray-400/25">
            <button
              v-for="stop in filteredStops"
              :key="stop.id"
              :data-stop-idx="stop.index"
              type="button"
              class="chronicle-row group relative flex w-full items-start gap-3 rounded-xl p-2 text-left transition-all"
              :class="{
                'is-current': stop.index === activeStopIndex,
                'is-future': stop.index > activeStopIndex,
              }"
              @click="seekToStop(stop.index, true)"
            >
              <!-- Timeline Node Dot -->
              <span
                class="relative z-10 mt-1 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border-2 text-[9px] font-bold"
                :class="
                  stop.index === activeStopIndex
                    ? 'border-amber-300 bg-amber-400 text-slate-950 shadow-[0_0_12px_rgba(251,191,36,0.8)]'
                    : stop.isFirstDiscovery
                      ? 'border-amber-400/80 bg-amber-500/20 text-amber-400'
                      : 'border-primary-500/70 bg-primary-500/15 text-primary-500'
                "
              >
                <i v-if="stop.isFirstDiscovery" class="h-1.5 w-1.5 rounded-full bg-current" />
              </span>

              <!-- Thumbnail -->
              <img
                :src="stop.coverUrl"
                :alt="stop.shortCity"
                loading="lazy"
                class="h-12 w-14 shrink-0 rounded-lg object-cover shadow-sm"
              />

              <!-- Meta -->
              <div class="min-w-0 flex-1">
                <div class="flex items-center justify-between gap-1">
                  <span class="font-mono text-[10px] opacity-65">{{ stop.spanDateLabel }}</span>
                  <span
                    class="rounded-full px-1.5 py-0.2 text-[9.5px] font-semibold"
                    :class="
                      stop.isNewCountry || stop.isNewProvince
                        ? 'bg-amber-500/20 text-amber-500 dark:text-amber-300'
                        : stop.isFirstDiscovery
                          ? 'bg-primary-500/15 text-primary-600 dark:text-primary-300'
                          : 'bg-gray-500/15 opacity-75'
                    "
                  >
                    {{ stop.isNewCountry ? `首登${stop.country}` : stop.isNewProvince ? `首登${stop.shortProvince}` : stop.isFirstDiscovery ? '初遇' : `重逢×${stop.visitNumber}` }}
                  </span>
                </div>
                <div class="mt-0.5 flex items-baseline justify-between gap-1">
                  <strong class="truncate text-xs">{{ stop.shortCity }}</strong>
                  <span v-if="stop.legDistanceKm > 0" class="shrink-0 text-[10px] tabular-nums opacity-60">
                    +{{ stop.legDistanceKm }} km
                  </span>
                </div>
                <p class="mt-0.5 line-clamp-1 text-[11px] opacity-75">{{ stop.note }}</p>
              </div>
            </button>
          </div>
        </div>
        </template>
      </div>
    </aside>

    <!-- ==================== MOBILE CHRONICLE DIALOG ==================== -->
    <ResponsiveDialog v-model="mobileDrawerOpen" title="人生行迹编年志" glass max-width="30rem">
      <div class="space-y-3 py-1">
        <div class="grid grid-cols-2 gap-2">
          <div class="rounded-xl border border-gray-200/70 p-2.5 dark:border-gray-700/70">
            <div class="text-[10px] opacity-65">🏠 岁月主场</div>
            <div class="mt-0.5 text-sm font-bold">{{ odyssey.superlatives.homeBaseCity }}</div>
          </div>
          <div v-if="odyssey.superlatives.farthestStop" class="rounded-xl border border-gray-200/70 p-2.5 dark:border-gray-700/70">
            <div class="text-[10px] opacity-65">🧭 最远地平线</div>
            <div class="mt-0.5 text-sm font-bold">{{ odyssey.superlatives.farthestStop.shortCity }}</div>
          </div>
        </div>

        <div class="max-h-[52vh] space-y-2 overflow-y-auto pr-1">
          <button
            v-for="stop in odyssey.stops"
            :key="`m-${stop.id}`"
            type="button"
            class="flex w-full items-center gap-2.5 rounded-xl border p-2 text-left transition-colors"
            :class="
              stop.index === activeStopIndex
                ? 'border-primary-500 bg-primary-500/10'
                : 'border-gray-200/60 dark:border-gray-700/60'
            "
            @click="seekToStop(stop.index, true); mobileDrawerOpen = false"
          >
            <img :src="stop.coverUrl" alt="" class="h-11 w-12 shrink-0 rounded-lg object-cover" />
            <div class="min-w-0 flex-1">
              <div class="flex items-center justify-between text-[11px]">
                <span class="font-mono opacity-70">{{ stop.spanDateLabel }}</span>
                <span class="font-semibold text-primary-500">
                  {{ stop.isFirstDiscovery ? '✦ 初遇' : `↻ 第${stop.visitNumber}次` }}
                </span>
              </div>
              <div class="truncate text-xs font-bold">{{ stop.shortCity }}</div>
              <div class="truncate text-[11px] opacity-75">{{ stop.note }}</div>
            </div>
          </button>
        </div>
      </div>
    </ResponsiveDialog>
  </div>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { onClickOutside, useMediaQuery, useStorage } from '@vueuse/core'
import {
  ArrowLeft,
  BookOpen,
  Calendar,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Download,
  Eye,
  EyeOff,
  Flame,
  GitFork,
  Globe2,
  Layers,
  LocateFixed,
  Map as MapIcon,
  Minus,
  Moon,
  PanelRight,
  Pause,
  Play,
  Plus,
  SlidersHorizontal,
  Sparkles,
  SkipBack,
  SkipForward,
  Sun,
  Ticket,
  Video,
  X,
} from 'lucide-vue-next'
import { ElMessage } from 'element-plus'
import ResponsiveDialog from '@/components/ui/ResponsiveDialog.vue'
import UnifiedDatePicker from '@/components/ui/UnifiedDatePicker.vue'
import type { TrajectoryPoint } from '@/types/location'

const LocationTrajectoryView = defineAsyncComponent(() => import('./LocationTrajectoryView.vue'))
import { injectTheme } from '@/composables/useTheme'
import { useUserStore } from '@/stores/user'
import { locationService } from '@/api/location'
import { footprintApi } from '@/api/footprint'
import { CHINA_PROVINCE_SHAPES } from '@/utils/lifeOdysseyChinaGeo'
import { WORLD_COUNTRY_SHAPES } from '@/utils/lifeOdysseyWorldGeo'
import {
  buildStopsFromUserLibrary,
  cleanPlaceName,
  compileLifeOdyssey,
  DEMO_PERSONAS,
  resolveStopGeography,
  type CompiledLifeOdyssey,
  type CompiledOdysseyStop,
  type OdysseyEra,
  type OdysseyJourney,
  type RawOdysseyStop,
} from '@/utils/lifeOdysseyEngine'

type VisualLens = 'odyssey' | 'arteries' | 'nebula'
type ChronicleFilter = 'all' | 'discovery' | 'revisit' | 'province'

const props = withDefaults(
  defineProps<{
    standalone?: boolean
    startDate?: string
    endDate?: string
    drawerOpen?: boolean
  }>(),
  {
    standalone: false,
    drawerOpen: undefined,
  },
)

const emit = defineEmits<{
  (e: 'update:drawerOpen', open: boolean): void
}>()

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()
const { currentTheme, isDarkMode, currentMode, currentSkin, setMode, themeStyle } = injectTheme()

const rootEl = ref<HTMLElement | null>(null)
const stageEl = ref<HTMLElement | null>(null)
const canvasEl = ref<HTMLCanvasElement | null>(null)
const scrubberEl = ref<HTMLElement | null>(null)
const slimScrubberEl = ref<HTMLElement | null>(null)
const chronicleListEl = ref<HTMLElement | null>(null)
const personaMenuRef = ref<HTMLElement | null>(null)
const timeMenuRef = ref<HTMLElement | null>(null)
const viewMenuRef = ref<HTMLElement | null>(null)
const embeddedViewMenuRef = ref<HTMLElement | null>(null)
const mobileSettingsMenuRef = ref<HTMLElement | null>(null)

const isMobileViewport = useMediaQuery('(max-width: 767px)')
const showPersonaMenu = ref(false)
const showTimeMenu = ref(false)
const showViewMenu = ref(false)
const mobileSettingsOpen = ref(false)
const mobileShowWaveform = ref(false)
const mobileShowZoom = ref(false)
const pureImmersion = ref(false)
const hudCollapsed = ref(typeof window !== 'undefined' ? window.innerWidth < 768 : false)
// Keep right chronicle drawer closed by default so the map stage opens spacious and uncluttered!
const showDesktopDrawer = useStorage('trailsnap:odyssey:drawer', false)
const uiPanels = useStorage('trailsnap:odyssey:panels', {
  hud: true,
  postcard: true,
  pulseWaveform: true,
  cityLabels: true,
  zoomControls: true,
})
const effectivePulseWaveform = computed(() =>
  isMobileViewport.value ? mobileShowWaveform.value : uiPanels.value.pulseWaveform,
)
const effectiveZoomControls = computed(() =>
  isMobileViewport.value ? mobileShowZoom.value : uiPanels.value.zoomControls,
)
const mobileDrawerOpen = ref(false)
const visualLens = ref<VisualLens>('odyssey')
const chronicleFilter = ref<ChronicleFilter>('all')
const drawerTab = ref<'stops' | 'journeys'>('stops')
const trajectoryScale = ref<'life' | 'journey'>('life')
const focusedJourneyIdx = ref<number>(0)
const streetMapActive = ref(false)
const fineGpsPoints = ref<TrajectoryPoint[]>([])
const fineGpsLoading = ref(false)
let fineGpsReqId = 0

const visibilityToggleItems = computed(() => [
  {
    key: 'hud',
    label: '左上统计仪表盘',
    active: uiPanels.value.hud,
    toggle: () => { uiPanels.value.hud = !uiPanels.value.hud },
  },
  {
    key: 'postcard',
    label: '左下抵达相卡',
    active: uiPanels.value.postcard,
    toggle: () => { uiPanels.value.postcard = !uiPanels.value.postcard },
  },
  {
    key: 'pulseWaveform',
    label: '底部脉搏与章节带',
    active: uiPanels.value.pulseWaveform,
    toggle: () => { uiPanels.value.pulseWaveform = !uiPanels.value.pulseWaveform },
  },
  {
    key: 'cityLabels',
    label: '地图城市文字标注',
    active: uiPanels.value.cityLabels,
    toggle: () => { uiPanels.value.cityLabels = !uiPanels.value.cityLabels },
  },
  {
    key: 'zoomControls',
    label: '右下缩放控制条',
    active: uiPanels.value.zoomControls,
    toggle: () => { uiPanels.value.zoomControls = !uiPanels.value.zoomControls },
  },
  {
    key: 'drawer',
    label: '右侧编年志侧栏',
    active: showDesktopDrawer.value,
    toggle: () => toggleDrawer(),
  },
])

function applyMinimalPreset() {
  uiPanels.value.postcard = false
  uiPanels.value.pulseWaveform = false
  uiPanels.value.zoomControls = false
  showDesktopDrawer.value = false
  hudCollapsed.value = true
  showViewMenu.value = false
  setTimeout(() => resizeCanvas(), 320)
}

onClickOutside(viewMenuRef, (event) => {
  const target = event.target as HTMLElement | null
  if (embeddedViewMenuRef.value?.contains(target)) return
  showViewMenu.value = false
})

onClickOutside(embeddedViewMenuRef, (event) => {
  const target = event.target as HTMLElement | null
  if (viewMenuRef.value?.contains(target)) return
  showViewMenu.value = false
})

onClickOutside(mobileSettingsMenuRef, () => {
  mobileSettingsOpen.value = false
})

watch(isMobileViewport, (mobile) => {
  if (mobile) {
    hudCollapsed.value = true
    showViewMenu.value = false
  }
})

watch(showDesktopDrawer, (val) => {
  emit('update:drawerOpen', val && !pureImmersion.value)
}, { immediate: true })

watch(pureImmersion, (imm) => {
  emit('update:drawerOpen', showDesktopDrawer.value && !imm)
})

onClickOutside(personaMenuRef, () => {
  showPersonaMenu.value = false
})

onClickOutside(timeMenuRef, (event) => {
  const target = event.target as HTMLElement | null
  if (
    target?.closest('.el-picker__popper') ||
    target?.closest('.el-dialog') ||
    target?.closest('.ts-dialog-backdrop')
  ) {
    return
  }
  showTimeMenu.value = false
  pendingStartYear.value = null
})

const lensOptions: { id: VisualLens; label: string; desc: string; icon: Component }[] = [
  { id: 'odyssey', label: '星轨累积', desc: '按人生时序累积点亮版图与飞行彗星轨迹', icon: Sparkles },
  { id: 'arteries', label: '羁绊光脉', desc: '合并往返航迹，展现主场锚点与高频人生主干道', icon: GitFork },
  { id: 'nebula', label: '年轮星云', desc: '根据驻足频次与影像密度渲染记忆星云热力', icon: Flame },
]

const chronicleFilters: { id: ChronicleFilter; label: string }[] = [
  { id: 'all', label: '全部足迹' },
  { id: 'discovery', label: '首次初遇' },
  { id: 'revisit', label: '故地重逢' },
  { id: 'province', label: '新版图' },
]

const currentLensLabel = computed(() => lensOptions.find(l => l.id === visualLens.value)?.label || '星轨累积')

function cycleVisualLens() {
  const idx = lensOptions.findIndex(l => l.id === visualLens.value)
  visualLens.value = lensOptions[(idx + 1) % lensOptions.length]!.id
}

function toggleThemeMode() {
  setMode(isDarkMode.value ? 'light' : 'dark')
}

function toggleDrawer() {
  showDesktopDrawer.value = !showDesktopDrawer.value
  setTimeout(() => resizeCanvas(), 320)
}

function onResponsiveChronicleClick() {
  if (window.innerWidth < 768) {
    mobileDrawerOpen.value = true
  } else {
    toggleDrawer()
  }
}

/* ==================== DATA LOADING & PERSONA MANAGEMENT ==================== */
const loadingReal = ref(false)
const realRawStops = ref<RawOdysseyStop[]>([])
const activeSourceId = ref<string>(
  route.query.demo === '1' ? DEMO_PERSONAS[0]!.id : 'demo-decade-wanderer',
)

const hasRealData = computed(() => realRawStops.value.length >= 2)

/* ==================== TIME RANGE & GEOGRAPHY SCOPE FILTER STATE ==================== */
const geoScope = ref<'global' | 'domestic'>('global')
const filterStartDate = ref<string>(props.startDate || '')

function toggleGeoScope() {
  geoScope.value = geoScope.value === 'global' ? 'domestic' : 'global'
  resetAndAutoStart()
}
const filterEndDate = ref<string>(props.endDate || '')
const pendingStartYear = ref<number | null>(null)

const hasActiveDateFilter = computed(() => Boolean(filterStartDate.value || filterEndDate.value))

const pickerModelValue = computed<[string, string] | null>(() =>
  filterStartDate.value && filterEndDate.value ? [filterStartDate.value, filterEndDate.value] : null,
)

const activeRangeLabel = computed(() => {
  const s = filterStartDate.value
  const e = filterEndDate.value
  if (!s && !e) return '全部时间'
  if (s && e) {
    const sy = s.slice(0, 4)
    const ey = e.slice(0, 4)
    if (s === `${sy}-01-01` && e === `${ey}-12-31`) {
      return sy === ey ? `${sy} 年` : `${sy}–${ey}`
    }
    if (sy === ey) {
      return `${s.replaceAll('-', '.')}–${e.slice(5).replaceAll('-', '.')}`
    }
    return `${s.replaceAll('-', '.')}–${e.replaceAll('-', '.')}`
  }
  return s ? `${s.replaceAll('-', '.')} 起` : `至 ${e.replaceAll('-', '.')}`
})

async function loadRealUserFootprint() {
  if (!userStore.token) return
  loadingReal.value = true
  try {
    const [firstPage, fpOverview] = await Promise.all([
      locationService.getTimelineNodes(0, 800, undefined, undefined, 'city'),
      footprintApi.overview(null).catch(() => null),
    ])
    const allNodes = [...(firstPage?.nodes || [])]
    const built = buildStopsFromUserLibrary(allNodes, fpOverview?.cities || [])
    realRawStops.value = built
    if (built.length >= 2 && route.query.demo !== '1') {
      activeSourceId.value = 'real'
      resetAndAutoStart()
    }
  } catch {
    // Graceful fallback to built-in Demo Persona when offline or unauthenticated
  } finally {
    loadingReal.value = false
  }
}

const activeUnfilteredSource = computed<{
  id: string
  title: string
  subtitle: string
  isDemo: boolean
  stops: RawOdysseyStop[]
}>(() => {
  if (activeSourceId.value === 'real' && hasRealData.value) {
    return {
      id: 'real',
      title: '我的人生累积行迹',
      subtitle: '由 TrailSnap 影像库按真实拍摄时间串联的人生旅途记忆',
      isDemo: false,
      stops: realRawStops.value,
    }
  }
  const persona = DEMO_PERSONAS.find(p => p.id === activeSourceId.value) || DEMO_PERSONAS[0]!
  return {
    id: persona.id,
    title: persona.title,
    subtitle: persona.subtitle,
    isDemo: true,
    stops: persona.stops,
  }
})

/** Full unfiltered odyssey (respecting global vs domestic scope) for extracting available years & life chapters */
const fullOdyssey = computed<CompiledLifeOdyssey>(() => {
  const src = activeUnfilteredSource.value
  const scopeStops = geoScope.value === 'domestic'
    ? src.stops.filter(st => resolveStopGeography(st.lat, st.lng, st.province, st.country).isDomestic)
    : src.stops
  return compileLifeOdyssey(scopeStops, {
    id: src.id,
    title: src.title,
    subtitle: src.subtitle,
    isDemo: src.isDemo,
  })
})

const odyssey = computed<CompiledLifeOdyssey>(() => {
  const src = activeUnfilteredSource.value
  const sDate = filterStartDate.value
  const eDate = filterEndDate.value
  const stops: RawOdysseyStop[] = []
  for (const stop of src.stops) {
    if (geoScope.value === 'domestic' && !resolveStopGeography(stop.lat, stop.lng, stop.province, stop.country).isDomestic) {
      continue
    }
    if (!sDate && !eDate) {
      stops.push(stop)
      continue
    }
    const stopStart = stop.startDate
    const stopEnd = stop.endDate || stop.startDate
    if (sDate && stopEnd < sDate) continue
    if (eDate && stopStart > eDate) continue
    const clampedStart = sDate && stopStart < sDate ? sDate : stopStart
    const clampedEnd = eDate && stopEnd > eDate ? eDate : stopEnd
    const clampedStartTime =
      sDate && stop.startTime && stop.startTime.slice(0, 10) < sDate
        ? `${sDate}T00:00:00`
        : stop.startTime
    const clampedEndTime =
      eDate && stop.endTime && stop.endTime.slice(0, 10) > eDate
        ? `${eDate}T23:59:59`
        : stop.endTime
    stops.push({
      ...stop,
      startDate: clampedStart,
      endDate: clampedEnd,
      startTime: clampedStartTime,
      endTime: clampedEndTime,
    })
  }
  const scopeSuffix = geoScope.value === 'domestic' && src.stops.some(st => !resolveStopGeography(st.lat, st.lng, st.province, st.country).isDomestic)
    ? ' · 国内篇'
    : ''
  return compileLifeOdyssey(stops, {
    id: src.id,
    title: hasActiveDateFilter.value ? `${src.title}${scopeSuffix}（${activeRangeLabel.value}）` : `${src.title}${scopeSuffix}`,
    subtitle: src.subtitle,
    isDemo: src.isDemo,
    homeCityHint: fullOdyssey.value.superlatives.homeBaseCity,
  })
})

const quickSpanPresets = computed(() => {
  const yrs = fullOdyssey.value.years
  const maxYear = yrs.at(-1) || new Date().getFullYear()
  const minYear = yrs[0] || maxYear - 5
  const candidates = [
    { span: 1, label: `${maxYear} 单年`, start: `${maxYear}-01-01`, end: `${maxYear}-12-31` },
    { span: 3, label: '近 3 年', start: `${Math.max(minYear, maxYear - 2)}-01-01`, end: `${maxYear}-12-31` },
    { span: 5, label: '近 5 年', start: `${Math.max(minYear, maxYear - 4)}-01-01`, end: `${maxYear}-12-31` },
  ]
  const totalSpan = maxYear - minYear + 1
  return candidates.filter(c => c.span === 1 || totalSpan > c.span)
})

function isMatchingRange(start: string, end: string): boolean {
  return filterStartDate.value === start && filterEndDate.value === end
}

function isMatchingEra(era: OdysseyEra): boolean {
  const firstStop = fullOdyssey.value.stops[era.startIndex]
  const lastStop = fullOdyssey.value.stops[era.endIndex]
  if (!firstStop || !lastStop) return false
  return filterStartDate.value === firstStop.startDate && filterEndDate.value === (lastStop.endDate || lastStop.startDate)
}

function applyDateRange(start: string, end: string, closeMenu = true) {
  pendingStartYear.value = null
  filterStartDate.value = start
  filterEndDate.value = end
  if (closeMenu) showTimeMenu.value = false
  resetAndAutoStart()
}

function applyEraFilter(era: OdysseyEra) {
  const firstStop = fullOdyssey.value.stops[era.startIndex]
  const lastStop = fullOdyssey.value.stops[era.endIndex]
  if (!firstStop || !lastStop) return
  applyDateRange(firstStop.startDate, lastStop.endDate || lastStop.startDate, true)
}

function clearDateFilter() {
  pendingStartYear.value = null
  filterStartDate.value = ''
  filterEndDate.value = ''
  showTimeMenu.value = false
  resetAndAutoStart()
}

function onYearChipClick(yr: number) {
  if (pendingStartYear.value === null) {
    pendingStartYear.value = yr
    filterStartDate.value = `${yr}-01-01`
    filterEndDate.value = `${yr}-12-31`
    resetAndAutoStart()
  } else {
    const y1 = Math.min(pendingStartYear.value, yr)
    const y2 = Math.max(pendingStartYear.value, yr)
    applyDateRange(`${y1}-01-01`, `${y2}-12-31`, true)
  }
}

function isYearEndpoint(yr: number): boolean {
  if (pendingStartYear.value === yr) return true
  if (!filterStartDate.value || !filterEndDate.value) return false
  const sy = Number(filterStartDate.value.slice(0, 4))
  const ey = Number(filterEndDate.value.slice(0, 4))
  return yr === sy || yr === ey
}

function isYearInActiveSpan(yr: number): boolean {
  if (!filterStartDate.value || !filterEndDate.value) return false
  const sy = Number(filterStartDate.value.slice(0, 4))
  const ey = Number(filterEndDate.value.slice(0, 4))
  return yr > sy && yr < ey
}

function onExactDateRangePicked(val: [string, string] | null) {
  pendingStartYear.value = null
  if (!val || (!val[0] && !val[1])) {
    clearDateFilter()
    return
  }
  applyDateRange(val[0] || '', val[1] || '', true)
}

const activeSourceLabel = computed(() => {
  if (activeSourceId.value === 'real' && hasRealData.value) return '我的真实足迹'
  const p = DEMO_PERSONAS.find(item => item.id === activeSourceId.value) || DEMO_PERSONAS[0]!
  return `剧本 · ${p.name}`
})

function selectSource(id: string) {
  if (id === 'real' && !hasRealData.value) return
  activeSourceId.value = id
  pendingStartYear.value = null
  filterStartDate.value = props.startDate || ''
  filterEndDate.value = props.endDate || ''
  showPersonaMenu.value = false
  resetAndAutoStart()
}

/* ==================== CONTINUOUS PLAYHEAD & TRANSPORT ENGINE ==================== */
// `playhead` moves smoothly from 0 (first stop) to `stops.length - 1` (final stop).
const playhead = ref(0)
const isPlaying = ref(false)
const playbackSpeed = ref(1)
const cameraFollow = ref(false)

const maxPlayhead = computed(() => Math.max(0, odyssey.value.stops.length - 1))
const activeStopIndex = computed(() => Math.min(maxPlayhead.value, Math.max(0, Math.floor(playhead.value + 0.0001))))
const activeStop = computed<CompiledOdysseyStop | null>(() => odyssey.value.stops[activeStopIndex.value] ?? null)
const previousStop = computed<CompiledOdysseyStop | null>(() =>
  activeStopIndex.value > 0 ? odyssey.value.stops[activeStopIndex.value - 1] ?? null : null,
)
const currentStopNumber = computed(() => (odyssey.value.stops.length ? activeStopIndex.value + 1 : 0))

const currentEra = computed<OdysseyEra | null>(() => {
  const idx = activeStopIndex.value
  return odyssey.value.eras.find(e => idx >= e.startIndex && idx <= e.endIndex) ?? odyssey.value.eras[0] ?? null
})

const reversedJourneys = computed<OdysseyJourney[]>(() => [...odyssey.value.journeys].reverse())
const focusedJourney = computed<OdysseyJourney | null>(() =>
  trajectoryScale.value === 'journey' ? (odyssey.value.journeys[focusedJourneyIdx.value] ?? odyssey.value.journeys.at(-1) ?? null) : null,
)
const activeStopJourney = computed<OdysseyJourney | null>(() =>
  activeStop.value ? (odyssey.value.journeys[activeStop.value.journeyIndex] ?? null) : null,
)

async function loadFineGpsForJourney(journey: OdysseyJourney | null) {
  fineGpsPoints.value = []
  if (!journey || odyssey.value.isDemo || !userStore.token) return
  const reqId = ++fineGpsReqId
  fineGpsLoading.value = true
  try {
    const res = await locationService.getTrajectory(journey.startDate, journey.endDate, 360)
    if (reqId === fineGpsReqId && res?.points?.length) {
      fineGpsPoints.value = res.points.filter(
        p => Number.isFinite(p.lat) && Number.isFinite(p.lng) && !(Math.abs(p.lat) < 0.05 && Math.abs(p.lng) < 0.05),
      )
    }
  } catch {
    /* keep coarse stop trajectory on fallback */
  } finally {
    if (reqId === fineGpsReqId) fineGpsLoading.value = false
  }
}

function fitJourneyBounds(journey: OdysseyJourney) {
  const jStops = odyssey.value.stops.slice(journey.startStopIndex, journey.endStopIndex + 1)
  if (!jStops.length) return
  let minLng = Infinity
  let maxLng = -Infinity
  let minLat = Infinity
  let maxLat = -Infinity
  for (const s of jStops) {
    if (s.lng < minLng) minLng = s.lng
    if (s.lng > maxLng) maxLng = s.lng
    if (s.lat < minLat) minLat = s.lat
    if (s.lat > maxLat) maxLat = s.lat
  }
  const spanLng = Math.max(3.6, (maxLng - minLng) * 1.45)
  const spanLat = Math.max(2.6, (maxLat - minLat) * 1.48)
  const fitScale = Math.min(
    (canvasSize.w * 0.72) / (spanLng * COS_35),
    (Math.max(200, canvasSize.h - 190) * 0.72) / spanLat,
  )
  cameraTarget.lng = (minLng + maxLng) * 0.5
  cameraTarget.lat = (minLat + maxLat) * 0.5 - Math.min(1.2, spanLat * 0.06)
  cameraTarget.zoom = Math.min(6.5, Math.max(0.24, fitScale / Math.max(1, baseScale())))
}

function selectJourneyByIndex(jIdx: number) {
  const list = odyssey.value.journeys
  if (!list.length) return
  const clamped = Math.max(0, Math.min(list.length - 1, jIdx))
  const j = list[clamped]!
  isPlaying.value = false
  cameraFollow.value = false
  trajectoryScale.value = 'journey'
  focusedJourneyIdx.value = clamped
  playhead.value = j.endStopIndex
  fitJourneyBounds(j)
  void loadFineGpsForJourney(j)
}

function switchToJourneyScale() {
  const list = odyssey.value.journeys
  if (!list.length) return
  let targetIdx = activeStop.value?.journeyIndex ?? list.length - 1
  if (list[targetIdx]?.isHomeStay) {
    // Prefer the nearest out-of-town trip at or before activeStop, or the latest away trip
    let found = -1
    for (let k = targetIdx; k >= 0; k--) {
      if (!list[k]!.isHomeStay) {
        found = k
        break
      }
    }
    if (found < 0) {
      for (let k = list.length - 1; k >= 0; k--) {
        if (!list[k]!.isHomeStay) {
          found = k
          break
        }
      }
    }
    if (found >= 0) targetIdx = found
  }
  drawerTab.value = 'journeys'
  selectJourneyByIndex(targetIdx)
}

function switchToLifeScale() {
  ++fineGpsReqId
  fineGpsPoints.value = []
  fineGpsLoading.value = false
  trajectoryScale.value = 'life'
  fitAllStops(true)
}

const scrubberProgressPct = computed(() => {
  if (maxPlayhead.value <= 0) return 100
  return Math.min(100, Math.max(0, (playhead.value / maxPlayhead.value) * 100))
})

const liveStats = computed(() => {
  const stops = odyssey.value.stops
  if (!stops.length) return { distanceKm: 0, provinces: 0, countries: 0, cities: 0, photos: 0 }
  const baseIdx = Math.min(stops.length - 1, Math.max(0, Math.floor(playhead.value)))
  const frac = Math.max(0, Math.min(1, playhead.value - baseIdx))
  const cur = stops[baseIdx]!
  const next = baseIdx < stops.length - 1 ? stops[baseIdx + 1]! : null
  const interpolatedDist = Math.round(cur.cumulativeDistanceKm + (next ? next.legDistanceKm * frac : 0))
  return {
    distanceKm: interpolatedDist,
    provinces: cur.cumulativeProvinces,
    countries: cur.cumulativeCountries,
    cities: cur.cumulativeCities,
    photos: cur.cumulativePhotos,
  }
})

const pulseBars = computed(() => {
  const stops = odyssey.value.stops
  const maxRadius = Math.max(120, ...stops.map(s => s.distanceFromHomeKm))
  return stops.map(stop => {
    const ratio = stop.isHomeBase
      ? 0.22
      : 0.26 + 0.74 * Math.pow(Math.min(1, stop.distanceFromHomeKm / maxRadius), 0.58)
    return {
      stop,
      heightPct: Math.round(ratio * 100),
    }
  })
})

const filteredStops = computed(() => {
  const list = odyssey.value.stops
  if (chronicleFilter.value === 'discovery') return list.filter(s => s.isFirstDiscovery)
  if (chronicleFilter.value === 'revisit') return list.filter(s => !s.isFirstDiscovery && !s.isHomeBase)
  if (chronicleFilter.value === 'province') return list.filter(s => s.isNewProvince || s.isNewCountry)
  return list
})

function formatCompactKm(km: number): string {
  if (km >= 10000) return `${(km / 10000).toFixed(2)}万km`
  return `${km.toLocaleString()} km`
}

function togglePlay() {
  if (!odyssey.value.stops.length) return
  if (isPlaying.value) {
    isPlaying.value = false
    return
  }
  if (trajectoryScale.value === 'journey' && focusedJourney.value) {
    const j = focusedJourney.value
    if (playhead.value >= j.endStopIndex - 0.01 || playhead.value < j.startStopIndex) {
      playhead.value = j.startStopIndex
      lastTriggeredStop = j.startStopIndex - 1
    }
    isPlaying.value = true
    return
  }
  if (playhead.value >= maxPlayhead.value - 0.01) {
    playhead.value = 0
    arrivalRipples.length = 0
    lastTriggeredStop = -1
  }
  isPlaying.value = true
}

function cycleSpeed() {
  const speeds = [0.5, 1, 2, 4]
  const next = speeds[(speeds.indexOf(playbackSpeed.value) + 1) % speeds.length]!
  playbackSpeed.value = next
}

function toggleCameraFollow() {
  cameraFollow.value = !cameraFollow.value
  if (!cameraFollow.value) {
    fitAllStops(true)
  }
}

function stepBy(delta: number) {
  isPlaying.value = false
  const target = Math.min(maxPlayhead.value, Math.max(0, Math.round(playhead.value) + delta))
  seekToStop(target, cameraFollow.value)
}

function jumpToFullCumulative() {
  isPlaying.value = false
  playhead.value = maxPlayhead.value
  fitAllStops(true)
}

function jumpToEra(era: OdysseyEra) {
  seekToStop(era.startIndex, cameraFollow.value)
}

function seekToStop(index: number, focusCamera = false) {
  const clamped = Math.min(maxPlayhead.value, Math.max(0, index))
  playhead.value = clamped
  const stop = odyssey.value.stops[clamped]
  if (stop) {
    spawnRipple(stop.lng, stop.lat, stop.isFirstDiscovery ? '#fbbf24' : currentTheme.value.primary)
    if (focusCamera) {
      cameraTarget.lng = stop.lng
      cameraTarget.lat = stop.lat
      cameraTarget.zoom = Math.max(camera.zoom, 1.85)
    }
  }
}

function focusCityByName(cityName: string) {
  const clean = cleanPlaceName(cityName)
  // Find latest reached stop of that city, or first occurrence
  const candidates = odyssey.value.stops.filter(s => s.shortCity === clean)
  if (!candidates.length) return
  const reached = candidates.filter(s => s.index <= activeStopIndex.value)
  const chosen = reached.at(-1) || candidates[0]!
  isPlaying.value = false
  if (chosen.index > playhead.value) {
    playhead.value = chosen.index
  }
  spawnRipple(chosen.lng, chosen.lat, '#fbbf24')
  cameraTarget.lng = chosen.lng
  cameraTarget.lat = chosen.lat
  cameraTarget.zoom = 2.2
}

function openCityAlbum(stop: CompiledOdysseyStop) {
  router.push({
    name: 'LocationDetail',
    params: { name: stop.city },
    query: { level: 'city' },
  })
}

// Auto-scroll chronicle list to keep active stop visible during playback
watch(activeStopIndex, (idx) => {
  if (!chronicleListEl.value) return
  const row = chronicleListEl.value.querySelector(`[data-stop-idx="${idx}"]`) as HTMLElement | null
  if (row) {
    const container = chronicleListEl.value
    const rowTop = row.offsetTop
    const rowBottom = rowTop + row.offsetHeight
    if (rowTop < container.scrollTop + 24 || rowBottom > container.scrollTop + container.clientHeight - 24) {
      container.scrollTo({ top: Math.max(0, rowTop - container.clientHeight * 0.36), behavior: 'smooth' })
    }
  }
})

/* ==================== SCRUBBER DRAG INTERACTION ==================== */
let scrubbing = false

function updateScrubberFromEl(el: HTMLElement | null, clientX: number) {
  if (!el || maxPlayhead.value <= 0) return
  const rect = el.getBoundingClientRect()
  const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / Math.max(1, rect.width)))
  playhead.value = ratio * maxPlayhead.value
}

function bindScrubberDrag(el: HTMLElement | null, e: PointerEvent) {
  scrubbing = true
  isPlaying.value = false
  updateScrubberFromEl(el, e.clientX)
  const onMove = (ev: PointerEvent) => {
    if (scrubbing) updateScrubberFromEl(el, ev.clientX)
  }
  const onUp = () => {
    scrubbing = false
    window.removeEventListener('pointermove', onMove)
    window.removeEventListener('pointerup', onUp)
  }
  window.addEventListener('pointermove', onMove)
  window.addEventListener('pointerup', onUp)
}

function onScrubberPointerDown(e: PointerEvent) {
  bindScrubberDrag(scrubberEl.value, e)
}

function onSlimScrubberPointerDown(e: PointerEvent) {
  bindScrubberDrag((e.currentTarget as HTMLElement | null) ?? slimScrubberEl.value, e)
}

/* ==================== 60FPS CARTOGRAPHIC PROJECTION & CANVAS ENGINE ==================== */
const COS_35 = Math.cos((35 * Math.PI) / 180)
const canvasSize = reactive({ w: 960, h: 640, dpr: 1 })

const camera = reactive({ lng: 105.2, lat: 34.2, zoom: 1.0 })
const cameraTarget = reactive({ lng: 105.2, lat: 34.2, zoom: 1.0 })

interface ArrivalRipple {
  lng: number
  lat: number
  bornAt: number
  color: string
}
const arrivalRipples: ArrivalRipple[] = []
let lastTriggeredStop = -1
let astrolabeAngle = 0

function spawnRipple(lng: number, lat: number, color: string) {
  arrivalRipples.push({ lng, lat, bornAt: performance.now(), color })
  if (arrivalRipples.length > 14) arrivalRipples.shift()
}

function baseScale(): number {
  // Fit ~62° longitude (73..135) and ~37° latitude (17..54) comfortably inside stage
  const padW = canvasSize.w * 0.84
  const padH = Math.max(180, (canvasSize.h - 150) * 0.84)
  return Math.min(padW / (62 * COS_35), padH / 36.5)
}

function project(lng: number, lat: number): [number, number] {
  const s = baseScale() * camera.zoom
  const cx = canvasSize.w * 0.52
  const cy = (canvasSize.h - 70) * 0.48
  const x = cx + (lng - camera.lng) * COS_35 * s
  const y = cy - (lat - camera.lat) * s
  return [x, y]
}

function unproject(x: number, y: number): [number, number] {
  const s = baseScale() * camera.zoom
  const cx = canvasSize.w * 0.52
  const cy = (canvasSize.h - 70) * 0.48
  const lng = camera.lng + (x - cx) / (COS_35 * s)
  const lat = camera.lat - (y - cy) / s
  return [lng, lat]
}

function fitAllStops(animate = true) {
  const stops = odyssey.value.stops
  if (!stops.length) {
    cameraTarget.lng = 105.2
    cameraTarget.lat = 34.5
    cameraTarget.zoom = 1.0
    if (!animate) Object.assign(camera, cameraTarget)
    return
  }
  let minLng = Infinity
  let maxLng = -Infinity
  let minLat = Infinity
  let maxLat = -Infinity
  for (const s of stops) {
    if (s.lng < minLng) minLng = s.lng
    if (s.lng > maxLng) maxLng = s.lng
    if (s.lat < minLat) minLat = s.lat
    if (s.lat > maxLat) maxLat = s.lat
  }
  // Keep natural geographic context visible whether regional, national, or multi-continent global
  const spanLng = Math.max(16, (maxLng - minLng) * 1.28)
  const spanLat = Math.max(11, (maxLat - minLat) * 1.32)
  const fitScale = Math.min(
    (canvasSize.w * 0.78) / (spanLng * COS_35),
    (Math.max(200, canvasSize.h - 180) * 0.78) / spanLat,
  )
  const targetZoom = Math.min(3.4, Math.max(0.16, fitScale / Math.max(1, baseScale())))
  const lngOffset = canvasSize.w >= 768 ? Math.min(4.5, spanLng * 0.04) : 0
  cameraTarget.lng = (minLng + maxLng) * 0.5 - lngOffset
  cameraTarget.lat = (minLat + maxLat) * 0.5 - Math.min(3.5, spanLat * 0.03)
  cameraTarget.zoom = targetZoom
  if (!animate) {
    camera.lng = cameraTarget.lng
    camera.lat = cameraTarget.lat
    camera.zoom = cameraTarget.zoom
  }
}

function zoomBy(factor: number, pivotX?: number, pivotY?: number) {
  const nextZoom = Math.min(8.5, Math.max(0.15, cameraTarget.zoom * factor))
  if (pivotX !== undefined && pivotY !== undefined) {
    const [beforeLng, beforeLat] = unproject(pivotX, pivotY)
    const ratio = camera.zoom / nextZoom
    cameraTarget.lng = beforeLng + (camera.lng - beforeLng) * ratio
    cameraTarget.lat = beforeLat + (camera.lat - beforeLat) * ratio
  }
  cameraTarget.zoom = nextZoom
}

/* ==================== POINTER PAN, PINCH & HOVER HIT-TESTING ==================== */
const activePointers = new Map<number, { x: number; y: number }>()
let dragStartX = 0
let dragStartY = 0
let lastPanX = 0
let lastPanY = 0
let dragMoved = false
let lastPinchDist = 1

const hoveredCityKey = ref<string | null>(null)
const hoverPos = reactive({ x: 0, y: 0 })

interface RenderedCityNode {
  cityKey: string
  city: string
  x: number
  y: number
  radius: number
  visits: number
  photos: number
  firstYear: number
  lastYear: number
  coverUrl: string
  latestStopIndex: number
}
let renderedCitiesSnapshot: RenderedCityNode[] = []

const hoveredCityInfo = computed(() => {
  if (!hoveredCityKey.value) return null
  return renderedCitiesSnapshot.find(c => c.cityKey === hoveredCityKey.value) || null
})

function onCanvasPointerDown(e: PointerEvent) {
  if (!canvasEl.value) return
  const rect = canvasEl.value.getBoundingClientRect()
  const x = e.clientX - rect.left
  const y = e.clientY - rect.top
  activePointers.set(e.pointerId, { x, y })
  try {
    canvasEl.value.setPointerCapture(e.pointerId)
  } catch { /* ignore */ }

  if (activePointers.size === 1) {
    dragStartX = lastPanX = x
    dragStartY = lastPanY = y
    dragMoved = false
  } else if (activePointers.size === 2) {
    const pts = [...activePointers.values()]
    lastPinchDist = Math.hypot(pts[1]!.x - pts[0]!.x, pts[1]!.y - pts[0]!.y) || 1
    dragMoved = true
  }
}

function onCanvasPointerMove(e: PointerEvent) {
  if (!canvasEl.value) return
  const rect = canvasEl.value.getBoundingClientRect()
  const x = e.clientX - rect.left
  const y = e.clientY - rect.top

  if (!activePointers.has(e.pointerId)) {
    // Desktop hover hit-test against city beacons
    let hit: RenderedCityNode | null = null
    let bestD = 22
    for (const node of renderedCitiesSnapshot) {
      const d = Math.hypot(x - node.x, y - node.y)
      if (d < Math.max(16, node.radius + 8) && d < bestD) {
        bestD = d
        hit = node
      }
    }
    hoveredCityKey.value = hit?.cityKey || null
    if (hit) {
      hoverPos.x = Math.min(canvasSize.w - 236, Math.max(12, hit.x + 16))
      hoverPos.y = Math.min(canvasSize.h - 170, Math.max(64, hit.y - 26))
    }
    return
  }

  activePointers.set(e.pointerId, { x, y })
  if (activePointers.size === 1) {
    const dx = x - lastPanX
    const dy = y - lastPanY
    lastPanX = x
    lastPanY = y
    if (Math.hypot(x - dragStartX, y - dragStartY) > 4) {
      dragMoved = true
      cameraFollow.value = false
    }
    if (dragMoved) {
      const s = baseScale() * camera.zoom
      camera.lng -= dx / (COS_35 * s)
      camera.lat += dy / s
      cameraTarget.lng = camera.lng
      cameraTarget.lat = camera.lat
    }
  } else if (activePointers.size >= 2) {
    const pts = [...activePointers.values()]
    const dist = Math.hypot(pts[1]!.x - pts[0]!.x, pts[1]!.y - pts[0]!.y) || 1
    const midX = (pts[0]!.x + pts[1]!.x) * 0.5
    const midY = (pts[0]!.y + pts[1]!.y) * 0.5
    cameraFollow.value = false
    zoomBy(dist / lastPinchDist, midX, midY)
    camera.zoom = cameraTarget.zoom
    camera.lng = cameraTarget.lng
    camera.lat = cameraTarget.lat
    lastPinchDist = dist
    dragMoved = true
  }
}

function onCanvasPointerUp(e: PointerEvent) {
  if (!canvasEl.value) return
  const rect = canvasEl.value.getBoundingClientRect()
  const x = e.clientX - rect.left
  const y = e.clientY - rect.top
  const wasClick = activePointers.size === 1 && !dragMoved
  activePointers.delete(e.pointerId)
  try {
    canvasEl.value.releasePointerCapture(e.pointerId)
  } catch { /* ignore */ }

  if (wasClick) {
    for (const node of renderedCitiesSnapshot) {
      if (Math.hypot(x - node.x, y - node.y) <= Math.max(18, node.radius + 9)) {
        isPlaying.value = false
        seekToStop(node.latestStopIndex, false)
        return
      }
    }
  }
}

function onCanvasWheel(e: WheelEvent) {
  if (!canvasEl.value) return
  const rect = canvasEl.value.getBoundingClientRect()
  const mx = e.clientX - rect.left
  const my = e.clientY - rect.top
  const delta = e.deltaMode === 1 ? e.deltaY * 24 : e.deltaY
  cameraFollow.value = false
  zoomBy(Math.exp(-delta * 0.0015), mx, my)
}

/* ==================== CURVED ARC & CANVAS RENDERING PIPELINE ==================== */
function computeArcControlPoint(
  x1: number,
  y1: number,
  x2: number,
  y2: number,
  seedSign = 1,
): [number, number] {
  const mx = (x1 + x2) * 0.5
  const my = (y1 + y2) * 0.5
  const dx = x2 - x1
  const dy = y2 - y1
  const dist = Math.hypot(dx, dy) || 1
  // Gentle upward & lateral spherical lift proportional to chord distance
  const lift = Math.min(115, dist * 0.21)
  const nx = (-dy / dist) * seedSign
  const ny = (dx / dist) * seedSign
  // Bias lift slightly northward (negative Y) so east-west flights arch like 3D great circles
  const cyOffset = ny * lift * 0.55 - lift * 0.52
  const cxOffset = nx * lift * 0.55
  return [mx + cxOffset, my + cyOffset]
}

function evalQuadBezier(
  x1: number,
  y1: number,
  cx: number,
  cy: number,
  x2: number,
  y2: number,
  t: number,
): [number, number] {
  const u = 1 - t
  return [
    u * u * x1 + 2 * u * t * cx + t * t * x2,
    u * u * y1 + 2 * u * t * cy + t * t * y2,
  ]
}

/** Subdivide quadratic Bezier from [0..t] using De Casteljau's algorithm */
function tracePartialQuadBezier(
  ctx: CanvasRenderingContext2D,
  x1: number,
  y1: number,
  cx: number,
  cy: number,
  x2: number,
  y2: number,
  t: number,
) {
  const p01x = x1 + (cx - x1) * t
  const p01y = y1 + (cy - y1) * t
  const ex = (1 - t) * (1 - t) * x1 + 2 * (1 - t) * t * cx + t * t * x2
  const ey = (1 - t) * (1 - t) * y1 + 2 * (1 - t) * t * cy + t * t * y2
  ctx.beginPath()
  ctx.moveTo(x1, y1)
  ctx.quadraticCurveTo(p01x, p01y, ex, ey)
}

function renderFrame(now: number) {
  const canvas = canvasEl.value
  if (!canvas) return
  const ctx = canvas.getContext('2d')
  if (!ctx) return

  const { w, h, dpr } = canvasSize
  if (w <= 0 || h <= 0) return

  ctx.save()
  ctx.scale(dpr, dpr)

  const dark = isDarkMode.value
  const warm = !dark && currentSkin.value === 'warm'
  const themeRgb = currentTheme.value.rgb
  const themeHex = currentTheme.value.primary

  // 1. Background Atmosphere
  ctx.fillStyle = dark ? '#070b12' : warm ? '#f2efe9' : '#f5f6f8'
  ctx.fillRect(0, 0, w, h)

  const bgGlow = ctx.createRadialGradient(w * 0.5, h * 0.45, 20, w * 0.5, h * 0.45, Math.max(w, h) * 0.68)
  bgGlow.addColorStop(0, dark ? `rgba(${themeRgb}, 0.11)` : `rgba(${themeRgb}, 0.08)`)
  bgGlow.addColorStop(0.6, dark ? 'rgba(13, 21, 36, 0.35)' : warm ? 'rgba(235, 229, 218, 0.35)' : 'rgba(226, 232, 240, 0.35)')
  bgGlow.addColorStop(1, 'rgba(0, 0, 0, 0)')
  ctx.fillStyle = bgGlow
  ctx.fillRect(0, 0, w, h)

  // 2. Full Global Cartographic Latitude / Longitude Graticule (-180..+180, -60..+80)
  const [viewMinLng, viewMaxLat] = unproject(-40, -40)
  const [viewMaxLng, viewMinLat] = unproject(w + 40, h + 40)
  const gratStep = camera.zoom < 0.52 ? 20 : 10
  ctx.save()
  ctx.strokeStyle = dark ? 'rgba(148, 163, 184, 0.055)' : warm ? 'rgba(120, 113, 108, 0.08)' : 'rgba(100, 116, 139, 0.08)'
  ctx.lineWidth = 1
  for (let lng = -180; lng <= 180; lng += gratStep) {
    if (lng < viewMinLng - gratStep || lng > viewMaxLng + gratStep) continue
    const [xTop, yTop] = project(lng, 82)
    const [xBot, yBot] = project(lng, -62)
    ctx.beginPath()
    ctx.moveTo(xTop, yTop)
    ctx.lineTo(xBot, yBot)
    ctx.stroke()
  }
  for (let lat = -60; lat <= 80; lat += gratStep) {
    if (lat < viewMinLat - gratStep || lat > viewMaxLat + gratStep) continue
    const [xL, yL] = project(-185, lat)
    const [xR, yR] = project(185, lat)
    ctx.beginPath()
    ctx.moveTo(xL, yL)
    ctx.lineTo(xR, yR)
    ctx.stroke()
  }
  ctx.restore()

  // Compute cumulative unlocked countries, provinces, cities, and corridors up to current `playhead`
  const stops = odyssey.value.stops
  const baseIdx = Math.min(stops.length - 1, Math.max(0, Math.floor(playhead.value)))
  const legFrac = Math.max(0, Math.min(1, playhead.value - baseIdx))

  const unlockedProvinces = new Map<string, { visits: number; photos: number; firstIdx: number }>()
  const unlockedCountries = new Map<string, { visits: number; photos: number; firstIdx: number }>()
  const cityAccum = new Map<
    string,
    {
      cityKey: string
      city: string
      lng: number
      lat: number
      visits: number
      photos: number
      firstYear: number
      lastYear: number
      coverUrl: string
      isFirstAtCurrent: boolean
      latestStopIndex: number
    }
  >()

  for (let i = 0; i <= baseIdx && i < stops.length; i++) {
    const st = stops[i]!
    if (!st.isDomestic && st.countryCode) {
      const cState = unlockedCountries.get(st.countryCode)
      if (cState) {
        cState.visits += 1
        cState.photos += st.photoCount
      } else {
        unlockedCountries.set(st.countryCode, { visits: 1, photos: st.photoCount, firstIdx: i })
      }
    }
    if (st.province) {
      const pEntry = unlockedProvinces.get(st.province)
      if (pEntry) {
        pEntry.visits += 1
        pEntry.photos += st.photoCount
      } else {
        unlockedProvinces.set(st.province, { visits: 1, photos: st.photoCount, firstIdx: i })
      }
    }
    const cEntry = cityAccum.get(st.cityKey)
    if (cEntry) {
      cEntry.visits += 1
      cEntry.photos += st.photoCount
      cEntry.lastYear = Math.max(cEntry.lastYear, st.year)
      cEntry.coverUrl = st.coverUrl
      cEntry.latestStopIndex = i
      if (i === baseIdx) cEntry.isFirstAtCurrent = false
    } else {
      cityAccum.set(st.cityKey, {
        cityKey: st.cityKey,
        city: st.shortCity,
        lng: st.lng,
        lat: st.lat,
        visits: 1,
        photos: st.photoCount,
        firstYear: st.year,
        lastYear: st.year,
        coverUrl: st.coverUrl,
        isFirstAtCurrent: i === baseIdx,
        latestStopIndex: i,
      })
    }
  }

  // 3A. Render 174 Global Countries Backdrop & Cumulative Overseas Illumination (Viewport-Culled)
  ctx.save()
  ctx.lineJoin = 'round'
  for (const country of WORLD_COUNTRY_SHAPES) {
    const [cMinLng, cMinLat, cMaxLng, cMaxLat] = country.bbox
    if (cMaxLng < viewMinLng || cMinLng > viewMaxLng || cMaxLat < viewMinLat || cMinLat > viewMaxLat) {
      continue
    }
    const state = unlockedCountries.get(country.code)
    const justUnlocked = state && state.firstIdx === baseIdx && legFrac < 0.45

    ctx.beginPath()
    for (const ring of country.rings) {
      for (let k = 0; k < ring.length; k++) {
        const [px, py] = project(ring[k]![0], ring[k]![1])
        if (k === 0) ctx.moveTo(px, py)
        else ctx.lineTo(px, py)
      }
      ctx.closePath()
    }

    if (state) {
      const weight = Math.min(1, 0.24 + Math.log10(1 + state.photos) * 0.24 + state.visits * 0.06)
      ctx.fillStyle = justUnlocked
        ? dark ? 'rgba(251, 191, 36, 0.26)' : 'rgba(245, 158, 11, 0.24)'
        : dark
          ? `rgba(${themeRgb}, ${(0.10 + weight * 0.18).toFixed(3)})`
          : `rgba(${themeRgb}, ${(0.11 + weight * 0.22).toFixed(3)})`
      ctx.fill()
      ctx.strokeStyle = justUnlocked
        ? 'rgba(251, 191, 36, 0.78)'
        : dark
          ? `rgba(${themeRgb}, 0.42)`
          : `rgba(${themeRgb}, 0.48)`
      ctx.lineWidth = justUnlocked ? 1.5 : 0.95
      ctx.stroke()
    } else {
      // Quiet continental landmass silhouette surrounding China
      ctx.fillStyle = dark ? 'rgba(14, 20, 32, 0.48)' : warm ? 'rgba(232, 227, 217, 0.52)' : 'rgba(226, 232, 240, 0.56)'
      ctx.fill()
      ctx.strokeStyle = dark ? 'rgba(148, 163, 184, 0.09)' : warm ? 'rgba(140, 132, 120, 0.18)' : 'rgba(148, 163, 184, 0.24)'
      ctx.lineWidth = 0.65
      ctx.stroke()
    }
  }
  ctx.restore()

  // 3B. Render 34 High-Resolution Chinese Provinces with Cumulative Illumination
  ctx.save()
  ctx.lineJoin = 'round'
  for (const prov of CHINA_PROVINCE_SHAPES) {
    const state = unlockedProvinces.get(prov.name)
    const justUnlocked = state && state.firstIdx === baseIdx && legFrac < 0.45

    ctx.beginPath()
    for (const ring of prov.rings) {
      for (let k = 0; k < ring.length; k++) {
        const [px, py] = project(ring[k]![0], ring[k]![1])
        if (k === 0) ctx.moveTo(px, py)
        else ctx.lineTo(px, py)
      }
      ctx.closePath()
    }

    if (state) {
      const weight = Math.min(1, 0.22 + Math.log10(1 + state.photos) * 0.24 + state.visits * 0.05)
      if (justUnlocked) {
        ctx.fillStyle = dark ? 'rgba(251, 191, 36, 0.24)' : 'rgba(245, 158, 11, 0.22)'
      } else {
        ctx.fillStyle = dark
          ? `rgba(${themeRgb}, ${(0.08 + weight * 0.17).toFixed(3)})`
          : `rgba(${themeRgb}, ${(0.09 + weight * 0.21).toFixed(3)})`
      }
      ctx.fill()
      ctx.strokeStyle = justUnlocked
        ? 'rgba(251, 191, 36, 0.72)'
        : dark
          ? `rgba(${themeRgb}, 0.36)`
          : `rgba(${themeRgb}, 0.42)`
      ctx.lineWidth = justUnlocked ? 1.6 : 1.05
      ctx.stroke()
    } else {
      ctx.fillStyle = dark ? 'rgba(18, 26, 40, 0.62)' : warm ? 'rgba(227, 221, 210, 0.66)' : 'rgba(226, 232, 240, 0.68)'
      ctx.fill()
      ctx.strokeStyle = dark ? 'rgba(148, 163, 184, 0.14)' : warm ? 'rgba(140, 132, 120, 0.28)' : 'rgba(148, 163, 184, 0.34)'
      ctx.lineWidth = 0.75
      ctx.stroke()
    }
  }
  ctx.restore()

  // 4. Optional Lens 3: Memory Nebula Glow Layer
  if (visualLens.value === 'nebula') {
    ctx.save()
    const maxPhotos = Math.max(30, ...[...cityAccum.values()].map(c => c.photos))
    for (const city of cityAccum.values()) {
      const [cx, cy] = project(city.lng, city.lat)
      const weight = Math.log(1 + city.photos) / Math.log(1 + maxPhotos)
      const rad = (24 + weight * 56) * Math.pow(camera.zoom, 0.45)
      const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, rad)
      grad.addColorStop(0, dark ? 'rgba(253, 224, 71, 0.56)' : 'rgba(245, 158, 11, 0.48)')
      grad.addColorStop(0.38, `rgba(${themeRgb}, 0.28)`)
      grad.addColorStop(1, `rgba(${themeRgb}, 0)`)
      ctx.fillStyle = grad
      ctx.beginPath()
      ctx.arc(cx, cy, rad, 0, Math.PI * 2)
      ctx.fill()
    }
    ctx.restore()
  }

  // 5. Render Cumulative Trajectory Arcs / Bundled Life Arteries
  const completedLegCount = baseIdx // Legs `0->1`, `1->2`, ..., `(baseIdx-1)->baseIdx` are complete!

  if (visualLens.value === 'arteries') {
    // Aggregate undirected corridors A <-> B up to completedLegCount
    const corridors = new Map<
      string,
      { a: CompiledOdysseyStop; b: CompiledOdysseyStop; count: number; lastLegIdx: number }
    >()
    for (let i = 1; i <= completedLegCount && i < stops.length; i++) {
      const from = stops[i - 1]!
      const to = stops[i]!
      if (from.cityKey === to.cityKey) continue
      const pairKey = [from.cityKey, to.cityKey].sort().join('⇄')
      const existing = corridors.get(pairKey)
      if (existing) {
        existing.count += 1
        existing.lastLegIdx = i
      } else {
        corridors.set(pairKey, { a: from, b: to, count: 1, lastLegIdx: i })
      }
    }

    ctx.save()
    ctx.lineCap = 'round'
    for (const [, corr] of corridors) {
      const [x1, y1] = project(corr.a.lng, corr.a.lat)
      const [x2, y2] = project(corr.b.lng, corr.b.lat)
      const [cx, cy] = computeArcControlPoint(x1, y1, x2, y2, 1)
      const width = Math.min(7.5, 1.4 + Math.log2(corr.count + 1) * 1.65)
      const isStrong = corr.count >= 2

      // Outer arterial aura
      ctx.strokeStyle = isStrong
        ? dark
          ? 'rgba(251, 191, 36, 0.24)'
          : 'rgba(245, 158, 11, 0.26)'
        : `rgba(${themeRgb}, 0.16)`
      ctx.lineWidth = width * 2.3
      ctx.beginPath()
      ctx.moveTo(x1, y1)
      ctx.quadraticCurveTo(cx, cy, x2, y2)
      ctx.stroke()

      // Core silk artery
      ctx.strokeStyle = isStrong
        ? dark
          ? 'rgba(253, 224, 71, 0.88)'
          : 'rgba(217, 119, 6, 0.88)'
        : dark
          ? `rgba(${themeRgb}, 0.62)`
          : `rgba(${themeRgb}, 0.68)`
      ctx.lineWidth = width
      ctx.beginPath()
      ctx.moveTo(x1, y1)
      ctx.quadraticCurveTo(cx, cy, x2, y2)
      ctx.stroke()

      // Flowing pulse spark along multi-visit corridors
      if (isStrong) {
        const flowT = ((now * 0.00038 + corr.lastLegIdx * 0.19) % 1 + 1) % 1
        const [fx, fy] = evalQuadBezier(x1, y1, cx, cy, x2, y2, flowT)
        ctx.fillStyle = '#fffbeb'
        ctx.beginPath()
        ctx.arc(fx, fy, 2.6, 0, Math.PI * 2)
        ctx.fill()
      }
    }
    ctx.restore()
  } else {
    // Cumulative Chronological Odyssey Arcs with 3-Tier Temporal Age Patina + Focused Journey Highlight
    const pairSeenCount = new Map<string, number>()
    const fJourney = focusedJourney.value
    ctx.save()
    ctx.lineCap = 'round'

    for (let i = 1; i <= completedLegCount && i < stops.length; i++) {
      const from = stops[i - 1]!
      const to = stops[i]!
      if (from.cityKey === to.cityKey) continue

      const inFocusedJourney = fJourney
        ? (i - 1 >= fJourney.startStopIndex && i <= fJourney.endStopIndex)
        : true

      // When fineGpsPoints are loaded for the focused journey, skip coarse arcs inside that journey so the exact GPS polyline shines cleanly!
      if (fJourney && inFocusedJourney && fineGpsPoints.value.length > 1) {
        continue
      }

      const pairKey = [from.cityKey, to.cityKey].sort().join('⇄')
      const seen = (pairSeenCount.get(pairKey) || 0) + 1
      pairSeenCount.set(pairKey, seen)

      const [x1, y1] = project(from.lng, from.lat)
      const [x2, y2] = project(to.lng, to.lat)
      const sign = from.cityKey < to.cityKey ? 1 : -1
      const [cx, cy] = computeArcControlPoint(x1, y1, x2, y2, sign * (0.85 + Math.min(3, seen - 1) * 0.16))

      const ageSteps = completedLegCount - i + legFrac
      const isRecent = fJourney ? inFocusedJourney : ageSteps < 3.5
      const isMigrationLeg = !fJourney && to.isBaseMigration

      const alpha = fJourney && !inFocusedJourney
        ? 0.09
        : isMigrationLeg
          ? 0.9
          : isRecent
            ? (fJourney ? 0.94 : Math.max(0.5, 0.92 - ageSteps * 0.12))
            : visualLens.value === 'nebula'
              ? 0.26
              : Math.min(0.64, 0.36 + Math.log2(seen) * 0.1)

      const lineW = fJourney && !inFocusedJourney
        ? 1.0
        : isMigrationLeg
          ? 2.9
          : isRecent
            ? (fJourney ? 3.0 : 2.5 - ageSteps * 0.2)
            : Math.min(2.8, 1.35 + Math.log2(seen) * 0.5)

      if (isRecent || isMigrationLeg) {
        // Subtle glow under recent or home-migration arcs
        ctx.strokeStyle = isMigrationLeg
          ? `rgba(251, 191, 36, ${(alpha * 0.34).toFixed(3)})`
          : `rgba(${themeRgb}, ${(alpha * 0.32).toFixed(3)})`
        ctx.lineWidth = lineW * 2.8
        ctx.beginPath()
        ctx.moveTo(x1, y1)
        ctx.quadraticCurveTo(cx, cy, x2, y2)
        ctx.stroke()
      }

      const grad = ctx.createLinearGradient(x1, y1, x2, y2)
      if (isMigrationLeg) {
        grad.addColorStop(0, `rgba(${themeRgb}, ${(alpha * 0.65).toFixed(3)})`)
        grad.addColorStop(1, `rgba(251, 191, 36, ${alpha.toFixed(3)})`)
      } else if (isRecent) {
        grad.addColorStop(0, `rgba(${themeRgb}, ${(alpha * 0.55).toFixed(3)})`)
        grad.addColorStop(1, dark ? `rgba(253, 224, 71, ${alpha.toFixed(3)})` : `rgba(${themeRgb}, ${alpha.toFixed(3)})`)
      } else {
        const patina = dark ? `rgba(${themeRgb}, ${alpha.toFixed(3)})` : `rgba(${themeRgb}, ${(alpha * 1.15).toFixed(3)})`
        grad.addColorStop(0, patina)
        grad.addColorStop(1, patina)
      }

      ctx.strokeStyle = grad
      ctx.lineWidth = lineW
      ctx.beginPath()
      ctx.moveTo(x1, y1)
      ctx.quadraticCurveTo(cx, cy, x2, y2)
      ctx.stroke()
    }
    ctx.restore()

    // 5B. Fine-Grained GPS Trajectory Polyline (when inspecting a focused single journey with real GPS points!)
    if (fJourney && fineGpsPoints.value.length > 1) {
      const spanStops = fJourney.endStopIndex - fJourney.startStopIndex
      const progressRatio = spanStops <= 0
        ? 1
        : Math.min(1, Math.max(0, (playhead.value - fJourney.startStopIndex) / spanStops))
      const drawCount = Math.max(2, Math.round(progressRatio * fineGpsPoints.value.length))

      ctx.save()
      ctx.lineJoin = 'round'
      ctx.lineCap = 'round'

      // Outer golden/theme GPS aura
      ctx.beginPath()
      for (let k = 0; k < drawCount && k < fineGpsPoints.value.length; k++) {
        const pt = fineGpsPoints.value[k]!
        const [px, py] = project(pt.lng, pt.lat)
        if (k === 0) ctx.moveTo(px, py)
        else ctx.lineTo(px, py)
      }
      ctx.strokeStyle = 'rgba(251, 191, 36, 0.32)'
      ctx.lineWidth = 7
      ctx.stroke()

      // Crisp fine GPS core line
      ctx.strokeStyle = dark ? '#fde047' : themeHex
      ctx.lineWidth = 2.8
      ctx.stroke()

      // Subtle micro GPS breadcrumbs
      ctx.fillStyle = dark ? 'rgba(255,255,255,0.75)' : themeHex
      const dotStep = Math.max(1, Math.floor(fineGpsPoints.value.length / 28))
      for (let k = 0; k < drawCount && k < fineGpsPoints.value.length; k += dotStep) {
        const pt = fineGpsPoints.value[k]!
        const [px, py] = project(pt.lng, pt.lat)
        ctx.beginPath()
        ctx.arc(px, py, 2.2, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.restore()
    }
  }

  // 6. Active In-Flight Comet Leg (`baseIdx -> baseIdx + 1` when `legFrac > 0`)
  let cometPos: [number, number] | null = null
  if (baseIdx < stops.length - 1 && legFrac > 0.002) {
    const from = stops[baseIdx]!
    const to = stops[baseIdx + 1]!
    const [x1, y1] = project(from.lng, from.lat)
    const [x2, y2] = project(to.lng, to.lat)
    const sign = from.cityKey < to.cityKey ? 1 : -1
    const [cx, cy] = computeArcControlPoint(x1, y1, x2, y2, sign)

    ctx.save()
    ctx.lineCap = 'round'

    // Ground chord shadow
    ctx.strokeStyle = dark ? 'rgba(255, 255, 255, 0.07)' : 'rgba(15, 23, 42, 0.08)'
    ctx.setLineDash([4, 5])
    ctx.lineWidth = 1
    ctx.beginPath()
    ctx.moveTo(x1, y1)
    ctx.lineTo(x1 + (x2 - x1) * legFrac, y1 + (y2 - y1) * legFrac)
    ctx.stroke()
    ctx.setLineDash([])

    // Outer comet beam glow
    tracePartialQuadBezier(ctx, x1, y1, cx, cy, x2, y2, legFrac)
    ctx.strokeStyle = 'rgba(251, 191, 36, 0.36)'
    ctx.lineWidth = 8
    ctx.stroke()

    // Inner incandescent comet trail
    tracePartialQuadBezier(ctx, x1, y1, cx, cy, x2, y2, legFrac)
    const cometGrad = ctx.createLinearGradient(x1, y1, x2, y2)
    cometGrad.addColorStop(0, `rgba(${themeRgb}, 0.35)`)
    cometGrad.addColorStop(1, '#fde047')
    ctx.strokeStyle = cometGrad
    ctx.lineWidth = 3.1
    ctx.stroke()

    cometPos = evalQuadBezier(x1, y1, cx, cy, x2, y2, legFrac)
    ctx.restore()
  }

  // 7. Arrival Ripples (Expanding Sonar Waves)
  for (let r = arrivalRipples.length - 1; r >= 0; r--) {
    const rip = arrivalRipples[r]!
    const rawElapsed = (now - rip.bornAt) / 1350
    if (rawElapsed >= 1) {
      arrivalRipples.splice(r, 1)
      continue
    }
    const elapsed = Math.max(0, rawElapsed)
    const [rx, ry] = project(rip.lng, rip.lat)
    const ease = 1 - Math.pow(1 - elapsed, 2.4)
    const rad = Math.max(0.5, 6 + ease * 40)
    ctx.save()
    ctx.strokeStyle = rip.color
    ctx.globalAlpha = Math.max(0, (1 - elapsed) * 0.78)
    ctx.lineWidth = Math.max(0.4, 2.2 * (1 - elapsed * 0.6))
    ctx.beginPath()
    ctx.arc(rx, ry, rad, 0, Math.PI * 2)
    ctx.stroke()
    ctx.restore()
  }

  // 8. City Memory Nodes, Tree-Ring Halos, Home-Base Astrolabe & Smart Non-Overlapping Labels
  const activeHomeName = currentEra.value?.homeCity || odyssey.value.superlatives.homeBaseCity
  const curStop = stops[baseIdx]
  const fJourneyForNodes = focusedJourney.value
  const focusedJourneyCityOrder = new Map<string, number>()
  if (fJourneyForNodes) {
    let seq = 1
    for (let j = fJourneyForNodes.startStopIndex; j <= fJourneyForNodes.endStopIndex && j < stops.length; j++) {
      const ck = stops[j]!.cityKey
      if (!focusedJourneyCityOrder.has(ck)) {
        focusedJourneyCityOrder.set(ck, seq++)
      }
    }
  }
  const nextSnapshot: RenderedCityNode[] = []

  const sortedCities = [...cityAccum.values()].sort(
    (a, b) => a.visits - b.visits || a.photos - b.photos,
  )

  for (const node of sortedCities) {
    const [x, y] = project(node.lng, node.lat)
    const inFocusedTrip = !fJourneyForNodes || focusedJourneyCityOrder.has(node.cityKey)
    const isCurrentCity = curStop?.cityKey === node.cityKey && legFrac < 0.25
    const isEraHome = node.city === activeHomeName
    const isHovered = hoveredCityKey.value === node.cityKey
    const coreR = Math.min(8.5, 3.4 + Math.sqrt(node.visits) * 1.35)

    nextSnapshot.push({
      cityKey: node.cityKey,
      city: node.city,
      x,
      y,
      radius: coreR,
      visits: node.visits,
      photos: node.photos,
      firstYear: node.firstYear,
      lastYear: node.lastYear,
      coverUrl: node.coverUrl,
      latestStopIndex: node.latestStopIndex,
    })

    ctx.save()
    if (!inFocusedTrip && !isHovered) {
      ctx.globalAlpha = 0.24
    }

    // Rotating Home-Base Astrolabe Ring
    if (isEraHome) {
      ctx.save()
      ctx.translate(x, y)
      ctx.rotate(astrolabeAngle)
      ctx.setLineDash([4, 4])
      ctx.strokeStyle = dark ? 'rgba(251, 191, 36, 0.75)' : 'rgba(217, 119, 6, 0.78)'
      ctx.lineWidth = 1.4
      ctx.beginPath()
      ctx.arc(0, 0, coreR + 9, 0, Math.PI * 2)
      ctx.stroke()
      ctx.restore()
    }

    // Tree-ring revisit halos (up to 3 concentric memory rings)
    const extraRings = Math.min(3, node.visits - 1)
    for (let ringIdx = 1; ringIdx <= extraRings; ringIdx++) {
      ctx.strokeStyle = dark
        ? `rgba(${themeRgb}, ${(0.36 - ringIdx * 0.08).toFixed(2)})`
        : `rgba(${themeRgb}, ${(0.42 - ringIdx * 0.09).toFixed(2)})`
      ctx.lineWidth = 1
      ctx.beginPath()
      ctx.arc(x, y, coreR + ringIdx * 3.4, 0, Math.PI * 2)
      ctx.stroke()
    }

    // Soft outer beacon glow
    const glowR = isCurrentCity || isHovered ? coreR * 3.6 : coreR * 2.4
    const aura = ctx.createRadialGradient(x, y, 1, x, y, glowR)
    if (isCurrentCity || isEraHome) {
      aura.addColorStop(0, 'rgba(253, 224, 71, 0.9)')
      aura.addColorStop(0.45, 'rgba(245, 158, 11, 0.32)')
      aura.addColorStop(1, 'rgba(245, 158, 11, 0)')
    } else {
      aura.addColorStop(0, dark ? '#ffffff' : themeHex)
      aura.addColorStop(0.42, `rgba(${themeRgb}, 0.35)`)
      aura.addColorStop(1, `rgba(${themeRgb}, 0)`)
    }
    ctx.fillStyle = aura
    ctx.beginPath()
    ctx.arc(x, y, glowR, 0, Math.PI * 2)
    ctx.fill()

    // Crisp pearl core
    ctx.fillStyle = isCurrentCity || isEraHome ? '#fbbf24' : themeHex
    ctx.beginPath()
    ctx.arc(x, y, coreR, 0, Math.PI * 2)
    ctx.fill()

    ctx.fillStyle = '#ffffff'
    ctx.beginPath()
    ctx.arc(x, y, Math.max(1.6, coreR * 0.45), 0, Math.PI * 2)
    ctx.fill()

    ctx.restore()
  }

  // Draw active flying Comet Head on top of everything!
  if (cometPos) {
    const [cx, cy] = cometPos
    ctx.save()
    const headGlow = ctx.createRadialGradient(cx, cy, 1, cx, cy, 20)
    headGlow.addColorStop(0, 'rgba(255, 255, 255, 1)')
    headGlow.addColorStop(0.3, 'rgba(253, 224, 71, 0.85)')
    headGlow.addColorStop(1, 'rgba(251, 191, 36, 0)')
    ctx.fillStyle = headGlow
    ctx.beginPath()
    ctx.arc(cx, cy, 20, 0, Math.PI * 2)
    ctx.fill()

    ctx.fillStyle = '#ffffff'
    ctx.beginPath()
    ctx.arc(cx, cy, 4.5, 0, Math.PI * 2)
    ctx.fill()
    ctx.restore()
  }

  // Collision-free City Typography Labels (Respects `uiPanels.cityLabels`; when turned off, only hovered city shows label!)
  const labelCandidates = (uiPanels.value.cityLabels
    ? [...nextSnapshot]
    : nextSnapshot.filter(n => n.cityKey === hoveredCityKey.value)
  ).sort((a, b) => {
    const aInTrip = focusedJourneyCityOrder.has(a.cityKey)
    const bInTrip = focusedJourneyCityOrder.has(b.cityKey)
    const aPri =
      (aInTrip ? 2000 : 0) +
      (a.cityKey === curStop?.cityKey ? 1000 : 0) +
      (a.city === activeHomeName ? 500 : 0) +
      (a.cityKey === hoveredCityKey.value ? 800 : 0) +
      a.visits * 15 +
      Math.min(80, a.photos * 0.2)
    const bPri =
      (bInTrip ? 2000 : 0) +
      (b.cityKey === curStop?.cityKey ? 1000 : 0) +
      (b.city === activeHomeName ? 500 : 0) +
      (b.cityKey === hoveredCityKey.value ? 800 : 0) +
      b.visits * 15 +
      Math.min(80, b.photos * 0.2)
    return bPri - aPri
  })

  const placedBoxes: { x1: number; y1: number; x2: number; y2: number }[] = []
  const maxLabels = w < 640 ? 12 : 24

  ctx.save()
  for (const item of labelCandidates) {
    if (placedBoxes.length >= maxLabels) break
    if (item.x < 24 || item.x > w - 24 || item.y < 36 || item.y > h - 115) continue
    const tripSeq = focusedJourneyCityOrder.get(item.cityKey)
    if (fJourneyForNodes && !tripSeq && item.cityKey !== hoveredCityKey.value) {
      continue
    }
    const isHighlight =
      Boolean(tripSeq) ||
      item.cityKey === curStop?.cityKey ||
      (!fJourneyForNodes && item.city === activeHomeName) ||
      item.cityKey === hoveredCityKey.value

    ctx.font = `${isHighlight ? '700 12px' : '600 11px'} -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif`
    const text = tripSeq
      ? `${tripSeq}·${item.city}`
      : (item.visits > 1 && isHighlight ? `${item.city} ×${item.visits}` : item.city)
    const tw = ctx.measureText(text).width
    const lx = item.x - tw * 0.5
    const overlapsPlaced = (candidate: { x1: number; y1: number; x2: number; y2: number }) =>
      placedBoxes.some(b => !(candidate.x2 < b.x1 || candidate.x1 > b.x2 || candidate.y2 < b.y1 || candidate.y1 > b.y2))
    let ly = item.y + item.radius + 13
    let box = { x1: lx - 6, y1: ly - 11, x2: lx + tw + 6, y2: ly + 5 }

    if (overlapsPlaced(box)) {
      if (!isHighlight) continue
      // Try placing above the marker dot when two highlighted stops (e.g. Home Base + adjacent district) sit close together
      const aboveLy = item.y - item.radius - 6
      const aboveBox = { x1: lx - 6, y1: aboveLy - 11, x2: lx + tw + 6, y2: aboveLy + 5 }
      if (aboveLy < 36 || overlapsPlaced(aboveBox)) continue
      ly = aboveLy
      box = aboveBox
    }
    placedBoxes.push(box)

    ctx.textAlign = 'center'
    ctx.lineJoin = 'round'
    ctx.strokeStyle = dark ? 'rgba(5, 9, 17, 0.88)' : 'rgba(248, 246, 241, 0.94)'
    ctx.lineWidth = 3.4
    ctx.strokeText(text, item.x, ly)

    ctx.fillStyle = isHighlight
      ? dark
        ? '#fde68a'
        : '#b45309'
      : dark
        ? '#e2e8f0'
        : '#1e293b'
    ctx.fillText(text, item.x, ly)
  }
  ctx.restore()

  renderedCitiesSnapshot = nextSnapshot
  ctx.restore()
}

/* ==================== ANIMATION LOOP ==================== */
let rafId = 0
let lastTick = 0

function tick(now: number) {
  const dt = lastTick ? Math.min(0.064, (now - lastTick) / 1000) : 0.016
  lastTick = now
  astrolabeAngle = (astrolabeAngle + dt * 0.45) % (Math.PI * 2)

  const stops = odyssey.value.stops
  if (isPlaying.value && stops.length > 1) {
    // Advance playhead smoothly: ~0.68 legs per second at 1x speed, subtly slower on long epic flights
    const curIdx = Math.min(stops.length - 2, Math.max(0, Math.floor(playhead.value)))
    const nextStop = stops[curIdx + 1]
    const legKm = nextStop?.legDistanceKm || 400
    const legDurationSec = Math.min(2.3, Math.max(0.95, 0.85 + Math.sqrt(legKm) * 0.024))
    const step = (dt * playbackSpeed.value) / legDurationSec
    const nextVal = playhead.value + step

    const crossedIdx = Math.floor(nextVal)
    if (crossedIdx > lastTriggeredStop && crossedIdx < stops.length) {
      lastTriggeredStop = crossedIdx
      const landed = stops[crossedIdx]!
      spawnRipple(
        landed.lng,
        landed.lat,
        landed.isNewCountry || landed.isNewProvince || landed.isFirstDiscovery ? '#fbbf24' : currentTheme.value.primary,
      )
    }

    const journeyEndCap = focusedJourney.value ? focusedJourney.value.endStopIndex : maxPlayhead.value
    if (nextVal >= journeyEndCap) {
      playhead.value = journeyEndCap
      isPlaying.value = false
    } else {
      playhead.value = nextVal
    }
  }

  // Smooth Cinema Follow Camera
  if (cameraFollow.value && stops.length > 0) {
    const idx = Math.min(stops.length - 1, Math.max(0, Math.floor(playhead.value)))
    const frac = Math.max(0, Math.min(1, playhead.value - idx))
    const a = stops[idx]!
    const b = idx < stops.length - 1 ? stops[idx + 1]! : a
    cameraTarget.lng = a.lng + (b.lng - a.lng) * frac
    cameraTarget.lat = a.lat + (b.lat - a.lat) * frac - 0.9
    const legKm = b.legDistanceKm || 500
    cameraTarget.zoom = legKm > 4500 ? 0.48 : legKm > 2500 ? 0.78 : legKm > 1500 ? 1.18 : legKm > 750 ? 1.52 : 1.92
  }

  // Exponential spring camera smoothing
  const camLerp = 1 - Math.exp(-dt * 6.5)
  camera.lng += (cameraTarget.lng - camera.lng) * camLerp
  camera.lat += (cameraTarget.lat - camera.lat) * camLerp
  camera.zoom += (cameraTarget.zoom - camera.zoom) * camLerp

  renderFrame(now)
  rafId = requestAnimationFrame(tick)
}

function resizeCanvas() {
  if (!stageEl.value || !canvasEl.value) return
  const rect = stageEl.value.getBoundingClientRect()
  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  canvasSize.w = Math.max(1, Math.round(rect.width))
  canvasSize.h = Math.max(1, Math.round(rect.height))
  canvasSize.dpr = dpr
  canvasEl.value.width = Math.round(canvasSize.w * dpr)
  canvasEl.value.height = Math.round(canvasSize.h * dpr)
  renderFrame(performance.now())
}

function resetAndAutoStart() {
  arrivalRipples.length = 0
  lastTriggeredStop = 0
  trajectoryScale.value = 'life'
  ++fineGpsReqId
  fineGpsPoints.value = []
  playhead.value = 0
  nextTick(() => {
    resizeCanvas()
    fitAllStops(false)
    const first = odyssey.value.stops[0]
    if (first) spawnRipple(first.lng, first.lat, '#fbbf24')
    const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    if (prefersReduced) {
      playhead.value = maxPlayhead.value
      isPlaying.value = false
    } else {
      isPlaying.value = true
    }
  })
}

/* ==================== COMMEMORATIVE POSTER EXPORT ==================== */
function exportOdysseyPoster() {
  if (!canvasEl.value) return
  try {
    const src = canvasEl.value
    const out = document.createElement('canvas')
    out.width = src.width
    out.height = src.height
    const ctx = out.getContext('2d')!
    ctx.drawImage(src, 0, 0)

    const s = canvasSize.dpr
    const dark = isDarkMode.value
    const warm = !dark && currentSkin.value === 'warm'
    const pad = 28 * s

    // Bottom editorial poster banner
    const bannerGrad = ctx.createLinearGradient(0, out.height - 150 * s, 0, out.height)
    bannerGrad.addColorStop(0, 'rgba(0,0,0,0)')
    bannerGrad.addColorStop(1, dark ? 'rgba(5, 9, 18, 0.92)' : warm ? 'rgba(242, 239, 233, 0.94)' : 'rgba(245, 246, 248, 0.94)')
    ctx.fillStyle = bannerGrad
    ctx.fillRect(0, out.height - 150 * s, out.width, 150 * s)

    ctx.fillStyle = dark ? '#fde68a' : '#b45309'
    ctx.font = `700 ${12 * s}px -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif`
    ctx.fillText('TRAILSNAP · LIFE ODYSSEY 人生累积行迹志', pad, out.height - 76 * s)

    ctx.fillStyle = dark ? '#f8fafc' : '#1c1917'
    ctx.font = `800 ${24 * s}px -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif`
    ctx.fillText(odyssey.value.title, pad, out.height - 46 * s)

    ctx.fillStyle = dark ? '#cbd5e1' : '#57534e'
    ctx.font = `600 ${13 * s}px -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif`
    const regionStat = liveStats.value.countries > 1
      ? `${liveStats.value.countries} 国家/地区 · ${liveStats.value.provinces} 国内省域`
      : `${liveStats.value.provinces} 省域`
    const summaryLine = `累计跨越 ${liveStats.value.distanceKm.toLocaleString()} km · 点亮 ${regionStat} · ${liveStats.value.cities} 座人生城市 · ${liveStats.value.photos.toLocaleString()} 张珍藏影像`
    ctx.fillText(summaryLine, pad, out.height - 22 * s)

    const link = document.createElement('a')
    link.download = `TrailSnap-人生行迹-${new Date().toISOString().slice(0, 10)}.png`
    link.href = out.toDataURL('image/png')
    link.click()
    ElMessage.success('已生成人生足迹纪念海报')
  } catch {
    ElMessage.error('生成海报失败，请稍后重试')
  }
}

/* ==================== KEYBOARD SHORTCUTS & LIFECYCLE ==================== */
function onKeyDown(e: KeyboardEvent) {
  if (e.key === 'Escape' && pureImmersion.value) {
    pureImmersion.value = false
    return
  }
  const tag = (e.target as HTMLElement | null)?.tagName
  if (tag === 'INPUT' || tag === 'TEXTAREA') return
  if (e.code === 'Space') {
    e.preventDefault()
    togglePlay()
  }
}

let resizeObs: ResizeObserver | null = null

watch([() => props.startDate, () => props.endDate], ([s, e]) => {
  filterStartDate.value = s || ''
  filterEndDate.value = e || ''
  pendingStartYear.value = null
  resetAndAutoStart()
})

onMounted(() => {
  resizeCanvas()
  if (stageEl.value) {
    resizeObs = new ResizeObserver(() => resizeCanvas())
    resizeObs.observe(stageEl.value)
  }
  window.addEventListener('keydown', onKeyDown)
  resetAndAutoStart()
  void loadRealUserFootprint()
  rafId = requestAnimationFrame(tick)
})

onBeforeUnmount(() => {
  cancelAnimationFrame(rafId)
  resizeObs?.disconnect()
  window.removeEventListener('keydown', onKeyDown)
})
</script>

<style scoped>
.life-odyssey {
  --odyssey-bg: #f5f6f8;
  --odyssey-glass: rgba(255, 255, 255, 0.88);
  --odyssey-border: rgba(100, 116, 139, 0.2);
  --odyssey-text: #111827;
  --odyssey-muted: #64748b;
  --odyssey-drawer: rgba(255, 255, 255, 0.96);
  color: var(--odyssey-text);
  background: var(--odyssey-bg);
}

:global(html[data-theme-skin="warm"]:not(.dark)) .life-odyssey {
  --odyssey-bg: #f2efe9;
  --odyssey-glass: rgba(252, 250, 245, 0.86);
  --odyssey-border: rgba(120, 113, 108, 0.2);
  --odyssey-text: #1c1917;
  --odyssey-muted: #6b665e;
  --odyssey-drawer: rgba(250, 248, 243, 0.96);
}

.life-odyssey.odyssey-dark {
  --odyssey-bg: #070b12;
  --odyssey-glass: rgba(13, 19, 31, 0.82);
  --odyssey-border: rgba(148, 163, 184, 0.18);
  --odyssey-text: #f1f5f9;
  --odyssey-muted: #94a3b8;
  --odyssey-drawer: rgba(10, 15, 25, 0.96);
}

.odyssey-standalone {
  height: 100dvh;
  width: 100vw;
}

.odyssey-glass {
  background: var(--odyssey-glass);
  border: 1px solid var(--odyssey-border);
  box-shadow:
    0 14px 36px rgba(0, 0, 0, 0.16),
    inset 0 1px 0 rgba(255, 255, 255, 0.14);
  -webkit-backdrop-filter: blur(18px) saturate(140%);
  backdrop-filter: blur(18px) saturate(140%);
}

.stage-vignette {
  background: radial-gradient(circle at 50% 45%, transparent 52%, rgba(0, 0, 0, 0.24) 100%);
}

.live-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background: var(--theme-primary);
  box-shadow: 0 0 0 3px rgba(var(--theme-rgb), 0.2);
}

.live-dot.is-playing {
  background: #fbbf24;
  animation: beacon-pulse 1.5s ease-in-out infinite;
}

@keyframes beacon-pulse {
  0%, 100% { box-shadow: 0 0 0 0 rgba(251, 191, 36, 0.55); }
  50% { box-shadow: 0 0 0 6px rgba(251, 191, 36, 0); }
}

@media (min-width: 768px) {
  .odyssey-hud-plaque {
    width: 378px;
  }
}

.scope-toggle-pill {
  background: rgba(148, 163, 184, 0.14);
  color: var(--odyssey-text);
  border: 1px solid rgba(148, 163, 184, 0.22);
}
.scope-toggle-pill:hover {
  background: rgba(148, 163, 184, 0.22);
}
.scope-toggle-pill.is-domestic-only {
  background: rgba(245, 158, 11, 0.18);
  color: #d97706;
  border-color: rgba(245, 158, 11, 0.38);
}
.odyssey-dark .scope-toggle-pill.is-domestic-only {
  color: #fde68a;
}

.time-range-trigger {
  background: rgba(148, 163, 184, 0.14);
  color: var(--odyssey-text);
  border: 1px solid rgba(148, 163, 184, 0.22);
}
.time-range-trigger:hover {
  background: rgba(148, 163, 184, 0.22);
}
.time-range-trigger.is-filtered {
  background: rgba(var(--theme-rgb), 0.16);
  color: var(--theme-primary);
  border-color: rgba(var(--theme-rgb), 0.36);
}

.range-chip {
  border-radius: 999px;
  padding: 3px 10px;
  font-size: 11px;
  font-weight: 600;
  background: rgba(148, 163, 184, 0.13);
  color: var(--odyssey-text);
  transition: all 150ms ease;
}
.range-chip:hover {
  background: rgba(148, 163, 184, 0.22);
}
.range-chip.is-active {
  background: var(--theme-primary);
  color: #ffffff;
}

.year-chip {
  border-radius: 8px;
  padding: 3px 8px;
  font-size: 11px;
  font-weight: 600;
  background: rgba(148, 163, 184, 0.11);
  color: var(--odyssey-text);
  transition: all 140ms ease;
}
.year-chip:hover {
  background: rgba(148, 163, 184, 0.22);
}
.year-chip.is-in-span {
  background: rgba(var(--theme-rgb), 0.16);
  color: var(--theme-primary);
}
.year-chip.is-endpoint {
  background: var(--theme-primary);
  color: #ffffff;
}

.persona-trigger.is-demo {
  background: linear-gradient(135deg, rgba(245, 158, 11, 0.18), rgba(var(--theme-rgb), 0.14));
  color: #d97706;
  border: 1px solid rgba(245, 158, 11, 0.35);
}
.odyssey-dark .persona-trigger.is-demo {
  color: #fde68a;
}

.persona-trigger.is-real {
  background: rgba(var(--theme-rgb), 0.14);
  color: var(--theme-primary);
  border: 1px solid rgba(var(--theme-rgb), 0.3);
}

.persona-option {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 8px;
  border-radius: 12px;
  padding: 8px 10px;
  transition: background-color 150ms ease;
}
.persona-option:hover:not(:disabled) {
  background: rgba(148, 163, 184, 0.14);
}
.persona-option.is-selected {
  background: rgba(var(--theme-rgb), 0.13);
}
.persona-option:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.era-chip {
  align-items: center;
  gap: 5px;
  border-radius: 999px;
  padding: 2px 8px;
  font-size: 10.5px;
  font-weight: 600;
  background: rgba(148, 163, 184, 0.13);
}

.era-dot {
  width: 6px;
  height: 6px;
  border-radius: 999px;
  background: var(--era-color, var(--theme-primary));
}

.lens-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 30px;
  padding: 0 11px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  color: var(--odyssey-muted);
  transition: all 160ms ease;
}
.lens-pill:hover {
  color: var(--odyssey-text);
}
.lens-pill.is-active {
  background: rgba(var(--theme-rgb), 0.16);
  color: var(--theme-primary);
  box-shadow: inset 0 0 0 1px rgba(var(--theme-rgb), 0.32);
}

.icon-pill {
  display: grid;
  width: 30px;
  height: 30px;
  place-items: center;
  border-radius: 999px;
  color: var(--odyssey-text);
  transition: background-color 150ms ease, color 150ms ease;
}
.icon-pill:hover {
  background: rgba(148, 163, 184, 0.16);
}
.icon-pill.is-active {
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.15);
}

.arrival-badge {
  display: inline-flex;
  align-items: center;
  border-radius: 999px;
  padding: 1px 7px;
  font-size: 10px;
  font-weight: 700;
  white-space: nowrap;
}
.arrival-badge.is-migration,
.arrival-badge.is-province {
  background: rgba(245, 158, 11, 0.2);
  color: #d97706;
}
.odyssey-dark .arrival-badge.is-migration,
.odyssey-dark .arrival-badge.is-province {
  color: #fde68a;
}
.arrival-badge.is-first {
  background: rgba(var(--theme-rgb), 0.18);
  color: var(--theme-primary);
}
.arrival-badge.is-revisit {
  background: rgba(16, 185, 129, 0.18);
  color: #059669;
}
.odyssey-dark .arrival-badge.is-revisit {
  color: #6ee7b7;
}

.play-orb {
  background: linear-gradient(135deg, var(--theme-primary), color-mix(in srgb, var(--theme-primary) 72%, #f59e0b));
  box-shadow: 0 6px 18px -4px rgba(var(--theme-rgb), 0.6);
}

.step-icon-btn {
  display: grid;
  width: 28px;
  height: 28px;
  place-items: center;
  border-radius: 999px;
  transition: background-color 150ms ease;
}
.step-icon-btn:hover:not(:disabled) {
  background: rgba(148, 163, 184, 0.16);
}
.step-icon-btn:disabled {
  opacity: 0.35;
}

.control-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 28px;
  padding: 0 10px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  background: rgba(148, 163, 184, 0.13);
  transition: all 150ms ease;
}
.control-chip:hover {
  background: rgba(148, 163, 184, 0.22);
}
.control-chip.is-active {
  background: rgba(var(--theme-rgb), 0.18);
  color: var(--theme-primary);
  box-shadow: inset 0 0 0 1px rgba(var(--theme-rgb), 0.32);
}

.lens-seg-desktop {
  display: none;
}
.slim-scrubber-desktop {
  display: none;
}
@media (min-width: 1180px) {
  .lens-seg-desktop {
    display: flex;
  }
  .lens-cycle-mobile {
    display: none !important;
  }
}
@media (min-width: 900px) {
  .slim-scrubber-desktop {
    display: flex;
  }
}
@media (min-width: 768px) {
  .chronicle-mobile-only {
    display: none !important;
  }
}

.pulse-bar {
  background: rgba(148, 163, 184, 0.25);
}
.pulse-bar.is-reached {
  background: var(--theme-primary);
  opacity: 0.78;
}
.pulse-bar.is-reached.is-discovery {
  background: #f59e0b;
  opacity: 0.92;
}
.pulse-bar.is-reached.is-home {
  background: rgba(148, 163, 184, 0.6);
}
.pulse-bar.is-current {
  opacity: 1;
  background: #fde047 !important;
  box-shadow: 0 0 10px rgba(253, 224, 71, 0.85);
}

.era-ribbon {
  min-width: 96px;
  background: rgba(148, 163, 184, 0.1);
  border: 1px solid transparent;
}
.era-ribbon:hover {
  background: rgba(148, 163, 184, 0.18);
}
.era-ribbon.is-active {
  background: rgba(var(--theme-rgb), 0.13);
  border-color: var(--era-color, var(--theme-primary));
}

.chronicle-drawer {
  color: var(--odyssey-text);
  background: var(--odyssey-drawer);
  border-color: var(--odyssey-border);
}

.chronicle-drawer h2,
.chronicle-drawer strong,
.odyssey-hud-plaque strong,
.arrival-postcard h3 {
  color: var(--odyssey-text);
}

.superlative-card {
  color: var(--odyssey-text);
  border-radius: 14px;
  padding: 8px 10px;
  background: rgba(148, 163, 184, 0.11);
  border: 1px solid rgba(148, 163, 184, 0.18);
  transition: border-color 160ms ease, background-color 160ms ease;
}
.superlative-card strong {
  color: var(--odyssey-text);
}
.superlative-card small {
  color: var(--odyssey-muted);
}
.superlative-card:hover {
  border-color: rgba(var(--theme-rgb), 0.4);
  background: rgba(var(--theme-rgb), 0.08);
}

.sup-tag {
  font-size: 10px;
  font-weight: 700;
  opacity: 0.75;
}

.filter-tab {
  border-radius: 999px;
  padding: 3px 9px;
  font-size: 11px;
  font-weight: 600;
  color: var(--odyssey-muted);
  transition: all 150ms ease;
}
.filter-tab.is-active {
  background: rgba(var(--theme-rgb), 0.15);
  color: var(--theme-primary);
}

.chronicle-row:hover {
  background: rgba(148, 163, 184, 0.1);
}
.chronicle-row.is-current {
  background: rgba(var(--theme-rgb), 0.13);
  box-shadow: inset 0 0 0 1px rgba(var(--theme-rgb), 0.28);
}
.chronicle-row.is-future {
  opacity: 0.44;
}

.odyssey-pop-enter-active,
.odyssey-pop-leave-active {
  transition: opacity 160ms ease, transform 160ms ease;
}
.odyssey-pop-enter-from,
.odyssey-pop-leave-to {
  opacity: 0;
  transform: translateY(-6px) scale(0.97);
}

.postcard-slide-enter-active,
.postcard-slide-leave-active {
  transition: opacity 220ms ease, transform 220ms ease;
}
.postcard-slide-enter-from,
.postcard-slide-leave-to {
  opacity: 0;
  transform: translateY(10px);
}

.odyssey-fade-enter-active,
.odyssey-fade-leave-active {
  transition: opacity 120ms ease;
}
.odyssey-fade-enter-from,
.odyssey-fade-leave-to {
  opacity: 0;
}
</style>
