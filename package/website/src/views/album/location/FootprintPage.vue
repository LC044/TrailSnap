<template>
  <div
    ref="pageRoot"
    class="footprint-page dark"
    :class="{
      'ui-hidden': uiHidden,
      'drawer-open': showPanel,
      'is-playing': playing,
    }"
    :style="themeStyle"
    data-testid="footprint-page"
  >
    <main class="footprint-stage">
      <!-- Full-bleed 3D WebGL Globe / Fallback Stage -->
      <FootprintGlobe
        v-if="!sceneError"
        ref="globe"
        :cities="mapCities"
        :routes="playbackKind === 'route' && activeRouteIndex >= 0 ? data?.routes || [] : mapRoutes"
        :year="year"
        :mode="mode"
        :layers="layers"
        :selected-city-id="selectedCityId"
        :active-route-index="activeRouteIndex"
        :playing="playing"
        :rotating="rotating"
        :playback-speed="speed"
        :camera-follow="cameraFollow"
        :drawer-open="showPanel"
        @select-city="selectCity"
        @hover-city="onGlobeHover"
        @user-interact="onUserInteract"
        @imagery-fallback="imageryFallback = $event"
        @ready="sceneReady = true"
        @error="sceneError = $event"
        @status="sceneStatus = $event"
        @view-change="store.loadViewport"
      />
      <FootprintFallback
        v-else
        :cities="mapCities"
        :routes="mapRoutes"
        :mode="mode"
        :layers="layers"
        :selected-city-id="selectedCityId"
        :active-route-index="activeRouteIndex"
        :playing="playing"
        :rotating="rotating"
        @select-city="selectCity"
      />

      <!-- Subtle Top & Bottom Cinema Edge Shade -->
      <div class="stage-atmosphere" aria-hidden="true" />

      <!-- ================= TOP FLOATING ORBITAL HUD ================= -->
      <header class="orbital-topbar" aria-label="足迹地图顶栏">
        <!-- Left Brand & Quick Nav Capsule -->
        <div class="orbital-capsule brand-capsule">
          <BackButton class="mobile-back md:hidden" label="返回位置" to="/album/location" />
          <RouterLink to="/" class="brand-mark" title="返回 TrailSnap 首页" aria-label="TrailSnap 首页">
            <img src="@/assets/logo.svg" alt="TrailSnap" />
          </RouterLink>
          <div class="brand-identity">
            <span class="brand-title">
              <i class="live-beacon" aria-hidden="true" />
              星轨足迹
            </span>
            <small class="brand-sub">ORBITAL ATLAS</small>
          </div>
          <nav class="orbital-quick-nav" aria-label="快捷页面切换">
            <span class="capsule-sep" aria-hidden="true" />
            <RouterLink to="/album/location" class="quick-nav-link">
              <MapPin />
              <span>位置图鉴</span>
            </RouterLink>
            <RouterLink to="/life-odyssey" class="quick-nav-link">
              <Sparkles />
              <span>人生行迹</span>
            </RouterLink>
            <RouterLink to="/album" class="quick-nav-link">
              <Images />
              <span>相册</span>
            </RouterLink>
            <RouterLink to="/settings#map" class="quick-nav-link" title="地图与影像设置" aria-label="地图设置">
              <Settings2 />
            </RouterLink>
          </nav>
          <!-- Mobile active year quick badge -->
          <button
            v-if="year !== null"
            class="mobile-year-pill md:hidden"
            title="点击重置为全部年份"
            @click="chooseYear(null)"
          >
            {{ year }} 年 <X />
          </button>
        </div>

        <!-- Right Unified Command Bar -->
        <div class="command-cluster">
          <!-- Spotlight Search -->
          <div ref="searchBox" class="search-spotlight" :class="{ expanded: searchFocused || !!search.trim() }">
            <button
              class="mobile-search-trigger md:hidden"
              :class="{ active: mobileSearchOpen }"
              aria-label="搜索足迹城市"
              @click="toggleMobileSearch"
            >
              <Search />
            </button>
            <div class="search-input-wrap" :class="{ 'mobile-open': mobileSearchOpen }">
              <Search class="search-icon" />
              <input
                ref="searchInput"
                v-model="search"
                aria-label="搜索足迹城市"
                placeholder="搜索城市、省域或国家…"
                @focus="openSearchDropdown"
                @keydown.down.prevent="moveSearchHighlight(1)"
                @keydown.up.prevent="moveSearchHighlight(-1)"
                @keydown.enter.prevent="confirmSearchHighlight"
                @keydown.escape="closeSearch"
              />
              <button v-if="search" class="search-clear" aria-label="清空搜索" @click="search = ''; searchInput?.focus()">
                <X />
              </button>
              <kbd v-else class="search-kbd">/</kbd>
            </div>

            <!-- Spotlight Rich Results / Top Suggestions -->
            <Transition name="popover-pop">
              <div
                v-if="(searchFocused || mobileSearchOpen) && (search.trim() || topSuggestedCities.length)"
                class="spotlight-dropdown"
                role="listbox"
              >
                <div class="dropdown-caption">
                  <span>{{ search.trim() ? `匹配到 ${searchResults.length} 处足迹` : '常驻高光坐标 · 快捷直达' }}</span>
                  <small v-if="year">{{ year }} 年</small>
                </div>
                <template v-if="displayedSearchCities.length">
                  <button
                    v-for="(city, idx) in displayedSearchCities"
                    :key="city.id"
                    class="spotlight-item"
                    :class="{ highlighted: idx === searchHighlightIndex }"
                    role="option"
                    :aria-selected="idx === searchHighlightIndex"
                    @mouseenter="searchHighlightIndex = idx"
                    @click="pickSearchCity(city.id)"
                  >
                    <div class="spotlight-thumb">
                      <img v-if="city.cover_id" :src="thumbnailUrl(city.cover_id)" loading="lazy" alt="" />
                      <MapPin v-else />
                    </div>
                    <div class="spotlight-meta">
                      <strong>{{ cleanName(city) }}</strong>
                      <small>{{ regionLabel(city) }}</small>
                    </div>
                    <div class="spotlight-count">
                      <strong>{{ format(city.photo_count) }}</strong>
                      <small>张影像</small>
                    </div>
                  </button>
                </template>
                <p v-else class="spotlight-empty">当前时间范围内没有找到匹配的足迹坐标</p>
              </div>
            </Transition>
          </div>

          <!-- Segmented 2D / 3D / Globe Perspective Switcher -->
          <div
            class="perspective-pill"
            role="group"
            aria-label="三维与平面视角切换"
            :style="{ '--mode-index': activeModeIndex }"
          >
            <span class="perspective-glider" aria-hidden="true" />
            <button
              v-for="item in modes"
              :key="item.value"
              :class="{ active: mode === item.value }"
              :aria-pressed="mode === item.value"
              :title="item.description"
              @click="setMode(item.value)"
            >
              {{ item.label }}
            </button>
          </div>

          <!-- Visual Layer Studio & Immersion Actions -->
          <div class="orbital-capsule action-capsule">
            <div ref="layerMenu" class="layer-anchor">
              <button
                class="capsule-icon-btn"
                :class="{ active: showLayers }"
                aria-label="地图图层工坊"
                :aria-expanded="showLayers"
                title="地图图层工坊"
                @click="showLayers = !showLayers"
              >
                <Layers />
              </button>
              <Transition name="popover-pop">
                <div v-if="showLayers" class="layer-studio-popover">
                  <div class="studio-header">
                    <div>
                      <span class="eyebrow">LAYER STUDIO</span>
                      <strong>星图视觉图层</strong>
                    </div>
                    <small>{{ activeLayerCount }} 项开启</small>
                  </div>
                  <div class="studio-list">
                    <button
                      v-for="item in layerOptions"
                      :key="item.key"
                      type="button"
                      class="studio-item"
                      :class="{ enabled: layers[item.key] }"
                      :aria-pressed="layers[item.key]"
                      @click="layers[item.key] = !layers[item.key]"
                    >
                      <component :is="item.icon" class="studio-item-icon" />
                      <div class="studio-item-text">
                        <strong>{{ item.label }}</strong>
                        <small>{{ item.desc }}</small>
                      </div>
                      <span class="studio-switch" aria-hidden="true"><i /></span>
                    </button>
                  </div>
                  <RouterLink
                    v-if="imageryFallback"
                    to="/settings#map"
                    class="studio-imagery-banner"
                    @click="showLayers = false"
                  >
                    <span>当前为内置自然地球 · 开启天地图高清卫星影像</span>
                    <ChevronRight />
                  </RouterLink>
                  <p class="studio-footnote">三维山川高程需联网加载；底图离线时自动保持本地自然地球。</p>
                </div>
              </Transition>
            </div>

            <button
              class="capsule-icon-btn desktop-only"
              :class="{ active: showPanel }"
              :aria-expanded="showPanel"
              aria-label="展开或收起行影护照面板"
              title="行影探索护照"
              @click="showPanel = !showPanel"
            >
              <Compass />
            </button>

            <button
              class="capsule-icon-btn"
              :aria-pressed="uiHidden"
              aria-label="纯享沉浸视野"
              title="纯享沉浸视野 (隐藏界面)"
              @click="enterPureImmersion"
            >
              <EyeOff />
            </button>

            <button
              class="capsule-icon-btn desktop-only"
              :aria-label="fullscreen ? '退出全屏' : '全屏沉浸探索'"
              :title="fullscreen ? '退出全屏' : '全屏沉浸探索'"
              @click="toggleFullscreen"
            >
              <Minimize v-if="fullscreen" />
              <Maximize v-else />
            </button>
          </div>
        </div>
      </header>

      <!-- ================= POETIC EDITORIAL HERO ================= -->
      <section
        class="editorial-hero"
        :class="{
          'hero-subdued': playing || activeRouteIndex >= 0 || !!selectedCity,
          'hero-mobile-hidden': heroAutoHiddenOnMobile,
        }"
      >
        <p class="hero-eyebrow">
          <span class="diamond">✦</span>
          {{ year ? `CHRONICLES OF ${year} · 年度行影坐标` : 'EVERY PLACE TELLS A STORY · 星轨行影志' }}
        </p>
        <h1 class="hero-headline">
          <template v-if="year">
            {{ year }} 年的山海<br /><em>皆已落入帧间</em>
          </template>
          <template v-else>
            去过的地方<br /><em>都是生活的答案</em>
          </template>
        </h1>
        <div class="hero-telemetry">
          <span><strong>{{ format(data?.summary.country_count) }}</strong> 国家/地区</span>
          <i>·</i>
          <span><strong>{{ format(data?.summary.province_count) }}</strong> 省域</span>
          <i>·</i>
          <span><strong>{{ format(data?.summary.city_count) }}</strong> 城市</span>
          <i>·</i>
          <span><strong>{{ format(data?.summary.gps_photo_count) }}</strong> 张影像</span>
          <span v-if="totalMileageKm > 0" class="mileage-badge">
            <Navigation /> 跨越 {{ formatDistanceKm(totalMileageKm) }}
          </span>
        </div>
      </section>

      <!-- ================= SPATIAL CURSOR HOVER CARD (DESKTOP) ================= -->
      <Transition name="hover-card-fade">
        <div
          v-if="hoveredCity && !uiHidden"
          class="spatial-hover-card"
          :style="hoverCardStyle"
          aria-hidden="true"
        >
          <div class="hover-thumb">
            <img v-if="hoveredCity.cover_id" :src="thumbnailUrl(hoveredCity.cover_id)" alt="" />
            <MapPin v-else />
          </div>
          <div class="hover-info">
            <div class="hover-title-row">
              <strong>{{ cleanName(hoveredCity) }}</strong>
              <span>{{ format(hoveredCity.photo_count) }} 张</span>
            </div>
            <p>{{ regionLabel(hoveredCity) }}</p>
            <small>{{ formatCoordLabel(hoveredCity.lat, hoveredCity.lng, 1) }} · {{ hoveredCity.visit_count }} 次驻足</small>
          </div>
        </div>
      </Transition>

      <!-- ================= LOADING & EMPTY STATES ================= -->
      <Transition name="popover-pop">
        <div v-if="loading || (!sceneReady && !sceneError)" class="status-pill" role="status">
          <LoaderCircle class="spin" />
          <span>{{ loading ? '正在编织你的旅行星轨…' : '正在展开三维地球…' }}</span>
        </div>
      </Transition>

      <div
        v-if="error || (!sceneError && !loading && data && !data.cities.length)"
        class="empty-atlas-card"
        role="status"
      >
        <div class="empty-orb"><Globe2 /></div>
        <h2>{{ error ? '暂时无法读取星轨足迹' : '世界辽阔，等待你的第一枚坐标' }}</h2>
        <p>{{ error || '上传带有 GPS 地理信息的照片后，点亮的城市、拍立得相卡与城际旅行航线将在此浮现。' }}</p>
        <button v-if="error" class="cta-pill" @click="store.load()">重新连接星图</button>
        <RouterLink v-else to="/photos" class="cta-pill">前往照片库探索</RouterLink>
      </div>

      <!-- ================= FLOATING CAMERA ORBIT CONTROLS ================= -->
      <div
        class="camera-orbit-dock"
        :class="{ 'mobile-sheet-raised': mobileSheet !== 'peek' }"
        aria-label="地球视角控制"
      >
        <button aria-label="放大视角" title="放大视角" @click="globe?.zoomIn()"><Plus /></button>
        <button aria-label="缩小视角" title="缩小视角" @click="globe?.zoomOut()"><Minus /></button>
        <span class="dock-sep" aria-hidden="true" />
        <button aria-label="复位初始星轨视角" title="复位初始视角" @click="handleResetView"><LocateFixed /></button>
        <button
          :aria-pressed="rotating"
          :class="{ active: rotating }"
          aria-label="地球自动星轨旋转"
          title="地球自动旋转"
          @click="toggleRotation"
        >
          <Orbit :class="{ 'slow-spin': rotating }" />
        </button>
      </div>

      <!-- Restore UI Floating Pill in Pure Immersion Mode -->
      <Transition name="popover-pop">
        <button v-if="uiHidden" class="restore-immersion-pill" @click="leaveImmersion">
          <Eye />
          <span>退出纯享视野</span>
          <kbd>Esc</kbd>
        </button>
      </Transition>

      <!-- ================= DESKTOP CHRONICLE SCRUBBER & CINEMA PROJECTOR ================= -->
      <section
        v-if="data?.years.length"
        class="chronicle-dock desktop-only"
        aria-label="时光轴与旅途放映机"
      >
        <!-- Floating Cinematic Leg Postcard during Route Playback / Scrubbing -->
        <Transition name="postcard-rise">
          <div
            v-if="playbackKind === 'route' && activeRoute"
            class="cinema-leg-postcard"
          >
            <div class="postcard-Endpoints">
              <button class="endpoint-chip" @click="flyEndpointCity(activeRoute.from_name, activeRoute.from)">
                <div class="endpoint-avatar">
                  <img v-if="cityByName(activeRoute.from_name)?.cover_id" :src="thumbnailUrl(cityByName(activeRoute.from_name)!.cover_id!)" alt="" />
                  <MapPin v-else />
                </div>
                <div class="endpoint-text">
                  <small>出发地</small>
                  <strong>{{ displayCityName(activeRoute.from_name, activeRoute.from[1], activeRoute.from[0]) }}</strong>
                </div>
              </button>

              <div class="flight-bridge">
                <span class="flight-date">{{ dateLabel(activeRoute.start_at) }}</span>
                <div class="flight-arc-line" aria-hidden="true">
                  <i class="dot" />
                  <span class="beam" />
                  <Navigation class="plane-icon" />
                  <span class="beam" />
                  <i class="dot" />
                </div>
                <span class="flight-distance">{{ formatDistanceKm(activeRouteDistanceKm) }} · {{ format(activeRoute.photo_count) }} 张影像</span>
              </div>

              <button class="endpoint-chip align-right" @click="flyEndpointCity(activeRoute.to_name, activeRoute.to)">
                <div class="endpoint-text">
                  <small>抵达地</small>
                  <strong>{{ displayCityName(activeRoute.to_name, activeRoute.to[1], activeRoute.to[0]) }}</strong>
                </div>
                <div class="endpoint-avatar">
                  <img v-if="cityByName(activeRoute.to_name)?.cover_id" :src="thumbnailUrl(cityByName(activeRoute.to_name)!.cover_id!)" alt="" />
                  <MapPin v-else />
                </div>
              </button>
            </div>

            <div class="postcard-scrubber-row">
              <button class="step-btn" :disabled="activeRouteIndex <= 0" aria-label="上一段旅程" @click="stepRoute(-1)">
                <SkipBack />
              </button>
              <input
                type="range"
                class="cinema-range"
                min="0"
                :max="Math.max(0, (data?.routes.length || 1) - 1)"
                :value="Math.max(0, activeRouteIndex)"
                aria-label="旅程回放进度"
                @input="seekRoute"
              />
              <button
                class="step-btn"
                :disabled="activeRouteIndex >= (data?.routes.length || 1) - 1"
                aria-label="下一段旅程"
                @click="stepRoute(1)"
              >
                <SkipForward />
              </button>
              <span class="leg-counter">{{ activeRouteIndex + 1 }} / {{ data.routes.length }}</span>
              <button
                class="follow-pill"
                :class="{ active: cameraFollow }"
                title="切换镜头是否自动跟随航线推进"
                @click="cameraFollow = !cameraFollow"
              >
                {{ cameraFollow ? '镜头跟随' : '自由视角' }}
              </button>
              <button class="step-btn" aria-label="退出航线聚焦" title="重置航线聚焦" @click="clearRouteFocus">
                <X />
              </button>
            </div>
          </div>
        </Transition>

        <!-- Main Time Spark-Histogram Capsule -->
        <div class="chronicle-capsule">
          <div class="cinema-transport">
            <button
              class="cinema-play-btn"
              :class="{ playing }"
              :disabled="loading || (playbackKind === 'route' && !data.routes.length)"
              :aria-label="playing ? '暂停时光放映' : '开启时光放映'"
              @click="togglePlayback"
            >
              <Pause v-if="playing" />
              <Play v-else class="play-nudge" />
            </button>

            <div class="transport-meta">
              <div class="transport-mode-row">
                <button
                  class="kind-chip"
                  :class="{ active: playbackKind === 'route' }"
                  @click="playbackKind = 'route'"
                >
                  旅途放映
                </button>
                <button
                  class="kind-chip"
                  :class="{ active: playbackKind === 'year' }"
                  @click="playbackKind = 'year'"
                >
                  编年巡游
                </button>
                <button class="speed-chip" aria-label="切换放映倍速" @click="cycleSpeed">{{ speed }}×</button>
              </div>
              <small class="transport-sub">
                {{
                  playing
                    ? playbackKind === 'route'
                      ? '正在沿时间星轨重温旅途…'
                      : '正在按年份点亮地球记忆…'
                    : data.routes.length
                      ? `共 ${data.routes.length} 段城际航线 · 空格键快捷放映`
                      : '点击年份柱体筛选对应时光'
                }}
              </small>
            </div>
          </div>

          <span class="chronicle-divider" aria-hidden="true" />

          <!-- Year Spark-Histogram Rail -->
          <div ref="yearRail" class="spark-year-rail" role="tablist" aria-label="足迹年份光柱">
            <button
              class="spark-year-item all-item"
              :class="{ active: year === null }"
              role="tab"
              :aria-selected="year === null"
              @click="chooseYear(null)"
            >
              <span class="spark-bar-wrap" aria-hidden="true">
                <i class="spark-bar full" />
              </span>
              <span class="spark-dot" />
              <span class="spark-label">全部</span>
            </button>

            <button
              v-for="item in yearSparkItems"
              :key="item.year"
              class="spark-year-item"
              :class="{ active: year === item.year }"
              role="tab"
              :aria-selected="year === item.year"
              :title="`${item.year} 年 · ${item.cityCount} 座城市 · ${format(item.photoCount)} 张照片`"
              @click="chooseYear(year === item.year ? null : item.year)"
            >
              <span class="spark-bar-wrap" aria-hidden="true">
                <i class="spark-bar" :style="{ height: `${item.heightPct}%` }" />
              </span>
              <span class="spark-dot" />
              <span class="spark-label">{{ item.year }}</span>
            </button>
          </div>
        </div>
      </section>

      <!-- ================= RIGHT FLOATING ATLAS DRAWER (DESKTOP) / DRAGGABLE SHEET (MOBILE) ================= -->
      <aside
        class="atlas-drawer"
        :class="[
          `sheet-${mobileSheet}`,
          {
            'desktop-closed': !showPanel,
            'is-dragging': sheetDragging,
            'city-mode': !!selectedCity,
          },
        ]"
        :style="mobileSheetDragStyle"
        aria-label="行影探索护照与城市记忆志"
      >
        <!-- Mobile Touch Drag Handle & Peek Summary Bar -->
        <div
          class="mobile-sheet-chrome md:hidden"
          @touchstart.passive="onSheetTouchStart"
          @touchmove.passive="onSheetTouchMove"
          @touchend="onSheetTouchEnd"
          @click="onSheetHeaderTap"
        >
          <span class="sheet-grabber" aria-hidden="true" />

          <!-- Mobile Peek Content (Visible when sheet is collapsed in 'peek' mode) -->
          <div v-if="mobileSheet === 'peek'" class="mobile-peek-content" @click.stop>
            <!-- Peek State 1: Active Route Cinema Bar -->
            <div v-if="playbackKind === 'route' && activeRoute" class="peek-route-bar">
              <div class="peek-route-top">
                <button class="peek-play" @click="togglePlayback">
                  <Pause v-if="playing" />
                  <Play v-else />
                </button>
                <div class="peek-route-names" @click="mobileSheet = 'half'">
                  <strong>
                    {{ shortCityName(activeRoute.from_name, activeRoute.from[1], activeRoute.from[0]) }}
                    <span>→</span>
                    {{ shortCityName(activeRoute.to_name, activeRoute.to[1], activeRoute.to[0]) }}
                  </strong>
                  <small>{{ dateLabel(activeRoute.start_at) }} · {{ formatDistanceKm(activeRouteDistanceKm) }} · {{ activeRouteIndex + 1 }}/{{ data?.routes.length }}</small>
                </div>
                <button class="peek-icon-btn" :disabled="activeRouteIndex <= 0" @click="stepRoute(-1)"><SkipBack /></button>
                <button class="peek-icon-btn" :disabled="activeRouteIndex >= (data?.routes.length || 1) - 1" @click="stepRoute(1)"><SkipForward /></button>
                <button class="peek-icon-btn" @click="clearRouteFocus"><X /></button>
              </div>
              <input
                type="range"
                class="cinema-range mobile-range"
                min="0"
                :max="Math.max(0, (data?.routes.length || 1) - 1)"
                :value="Math.max(0, activeRouteIndex)"
                aria-label="移动端旅程进度"
                @input="seekRoute"
              />
            </div>

            <!-- Peek State 2: Selected City Quick Strip -->
            <div v-else-if="selectedCity" class="peek-city-bar">
              <div class="peek-city-avatar" @click="mobileSheet = 'half'">
                <img v-if="selectedCity.cover_id" :src="thumbnailUrl(selectedCity.cover_id)" alt="" />
                <MapPin v-else />
              </div>
              <div class="peek-city-meta" @click="mobileSheet = 'half'">
                <strong>{{ cleanName(selectedCity) }}</strong>
                <small>{{ format(selectedCity.photo_count) }} 张影像 · {{ selectedCity.visit_count }} 次驻足 · 上滑阅览</small>
              </div>
              <button class="peek-expand-pill" @click="mobileSheet = 'half'">展开相册</button>
              <button class="peek-icon-btn" aria-label="关闭城市选择" @click="selectedCityId = null"><X /></button>
            </div>

            <!-- Peek State 3: Default Overview + Quick Year Rail + Play -->
            <div v-else class="peek-overview-bar">
              <div class="peek-year-strip">
                <button
                  class="peek-play"
                  :disabled="loading || !data?.routes.length"
                  aria-label="播放旅程"
                  @click="togglePlayback"
                >
                  <Pause v-if="playing" />
                  <Play v-else />
                </button>
                <div class="peek-years-scroll">
                  <button :class="{ active: year === null }" @click="chooseYear(null)">全部</button>
                  <button
                    v-for="item in yearSparkItems"
                    :key="item.year"
                    :class="{ active: year === item.year }"
                    @click="chooseYear(year === item.year ? null : item.year)"
                  >
                    {{ item.year }}
                  </button>
                </div>
              </div>
              <button class="peek-passport-trigger" @click="mobileSheet = 'half'">
                <span>
                  <strong>{{ format(data?.summary.city_count) }}</strong> 城 ·
                  <strong>{{ format(data?.summary.gps_photo_count) }}</strong> 张影像
                  <template v-if="totalMileageKm > 0"> · {{ formatDistanceKm(totalMileageKm) }}</template>
                </span>
                <small>探索护照 <ChevronUp /></small>
              </button>
            </div>
          </div>
        </div>

        <!-- Scrollable Drawer Inner Content -->
        <div class="drawer-scroll-body">
          <Transition name="drawer-view" mode="out-in">
            <!-- ========== MODE B: CITY MEMORY CHAPTER ========== -->
            <div v-if="selectedCity" :key="`city-${selectedCity.id}`" class="city-chapter-view">
              <div class="city-hero-card">
                <div
                  v-if="selectedCity.cover_id"
                  class="city-hero-backdrop"
                  :style="{ backgroundImage: `url(${thumbnailUrl(selectedCity.cover_id, 'medium')})` }"
                />
                <div class="city-hero-veil" />

                <div class="city-hero-topbar">
                  <button class="glass-chip-btn" @click="selectedCityId = null">
                    <ArrowLeft />
                    <span>行影护照</span>
                  </button>
                  <div class="city-hero-actions">
                    <button
                      class="glass-chip-btn"
                      title="环绕俯瞰这座城市"
                      @click="globe?.orbitCity(selectedCity)"
                    >
                      <Orbit />
                      <span>环绕</span>
                    </button>
                    <RouterLink
                      :to="`/album/location/${encodeURIComponent(selectedCity.name)}`"
                      class="glass-chip-btn"
                      title="在位置相册中查看"
                    >
                      <ExternalLink />
                    </RouterLink>
                  </div>
                </div>

                <div class="city-hero-bottom">
                  <div v-if="selectedCity.cover_id" class="city-polaroid-thumb" @click="photos.length && openPhoto(0)">
                    <img :src="thumbnailUrl(selectedCity.cover_id, 'medium')" :alt="cleanName(selectedCity)" />
                  </div>
                  <div class="city-title-block">
                    <span class="coord-tag">{{ formatCoordLabel(selectedCity.lat, selectedCity.lng) }}</span>
                    <h2>{{ cleanName(selectedCity) }}</h2>
                    <p>{{ regionLabel(selectedCity) }}</p>
                  </div>
                </div>
              </div>

              <!-- 3-Pillar City Telemetry -->
              <div class="city-metrics-strip">
                <div class="metric-box">
                  <strong>{{ format(selectedCity.photo_count) }}</strong>
                  <span>珍藏影像</span>
                </div>
                <div class="metric-box">
                  <strong>{{ format(selectedCity.visit_count) }}</strong>
                  <span>驻足次数</span>
                </div>
                <div class="metric-box span-box">
                  <strong>{{ visitSpanShort(selectedCity) }}</strong>
                  <span>{{ dateLabel(selectedCity.first_at) }} — {{ dateLabel(selectedCity.last_at) }}</span>
                </div>
              </div>

              <!-- Connected Travel Routes Passing Through This City -->
              <div v-if="connectedCityRoutes.length" class="drawer-section">
                <div class="section-title-row">
                  <h3><Navigation /> 途经此城的旅途</h3>
                  <small>{{ connectedCityRoutes.length }} 段航线</small>
                </div>
                <div class="connected-routes-list">
                  <button
                    v-for="leg in connectedCityRoutes"
                    :key="leg.route.id + '-' + leg.index"
                    class="route-pill-btn"
                    :class="{ active: activeRouteIndex === leg.index }"
                    @click="focusSpecificRoute(leg.index)"
                  >
                    <span class="route-pill-names">
                      {{ shortCityName(leg.route.from_name, leg.route.from[1], leg.route.from[0]) }}
                      <i>→</i>
                      {{ shortCityName(leg.route.to_name, leg.route.to[1], leg.route.to[0]) }}
                    </span>
                    <small>{{ formatDistanceKm(leg.distanceKm) }}</small>
                  </button>
                </div>
              </div>

              <!-- Magazine Bento Photo Gallery -->
              <div class="drawer-section">
                <div class="section-title-row">
                  <h3><Sparkles /> 城市光影志</h3>
                  <div class="gallery-header-right">
                    <small>{{ photos.length }} / {{ format(selectedCity.photo_count) }}</small>
                    <button v-if="photos.length" class="slideshow-link" @click="openPhoto(0)">
                      全屏阅览
                    </button>
                  </div>
                </div>

                <p v-if="photoError" class="error-inline" role="alert">
                  {{ photoError }}
                  <button @click="loadPhotos(true)">重试</button>
                </p>

                <!-- Skeleton Loading State -->
                <div v-if="photosLoading && !photos.length" class="bento-photo-grid">
                  <div
                    v-for="n in 7"
                    :key="n"
                    class="bento-skeleton"
                    :class="{ 'bento-featured': n === 1 }"
                  />
                </div>

                <!-- Magazine Mosaic Bento Grid -->
                <div v-else class="bento-photo-grid">
                  <button
                    v-for="(photo, index) in photos"
                    :key="photo.id"
                    class="bento-photo-tile"
                    :class="{ 'bento-featured': index === 0 || (index > 0 && index % 9 === 0) }"
                    :aria-label="`查看${cleanName(selectedCity)}的第${index + 1}张照片`"
                    @click="openPhoto(index)"
                  >
                    <img
                      :src="thumbnailUrl(photo.id, index === 0 ? 'medium' : undefined)"
                      loading="lazy"
                      :alt="photo.filename || `${cleanName(selectedCity)}的照片`"
                    />
                    <span class="tile-hover-veil">
                      <small>{{ photoTakenLabel(photo) }}</small>
                    </span>
                  </button>
                </div>

                <button
                  v-if="hasMorePhotos"
                  class="load-more-pill"
                  :disabled="photosLoading"
                  @click="loadPhotos(false)"
                >
                  <LoaderCircle v-if="photosLoading" class="spin" />
                  <span>{{ photosLoading ? '正在冲印更多记忆…' : '展开更多城市影像' }}</span>
                </button>
              </div>
            </div>

            <!-- ========== MODE A: WORLD PASSPORT OVERVIEW ========== -->
            <div v-else key="passport-overview" class="passport-overview">
              <div class="passport-header">
                <div>
                  <span class="eyebrow">WORLD PASSPORT · 行影探索护照</span>
                  <h2>{{ year ? `${year} 年度足迹档案` : '山海探索总览' }}</h2>
                </div>
                <div class="passport-header-actions">
                  <button v-if="year !== null" class="reset-year-chip" @click="chooseYear(null)">
                    全部年份 <X />
                  </button>
                  <button
                    class="icon-close-btn md:hidden"
                    aria-label="收起抽屉"
                    @click="mobileSheet = 'peek'"
                  >
                    <ChevronDown />
                  </button>
                </div>
              </div>

              <!-- Orbital Exploration Ring & Mileage Hero -->
              <div class="orbital-passport-card">
                <div class="orbital-gauge" aria-hidden="true">
                  <svg viewBox="0 0 100 100">
                    <circle class="gauge-track" cx="50" cy="50" r="42" />
                    <circle
                      class="gauge-progress"
                      cx="50"
                      cy="50"
                      r="42"
                      :stroke-dasharray="`${explorationArcLength} 264`"
                    />
                    <circle class="gauge-inner-orbit" cx="50" cy="50" r="31" />
                  </svg>
                  <div class="gauge-center">
                    <strong>{{ format(data?.summary.country_count) }}</strong>
                    <small>国家/地区</small>
                  </div>
                </div>

                <div class="passport-card-stats">
                  <div class="mileage-headline">
                    <small>累计跨越旅途</small>
                    <strong>{{ totalMileageKm > 0 ? formatDistanceKm(totalMileageKm) : `${format(data?.summary.city_count)} 座城市` }}</strong>
                  </div>
                  <p class="gps-coverage-line">
                    地球周长约 40,075 km ·
                    <template v-if="totalMileageKm > 0">
                      相当于绕行赤道 <em>{{ (totalMileageKm / 40075).toFixed(2) }}</em> 圈
                    </template>
                    <template v-else>
                      已记录 <em>{{ gpsCoveragePercent }}%</em> 定位照片
                    </template>
                  </p>
                </div>
              </div>

              <!-- 4-Column Precision Summary -->
              <div class="passport-kpi-grid">
                <div>
                  <strong>{{ format(data?.summary.province_count) }}</strong>
                  <span>省域 / 州</span>
                </div>
                <div>
                  <strong>{{ format(data?.summary.city_count) }}</strong>
                  <span>点亮城市</span>
                </div>
                <div>
                  <strong>{{ format(data?.summary.visit_count || data?.summary.city_count) }}</strong>
                  <span>累计到访</span>
                </div>
                <div>
                  <strong>{{ format(data?.summary.gps_photo_count) }}</strong>
                  <span>定位照片</span>
                </div>
              </div>

              <!-- Auto-Curated Personal Highlights -->
              <div v-if="anchorCity || longestLeg" class="highlight-cards-grid">
                <button v-if="anchorCity" class="highlight-card" @click="selectCity(anchorCity.id)">
                  <div class="hl-thumb">
                    <img v-if="anchorCity.cover_id" :src="thumbnailUrl(anchorCity.cover_id)" alt="" />
                    <MapPin v-else />
                  </div>
                  <div class="hl-body">
                    <span class="hl-tag">最常驻足 · ANCHOR</span>
                    <strong>{{ cleanName(anchorCity) }}</strong>
                    <small>{{ format(anchorCity.photo_count) }} 张 · {{ anchorCity.visit_count }} 次驻足</small>
                  </div>
                </button>

                <button
                  v-if="longestLeg"
                  class="highlight-card"
                  @click="focusSpecificRoute(longestLeg.index)"
                >
                  <div class="hl-icon-orb"><Navigation /></div>
                  <div class="hl-body">
                    <span class="hl-tag">最远单程 · HORIZON</span>
                    <strong>
                      {{ shortCityName(longestLeg.route.from_name, longestLeg.route.from[1], longestLeg.route.from[0]) }}
                      →
                      {{ shortCityName(longestLeg.route.to_name, longestLeg.route.to[1], longestLeg.route.to[0]) }}
                    </strong>
                    <small>单次跨越 {{ formatDistanceKm(longestLeg.distanceKm) }}</small>
                  </div>
                </button>
              </div>

              <!-- Tabbed Destination Directory -->
              <div class="drawer-section">
                <div class="section-title-row">
                  <div class="directory-tabs" role="tablist" aria-label="城市排序方式">
                    <button
                      :class="{ active: rankingSort === 'photos' }"
                      role="tab"
                      :aria-selected="rankingSort === 'photos'"
                      @click="rankingSort = 'photos'"
                    >
                      热门打卡
                    </button>
                    <button
                      :class="{ active: rankingSort === 'recent' }"
                      role="tab"
                      :aria-selected="rankingSort === 'recent'"
                      @click="rankingSort = 'recent'"
                    >
                      最近足迹
                    </button>
                    <button
                      :class="{ active: rankingSort === 'visits' }"
                      role="tab"
                      :aria-selected="rankingSort === 'visits'"
                      @click="rankingSort = 'visits'"
                    >
                      驻足频次
                    </button>
                  </div>
                  <small>{{ sortedCities.length }} 地</small>
                </div>

                <div class="destination-list">
                  <button
                    v-for="(city, index) in sortedCities.slice(0, showAllCities ? 120 : 6)"
                    :key="city.id"
                    class="destination-row"
                    @click="selectCity(city.id)"
                  >
                    <span class="dest-rank" :class="{ medal: index < 3 }">
                      {{ String(index + 1).padStart(2, '0') }}
                    </span>
                    <div class="dest-avatar">
                      <img v-if="city.cover_id" :src="thumbnailUrl(city.cover_id)" loading="lazy" alt="" />
                      <MapPin v-else />
                    </div>
                    <div class="dest-info">
                      <div class="dest-title-line">
                        <strong class="dest-name">{{ cleanName(city) }}</strong>
                        <span class="dest-metric">
                          {{
                            rankingSort === 'visits'
                              ? `${format(city.visit_count)} 次`
                              : `${format(city.photo_count)} 张`
                          }}
                        </span>
                      </div>
                      <div class="dest-sub-line">
                        <small>{{ rankingSort === 'recent' ? dateLabel(city.last_at) : regionLabel(city) }}</small>
                      </div>
                      <div class="dest-bar-track" aria-hidden="true">
                        <i
                          class="dest-bar-fill"
                          :style="{ width: `${cityBarPercent(city)}%` }"
                        />
                      </div>
                    </div>
                    <ChevronRight class="dest-arrow" />
                  </button>
                </div>

                <button
                  v-if="sortedCities.length > 6"
                  class="expand-list-btn"
                  @click="showAllCities = !showAllCities"
                >
                  <span>{{ showAllCities ? '收起城市名录' : `展开全部 ${sortedCities.length} 座城市` }}</span>
                  <ChevronDown :class="{ rotated: showAllCities }" />
                </button>
              </div>

              <!-- Annual Rhythm Chart -->
              <div v-if="data?.timeline.length" class="drawer-section">
                <div class="section-title-row">
                  <h3><ChartNoAxesColumnIncreasing /> 编年光影韵律</h3>
                  <small>点击柱体筛选年份</small>
                </div>
                <div class="trend-card-box">
                  <FootprintTrend :items="data.timeline" :year="year" @select="chooseYear" />
                </div>
              </div>

              <p class="passport-footnote">
                基于你的影像库自动测绘 · 共 {{ format(data?.summary.photo_count) }} 张照片，其中 {{ format(data?.summary.gps_photo_count) }} 张携有效经纬度。
              </p>
            </div>
          </Transition>
        </div>
      </aside>

      <!-- Subtle Telemetry Status Line -->
      <footer class="orbital-telemetry-footer desktop-only">
        <span v-if="offline" role="status" class="offline-tag">
          离线星图快照 · {{ cachedAt ? new Date(cachedAt).toLocaleString() : '' }}
        </span>
        <span v-else>{{ sceneStatus || '左键拖拽旋转 · 滚轮无级缩放 · 右键倾斜俯仰视角' }}</span>
      </footer>
    </main>

    <!-- Fullscreen Photo Lightbox -->
    <PhotoLightbox
      v-if="photoIndex >= 0"
      :visible="true"
      :image="photoImages[photoIndex] || null"
      :images="photoImages"
      :current-index="photoIndex"
      :has-prev="photoIndex > 0"
      :has-next="photoIndex < photoImages.length - 1 || hasMorePhotos"
      @close="photoIndex = -1"
      @prev="photoIndex = Math.max(0, photoIndex - 1)"
      @next="nextPhoto"
      @select="photoIndex = $event"
    />
  </div>
