<template>
  <div class="lm-home">
    <!-- 动态照片环境流光背光：让整间展厅随主舞台画面呼吸 -->
    <div class="lm-ambient-wrap" aria-hidden="true">
      <Transition name="fade">
        <img v-if="coverSrc" :key="coverSrc" :src="coverSrc" alt="" class="lm-ambient-img" />
        <div v-else key="prism" class="lm-ambient-prism" />
      </Transition>
    </div>

    <!-- 杂志式刊头 Masthead -->
    <header class="lm-home-head journal-index-header">
      <div class="lm-home-heading">
        <div class="lm-home-title-row">
          <h1 class="journal-page-title lm-home-title ts-mask" style="--ts-mask-delay: 80ms"><span>影像手记</span></h1>
          <p class="lm-eyebrow lm-home-date hidden sm:inline-flex">
            <span class="lm-home-pulse" aria-hidden="true"></span>
            <time :datetime="todayKey">{{ todayLabel }}</time>
            <span class="lm-home-mood">· {{ solarMood }}</span>
          </p>
        </div>
      </div>

      <div class="lm-home-actions">
        <!-- 桌面端：⌘K 光学寻影胶囊 -->
        <button
          type="button"
          class="lm-home-spotlight hidden md:inline-flex"
          aria-label="打开寻影指令台"
          @click="uiStore.openSpotlight()"
        >
          <Search class="h-4 w-4 text-[var(--ts-color-text-tertiary)]" />
          <span>搜索画面或指令…</span>
          <kbd class="lm-kbd">⌘K</kbd>
        </button>

        <!-- 移动端搜索直达 -->
        <RouterLink to="/mobile-search" class="lm-home-round md:!hidden" aria-label="搜索照片" title="搜索照片">
          <Search />
        </RouterLink>

        <!-- 晨曦 / 暗房一键切换 -->
        <button
          type="button"
          class="lm-home-round"
          :aria-label="isDarkMode ? `切换为${currentSkin === 'warm' ? '暖调银盐' : '经典灰白'}` : '切换为曜石暗房'"
          :title="isDarkMode ? `切换为${currentSkin === 'warm' ? '暖调银盐' : '经典灰白'}` : '切换为曜石暗房'"
          @click="setMode(isDarkMode ? 'light' : 'dark')"
        >
          <Sun v-if="isDarkMode" class="text-amber-400" />
          <MoonStar v-else />
        </button>

        <RouterLink to="/photos/privacy" class="lm-home-round" aria-label="私密空间" title="私密空间">
          <LockKeyhole />
        </RouterLink>

        <button
          type="button"
          class="ts-button ts-button-primary lm-sheen lm-home-import"
          aria-label="导入照片"
          @click="uploadStore.open()"
        >
          <Plus />
          <span>导入影像</span>
        </button>
      </div>
    </header>

    <DisplayDiagnostics v-if="showDisplayDiagnostics" />

    <!-- 年度相册报告：首页头版入口 -->
    <section v-reveal="{ y: 14 }" class="lm-annual" aria-labelledby="lm-annual-title">
      <div class="lm-annual-glow" aria-hidden="true"></div>
      <span class="lm-annual-year" aria-hidden="true">{{ annualReportYear }}</span>
      <div class="lm-annual-copy">
        <p class="lm-annual-kicker">
          <span class="lm-annual-dot" aria-hidden="true"></span>
          ANNUAL ALBUM REPORT · {{ annualReportYear }}
        </p>
        <h2 id="lm-annual-title" class="lm-annual-title">你的 <em>{{ annualReportYear }}</em> 年度相册报告来了</h2>
        <p class="lm-annual-desc">照片墙、时间节律、城市星图和 4 款可保存的年度海报，都在里面</p>
      </div>
      <div class="lm-annual-actions">
        <RouterLink to="/annual-report" class="lm-annual-cta lm-sheen">
          <CalendarDays class="h-4 w-4" aria-hidden="true" />
          <span>打开年度相册报告</span>
          <ArrowRight class="h-4 w-4" aria-hidden="true" />
        </RouterLink>
        <RouterLink :to="{ path: '/annual-report', query: { year: '2025' } }" class="lm-annual-history">
          <span>2025 历史报告</span>
          <ArrowUpRight class="h-3.5 w-3.5" aria-hidden="true" />
        </RouterLink>
      </div>
    </section>

    <!-- 主取景器舞台 + 35mm 接触印相底片条 -->
    <div class="lm-stage" :class="{ 'lm-stage--single': featuredPhotos.length <= 1 }">
      <section
        ref="featuredElement"
        class="lm-hero"
        :class="{ 'has-cover-photo': Boolean(coverPhoto) }"
        aria-label="精选影像"
        :aria-busy="mediaLoading"
        tabindex="0"
        @click="handleHeroTap"
        @keydown.left.prevent="turnCover(-1)"
        @keydown.right.prevent="turnCover(1)"
        @pointermove="trackCoverPoint"
        @pointerenter="coverHovered = true"
        @pointerleave="onCoverLeave"
        @pointerdown="startCoverDrag"
      >
        <Transition :name="coverDirection > 0 ? 'lm-next' : 'lm-prev'">
          <div v-if="coverPhoto && coverSrc" :key="coverPhoto.id" class="lm-hero-plate">
            <img
              :src="coverSrc"
              :data-photo-id="coverPhoto.id"
              alt=""
              class="lm-hero-image"
              draggable="false"
              fetchpriority="high"
              @error="hideCoverThumbnail"
            />
          </div>
          <!-- 空图库或加载中时的艺术棱镜暗房雕塑背景 -->
          <div v-else key="art-plate" class="lm-hero-art-canvas" aria-hidden="true">
            <span class="lm-prism-orb lm-prism-orb--1" />
            <span class="lm-prism-orb lm-prism-orb--2" />
            <span class="lm-prism-aperture" />
          </div>
        </Transition>

        <div class="lm-hero-shade" aria-hidden="true"></div>
        <span class="lm-hero-glare" aria-hidden="true"></span>

        <!-- 光学取景器四角准星（Viewfinder Reticles） -->
        <div class="lm-hero-reticle" aria-hidden="true">
          <i class="tl"></i><i class="tr"></i><i class="bl"></i><i class="br"></i>
        </div>

        <!-- 章节进度：细线段，当前一段随计时器生长 -->
        <div v-if="featuredPhotos.length > 1" class="lm-hero-progress" role="group" aria-label="精选影像进度">
          <button
            v-for="(item, index) in featuredPhotos"
            :key="item.id"
            type="button"
            class="lm-hero-seg"
            :class="{ 'is-active': index === coverIndex, 'is-past': index < coverIndex }"
            :aria-label="`查看第 ${index + 1} 张精选影像`"
            :aria-current="index === coverIndex ? 'true' : undefined"
            @click.stop="selectCover(index)"
          >
            <i
              v-if="index === coverIndex && autoAdvance"
              :key="`${coverIndex}-${coverRunId}`"
              :style="{ animationDuration: `${COVER_INTERVAL}ms`, animationPlayState: (coverHovered || coverQuiet || coverAutoPaused) ? 'paused' : 'running' }"
            />
          </button>
        </div>

        <!-- 移动端顶部轻量标签栏：不遮挡画面主体 -->
        <div v-if="coverPhoto" class="lm-hero-mobile-top md:hidden">
          <span class="lm-hero-m-pill">
            {{ [isAnniversary ? '那年今日' : '精选回顾', coverAge].filter(Boolean).join(' · ') }}
          </span>
          <span v-if="featuredPhotos.length > 1" class="lm-hero-m-count lm-mono">
            {{ coverIndex + 1 }} / {{ featuredPhotos.length }}
          </span>
        </div>

        <div v-if="mediaLoading && !coverPhoto" class="lm-hero-copy lm-hero-copy--idle" role="status">
          <p class="lm-hero-kicker"><span>DARKROOM DEVELOPING</span></p>
          <h2 class="lm-display lm-hero-title">正在显影你的手记…</h2>
        </div>
        <div v-else :key="`copy-${coverIndex}`" class="lm-hero-copy">
          <!-- 移动端极简两行图注（仅在有照片时启用，把 80%+ 空间还给画面） -->
          <div v-if="coverPhoto" class="lm-hero-mobile-caption md:hidden">
            <div class="min-w-0 flex-1">
              <p class="lm-hero-m-lead">
                {{ coverPhoto.image_description?.narrative || coverPlace || formatPhotoDate(coverPhoto, true) || '珍藏影像' }}
              </p>
              <p v-if="coverPhoto.image_description?.narrative || (coverPlace && formatPhotoDate(coverPhoto, true))" class="lm-hero-m-sub">
                {{ [formatPhotoDate(coverPhoto, true), coverPlace].filter(Boolean).join(' · ') }}
              </p>
            </div>
            <span class="lm-hero-m-open" aria-hidden="true">
              <ArrowUpRight class="h-3.5 w-3.5" />
            </span>
          </div>
          <p class="lm-hero-kicker">
            <span class="lm-hero-pill-tag">{{ coverPhoto ? (isAnniversary ? '那年今日 · ARCHIVE' : '精选展映 · FEATURED') : mediaError ? '连接中断' : 'FIRST ROLL · 序章' }}</span>
            <span v-if="coverAge" class="lm-hero-age">{{ coverAge }}</span>
            <span v-if="featuredPhotos.length > 1" class="lm-index">FRM {{ String(coverIndex + 1).padStart(2, '0') }} / {{ String(featuredPhotos.length).padStart(2, '0') }}</span>
          </p>
          <h2 class="lm-display lm-hero-title">
            {{ coverPhoto ? (isAnniversary ? '那年今日的光' : '重温这一帧记忆') : mediaError ? '手记暂时无法打开' : '把漫长岁月，装帧成册' }}
          </h2>
          <p v-if="coverPhoto" class="lm-hero-meta">
            <span><CalendarDays />{{ formatPhotoDate(coverPhoto, true) || '拍摄日期未知' }}</span>
            <template v-if="coverPlace">
              <span class="lm-hero-meta-dot" aria-hidden="true"></span>
              <span><MapPin />{{ coverPlace }}</span>
            </template>
            <template v-if="coverCameraLabel">
              <span class="lm-hero-meta-dot hidden sm:inline-block" aria-hidden="true"></span>
              <span class="lm-mono text-xs opacity-75 hidden sm:inline-flex"><Aperture />{{ coverCameraLabel }}</span>
            </template>
          </p>
          <p v-if="coverPhoto?.image_description?.narrative" class="lm-hero-narrative">{{ coverPhoto.image_description.narrative }}</p>
          <p v-else-if="!coverPhoto && !mediaError" class="lm-hero-narrative">导入你的第一批照片与实况影像，或挂载本地照片目录，开启私密而诗意的光影博物志。</p>

          <div class="lm-hero-bottom-bar">
            <div class="lm-hero-actions">
              <button v-if="coverPhoto" type="button" class="lm-hero-cta lm-sheen" @click="openCover">
                <span>打开影像</span>
                <ArrowUpRight />
              </button>
              <button v-else-if="mediaError" type="button" class="lm-hero-cta" @click="loadMedia">
                <span>重新加载</span>
                <RotateCw />
              </button>
              <template v-else>
                <button type="button" class="lm-hero-cta lm-sheen" @click="uploadStore.open()">
                  <span>导入第一卷影像</span>
                  <ArrowUpRight />
                </button>
                <RouterLink to="/settings#external" class="lm-hero-ghost-cta">
                  连接已有图库
                </RouterLink>
              </template>
              <button
                v-if="autoAdvance"
                type="button"
                class="lm-hero-pause"
                :aria-label="coverAutoPaused ? '继续自动轮播' : '暂停自动轮播'"
                :aria-pressed="coverAutoPaused"
                @click.stop="coverAutoPaused = !coverAutoPaused"
              >
                <Play v-if="coverAutoPaused" class="h-3.5 w-3.5" />
                <Pause v-else class="h-3.5 w-3.5" />
              </button>
            </div>

            <!-- 移动端 / 平板端迷你底片预览带（<1280px 侧栏收起时展示，单手即可点选切帧） -->
            <div v-if="featuredPhotos.length > 1" class="lm-hero-mini-roll" role="group" aria-label="快速切换精选帧">
              <button
                v-for="(item, index) in featuredPhotos"
                :key="`mini-${item.id}`"
                type="button"
                class="lm-mini-thumb"
                :class="{ 'is-active': index === coverIndex }"
                :aria-label="`切换到第 ${index + 1} 张`"
                @click.stop="selectCover(index)"
              >
                <img v-if="hasThumbnail(item)" :src="thumbnailUrl(item.id, 'small', item.owner_id)" alt="" loading="lazy" />
                <span v-else class="lm-mono text-[10px]">{{ index + 1 }}</span>
              </button>
            </div>
          </div>
        </div>

        <div v-if="featuredPhotos.length > 1" class="lm-hero-nav" role="group" aria-label="精选影像切换">
          <button type="button" aria-label="上一张精选影像" @click.stop="turnCover(-1)"><ArrowLeft /></button>
          <button type="button" aria-label="下一张精选影像" @click.stop="turnCover(1)"><ArrowRight /></button>
        </div>
      </section>

      <!-- 桌面侧栏：35mm 接触印相底片夹（Contact Sheet） -->
      <aside v-if="featuredPhotos.length > 1" class="lm-contact" aria-label="精选影像列表">
        <div class="lm-contact-header">
          <p class="lm-eyebrow lm-contact-label">CONTACT SHEET</p>
          <span class="lm-mono text-[11px] text-[var(--ts-color-text-tertiary)]">{{ featuredPhotos.length }} FRAMES</span>
        </div>
        <div class="lm-contact-list">
          <button
            v-for="(item, index) in featuredPhotos"
            :key="`strip-${item.id}`"
            type="button"
            class="lm-contact-item"
            :class="{ 'is-active': index === coverIndex }"
            :aria-label="`查看第 ${index + 1} 张精选影像：${formatPhotoDate(item, true) || '日期未知'}`"
            @click="selectCover(index)"
          >
            <span class="lm-contact-idx lm-mono">{{ String(index + 1).padStart(2, '0') }}</span>
            <span class="lm-contact-thumb">
              <img v-if="hasThumbnail(item)" :src="thumbnailUrl(item.id, 'small', item.owner_id)" alt="" loading="lazy" />
              <ImageIcon v-else class="h-4 w-4" />
            </span>
            <span class="lm-contact-copy">
              <strong>{{ formatPhotoDate(item, true) || '日期未知' }}</strong>
              <span>{{ [yearsAgo(item), item.metadata_info?.city].filter(Boolean).join(' · ') || '馆藏底片' }}</span>
            </span>
          </button>
        </div>
      </aside>
    </div>

    <!-- 馆藏脉搏带（Live Archival Pulse Ribbon）：轻量即时透视，点击可展开完整图表台 -->
    <section v-reveal="{ delay: 60, y: 12 }" class="lm-pulse-ribbon" aria-label="馆藏脉搏概览">
      <RouterLink to="/photos" class="lm-pulse-stat">
        <span class="lm-pulse-label">馆藏总帧数</span>
        <strong class="lm-pulse-val lm-num">{{ dashboardData?.card?.total_media != null ? dashboardData.card.total_media.toLocaleString('zh-CN') : (recentPhotos.length || '—') }}</strong>
      </RouterLink>
      <span class="lm-pulse-sep" aria-hidden="true" />
      <RouterLink to="/footprint" class="lm-pulse-stat">
        <span class="lm-pulse-label">点亮城市</span>
        <strong class="lm-pulse-val lm-num">{{ footprintData?.city_count ?? '—' }}</strong>
      </RouterLink>
      <span class="lm-pulse-sep" aria-hidden="true" />
      <RouterLink to="/album/people" class="lm-pulse-stat">
        <span class="lm-pulse-label">相逢人物</span>
        <strong class="lm-pulse-val lm-num">{{ dashboardData?.face?.total_identified ?? '—' }}</strong>
      </RouterLink>
      <span class="lm-pulse-sep hidden sm:block" aria-hidden="true" />
      <button
        type="button"
        class="lm-pulse-toggle"
        :aria-expanded="insightsExpanded"
        @click="toggleInsights"
      >
        <BarChart3 class="h-4 w-4 text-[var(--ts-journal-focus)]" />
        <span>{{ insightsExpanded ? '收起概览' : '图库概览' }}</span>
        <ChevronDown class="h-3.5 w-3.5 transition-transform duration-300" :class="{ 'rotate-180': insightsExpanded }" />
      </button>
    </section>

    <!-- 可展开的全景数据透视面板 -->
    <Transition name="insights-collapse">
      <section v-if="insightsExpanded" class="lm-insights-drawer" aria-label="图库全景数据透视">
        <div class="lm-overview-toolbar">
          <p class="lm-eyebrow">ARCHIVE TELEMETRY · 馆藏透视</p>
          <button type="button" class="lm-more" @click="showStorageDialog = true"><HardDrive /> 存储空间管理</button>
        </div>
        <p v-if="!dashboardData" class="lm-empty" role="status">
          {{ overviewLoading ? '正在加载图库概览…' : '图库概览暂时无法加载' }}
          <button v-if="!overviewLoading" type="button" class="lm-more" @click="fetchOverview">重试 <RotateCw /></button>
        </p>
        <template v-else>
          <OverviewCards :data="dashboardData.card" :content="dashboardData.content" @show-storage="showStorageDialog = true" />
          <div class="ts-surface p-4 md:p-6">
            <div class="flex flex-col gap-6 xl:flex-row">
              <div class="w-full shrink-0 xl:w-64"><TimeChart :data="dashboardData.time" /></div>
              <div class="min-w-0 flex-1"><HeatmapSection /></div>
            </div>
          </div>
          <div class="grid gap-4 lg:grid-cols-2">
            <FootprintCard :data="footprintData" :loading="footprintLoading" @retry="fetchFootprint" />
            <FaceSection :data="dashboardData.face" />
          </div>
        </template>
      </section>
    </Transition>

    <!-- 非对称时空漫游 Bento 矩阵（桌面 5:3.5:3.5 三栏 / 移动端 1+2 杂志版式） -->
    <section class="lm-tiles" aria-label="继续探索">
      <RouterLink v-reveal="{ delay: 100, y: 18 }" to="/footprint" class="lm-tile lm-tile--map">
        <span class="lm-map-art" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><MapPin /></span>
        <span class="lm-tile-body">
          <span class="lm-tile-top">
            <span class="lm-tile-icon"><Compass class="h-4 w-4" /></span>
            <span class="lm-tile-tag">3D GLOBE ATLAS</span>
          </span>
          <span class="lm-tile-text">
            <strong>足迹地图</strong>
            <span v-if="footprintData?.city_count">已走过 {{ footprintData.city_count }} 座城市 · 旋转地球重温山海</span>
            <span v-else>在三维地球与城市拼图上重温远方</span>
          </span>
          <ArrowUpRight class="lm-tile-arrow" aria-hidden="true" />
        </span>
      </RouterLink>

      <DailyFrameCard v-reveal="{ delay: 180, y: 18 }" />

      <RouterLink v-reveal="{ delay: 260, y: 18 }" to="/memories" class="lm-tile lm-tile--memory">
        <!-- 拍立得叠片装饰：悬停时优雅扇形展开 -->
        <span class="lm-polaroid-stack" aria-hidden="true">
          <b class="p1"></b>
          <b class="p2"></b>
          <b class="p3"></b>
        </span>
        <span class="lm-tile-body">
          <span class="lm-tile-top">
            <span class="lm-tile-icon"><BookHeart class="h-4 w-4" /></span>
            <span class="lm-tile-tag">STORIES & CHAPTERS</span>
          </span>
          <span class="lm-tile-text">
            <strong>拾光记忆</strong>
            <span>串联旅途故事与人生章节手账</span>
          </span>
          <ArrowUpRight class="lm-tile-arrow" aria-hidden="true" />
        </span>
      </RouterLink>
    </section>

    <!-- 最近显影胶片泳道 -->
    <section v-reveal="{ y: 14 }" class="lm-block" aria-labelledby="lm-recent-title">
      <div class="lm-section-head">
        <div>
          <p class="lm-eyebrow">{{ recentImports ? 'FRESH IMPORTS · 刚刚入藏' : 'LATEST ROLL · 最近显影' }}</p>
          <h2 id="lm-recent-title" class="lm-title">{{ recentImports ? '最近导入' : '最近拍摄' }}</h2>
        </div>
        <RouterLink to="/photos" class="lm-more">全部照片 <ArrowRight /></RouterLink>
      </div>
      <HorizontalStrip v-if="recentPhotos.length" :label="recentImports ? '最近导入' : '最近拍摄'" strip-class="lm-filmstrip">
        <button
          v-for="(photo, index) in recentPhotos"
          :key="photo.id"
          type="button"
          class="lm-film"
          :style="{ '--i': index }"
          :aria-label="`打开 ${photo.filename || formatPhotoDate(photo, true) || '最近拍摄的影像'}`"
          @click="openPhoto(recentPhotos, index, $event)"
        >
          <span class="lm-film-frame">
            <img v-if="hasThumbnail(photo) && !missingThumbnails.has(photo.id)" :src="thumbnailUrl(photo.id, 'small', photo.owner_id)" alt="" loading="lazy" @error="missingThumbnails.add(photo.id)" />
            <ImageIcon v-else class="lm-film-placeholder" />
            <span class="lm-film-no lm-mono">#{{ String(index + 1).padStart(2, '0') }}</span>
            <span v-if="photo.file_type === FileType.Video" class="lm-film-video" title="视频"><Play fill="currentColor" /></span>
          </span>
          <span class="lm-film-meta">
            <strong class="lm-num">{{ formatPhotoDate(photo) || '日期未知' }}</strong>
            <span v-if="photo.metadata_info?.city">{{ photo.metadata_info.city }}</span>
          </span>
        </button>
      </HorizontalStrip>
      <div v-else-if="mediaLoading" class="lm-filmstrip" aria-hidden="true">
        <div v-for="index in 5" :key="index" class="lm-film-skeleton"></div>
      </div>
      <div v-else class="lm-empty">
        <Images aria-hidden="true" />
        <span>{{ recentError ? '最近拍摄暂时无法加载' : '导入后的影像会像新鲜冲洗的印相一样排列在这里。' }}</span>
        <button v-if="recentError" type="button" class="lm-more" @click="loadMedia">重试 <RotateCw /></button>
        <RouterLink v-else to="/settings#external" class="lm-more">连接已有图库 <ArrowRight /></RouterLink>
      </div>
    </section>

    <!-- 待确认记忆发现 -->
    <MemoryDiscovery v-reveal="{ y: 16 }" class="lm-block" />

    <!-- 光影实验室（Creative Studio Instruments） -->
    <section v-reveal="{ y: 16 }" class="lm-block" aria-labelledby="lm-explore-title">
      <div class="lm-section-head">
        <div>
          <p class="lm-eyebrow">CURATED EXPERIENCES · 漫游与整理</p>
          <h2 id="lm-explore-title" class="lm-title">光影实验室</h2>
        </div>
      </div>
      <div class="lm-explore">
        <RouterLink v-for="item in exploreLinks" :key="item.href" :to="item.href" class="lm-explore-card">
          <span class="lm-explore-icon">
            <component :is="item.icon" aria-hidden="true" />
          </span>
          <span class="lm-explore-copy">
            <strong>{{ item.label }}</strong>
            <span>{{ item.desc }}</span>
          </span>
          <ArrowUpRight class="lm-explore-arrow" />
        </RouterLink>
      </div>
    </section>

    <PhotoLightbox
      :visible="viewerIndex !== null"
      :image="viewerIndex === null ? null : viewerImages[viewerIndex] ?? null"
      :images="viewerImages"
      :current-index="viewerIndex ?? -1"
      :has-prev="viewerIndex !== null && viewerIndex > 0"
      :has-next="viewerIndex !== null && viewerIndex < viewerImages.length - 1"
      allow-edit
      allow-delete
      allow-add-to-album
      allow-add-to-person
      allow-move-to-folder
      @close="closeViewer"
      @prev="selectViewer((viewerIndex ?? 0) - 1)"
      @next="selectViewer((viewerIndex ?? 0) + 1)"
      @select="selectViewer"
      @update="updateViewerPhoto"
      @delete="removeViewerPhoto"
      @moved-to-private="removeFromHome"
      @add-to-album="image => organizeActions?.openAlbum(image.id)"
      @transfer="organizeActions?.openMove(viewerImages[viewerIndex ?? -1]?.id || '')"
    />
    <PhotoOrganizeActions ref="organizeActions" @transfer-success="loadMedia" />
    <ResponsiveDialog v-model="showStorageDialog" title="存储空间管理" max-width="75rem" mobile-mode="fullscreen" mobile-back>
      <StorageCenter />
    </ResponsiveDialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, shallowRef, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  Aperture, ArrowLeft, ArrowRight, ArrowUpRight, BarChart3, BookHeart, CalendarDays, ChevronDown,
  Compass, HardDrive, Image as ImageIcon, Images, Layers, LockKeyhole, MapPin, Moon, MoonStar,
  Pause, Play, Plus, RotateCw, Search, Sun, Ticket,
} from 'lucide-vue-next'
import { albumService } from '@/api/album'
import { dashboardApi, type DashboardResponse } from '@/api/dashboard'
import { locationService, type OverviewStats } from '@/api/location'
import { photoApi } from '@/api/photo'
import { injectTheme } from '@/composables/useTheme'
import { mapPhotoToImage } from '@/stores/photoStore'
import { useDataRevisionStore } from '@/stores/dataRevisionStore'
import { useUiStore } from '@/stores/uiStore'
import { useUploadStore } from '@/stores/uploadCenterStore'
import { FileType, type AlbumImage, type Photo } from '@/types/album'
import { thumbnailUrl } from '@/utils/mediaUrl'
import { reducedMotion, spring } from '@/utils/motion'
import { aspectOf, flyPhotoBackTo, flyPhotoIntoViewer } from '@/utils/photoFlight'
import PhotoLightbox from '@/components/PhotoLightbox.vue'
import PhotoOrganizeActions from '@/components/PhotoOrganizeActions.vue'
import DailyFrameCard from '@/components/home/DailyFrameCard.vue'
import DisplayDiagnostics from '@/components/home/DisplayDiagnostics.vue'
import FaceSection from '@/components/home/FaceSection.vue'
import FootprintCard from '@/components/home/FootprintCard.vue'
import HeatmapSection from '@/components/home/HeatmapSection.vue'
import MemoryDiscovery from '@/components/home/MemoryDiscovery.vue'
import OverviewCards from '@/components/home/OverviewCards.vue'
import StorageCenter from '@/components/home/StorageCenter.vue'
import TimeChart from '@/components/home/TimeChart.vue'
import HorizontalStrip from '@/components/ui/HorizontalStrip.vue'
import ResponsiveDialog from '@/components/ui/ResponsiveDialog.vue'
import '@/styles/journal.css'

