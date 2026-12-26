<template>
  <div
    ref="pageRoot"
    class="annual-report-page"
    :class="{ 'is-locked': scrollLocked, 'wall-pending': wallPending }"
    @pointermove.passive="onHeroPointer"
  >
    <!-- Entrance wall: starts playing as soon as its own lightweight payload lands.
         The rest of the report keeps building behind it. -->
    <div
      v-if="wallVisible && wall"
      ref="wallRoot"
      class="wall-intro"
      :class="{ 'is-on': wallOn, 'is-leaving': wallLeaving, 'is-settled': wallSettled, 'is-ready': wallReady }"
      :style="{ '--wall-dur': `${wallDur}s` }"
      tabindex="-1"
      role="dialog"
      aria-modal="true"
      :aria-label="`年度照片墙：从 ${wall.total} 张照片里选出的 ${wall.count} 张精选`"
      @click="closeWall"
      @wheel.passive="onWallWheel"
      @touchstart.passive="onWallTouchStart"
      @touchmove.passive="onWallTouchMove"
    >
      <div class="wall-backdrop" aria-hidden="true"></div>
      <div ref="wallStageRef" class="wall-stage" aria-hidden="true">
        <div ref="wallGridRef" class="wall-grid">
          <div
            v-for="col in wallColumns"
            :key="col.c"
            class="wall-col"
            :style="col.style"
          >
            <figure
              v-for="card in col.cards"
              :key="card.item.no"
              class="wall-card"
              :class="`r-${card.item.ratio || 'wide'}`"
              :style="card.style"
            >
              <div class="wall-photo">
                <img
                  :src="media(card.item.src)"
                  :width="card.item.width"
                  :height="card.item.height"
                  :alt="card.item.alt"
                  loading="eager"
                  decoding="async"
                  :fetchpriority="card.idx < 12 ? 'high' : undefined"
                />
              </div>
              <figcaption class="wall-cap">
                <span class="wall-cap-date">{{ card.item.dateShort }}</span>
                <span class="wall-cap-label">{{ card.item.label }}</span>
              </figcaption>
              <span class="wall-no" aria-hidden="true">{{ card.item.no || pad2(card.idx + 1) }}</span>
              <span class="wall-place" aria-hidden="true">{{ card.item.sub }}</span>
            </figure>
          </div>
        </div>
      </div>
      <div class="wall-glow" aria-hidden="true"></div>
      <div class="wall-shade" aria-hidden="true"></div>
      <div class="wall-vignette" aria-hidden="true"></div>
      <div class="wall-ui">
        <div class="wall-copy">
          <p class="wall-kicker wall-rise" style="--d: .5s">{{ wall.total }} FRAMES · {{ pad2(wall.count) }} ON THE WALL</p>
          <h2 class="wall-title">
            <span class="wall-rise" style="--d: .62s">这一年，</span>
            <span class="wall-rise" style="--d: .76s">值得<em>再看一眼</em></span>
          </h2>
          <p class="wall-sub wall-rise" style="--d: .98s">{{ wall.sub }}</p>
          <button v-if="wallReady" class="wall-enter" id="wallEnter" type="button" @click.stop="closeWall">
            <span>走进 {{ year }}</span><i aria-hidden="true">→</i>
          </button>
        </div>
        <div class="wall-bottom">
          <span class="wall-hint">{{ wallReady ? '点击任意位置 / 按任意键 进入' : '正在滚动回放这一年的精选…' }}</span>
          <span class="wall-timer" aria-hidden="true"><i></i></span>
          <span class="wall-count"><b>{{ wallCountNum }}</b> 张</span>
        </div>
      </div>
    </div>

    <!-- Loading -->
    <div v-if="(loading || storyLoading) && !story && !wallVisible" class="state-screen" role="status" aria-live="polite">
      <span class="state-spinner" aria-hidden="true"></span>
      <p class="state-kicker">DEVELOPING YOUR YEAR</p>
      <h2>{{ wallPending ? '正在整理你的年度报告…' : '正在挑选今年的照片…' }}</h2>
      <p>{{ wallPending ? '照片墙已经准备好了，报告内容马上就好' : '先从这一年的相册里挑出值得再看一眼的照片' }}</p>
    </div>

    <!-- Empty / Error -->
    <div v-else-if="!story && !wallVisible && !loading && !storyLoading" class="state-screen">
      <p class="state-kicker">TRAILSNAP ANNUAL REPORT</p>
      <h2>{{ emptyLibrary ? '相册里还没有照片' : '年度报告暂时没能加载出来' }}</h2>
      <p v-if="emptyLibrary">先上传并同步一些照片，年度报告会自动生成，不用额外设置</p>
      <p v-else>{{ errorMessage || '请检查网络后再试一次' }}</p>
      <div class="state-actions">
        <button v-if="!emptyLibrary" type="button" class="state-btn" @click="loadReport()">重新加载</button>
        <button type="button" class="state-btn ghost" @click="goHome">{{ emptyLibrary ? '去上传照片' : '返回首页' }}</button>
      </div>
    </div>

    <!-- Report -->
    <template v-else-if="story">

      <div class="grain" aria-hidden="true"></div>

      <main
        ref="playerRef"
        class="report-player"
        :data-dir="playerDir"
        @wheel="onPlayerWheel"
        @touchstart.passive="onPlayerTouchStart"
        @touchend.passive="onPlayerTouchEnd"
      >
        <!-- Hero -->
        <section class="hero player-page" :class="{ 'is-active': currentPageId === 'top', 'is-leaving': leavingPageId === 'top' }" id="top" data-header="light">
          <div class="hero-gridlines" aria-hidden="true"></div>
          <div class="hero-sun" aria-hidden="true"></div>
          <div class="hero-watermark" aria-hidden="true">{{ year }}</div>
          <div class="hero-side-note" aria-hidden="true">{{ story.hero.sideNote }}</div>
          <div class="wrap hero-inner">
            <div class="hero-copy">
              <div class="hero-kicker hero-anim">
                <span class="kicker-dot" aria-hidden="true"></span>
                <span>TrailSnap · {{ year }} 年度相册报告</span>
                <span class="kicker-en">{{ story.hero.volume }}</span>
              </div>
              <h1 class="hero-title">
                <span class="line"><span>这一年，</span></span>
                <span class="line"><span>都在<em>这里</em></span></span>
              </h1>
              <p class="hero-en hero-anim">A YEAR IN FRAMES — <i>made from your own photos.</i></p>
              <p class="hero-lede hero-anim">{{ story.hero.lede }}</p>
              <div class="hero-cta hero-anim">
                <a class="btn btn-dark" href="#overview" @click.prevent="scrollTo('overview')">
                  <span>翻开我的 {{ year }}</span>
                  <span class="btn-icon" aria-hidden="true">↓</span>
                </a>
                <button
                  class="sound-pill sound-toggle"
                  :class="{ 'is-on': audioOn }"
                  type="button"
                  :aria-pressed="audioOn"
                  aria-label="播放年度环境声"
                  @click="toggleAudio"
                >
                  <span class="play-dot" aria-hidden="true"></span>
                  <span class="sound-text">{{ audioOn ? '环境声播放中' : '播放年度环境声' }}</span>
                </button>
              </div>
              <div class="hero-meta hero-anim">
                <div><strong>{{ fmt(story.totals.photos) }}</strong><span>张照片</span></div>
                <div><strong>{{ story.totals.cities }}</strong><span>座城市</span></div>
                <div><strong>{{ fmt(story.totals.distanceKm) }}</strong><span>{{ story.totals.distanceSource === 'tickets' ? '公里 · 车票里程' : '公里' }}</span></div>
              </div>
            </div>
            <div ref="heroStage" class="hero-stage" :aria-label="`${year} 年度照片精选`">
              <span class="stage-mark sm1" aria-hidden="true"></span>
              <span class="stage-mark sm2" aria-hidden="true"></span>
              <span class="stage-mark sm3" aria-hidden="true"></span>
              <span class="stage-mark sm4" aria-hidden="true"></span>
              <div class="hero-float f-main">
                <figure class="hero-photo hero-photo-main">
                  <div class="ph-img">
                    <img
                      :src="media(story.hero.cover.src)"
                      :width="story.hero.cover.width"
                      :height="story.hero.cover.height"
                      :alt="story.hero.cover.alt"
                      fetchpriority="high"
                      decoding="async"
                    />
                  </div>
                  <figcaption class="instax-caption"><span>{{ story.hero.cover.date }}</span><span>{{ story.hero.cover.caption }}</span></figcaption>
                </figure>
              </div>
              <div class="hero-float f-sub">
                <figure class="hero-photo hero-photo-sub">
                  <div class="ph-img">
                    <img
                      :src="media(story.hero.coverSub.src)"
                      :width="story.hero.coverSub.width"
                      :height="story.hero.coverSub.height"
                      :alt="story.hero.coverSub.alt"
                      decoding="async"
                    />
                  </div>
                  <figcaption>{{ story.hero.coverSub.date }} / {{ story.hero.coverSub.caption }}</figcaption>
                </figure>
              </div>
              <div class="badge-spin" aria-hidden="true">
                <svg viewBox="0 0 120 120">
                  <defs><path id="badgeCircle" d="M60,60 m-43,0 a43,43 0 1,1 86,0 a43,43 0 1,1 -86,0" /></defs>
                  <text><textPath href="#badgeCircle" startOffset="0">{{ year }} ANNUAL REPORT · TRAILSNAP · </textPath></text>
                  <circle cx="60" cy="60" r="20" fill="#F25A2B" />
                  <path d="M60 46.5l3.9 9.6 9.6 3.9-9.6 3.9L60 73.5l-3.9-9.6-9.6-3.9 9.6-3.9z" fill="#FAF6EE" />
                </svg>
              </div>
              <span class="stage-note" aria-hidden="true">{{ story.hero.stageNote }}</span>
            </div>
          </div>
          <a class="scroll-cue" href="#overview" :aria-label="`向下滚动，开始翻阅 ${year}`" @click.prevent="scrollTo('overview')">
            <span>SCROLL TO DEVELOP</span><i aria-hidden="true"></i>
          </a>
        </section>

        <!-- 01 Overview -->
        <section class="section overview player-page" :class="{ 'is-active': currentPageId === 'overview', 'is-leaving': leavingPageId === 'overview' }" id="overview" data-header="light">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta">
                <span class="sec-no">01</span><span class="sec-line"></span>
                <span class="sec-en">The Year in Numbers</span><span class="cn">年度总览</span>
                <span class="meta-right">JAN — DEC / {{ year }}</span>
              </div>
            </header>
            <div class="overview-lead">
              <p class="lead-kicker" data-reveal v-reveal>{{ story.overview.kicker }}</p>
              <h2 class="overview-h2" data-reveal v-reveal="0.06">
                你按下了<br />
                <span class="stat-inline">
                  <span class="count" :data-count="story.overview.shutterCount">{{ fmt(story.overview.shutterCount) }}</span><span class="unit">{{ story.overview.shutterUnit }}</span>
                </span>
              </h2>
              <div class="overview-sub" data-reveal v-reveal="0.12">
                <p>{{ story.overview.subline }}</p>
                <span class="stamp-note">{{ story.overview.stamp }}</span>
              </div>
            </div>
            <div class="overview-body">
              <div class="overview-collage" data-reveal v-reveal :aria-label="`${year} 年度照片拼贴`">
                <div class="collage-sun" aria-hidden="true"></div>
                <figure
                  v-for="(c, i) in story.overview.collage"
                  :key="`${c.src}-${i}`"
                  class="collage-card"
                  :class="['c-train', 'c-blossom', 'c-night'][i] || 'c-train'"
                >
                  <span class="tape" aria-hidden="true"></span>
                  <div class="ph-img">
                    <img :src="media(c.src)" :width="c.width" :height="c.height" :alt="c.alt" loading="lazy" decoding="async" />
                  </div>
                  <figcaption>{{ c.caption }}</figcaption>
                </figure>
                <div class="collage-badge" aria-hidden="true"><span>EST.</span><strong>{{ year }}</strong><span>MEMORY ARCHIVE</span></div>
              </div>
              <div class="overview-stats">
                <div
                  v-for="(s, i) in story.overview.stats"
                  :key="s.idx"
                  class="stat-item"
                  data-reveal
                  v-reveal="i % 2 ? 0.08 : undefined"
                >
                  <div class="stat-top"><span class="stat-idx">{{ s.idx }}</span><span>{{ s.label }}</span></div>
                  <div class="stat-val">
                    <span class="count" :data-count="s.value">{{ s.display }}</span><small>{{ s.unit }}</small>
                  </div>
                  <p>{{ s.desc }}</p>
                </div>
              </div>
            </div>
          </div>
          <div class="ticker" aria-hidden="true">
            <div class="ticker-track">
              <div v-for="g in 2" :key="g" class="ticker-group">
                <span v-for="(t, i) in story.overview.ticker" :key="`${g}-${i}`" class="ticker-item">
                  <b>{{ t.value }}</b><span>{{ t.label }}</span><i>✦</i>
                </span>
              </div>
            </div>
          </div>
        </section>

        <!-- 02 Rhythm -->
        <section class="section rhythm player-page" :class="{ 'is-active': currentPageId === 'rhythm', 'is-leaving': leavingPageId === 'rhythm' }" id="rhythm" data-header="dark">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta light">
                <span class="sec-no">02</span><span class="sec-line"></span>
                <span class="sec-en">Rhythm of the Year</span><span class="cn">时间节律</span>
                <span class="meta-right">12 MONTHS / {{ fmt(story.totals.photos) }} FRAMES</span>
              </div>
            </header>
            <div class="rhythm-head">
              <h2 class="display" data-reveal v-reveal><span class="orange-text">{{ story.rhythm.peakMonthName }}</span>，<br />你拍得最多</h2>
              <div class="rhythm-aside" data-reveal v-reveal="0.1">
                <p>{{ story.rhythm.aside }}</p>
                <div class="rhythm-peak"><span>年度峰值</span><strong>{{ story.rhythm.peakLabel }}</strong></div>
              </div>
            </div>
            <div class="chart-shell" data-reveal v-reveal>
              <div class="chart-top">
                <div class="chart-label"><span>MONTHLY SHUTTER COUNT</span><span>单位：张</span></div>
                <div class="chart-readout" aria-live="polite">
                  <span class="readout-month"><b>{{ pad2(currentMonth.m) }}</b><i>月</i></span>
                  <div class="readout-copy">
                    <strong>{{ fmt(currentMonth.count) }} 张</strong>
                    <p>{{ currentMonth.note }}</p>
                  </div>
                </div>
              </div>
              <div
                ref="chartRef"
                class="chart"
                role="group"
                :aria-label="`${year} 年每月拍摄张数柱状图，左右方向键切换月份`"
                @keydown="onChartKeydown"
              >
                <button
                  v-for="(d, i) in story.months"
                  :key="d.m"
                  type="button"
                  class="bar-col"
                  :class="{ 'is-active': activeMonth === i }"
                  :style="{ '--h': barHeight(d.count), '--i': i }"
                  :aria-pressed="activeMonth === i"
                  :aria-label="`${d.m}月，拍下 ${fmt(d.count)} 张照片`"
                  @mouseenter="activeMonth = i"
                  @focus="activeMonth = i"
                  @click="activeMonth = i"
                >
                  <span class="bar-track"><span class="bar-fill"><span class="bar-value">{{ fmt(d.count) }}</span></span></span>
                  <span class="bar-month">{{ d.m }}月</span>
                </button>
              </div>
            </div>
            <div class="rhythm-insights">
              <div
                v-for="(it, i) in story.rhythm.insights"
                :key="it.top"
                class="insight"
                data-reveal
                v-reveal="i ? +(i * 0.08).toFixed(2) : undefined"
              >
                <div class="insight-top"><span>{{ it.top }}</span><b>{{ it.b }}</b></div>
                <div class="insight-val">{{ it.val }}<small>{{ it.unit }}</small></div>
                <h3>{{ it.title }}</h3>
                <p>{{ it.desc }}</p>
              </div>
            </div>
          </div>
        </section>

        <!-- 03 Time Calendar -->
        <section class="section calendar player-page" :class="{ 'is-active': currentPageId === 'calendar', 'is-leaving': leavingPageId === 'calendar' }" id="calendar" data-header="dark">
          <div class="cal-bg" aria-hidden="true">
            <img :src="media(story.photos.feature.src)" alt="" decoding="async" />
          </div>
          <div class="cal-shade" aria-hidden="true"></div>
          <div class="wrap cal-inner">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta light">
                <span class="sec-no">03</span><span class="sec-line"></span>
                <span class="sec-en">Time Calendar</span><span class="cn">时光日历</span>
                <span class="meta-right">365 DAYS / {{ story.calendar.activeDays }} LIT</span>
              </div>
            </header>
            <h2 class="display cal-title" data-reveal v-reveal>
              你点亮了时光日历上的<br /><span class="orange-text">{{ story.calendar.activeDays }}</span> 天
            </h2>
            <p class="cal-sub" data-reveal v-reveal="0.1">每一格亮起的背后，都是一次你按下快门的瞬间</p>
            <div class="cal-grid" data-reveal v-reveal="0.16" aria-label="年度拍摄日历热力图">
              <div v-for="m in calendarMonths" :key="m.m" class="cal-month">
                <div class="cal-month-head"><b>{{ pad2(m.m) }}</b><span>{{ MONTH_EN[m.m - 1] }}</span></div>
                <div class="cal-cells">
                  <i
                    v-for="(cell, ci) in m.cells"
                    :key="ci"
                    :class="{ 'is-lit': cell.lit, 'is-pad': cell.pad, 'is-best': cell.best }"
                    :style="{ '--cd': `${cell.delay}ms` }"
                  ></i>
                </div>
              </div>
            </div>
            <p class="cal-foot" data-reveal v-reveal="0.24">
              最亮的一天是 <b>{{ story.calendar.bestDay }}</b>，你拍了 <b>{{ fmt(story.calendar.bestDayCount) }}</b> 张
            </p>
          </div>
        </section>

        <!-- 04 Palette -->
        <section class="section palette player-page" :class="{ 'is-active': currentPageId === 'palette', 'is-leaving': leavingPageId === 'palette' }" id="palette" data-header="light">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta">
                <span class="sec-no">04</span><span class="sec-line"></span>
                <span class="sec-en">Color Memory</span><span class="cn">年度色彩</span>
                <span class="meta-right">{{ story.palette.metaRight }}</span>
              </div>
            </header>
            <div class="palette-head">
              <h2 class="display" data-reveal v-reveal v-html="story.palette.headlineHtml"></h2>
              <div class="palette-aside" data-reveal v-reveal="0.1">
                <p>{{ story.palette.aside }}</p>
                <div class="temp-chip">
                  <span>{{ story.palette.tempChip.label }}</span>
                  <strong>{{ story.palette.tempChip.value }}</strong>
                  <i>{{ story.palette.tempChip.note }}</i>
                </div>
              </div>
            </div>
            <div class="swatch-wrap" data-reveal v-reveal>
              <div class="swatch-top"><span>THE {{ year }} PALETTE</span><span>点击色块，读取这一年的情绪</span></div>
              <div class="swatches" role="group" aria-label="年度色彩色板，点击查看颜色故事">
                <button
                  v-for="(c, i) in story.palette.colors"
                  :key="c.key"
                  type="button"
                  class="swatch"
                  :class="{ 'is-active': activeColorKey === c.key }"
                  :style="{ '--c': c.hex, '--fg': c.fg }"
                  :aria-pressed="activeColorKey === c.key"
                  @click="activeColorKey = c.key"
                >
                  <span class="swatch-idx">{{ pad2(i + 1) }}</span><span class="swatch-name">{{ c.name }}</span>
                  <span class="swatch-bottom"><span class="swatch-pct">{{ c.pct }}<small>%</small></span><span class="swatch-hex">{{ c.hex }}</span></span>
                </button>
              </div>
              <div v-if="activeColor" :key="activeColor.key" class="color-story" aria-live="polite">
                <div class="story-code"><span>{{ activeColor.hex }}</span><small>{{ activeColor.en }}</small></div>
                <div class="story-main">
                  <h3>{{ activeColor.name }}</h3>
                  <p>{{ activeColor.text }}</p>
                </div>
                <div class="story-meta"><span>MOST SEEN IN</span><strong>{{ activeColor.where }}</strong></div>
              </div>
            </div>
            <blockquote class="palette-quote" data-reveal v-reveal>“你常拍什么，<br />相册就长什么样”</blockquote>
          </div>
        </section>

        <!-- 05 Cities -->
        <section class="section cities player-page" :class="{ 'is-active': currentPageId === 'cities', 'is-leaving': leavingPageId === 'cities' }" id="cities" data-header="dark">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta light">
                <span class="sec-no">05</span><span class="sec-line"></span>
                <span class="sec-en">City Constellation</span><span class="cn">城市漫游</span>
                <span class="meta-right">{{ story.cities.metaRight }}</span>
              </div>
            </header>
            <div class="cities-head">
              <h2 class="display" data-reveal v-reveal v-html="story.cities.headlineHtml"></h2>
              <p data-reveal v-reveal="0.1">{{ story.cities.intro }}</p>
            </div>
            <div class="city-layout">
              <div class="map-panel" data-reveal v-reveal>
                <div class="map-top">
                  <span>YOUR {{ year }} TRAIL / {{ cityView === 'map' ? '城市星图' : cityView === 'train' ? '年度列车' : '城市拍立得' }}</span>
                  <div class="view-switch" role="tablist" aria-label="切换城市视图">
                    <button type="button" role="tab" :aria-selected="cityView === 'map'" :class="{ 'is-on': cityView === 'map' }" @click="cityView = 'map'">星图</button>
                    <button type="button" role="tab" :aria-selected="cityView === 'train'" :class="{ 'is-on': cityView === 'train' }" @click="cityView = 'train'">列车</button>
                    <button type="button" role="tab" :aria-selected="cityView === 'polaroid'" :class="{ 'is-on': cityView === 'polaroid' }" @click="cityView = 'polaroid'">拍立得</button>
                  </div>
                </div>
                <div v-if="cityView === 'map'" class="map-wrap">
                  <svg
                    ref="mapSvgRef"
                    class="map-svg"
                    viewBox="0 0 1000 620"
                    preserveAspectRatio="none"
                    role="img"
                    :aria-label="`${year} 年走过的 ${story.cities.list.length} 座城市路线示意图`"
                  >
                    <defs>
                      <pattern id="mapDots" width="22" height="22" patternUnits="userSpaceOnUse">
                        <circle cx="1.5" cy="1.5" r="1" fill="rgba(246,238,223,0.11)" />
                      </pattern>
                      <linearGradient id="routeGrad" gradientUnits="userSpaceOnUse" x1="120" y1="120" x2="900" y2="500">
                        <stop offset="0" stop-color="#F6EEDF" stop-opacity="0.2" />
                        <stop offset="0.45" stop-color="#FF7A45" />
                        <stop offset="1" stop-color="#F2C36B" />
                      </linearGradient>
                    </defs>
                    <rect width="1000" height="620" fill="url(#mapDots)" />
                    <g class="graticule">
                      <line x1="0" y1="124" x2="1000" y2="124" /><line x1="0" y1="248" x2="1000" y2="248" />
                      <line x1="0" y1="372" x2="1000" y2="372" /><line x1="0" y1="496" x2="1000" y2="496" />
                      <line x1="200" y1="0" x2="200" y2="620" /><line x1="400" y1="0" x2="400" y2="620" />
                      <line x1="600" y1="0" x2="600" y2="620" /><line x1="800" y1="0" x2="800" y2="620" />
                    </g>
                    <text class="map-mark" x="42" y="150">CHINA</text>
                    <text class="map-coord" x="47" y="180">{{ story.cities.mapLabel }}</text>
                    <text class="map-coord" x="956" y="590" text-anchor="end">{{ story.cities.mapCoord }}</text>
                    <template v-if="routePath">
                      <path class="route-glow" :d="routePath" />
                      <path id="routeLine" class="route-line" :d="routePath" />
                    </template>
                  </svg>
                  <div class="map-nodes">
                    <button
                      v-for="c in story.cities.list"
                      :key="c.id"
                      type="button"
                      class="map-node"
                      :class="{ 'is-major': c.major, 'is-active': activeCityId === c.id, 'is-passing': c.passing }"
                      :style="{ left: `${(c.x / 1000) * 100}%`, top: `${(c.y / 620) * 100}%` }"
                      :aria-label="`${c.name}，拍下 ${fmt(c.photos)} 张照片`"
                      :aria-pressed="activeCityId === c.id"
                      @click="selectCity(c.id)"
                    >
                      <i class="node-ring" aria-hidden="true"></i><i class="node-dot" aria-hidden="true"></i>
                      <span class="node-label" :class="`pos-${c.pos}`" :style="{ '--lx': `${c.lx || 0}px`, '--ly': `${c.ly || 0}px` }">{{ c.name }}</span>
                    </button>
                  </div>
                </div>
                <div v-if="cityView === 'map'" class="map-legend">
                  <span><i class="legend-dot" aria-hidden="true"></i>你拍下的城市</span>
                  <span><i class="legend-line" aria-hidden="true"></i>{{ year }} 城市轨迹</span>
                  <span>{{ story.cities.legendText }}</span>
                </div>
                <div v-else-if="cityView === 'train'" class="train-wrap">
                  <div class="train-col">
                    <div class="train-head"><span>TIMETABLE / 到站时刻</span><b>{{ stations.length }} 站</b></div>
                    <ol class="train-line" :aria-label="`${year} 年按首次到达时间排序的城市`">
                      <li v-for="(c, i) in stations" :key="c.id" class="station" :class="{ 'is-passing': c.passing, 'is-active': activeCityId === c.id }">
                        <span class="station-dot" aria-hidden="true"></span>
                        <button type="button" class="station-body" :aria-pressed="activeCityId === c.id" @click="selectCity(c.id)">
                          <span class="station-no" aria-hidden="true">{{ pad2(i + 1) }}</span>
                          <span class="station-date">{{ c.firstDate }}</span>
                          <span class="station-name"><strong>{{ c.name }}</strong><em v-if="c.passing">路过</em></span>
                          <span class="station-meta">{{ fmt(c.photos) }} 张 · {{ c.days }} 天</span>
                        </button>
                      </li>
                    </ol>
                  </div>
                  <div v-if="story.cities.tickets.length" class="ticket-roll">
                    <div class="ticket-roll-head"><span>TICKETS / 年度车票</span><b>{{ story.cities.tickets.length }} 张</b></div>
                    <div class="ticket-roll-track" tabindex="0" aria-label="年度火车票票根，可上下滚动">
                      <div v-for="(t, i) in story.cities.tickets" :key="`${t.date}-${t.code}-${i}`" class="stub">
                        <span class="stub-date">{{ t.date }}</span>
                        <strong class="stub-route">{{ t.from }}<i aria-hidden="true">→</i>{{ t.to }}</strong>
                        <span class="stub-code">{{ t.code || '—' }}</span>
                        <span class="stub-km">{{ fmt(t.km) }} km</span>
                      </div>
                    </div>
                  </div>
                  <p v-else class="train-empty">这一年还没有车票记录，星图里的路线按城市位置连成</p>
                  <p class="train-next">最好的风景，在下一站</p>
                </div>
                <div v-else-if="cityView === 'polaroid'" class="polaroid-wrap">
                  <div class="polaroid-scatter" :aria-label="`${year} 年去过的城市拍立得`">
                    <figure
                      v-for="(c, i) in polaroidCities"
                      :key="c.id"
                      class="polaroid"
                      :style="{ '--rot': `${polaroidRot(i)}deg`, '--i': i }"
                    >
                      <div class="polaroid-img">
                        <img :src="media(c.cover!.src)" :width="c.cover!.width" :height="c.cover!.height" :alt="c.cover!.alt" loading="lazy" decoding="async" />
                      </div>
                      <figcaption>
                        <strong>{{ c.name }}</strong>
                        <span>{{ c.firstDate || '这一年' }} · {{ fmt(c.photos) }} 张</span>
                      </figcaption>
                    </figure>
                  </div>
                  <p class="polaroid-foot">{{ year }} 存档了更多的大好河山，{{ year + 1 }} 要去看更广阔的世界</p>
                </div>
                <div ref="cityChipsRef" class="city-chips" aria-label="选择城市">
                  <button
                    v-for="c in story.cities.list"
                    :key="c.id"
                    type="button"
                    class="city-chip"
                    :class="{ 'is-active': activeCityId === c.id }"
                    :aria-pressed="activeCityId === c.id"
                    :data-city="c.id"
                    @click="selectCity(c.id)"
                  >{{ c.name }}</button>
                </div>
              </div>
              <aside v-if="activeCity" ref="cityDetailRef" class="city-detail" data-reveal v-reveal="0.12" aria-live="polite">
                <div class="city-detail-top">
                  <span>{{ pad2(activeCityIndex + 1) }} / {{ pad2(story.cities.list.length) }}</span>
                  <span>{{ activeCity.coord }}</span>
                </div>
                <div class="city-name-row"><h3>{{ activeCity.name }}</h3><span>{{ activeCity.en }}</span></div>
                <p class="city-note">{{ activeCity.note }}</p>
                <div class="city-stats">
                  <div><span>记录 / DAYS</span><strong>{{ fmt(activeCity.days) }} 天</strong></div>
                  <div><span>拍下 / FRAMES</span><strong>{{ fmt(activeCity.photos) }} 张</strong></div>
                  <div><span>占比 / SHARE</span><strong>{{ activeCity.share }}%</strong></div>
                </div>
                <div class="city-tags"><span v-for="t in activeCity.tags" :key="t">#{{ t }}</span></div>
                <div class="city-far">
                  <span>{{ story.cities.far.label }}</span>
                  <strong>{{ story.cities.far.value }}</strong>
                  <small>{{ story.cities.far.sub }}</small>
                </div>
              </aside>
            </div>
            <div class="city-extremes" data-reveal v-reveal>
              <div v-for="e in story.cities.extremes" :key="e.label" class="extreme">
                <span>{{ e.label }}</span><strong>{{ e.city }}</strong><small>{{ e.val }}</small>
              </div>
            </div>
          </div>
        </section>

        <!-- 06 Photo -->
        <section class="section photo player-page" :class="{ 'is-active': currentPageId === 'photo', 'is-leaving': leavingPageId === 'photo' }" id="photo" data-header="dark">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta light">
                <span class="sec-no">06</span><span class="sec-line"></span>
                <span class="sec-en">The Photo of the Year</span><span class="cn">年度照片</span>
                <span class="meta-right">{{ story.photos.metaRight }}</span>
              </div>
            </header>
            <div class="photo-head">
              <h2 class="display" data-reveal v-reveal>这几张，<br />想再给你看看</h2>
              <p data-reveal v-reveal="0.1">
                从 <strong>{{ fmt(story.totals.photos) }}</strong> 张里选了 <strong>{{ story.photos.selectedCount }}</strong> 张，不一定最完美，但很像你的 {{ year }}
              </p>
            </div>
            <div class="pick-bar" data-reveal v-reveal>
              <span>这张由算法选出，不一定最合你心意</span>
              <button type="button" class="pick-btn" @click="featurePickerOpen = true">换一张 <i aria-hidden="true">⇄</i></button>
            </div>
            <article class="feature">
              <div class="feature-frame" data-reveal v-reveal>
                <div class="feature-view">
                  <button
                    class="feature-open"
                    type="button"
                    :aria-label="`查看年度照片大图：${story.photos.feature.title}`"
                    @click="openLightbox(0)"
                  >
                    <img
                      :src="media(story.photos.feature.src)"
                      :width="story.photos.feature.width"
                      :height="story.photos.feature.height"
                      :alt="story.photos.feature.alt"
                      loading="lazy"
                      decoding="async"
                    />
                  </button>
                  <div class="view-top"><span><i aria-hidden="true"></i> {{ story.photos.feature.code }}</span><span>{{ story.photos.feature.dateFull }}</span></div>
                  <span class="view-corner vc1" aria-hidden="true"></span>
                  <span class="view-corner vc2" aria-hidden="true"></span>
                  <span class="view-corner vc3" aria-hidden="true"></span>
                  <span class="view-corner vc4" aria-hidden="true"></span>
                  <span class="zoom-hint" aria-hidden="true">
                    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="7" cy="7" r="4.4" /><path d="M10.3 10.3L14 14M7 5v4M5 7h4" /></svg>
                    查看大图
                  </span>
                </div>
                <div class="feature-caption"><span>{{ story.photos.feature.captionLeft }}</span><span>{{ story.photos.feature.captionRight }}</span></div>
              </div>
              <div class="feature-copy" data-reveal v-reveal="0.12">
                <p class="eyebrow">THE PHOTO OF THE YEAR · NO. 01</p>
                <p class="feature-date">{{ story.photos.feature.dateLine }}</p>
                <h3 v-html="story.photos.feature.titleHtml"></h3>
                <p v-if="story.photos.feature.desc && story.photos.feature.desc !== story.photos.feature.title" class="feature-desc">{{ story.photos.feature.desc }}</p>
                <div class="feature-exif"><span v-for="x in story.photos.feature.exif" :key="x">{{ x }}</span></div>
                <div class="feature-foot"><span v-for="(x, i) in story.photos.feature.foot" :key="i" v-html="x"></span></div>
                <p v-if="story.photos.feature.note" class="feature-note">— {{ story.photos.feature.note }}</p>
              </div>
            </article>
            <div v-if="story.photos.gallery.length" class="also-head" data-reveal v-reveal>
              <h3>还有 {{ story.photos.gallery.length }} 张，也舍不得删</h3>
              <span>点击查看 · 手机端可左右滑动</span>
            </div>
            <div v-if="story.photos.gallery.length" class="gallery" aria-label="其他年度入选照片">
              <div
                v-for="(g, i) in story.photos.gallery"
                :key="`${g.src}-${i}`"
                class="gallery-card"
                data-reveal
                v-reveal="i ? +(i * 0.07).toFixed(2) : undefined"
                role="button"
                tabindex="0"
                :aria-label="`查看照片：${g.title}`"
                @click="openLightbox(i + 1)"
                @keydown.enter.prevent="openLightbox(i + 1)"
                @keydown.space.prevent="openLightbox(i + 1)"
              >
                <span class="gallery-img">
                  <img :src="media(g.src)" :width="g.width" :height="g.height" :alt="g.alt" loading="lazy" decoding="async" />
                  <span class="gallery-no">{{ pad2(i + 2) }} / {{ pad2(story.photos.selectedCount) }}</span>
                  <span class="gallery-hover" aria-hidden="true"><span>VIEW FRAME</span><span>↗</span></span>
                </span>
                <span class="gallery-meta"><span>{{ g.date }}</span><span># {{ g.tag }}</span></span>
                <h4>{{ g.title }}</h4>
                <p v-if="g.desc && g.desc !== g.title">{{ g.desc }}</p>
              </div>
            </div>
          </div>
        </section>

        <!-- 07 Persona -->
        <section class="section persona player-page" :class="{ 'is-active': currentPageId === 'persona', 'is-leaving': leavingPageId === 'persona' }" id="persona" data-header="light">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta">
                <span class="sec-no">07</span><span class="sec-line"></span>
                <span class="sec-en">Your Photo Persona</span><span class="cn">影像人格</span>
                <span class="meta-right">MEMORY LAB / {{ year }}</span>
              </div>
            </header>
            <div class="persona-head">
              <h2 class="display" data-reveal v-reveal>从照片里，<br />看看你是哪种拍摄者</h2>
              <p data-reveal v-reveal="0.1">翻了翻这一年的照片，大概是这样——</p>
            </div>
            <div class="persona-ticket" data-reveal v-reveal>
              <div class="ticket-left">
                <div class="ticket-kicker"><i aria-hidden="true"></i> TRAILSNAP MEMORY LAB · {{ year }}</div>
                <p class="persona-label">你的 {{ year }} 影像人格 / YOUR PHOTO PERSONA</p>
                <h3 class="ticket-name" v-html="story.persona.nameHtml"></h3>
                <p class="ticket-en">{{ story.persona.en }}</p>
                <p class="ticket-desc">{{ story.persona.desc }}</p>
                <div class="ticket-tags"><span v-for="t in story.persona.tags" :key="t">{{ t }}</span></div>
                <div class="ticket-bottom">
                  <div class="barcode-box">
                    <div class="barcode" aria-hidden="true"></div>
                    <small>{{ story.persona.serial }} / ADMIT ONE MEMORY</small>
                  </div>
                  <div class="ticket-stamp" aria-hidden="true"><span>{{ year }}</span><strong>已冲洗</strong><span>VERIFIED</span></div>
                </div>
              </div>
              <div class="ticket-right">
                <div class="radar-wrap">
                  <svg viewBox="0 0 360 330" role="img" :aria-label="`影像人格雷达图：${story.persona.radar.map((r) => `${r.label} ${r.value}`).join('、')}`">
                    <polygon v-for="(points, i) in radar.rings" :key="`ring-${i}`" class="radar-ring" :points="points" />
                    <line v-for="(a, i) in radar.axes" :key="`axis-${i}`" class="radar-axis" :x1="a.x1" :y1="a.y1" :x2="a.x2" :y2="a.y2" />
                    <polygon class="radar-shape" :points="radar.shape" />
                    <circle v-for="(d, i) in radar.dots" :key="`dot-${i}`" class="radar-dot" :cx="d.cx" :cy="d.cy" r="4.2" />
                    <template v-for="(l, i) in radar.labels" :key="`label-${i}`">
                      <text class="radar-label" :x="l.x" :y="l.y" text-anchor="middle">{{ l.label }}</text>
                      <text class="radar-val" :x="l.x" :y="l.valY" text-anchor="middle">{{ l.value }}</text>
                    </template>
                  </svg>
                </div>
                <div class="ticket-facts">
                  <div v-for="(x, i) in story.persona.facts" :key="i"><strong>{{ x.value }}</strong><span>{{ x.label }}</span></div>
                </div>
              </div>
            </div>
            <div class="persona-foot" data-reveal v-reveal>
              <div class="persona-keywords">
                <b>年度关键词 /</b><span v-for="k in story.persona.keywords" :key="k">{{ k }}</span>
              </div>
              <p>“{{ story.persona.quote }}”</p>
              <small>{{ story.persona.disclaimer }}</small>
            </div>
          </div>
        </section>

        <!-- 07 Time Machine -->
        <section v-if="compare && compare.previous" class="section timemachine player-page" :class="{ 'is-active': currentPageId === 'timemachine', 'is-leaving': leavingPageId === 'timemachine' }" id="timemachine" data-header="light">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta">
                <span class="sec-no">08</span><span class="sec-line"></span>
                <span class="sec-en">Time Machine</span><span class="cn">时光机</span>
                <span class="meta-right">{{ compare.previousYear }} → {{ compare.year }}</span>
              </div>
            </header>
            <div class="tm-head">
              <h2 class="display" data-reveal v-reveal v-html="tmHeadline"></h2>
              <p data-reveal v-reveal="0.1">把两年放在一起看，变化比单看一年更清楚</p>
            </div>
            <div class="tm-ledger" data-reveal v-reveal>
              <div class="tm-row tm-head-row" aria-hidden="true">
                <span></span><span>{{ compare.previousYear }}</span><span></span><span>{{ compare.year }}</span><span>变化</span>
              </div>
              <div v-for="r in tmRows" :key="r.label" class="tm-row">
                <span class="tm-label">{{ r.label }}<small>{{ r.en }}</small></span>
                <span class="tm-prev">{{ r.prev }}</span>
                <span class="tm-arrow" aria-hidden="true">→</span>
                <span class="tm-cur">{{ r.cur }}</span>
                <span class="tm-delta" :class="r.tone">{{ r.delta }}</span>
              </div>
            </div>
            <div class="tm-cities">
              <div v-if="compare.newCities.length" class="tm-city-block" data-reveal v-reveal>
                <b>今年第一次去</b>
                <span v-for="c in compare.newCities" :key="c" class="tm-city new">{{ c }}</span>
              </div>
              <div v-if="compare.goneCities.length" class="tm-city-block" data-reveal v-reveal="0.08">
                <b>去年去过、今年没去</b>
                <span v-for="c in compare.goneCities" :key="c" class="tm-city gone">{{ c }}</span>
              </div>
            </div>
          </div>
        </section>

        <!-- 你和TA的2026 -->
        <section v-if="story.person" class="section person player-page" :class="{ 'is-active': currentPageId === 'person', 'is-leaving': leavingPageId === 'person' }" id="person" data-header="light">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta">
                <span class="sec-no">{{ chapterNo('person') }}</span><span class="sec-line"></span>
                <span class="sec-en">You &amp; Them</span><span class="cn">你和TA</span>
                <span class="meta-right">THE MOST SEEN / {{ year }}</span>
              </div>
            </header>
            <div class="person-layout">
              <div class="person-photo" data-reveal v-reveal>
                <div class="person-frame">
                  <img :src="media(story.person.cover.src)" :width="story.person.cover.width" :height="story.person.cover.height" :alt="story.person.cover.alt" loading="lazy" decoding="async" />
                </div>
                <div v-if="story.person.gallery.length" class="person-gallery">
                  <img v-for="(g, i) in story.person.gallery" :key="i" :src="media(g.src)" :alt="g.alt" loading="lazy" decoding="async" />
                </div>
              </div>
              <div class="person-copy">
                <p class="person-kicker" data-reveal v-reveal>你的 {{ year }} 年度镜头主角</p>
                <h2 class="display person-name" data-reveal v-reveal="0.06">{{ story.person.name }}</h2>
                <p class="person-lede" data-reveal v-reveal="0.12">{{ story.person.lede }}</p>
                <ul class="person-lines">
                  <li v-for="(l, i) in story.person.lines" :key="i" data-reveal :style="{ '--d': `${0.16 + i * 0.08}s` }" v-reveal>{{ l }}</li>
                </ul>
                <p class="person-quote" data-reveal v-reveal="0.5">“{{ story.person.quote }}”</p>
              </div>
            </div>
          </div>
        </section>

        <!-- 历年照片墙 -->
        <section v-if="timeline && timeline.yearCount >= 2" class="section years player-page" :class="{ 'is-active': currentPageId === 'years', 'is-leaving': leavingPageId === 'years' }" id="years" data-header="dark">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta light">
                <span class="sec-no">{{ chapterNo('years') }}</span><span class="sec-line"></span>
                <span class="sec-en">Through the Years</span><span class="cn">历年照片墙</span>
                <span class="meta-right">{{ timeline.yearCount }} YEARS / {{ fmt(timeline.totalPhotos) }} FRAMES</span>
              </div>
            </header>
            <div class="years-head">
              <h2 class="display" data-reveal v-reveal>每一年，<br />都挑了几张最想给你看的</h2>
              <p data-reveal v-reveal="0.1">从 {{ timelineYears[0].year }} 到 {{ timelineYears[timelineYears.length - 1].year }}，一年一行，慢慢攒成这本相册</p>
            </div>
            <div class="years-wall">
              <div v-for="(y, i) in timelineYears" :key="y.year" class="year-row" data-reveal :style="{ '--d': `${i * 0.08}s` }" v-reveal>
                <div class="year-tag" :style="{ '--yc': yearColor(i) }">
                  <b>{{ y.year }}</b>
                  <span>{{ fmt(y.photos) }} 张</span>
                </div>
                <div class="year-photos">
                  <figure v-for="(p, j) in y.topPhotos" :key="j" class="year-photo">
                    <img :src="media(p.src)" :width="p.width" :height="p.height" :alt="p.alt" loading="lazy" decoding="async" />
                  </figure>
                  <span v-if="!y.topPhotos.length" class="year-empty">这一年还没有精选</span>
                </div>
              </div>
            </div>
            <p class="years-foot" data-reveal v-reveal>这里收藏着，越来越多关于你的故事</p>
          </div>
        </section>

        <!-- 时光轴 -->
        <section v-if="timeline && timeline.yearCount >= 2" class="section timeline player-page" :class="{ 'is-active': currentPageId === 'timeline', 'is-leaving': leavingPageId === 'timeline' }" id="timeline" data-header="dark">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta light">
                <span class="sec-no">{{ chapterNo('timeline') }}</span><span class="sec-line"></span>
                <span class="sec-en">Timeline</span><span class="cn">时光轴</span>
                <span class="meta-right">{{ timeline.yearCount }} YEARS</span>
              </div>
            </header>
            <div class="timeline-head">
              <h2 class="display" data-reveal v-reveal>这些年，<br />你按下的每一次快门</h2>
              <p data-reveal v-reveal="0.1">光环越大，那一年拍得越多</p>
            </div>
            <div class="timeline-axis" data-reveal v-reveal>
              <div class="axis-line" aria-hidden="true"></div>
              <div
                v-for="(y, i) in timelineYears"
                :key="y.year"
                class="axis-node"
                :style="{ '--yc': yearColor(i), '--sz': `${ringSize(y.photos)}px`, '--i': i }"
              >
                <div class="axis-ring" aria-hidden="true"></div>
                <div class="axis-label">
                  <b>{{ y.year }}</b>
                  <strong>{{ fmt(y.photos) }}<small> 张</small></strong>
                  <span>{{ y.activeDays }} 个拍摄日 · {{ y.cities }} 座城</span>
                </div>
              </div>
            </div>
            <div class="timeline-foot" data-reveal v-reveal>
              <p class="tl-big">{{ timeline.yearCount }} 年里，我们一同走过 <span class="orange-text">{{ fmt(timeline.spanDays) }}</span> 天</p>
              <p class="tl-sub">其中有 {{ fmt(timeline.totalActiveDays) }} 天，你按下了快门</p>
            </div>
          </div>
        </section>

        <!-- 09 Outro -->
        <section class="section outro player-page" :class="{ 'is-active': currentPageId === 'outro', 'is-leaving': leavingPageId === 'outro' }" id="outro" data-header="light">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta">
                <span class="sec-no">{{ chapterNo('outro') }}</span><span class="sec-line"></span>
                <span class="sec-en">Before the Next Frame</span><span class="cn">写在最后</span>
                <span class="meta-right">TO BE CONTINUED</span>
              </div>
            </header>
            <div class="outro-copy">
              <p class="outro-kicker" data-reveal v-reveal>TO BE CONTINUED, {{ year + 1 }}</p>
              <h2 class="display" data-reveal v-reveal="0.06">{{ year }} 翻完了<br />{{ year + 1 }}，<em>接着拍</em></h2>
              <p class="outro-text" data-reveal v-reveal="0.12">
                不用特意拍得更好，也不用跑得更远，遇到想拍的按一下快门就行
              </p>
              <div class="outro-cta" data-reveal v-reveal="0.18">
                <button class="btn btn-dark" type="button" @click="openPoster">
                  <span>保存我的年度海报</span><span class="btn-icon" aria-hidden="true">↓</span>
                </button>
                <button class="btn btn-outline" type="button" @click="replayStory">
                  <span>再看一遍</span><span class="btn-icon" aria-hidden="true">↺</span>
                </button>
              </div>
              <p class="outro-sign" data-reveal v-reveal="0.24">—— TrailSnap · {{ year }} 年度报告</p>
            </div>
            <div class="closing-strip" :aria-label="`写给 ${year + 1} 的六个小愿望`">
              <div class="strip-track">
                <div v-for="(s, i) in story.outro.strip" :key="s.zh" class="strip-frame" :class="`f${i + 1}`">
                  <span class="frame-no">{{ pad2(i + 1) }}</span>
                  <span class="frame-icon">
                    <svg viewBox="0 0 36 36" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" v-html="OUTRO_ICONS[i % OUTRO_ICONS.length]"></svg>
                  </span>
                  <strong>{{ s.zh }}</strong><small>{{ s.en }}</small>
                </div>
              </div>
            </div>
            <p class="strip-caption" data-reveal v-reveal>THE NEXT ROLL IS YOURS · {{ year + 1 }}</p>
          </div>
          <div class="outro-horizon" aria-hidden="true"><div class="outro-sun"></div></div>
          <footer class="site-foot">
            <div class="wrap foot-inner">
              <a class="foot-brand" href="#top" aria-label="TrailSnap，回到顶部" @click.prevent="scrollTo('top')">
                <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10" fill="none" stroke="currentColor" stroke-width="1.6" /><path d="M2 12a10 10 0 0 1 20 0Z" fill="currentColor" /><circle cx="17.4" cy="7.6" r="1.15" fill="currentColor" /></svg>
                TrailSnap
              </a>
              <span class="foot-note">{{ story.outro.footNote }}</span>
              <a class="foot-top" href="#top" @click.prevent="scrollTo('top')">BACK TO TOP ↑</a>
            </div>
          </footer>
        </section>
      </main>

      <!-- Chapter player dock -->
      <div class="player-dock" role="toolbar" aria-label="年度报告播放控制">
        <button class="dock-btn" type="button" aria-label="上一页" :disabled="currentPageIndex === 0" @click="prevPage">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 3 5 8l5 5" /></svg>
        </button>
        <button class="dock-btn dock-play" type="button" :aria-label="playerPlaying ? '暂停自动播放' : '继续自动播放'" @click="togglePlay">
          <svg v-if="playerPlaying" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><rect x="4" y="3.4" width="2.6" height="9.2" rx="1" /><rect x="9.4" y="3.4" width="2.6" height="9.2" rx="1" /></svg>
          <svg v-else viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M5 3.2v9.6L13 8z" /></svg>
        </button>
        <button class="dock-btn" type="button" aria-label="下一页" :disabled="currentPageIndex === pages.length - 1" @click="nextPage">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 3 5 5-5 5" /></svg>
        </button>
        <div class="dock-dots" aria-label="章节">
          <button
            v-for="(p, i) in pages"
            :key="p.id"
            type="button"
            class="dock-dot"
            :class="{ 'is-active': i === currentPageIndex }"
            :aria-label="`第 ${i + 1} 页 ${p.label}`"
            :aria-current="i === currentPageIndex ? 'page' : undefined"
            @click="goToPage(i)"
          ><i></i><span class="dock-tip">{{ p.no }} {{ p.label }}</span></button>
        </div>
        <span class="dock-count"><b>{{ pad2(currentPageIndex + 1) }}</b> / {{ pad2(pages.length) }}</span>
        <span class="dock-progress" aria-hidden="true"><i :key="currentPageId" :class="{ 'is-paused': !playerPlaying, 'is-idle': currentDwell === 0 }" :style="{ '--dwell': `${currentDwell}ms` }"></i></span>
        <button
          class="dock-btn dock-sound sound-toggle"
          :class="{ 'is-on': audioOn }"
          type="button"
          :aria-pressed="audioOn"
          aria-label="开关年度环境声"
          @click="toggleAudio"
        >
          <span class="eq" aria-hidden="true"><i></i><i></i><i></i></span>
        </button>
        <button class="dock-btn dock-poster" type="button" aria-label="保存年度海报" @click="openPoster">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 2v8M4.8 7l3.2 3.2L11.2 7M2.5 13h11" /></svg>
        </button>
      </div>

      <!-- Lightbox -->
      <div
        class="lightbox"
        :class="{ 'is-open': lightboxOpen }"
        :aria-hidden="!lightboxOpen"
        role="dialog"
        aria-modal="true"
        aria-label="照片查看器"
        @click="onLightboxBackdrop"
        @touchstart.passive="onLightboxTouchStart"
        @touchend.passive="onLightboxTouchEnd"
      >
        <div class="lb-top">
          <span class="lb-index"><b>{{ pad2(lightboxIndex + 1) }}</b> / {{ pad2(allPhotos.length) }}</span>
          <button ref="lbCloseRef" class="lb-close" type="button" aria-label="关闭照片查看器" @click="closeLightbox">×</button>
        </div>
        <div class="lb-inner">
          <button class="lb-nav lb-prev" type="button" aria-label="上一张照片" @click="stepLightbox(-1)">←</button>
          <div class="lb-stage">
            <img v-if="currentLightbox" :src="media(currentLightbox.src)" :alt="currentLightbox.alt || currentLightbox.title" />
          </div>
          <div v-if="currentLightbox" class="lb-caption">
            <div class="lb-meta">{{ currentLightbox.meta }}</div>
            <h3>{{ currentLightbox.title }}</h3>
            <p v-if="currentLightbox.desc && currentLightbox.desc !== currentLightbox.title">{{ currentLightbox.desc }}</p>
          </div>
          <button class="lb-nav lb-next" type="button" aria-label="下一张照片" @click="stepLightbox(1)">→</button>
        </div>
      </div>

      <!-- Feature picker: overrule the algorithm -->
      <div
        class="picker-modal"
        :class="{ 'is-open': featurePickerOpen }"
        :aria-hidden="!featurePickerOpen"
        role="dialog"
        aria-modal="true"
        aria-label="换一张年度照片"
        @click.self="featurePickerOpen = false"
      >
        <div class="picker-dialog">
          <div class="picker-top">
            <div>
              <p class="picker-kicker">CONTACT SHEET / 候选底片</p>
              <h3>换一张年度照片</h3>
            </div>
            <button class="picker-close" type="button" aria-label="关闭候选照片" @click="featurePickerOpen = false">×</button>
          </div>
          <p class="picker-sub">算法挑了 {{ story.photos.candidates.length }} 张候选，点一张把它定为年度照片；选择会记在这台设备上</p>
          <div class="picker-sheet">
            <button
              v-for="c in story.photos.candidates"
              :key="c.id"
              type="button"
              class="picker-cell"
              :class="{ 'is-current': story.photos.feature.id === c.id }"
              :aria-pressed="story.photos.feature.id === c.id"
              @click="pickFeature(c.id)"
            >
              <span class="picker-img"><img :src="media(c.src)" :alt="c.alt" loading="lazy" decoding="async" /></span>
              <span class="picker-meta"><b>{{ c.title }}</b><small>{{ c.dateDot }}</small></span>
              <span v-if="story.photos.feature.id === c.id" class="picker-badge">当前</span>
            </button>
          </div>
          <div class="picker-foot">
            <button type="button" class="picker-reset" @click="resetFeature">恢复自动选择</button>
            <span>不满意？明年再拍一张更好的</span>
          </div>
        </div>
      </div>

      <!-- Poster studio -->
      <div
        ref="posterModalRef"
        class="poster-modal"
        :class="{ 'is-open': posterOpen }"
        :aria-hidden="!posterOpen"
        role="dialog"
        aria-modal="true"
        aria-labelledby="posterTitle"
        @click.self="closePoster"
      >
        <div class="poster-dialog">
          <button ref="posterCloseRef" class="poster-close" type="button" aria-label="关闭年度海报弹窗" @click="closePoster">×</button>
          <div class="poster-preview">
            <canvas id="posterCanvas" ref="posterCanvasRef" :width="posterSize.w" :height="posterSize.h" role="img" aria-label="TrailSnap 年度海报预览"></canvas>
            <span v-if="posterBusy" class="poster-loading">正在冲洗海报…</span>
          </div>
          <div class="poster-copy">
            <p class="poster-kicker">YOUR {{ year }} POSTER / 年度海报</p>
            <h3 id="posterTitle" v-html="posterTitleHtml"></h3>
            <p>{{ posterBlurb }}</p>
            <div class="poster-styles" role="tablist" aria-label="选择海报风格" @keydown="onPosterStylesKeydown">
              <button
                v-for="s in posterStyleList"
                :key="s.id"
                class="poster-style"
                :class="{ 'is-active': posterStyle === s.id }"
                type="button"
                role="tab"
                :aria-selected="posterStyle === s.id"
                @click="setPosterStyle(s.id)"
              >
                <span class="ps-thumb" :style="{ aspectRatio: s.ratio }"><canvas class="poster-thumb" :data-thumb="s.id" aria-hidden="true"></canvas></span>
                <span class="ps-name">{{ s.name }}</span>
              </button>
            </div>
            <div class="poster-actions">
              <button class="btn-poster primary" type="button" @click="downloadPoster">
                <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 2v8M4.8 7l3.2 3.2L11.2 7M2.5 13h11" /></svg>
                保存图片
              </button>
              <button class="btn-poster ghost" type="button" @click="copyPosterText">
                <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5.5" y="5.5" width="8" height="8" rx="1.4" /><path d="M10.5 5.5v-2a1.4 1.4 0 0 0-1.4-1.4H4a1.4 1.4 0 0 0-1.4 1.4v5.1A1.4 1.4 0 0 0 4 9.9h1.5" /></svg>
                复制文案
              </button>
            </div>
            <p class="poster-tip">{{ posterStyleList.length }} 种风格 · {{ posterSize.w }} × {{ posterSize.h }} PNG · 保存后可分享至朋友圈 / 小红书</p>
          </div>
        </div>
      </div>

      <div class="toast" :class="{ 'is-on': toastOn }" role="status" aria-live="polite">{{ toastText }}</div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch, type Directive } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import {
  getAnnualStory,
  getAnnualStoryCompare,
  getAnnualStoryPhotoBase64,
  getAnnualStoryTimeline,
  getAnnualStoryWall,
  getAnnualStoryYears,
} from '@/api/annualReport';
import type { AnnualStoryCompare, AnnualStoryData, AnnualStoryTimeline, AnnualStoryWallPayload } from '@/types/annualStory';
import { toServerUrl } from '@/config/server';
import {
  POSTER_STYLES,
  renderAnnualStoryPoster,
  type PosterStyleId,
  type PosterImageLoader,
} from '@/utils/annualStoryPoster';