</template>

<script setup lang="ts">
import BackButton from '@/components/ui/BackButton.vue'
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch, type Component } from 'vue'
import { storeToRefs } from 'pinia'
import { onClickOutside } from '@vueuse/core'
import {
  ArrowLeft,
  ChartNoAxesColumnIncreasing,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Compass,
  ExternalLink,
  Eye,
  EyeOff,
  Flame,
  Globe2,
  Image as ImageIcon,
  Images,
  Layers,
  LoaderCircle,
  LocateFixed,
  Map as MapIcon,
  MapPin,
  Maximize,
  Minimize,
  Minus,
  Mountain,
  Navigation,
  Orbit,
  Pause,
  Play,
  Plus,
  Route,
  Search,
  Settings2,
  SkipBack,
  SkipForward,
  Sparkles,
  X,
} from 'lucide-vue-next'
import { useFootprintStore } from '@/stores/footprintStore'
import { footprintApi } from '@/api/footprint'
import { thumbnailUrl } from '@/utils/mediaUrl'
import { mapPhotoToImage } from '@/stores/photoStore'
import { injectTheme } from '@/composables/useTheme'
import {
  displayCityName,
  formatCoordLabel,
  formatDistanceKm,
  haversineDistanceKm,
  isRawCoordinateName,
  shortCityName,
} from '@/utils/footprintScene'
import type { FootprintCity, FootprintLayers, FootprintMode, FootprintRoute } from '@/types/footprint'
import type { Photo } from '@/types/album'
import type { GlobeHoverPayload } from '@/components/footprint/FootprintGlobe.vue'
import FootprintTrend from '@/components/footprint/FootprintTrend.vue'
import FootprintFallback from '@/components/footprint/FootprintFallback.vue'