defineOptions({ name: 'HomePage' })

const uploadStore = useUploadStore()
const uiStore = useUiStore()
const revisionStore = useDataRevisionStore()
const { isDarkMode, currentSkin, setMode } = injectTheme()
const showDisplayDiagnostics = import.meta.env.DEV && new URLSearchParams(window.location.search).get('displayDiagnostics') === '1'
const showStorageDialog = ref(false)
const insightsExpanded = ref(false)
const today = shallowRef(new Date())
const todayKey = computed(() => {
  const date = today.value
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
})
const todayLabel = computed(() => new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' }).format(today.value))
const solarMood = computed(() => {
  const h = today.value.getHours()
  if (h < 6) return '深夜暗房'
  if (h < 10) return '晨光初露'
  if (h < 14) return '日光显影'
  if (h < 18) return '午后拾光'
  if (h < 21) return '暮色归档'
  return '夜阑翻阅'
})

const annualReportYear = new Date().getFullYear()

const exploreLinks = [
  { href: '/annual-report', label: '年度相册报告', desc: '用照片回顾你的这一年', icon: CalendarDays },
  { href: '/ticket', label: '旅程票夹', desc: '珍藏车票与登机牌存根', icon: Ticket },
  { href: '/moon', label: '月迹月相', desc: '收集不同夜晚拍下的月光', icon: Moon },
  { href: '/swipe-filter', label: '断舍离闪筛', desc: '左右轻滑清理冗余底片', icon: Layers },
  { href: '/game', label: '猜城市挑战', desc: '从随机旧照里辨认旅途坐标', icon: MapPin },
]

const featuredElement = ref<HTMLElement | null>(null)
const anniversaries = shallowRef<Photo[]>([])
const recentPhotos = shallowRef<Photo[]>([])
const recentImports = ref(false)
const missingThumbnails = ref(new Set<string>())
const missingCovers = ref(new Set<string>())
const coverIndex = ref(0)
const coverDirection = ref(1)
const viewerIndex = ref<number | null>(null)
const mediaLoading = ref(true)
const recentError = ref(false)
const anniversaryError = ref(false)
const mediaError = computed(() => recentError.value || anniversaryError.value)
let loadingMedia = false
const pageActive = ref(false)

const featuredPhotos = computed(() => {
  const pool = anniversaries.value.length ? anniversaries.value : recentPhotos.value
  const photos = pool.filter(photo => hasThumbnail(photo) && photo.file_type !== FileType.Video)
  const lead = photos.find(photo => (photo.width ?? 0) >= 1200 && (photo.width ?? 0) / (photo.height || 1) >= 1.35)
  if (lead) return [lead, ...photos.filter(photo => photo.id !== lead.id)].slice(0, 6)
  return (photos.length ? photos : pool).slice(0, 6)
})
const coverPhoto = computed(() => featuredPhotos.value[coverIndex.value])
const coverSrc = computed(() => {
  const photo = coverPhoto.value
  return photo && hasThumbnail(photo) && !missingCovers.value.has(photo.id) ? thumbnailUrl(photo.id, 'medium', photo.owner_id) : ''
})
const coverPlace = computed(() => {
  const location = coverPhoto.value?.metadata_info
  return location?.city || location?.district || location?.province
})
const coverCameraLabel = computed(() => {
  const meta = coverPhoto.value?.metadata_info as Record<string, any> | undefined
  if (!meta) return ''
  return meta.model || meta.make || ''
})
const isAnniversary = computed(() => {
  const photoTime = coverPhoto.value?.photo_time
  if (!photoTime) return false
  const date = new Date(photoTime)
  return date.getMonth() === today.value.getMonth() && date.getDate() === today.value.getDate()
    && date.getFullYear() < today.value.getFullYear()
})

function yearsAgo(photo: Photo) {
  if (!photo.photo_time) return ''
  const date = new Date(photo.photo_time)
  if (Number.isNaN(date.getTime())) return ''
  const years = today.value.getFullYear() - date.getFullYear()
  return years > 0 ? `${years} 年前` : ''
}
const coverAge = computed(() => (coverPhoto.value ? yearsAgo(coverPhoto.value) : ''))

function hasThumbnail(photo: Photo) {
  return Boolean(photo.width && photo.height)
}

function hideCoverThumbnail(event: Event) {
  const id = (event.currentTarget as HTMLImageElement).dataset.photoId
  if (id) missingCovers.value.add(id)
}

const shortDate = new Intl.DateTimeFormat('zh-CN', { month: 'short', day: 'numeric' })
const longDate = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'long', day: 'numeric' })
function formatPhotoDate(photo: Photo, long = false) {
  if (!photo.photo_time) return ''
  const date = new Date(photo.photo_time)
  if (Number.isNaN(date.getTime())) return ''
  return (long || date.getFullYear() !== today.value.getFullYear() ? longDate : shortDate).format(date)
}