const route = useRoute();
const router = useRouter();

const reduceMotion =
  typeof window !== 'undefined' &&
  !!window.matchMedia &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches;

const fmt = (n: number) => Number(n).toLocaleString('en-US');
const pad2 = (n: number) => String(n).padStart(2, '0');
const media = (src?: string) => (src ? toServerUrl(src) : '');

const OUTRO_ICONS = [
  '<circle cx="18" cy="18" r="13"/><path d="M13.2 22.8l9.6-9.6M15 13.2h7.8V21"/>',
  '<circle cx="18" cy="18" r="6"/><path d="M18 5v3.5M18 27.5V31M5 18h3.5M27.5 18H31M8.8 8.8l2.5 2.5M24.7 24.7l2.5 2.5M27.2 8.8l-2.5 2.5M11.3 24.7l-2.5 2.5"/>',
  '<path d="M6.5 9.5h16v10h-8.2l-4.3 3.6v-3.6H6.5z"/><path d="M22.5 14h3.5a3.5 3.5 0 0 1 3.5 3.5v3a3.5 3.5 0 0 1-3.5 3.5h-1v3l-3.5-3h-4"/>',
  '<path d="M8.5 13.5h14v7.5a5 5 0 0 1-5 5h-4a5 5 0 0 1-5-5zM22.5 15.5h2a3.2 3.2 0 0 1 0 6.4h-2M8 30.5h17M12.5 6.5v3.5M17.5 6v4"/>',
  '<path d="M4.5 18S9.5 9.5 18 9.5 31.5 18 31.5 18 26.5 26.5 18 26.5 4.5 18 4.5 18z"/><circle cx="18" cy="18" r="4"/>',
  '<path d="M18 4.5l3.4 10.1L31.5 18l-10.1 3.4L18 31.5l-3.4-10.1L4.5 18l10.1-3.4z"/>',
];