const FootprintGlobe = defineAsyncComponent(() => import('@/components/footprint/FootprintGlobe.vue'))
const PhotoLightbox = defineAsyncComponent(() => import('@/components/PhotoLightbox.vue'))

const { themeStyle } = injectTheme()
const store = useFootprintStore()
const { data, mapCities, mapRoutes, year, mode, layers, selectedCityId, selectedCity, loading, offline, cachedAt, error } = storeToRefs(store)

const pageRoot = ref<HTMLElement>()
const globe = ref<{
  flyToCity: (city: FootprintCity) => void
  orbitCity: (city: FootprintCity) => void
  flyToRoute: (index: number) => void
  resetView: () => void
  zoomIn: () => void
  zoomOut: () => void
  resize: () => void
}>()

const sceneReady = ref(false)
const sceneError = ref('')
const sceneStatus = ref('')
const imageryFallback = ref(false)
const uiHidden = ref(false)
const fullscreen = ref(false)
const showPanel = ref(window.innerWidth >= 768)
const showLayers = ref(false)
const showAllCities = ref(false)
const rankingSort = ref<'photos' | 'recent' | 'visits'>('photos')
const cameraFollow = ref(true)
const userInteractedOnMobile = ref(false)

// Mobile responsive & multi-detent bottom sheet state
const mobileSheet = ref<'peek' | 'half' | 'full'>('peek')
const sheetDragging = ref(false)
const sheetDragOffset = ref(0)
let touchStartY = 0
let touchStartTime = 0