function turnCover(direction: number) {
  if (performance.now() < dragGuardUntil) return
  stepCover(direction)
}

function stepCover(direction: number) {
  const length = featuredPhotos.value.length
  if (length > 1) {
    coverDirection.value = direction
    coverIndex.value = (coverIndex.value + direction + length) % length
  }
}

function selectCover(index: number) {
  if (index === coverIndex.value || index < 0 || index >= featuredPhotos.value.length) return
  coverDirection.value = index > coverIndex.value ? 1 : -1
  coverIndex.value = index
  coverAutoPaused.value = false
  holdCover()
}

const DRAG_COMMIT_RATIO = 0.18
const DRAG_WIDTH_SPAN = 0.55
let coverDrag: {
  pointerId: number
  startX: number
  startY: number
  lastX: number
  lastTime: number
  velocity: number
  axis: 'x' | 'y' | null
  plate: HTMLElement | null
  dx: number
} | null = null
let dragGuardUntil = 0

function startCoverDrag(event: PointerEvent) {
  holdCover()
  if (featuredPhotos.value.length < 2 || reducedMotion() || !event.isPrimary || event.button !== 0
    || (event.target instanceof Element && event.target.closest('button, a'))) return
  const plate = featuredElement.value?.querySelector<HTMLElement>('.lm-hero-plate') ?? null
  if (!plate) return
  coverDrag = {
    pointerId: event.pointerId,
    startX: event.clientX,
    startY: event.clientY,
    lastX: event.clientX,
    lastTime: performance.now(),
    velocity: 0,
    axis: null,
    plate,
    dx: 0,
  }
  window.addEventListener('pointerup', endCoverDrag)
  window.addEventListener('pointercancel', endCoverDrag)
}