const chapters = computed(() => {
  const base: { id: string; label: string }[] = [
    { id: 'overview', label: '年度总览' },
    { id: 'rhythm', label: '时间节律' },
    { id: 'calendar', label: '时光日历' },
    { id: 'palette', label: '年度色彩' },
    { id: 'cities', label: '城市漫游' },
    { id: 'photo', label: '年度照片' },
    { id: 'persona', label: '影像人格' },
  ];
  if (compare.value?.previous) base.push({ id: 'timemachine', label: '时光机' });
  if (story.value?.person) base.push({ id: 'person', label: '你和TA' });
  if (timeline.value && timeline.value.yearCount >= 2) {
    base.push({ id: 'years', label: '历年照片墙' });
    base.push({ id: 'timeline', label: '时光轴' });
  }
  base.push({ id: 'outro', label: '写在最后' });
  return base.map((c, i) => ({ ...c, no: pad2(i + 1) }));
});
const chapterNo = (id: string) => chapters.value.find((c) => c.id === id)?.no || '';

const pageRoot = ref<HTMLElement | null>(null);
const heroStage = ref<HTMLElement | null>(null);
const chartRef = ref<HTMLElement | null>(null);
const mapSvgRef = ref<SVGSVGElement | null>(null);
const cityChipsRef = ref<HTMLElement | null>(null);
const cityDetailRef = ref<HTMLElement | null>(null);