const layerMenu = ref<HTMLElement>()
const yearRail = ref<HTMLElement>()
const searchBox = ref<HTMLElement>()
const searchInput = ref<HTMLInputElement>()
const search = ref('')
const searchFocused = ref(false)
const mobileSearchOpen = ref(false)
const searchHighlightIndex = ref(0)

// Spatial hover card state
const hoverPayload = ref<GlobeHoverPayload | null>(null)
const hoveredCity = computed(() => {
  if (!hoverPayload.value) return null
  return mapCities.value.find(c => c.id === hoverPayload.value!.id) ?? data.value?.cities.find(c => c.id === hoverPayload.value!.id) ?? null
})
const hoverCardStyle = computed(() => {
  if (!hoverPayload.value) return {}
  const maxX = (pageRoot.value?.clientWidth || window.innerWidth) - 260
  const maxY = (pageRoot.value?.clientHeight || window.innerHeight) - 110
  const x = Math.max(16, Math.min(maxX, hoverPayload.value.x + 18))
  const y = Math.max(76, Math.min(maxY, hoverPayload.value.y - 28))
  return { transform: `translate3d(${x}px, ${y}px, 0)` }
})

const years = computed(() => [...(data.value?.years || [])].sort((a, b) => a - b))
watch(years, () => {
  void nextTick(() => {
    if (yearRail.value && year.value === null) {
      yearRail.value.scrollLeft = yearRail.value.scrollWidth
    }
  })
}, { immediate: true })
const rankedCities = computed(() => [...(data.value?.cities || [])].sort((a, b) => b.photo_count - a.photo_count))
const sortedCities = computed(() => {
  const list = [...(data.value?.cities || [])]
  if (rankingSort.value === 'recent') {
    return list.sort((a, b) => (b.last_at || '').localeCompare(a.last_at || '') || b.photo_count - a.photo_count)
  }
  if (rankingSort.value === 'visits') {
    return list.sort((a, b) => b.visit_count - a.visit_count || b.photo_count - a.photo_count)
  }
  return list.sort((a, b) => b.photo_count - a.photo_count)
})