function paintCoverDrag(plate: HTMLElement, dx: number) {
  const width = featuredElement.value?.clientWidth || 1
  const progress = Math.min(1, Math.abs(dx) / (width * DRAG_WIDTH_SPAN))
  plate.style.setProperty('--cover-drag-x', `${dx.toFixed(1)}px`)
  plate.style.setProperty('--cover-drag-r', `${(dx * 0.014).toFixed(2)}deg`)
  plate.style.setProperty('--cover-drag-s', `${(1 - progress * 0.04).toFixed(3)}`)
}

function moveCoverDrag(event: PointerEvent) {
  const drag = coverDrag
  if (!drag || event.pointerId !== drag.pointerId) return false
  const dx = event.clientX - drag.startX
  const dy = event.clientY - drag.startY
  if (!drag.axis) {
    if (Math.abs(dx) < 10 || Math.abs(dx) <= Math.abs(dy)) return true
    drag.axis = 'x'
    drag.plate?.classList.add('is-dragging')
  }
  const now = performance.now()
  const elapsed = Math.max(1, now - drag.lastTime)
  drag.velocity = (event.clientX - drag.lastX) / elapsed
  drag.lastX = event.clientX
  drag.lastTime = now

  const width = featuredElement.value?.clientWidth || 320
  const limit = width * DRAG_WIDTH_SPAN
  drag.dx = limit * Math.tanh(dx / limit)
  if (drag.plate) paintCoverDrag(drag.plate, drag.dx)
  return true
}