const loading = ref(true);
const storyLoading = ref(false);
const story = ref<AnnualStoryData | null>(null);
const wallPreview = ref<AnnualStoryWallPayload | null>(null);
const reportYear = ref<number | null>(null);
const years = ref<number[]>([]);
const errorMessage = ref('');
const emptyLibrary = ref(false);
const year = computed(() => story.value?.meta.year || reportYear.value || new Date().getFullYear());
const wall = computed(() => wallPreview.value?.wall || story.value?.wall || null);
const compare = ref<AnnualStoryCompare | null>(null);
const timeline = ref<AnnualStoryTimeline | null>(null);
const cityView = ref<'map' | 'train' | 'polaroid'>('map');
const featurePickerOpen = ref(false);
let autoFeature: AnnualStoryData['photos']['feature'] | null = null;
let autoLightboxHead: AnnualStoryData['photos']['lightbox'][number] | null = null;

const featureStoreKey = (y: number) => `ts-annual-feature-${y}`;
const stations = computed(() => {
  const list = story.value?.cities.list || [];
  return list
    .filter((c) => c.id !== 'unknown' && c.firstDate)
    .slice()
    .sort((a, b) => a.firstDate.localeCompare(b.firstDate));
});
const scrollLocked = computed(() => wallLocked.value || lightboxOpen.value || posterOpen.value || featurePickerOpen.value);