const maxCityMetric = computed(() => {
  if (!sortedCities.value.length) return 1
  return Math.max(
    1,
    ...sortedCities.value.map(c => (rankingSort.value === 'visits' ? c.visit_count : c.photo_count)),
  )
})

function cityBarPercent(city: FootprintCity) {
  const val = rankingSort.value === 'visits' ? city.visit_count : city.photo_count
  return Math.max(6, Math.min(100, Math.round((Math.sqrt(val) / Math.sqrt(maxCityMetric.value)) * 100)))
}

const topSuggestedCities = computed(() => rankedCities.value.slice(0, 6))
const searchResults = computed(() => {
  const q = search.value.trim().toLocaleLowerCase()
  if (!q) return []
  return rankedCities.value
    .filter(city => `${city.name} ${cleanName(city)} ${city.province || ''} ${city.country || ''}`.toLocaleLowerCase().includes(q))
    .slice(0, 10)
})
const displayedSearchCities = computed(() => (search.value.trim() ? searchResults.value : topSuggestedCities.value))
watch(search, () => { searchHighlightIndex.value = 0 })

// Personal insights & mileage calculations
const routeDistances = computed(() =>
  (data.value?.routes || []).map((route, index) => ({
    route,
    index,
    distanceKm: haversineDistanceKm(route.from, route.to),
  })),
)