function endCoverDrag() {
  const drag = coverDrag
  if (!drag) return
  coverDrag = null
  window.removeEventListener('pointerup', endCoverDrag)
  window.removeEventListener('pointercancel', endCoverDrag)
  const plate = drag.plate
  if (!plate) return
  if (drag.axis !== 'x') return
  const width = featuredElement.value?.clientWidth || 320
  dragGuardUntil = performance.now() + 360

  const committed = Math.abs(drag.dx) > width * DRAG_COMMIT_RATIO || Math.abs(drag.velocity) > 0.6

  if (committed) {
    plate.classList.remove('is-dragging')
    stepCover(drag.dx < 0 ? 1 : -1)
    return
  }

  plate.classList.remove('is-dragging')
  spring(drag.dx, 0, drag.velocity, value => paintCoverDrag(plate, value), () => {
    plate.style.removeProperty('--cover-drag-x')
    plate.style.removeProperty('--cover-drag-r')
    plate.style.removeProperty('--cover-drag-s')
  })
}

const COVER_INTERVAL = 9000
const coverHovered = ref(false)
const coverQuiet = ref(false)
const coverAutoPaused = ref(false)
const autoAdvance = computed(() => featuredPhotos.value.length > 1 && !reducedMotion())
const coverRunId = ref(0)
let coverTimer: number | undefined
let quietTimer: number | undefined