const loadReport = async (requestedYear?: number) => {
  loading.value = true;
  storyLoading.value = false;
  errorMessage.value = '';
  emptyLibrary.value = false;
  story.value = null;
  wallPreview.value = null;
  reportYear.value = null;
  wallVisible.value = false;
  wallReady.value = false;
  wallLocked.value = false;
  wallPending.value = false;
  wallDone.value = false;
  lightboxOpen.value = false;
  posterOpen.value = false;
  compare.value = null;
  timeline.value = null;
  playerStarted = false;
  currentPageId.value = 'top';
  playerPlaying.value = true;
  stopPlayerTimer();
  resetWallTimers();
  try {
    const info = await getAnnualStoryYears();
    years.value = info.years || [];
    if (!years.value.length) {
      emptyLibrary.value = true;
      loading.value = false;
      return;
    }
    const queryYear = Number(route.query.year) || undefined;
    const wanted = requestedYear ?? queryYear;
    const target = wanted && years.value.includes(wanted) ? wanted : (info.latestYear ?? years.value[0]);
    reportYear.value = target;

    // Fire both together: the wall payload is tiny and paints first, while the
    // full story keeps building on the server behind it.
    storyLoading.value = true;
    const storyTask = getAnnualStory(target);
    const wallTask = getAnnualStoryWall(target).catch(() => null);

    storyTask
      .then((data) => {
        if (reportYear.value !== target) return;
        if (!data) {
          if (!wallPreview.value) errorMessage.value = '这一年的照片还不太够，暂时生成不了年度报告';
          return;
        }
        story.value = data;
        autoFeature = data.photos.feature;
        autoLightboxHead = data.photos.lightbox[0] || null;
        const saved = localStorage.getItem(featureStoreKey(target));
        if (saved) {
          const cand = (data.photos.candidates || []).find((c) => c.id === saved);
          if (cand) installFeature(data, cand);
        }
        applyStoryLocals(data);
        getAnnualStoryCompare(target)
          .then((c) => { if (story.value?.meta.year === target) compare.value = c; })
          .catch(() => undefined);
        getAnnualStoryTimeline()
          .then((t) => { if (story.value?.meta.year === target) timeline.value = t; })
          .catch(() => undefined);
        if (!wallPreview.value && data.wall?.items?.length) {
          // Wall endpoint unavailable: fall back to the wall embedded in the full report.
          wallPreview.value = { year: target, wall: data.wall };
          nextTick(() => startWallIntro());
        }
        nextTick(() => {
          measureMapRoute();
          maybeStartPlayer();
        });
      })
      .catch((err) => {
        console.error('[annual-report] load failed', err);
        if (!wallPreview.value) {
          errorMessage.value =
            err?.response?.status === 404
              ? '这一年的照片还不太够，暂时生成不了年度报告'
              : '网络好像断了一下，请稍后再试';
        }
      })
      .finally(() => {
        storyLoading.value = false;
        loading.value = false;
      });

    const wallRes = await wallTask;
    if (
      wallRes?.wall?.items?.length &&
      reportYear.value === target &&
      !wallPreview.value &&
      !wallVisible.value &&
      !wallDone.value
    ) {
      wallPreview.value = wallRes;
      loading.value = false;
      await nextTick();
      // Make sure the wall photos are decoded before the curtain goes up.
      await preloadWallImages(wallRes.wall.items);
      if (reportYear.value !== target || wallVisible.value || wallDone.value) return;
      startWallIntro();
    }
  } catch (err: any) {
    console.error('[annual-report] load failed', err);
    errorMessage.value = '网络好像断了一下，请稍后再试';
    loading.value = false;
  }
};

const applyStoryLocals = (data: AnnualStoryData) => {
  activeMonth.value = Math.min(Math.max(0, data.rhythm.peakIdx), Math.max(0, data.months.length - 1));
  activeColorKey.value = data.palette.colors[0]?.key || '';
  activeCityId.value = data.cities.defaultId || data.cities.list[0]?.id || '';
  cityView.value = 'map';
  featurePickerOpen.value = false;
  lightboxIndex.value = 0;
  posterStyle.value = 'classic';
  posterDrawn.value = false;
  posterThumbsDone.value = false;
  posterImageCache.clear();
  pageRoot.value?.scrollTo({ top: 0, behavior: 'auto' });
};

const installFeature = (data: AnnualStoryData, cand: AnnualStoryData['photos']['feature']) => {
  data.photos.feature = cand;
  data.photos.lightbox = [
    { src: cand.src, alt: cand.alt, title: cand.title, desc: cand.desc, meta: cand.dateLine },
    ...data.photos.lightbox.slice(1),
  ];
};
const pickFeature = (id: string) => {
  const st = story.value;
  if (!st) return;
  const cand = (st.photos.candidates || []).find((c) => c.id === id);
  if (!cand) return;
  installFeature(st, cand);
  localStorage.setItem(featureStoreKey(st.meta.year), id);
  featurePickerOpen.value = false;
  posterDrawn.value = false;
  posterThumbsDone.value = false;
  posterImageCache.clear();
  showToast('已换为这张年度照片');
};
const resetFeature = () => {
  const st = story.value;
  if (!st || !autoFeature) return;
  installFeature(st, autoFeature);
  if (autoLightboxHead) st.photos.lightbox[0] = autoLightboxHead;
  localStorage.removeItem(featureStoreKey(st.meta.year));
  featurePickerOpen.value = false;
  posterDrawn.value = false;
  posterThumbsDone.value = false;
  posterImageCache.clear();
  showToast('已恢复自动选择');
};

const goHome = () => {
  router.push('/').catch(() => undefined);
};

const retry = () => loadReport();

/* ============================== Wall entrance ============================== */
const WALL_ROTS = [-2.4, 1.8, -1.2, 2.6, -1.8, 2.2, -2.8, 1.4, -1.6, 2.4, -2.1, 1.2, -2.6, 1.9, -1.4, 2.8, -1.9, 2.1, -2.2, 1.5, -2.5, 1.7];

const wallVisible = ref(false);
const wallOn = ref(false);
const wallLeaving = ref(false);
const wallSettled = ref(false);
const wallLocked = ref(false);
const wallPending = ref(false);
const wallDone = ref(false);
const wallReady = ref(false);
const wallDur = ref(6.2);
const wallColCount = ref(3);
const wallCountNum = ref('00');
const wallRoot = ref<HTMLElement | null>(null);
const wallStageRef = ref<HTMLElement | null>(null);
const wallGridRef = ref<HTMLElement | null>(null);

let wallScrollRaf = 0;
let wallLeaveTimer = 0;
let wallCountRaf = 0;
let wallRaf1 = 0;
let wallRaf2 = 0;
let wallTouchY = 0;

const preloadWallImages = (items: AnnualStoryData['wall']['items']) =>
  new Promise<void>((resolve) => {
    if (typeof window === 'undefined' || !items.length) {
      resolve();
      return;
    }
    let left = items.length;
    let settled = false;
    let timer = 0;
    const finish = () => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      resolve();
    };
    timer = window.setTimeout(finish, 2800);
    items.forEach((it) => {
      const img = new Image();
      const tick = () => {
        left -= 1;
        if (left <= 0) finish();
      };
      img.onload = tick;
      img.onerror = tick;
      img.src = media(it.src);
    });
  });

const computeWallCols = () => {
  if (typeof window === 'undefined') return 3;
  if (window.innerWidth > 1280) return 7;
  if (window.innerWidth > 1024) return 6;
  if (window.innerWidth > 720) return 4;
  return 3;
};