const totalMileageKm = computed(() =>
  routeDistances.value.reduce((acc, item) => acc + item.distanceKm, 0),
)

const longestLeg = computed(() => {
  if (!routeDistances.value.length) return null
  const namedRoutes = routeDistances.value.filter(
    item =>
      !isRawCoordinateName(item.route.from_name) &&
      !isRawCoordinateName(item.route.to_name) &&
      !/^sedco/i.test(item.route.from_name) &&
      !/^sedco/i.test(item.route.to_name),
  )
  const pool = namedRoutes.length ? namedRoutes : routeDistances.value
  return pool.reduce((best, curr) => (curr.distanceKm > best.distanceKm ? curr : best))
})

const anchorCity = computed(() => rankedCities.value[0] || null)

const gpsCoveragePercent = computed(() => {
  const total = data.value?.summary.photo_count || 0
  const gps = data.value?.summary.gps_photo_count || 0
  if (!total) return '0.0'
  return ((gps / total) * 100).toFixed(1)
})

const explorationArcLength = computed(() => {
  const citiesCount = data.value?.summary.city_count || 0
  if (!citiesCount) return 18
  // Smooth logarithmic ring fill up to 264 circumference
  const progress = Math.min(0.92, Math.log10(1 + citiesCount) / Math.log10(180))
  return Math.max(28, Math.round(progress * 264))
})