function clearCoverTimer() {
  if (coverTimer !== undefined) window.clearTimeout(coverTimer)
  coverTimer = undefined
}

function holdCover() {
  coverQuiet.value = true
  if (quietTimer !== undefined) window.clearTimeout(quietTimer)
  quietTimer = window.setTimeout(() => { coverQuiet.value = false }, 9000)
}

function scheduleCover() {
  clearCoverTimer()
  coverRunId.value += 1
  if (!autoAdvance.value || coverAutoPaused.value || coverHovered.value || coverQuiet.value
    || viewerIndex.value !== null || !pageActive.value || document.hidden) return
  coverTimer = window.setTimeout(() => stepCover(1), COVER_INTERVAL)
}

const onCoverVisibility = () => scheduleCover()
watch(
  [coverIndex, coverHovered, coverQuiet, coverAutoPaused, () => featuredPhotos.value.length, viewerIndex, pageActive],
  scheduleCover,
  { flush: 'post' },
)
onMounted(() => document.addEventListener('visibilitychange', onCoverVisibility))
onBeforeUnmount(() => {
  clearCoverTimer()
  if (quietTimer !== undefined) window.clearTimeout(quietTimer)
  document.removeEventListener('visibilitychange', onCoverVisibility)
})

let glareFrame = 0
let glareX = 0
let glareY = 0