const wallColumns = computed(() => {
  const w = wall.value;
  if (!w) return [];
  const items = w.items || [];
  const n = wallColCount.value || 3;
  if (!items.length || !n) return [];
  return Array.from({ length: n }, (_, c) => {
    const cards: {
      item: AnnualStoryData['wall']['items'][number];
      idx: number;
      row: number;
      style: Record<string, string>;
    }[] = [];
    for (let i = c; i < items.length; i += n) {
      const row = cards.length;
      const rot = WALL_ROTS[i % WALL_ROTS.length] * 1.4;
      cards.push({
        item: items[i],
        idx: i,
        row,
        style: {
          '--r': `${rot}deg`,
          '--r0': `${(rot * 3.4).toFixed(1)}deg`,
          '--ro': `${(rot * -0.45).toFixed(1)}deg`,
          '--oy': `${-(6 + (i % 3) * 3)}px`,
          '--o': `${150 + Math.min(row, 8) * 85 + c * 32}ms`,
          '--fx': `${(row % 2 ? -1 : 1) * (34 + (i % 3) * 16)}px`,
          '--fy': `${92 + (i % 4) * 18}px`,
        },
      });
    }
    return { c, style: {}, cards };
  });
});

const resetWallTimers = () => {
  cancelAnimationFrame(wallScrollRaf);
  wallScrollRaf = 0;
  window.clearTimeout(wallLeaveTimer);
  cancelAnimationFrame(wallCountRaf);
  cancelAnimationFrame(wallRaf1);
  cancelAnimationFrame(wallRaf2);
};

const wallStopScroll = () => {
  cancelAnimationFrame(wallScrollRaf);
  wallScrollRaf = 0;
};

/** Continuous upward replay of the whole wall; when the last frame lands we wait for the visitor. */
const startWallScroll = () => {
  wallStopScroll();
  const grid = wallGridRef.value;
  const stage = wallStageRef.value;
  if (!grid || !stage) {
    wallSettled.value = true;
    wallReady.value = true;
    return;
  }
  const max = Math.max(0, grid.scrollHeight - stage.clientHeight);
  const delay = reduceMotion ? 0 : 1700;
  // Floor speed keeps small walls leisurely; cap total replay at ~46s so a 100-frame wall never drags.
  const baseSpeed = window.innerWidth > 720 ? 62 : 50;
  const speed = Math.max(baseSpeed, max / 46);
  wallDur.value = Math.max(1, max / speed + delay / 1000);
  if (max <= 0 || reduceMotion) {
    grid.style.transform = `translate3d(0, ${-max}px, 0)`;
    wallSettled.value = true;
    wallReady.value = true;
    return;
  }
  const t0 = performance.now();
  const step = (now: number) => {
    if (wallDone.value || !wallVisible.value) return;
    const t = Math.max(0, (now - t0 - delay) / 1000);
    const y = Math.min(max, t * speed);
    grid.style.transform = `translate3d(0, ${(-y).toFixed(1)}px, 0)`;
    if (y >= max) {
      wallSettled.value = true;
      wallReady.value = true;
      return;
    }
    wallScrollRaf = requestAnimationFrame(step);
  };
  wallScrollRaf = requestAnimationFrame(step);
};

const runWallCount = () => {
  const target = wall.value?.count || 0;
  if (reduceMotion) {
    wallCountNum.value = pad2(target);
    return;
  }
  const t0 = performance.now();
  const dur = 1700;
  const step = (now: number) => {
    const k = Math.min(1, (now - t0) / dur);
    const eased = 1 - Math.pow(1 - k, 3);
    wallCountNum.value = pad2(Math.round(target * eased));
    if (k < 1) wallCountRaf = requestAnimationFrame(step);
  };
  wallCountRaf = requestAnimationFrame(step);
};

const startWallIntro = () => {
  const w = wall.value;
  if (!w) return;
  resetWallTimers();
  wallDone.value = false;
  wallOn.value = false;
  wallReady.value = false;
  wallLeaving.value = false;
  wallSettled.value = false;
  wallCountNum.value = '00';
  if (wallGridRef.value) {
    wallGridRef.value.style.transition = '';
    wallGridRef.value.style.transform = '';
  }
  wallVisible.value = Array.isArray(w.items) && w.items.length > 0;
  if (!wallVisible.value) {
    wallPending.value = false;
    return;
  }
  wallColCount.value = computeWallCols();
  wallDur.value = 6.2;
  wallLocked.value = true;
  wallPending.value = true;
  pageRoot.value?.scrollTo({ top: 0, behavior: 'auto' });
  runWallCount();
  wallRaf1 = requestAnimationFrame(() => {
    wallRaf2 = requestAnimationFrame(() => {
      if (wallDone.value || !wallVisible.value) return;
      wallOn.value = true;
      try {
        wallRoot.value?.focus({ preventScroll: true });
      } catch {
        /* ignore focus errors on older browsers */
      }
      startWallScroll();
    });
  });
};

const closeWall = () => {
  if (wallDone.value || !wallVisible.value || !wallReady.value) return;
  wallDone.value = true;
  resetWallTimers();
  wallLeaving.value = true;
  wallLocked.value = false;
  wallPending.value = false;
  if (wallGridRef.value && !reduceMotion) {
    wallGridRef.value.style.transition = 'transform 1s cubic-bezier(.76,0,.2,1)';
    wallGridRef.value.style.transform = 'translate3d(0, -6vh, 0) scale(1.05)';
  }
  wallLeaveTimer = window.setTimeout(() => {
    wallVisible.value = false;
    wallLeaving.value = false;
    wallOn.value = false;
  }, reduceMotion ? 30 : 1080);
};

const onWallWheel = (e: WheelEvent) => {
  if (Math.abs(e.deltaY) > 2 || Math.abs(e.deltaX) > 2) closeWall();
};
const onWallTouchStart = (e: TouchEvent) => {
  wallTouchY = e.touches && e.touches[0] ? e.touches[0].clientY : 0;
};
const onWallTouchMove = (e: TouchEvent) => {
  const y = e.touches && e.touches[0] ? e.touches[0].clientY : wallTouchY;
  if (Math.abs(y - wallTouchY) > 10) closeWall();
};

/* ============================ Chapter player ============================== */
const MONTH_EN = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
const playerRef = ref<HTMLElement | null>(null);
const currentPageId = ref('top');
const leavingPageId = ref<string | null>(null);
const playerDir = ref<'next' | 'prev'>('next');
const playerPlaying = ref(true);
let leaveTimer = 0;
let playerTimer = 0;
let playerStarted = false;
let wheelLockUntil = 0;

const pages = computed(() => [{ id: 'top', no: '00', label: '封面' }, ...chapters.value]);
const currentPageIndex = computed(() => {
  const i = pages.value.findIndex((p) => p.id === currentPageId.value);
  return i < 0 ? 0 : i;
});
const PAGE_DWELL: Record<string, number> = {
  top: 6500,
  overview: 9000,
  rhythm: 9000,
  calendar: 9500,
  palette: 9000,
  cities: 14000,
  photo: 12000,
  persona: 10000,
  timemachine: 10000,
  person: 11000,
  years: 12000,
  timeline: 10000,
  outro: 0,
};
const currentDwell = computed(() => PAGE_DWELL[currentPageId.value] ?? 9000);

const calendarMonths = computed(() => {
  const cal = story.value?.calendar;
  const y = story.value?.meta.year || reportYear.value || new Date().getFullYear();
  const lit = new Set(cal?.days || []);
  return Array.from({ length: 12 }, (_, mi) => {
    const m = mi + 1;
    const daysIn = new Date(y, m, 0).getDate();
    const pad = (new Date(y, mi, 1).getDay() + 6) % 7;
    const cells: { lit: boolean; pad: boolean; best: boolean; delay: number }[] = [];
    for (let i = 0; i < pad; i += 1) cells.push({ lit: false, pad: true, best: false, delay: 0 });
    for (let d = 1; d <= daysIn; d += 1) {
      const dot = `${pad2(m)}.${pad2(d)}`;
      cells.push({ lit: lit.has(`${y}-${pad2(m)}-${pad2(d)}`), pad: false, best: cal?.bestDay === dot, delay: mi * 55 + d * 7 });
    }
    return { m, cells };
  });
});

const activePageEl = () => playerRef.value?.querySelector<HTMLElement>(`#${currentPageId.value}`) || null;
const pageScrollable = (el: HTMLElement) => {
  const oy = getComputedStyle(el).overflowY;
  return (oy === 'auto' || oy === 'scroll') && el.scrollHeight > el.clientHeight + 4;
};

/* ---- Viewport fit: every chapter renders whole on one screen, no inner scrollbar.
   The page box is enlarged by 1/scale and then scaled back down, so backgrounds
   still bleed edge-to-edge while all content fits the viewport at any size. ---- */
const fitPage = (el: HTMLElement) => {
  if (!el.isConnected) return;
  const measure = () => {
    const cs = getComputedStyle(el);
    let need = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
    for (const child of Array.from(el.children)) {
      const ccs = getComputedStyle(child);
      if (ccs.position === 'absolute' || ccs.position === 'fixed') continue;
      need += (child as HTMLElement).offsetHeight + parseFloat(ccs.marginTop) + parseFloat(ccs.marginBottom);
    }
    return need;
  };
  let s = parseFloat(el.style.getPropertyValue('--fit')) || 1;
  const availOf = () => el.clientHeight;
  for (let i = 0; i < 12; i++) {
    el.style.setProperty('--fit', s.toFixed(4));
    const need = measure();
    if (!need || !availOf()) break;
    const ratio = availOf() / need;
    // damped step: content height also changes with the box width, so a plain
    // ratio update can oscillate around the fixed point on short screens
    const ns = Math.min(1, s * (1 + 0.65 * (ratio - 1)));
    if (Math.abs(ns - s) < 0.0006) { s = ns; break; }
    s = ns;
  }
  // guarantee: whatever the loop ended on, step down until the content fits
  for (let i = 0; i < 6; i++) {
    el.style.setProperty('--fit', Math.max(0.3, s).toFixed(4));
    const need = measure();
    const avail = availOf();
    if (!need || !avail || need <= avail + 1) break;
    s *= Math.max(0.7, (avail / need) * 0.99);
  }
  el.style.setProperty('--fit', Math.max(0.3, s).toFixed(4));
};
const fitAllPages = () => {
  playerRef.value?.querySelectorAll<HTMLElement>('.player-page').forEach(fitPage);
};
let fitTimer = 0;
const scheduleFit = () => {
  window.clearTimeout(fitTimer);
  fitTimer = window.setTimeout(() => nextTick(fitAllPages), 90);
};

const revealPage = (id: string) => {
  const sec = playerRef.value?.querySelector<HTMLElement>(`#${id}`);
  if (!sec) return;
  sec.scrollTop = 0;
  sec.querySelectorAll<HTMLElement>('[data-reveal]').forEach((el) => {
    el.classList.add('is-in', 'is-inview');
    el.querySelectorAll<HTMLElement>('.count').forEach(animateCounter);
  });
};

const stopPlayerTimer = () => {
  window.clearTimeout(playerTimer);
  playerTimer = 0;
};
const schedulePlayer = () => {
  stopPlayerTimer();
  if (!playerStarted || !playerPlaying.value || scrollLocked.value || wallVisible.value) return;
  const dwell = currentDwell.value;
  if (!dwell) {
    playerPlaying.value = false;
    return;
  }
  playerTimer = window.setTimeout(() => {
    const list = pages.value;
    const idx = currentPageIndex.value;
    if (idx < list.length - 1) goToPage(list[idx + 1].id, 'next', true);
    else playerPlaying.value = false;
  }, dwell);
};
const goToPage = (target: number | string, dir?: 'next' | 'prev', auto = false) => {
  const list = pages.value;
  const idx = typeof target === 'number' ? target : list.findIndex((p) => p.id === target);
  if (idx < 0 || idx >= list.length) return;
  const id = list[idx].id;
  if (id === currentPageId.value) {
    if (playerStarted) schedulePlayer();
    return;
  }
  const prevId = currentPageId.value;
  playerDir.value = dir || (idx > currentPageIndex.value ? 'next' : 'prev');
  // keep the outgoing page on stage for the turn animation, then let it settle hidden
  leavingPageId.value = prevId;
  window.clearTimeout(leaveTimer);
  leaveTimer = window.setTimeout(() => {
    if (leavingPageId.value === prevId) leavingPageId.value = null;
  }, 860);
  currentPageId.value = id;
  if (!auto) playerPlaying.value = false;
  nextTick(() => {
    revealPage(id);
    const secEl = playerRef.value?.querySelector<HTMLElement>(`#${id}`);
    if (secEl) fitPage(secEl);
    if (id === 'cities') measureMapRoute();
    schedulePlayer();
  });
};
const nextPage = () => goToPage(currentPageIndex.value + 1, 'next');
const prevPage = () => goToPage(currentPageIndex.value - 1, 'prev');
const togglePlay = () => {
  if (playerPlaying.value) {
    playerPlaying.value = false;
    stopPlayerTimer();
    return;
  }
  playerPlaying.value = true;
  if (currentPageId.value === 'outro') {
    goToPage(0, 'next', true);
    return;
  }
  schedulePlayer();
};
const maybeStartPlayer = () => {
  if (playerStarted || !story.value || wallVisible.value) return;
  playerStarted = true;
  playerPlaying.value = true;
  currentPageId.value = 'top';
  nextTick(() => {
    revealPage('top');
    schedulePlayer();
  });
};
watch(wallVisible, (v) => {
  if (!v) maybeStartPlayer();
});