const yearSparkItems = computed(() => {
  const timelineMap = new Map((data.value?.timeline || []).map(t => [t.year, t]))
  const maxPhotos = Math.max(1, ...(data.value?.timeline || []).map(t => t.photo_count))
  return years.value.map(y => {
    const entry = timelineMap.get(y)
    const photoCount = entry?.photo_count || 0
    const cityCount = entry?.city_count || 0
    const heightPct = photoCount > 0 ? Math.max(18, Math.round((Math.sqrt(photoCount) / Math.sqrt(maxPhotos)) * 100)) : 14
    return { year: y, photoCount, cityCount, heightPct }
  })
})

const modes: { value: FootprintMode; label: string; description: string }[] = [
  { value: 'globe', label: '地球', description: '完整星轨地球视角，居中无级缩放' },
  { value: '3d', label: '3D', description: '三维俯仰透视视角，自由倾斜漫游' },
  { value: '2d', label: '2D', description: '平面地图投影视角，宏观总览全局' },
]
const activeModeIndex = computed(() => Math.max(0, modes.findIndex(m => m.value === mode.value)))

const layerOptions: { key: keyof FootprintLayers; label: string; desc: string; icon: Component }[] = [
  { key: 'photos', label: '实景拍立得', desc: '在地球坐标上悬浮城市封面相卡', icon: ImageIcon },
  { key: 'routes', label: '时光航线', desc: '按拍摄时序连接城际大圆飞行弧', icon: Route },
  { key: 'heatmap', label: '记忆星云', desc: '根据照片密度渲染暖金热力光晕', icon: Flame },
  { key: 'boundaries', label: '省域疆界', desc: '勾勒行政区划流光矢量边界线', icon: MapIcon },
  { key: 'terrain', label: '三维山川', desc: '加载全球真实山脉与海拔起伏地形', icon: Mountain },
]
const activeLayerCount = computed(() => Object.values(layers.value).filter(Boolean).length)

const format = (value?: number) => (value || 0).toLocaleString('zh-CN')
const dateLabel = (value: string | null) => (value ? value.slice(0, 10).replaceAll('-', '.') : '时间未知')

function cleanName(city: FootprintCity) {
  return displayCityName(city.name, city.lat, city.lng)
}
function regionLabel(city: FootprintCity) {
  if (isRawCoordinateName(city.name)) {
    return [city.province, city.country].filter(Boolean).join(' · ') || '远方独立经纬坐标'
  }
  return [city.province, city.country].filter(Boolean).join(' · ') || formatCoordLabel(city.lat, city.lng, 1)
}
function visitSpanShort(city: FootprintCity) {
  const first = city.first_at?.slice(0, 4)
  const last = city.last_at?.slice(0, 4)
  if (!first && !last) return '记忆定格'
  if (first === last || !first || !last) return `${first || last} 年`
  return `${Number(last) - Number(first) + 1} 年跨度`
}
function photoTakenLabel(photo: Photo) {
  const raw = (photo as any).taken_at || (photo as any).created_at || ''
  return raw ? String(raw).slice(0, 10).replaceAll('-', '.') : '查看原图'
}

onClickOutside(layerMenu, () => { showLayers.value = false })
onClickOutside(searchBox, () => { searchFocused.value = false; mobileSearchOpen.value = false })

function openSearchDropdown() {
  searchFocused.value = true
  searchHighlightIndex.value = 0
}
function toggleMobileSearch() {
  mobileSearchOpen.value = !mobileSearchOpen.value
  if (mobileSearchOpen.value) {
    searchFocused.value = true
    void nextTick(() => searchInput.value?.focus())
  } else {
    searchFocused.value = false
  }
}
function closeSearch() {
  searchFocused.value = false
  mobileSearchOpen.value = false
  searchInput.value?.blur()
}
function moveSearchHighlight(delta: number) {
  const len = displayedSearchCities.value.length
  if (!len) return
  searchHighlightIndex.value = (searchHighlightIndex.value + delta + len) % len
}
function confirmSearchHighlight() {
  const target = displayedSearchCities.value[searchHighlightIndex.value]
  if (target) pickSearchCity(target.id)
}
function pickSearchCity(id: string) {
  selectCity(id)
  search.value = ''
  closeSearch()
}

function onGlobeHover(payload: GlobeHoverPayload | null) {
  hoverPayload.value = payload
}
function onUserInteract() {
  userInteractedOnMobile.value = true
}

const heroAutoHiddenOnMobile = computed(() =>
  userInteractedOnMobile.value || playing.value || activeRouteIndex.value >= 0 || !!selectedCityId.value || mobileSheet.value !== 'peek',
)

// City Photos loading
const photos = ref<Photo[]>([])
const photosLoading = ref(false)
const photoError = ref('')
const hasMorePhotos = ref(false)
const photoIndex = ref(-1)
const photoImages = computed(() => photos.value.map(mapPhotoToImage))
let photoController: AbortController | undefined
let photoRequest = 0

async function loadPhotos(reset = true) {
  if (!selectedCity.value) return
  photoController?.abort()
  photoController = new AbortController()
  const id = ++photoRequest
  if (reset) photos.value = []
  photosLoading.value = true
  photoError.value = ''
  try {
    const result = await footprintApi.photos(selectedCity.value.id, year.value, photos.value.length, photoController.signal)
    if (id !== photoRequest) return
    photos.value = [...photos.value, ...result]
    hasMorePhotos.value = result.length === 24
  } catch (reason: any) {
    if (id === photoRequest && reason?.code !== 'ERR_CANCELED') photoError.value = '照片加载失败，请稍后重试。'
  } finally {
    if (id === photoRequest) photosLoading.value = false
  }
}

function selectCity(id: string) {
  const city = mapCities.value.find(item => item.id === id) ?? data.value?.cities.find(item => item.id === id)
  if (!city) return
  pause()
  rotating.value = false
  hoverPayload.value = null
  selectedCityId.value = id
  showPanel.value = true
  uiHidden.value = false
  if (window.innerWidth < 768) {
    mobileSheet.value = 'half'
  }
  globe.value?.flyToCity(city)
}

watch(selectedCityId, () => {
  photoController?.abort()
  ++photoRequest
  photos.value = []
  photoIndex.value = -1
  hasMorePhotos.value = false
  photoError.value = ''
  photosLoading.value = false
  if (selectedCityId.value) void loadPhotos()
})

function openPhoto(index: number) {
  pause()
  rotating.value = false
  photoIndex.value = index
}

async function nextPhoto() {
  if (photosLoading.value) return
  const currentCity = selectedCityId.value
  const currentIndex = photoIndex.value
  if (currentIndex >= photos.value.length - 1 && hasMorePhotos.value) await loadPhotos(false)
  if (currentCity === selectedCityId.value && photoIndex.value === currentIndex && currentIndex < photos.value.length - 1) photoIndex.value++
}

// Connected routes for selected city
const connectedCityRoutes = computed(() => {
  if (!selectedCity.value) return []
  const name = selectedCity.value.name
  return routeDistances.value
    .filter(item => item.route.from_name === name || item.route.to_name === name)
    .slice(0, 8)
})

function cityByName(name: string): FootprintCity | undefined {
  return data.value?.cities.find(c => c.name === name) ?? mapCities.value.find(c => c.name === name)
}

function flyEndpointCity(name: string, fallbackCoord: [number, number]) {
  const found = cityByName(name)
  if (found) {
    selectCity(found.id)
    return
  }
  globe.value?.flyToCity({
    id: name,
    name,
    province: null,
    country: null,
    lng: fallbackCoord[0],
    lat: fallbackCoord[1],
    photo_count: 0,
    visit_count: 1,
    cover_id: null,
    first_at: null,
    last_at: null,
  })
}