function trackCoverPoint(event: PointerEvent) {
  if (moveCoverDrag(event)) return
  if (event.pointerType === 'touch') return
  const element = featuredElement.value
  if (!element) return
  const rect = element.getBoundingClientRect()
  glareX = event.clientX - rect.left
  glareY = event.clientY - rect.top
  if (glareFrame) return
  glareFrame = requestAnimationFrame(() => {
    glareFrame = 0
    element.style.setProperty('--cover-glare-x', `${glareX}px`)
    element.style.setProperty('--cover-glare-y', `${glareY}px`)
    const rx = (glareX / rect.width - .5) * 2
    const ry = (glareY / rect.height - .5) * 2
    element.style.setProperty('--cover-par-x', `${(-rx * 8).toFixed(2)}px`)
    element.style.setProperty('--cover-par-y', `${(-ry * 6).toFixed(2)}px`)
  })
}

function resetCoverPoint() {
  const element = featuredElement.value
  if (!element) return
  element.style.setProperty('--cover-par-x', '0px')
  element.style.setProperty('--cover-par-y', '0px')
}

function onCoverLeave() {
  coverHovered.value = false
  resetCoverPoint()
}

async function loadMedia() {
  if (loadingMedia) return
  loadingMedia = true
  if (!recentPhotos.value.length && !anniversaries.value.length) mediaLoading.value = true
  today.value = new Date()
  const date = today.value
  const currentCover = coverPhoto.value?.id
  try {
    const [recentResult, anniversaryResult] = await Promise.allSettled([
      fetchRecentPhotos(),
      photoApi.getOnThisDayPhotos({ limit: 10, day: date.getDate(), month: date.getMonth() + 1, year: date.getFullYear() }),
    ])
    recentError.value = recentResult.status === 'rejected'
    anniversaryError.value = anniversaryResult.status === 'rejected'
    if (recentResult.status === 'fulfilled') {
      recentPhotos.value = recentResult.value.photos
      recentImports.value = recentResult.value.byUpload
    }
    if (anniversaryResult.status === 'fulfilled') anniversaries.value = anniversaryResult.value
    missingThumbnails.value.clear()
    missingCovers.value.clear()
    coverIndex.value = Math.max(0, featuredPhotos.value.findIndex(photo => photo.id === currentCover))
  } finally {
    loadingMedia = false
    mediaLoading.value = false
  }
}

async function fetchRecentPhotos() {
  const photos = await albumService.getAllPhotos(0, 12, {
    order_by: 'photo_time',
    order_dir: 'desc',
    end_time: `${todayKey.value}T23:59:59.999`,
  })
  if (photos.length) return { photos, byUpload: false }
  const imports = await albumService.getAllPhotos(0, 12, { order_by: 'upload_time', order_dir: 'desc' })
  return { photos: imports, byUpload: imports.length > 0 }
}