const onPlayerWheel = (e: WheelEvent) => {
  if (!playerStarted || scrollLocked.value || wallVisible.value) return;
  const page = activePageEl();
  if (!page || Math.abs(e.deltaY) < 12) return;
  const down = e.deltaY > 0;
  const canInner = pageScrollable(page) && (down
    ? page.scrollTop + page.clientHeight < page.scrollHeight - 4
    : page.scrollTop > 4);
  if (canInner) return;
  e.preventDefault();
  const now = Date.now();
  if (now < wheelLockUntil) return;
  wheelLockUntil = now + 950;
  if (down) nextPage();
  else prevPage();
};
let touchStartY = 0;
let touchStartScroll = 0;
const onPlayerTouchStart = (e: TouchEvent) => {
  touchStartY = e.touches[0]?.clientY || 0;
  touchStartScroll = activePageEl()?.scrollTop || 0;
};
const onPlayerTouchEnd = (e: TouchEvent) => {
  if (!playerStarted || scrollLocked.value || wallVisible.value) return;
  const dy = (e.changedTouches[0]?.clientY || 0) - touchStartY;
  if (Math.abs(dy) < 64) return;
  const page = activePageEl();
  if (!page) return;
  if (dy < 0) {
    if (pageScrollable(page) && touchStartScroll + page.clientHeight < page.scrollHeight - 4) return;
    nextPage();
  } else {
    if (pageScrollable(page) && touchStartScroll > 4) return;
    prevPage();
  }
};

let heroTx = 0;
let heroTy = 0;
let heroRaf = 0;
const kickHero = () => {
  if (heroRaf || reduceMotion) return;
  heroRaf = requestAnimationFrame(() => {
    heroRaf = 0;
    if (!heroStage.value) return;
    heroStage.value.style.setProperty('--px', heroTx.toFixed(3));
    heroStage.value.style.setProperty('--py', heroTy.toFixed(3));
  });
};
const onHeroPointer = (e: PointerEvent) => {
  if (reduceMotion || e.pointerType !== 'mouse') return;
  heroTx = (e.clientX / window.innerWidth - 0.5) * 2;
  heroTy = (e.clientY / window.innerHeight - 0.5) * 2;
  kickHero();
};

const scrollTo = (id: string) => goToPage(id);
const replayStory = () => {
  playerPlaying.value = true;
  goToPage(0, 'prev', true);
};

const measureMapRoute = () => {
  nextTick(() => {
    const svg = mapSvgRef.value;
    const line = svg?.querySelector<SVGPathElement>('#routeLine');
    if (!svg || !line) return;
    const getLength = (line as SVGPathElement & { getTotalLength?: () => number }).getTotalLength;
    if (typeof getLength === 'function') {
      try {
        svg.style.setProperty('--len', String(Math.ceil(getLength.call(line))));
      } catch {
        /* jsdom / older engines */
      }
    }
  });
};

/* ================================ Reveal =================================== */
const animateCounter = (el: HTMLElement) => {
  if (el.dataset.countDone === '1') return;
  el.dataset.countDone = '1';
  const target = Number(el.dataset.count);
  if (!Number.isFinite(target)) return;
  if (reduceMotion) {
    el.textContent = fmt(target);
    return;
  }
  const dur = 1500;
  let start: number | null = null;
  const tick = (now: number) => {
    if (start === null) start = now;
    const p = Math.min((now - start) / dur, 1);
    const eased = 1 - Math.pow(1 - p, 3);
    el.textContent = fmt(Math.round(target * eased));
    if (p < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
};

/* Pages are stacked in the player viewport, so reveals fire on page activation
   (revealPage) instead of an IntersectionObserver. */
const vReveal: Directive<HTMLElement, number | string | undefined> = {
  mounted(el, binding) {
    if (binding.value !== undefined && binding.value !== '') {
      el.style.setProperty('--d', typeof binding.value === 'number' ? `${binding.value}s` : String(binding.value));
    }
    if (reduceMotion) {
      el.classList.add('is-in', 'is-inview');
      el.querySelectorAll<HTMLElement>('.count').forEach(animateCounter);
    }
  },
};

/* ================================ Chart ==================================== */
const activeMonth = ref(0);
const currentMonth = computed(
  () => story.value?.months[activeMonth.value] || { m: activeMonth.value + 1, count: 0, note: '' },
);
const barHeight = (count: number) => {
  const max = story.value?.rhythm.max || Math.max(1, ...(story.value?.months || []).map((m) => m.count));
  return `${Math.min(96, (count / max) * 100).toFixed(2)}%`;
};
const onChartKeydown = (e: KeyboardEvent) => {
  if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
  e.preventDefault();
  const total = story.value?.months.length || 12;
  const next = (activeMonth.value + (e.key === 'ArrowRight' ? 1 : -1) + total) % total;
  activeMonth.value = next;
  chartRef.value?.querySelectorAll<HTMLElement>('.bar-col')[next]?.focus();
};

/* ================================ Palette ================================== */
const activeColorKey = ref('');
const activeColor = computed(() => {
  const colors = story.value?.palette.colors || [];
  return colors.find((c) => c.key === activeColorKey.value) || colors[0];
});

/* ================================= Cities ================================== */
const activeCityId = ref('');
const activeCity = computed(() => {
  const list = story.value?.cities.list || [];
  return list.find((c) => c.id === activeCityId.value) || list[0];
});
const activeCityIndex = computed(() => {
  const list = story.value?.cities.list || [];
  return Math.max(0, list.findIndex((c) => c.id === activeCity.value?.id));
});
const routePath = computed(() => {
  const data = story.value?.cities;
  if (!data) return '';
  const byId = new Map(data.list.map((c) => [c.id, c]));
  const pts = data.route.map((id) => byId.get(id)).filter(Boolean) as AnnualStoryData['cities']['list'];
  if (!pts.length) return '';
  let d = `M ${pts[0].x} ${pts[0].y}`;
  for (let i = 1; i < pts.length; i++) {
    const p = pts[i - 1];
    const q = pts[i];
    const dx = q.x - p.x;
    const dy = q.y - p.y;
    const len = Math.hypot(dx, dy) || 1;
    const mx = (p.x + q.x) / 2;
    const my = (p.y + q.y) / 2;
    const bend = Math.min(46, len * 0.22) * (i % 2 === 0 ? 1 : -1) * 0.72;
    const cx = mx - (dy / len) * bend;
    const cy = my + (dx / len) * bend;
    d += ` Q ${cx.toFixed(1)} ${cy.toFixed(1)} ${q.x} ${q.y}`;
  }
  return d;
});
const selectCity = (id: string) => {
  const data = story.value?.cities;
  if (!data) return;
  if (!data.list.some((c) => c.id === id)) return;
  activeCityId.value = id;
  nextTick(() => {
    const chips = cityChipsRef.value;
    if (chips) {
      const chip = Array.from(chips.querySelectorAll<HTMLElement>('.city-chip')).find(
        (el) => el.dataset.city === id,
      );
      if (chip && chips.scrollWidth > chips.clientWidth + 2) {
        chips.scrollTo({
          left: chip.offsetLeft - chips.clientWidth / 2 + chip.offsetWidth / 2,
          behavior: reduceMotion ? 'auto' : 'smooth',
        });
      }
    }
    if (cityDetailRef.value?.animate && !reduceMotion) {
      cityDetailRef.value.animate(
        [
          { opacity: 0.42, transform: 'translateY(5px)' },
          { opacity: 1, transform: 'translateY(0)' },
        ],
        { duration: 280, easing: 'cubic-bezier(.22,.75,.22,1)' },
      );
    }
  });
};

/* ============================== Polaroid wall ============================== */
const polaroidCities = computed(() => {
  const list = story.value?.cities.list || [];
  return list
    .filter((c) => c.cover && c.id !== 'unknown')
    .slice()
    .sort((a, b) => (a.firstDate || '').localeCompare(b.firstDate || ''));
});
const polaroidRot = (i: number) => [-3.2, 2.4, -1.6, 3.0, -2.2, 1.8, -2.8, 2.0][i % 8];

/* ================================ Timeline ================================= */
const timelineYears = computed(() => timeline.value?.years || []);
const timelineMax = computed(() => Math.max(1, ...timelineYears.value.map((y) => y.photos)));
const YEAR_COLORS = ['#F25A2B', '#E9B45C', '#4D6854', '#173C52', '#9DB9C8', '#FF7A45', '#8FA9BA', '#F2C36B'];
const yearColor = (i: number) => YEAR_COLORS[i % YEAR_COLORS.length];
const ringSize = (photos: number) => Math.round(34 + Math.sqrt(photos / timelineMax.value) * 64);

/* ================================= Radar =================================== */
const radar = computed(() => {
  const data = story.value?.persona.radar || [];
  const n = data.length;
  const cx = 180;
  const cy = 165;
  const R = 104;
  if (!n) return { rings: [], axes: [], shape: '', dots: [], labels: [] };
  const angle = (i: number) => ((-90 + (i * 360) / n) * Math.PI) / 180;
  const pt = (i: number, r: number): [number, number] => [
    cx + Math.cos(angle(i)) * r,
    cy + Math.sin(angle(i)) * r,
  ];
  const ring = (k: number) =>
    data
      .map((_, i) => pt(i, R * k).map((v) => v.toFixed(1)).join(','))
      .join(' ');
  const shape = data
    .map((d, i) => pt(i, (R * d.value) / 100).map((v) => v.toFixed(1)).join(','))
    .join(' ');
  const axes = data.map((_, i) => {
    const p = pt(i, R);
    return { x1: cx, y1: cy, x2: p[0].toFixed(1), y2: p[1].toFixed(1) };
  });
  const dots = data.map((d, i) => {
    const p = pt(i, (R * d.value) / 100);
    return { cx: p[0].toFixed(1), cy: p[1].toFixed(1) };
  });
  const labels = data.map((d, i) => {
    const p = pt(i, R * 1.31);
    const ly = p[1] + 4 - (i === 0 ? 6 : 0);
    return {
      x: p[0].toFixed(1),
      y: ly.toFixed(1),
      valY: (ly + 16).toFixed(1),
      label: d.label,
      value: d.value,
    };
  });
  return { rings: [0.25, 0.5, 0.75, 1].map(ring), axes, shape, dots, labels };
});

/* =============================== Lightbox ================================== */
const lightboxOpen = ref(false);
const lightboxIndex = ref(0);
const lbCloseRef = ref<HTMLButtonElement | null>(null);
const allPhotos = computed(() => story.value?.photos.lightbox || []);
const currentLightbox = computed(() => allPhotos.value[lightboxIndex.value]);
let lbTouchX: number | null = null;

const openLightbox = (index: number) => {
  if (!allPhotos.value.length) return;
  lightboxIndex.value = Math.max(0, Math.min(index, allPhotos.value.length - 1));
  lightboxOpen.value = true;
  nextTick(() => lbCloseRef.value?.focus());
};
const closeLightbox = () => {
  lightboxOpen.value = false;
};
const stepLightbox = (dir: number) => {
  const total = allPhotos.value.length;
  if (!total) return;
  lightboxIndex.value = (lightboxIndex.value + dir + total) % total;
};
const onLightboxBackdrop = (e: MouseEvent) => {
  const target = e.target as HTMLElement | null;
  if (!target) return;
  if (target.classList.contains('lb-inner') || target.classList.contains('lb-stage') || target.classList.contains('lightbox')) {
    closeLightbox();
  }
};
const onLightboxTouchStart = (e: TouchEvent) => {
  lbTouchX = e.touches && e.touches[0] ? e.touches[0].clientX : null;
};
const onLightboxTouchEnd = (e: TouchEvent) => {
  if (lbTouchX === null) return;
  const dx = (e.changedTouches && e.changedTouches[0] ? e.changedTouches[0].clientX : lbTouchX) - lbTouchX;
  lbTouchX = null;
  if (Math.abs(dx) > 44) stepLightbox(dx < 0 ? 1 : -1);
};

/* ================================= Toast =================================== */
const toastOn = ref(false);
const toastText = ref('');
let toastTimer = 0;
const showToast = (msg: string) => {
  toastText.value = msg;
  toastOn.value = true;
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => {
    toastOn.value = false;
  }, 2600);
};

/* ============================== Poster studio ============================== */
const posterOpen = ref(false);
const posterStyle = ref<PosterStyleId>('classic');
const posterDrawn = ref(false);
const posterThumbsDone = ref(false);
const posterBusy = ref(false);
const posterCanvasRef = ref<HTMLCanvasElement | null>(null);
const posterModalRef = ref<HTMLElement | null>(null);
const posterCloseRef = ref<HTMLButtonElement | null>(null);
const posterStyleList = (Object.keys(POSTER_STYLES) as PosterStyleId[]).map((id) => ({
  id,
  ...POSTER_STYLES[id],
}));
const posterTitleHtml = computed(() => POSTER_STYLES[posterStyle.value].title(year.value));
const posterBlurb = computed(() => POSTER_STYLES[posterStyle.value].blurb);
const posterSize = computed(() => {
  const meta = POSTER_STYLES[posterStyle.value];
  return { w: meta.w || 1080, h: meta.h || 1440 };
});

/* ============================== Time machine =============================== */
const MONTH_CN = ['一月', '二月', '三月', '四月', '五月', '六月', '七月', '八月', '九月', '十月', '十一月', '十二月'];
const tmRows = computed(() => {
  const c = compare.value;
  if (!c || !c.previous) return [];
  const cur = c.current;
  const prev = c.previous;
  const row = (label: string, en: string, p: number, q: number, unit = '') => {
    const d = q - p;
    const tone = d > 0 ? 'up' : d < 0 ? 'down' : 'flat';
    const delta = d === 0 ? '持平' : `${d > 0 ? '+' : '−'}${fmt(Math.abs(d))}${unit}`;
    return { label, en, prev: fmt(p), cur: fmt(q), delta, tone };
  };
  return [
    row('照片', 'FRAMES', prev.photos, cur.photos),
    row('有坐标的城市', 'CITIES', prev.cities, cur.cities),
    row('拍摄日', 'DAYS', prev.activeDays, cur.activeDays),
    row('车票里程', 'KM', prev.distanceKm, cur.distanceKm),
    {
      label: '最忙的月份', en: 'PEAK MONTH',
      prev: prev.peakMonth ? MONTH_CN[prev.peakMonth - 1] : '—',
      cur: cur.peakMonth ? MONTH_CN[cur.peakMonth - 1] : '—',
      delta: prev.peakMonth === cur.peakMonth ? '没变' : '换了',
      tone: 'flat',
    },
  ];
});
const tmHeadline = computed(() => {
  const c = compare.value;
  if (!c || !c.previous) return '';
  const d = c.current.photos - c.previous.photos;
  const cities = c.current.cities - c.previous.cities;
  if (cities > 0) return `和 ${c.previousYear} 比，<br />你多去了 <em>${cities}</em> 座城市`;
  if (d > 0) return `和 ${c.previousYear} 比，<br />你多拍了 <em>${fmt(d)}</em> 张`;
  if (d < 0) return `和 ${c.previousYear} 比，<br />快门少了，<em>日子没少</em>`;
  return `和 ${c.previousYear} 比，<br />节奏差不多，<em>人不一样了</em>`;
});

const posterImageCache = new Map<string, Promise<HTMLImageElement | null>>();
const loadPosterImage: PosterImageLoader = (src: string) => {
  if (!src) return Promise.resolve(null);
  const cached = posterImageCache.get(src);
  if (cached) return cached;
  const promise = (async () => {
    let url = src;
    const m = src.match(/\/api\/medias\/([^/]+)\/([^/]+)\/thumbnail/);
    if (m) {
      const dataUrl = await getAnnualStoryPhotoBase64(m[1], m[2], 'medium');
      if (dataUrl) url = dataUrl;
    }
    return await new Promise<HTMLImageElement | null>((resolve) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      if (!url.startsWith('data:')) img.crossOrigin = 'anonymous';
      img.src = url;
    });
  })();
  posterImageCache.set(src, promise);
  return promise;
};