// Playback & Cinema Projector Engine
const playing = ref(false)
const rotating = ref(false)
const speed = ref(1)
const playbackKind = ref<'route' | 'year'>('route')
const activeRouteIndex = ref(-1)
const activeRoute = computed<FootprintRoute | undefined>(() => data.value?.routes[activeRouteIndex.value])
const activeRouteDistanceKm = computed(() =>
  activeRoute.value ? haversineDistanceKm(activeRoute.value.from, activeRoute.value.to) : 0,
)

let playbackTimer: ReturnType<typeof setTimeout> | undefined

function pause() {
  playing.value = false
  clearTimeout(playbackTimer)
}

function cycleSpeed() {
  speed.value = speed.value === 1 ? 2 : speed.value === 2 ? 4 : 1
  if (playing.value) schedulePlayback()
}

function schedulePlayback() {
  clearTimeout(playbackTimer)
  if (!playing.value) return
  playbackTimer = setTimeout(async () => {
    if (!playing.value) return
    if (playbackKind.value === 'route') {
      const length = data.value?.routes.length || 0
      if (activeRouteIndex.value >= length - 1) { pause(); return }
      activeRouteIndex.value++
    } else {
      const next = years.value.find(value => year.value === null || value > year.value)
      if (next === undefined) { pause(); return }
      year.value = next
      await nextTick()
      return
    }
    schedulePlayback()
  }, 3400 / speed.value)
}

function togglePlayback() {
  if (playing.value) { pause(); return }
  rotating.value = false
  selectedCityId.value = null
  if (window.innerWidth < 768) mobileSheet.value = 'peek'
  if (playbackKind.value === 'route') {
    if (!data.value?.routes.length) return
    layers.value.routes = true
    if (activeRouteIndex.value < 0 || activeRouteIndex.value >= data.value.routes.length - 1) activeRouteIndex.value = 0
  } else if (year.value === years.value.at(-1)) {
    year.value = null
  }
  playing.value = true
  schedulePlayback()
}

function stepRoute(delta: number) {
  const routesLen = data.value?.routes.length || 0
  if (!routesLen) return
  pause()
  layers.value.routes = true
  const next = Math.max(0, Math.min(routesLen - 1, (activeRouteIndex.value < 0 ? 0 : activeRouteIndex.value) + delta))
  activeRouteIndex.value = next
  if (!cameraFollow.value) globe.value?.flyToRoute(next)
}

function focusSpecificRoute(index: number) {
  pause()
  layers.value.routes = true
  playbackKind.value = 'route'
  activeRouteIndex.value = index
  if (window.innerWidth < 768) mobileSheet.value = 'peek'
  globe.value?.flyToRoute(index)
}

function clearRouteFocus() {
  pause()
  activeRouteIndex.value = -1
}

function seekRoute(event: Event) {
  pause()
  layers.value.routes = true
  activeRouteIndex.value = Number((event.target as HTMLInputElement).value)
}

function chooseYear(value: number | null) {
  pause()
  year.value = value
}

function setMode(value: FootprintMode) {
  rotating.value = false
  mode.value = value
}

function handleResetView() {
  userInteractedOnMobile.value = false
  globe.value?.resetView()
}

function toggleRotation() {
  pause()
  if (mode.value !== 'globe') mode.value = 'globe'
  rotating.value = !rotating.value
}

watch(playbackKind, () => { pause(); activeRouteIndex.value = -1 })
watch(year, async () => {
  clearTimeout(playbackTimer)
  activeRouteIndex.value = -1
  await store.load()
  if (playing.value && !error.value) schedulePlayback()
  else pause()
})
watch(showPanel, () => {
  setTimeout(() => globe.value?.resize(), 360)
})

// Mobile touch-draggable 3-detent sheet gestures
const mobileSheetDragStyle = computed(() => {
  if (!sheetDragging.value || !sheetDragOffset.value) return {}
  return { transform: `translateY(${Math.max(-120, sheetDragOffset.value)}px)` }
})

function onSheetTouchStart(event: TouchEvent) {
  if (event.touches.length !== 1) return
  touchStartY = event.touches[0]!.clientY
  touchStartTime = Date.now()
  sheetDragging.value = true
  sheetDragOffset.value = 0
}
function onSheetTouchMove(event: TouchEvent) {
  if (!sheetDragging.value || event.touches.length !== 1) return
  sheetDragOffset.value = event.touches[0]!.clientY - touchStartY
}
function onSheetTouchEnd() {
  if (!sheetDragging.value) return
  const dy = sheetDragOffset.value
  const dt = Math.max(1, Date.now() - touchStartTime)
  const velocity = dy / dt // px per ms
  sheetDragging.value = false
  sheetDragOffset.value = 0

  if (Math.abs(dy) < 14) return
  if (dy < -42 || velocity < -0.35) {
    mobileSheet.value = mobileSheet.value === 'peek' ? 'half' : 'full'
  } else if (dy > 42 || velocity > 0.35) {
    mobileSheet.value = mobileSheet.value === 'full' ? 'half' : 'peek'
  }
}
function onSheetHeaderTap() {
  mobileSheet.value = mobileSheet.value === 'peek' ? 'half' : mobileSheet.value === 'half' ? 'full' : 'peek'
}

// Immersion & Fullscreen
function enterPureImmersion() {
  uiHidden.value = true
  hoverPayload.value = null
  showLayers.value = false
  closeSearch()
}

async function toggleFullscreen() {
  if (fullscreen.value) { await leaveImmersion(); return }
  try { await document.documentElement.requestFullscreen?.() } catch { /* Mobile fallback */ }
  fullscreen.value = true
  await nextTick()
  globe.value?.resize()
}

async function leaveImmersion() {
  if (uiHidden.value && !fullscreen.value) {
    uiHidden.value = false
    return
  }
  if (document.fullscreenElement) await document.exitFullscreen().catch(() => {})
  fullscreen.value = false
  uiHidden.value = false
  await nextTick()
  globe.value?.resize()
}

function onFullscreenChange() {
  fullscreen.value = !!document.fullscreenElement
  void nextTick(() => globe.value?.resize())
}

function onKeydown(event: KeyboardEvent) {
  const target = event.target as HTMLElement | null
  const inInput = !!target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)

  if ((event.key === '/' || ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k')) && !inInput && photoIndex.value < 0) {
    event.preventDefault()
    if (window.innerWidth < 768) {
      mobileSearchOpen.value = true
    }
    searchFocused.value = true
    void nextTick(() => searchInput.value?.focus())
    return
  }

  if (event.code === 'Space' && !inInput && photoIndex.value < 0 && !uiHidden.value) {
    if (target?.tagName !== 'BUTTON') {
      event.preventDefault()
      togglePlayback()
      return
    }
  }

  if (event.key === 'Escape' && photoIndex.value < 0) {
    if (uiHidden.value) { uiHidden.value = false; return }
    if (searchFocused.value || mobileSearchOpen.value) { closeSearch(); return }
    if (showLayers.value) { showLayers.value = false; return }
    if (activeRouteIndex.value >= 0 || playing.value) { clearRouteFocus(); return }
    if (selectedCityId.value) { selectedCityId.value = null; return }
  }
}

function onVisibility() { if (document.hidden) { pause(); rotating.value = false } }
function onOnline() { if (offline.value) void store.load() }

onMounted(() => {
  void store.load()
  document.addEventListener('fullscreenchange', onFullscreenChange)
  document.addEventListener('keydown', onKeydown)
  document.addEventListener('visibilitychange', onVisibility)
  window.addEventListener('online', onOnline)
})

onBeforeUnmount(() => {
  pause()
  store.cancel()
  photoController?.abort()
  ++photoRequest
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  document.removeEventListener('keydown', onKeydown)
  document.removeEventListener('visibilitychange', onVisibility)
  window.removeEventListener('online', onOnline)
  if (document.fullscreenElement) void document.exitFullscreen().catch(() => {})
})
</script>

<style scoped src="./footprint.css"></style>