const viewerImages = shallowRef<AlbumImage[]>([])
const organizeActions = ref<InstanceType<typeof PhotoOrganizeActions> | null>(null)
let viewerTrigger: HTMLElement | null = null
let viewerOrigin: HTMLElement | null = null
let viewerOriginPhotoId: string | null = null

function openPhoto(photos: Photo[], index: number, event?: MouseEvent) {
  const photo = photos[index]
  if (photo?.file_type === FileType.Video) {
    viewerOrigin = null
    openViewer(photos, index)
    return
  }
  const source = (event?.currentTarget as HTMLElement | null) ?? featuredElement.value
  viewerOrigin = source
  flyPhotoIntoViewer(source, aspectOf(photo?.width, photo?.height), () => openViewer(photos, index))
}

function handleHeroTap(event: MouseEvent) {
  if (!coverPhoto.value) return
  if (event.target instanceof Element && event.target.closest('button, a')) return
  openCover()
}

function openCover() {
  if (performance.now() < dragGuardUntil) return
  const source = featuredElement.value
  viewerOrigin = source
  flyPhotoIntoViewer(source, aspectOf(coverPhoto.value?.width, coverPhoto.value?.height), () => {
    openViewer(featuredPhotos.value, coverIndex.value)
  })
}

function openViewer(photos: Photo[], index: number) {
  viewerTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
  viewerImages.value = photos.map(mapPhotoToImage)
  viewerOriginPhotoId = photos[index]?.id ?? null
  selectViewer(index)
}

function selectViewer(index: number) {
  if (index >= 0 && index < viewerImages.value.length) viewerIndex.value = index
}

function closeViewer() {
  const current = viewerImages.value[viewerIndex.value ?? -1]
  if (current && current.id === viewerOriginPhotoId) flyPhotoBackTo(viewerOrigin, 0)
  viewerOrigin = null
  viewerOriginPhotoId = null
  viewerIndex.value = null
  const trigger = viewerTrigger
  viewerTrigger = null
  void nextTick(() => trigger?.focus({ preventScroll: true }))
}

function removeFromHome(id: string) {
  anniversaries.value = anniversaries.value.filter(photo => photo.id !== id)
  recentPhotos.value = recentPhotos.value.filter(photo => photo.id !== id)
  coverIndex.value = Math.min(coverIndex.value, Math.max(0, featuredPhotos.value.length - 1))
  void loadMedia()
}

async function removeViewerPhoto(id: string) {
  try {
    await albumService.deletePhoto(id)
    closeViewer()
    removeFromHome(id)
    ElMessage.success('已移入回收站')
  } catch {
    ElMessage.error('删除失败')
  }
}

function updateViewerPhoto(event: { id: string; filename?: string; photo_time?: string | null }) {
  viewerImages.value = viewerImages.value.map(image => image.id === event.id ? {
    ...image,
    filename: event.filename ?? image.filename,
    photoTime: event.photo_time === undefined ? image.photoTime : event.photo_time,
    hasPhotoTime: event.photo_time === undefined ? image.hasPhotoTime : Boolean(event.photo_time),
    timestamp: event.photo_time ? new Date(event.photo_time).getTime() : image.timestamp,
  } : image)
  void loadMedia()
}

const dashboardData = shallowRef<DashboardResponse | null>(null)
const overviewLoading = ref(false)
const footprintData = shallowRef<OverviewStats | null>(null)
const footprintLoading = ref(false)

async function fetchFootprint() {
  if (footprintLoading.value) return
  footprintLoading.value = true
  try {
    footprintData.value = await locationService.getOverview()
  } catch {
    // Silent fallback
  } finally {
    footprintLoading.value = false
  }
}

async function fetchOverview() {
  if (overviewLoading.value) return
  overviewLoading.value = true
  try {
    dashboardData.value = await dashboardApi.getOverview()
  } catch {
    // Silent fallback
  } finally {
    overviewLoading.value = false
  }
}

function toggleInsights() {
  insightsExpanded.value = !insightsExpanded.value
  if (insightsExpanded.value && !dashboardData.value) {
    void fetchOverview()
  }
}

let homeFetchedAt = 0
let syncedPhotosRev = -1
let syncedLocationsRev = -1
let syncedTodayKey = ''
const HOME_CACHE_TTL_MS = 60 * 1000

function refreshHomeData(force = false) {
  const now = Date.now()
  const currentToday = todayKey.value
  const currentPhotosRev = revisionStore.revisions.photos
  const currentLocationsRev = Math.max(
    revisionStore.revisions.locations,
    revisionStore.revisions.photos,
  )

  const withinFallbackTtl = revisionStore.sseConnected || (now - homeFetchedAt < HOME_CACHE_TTL_MS)
  const sameDay = syncedTodayKey === currentToday
  const photosFresh = !force && homeFetchedAt > 0 && sameDay && syncedPhotosRev === currentPhotosRev && withinFallbackTtl
  const locationsFresh = !force && homeFetchedAt > 0 && sameDay && syncedLocationsRev === currentLocationsRev && withinFallbackTtl

  if (photosFresh && locationsFresh) {
    return
  }

  homeFetchedAt = now
  syncedTodayKey = currentToday
  if (!photosFresh) {
    syncedPhotosRev = currentPhotosRev
    void loadMedia()
    void fetchOverview()
  }
  if (!locationsFresh) {
    syncedLocationsRev = currentLocationsRev
    void fetchFootprint()
  }
}

onMounted(() => {
  if (!pageActive.value) {
    pageActive.value = true
    refreshHomeData()
  }
})

onActivated(() => {
  pageActive.value = true
  refreshHomeData()
})
onDeactivated(() => { pageActive.value = false })
watch(() => uploadStore.running, (running, wasRunning) => {
  if (wasRunning && !running && uploadStore.completed) {
    homeFetchedAt = 0
    if (pageActive.value) {
      refreshHomeData(true)
    }
  }
})
</script>