let posterSeq = 0;
let mainDraw: Promise<void> = Promise.resolve();
let posterLastFocus: HTMLElement | null = null;

const drawPoster = async (styleId: PosterStyleId) => {
  const canvas = posterCanvasRef.value;
  const st = story.value;
  if (!canvas || !st) return;
  const seq = ++posterSeq;
  // Let Vue apply the bound canvas width/height first; setting them clears the bitmap.
  await nextTick();
  await renderAnnualStoryPoster(canvas, styleId, st, loadPosterImage);
  if (seq !== posterSeq) return;
};

const kickPoster = (styleId: PosterStyleId) => {
  posterDrawn.value = true;
  posterBusy.value = true;
  mainDraw = drawPoster(styleId)
    .catch(() => undefined)
    .finally(() => {
      if (posterStyle.value === styleId) posterBusy.value = false;
    });
};

const selectPosterStyle = (id: PosterStyleId, redraw: boolean) => {
  const next = POSTER_STYLES[id] ? id : 'classic';
  posterStyle.value = next;
  if (redraw) kickPoster(next);
};

const drawPosterThumbs = async () => {
  if (posterThumbsDone.value || !story.value || !posterModalRef.value) return;
  posterThumbsDone.value = true;
  try {
    const canvases = Array.from(posterModalRef.value.querySelectorAll<HTMLCanvasElement>('.poster-thumb'));
    for (const canvas of canvases) {
      const id = canvas.dataset.thumb as PosterStyleId;
      if (POSTER_STYLES[id]) {
        await renderAnnualStoryPoster(canvas, id, story.value, loadPosterImage, 1 / 3);
      }
    }
  } catch (err) {
    posterThumbsDone.value = false;
    console.warn('[annual-report] poster thumbnails failed', err);
  }
};

const openPoster = async () => {
  if (!story.value) return;
  posterLastFocus = document.activeElement as HTMLElement | null;
  posterOpen.value = true;
  await nextTick();
  if (document.fonts && document.fonts.ready) {
    try {
      await document.fonts.ready;
    } catch {
      /* ignore */
    }
  }
  selectPosterStyle(posterStyle.value, false);
  if (!posterDrawn.value) kickPoster(posterStyle.value);
  if (!posterThumbsDone.value) void drawPosterThumbs();
  nextTick(() => posterCloseRef.value?.focus());
};

const closePoster = () => {
  posterOpen.value = false;
  posterBusy.value = false;
  if (posterLastFocus && typeof posterLastFocus.focus === 'function') {
    posterLastFocus.focus();
  }
};

const setPosterStyle = (id: PosterStyleId) => {
  if (posterStyle.value === id) return;
  selectPosterStyle(id, true);
};

const onPosterStylesKeydown = (e: KeyboardEvent) => {
  if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
  const ids = Object.keys(POSTER_STYLES) as PosterStyleId[];
  const index = ids.indexOf(posterStyle.value);
  const next = ids[(index + (e.key === 'ArrowRight' ? 1 : ids.length - 1)) % ids.length];
  e.preventDefault();
  selectPosterStyle(next, true);
  nextTick(() => {
    posterModalRef.value
      ?.querySelector<HTMLButtonElement>(`.poster-style [data-thumb="${next}"]`)
      ?.closest('button')
      ?.focus();
  });
};

const downloadPoster = async () => {
  const canvas = posterCanvasRef.value;
  if (!canvas) return;
  if (!posterDrawn.value) kickPoster(posterStyle.value);
  try {
    await mainDraw;
  } catch {
    /* draw errors are reported via toast below */
  }
  const styleName = POSTER_STYLES[posterStyle.value]?.name || '年度海报';
  const filename = `TrailSnap-${year.value}-${styleName}.png`;
  const save = (url: string, revoke: boolean) => {
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    if (revoke) window.setTimeout(() => URL.revokeObjectURL(url), 1500);
    showToast('海报已保存到本地');
  };
  try {
    if (canvas.toBlob) {
      canvas.toBlob((blob) => {
        if (blob) save(URL.createObjectURL(blob), true);
        else {
          try {
            save(canvas.toDataURL('image/png'), false);
          } catch {
            showToast('海报生成失败，请稍后再试');
          }
        }
      }, 'image/png');
    } else {
      save(canvas.toDataURL('image/png'), false);
    }
  } catch {
    showToast('海报生成失败，请稍后再试');
  }
};

const copyPosterText = async () => {
  const text = story.value?.outro.shareText;
  if (!text) return;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      showToast('文案已复制');
      return;
    }
  } catch {
    /* fall through to execCommand */
  }
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.select();
  try {
    document.execCommand('copy');
    showToast('文案已复制');
  } catch {
    showToast('复制失败，请手动保存图片');
  }
  ta.remove();
};

/* ================================= Audio =================================== */
const audioOn = ref(false);
let audioCtx: AudioContext | null = null;
let audioMaster: GainNode | null = null;
let audioFilter: BiquadFilterNode | null = null;
let audioTimer = 0;
let audioNodes: OscillatorNode[] = [];
let audioChordIndex = 0;

const buildAudio = (): boolean => {
  const AC = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AC) return false;
  audioCtx = new AC();
  audioMaster = audioCtx.createGain();
  audioMaster.gain.value = 0;
  audioMaster.connect(audioCtx.destination);
  audioFilter = audioCtx.createBiquadFilter();
  audioFilter.type = 'lowpass';
  audioFilter.frequency.value = 820;
  audioFilter.Q.value = 0.6;
  audioFilter.connect(audioMaster);
  const ctx = audioCtx;
  const filter = audioFilter;
  const chords = [
    [110, 164.81, 220, 277.18],
    [98, 146.83, 196, 246.94],
    [87.31, 130.81, 174.61, 220],
    [123.47, 185, 246.94, 311.13],
  ];
  const playChord = (freqs: number[], when: number, dur: number) => {
    freqs.forEach((f, i) => {
      [1, 1.004].forEach((detune, k) => {
        const osc = ctx.createOscillator();
        osc.type = k ? 'triangle' : 'sine';
        osc.frequency.value = f * detune;
        const gain = ctx.createGain();
        const peak = 0.055 / (i + 1.4);
        gain.gain.setValueAtTime(0.0001, when);
        gain.gain.exponentialRampToValueAtTime(peak, when + 2.2 + i * 0.4);
        gain.gain.exponentialRampToValueAtTime(0.0001, when + dur);
        osc.connect(gain);
        gain.connect(filter);
        osc.start(when);
        osc.stop(when + dur + 0.1);
        audioNodes.push(osc);
      });
    });
  };
  const now = ctx.currentTime + 0.08;
  playChord(chords[0], now, 9.5);
  for (let k = 1; k <= 3; k++) playChord(chords[k % chords.length], now + k * 8, 8.6);
  audioChordIndex = 4;
  audioTimer = window.setInterval(() => {
    if (!audioOn.value || !audioCtx || audioCtx.state === 'closed') return;
    playChord(chords[audioChordIndex % chords.length], audioCtx.currentTime + 0.05, 9.2);
    audioChordIndex++;
    if (audioNodes.length > 80) audioNodes = audioNodes.slice(-40);
  }, 8000);
  return true;
};

const toggleAudio = () => {
  if (!audioCtx && !buildAudio()) {
    showToast('当前浏览器不支持环境声');
    return;
  }
  if (!audioCtx || !audioMaster) return;
  if (audioCtx.state === 'suspended') void audioCtx.resume();
  audioOn.value = !audioOn.value;
  const t = audioCtx.currentTime;
  audioMaster.gain.cancelScheduledValues(t);
  audioMaster.gain.setValueAtTime(Math.max(audioMaster.gain.value, 0.0001), t);
  audioMaster.gain.exponentialRampToValueAtTime(audioOn.value ? 0.55 : 0.0001, t + (audioOn.value ? 1.8 : 1.0));
};

const disposeAudio = () => {
  window.clearInterval(audioTimer);
  try {
    audioNodes.forEach((n) => n.stop());
  } catch {
    /* already stopped */
  }
  audioNodes = [];
  if (audioCtx && audioCtx.state !== 'closed') {
    audioCtx.close().catch(() => undefined);
  }
  audioCtx = null;
  audioMaster = null;
  audioFilter = null;
  audioOn.value = false;
};

/* ============================== Global events ============================== */
watch(scrollLocked, (locked) => {
  if (locked) stopPlayerTimer();
  else if (playerStarted) schedulePlayer();
});

const onWindowKeydown = (e: KeyboardEvent) => {
  if (wallVisible.value && !wallDone.value) {
    if (wallReady.value) {
      e.preventDefault();
      closeWall();
    }
    return;
  }
  if (featurePickerOpen.value && e.key === 'Escape') {
    featurePickerOpen.value = false;
    return;
  }
  if (posterOpen.value && e.key === 'Escape') {
    closePoster();
    return;
  }
  if (lightboxOpen.value) {
    if (e.key === 'Escape') closeLightbox();
    else if (e.key === 'ArrowLeft') stepLightbox(-1);
    else if (e.key === 'ArrowRight') stepLightbox(1);
    return;
  }
  if (!story.value || wallVisible.value || scrollLocked.value) return;
  if (e.key === 'ArrowRight' || e.key === 'ArrowDown' || e.key === 'PageDown') {
    e.preventDefault();
    nextPage();
  } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp' || e.key === 'PageUp') {
    e.preventDefault();
    prevPage();
  } else if (e.key === 'Home') {
    e.preventDefault();
    goToPage(0);
  } else if (e.key === 'End') {
    e.preventDefault();
    goToPage(pages.value.length - 1);
  }
};

const onWindowResize = () => {
  if (wallVisible.value && !wallDone.value) {
    const n = computeWallCols();
    if (n !== wallColCount.value) {
      const wasReady = wallReady.value;
      wallColCount.value = n;
      wallStopScroll();
      wallSettled.value = wasReady;
      nextTick(() => {
        if (wallDone.value || !wallVisible.value) return;
        if (wasReady) {
          // Already finished: keep the visitor at the last frame after re-flow.
          const grid = wallGridRef.value;
          const stage = wallStageRef.value;
          if (grid && stage) grid.style.transform = `translate3d(0, ${-Math.max(0, grid.scrollHeight - stage.clientHeight)}px, 0)`;
        } else if (wallOn.value) {
          if (wallGridRef.value) wallGridRef.value.style.transform = '';
          startWallScroll();
        }
      });
    }
  }
  measureMapRoute();
  scheduleFit();
};

watch([story, timeline, compare, cityView, () => chapters.value.length], () => nextTick(fitAllPages));

onMounted(() => {
  window.addEventListener('keydown', onWindowKeydown, true);
  window.addEventListener('resize', onWindowResize, { passive: true });
  void loadReport();
  nextTick(fitAllPages);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => fitAllPages());
});

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onWindowKeydown, true);
  window.removeEventListener('resize', onWindowResize);
  resetWallTimers();
  stopPlayerTimer();
  cancelAnimationFrame(heroRaf);
  window.clearTimeout(toastTimer);
  disposeAudio();
});
</script>

<style scoped src="./annual-report.css"></style>

<style scoped>
.poster-preview {
  position: relative;
}
.poster-loading {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-family: var(--font-mono);
  font-size: 11px;
  letter-spacing: 0.08em;
  color: rgba(246, 238, 223, 0.72);
  background: rgba(12, 10, 9, 0.35);
  pointer-events: none;
}
.cities-head :deep(.num-serif) {
  font-family: var(--font-display);
  font-weight: 900;
  letter-spacing: -0.045em;
  color: var(--cream);
}
.cities-head :deep(.orange-text) {
  color: var(--orange-2);
}
.palette-head :deep(em) {
  color: var(--orange);
  font-family: var(--font-serif);
  font-weight: 900;
  font-style: normal;
}
.ticket-name :deep(.hl) {
  background-image: linear-gradient(transparent 68%, rgba(242, 90, 43, 0.36) 68%, rgba(242, 90, 43, 0.36) 94%, transparent 94%);
  background-repeat: no-repeat;
  background-size: 100% 100%;
  padding: 0 0.03em 0 0.01em;
}
.feature-foot :deep(b) {
  font-family: var(--font-display);
  font-weight: 900;
  font-size: 17px;
  color: var(--orange-2);
  letter-spacing: -0.01em;
  margin: 0 3px;
}
@media (max-width: 680px) {
  .feature-foot :deep(b) {
    font-size: 15px;
  }
}
</style>
