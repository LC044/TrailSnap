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
      :class="{ 'is-on': wallOn, 'is-leaving': wallLeaving }"
      tabindex="-1"
      role="dialog"
      aria-modal="true"
      :aria-label="`年度照片墙：从 ${wall.total} 张照片里选出的 ${wall.count} 张精选`"
    >
      <div class="wall-backdrop" aria-hidden="true"></div>
      <slot name="intro" :overview="reelOverview" />
      <button v-if="demo || reelOverview" id="wallEnter" type="button" class="wall-enter" :disabled="entryRequested" @click="closeWall">
        <span aria-live="polite">{{ entryRequested ? '正在装订…' : `进入 ${year}` }}</span><i aria-hidden="true">→</i>
      </button>
      <div ref="reelStage" class="reel-stage" :class="{ overview: reelOverview }" @click="!reelOverview && seekReel(reel.length)">
        <div class="reel-grid" :inert="!reelOverview">
          <div v-for="(row, r) in reelRows" :key="r" class="reel-row">
            <button v-for="{ item, index } in row" :key="item.src" type="button" class="wall-card"
              :class="{ lit: wallOn && (reelOverview || index <= nextSpotlight) }"
              :style="{ '--lag': (index % 5) * 75 + 'ms' }"
              :aria-label="'放大 ' + item.dateDot + ' ' + item.label" @click.stop="seekReel(index)">
              <img :src="media(item.src)" :alt="item.alt" decoding="async"
                :fetchpriority="spotlights.includes(index) ? 'high' : 'auto'"
                @load="reelLoaded.add(item.src)" @error="markMissing(item)" />
            </button>
          </div>
        </div>
        <Transition name="instant">
          <button v-if="currentFrame" :key="currentFrame.src" class="reel-focus" type="button"
            aria-label="查看完整照片墙" @click.stop="seekReel(reel.length)">
            <img :src="media(currentFrame.src)" :alt="currentFrame.alt" />
            <span><time>{{ currentFrame.dateShort }}</time><b>{{ currentFrame.sub }}</b></span>
          </button>
        </Transition>
      </div>
    </div>

    <!-- Loading -->
    <div v-if="(loading || storyLoading) && !story && !wallVisible" class="state-screen" role="status" aria-live="polite">
      <span class="state-spinner" aria-hidden="true"></span>
      <p class="state-kicker">TRAILSNAP · 年度报告</p>
      <h2>{{ wallDone ? '正在装订你的年度相册…' : `正在挑选 ${year} 年的照片…` }}</h2>

    </div>

    <!-- Empty / Error -->
    <div v-else-if="!story && !wallVisible && !loading && !storyLoading" class="state-screen">
      <p class="state-kicker">TRAILSNAP · 年度报告</p>
      <h2>{{ emptyLibrary ? '还没有可用的照片' : '年度报告暂时没能加载出来' }}</h2>
      <p v-if="emptyLibrary">添加带拍摄日期的照片，就能翻开年度相册。</p>
      <p v-else>{{ errorMessage || '请检查网络后再试一次' }}</p>
      <div class="state-actions">
        <select v-if="years.length > 1" aria-label="选择其他年份" :value="year" @change="switchYear">
          <option v-for="y in years" :key="y" :value="y">{{ y }}</option>
        </select>
        <button v-if="!emptyLibrary" type="button" class="state-btn" @click="loadReport(true)">重新加载</button>
        <button type="button" class="state-btn ghost" @click="goHome">返回首页</button>
      </div>
    </div>

    <!-- Report -->
    <template v-else-if="story && (!wallVisible || wallDone)">

      <div class="grain" aria-hidden="true"></div>

      <main
        ref="playerRef" :inert="scrollLocked"
        class="report-player"
        :data-dir="playerDir"
        @click.capture="onChapterClick"
        @wheel="onPlayerWheel"
        @touchstart.passive="onPlayerTouchStart"
        @touchend.passive="onPlayerTouchEnd"
      >
        <!-- Hero -->
        <section class="hero player-page" :class="{ 'is-active': currentPageId === 'top', 'is-leaving': leavingPageId === 'top' }" id="top" data-header="light">
          <div class="hero-gridlines" aria-hidden="true"></div>

          <div class="cover-decoration" aria-hidden="true"><div class="hero-sun"></div><div class="hero-watermark">{{ year }}</div></div>
          <div class="hero-side-note" aria-hidden="true">{{ story.hero.sideNote }}</div>
          <div class="wrap hero-inner">
            <div class="hero-copy">
              <div class="hero-kicker hero-anim">
                <span class="kicker-dot" aria-hidden="true"></span>
                <span>TrailSnap · {{ year }} 年度相册报告</span>
                <span class="kicker-en">{{ story.hero.volume }}</span>
              </div>
              <h1 class="hero-title">
                <span class="line"><span>这一年，</span></span><span class="line"><span>都在<em>这里</em></span></span>
              </h1>
              <p class="hero-en hero-anim">A YEAR IN FRAMES — <i>made from your own photos.</i></p>
              <p class="hero-lede hero-anim">{{ story.hero.lede }}</p>
              <div class="hero-cta hero-anim">
                <a class="btn btn-dark" href="#overview" @click.prevent="goToPage('overview', 'next', true)">
                  <span>翻开我的 {{ year }}</span>
                  <span class="btn-icon" aria-hidden="true">↓</span>
                </a>
                <button v-if="story.photos.candidates.length > 1" type="button" class="pick-btn" @click="openPicker('cover')">换封面</button>
                <button
                  class="sound-pill sound-toggle"
                  :class="{ 'is-on': audioOn }"
                  type="button"
                  :aria-pressed="audioOn"
                  :aria-label="audioOn ? '关闭背景音' : '开启背景音'"
                  @click="toggleAudio"
                >
                  <span class="play-dot" aria-hidden="true"></span>
                  <span class="sound-text">{{ audioOn ? '关闭背景音' : '开启背景音' }}</span>
                </button>
              </div>
              <div class="hero-meta hero-anim">
                <div><strong>{{ fmt(story.totals.photos) }}</strong><span>张照片</span></div>
                <div v-if="story.totals.cities"><strong>{{ story.totals.cities }}</strong><span>座城市</span></div>
                <div v-if="story.totals.distanceKm"><strong>{{ fmt(story.totals.distanceKm) }}</strong><span>{{ story.totals.distanceSource === 'tickets' ? '公里 · 车票里程' : '公里 · 城市连线估算' }}</span></div>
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
              <div v-if="story.hero.cover.src !== story.hero.coverSub.src" class="hero-float f-sub">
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
          <a class="scroll-cue" href="#overview" :aria-label="`向下滚动，开始翻阅 ${year}`" @click.prevent="goToPage('overview', 'next', true)">
            <span>往下翻一页</span><i aria-hidden="true"></i>
          </a>
        </section>

        <!-- 01 Overview -->
        <section class="section overview player-page" :class="{ 'is-active': currentPageId === 'overview', 'is-leaving': leavingPageId === 'overview' }" id="overview" data-header="light">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta">
                <span class="sec-no">{{ chapterNo('overview') }}</span><span class="sec-line"></span>
                <span class="sec-en">The Year in Numbers</span><span class="cn">年度总览</span>
                <span class="meta-right">JAN — DEC / {{ year }}</span>
              </div>
            </header>
            <div class="overview-lead">
              <p class="lead-kicker" data-reveal v-reveal>{{ year }} 年的相册里</p>
              <h2 class="overview-h2" data-reveal v-reveal="0.06">
                你留下了<br />
                <span class="stat-inline">
                  <span class="count" :data-count="story.totals.photos">{{ fmt(story.totals.photos) }}</span><span class="unit">张照片</span>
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

        <section v-if="revisit" id="revisit" class="player-page album-sheet revisit"
          :class="{ 'is-active': currentPageId === 'revisit', 'is-leaving': leavingPageId === 'revisit' }" data-header="dark">
          <div class="sheet-body">
            <header class="sheet-head"><b>{{ chapterNo('revisit') }}</b><i></i>故地重访<span>THEN　/　NOW</span></header>
            <div class="revisit-content">
              <div class="revisit-heading">
                <h2>相隔 <em>{{ fmt(revisit.days) }}</em> 天</h2>
                <p>{{ revisit.city ? revisit.city + '　·　' : '' }}两个拍摄点相距 {{ revisit.withinMeters }} 米以内</p>
              </div>
              <div class="revisit-pair">
                <button v-for="(frame, i) in revisit.frames" :key="frame.src" type="button"
                  :aria-label="'放大 ' + frame.dateDot + ' 的照片'" @click="openLightbox(i, 'revisit')">
                  <img :src="media(frame.src)" :alt="frame.alt" @error="markMissing(frame)" />
                  <span><time>{{ frame.dateDot }}</time><small>{{ i ? 'NOW' : 'THEN' }}</small></span>
                </button>
              </div>
              <footer class="sheet-actions">
                <button type="button" @click="openCard('duet')">保存这组对照 ↗</button>
              </footer>
            </div>
          </div>
        </section>

        <!-- 02 Rhythm -->
        <section v-if="sections.rhythm" class="section rhythm player-page" :class="{ 'is-active': currentPageId === 'rhythm', 'is-leaving': leavingPageId === 'rhythm' }" id="rhythm" data-header="dark">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta light">
                <span class="sec-no">{{ chapterNo('rhythm') }}</span><span class="sec-line"></span>
                <span class="sec-en">Rhythm of the Year</span><span class="cn">每月照片</span>
                <span class="meta-right">12 MONTHS / {{ fmt(story.totals.photos) }} FRAMES</span>
              </div>
            </header>
            <div class="rhythm-head">
              <h2 class="display" data-reveal v-reveal><span class="orange-text">{{ story.rhythm.peakMonthName }}</span>，<br />相册最厚的一章</h2>
              <div class="rhythm-aside" data-reveal v-reveal="0.1">
                <div class="chart-readout" aria-live="polite">
                  <img v-if="currentMonth.cover && canShow(currentMonth.cover)" :src="media(currentMonth.cover.src)" :alt="currentMonth.cover.alt" @error="markMissing(currentMonth.cover)" />
                  <div class="readout-copy">
                    <span>{{ pad2(currentMonth.m) }} 月　/　{{ monthDays }} 天有照片</span>
                    <strong>{{ fmt(currentMonth.count) }} 张</strong>
                    <p>占全年 {{ +(currentMonth.count / story.totals.photos * 100).toFixed(1) }}%</p>
                  </div>
                </div>
              </div>
            </div>
            <div class="chart-shell" data-reveal v-reveal>
              <div class="chart-label"><span>MONTHLY FRAMES</span><span>点月份，看看拍了多少张</span></div>
              <div
                ref="chartRef"
                class="chart"
                role="group"
                :aria-label="`${year} 年每月照片张数柱状图，左右方向键切换月份`"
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
                  :aria-label="`${d.m}月，${fmt(d.count)} 张照片`"
                  @mouseenter="activeMonth = i"
                  @focus="activeMonth = i"
                  @click="activeMonth = i"
                >
                  <span class="bar-track"><span class="bar-fill"></span></span>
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
        <section v-if="sections.calendar" class="section calendar player-page" :class="{ 'is-active': currentPageId === 'calendar', 'is-leaving': leavingPageId === 'calendar' }" id="calendar" data-header="dark">
          <div class="cal-bg" aria-hidden="true">
            <img :src="media(story.photos.feature.src)" alt="" decoding="async" />
          </div>
          <div class="cal-shade" aria-hidden="true"></div>
          <div class="wrap cal-inner">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta light">
                <span class="sec-no">{{ chapterNo('calendar') }}</span><span class="sec-line"></span>
                <span class="sec-en">Time Calendar</span><span class="cn">时光日历</span>
                <span class="meta-right">{{ calendarLength }} DAYS / {{ story.calendar.activeDays }} LIT</span>
              </div>
            </header>
            <h2 class="display cal-title" data-reveal v-reveal>
              这一年，有<br /><span class="orange-text">{{ story.calendar.activeDays }}</span> 天留下了照片
            </h2>
            <p class="cal-sub" data-reveal v-reveal="0.1">亮起的格子代表有照片的日子</p>
            <div class="cal-grid" data-reveal v-reveal="0.16" aria-label="年度拍摄日历热力图">
              <div v-for="m in calendarMonths" :key="m.m" class="cal-month">
                <div class="cal-month-head"><b>{{ pad2(m.m) }}</b><span>{{ MONTH_EN[m.m - 1] }}</span></div>
                <div class="cal-cells">
                  <i
                    v-for="(cell, ci) in m.cells"
                    :key="ci"
                    :class="{ 'is-lit': cell.lit, 'is-pad': cell.pad, 'is-best': cell.best, 'is-run': cell.run }"
                    :style="{ '--cd': `${cell.delay}ms` }"
                  ></i>
                </div>
              </div>
            </div>
            <p class="cal-foot" data-reveal v-reveal="0.24">
              <span v-if="streak.days > 1"><b>{{ streak.start }} — {{ streak.end }}</b>　连续 <b>{{ streak.days }}</b> 天有照片</span>
              <span><b>{{ story.calendar.bestDay }}</b>　共 <b>{{ fmt(story.calendar.bestDayCount) }}</b> 张
                <button v-if="story.calendar.frames?.length" class="day-link" @click="openLightbox(0, 'day')">回到这一天 ↗</button>
              </span>
            </p>
          </div>
        </section>

        <!-- 04 Palette -->
        <section v-if="story.palette.colors.length" class="section palette player-page" :class="{ 'is-active': currentPageId === 'palette', 'is-leaving': leavingPageId === 'palette' }" id="palette" data-header="light">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta">
                <span class="sec-no">{{ chapterNo('palette') }}</span><span class="sec-line"></span>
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

                  <i>{{ story.palette.tempChip.note }}</i>
                </div>
              </div>
            </div>
            <div class="swatch-wrap" data-reveal v-reveal>
              <div class="swatch-top"><span>THE {{ year }} PALETTE</span><span>每张照片权重相同，按相近色合并</span></div>
              <div class="swatches" :style="{ gridTemplateColumns: `repeat(${story.palette.colors.length}, minmax(0, 1fr))` }" role="group" aria-label="年度色彩色板，点击查看颜色故事">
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
                <div v-if="colorFrames.length" class="color-frames">
                  <img v-for="frame in colorFrames" :key="frame.src" :src="media(frame.src)" :alt="frame.alt" @error="markMissing(frame)" />
                </div>
                <div v-else-if="activeColor.where" class="story-meta"><span>常见于</span><strong>{{ activeColor.where }}</strong></div>
              </div>
            </div>
            <button type="button" class="keepsake" @click="openCard('palette')">制作年度色卡 <span>↗</span></button>
          </div>
        </section>

        <!-- 05 Cities -->
        <section v-if="story.totals.cities" id="cities" class="player-page album-sheet cities" :class="{ 'is-active': currentPageId === 'cities', 'is-leaving': leavingPageId === 'cities' }" data-header="dark">
          <div class="sheet-body">
            <header class="sheet-head"><b>{{ chapterNo('cities') }}</b><i></i>城市足迹<span>THE PLACES　/　{{ year }}</span></header>
            <h2>在 <em>{{ story.totals.cities }}</em> 座城市，留下了照片</h2>
            <div class="map-wrap sky-map">
              <svg
                ref="mapSvgRef"
                class="map-svg"
                :viewBox="`0 0 ${mapSize.w} ${mapSize.h}`"
                role="img"
                :aria-label="`${year} 年照片中的 ${story.cities.list.length} 座城市位置示意图`"
              >
                <defs>
                  <pattern id="annual-land-dots" width="7" height="7" patternUnits="userSpaceOnUse">
                    <circle cx="3.5" cy="3.5" r="1.1" fill="#87b9bd" />
                  </pattern>
                  <path id="annual-land" :d="landPath" />
                  <clipPath id="annual-shore">
                    <use v-for="shift in [-360, 0, 360, 720]" :key="shift" href="#annual-land"
                      :transform="`${projected.transform} translate(${shift} 0)`" />
                  </clipPath>
                  <linearGradient id="routeGrad" gradientUnits="userSpaceOnUse" x1="120" y1="120" x2="900" y2="500">
                    <stop offset="0" stop-color="#F6EEDF" stop-opacity="0.2" />
                    <stop offset="0.45" stop-color="#FF7A45" />
                    <stop offset="1" stop-color="#F2C36B" />
                  </linearGradient>
                </defs>
                <rect v-if="projected.geo" width="100%" height="100%" clip-path="url(#annual-shore)" fill="url(#annual-land-dots)" opacity=".42" />
                <template v-if="routePath">
                  <path class="route-glow" :d="routePath" />
                  <path id="routeLine" class="route-line" :d="routePath" />
                </template>
              </svg>
              <div class="map-nodes">
                <button
                  v-for="(c,i) in projected.nodes"
                  :key="c.id"
                  type="button"
                  class="map-node"
                  :class="{ 'is-major': c.major, 'is-active': activeCityId === c.id, 'is-passing': c.passing }"
                  :style="{ '--order': Math.min(i,32), '--dot': Math.min(14, 5 + Math.log2(1 + c.photos)) + 'px', left: `${(c.x / mapSize.w) * 100}%`, top: `${(c.y / mapSize.h) * 100}%` }"
                  :aria-label="`${c.name}，拍下 ${fmt(c.photos)} 张照片`"
                  :aria-pressed="activeCityId === c.id"
                  @click="selectCity(c.id)"
                >
                  <i class="node-ring" aria-hidden="true"></i><i class="node-dot" aria-hidden="true"></i>
                  <span v-if="c.label" class="node-label" :class="`pos-${c.label}`">{{ c.name }}</span>
                </button>
              </div>
            </div>
            <div class="place-caption" v-if="activeCity" ref="cityDetailRef">
              <button v-if="stations.length > 1" aria-label="上一个城市" @click="stepCity(-1)">←</button>
              <img v-if="activeCity.cover && canShow(activeCity.cover)" :src="media(activeCity.cover.src)" alt="" @error="markMissing(activeCity.cover)" />
              <div><strong>{{ activeCity.name }}</strong><small>{{ fmt(activeCity.photos) }} 张照片 · {{ activeCity.days }} 天有记录</small></div>
              <button v-if="stations.length > 1" aria-label="下一个城市" @click="stepCity(1)">→</button>
            </div>
            <footer class="sheet-actions"><small v-if="stations.length > 1">按首次拍照时间连线</small><button @click="openCard('cities')">制作足迹海报 ↗</button></footer>
          </div>
        </section>

        <section v-if="ticket" id="rail" class="player-page album-sheet rail" :class="{ 'is-active': currentPageId === 'rail', 'is-leaving': leavingPageId === 'rail' }" data-header="light">
          <div class="sheet-body">
            <header class="sheet-head"><b>{{ chapterNo('rail') }}</b><i></i>在路上<span>ON THE ROAD　/　{{ year }}</span></header>
            <h2>相册里的 <em>{{ story.cities.tickets.length }}</em> 条铁路行程</h2>
            <p>按车票去重合计 {{ fmt(story.totals.distanceKm) }} 公里</p>
            <div class="rail-pass">
              <component v-if="'api' in source" :is="source.TrainTicket" :from-station="ticket.from.replace(/站$/, '') || '出发'" :to-station="ticket.to.replace(/站$/, '') || '到达'" :train-code="ticket.code">
                <template #heading>
                  <div class="pass-heading"><strong>NO. {{ year }} {{ pad2(ticketIndex + 1) }}</strong>行影集 · 年度纪念车票</div>
                </template>
                <template #journey>
                  <div class="pass-trip">{{ ticket.date || year + ' 年' }} <span>{{ fmt(ticket.km) }} 公里</span></div>
                  <div class="pass-stamp"><div class="barcode"></div><b>{{ ticketBadge }}</b></div>
                </template>
              </component>
              <slot v-else name="ticket" :ticket="ticket" :badge="ticketBadge" />
            </div>
            <div v-if="story.cities.tickets.length > 1" class="sheet-pager"><button aria-label="上一张车票" @click="turnTicket(-1)">←</button>{{ ticketIndex + 1 }} / {{ story.cities.tickets.length }}<button aria-label="下一张车票" @click="turnTicket(1)">→</button></div>
            <footer class="sheet-actions"><button v-if="story.cities.tickets.length > 1" @click="ticketIndex = longestTicket">最远的一趟</button><button @click="openCard('rail')">收藏这张车票 ↗</button></footer>
          </div>
        </section>

        <section v-if="polaroidCities.length" id="prints" class="player-page album-sheet prints" :class="{ 'is-active': currentPageId === 'prints', 'is-leaving': leavingPageId === 'prints' }" data-header="dark">
          <img class="wall-scenery" :src="media(printBatch[0]!.cover.src)" alt="" />
          <div class="sheet-body">
            <div ref="wallElement" class="print-wall" aria-label="城市明信片">
              <button v-for="({city, style},i) in wallLayout" :key="city.id" class="wall-print"
                :style="[style, { '--delay': i*22+'ms' }]"
                :aria-label="'放大' + city.name" @click="openPrint(i)">
                <img :src="media(city.cover.src)" alt="" @error="markMissing(city.cover)" />
                <span>{{ city.name }}</span>
                <small>{{ city.cover.dateShort }}</small>
              </button>
            </div>
            <div class="wall-note">{{ year }} 年　把走过的城市，收进相册<br>{{ year + 1 }} 年　再去看看更远的地方</div>
            <footer class="sheet-actions"><div class="sheet-pager" v-if="batchCount > 1"><button aria-label="上一组城市" @click="turnBatch(-1)">←</button>{{ batchIndex + 1 }} / {{ batchCount }}<button aria-label="下一组城市" @click="turnBatch(1)">→</button></div>
              <button @click="openCard('prints')">保存这组明信片 ↗</button></footer>
          </div>
        </section>

        <section id="photo" class="player-page album-sheet photo" :class="{ 'is-active': currentPageId === 'photo', 'is-leaving': leavingPageId === 'photo' }" data-header="dark">
          <div class="sheet-body">
            <header class="sheet-head"><b>{{ chapterNo('photo') }}</b><i></i>年度照片<span>FRAME OF THE YEAR　/　{{ year }}</span></header>
            <h2>{{ story.photos.candidates.length > 1 ? '哪一张，最像你的这一年？' : '你的年度照片' }}</h2>
            <button class="annual-focus" aria-label="查看年度照片大图" @click="openLightbox(0)">
              <img :key="story.photos.feature.src" :src="media(story.photos.feature.src)" :alt="story.photos.feature.alt" />
            </button>
            <div class="frame-line"><b>{{ story.photos.feature.title }}</b><small>{{ story.photos.feature.dateLine }}</small></div>
            <div class="film" v-if="story.photos.gallery.length">
              <button v-for="(f,i) in story.photos.lightbox" :key="f.src" :aria-pressed="!i" :aria-label="'选作年度照片：' + f.title" @click="setFrame(f.src)">
                <img :src="media(f.src)" alt="" />
              </button>
            </div>
            <footer class="sheet-actions">
              <button v-if="story.photos.candidates.length > 1" @click="openPicker('feature')">换一张 ⇄</button>
              <button v-if="excluded.size" @click="restoreGallery">恢复精选</button>
              <button @click="openCard('frame')">制作卡片 ↗</button>
            </footer>
          </div>
        </section>

        <!-- Persona -->
        <section v-if="sections.persona" class="section persona player-page" :class="{ 'is-active': currentPageId === 'persona', 'is-leaving': leavingPageId === 'persona' }" id="persona" data-header="light">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta">
                <span class="sec-no">{{ chapterNo('persona') }}</span><span class="sec-line"></span>
                <span class="sec-en">Album Notes</span><span class="cn">相册印记</span>
                <span class="meta-right">{{ year }} 年度记录</span>
              </div>
            </header>
            <div class="persona-head">
              <h2 class="display" data-reveal v-reveal>你的相册印记</h2>

            </div>
            <div class="persona-ticket" data-reveal v-reveal>
              <div class="ticket-left">
                <slot name="imprint" />
                <div class="ticket-kicker"><i aria-hidden="true"></i> TRAILSNAP · {{ year }}</div>
                <h3 class="ticket-name"><span class="hl">{{ story.persona.flatName }}</span></h3>
                <p class="ticket-en">{{ story.persona.en }}</p>
                <p class="ticket-desc">{{ personaLine(story) }}</p>
                <div v-if="story.persona.tags.length" class="ticket-tags"><span v-for="t in story.persona.tags" :key="t">{{ t }}</span></div>
                <div class="ticket-bottom">
                  <div class="barcode-box">
                    <div class="barcode" aria-hidden="true"></div>
                    <small>{{ story.persona.serial }}</small>
                  </div>
                  <div class="ticket-stamp" aria-hidden="true"><span>{{ year }}</span><strong>已冲洗</strong><span>年度纪念</span></div>
                </div>
              </div>
              <div class="ticket-right">
                <div class="radar-wrap">
                  <svg viewBox="0 0 360 330" role="img" :aria-label="`各时段照片占比（%）：${story.persona.radar.map((r) => `${r.label} ${r.value}`).join('、')}`">
                    <polygon v-for="(points, i) in radar.rings" :key="`ring-${i}`" class="radar-ring" :points="points" />
                    <line v-for="(a, i) in radar.axes" :key="`axis-${i}`" class="radar-axis" :x1="a.x1" :y1="a.y1" :x2="a.x2" :y2="a.y2" />
                    <polygon class="radar-shape" :points="radar.shape" />
                    <circle v-for="(d, i) in radar.dots" :key="`dot-${i}`" class="radar-dot" :cx="d.cx" :cy="d.cy" r="4.2" />
                    <template v-for="(l, i) in radar.labels" :key="`label-${i}`">
                      <text class="radar-label" :x="l.x" :y="l.y" text-anchor="middle">{{ l.label }}</text>
                      <text class="radar-val" :x="l.x" :y="l.valY" text-anchor="middle">{{ l.value }}%</text>
                    </template>
                  </svg>
                </div>
                <div class="hour-bars">
                  <div v-for="slot in story.persona.radar" :key="slot.label">
                    {{ slot.label }}<i :style="{ '--share': slot.value + '%' }"></i>{{ slot.value }}%
                  </div>
                </div>
                <div class="ticket-facts">
                  <div v-for="(x, i) in story.persona.facts" :key="i"><strong>{{ x.value }}</strong><span>{{ x.label }}</span></div>
                </div>
              </div>
            </div>
            <div class="persona-foot" data-reveal v-reveal>
              <div v-if="story.persona.keywords.length" class="persona-keywords">
                <b>年度关键词</b><span v-for="k in story.persona.keywords" :key="k">{{ k }}</span>
              </div>

              <button type="button" class="keepsake" @click="openCard('persona')">制作纪念票 <span>↗</span></button>
            </div>
          </div>
        </section>

        <!-- 07 Time Machine -->
        <section v-if="compare && compare.previous" class="section timemachine player-page" :class="{ 'is-active': currentPageId === 'timemachine', 'is-leaving': leavingPageId === 'timemachine' }" id="timemachine" data-header="light">
          <div class="wrap">
            <header class="sec-head" data-reveal v-reveal>
              <div class="sec-meta">
                <span class="sec-no">{{ chapterNo('timemachine') }}</span><span class="sec-line"></span>
                <span class="sec-en">Time Machine</span><span class="cn">时光机</span>
                <span class="meta-right">{{ compare.previousYear }} → {{ compare.year }}</span>
              </div>
            </header>
            <div class="duet-header" data-reveal v-reveal>
              <h2 v-if="showLedger || !pair.length" class="display">{{ compare.previous.year }} <em>→</em> {{ compare.year }}</h2>
              <h2 v-else class="display">{{ sameDate ? '同一天，' : '那一年，' }}<em>{{ sameDate ? '不同年' : '这一年' }}</em></h2>
              <p v-if="showLedger || !pair.length">{{ compare.previous.year }} 和 {{ compare.year }}，有哪些变化？</p>
              <p v-else-if="sameDate">相隔 {{ compare.year - compare.previous.year }} 年，同是 {{ Number(pair[0].dateShort.slice(0, 2)) }} 月 {{ Number(pair[0].dateShort.slice(3)) }} 日。</p>
              <p v-else>回到 {{ compare.previous.year }} 年，看看那时候的照片。</p>
            </div>
            <div v-if="!showLedger && pair.length === 2" class="duet">
              <figure v-for="(frame, i) in pair" :key="frame.src">
                <img :src="media(frame.src)" :alt="frame.alt" @error="markMissing(frame)" />
                <figcaption><b>{{ i ? compare.year : compare.previous.year }}</b><span>{{ frame.dateShort }}</span></figcaption>
              </figure>
              <span class="duet-mark" aria-hidden="true">✦</span>
            </div>
            <div v-if="showLedger || !pair.length" class="duet-details">
              <div class="tm-ledger">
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
                <div v-if="compare.newCities.length" class="tm-city-block">
                  <b>两年间，只在 {{ compare.year }} 年拍过的城市</b>
                  <span v-for="c in compare.newCities" :key="c" class="tm-city new">{{ c }}</span>
                </div>
                <div v-if="compare.goneCities.length" class="tm-city-block">
                  <b>两年间，只在 {{ compare.previous.year }} 年拍过的城市</b>
                  <span v-for="c in compare.goneCities" :key="c" class="tm-city gone">{{ c }}</span>
                </div>
              </div>
            </div>
            <div v-if="pair.length" class="duet-actions">
              <button v-if="!showLedger && pairs.length > 1" class="keepsake" type="button" @click="pairIndex = (pairIndex + 1) % pairs.length">换一组 {{ pairIndex + 1 }}/{{ pairs.length }}</button>
              <button class="keepsake" type="button" @click="showLedger = !showLedger">{{ showLedger ? '回到照片' : '两年对照' }}</button>
              <button v-if="!showLedger" class="keepsake duet-save" type="button" @click="openCard('duet')">生成跨年拼图 <span>↗</span></button>
            </div>
          </div>
        </section>

        <section v-if="story.person && !hidePerson" id="person" class="player-page album-sheet self-portraits" :class="{ 'is-active': currentPageId === 'person', 'is-leaving': leavingPageId === 'person' }" data-header="light">
          <div class="sheet-body">
            <header class="sheet-head"><b>{{ chapterNo('person') }}</b><i></i>这一年的你<span>PORTRAITS　/　{{ year }}</span></header>
            <h2>这一年，镜头里的你</h2>
            <p>{{ story.person.days }} 天，{{ story.person.photoCount }} 张照片</p>
            <div class="portraits">
              <figure v-for="f in personFrames" :key="f.src"><img :src="media(f.src)" :alt="f.alt" @error="markMissing(f)" /><figcaption>{{ f.dateShort }}</figcaption></figure>
            </div>
            <footer class="sheet-actions"><button @click="openCard('person')">留住这一年的我 ↗</button></footer>
          </div>
        </section>

        <section v-if="companion && !hidePerson" id="together" class="player-page album-sheet together" :class="{ 'is-active': currentPageId === 'together', 'is-leaving': leavingPageId === 'together' }" data-header="light">
          <div class="sheet-body">
            <header class="sheet-head"><b>{{ chapterNo('together') }}</b><i></i>我们<span>TOGETHER　/　{{ year }}</span></header>
            <h2>{{ sharedTitle }}</h2>
            <p>{{ companion.days }} 天 · {{ companion.photoCount }} 张合影<span v-if="companion.cityCount"> · {{ companion.cityCount }} 座城市</span></p>
            <div class="shared-print" v-if="sharedCover"><img :key="sharedCover.src" :src="media(sharedCover.src)" :alt="sharedCover.alt" @error="markMissing(sharedCover)" /></div>
            <div class="film" v-if="sharedFrames.length > 1"><button v-for="(f,i) in sharedFrames" :key="f.src" :aria-pressed="sharedCover?.src === f.src" :aria-label="'选用第' + (i+1) + '张合照'" @click="sharedIndex = i"><img :src="media(f.src)" alt="" /></button></div>
            <footer class="sheet-actions"><label v-if="companions.length > 1">换一组 <select v-model="companionIndex" @change="sharedIndex = 0; messages.together = ''"><option v-for="(other,i) in companions" :key="i" :value="i">{{ other.name || '合影 ' + (i + 1) }}</option></select></label>
              <button v-if="sharedCover" @click="openCard('together')">制作合影卡片 ↗</button></footer>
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
            <div v-show="!showTimeline" class="years-head">
              <h2 class="display" data-reveal v-reveal>这些年的照片</h2>
              <button class="history-toggle" @click="showTimeline = true">{{ timelineYears[0].year }} — {{ timeline.latestYear }}　查看时光轴 →</button>
            </div>
            <div v-show="!showTimeline" class="years-wall">
              <div v-for="(y, i) in timelineYears" :key="y.year" class="year-row" data-reveal :style="{ '--d': `${i * 0.08}s` }" v-reveal>
                <div class="year-tag" :style="{ '--yc': yearColor(i) }">
                  <b>{{ y.year }}</b>
                  <span>{{ fmt(y.photos) }} 张</span>
                </div>
                <div class="year-photos">
                  <figure v-for="p in y.topPhotos" :key="p.src" class="year-photo">
                    <img :src="media(p.src)" :width="p.width" :height="p.height" :alt="p.alt" loading="lazy" decoding="async" @error="markMissing(p)" />
                  </figure>
                  <span v-if="!y.topPhotos.length" class="year-empty" :style="{ '--yc': yearColor(i) }">✦　{{ y.activeDays }} 天 · {{ fmt(y.photos) }} 张照片</span>
                </div>
              </div>
            </div>

            <div v-show="showTimeline">
              <button class="history-toggle" @click="showTimeline = false">← 返回照片墙</button>
              <div class="archive-head" data-reveal v-reveal>
                <h2 class="display">从 {{ timelineYears[0].year }} 到 {{ timeline.latestYear }}，<br />有 <em>{{ fmt(timeline.totalActiveDays) }}</em> 天留下了照片</h2>
                <p>这段日子，一共 {{ fmt(timeline.totalPhotos) }} 张照片</p>
              </div>
              <div class="archive-track" data-reveal v-reveal="0.1">
                <div v-for="(y, i) in timelineYears" :key="y.year" class="archive-year" :style="{ '--yc': yearColor(i), '--pct': dayRatio(y), '--i': i }">
                  <b>{{ y.year }}</b>
                  <div class="archive-meter"><i></i></div>
                  <strong>{{ y.activeDays }} 天</strong>
                  <small>{{ fmt(y.photos) }} 张</small>
                  <img v-if="y.topPhotos[0]" :key="y.topPhotos[0].src" :src="media(y.topPhotos[0].src)" :alt="y.topPhotos[0].alt" @error="markMissing(y.topPhotos[0])" />
                  <span v-else class="archive-empty" aria-hidden="true">✦</span>
                </div>
              </div>
              <div class="archive-end">
                <p>{{ peakYear.year }} 年记录得最勤，{{ peakYear.activeDays }} 天有照片。</p>
                <button type="button" class="keepsake" @click="openCard('years')">制作时光轴海报 <span>↗</span></button>
              </div>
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
                {{ closingFrames.length > 1 ? "这一卷到这里。下一卷，留给明天。" : "遇到想拍的，就按一下快门。" }}
              </p>
              <div class="outro-cta" data-reveal v-reveal="0.18">
                <button class="btn btn-dark" type="button" @click="openPoster()">
                  <span>制作年度海报</span><span class="btn-icon" aria-hidden="true">↓</span>
                </button>
                <slot name="outro" />
                <button class="btn btn-outline" type="button" @click="replayStory">
                  <span>再看一遍</span><span class="btn-icon" aria-hidden="true">↺</span>
                </button>
              </div>
              <p class="outro-sign" data-reveal v-reveal="0.24">—— TrailSnap · {{ year }} 年度报告</p>
            </div>
            <div v-if="closingFrames.length > 1" class="last-roll" data-reveal v-reveal>
              <figure v-for="frame in closingFrames" :key="frame.src">
                <img :src="media(frame.src)" :alt="frame.alt" loading="lazy" @error="markMissing(frame)" />
                <figcaption>{{ frame.dateShort || frame.dateDot.slice(5) }}</figcaption>
              </figure>
            </div>
            <div v-else class="closing-strip" :aria-label="`写给 ${year + 1} 的六个小愿望`">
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
              <a class="foot-top" href="#top" @click.prevent="scrollTo('top')">回到顶部 ↑</a>
            </div>
          </footer>
        </section>
      </main>

      <!-- Chapter player dock -->
      <div class="player-dock" :inert="lightboxOpen || posterOpen" role="toolbar" aria-label="年度报告播放控制">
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
        <button type="button" class="dock-count" title="章节与设置" aria-label="章节目录与相册设置" @click="openChapters"><b>{{ pad2(currentPageIndex + 1) }}</b> / {{ pad2(pages.length) }} ☰</button>
        <span class="dock-progress" aria-hidden="true"><i :key="currentPageId" :class="{ 'is-paused': !playerPlaying, 'is-idle': currentDwell === 0 }" :style="{ '--dwell': `${currentDwell}ms` }"></i></span>
        <button
          class="dock-btn dock-sound sound-toggle"
          :class="{ 'is-on': audioOn }"
          type="button"
          :aria-pressed="audioOn"
          aria-label="开关背景音"
          @click="toggleAudio"
        >
          <span class="eq" aria-hidden="true"><i></i><i></i><i></i></span>
        </button>
        <button class="dock-btn dock-poster" type="button" aria-label="保存年度海报" @click="openPoster()">
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 2v8M4.8 7l3.2 3.2L11.2 7M2.5 13h11" /></svg>
        </button>
      </div>

      <!-- Lightbox -->
      <div
        class="lightbox" :inert="!lightboxOpen"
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
          <button v-show="allPhotos.length > 1" class="lb-nav lb-prev" type="button" aria-label="上一张照片" @click="stepLightbox(-1)">←</button>
          <div class="lb-stage">
            <img v-if="currentLightbox" :src="media(currentLightbox.src)" :alt="currentLightbox.alt || currentLightbox.title" />
          </div>
          <div v-if="currentLightbox" class="lb-caption">
            <div class="lb-meta">{{ currentLightbox.meta }}</div>
            <h3>{{ currentLightbox.title }}</h3>
            <button v-if="gallerySource === 'prints' && activePrint && printOptions(activePrint).length > 1" class="swap-print" @click="swapPrint(activePrint.id)">换一张照片 ⇄</button>
            <small v-if="gallerySource === 'annual' && !lightboxIndex">{{ story.photos.feature.exif.join(' · ') }}</small>
            <p v-if="currentLightbox.desc && currentLightbox.desc !== currentLightbox.title">{{ currentLightbox.desc }}</p>
          </div>
          <button v-show="allPhotos.length > 1" class="lb-nav lb-next" type="button" aria-label="下一张照片" @click="stepLightbox(1)">→</button>
        </div>
      </div>

      <dialog ref="chapterDialog" class="chapter-menu" aria-label="章节目录" @click.self="chapterDialog?.close()">
        <div>
          <header><strong>{{ year }} 年度相册</strong><button type="button" aria-label="关闭目录" @click="chapterDialog?.close()">×</button></header>
          <label v-if="years.length > 1">选择年份
            <select :value="year" @change="switchYear"><option v-for="y in years" :key="y" :value="y">{{ y }}</option></select>
          </label>
          <nav><button v-for="p in pages" :key="p.id" type="button" :aria-current="p.id === currentPageId ? 'page' : undefined"
            @click="chapterDialog?.close(); goToPage(p.id)">{{ p.no }}　{{ p.label }}</button></nav>
          <label v-if="story.person || companion"><input v-model="hidePerson" type="checkbox" @change="updatePersonVisibility" /> 隐藏人物章节和人物海报</label>
          <button type="button" @click="goHome">← 返回首页</button>
        </div>
      </dialog>
      <!-- Feature picker: overrule the algorithm -->
      <dialog ref="pickerDialog" class="picker-modal" :class="{ 'is-open': featurePickerOpen }"
        aria-labelledby="picker-heading" @close="featurePickerOpen = false" @click.self="pickerDialog?.close()">
        <div class="picker-dialog">
          <div class="picker-top">
            <div>
              <h3 id="picker-heading">{{ pickerMode === 'cover' ? '选择相册封面' : '选择年度照片' }}</h3>
            </div>
            <button class="picker-close" type="button" aria-label="关闭备选照片" @click="pickerDialog?.close()">×</button>
          </div>
          <div class="picker-sheet">
            <button
              v-for="c in story.photos.candidates"
              :key="c.id"
              type="button"
              class="picker-cell"
              :class="{ 'is-current': pickerCurrent === c.src }"
              :aria-pressed="pickerCurrent === c.src"
              @click="pickFeature(c.id)"
            >
              <span class="picker-img"><img :src="media(c.src)" :alt="c.alt" loading="lazy" decoding="async" /></span>
              <span class="picker-meta"><b>{{ c.title }}</b><small>{{ c.dateDot }}</small></span>
              <span v-if="pickerCurrent === c.src" class="picker-badge">当前</span>
            </button>
          </div>
          <div class="picker-foot" v-if="pickerMode === 'feature'">
            <button class="remove-frame" v-for="frame in story.photos.gallery" :key="frame.src" :aria-label="'移出精选：' + frame.title" @click="excludePhoto(frame.src)">
              <img :src="media(frame.src)" alt="" /> ×
            </button>
            <button v-if="excluded.size" @click="restoreGallery">恢复精选</button>
          </div>
          <div class="picker-foot">
            <button type="button" class="picker-reset" @click="pickFeature()">{{ pickerMode === 'cover' ? '恢复原封面' : '恢复最初的精选' }}</button>
            <span>选择会保存在当前浏览器</span>
          </div>
        </div>
      </dialog>


      <!-- Poster studio -->
      <div
        ref="posterModalRef"
        class="poster-modal" :inert="!posterOpen"
        :class="{ 'is-open': posterOpen }"
        :aria-hidden="!posterOpen"
        role="dialog"
        aria-modal="true"
        aria-labelledby="posterTitle"
        @click.self="closePoster"
      >
        <div class="poster-dialog" @wheel="onPosterWheel" @touchstart.passive="startPosterSwipe" @touchend.passive="endPosterSwipe">
          <button ref="posterCloseRef" class="poster-close" type="button" aria-label="关闭年度海报弹窗" @click="closePoster">×</button>
          <div class="poster-preview">
            <canvas id="posterCanvas" ref="posterCanvasRef" :width="posterSize.w" :height="posterSize.h" role="img" aria-label="TrailSnap 年度海报预览"></canvas>
            <span v-if="posterBusy" class="poster-loading">正在制作海报…</span>
            <button v-else-if="posterOpen && !posterDrawn" class="poster-retry" type="button" @click="retryPoster">重新生成</button>
          </div>
          <div class="poster-copy">
            <p class="poster-kicker">YOUR {{ year }} POSTER / 年度海报</p>
            <h3 id="posterTitle" v-html="posterTitleHtml"></h3>
            <p>{{ posterBlurb }}</p>
            <div class="style-nav">
              <button type="button" aria-label="上一款海报" @click="stepPoster(-1)">←</button>
              <span aria-live="polite">{{ pad2(posterIndex + 1) }} / {{ pad2(posterStyleList.length) }}　{{ POSTER_STYLES[posterStyle].name }}</span>
              <button type="button" aria-label="下一款海报" @click="stepPoster(1)">→</button>
            </div>
            <div class="poster-styles" role="tablist" aria-label="选择海报风格">
              <button
                v-for="s in posterStyleList"
                :key="s.id"
                class="poster-style"
                :class="{ 'is-active': posterStyle === s.id }"
                type="button"
                role="tab"
                :tabindex="posterStyle === s.id ? 0 : -1"
                :aria-selected="posterStyle === s.id"
                @click="setPosterStyle(s.id)"
              >
                <span class="ps-thumb" :style="{ aspectRatio: s.ratio }"><canvas class="poster-thumb" :data-thumb="s.id" aria-hidden="true"></canvas></span>
                <span class="ps-name">{{ s.name }}</span>
              </button>
            </div>
            <div class="card-options">
              <label v-if="posterStyle === 'together' && companion?.name"><input type="checkbox" v-model="showName" /> 显示称呼</label>
              <label v-if="posterStyle === 'duet'"><input type="checkbox" v-model="showDetails" /> 标出两张照片的月日</label>
              <label v-if="posterStyle === 'rail'"><input type="checkbox" v-model="showDetails" /> 显示车次、日期和站名</label>
              <label v-if="posterStyle === 'person'"><input type="checkbox" v-model="showDetails" /> 显示拍摄月日</label>
              <label v-if="posterStyle === 'cities' || posterStyle === 'prints'"><input type="checkbox" v-model="showDetails" /> {{ posterStyle === 'prints' ? '显示城市名和日期' : '显示城市名' }}</label>
              <label v-if="['frame','midnight','road','gazette'].includes(posterStyle)"><input type="checkbox" v-model="showDetails" /> 显示拍摄日期、时间或城市</label>
              <input v-if="posterStyle === 'frame' || posterStyle === 'together'" v-model.trim="messages[posterStyle]" type="text" maxlength="32" placeholder="写一句想留下的话" aria-label="卡片留言" />
            </div>
            <div class="poster-actions">
              <button class="btn-poster primary" type="button" :disabled="posterBusy || !posterDrawn" @click="downloadPoster">
                <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 2v8M4.8 7l3.2 3.2L11.2 7M2.5 13h11" /></svg>
                保存图片
              </button>
              <button class="btn-poster ghost" type="button" @click="copyPosterText">
                <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5.5" y="5.5" width="8" height="8" rx="1.4" /><path d="M10.5 5.5v-2a1.4 1.4 0 0 0-1.4-1.4H4a1.4 1.4 0 0 0-1.4 1.4v5.1A1.4 1.4 0 0 0 4 9.9h1.5" /></svg>
                复制配文
              </button>
            </div>
            <p class="poster-tip">分享前，请确认照片、地点和留言适合公开。</p>
          </div>
        </div>
      </div>

      <div class="toast" :class="{ 'is-on': toastOn }" role="status" aria-live="polite">{{ toastText }}</div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch, type Directive } from 'vue';
import { cityMap, landPath } from './cityMap';
import { longestPhotoStreak, personaLine, reportSections, selectAnnualPhotos } from '../../utils/annualMemories';
import type { AnnualStoryAsset, AnnualStoryCompare, AnnualStoryData, AnnualStoryTimeline, AnnualStoryWallPayload } from '../../types/annualStory';
import { useElementSize, useMediaQuery } from '@vueuse/core';
import {
  POSTER_STYLES,
  postcardLayout,
  renderAnnualStoryPoster,
  type PosterStyleId,
  type PosterImageLoader,
} from '../../utils/annualStoryPoster';

// The public, static report uses the same player without loading the app router or HTTP client.
type ReportSource = {
  api: typeof import('../../api/annualReport');
  toServerUrl: (src: string) => string;
  TrainTicket: import('vue').Component;
} | {
  story: AnnualStoryData;
  compare: AnnualStoryCompare;
  timeline: AnnualStoryTimeline;
};
const props = defineProps<{ source: ReportSource; requestedYear?: number }>();
const emit = defineEmits<{ home: []; switchYear: [year: string] }>();
const demo = 'story' in props.source;
const mediaUrl = 'api' in props.source ? props.source.toServerUrl : (src: string) => src;

const reduceMotion =
  typeof window !== 'undefined' &&
  !!window.matchMedia &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches;

const fmt = (n: number) => Number(n).toLocaleString('en-US');
const pad2 = (n: number) => String(n).padStart(2, '0');
const media = (src?: string) => (src ? mediaUrl(src) : '');

const OUTRO_ICONS = [
  '<circle cx="18" cy="18" r="13"/><path d="M13.2 22.8l9.6-9.6M15 13.2h7.8V21"/>',
  '<circle cx="18" cy="18" r="6"/><path d="M18 5v3.5M18 27.5V31M5 18h3.5M27.5 18H31M8.8 8.8l2.5 2.5M24.7 24.7l2.5 2.5M27.2 8.8l-2.5 2.5M11.3 24.7l-2.5 2.5"/>',
  '<path d="M6.5 9.5h16v10h-8.2l-4.3 3.6v-3.6H6.5z"/><path d="M22.5 14h3.5a3.5 3.5 0 0 1 3.5 3.5v3a3.5 3.5 0 0 1-3.5 3.5h-1v3l-3.5-3h-4"/>',
  '<path d="M8.5 13.5h14v7.5a5 5 0 0 1-5 5h-4a5 5 0 0 1-5-5zM22.5 15.5h2a3.2 3.2 0 0 1 0 6.4h-2M8 30.5h17M12.5 6.5v3.5M17.5 6v4"/>',
  '<path d="M4.5 18S9.5 9.5 18 9.5 31.5 18 31.5 18 26.5 26.5 18 26.5 4.5 18 4.5 18z"/><circle cx="18" cy="18" r="4"/>',
  '<path d="M18 4.5l3.4 10.1L31.5 18l-10.1 3.4L18 31.5l-3.4-10.1L4.5 18l10.1-3.4z"/>',
];

const sections = computed(() => reportSections(story.value));
const chapters = computed(() => {
  const base: { id: string; label: string }[] = [
    { id: 'overview', label: '年度总览' },
    ...(revisit.value ? [{ id: 'revisit', label: '故地重访' }] : []),
    ...(sections.value.rhythm ? [{ id: 'rhythm', label: '每月照片' }] : []),
    ...(sections.value.calendar ? [{ id: 'calendar', label: '时光日历' }] : []),
    ...(story.value?.palette.colors.length ? [{ id: 'palette', label: '年度色彩' }] : []),
    ...(story.value?.totals.cities ? [{ id: 'cities', label: '城市足迹' }] : []),
    ...(ticket.value ? [{ id: 'rail', label: '在路上' }] : []),
    ...(polaroidCities.value.length ? [{ id: 'prints', label: '城市明信片' }] : []),
    { id: 'photo', label: '年度照片' },
    ...(sections.value.persona ? [{ id: 'persona', label: '相册印记' }] : []),
  ];
  if (compare.value?.previous) base.push({ id: 'timemachine', label: '时光机' });
  if (story.value?.person && !hidePerson.value) base.push({ id: 'person', label: '这一年的你' });
  if (companion.value && !hidePerson.value) base.push({ id: 'together', label: '我们' });
  if (timeline.value && timeline.value.yearCount >= 2) {
    base.push({ id: 'years', label: '历年照片墙' });
  }
  base.push({ id: 'outro', label: '写在最后' });
  return base.map((c, i) => ({ ...c, no: pad2(i + 1) }));
});
const chapterNo = (id: string) => chapters.value.find((c) => c.id === id)?.no || '';

const pageRoot = ref<HTMLElement | null>(null);
const heroStage = ref<HTMLElement | null>(null);
const chartRef = ref<HTMLElement | null>(null);
const mapSvgRef = ref<SVGSVGElement | null>(null);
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
const showTimeline = ref(false);
const featurePickerOpen = ref(false);
const pickerMode = ref<'cover' | 'feature'>('feature');
const pickerDialog = ref<HTMLDialogElement>();
const chapterDialog = ref<HTMLDialogElement>();
const hidePerson = ref(false);
const excluded = ref(new Set<string>());
let originalPhotos: AnnualStoryData['photos'];
let originalHero: AnnualStoryData['hero'];
const preferenceKey = (data: AnnualStoryData) =>
  `ts-annual:${data.hero.cover.src.split('/medias/')[1]?.split('/')[0] || 'local'}:${data.meta.year}`;
let storageKey = '';
const remember = () => {
  const st = story.value;
  if (!st || demo) return;
  try {
    localStorage.setItem(storageKey, JSON.stringify({
      feature: st.photos.feature.id, cover: st.hero.cover.src,
      excluded: [...excluded.value], hidePerson: hidePerson.value,
    }));
  } catch { showToast('本次选择仅在当前页面有效'); }
};
const stations = computed(() => {
  const cities = story.value?.cities;
  if (!cities) return [];
  const byId = new Map(cities.list.map(c => [c.id, c]));
  return cities.route.flatMap(id => {
    const c = byId.get(id);
    return c && c.id !== 'unknown' ? [c] : [];
  });
});
const scrollLocked = computed(() => wallLocked.value || lightboxOpen.value || posterOpen.value || featurePickerOpen.value);

let reportRequest = 0;
const loadReport = async (retry = false) => {
  const request = ++reportRequest;
  loading.value = true;
  storyLoading.value = false;
  errorMessage.value = '';
  emptyLibrary.value = false;
  missing.value.clear();
  story.value = null;
  wallPreview.value = null;
  entryRequested.value = false;
  reportYear.value = null;
  wallVisible.value = false;
  wallLocked.value = false;
  wallPending.value = false;
  wallDone.value = false;
  lightboxOpen.value = false;
  posterOpen.value = false;
  compare.value = null;
  timeline.value = null;
  showTimeline.value = false;
  playerStarted = false;
  currentPageId.value = 'top';
  playerPlaying.value = true;
  stopPlayerTimer();
  resetWallTimers();
  window.clearTimeout(leaveTimer);
  leavingPageId.value = null;
  try {
    if ('story' in props.source) {
      const { story: data, compare: comparison, timeline: history } = props.source;
      compare.value = comparison;
      timeline.value = history;
      originalPhotos = data.photos;
      originalHero = data.hero;
      story.value = { ...data };
      applyStoryLocals(data);
      startWallIntro();
      return;
    }
    const { getAnnualStoryYears, getAnnualStory, getAnnualStoryCompare, getAnnualStoryTimeline, getAnnualStoryWall } = props.source.api;
    const info = await getAnnualStoryYears();
    if (request !== reportRequest) return;
    years.value = info.years || [];
    if (!years.value.length) {
      emptyLibrary.value = true;
      loading.value = false;
      return;
    }
    const queryYear = props.requestedYear;
    const target = queryYear && years.value.includes(queryYear) ? queryYear : (info.latestYear ?? years.value[0]);
    reportYear.value = target;

    storyLoading.value = true;
    // Optional history should never delay the first page.
    const history = years.value.some(y => y < target);
    const details = getAnnualStory(target);
    if (history) {
      void getAnnualStoryCompare(target).then(result => {
        if (request === reportRequest) compare.value = result;
      }).catch(() => undefined);
      void getAnnualStoryTimeline(target).then(result => {
        if (request === reportRequest) timeline.value = result;
      }).catch(() => undefined);
    }
    if (!retry) {
      void getAnnualStoryWall(target).then(async preview => {
        if (!preview?.wall?.items?.length || request !== reportRequest || story.value) return;
        await preloadWallImages(preview.wall.items.slice(0, 1));
        if (request !== reportRequest || !storyLoading.value || wallVisible.value || wallDone.value) return;
        wallPreview.value = preview;
        startWallIntro();
      }).catch(() => undefined);
    }
    const data = await details;
    if (request !== reportRequest) return;
    if (!data) {
      errorMessage.value = '没找到适合放进相册的照片。截图和证件等图片会自动跳过。';
      return;
    }
    originalPhotos = data.photos;
    originalHero = data.hero;
    storageKey = preferenceKey(data);
    excluded.value.clear();
    hidePerson.value = false;
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey) || '{}');
      hidePerson.value = saved.hidePerson === true;
      const chosen = data.photos.candidates.find(c => c.id === saved.feature);
      const cover = data.photos.candidates.find(c => c.src === saved.cover);
      if (Array.isArray(saved.excluded)) excluded.value = new Set(saved.excluded);
      data.photos = selectAnnualPhotos(originalPhotos, chosen || originalPhotos.feature, excluded.value);
      if (cover && cover.src !== originalHero.cover.src) setCover(data, cover);
    } catch { /* Storage may be unavailable in private browsing. */ }
    story.value = data;
    applyStoryLocals(data);
    if (!retry && !wallPreview.value && data.wall?.items?.length) startWallIntro();
    await nextTick();
    maybeStartPlayer();
  } catch (err) {
    if (request !== reportRequest) return;
    if ((err as { code?: number })?.code === 404) {
      errorMessage.value = '没找到适合放进相册的照片。截图和证件等图片会自动跳过。';
      return;
    }
    console.error('[annual-report] load failed', err);
    errorMessage.value = '请稍后重试';
  } finally {
    if (request === reportRequest) {
      storyLoading.value = false;
      loading.value = false;
      if (wallVisible.value && (entryRequested.value || !story.value)) {
        closeWall();
      }
    }
  }
};

const applyStoryLocals = (data: AnnualStoryData) => {
  activeMonth.value = Math.min(Math.max(0, data.rhythm.peakIdx), Math.max(0, data.months.length - 1));
  activeColorKey.value = data.palette.colors[0]?.key || '';
  activeCityId.value = data.cities.defaultId || data.cities.list[0]?.id || '';
  messages.value = { together: '', frame: '' };
  showName.value = showDetails.value = false;
  pairIndex.value = companionIndex.value = sharedIndex.value = 0;
  showLedger.value = false;
  ticketIndex.value = batchIndex.value = 0;
  printChoices.value = {};
  gallerySource.value = 'annual';
  featurePickerOpen.value = false;
  lightboxIndex.value = 0;
  posterStyle.value = 'classic';
  posterDrawn.value = false;
  posterThumbsDone.value = false;
  posterImageCache.clear();
  pageRoot.value?.scrollTo({ top: 0, behavior: 'auto' });
};

const setCover = (data: AnnualStoryData, photo: AnnualStoryData['photos']['feature']) => {
  data.hero = { ...originalHero, cover: { ...originalHero.cover, ...photo, date: photo.dateDot.slice(5), caption: photo.title },
    coverSub: originalHero.coverSub.src === photo.src ? originalHero.cover : originalHero.coverSub };
};
const openPicker = (mode: 'cover' | 'feature') => {
  pickerMode.value = mode;
  featurePickerOpen.value = true;
  pickerDialog.value?.showModal();
  nextTick(() => pickerDialog.value?.querySelector<HTMLButtonElement>('.picker-close')?.focus());
};
const pickerCurrent = computed(() => pickerMode.value === 'cover' ? story.value?.hero.cover.src : story.value?.photos.feature.src);
const refreshSelection = () => {
  posterDrawn.value = posterThumbsDone.value = false;
  remember();
  nextTick(fitActivePage);
};
const pickFeature = (id?: string) => {
  const st = story.value;
  if (!st) return;
  const chosen = originalPhotos.candidates.find(c => c.id === id);
  if (pickerDialog.value?.open && pickerMode.value === 'cover') {
    if (chosen) setCover(st, chosen);
    else st.hero = originalHero;
  } else {
    const feature = chosen || originalPhotos.feature;
    if (!chosen) excluded.value.clear();
    excluded.value.delete(feature.src);
    st.photos = selectAnnualPhotos(originalPhotos, feature, excluded.value);
  }
  if (!pickerDialog.value?.open) pickerMode.value = 'feature';
  else pickerDialog.value.close();
  refreshSelection();
  showToast(pickerMode.value === 'cover' ? '封面已更新' : '年度照片已更新');
};
const restoreGallery = () => {
  const st = story.value;
  if (!st) return;
  excluded.value.clear();
  st.photos = selectAnnualPhotos(originalPhotos, st.photos.feature, excluded.value);
  refreshSelection();
};
const excludePhoto = (src: string) => {
  const st = story.value;
  if (!st) return;
  excluded.value.add(src);
  st.photos = selectAnnualPhotos(originalPhotos, st.photos.feature, excluded.value);
  refreshSelection();
  showToast('已移出年度精选');
};

const goHome = () => {
  emit('home');
};



/* ============================== Wall entrance ============================== */
const wallVisible = ref(false);
const wallOn = ref(false);
const wallLeaving = ref(false);
const wallLocked = ref(false);
const wallPending = ref(false);
const wallDone = ref(false);
const entryRequested = ref(false);
const wallRoot = ref<HTMLElement | null>(null);
const reelIndex = ref(0);
const reelPaused = ref(reduceMotion);
const reelLoaded = new Set<string>();
const reel = computed(() => (wall.value?.items || []).filter(canShow).sort((a,b) => a.dateDot.localeCompare(b.dateDot)));
const reelStage = ref<HTMLElement>();
const { width: reelWidth, height: reelHeight } = useElementSize(reelStage);
// Distribute the remainder across rows so that every photo fits, including prime counts.
const reelRows = computed(() => {
  const frames = reel.value.map((item, index) => ({ item, index }));
  const aspect = reelWidth.value / reelHeight.value || 1;
  const rows = Math.min(frames.length, Math.max(1, Math.round(Math.sqrt(frames.length * 1.15 / aspect))));
  return Array.from({ length: rows }, (_, i) =>
    frames.slice(Math.round(i * frames.length / rows), Math.round((i + 1) * frames.length / rows)));
});
// Sample the full timeline, including the first and last day.
const spotlights = computed(() => {
  const count = Math.min(5, reel.value.length);
  return Array.from({ length: count }, (_, i) =>
    Math.round(i * (reel.value.length - 1) / Math.max(1, count - 1)));
});
const nextSpotlight = computed(() => spotlights.value.find(i => i > reelIndex.value) ?? reel.value.length);
const currentFrame = computed(() => reel.value[reelIndex.value]);
const reelOverview = computed(() => !currentFrame.value);
const seekReel = (index: number) => {
  reelPaused.value = true;
  reelIndex.value = Math.max(0, Math.min(index, reel.value.length));
};
const toggleReel = () => {
  if (reelOverview.value) {
    seekReel(0);
    reelPaused.value = false;
  } else reelPaused.value = !reelPaused.value;
};
let wallLeaveTimer = 0;
let wallRaf1 = 0;
let wallRaf2 = 0;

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

const resetWallTimers = () => {
  window.clearTimeout(wallLeaveTimer);
  cancelAnimationFrame(wallRaf1);
  cancelAnimationFrame(wallRaf2);
};

const startWallIntro = () => {
  const w = wall.value;
  if (!w) return;
  resetWallTimers();
  wallDone.value = false;
  wallOn.value = false;
  wallLeaving.value = false;
  reelIndex.value = demo || reduceMotion ? reel.value.length : 0;
  reelPaused.value = reduceMotion;
  reelLoaded.clear();
  wallVisible.value = Array.isArray(w.items) && w.items.length > 0;
  if (!wallVisible.value) {
    wallPending.value = false;
    return;
  }
  wallLocked.value = true;
  wallPending.value = true;
  pageRoot.value?.scrollTo({ top: 0, behavior: 'auto' });
  wallRaf1 = requestAnimationFrame(() => {
    wallRaf2 = requestAnimationFrame(() => {
      if (wallDone.value || !wallVisible.value) return;
      wallOn.value = true;
      try {
        wallRoot.value?.focus({ preventScroll: true });
      } catch {
        /* ignore focus errors on older browsers */
      }
    });
  });
};

const closeWall = () => {
  if (wallDone.value || !wallVisible.value) return;
  if (storyLoading.value && !story.value) {
    entryRequested.value = true;
    return;
  }
  wallDone.value = true;
  resetWallTimers();
  wallLeaving.value = true;
  wallLocked.value = false;
  wallPending.value = false;
  wallLeaveTimer = window.setTimeout(() => {
    wallVisible.value = false;
    wallLeaving.value = false;
    wallOn.value = false;
  }, reduceMotion ? 30 : 1080);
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
  revisit: 12000,
  rhythm: 9000,
  calendar: 9500,
  palette: 9000,
  cities: 14000,
  rail: 13000,
  prints: 14000,
  together: 12000,
  photo: 12000,
  persona: 10000,
  timemachine: 10000,
  person: 11000,
  years: 12000,
  outro: 0,
};
const currentDwell = computed(() => PAGE_DWELL[currentPageId.value] ?? 9000);

const streak = computed(() => longestPhotoStreak(story.value?.calendar.days || []));
const calendarLength = computed(() => new Date(year.value, 1, 29).getMonth() === 1 ? 366 : 365);
const calendarMonths = computed(() => {
  const cal = story.value?.calendar;
  const y = story.value?.meta.year || reportYear.value || new Date().getFullYear();
  const lit = new Set(cal?.days || []);
  return Array.from({ length: 12 }, (_, mi) => {
    const m = mi + 1;
    const daysIn = new Date(y, m, 0).getDate();
    const pad = (new Date(y, mi, 1).getDay() + 6) % 7;
    const cells: { lit: boolean; pad: boolean; best: boolean; run?: boolean; delay: number }[] = [];
    for (let i = 0; i < pad; i += 1) cells.push({ lit: false, pad: true, best: false, delay: 0 });
    for (let d = 1; d <= daysIn; d += 1) {
      const dot = `${pad2(m)}.${pad2(d)}`;
      cells.push({ lit: lit.has(`${y}-${pad2(m)}-${pad2(d)}`), pad: false, best: cal?.bestDay === dot, run: streak.value.days > 1 && dot >= streak.value.start && dot <= streak.value.end, delay: mi * 55 + d * 7 });
    }
    return { m, cells };
  });
});

const activePageEl = () => playerRef.value?.querySelector<HTMLElement>(`#${currentPageId.value}`) || null;
/* ---- Viewport fit: every chapter renders whole on one screen, no inner scrollbar.
   The page box is enlarged by 1/scale and then scaled back down, so backgrounds
   still bleed edge-to-edge while all content fits the viewport at any size. ---- */
const fitPage = (el: HTMLElement) => {
  if (!el.isConnected || !el.clientHeight) return;
  const sheet = el.querySelector<HTMLElement>(':scope > .sheet-body');
  const measure = () => {
    const cs = getComputedStyle(el);
    let need = parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom);
    if (sheet) {
      const last = sheet.lastElementChild as HTMLElement | null;
      return need + (last ? last.offsetTop + last.offsetHeight : sheet.offsetHeight);
    }
    for (const child of Array.from(el.children)) {
      const ccs = getComputedStyle(child);
      if (ccs.position === 'absolute' || ccs.position === 'fixed') continue;
      need += (child as HTMLElement).offsetHeight + parseFloat(ccs.marginTop) + parseFloat(ccs.marginBottom);
    }
    return need;
  };
  let s = 1;
  const availOf = () => el.clientHeight;
  for (let i = 0; i < 12; i++) {
    el.style.setProperty('--fit', s.toFixed(4));
    const need = measure();
    if (!need || !availOf() || (s === 1 && need <= availOf())) break;
    const ratio = availOf() / need;
    // damped step: content height also changes with the box width, so a plain
    // ratio update can oscillate around the fixed point on short screens
    const ns = Math.min(1, s * (1 + 0.65 * (ratio - 1)));
    if (Math.abs(ns - s) < 0.0006) { s = ns; break; }
    s = ns;
  }
  // guarantee: whatever the loop ended on, step down until the content fits
  for (let i = 0; i < 6; i++) {
    el.style.setProperty('--fit', s.toFixed(4));
    const need = measure();
    const avail = availOf();
    if (!need || !avail || need <= avail) break;
    s *= Math.max(0.7, (avail / need) * 0.995);
  }
  el.style.setProperty('--fit', s.toFixed(4));
};
// Incoming chapters are measured in goToPage. Avoid forced layout of hidden chapters.
const fitActivePage = () => {
  const page = activePageEl();
  if (page) fitPage(page);
};
let fitTimer = 0;
const scheduleFit = () => {
  window.clearTimeout(fitTimer);
  fitTimer = window.setTimeout(() => nextTick(fitActivePage), 90);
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
  if (document.hidden || !playerStarted || !playerPlaying.value || scrollLocked.value || wallVisible.value) return;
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
  }, 440);
  currentPageId.value = id;
  if (!auto) playerPlaying.value = false;
  nextTick(() => {
    revealPage(id);
    const secEl = playerRef.value?.querySelector<HTMLElement>(`#${id}`);
    if (secEl) { secEl.scrollTop = 0; fitPage(secEl); }
    if (id === 'cities') measureMapRoute();
    schedulePlayer();
  });
};
const nextPage = () => goToPage(currentPageIndex.value + 1, 'next');
const switchYear = (event: Event) => {
  chapterDialog.value?.close();
  emit('switchYear', (event.target as HTMLSelectElement).value);
};
watch(() => props.requestedYear, () => void loadReport());
const openChapters = () => {
  playerPlaying.value = false;
  stopPlayerTimer();
  chapterDialog.value?.showModal();
};
const updatePersonVisibility = () => {
  if (hidePerson.value && ['person', 'together'].includes(currentPageId.value)) goToPage(sections.value.persona ? 'persona' : 'photo');
  posterThumbsDone.value = false;
  remember();
};
const prevPage = () => goToPage(currentPageIndex.value - 1, 'prev');
const onChapterClick = (event: MouseEvent) => {
  if (playerPlaying.value && event.target instanceof Element && !event.target.closest('.sound-toggle') && event.target.closest('button, [role="button"]')) {
    playerPlaying.value = false;
    stopPlayerTimer();
  }
};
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
  playerPlaying.value = !reduceMotion;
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
  e.preventDefault();
  const now = Date.now();
  if (now < wheelLockUntil) return;
  wheelLockUntil = now + 950;
  if (down) nextPage();
  else prevPage();
};
const pauseReading = () => {
  playerPlaying.value = false;
  stopPlayerTimer();
};
let touchStartX = 0;
let touchStartY = 0;
const onPlayerTouchStart = (e: TouchEvent) => {
  touchStartX = e.touches[0]?.clientX || 0;
  touchStartY = e.touches[0]?.clientY || 0;
};
const onPlayerTouchEnd = (e: TouchEvent) => {
  if (!playerStarted || scrollLocked.value || wallVisible.value) return;
  const dy = (e.changedTouches[0]?.clientY || 0) - touchStartY;
  if (Math.abs(dy) < 12) return;
  pauseReading();
  if (Math.abs(dy) < 64 || Math.abs((e.changedTouches[0]?.clientX ?? touchStartX) - touchStartX) > Math.abs(dy)) return;
  if (dy < 0) nextPage();
  else prevPage();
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
  () => story.value?.months[activeMonth.value] || { m: activeMonth.value + 1, count: 0, note: '', cover: null },
);
const monthDays = computed(() => story.value?.calendar.days.filter(day => Number(day.slice(5, 7)) === currentMonth.value.m).length || 0);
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
const mapSize = ref({ w: 850, h: 380 });
watch(mapSvgRef, (svg, _, cleanup) => {
  if (!svg) return;
  const observer = new ResizeObserver(([{ contentRect: r }]) => {
    if (r.width > 80 && r.height > 60) mapSize.value = { w: r.width, h: r.height };
  });
  observer.observe(svg);
  cleanup(() => observer.disconnect());
});
const projected = computed(() => cityMap(story.value?.cities.list || [], mapSize.value.w, mapSize.value.h, activeCityId.value));
const routePath = computed(() => {
  const data = story.value?.cities;
  if (!data) return '';
  const byId = new Map(projected.value.nodes.map(c => [c.id, c]));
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
    const bend = Math.min(19, len * 0.1) * (i % 2 === 0 ? 1 : -1);
    const cx = mx - (dy / len) * bend;
    const cy = my + (dx / len) * bend;
    d += ` Q ${cx.toFixed(1)} ${cy.toFixed(1)} ${q.x} ${q.y}`;
  }
  return d;
});
watch(routePath, measureMapRoute);
const selectCity = (id: string) => {
  const data = story.value?.cities;
  if (!data) return;
  if (!data.list.some((c) => c.id === id)) return;
  activeCityId.value = id;
  nextTick(() => {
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
const stepCity = (step: number) => {
  const list = stations.value;
  if (!list.length) return;
  const index = list.findIndex(c => c.id === activeCityId.value);
  selectCity(list[(index + step + list.length) % list.length].id);
};
const ticketIndex = ref(0);
const ticket = computed(() => story.value?.cities.tickets[ticketIndex.value]);
const longestTicket = computed(() => {
  const list = story.value?.cities.tickets || [];
  return list.reduce((best, t, i) => t.km > list[best].km ? i : best, 0);
});
const ticketBadge = computed(() => ticketIndex.value === 0 ? '首张车票'
  : ticketIndex.value === longestTicket.value ? '最远的一趟'
  : ticketIndex.value === (story.value?.cities.tickets.length || 0) - 1 ? '年末一程' : '年度纪念');
const turnTicket = (step: number) => {
  const length = story.value?.cities.tickets.length || 1;
  ticketIndex.value = (ticketIndex.value + step + length) % length;
};
const printChoices = ref<Record<string, number>>({});
const printOptions = (c: AnnualStoryData['cities']['list'][number]) =>
  [c.cover, ...(c.alternates || [])].filter((f): f is AnnualStoryAsset => !!f && canShow(f));
const polaroidCities = computed(() => stations.value.flatMap(c => {
  const options = printOptions(c);
  if (!options.length) return [];
  return [{ ...c, cover: options[(printChoices.value[c.id] || 0) % options.length]! }];
}));
const swapPrint = (id: string) => {
  printChoices.value[id] = (printChoices.value[id] || 0) + 1;
};
const compactAlbum = useMediaQuery('(max-width: 680px)');
const batchSize = computed(() => !demo && compactAlbum.value ? 9 : 24);
const batchIndex = ref(0);
const batchCount = computed(() => Math.max(1, Math.ceil(polaroidCities.value.length / batchSize.value)));
const printBatch = computed(() => polaroidCities.value.slice(batchIndex.value * batchSize.value, (batchIndex.value + 1) * batchSize.value));
const turnBatch = (step: number) => {
  batchIndex.value = (batchIndex.value + step + batchCount.value) % batchCount.value;
};
watch(batchCount, () => { batchIndex.value = 0; });
const wallElement = ref<HTMLElement>();
const { width: wallWidth, height: wallHeight } = useElementSize(wallElement);
const wallLayout = computed(() => {
  // The site's curated set uses a full-sheet CSS grid. Personal albums have variable row lengths.
  if (demo) return printBatch.value.map(city => ({ city, style: {} }));
  return postcardLayout(printBatch.value, wallWidth.value, wallHeight.value).map(({ city, x, y, width, angle }) => ({
    city, style: { left: x+'px', top: y+'px', width: width+'px', transform: 'translate(-50%,-50%) rotate('+angle+'deg)' },
  }));
});

/* ================================ Timeline ================================= */
const missing = ref(new Set<string>());
const canShow = (frame: { src: string }) => Boolean(frame.src) && !missing.value.has(frame.src);
const markMissing = (frame?: { src: string } | null) => {
  if (frame) missing.value.add(frame.src);
};
const revisit = computed(() => {
  const item = timeline.value?.revisit;
  return item?.frames.length === 2 && item.frames.every(canShow) ? item : null;
});
watch(revisit, item => {
  if (!item && currentPageId.value === 'revisit') goToPage(sections.value.rhythm ? 'rhythm' : 'overview');
});
const timelineYears = computed(() => (timeline.value?.years || []).map(y => ({
  ...y, topPhotos: y.topPhotos.filter(canShow).slice(0, 5),
})));
const peakYear = computed(() => timelineYears.value.reduce((best, y) => y.activeDays > best.activeDays ? y : best));
const YEAR_COLORS = ['#FF8654', '#F2C36B', '#ACCCB1', '#8EBBD7', '#E4D2BD'];
const yearColor = (i: number) => YEAR_COLORS[i % YEAR_COLORS.length];
const dayRatio = (y: { year: number; activeDays: number }) =>
  `${100 * y.activeDays / (new Date(y.year, 1, 29).getMonth() === 1 ? 366 : 365)}%`;
const colorFrames = computed(() => (activeColor.value?.examples || []).filter(canShow));
const personFrames = computed(() => {
  const p = story.value?.person;
  return p ? [p.cover, ...p.gallery].filter(canShow) : [];
});
const companions = computed(() => story.value?.companions || []);
const companionIndex = ref(0);
const sharedIndex = ref(0);
const companion = computed(() => companions.value[companionIndex.value]);
const sharedTitle = computed(() => {
  const name = companion.value?.name;
  return name ? (story.value?.person ? '和' : '') + name + '的合影' : '镜头里的我们';
});
const sharedFrames = computed(() => {
  const p = companion.value;
  return p ? [p.cover, ...p.gallery].filter(canShow) : [];
});
const sharedCover = computed(() => sharedFrames.value[sharedIndex.value] || sharedFrames.value[0]);
const closingFrames = computed(() => {
  const st = story.value;
  if (!st) return [];
  const [first, last] = st.outro.bookends || [];
  return Array.from(new Map([first, ...st.photos.gallery, st.hero.cover, last]
    .filter((p): p is AnnualStoryAsset => !!p && canShow(p))
    .map(p => [p.src, p])).values()).sort((a, b) => a.dateDot.localeCompare(b.dateDot));
});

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
const activePrint = computed(() => printBatch.value[lightboxIndex.value]);
const lbCloseRef = ref<HTMLButtonElement | null>(null);
type GallerySource = 'annual' | 'prints' | 'revisit' | 'day';
const gallerySource = ref<GallerySource>('annual');
const allPhotos = computed(() => {
  if (gallerySource.value === 'day') {
    return (story.value?.calendar.frames || []).map(f => ({ ...f, title: '这一天', meta: f.dateFull || f.dateDot, desc: '' }));
  }
  if (gallerySource.value === 'revisit') {
    return (revisit.value?.frames || []).map(f => ({ ...f, title: '故地重访', meta: f.dateDot, desc: '' }));
  }
  if (gallerySource.value === 'prints') {
    return printBatch.value.map(c => ({ ...c.cover, title: c.name, meta: c.cover.dateDot, desc: '' }));
  }
  return story.value?.photos.lightbox || [];
});
const openPrint = (index: number) => openLightbox(index, 'prints');
const setFrame = (src: string) => {
  const selected = originalPhotos.candidates.find(c => c.src === src);
  if (selected && story.value?.photos.feature.src !== src) pickFeature(selected.id);
};
const currentLightbox = computed(() => allPhotos.value[lightboxIndex.value]);
let lbTouchX: number | null = null;

const openLightbox = (index: number, source: GallerySource = 'annual') => {
  gallerySource.value = source;
  if (!allPhotos.value.length) return;
  lightboxIndex.value = Math.max(0, Math.min(index, allPhotos.value.length - 1));
  lightboxOpen.value = true;
  nextTick(() => lbCloseRef.value?.focus());
};
const closeLightbox = () => {
  gallerySource.value = 'annual';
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
const showName = ref(false);
const showDetails = ref(false);
const messages = ref({ together: '', frame: '' });
const currentMessage = computed(() => {
  const style = posterStyle.value;
  return style === 'together' || style === 'frame' ? messages.value[style] : '';
});
const posterStyleList = computed(() => (Object.keys(POSTER_STYLES) as PosterStyleId[])
  .filter(id => {
    if (id === 'palette' || id === 'wallpaper') return !!story.value?.palette.colors.length;
    if (id === 'persona') return sections.value.persona;
    if (id === 'person') return !hidePerson.value && !!personFrames.value.length;
    if (id === 'together') return !hidePerson.value && !!sharedCover.value;
    if (id === 'rail') return !!ticket.value;
    if (id === 'prints') return !!printBatch.value.length;
    if (id === 'duet') return posterPair.value.length === 2;
    if (id === 'years') return timelineYears.value.length >= 2;
    if (id === 'cities') return !!story.value?.totals.cities;
    return true;
  }).map(id => ({ id, ...POSTER_STYLES[id] })));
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
    row('留下照片的城市', 'CITIES', prev.cities, cur.cities),
    row('有照片的日子', 'DAYS', prev.activeDays, cur.activeDays),
    row('车票里程', 'KM', prev.distanceKm, cur.distanceKm),
    {
      label: '拍得最多的月份', en: 'PEAK MONTH',
      prev: prev.peakMonth ? MONTH_CN[prev.peakMonth - 1] : '—',
      cur: cur.peakMonth ? MONTH_CN[cur.peakMonth - 1] : '—',
      delta: prev.peakMonth === cur.peakMonth ? '没变' : '换了',
      tone: 'flat',
    },
  ];
});
const showLedger = ref(false);
const pairIndex = ref(0);
const pairs = computed(() => (compare.value?.pairs || []).filter(p => p.length === 2 && p.every(canShow)));
const pair = computed(() => pairs.value[pairIndex.value] || pairs.value[0] || []);
const posterPair = computed(() => currentPageId.value === 'revisit' && revisit.value ? revisit.value.frames : pair.value);
watch([sharedCover, posterPair, printBatch, ticket, personFrames], () => { posterThumbsDone.value = false; });
watch(pairs, (items) => { if (pairIndex.value >= items.length) pairIndex.value = 0; });
const sameDate = computed(() => pair.value.length === 2 && pair.value[0].dateShort === pair.value[1].dateShort);
const posterImageCache = new Map<string, Promise<HTMLImageElement | null>>();
const loadPosterImage: PosterImageLoader = (src: string) => {
  if (!src) return Promise.resolve(null);
  const cached = posterImageCache.get(src);
  if (cached) return cached;
  const promise = (async () => {
    let url = src;
    const m = src.match(/\/api\/medias\/([^/]+)\/([^/]+)\/thumbnail/);
    if (m && 'api' in props.source) {
      const dataUrl = await props.source.api.getAnnualStoryPhotoBase64(m[1], m[2], 'medium');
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

const kickPoster = (styleId: PosterStyleId) => {
  const st = story.value;
  const canvas = posterCanvasRef.value;
  if (!canvas || !st) return;
  const seq = ++posterSeq;
  // Late image loads must never overwrite a more recent privacy choice.
  const buffer = document.createElement('canvas');
  canvas.getContext('2d')?.clearRect(0, 0, canvas.width, canvas.height);
  posterDrawn.value = false;
  posterBusy.value = true;
  mainDraw = renderAnnualStoryPoster(buffer, styleId, st, loadPosterImage, 1, {
    timeline: timeline.value, portraits: personFrames.value, companion: companion.value, shared: sharedCover.value, ticket: ticket.value, prints: printBatch.value, pair: posterPair.value,
    showName: showName.value, showDetails: showDetails.value, message: currentMessage.value,
  }).then(async () => {
    await nextTick();
    if (seq !== posterSeq) return;
    canvas.width = buffer.width;
    canvas.height = buffer.height;
    const context = canvas.getContext('2d');
    if (!context) throw new Error('画布不可用');
    context.drawImage(buffer, 0, 0);
    posterDrawn.value = true;
  }).catch(() => {
    if (seq !== posterSeq) return;
    canvas.getContext('2d')?.clearRect(0, 0, canvas.width, canvas.height);
    posterImageCache.clear();
    showToast('海报生成失败，请重试或换一张照片');
  }).finally(() => {
    if (seq === posterSeq) posterBusy.value = false;
  });
};
watch([showName, showDetails, currentMessage], () => {
  if (posterOpen.value) kickPoster(posterStyle.value);
});

const setPosterStyle = (id: PosterStyleId) => {
  if (posterStyle.value === id) return;
  const next = POSTER_STYLES[id] ? id : 'classic';
  posterStyle.value = next;
  showName.value = showDetails.value = false;
  kickPoster(next);
};

const drawPosterThumbs = async () => {
  const st = story.value;
  if (posterThumbsDone.value || !st || !posterModalRef.value) return;
  posterThumbsDone.value = true;
  const canvases = posterModalRef.value.querySelectorAll<HTMLCanvasElement>('.poster-thumb');
  for (const canvas of Array.from(canvases)) {
    const id = canvas.dataset.thumb as PosterStyleId;
    if (!POSTER_STYLES[id]) continue;
    try {
      await renderAnnualStoryPoster(canvas, id, st, loadPosterImage, 1 / 4, {
        timeline: timeline.value, portraits: personFrames.value, companion: companion.value, shared: sharedCover.value, ticket: ticket.value, prints: printBatch.value, pair: posterPair.value,
      });
    } catch {
      // One unavailable image should not prevent independent templates from rendering.
      canvas.getContext('2d')?.clearRect(0, 0, canvas.width, canvas.height);
      posterThumbsDone.value = false;
    }
  }
};
const retryPoster = () => {
  posterImageCache.clear();
  kickPoster(posterStyle.value);
  void drawPosterThumbs();
};
watch(posterStyleList, () => {
  posterThumbsDone.value = false;
  if (posterOpen.value) nextTick(drawPosterThumbs);
});

const openCard = (style: PosterStyleId) => {
  posterStyle.value = style;
  void openPoster();
};
const openPoster = async () => {
  if (!story.value) return;
  showName.value = showDetails.value = false;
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
  if (!posterStyleList.value.some(s => s.id === posterStyle.value)) posterStyle.value = 'classic';
  kickPoster(posterStyle.value);
  alignPosterStrip(false);
  if (!posterThumbsDone.value) void drawPosterThumbs();
  nextTick(() => posterCloseRef.value?.focus());
};

const closePoster = () => {
  posterOpen.value = false;
  posterBusy.value = false;
  ++posterSeq;
  if (posterLastFocus && typeof posterLastFocus.focus === 'function') {
    posterLastFocus.focus();
  }
};

const posterIndex = computed(() => posterStyleList.value.findIndex(s => s.id === posterStyle.value));
const stepPoster = (step: number) => {
  const styles = posterStyleList.value;
  if (styles.length) setPosterStyle(styles[(posterIndex.value + step + styles.length) % styles.length].id);
};
const alignPosterStrip = (animate: boolean) => {
  const active = posterModalRef.value?.querySelector<HTMLButtonElement>('.poster-style.is-active');
  if (!active || !posterOpen.value) return;
  const strip = active.parentElement!;
  const itemWidth = active.offsetWidth + parseFloat(getComputedStyle(strip).columnGap);
  strip.scrollTo({ left: Math.max(0, posterIndex.value - 1) * itemWidth, behavior: animate && !reduceMotion ? 'smooth' : 'auto' });
  if (document.activeElement?.closest('.poster-styles')) active.focus({ preventScroll: true });
};
watch(posterStyle, () => nextTick(() => alignPosterStrip(true)));
let wheelAt = 0;
let wheelDelta = 0;
let lastSwitch = -Infinity;
const onPosterWheel = (e: WheelEvent) => {
  if (e.ctrlKey || e.metaKey) return;
  const dialog = e.currentTarget as HTMLElement;
  const horizontal = Math.abs(e.deltaX) > Math.abs(e.deltaY);
  if (!horizontal && dialog.scrollHeight > dialog.clientHeight + 2 &&
      !(e.target as Element).closest('.poster-styles,.poster-preview,.style-nav')) return;
  e.preventDefault();
  const now = performance.now();
  const delta = (horizontal ? e.deltaX : e.deltaY) * (e.deltaMode ? 40 : 1);
  if (now - wheelAt > 150 || delta * wheelDelta < 0) wheelDelta = 0;
  wheelAt = now;
  if (now - lastSwitch < 215) return;
  wheelDelta += delta;
  if (Math.abs(wheelDelta) < 32) return;
  stepPoster(Math.sign(wheelDelta));
  wheelDelta = 0;
  lastSwitch = now;
};
let swipe: Touch | undefined;
const startPosterSwipe = (e: TouchEvent) => {
  swipe = e.touches.length === 1 && !(e.target as Element).closest('input,label') ? e.touches[0] : undefined;
};
const endPosterSwipe = (e: TouchEvent) => {
  if (!swipe) return;
  const dx = swipe.clientX - e.changedTouches[0].clientX;
  const dy = swipe.clientY - e.changedTouches[0].clientY;
  swipe = undefined;
  if (Math.abs(dx) > Math.max(34, Math.abs(dy) * 1.4)) stepPoster(Math.sign(dx));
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
  if (!posterDrawn.value || posterBusy.value) return;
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
    showToast('已开始下载海报');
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
  const st = story.value;
  if (!st) return;
  const person = st.person;
  const captions: Partial<Record<PosterStyleId, string>> = {
    person: person ? `这一年的我 · ${year.value}` : '',
    together: showName.value && companion.value?.name ? sharedTitle.value : `${year.value}，镜头里的我们。`,
    rail: `${year.value}，在路上。`,
    prints: `${year.value}，照片里的城市。`,
    palette: `${year.value} 年的颜色 · ${st.palette.colors.filter(c => c.pct).map(c => c.name).join('、')}`,
    persona: `我的 ${year.value} 相册印记 · ${st.persona.flatName} ${st.persona.tags.join(' ')}`,
    cities: `${year.value} 年，我在 ${st.totals.cities} 座城市留下了照片。`,
    years: `有 ${timeline.value?.totalActiveDays} 天，留下了照片。`,
    duet: posterPair.value.map(p => showDetails.value ? p.dateDot : p.dateDot.slice(0, 4)).join(' → ') + (currentPageId.value === 'revisit' ? '，故地重访。' : sameDate.value ? '，同一天，不同年。' : '，那一年，这一年。'),
    frame: showDetails.value ? st.photos.feature.title : `我的 ${year.value}`,
  };
  const text = [captions[posterStyle.value] || st.outro.shareText, currentMessage.value].filter(Boolean).join('\n');
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      showToast('配文已复制');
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
    if (!document.execCommand('copy')) throw new Error('copy failed');
    showToast('配文已复制');
  } catch {
    window.prompt('请手动复制配文', text);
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
    if (e.ctrlKey || e.altKey || e.metaKey || e.target instanceof HTMLInputElement) return;
    if (e.key === 'ArrowLeft') seekReel(reelIndex.value - 1);
    else if (e.key === 'ArrowRight') seekReel(reelIndex.value + 1);
    else if (e.key === 'Escape') seekReel(reel.value.length);
    else if (e.target instanceof HTMLButtonElement) return;
    else if (e.key === ' ') toggleReel();
    else if (e.key === 'Enter') closeWall();
    else return;
    e.preventDefault();
    return;
  }
  if (chapterDialog.value?.open || pickerDialog.value?.open) return;
  if (e.target instanceof HTMLSelectElement) return;
  if (posterOpen.value) {
    if (e.key === 'Escape') closePoster();
    else if (!(e.target instanceof HTMLInputElement) && ['ArrowLeft', 'ArrowRight'].includes(e.key)) {
      e.preventDefault();
      stepPoster(e.key === 'ArrowRight' ? 1 : -1);
    }
    return;
  }
  if (lightboxOpen.value) {
    if (e.key === 'Escape') closeLightbox();
    else if (e.key === 'ArrowLeft') stepLightbox(-1);
    else if (e.key === 'ArrowRight') stepLightbox(1);
    return;
  }
  if (!story.value || wallVisible.value || scrollLocked.value) return;
  if (e.target instanceof Element && e.target.closest('.chart') && ['ArrowLeft','ArrowRight'].includes(e.key)) return;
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

const onVisibilityChange = () => {
  if (document.hidden) stopPlayerTimer();
  else schedulePlayer();
};
const onWindowResize = () => {
  if (posterOpen.value) alignPosterStrip(false);
  measureMapRoute();
  scheduleFit();
};

// The wall fills in parallel with up to five stills, independent of library size.
watch([wallOn, wallDone, reelPaused, currentFrame], ([on, done, paused, frame], _, cleanup) => {
  if (!on || done || paused || !frame) return;
  let elapsed = 0;
  let waiting = 0;
  const timer = window.setInterval(() => {
    if (document.hidden) return;
    if (waiting < 1000 && !reelLoaded.has(frame.src)) {
      waiting += 100;
      return;
    }
    elapsed += 100;
    if (elapsed >= 1600) reelIndex.value = nextSpotlight.value;
  }, 100);
  cleanup(() => window.clearInterval(timer));
});
watch([currentPageId, playerPlaying, scrollLocked], ([id, playing, locked], _, cleanup) => {
  if (!playing || locked || reduceMotion) return;
  const step = id === 'cities' && stations.value.length > 1 ? () => stepCity(1)
    : id === 'prints' && batchCount.value > 1 ? () => turnBatch(1)
    : id === 'rail' && story.value && story.value.cities.tickets.length > 1 ? () => turnTicket(1) : null;
  if (!step) return;
  const timer = window.setInterval(() => { if (!document.hidden) step(); }, 4200);
  cleanup(() => window.clearInterval(timer));
});
watch([playerRef, story, timeline, showTimeline, compare, showLedger, pair, companion, sharedFrames, personFrames, activeColor, closingFrames, () => chapters.value.length], () => nextTick(fitActivePage));

onMounted(() => {
  window.addEventListener('keydown', onWindowKeydown, true);
  document.addEventListener('visibilitychange', onVisibilityChange);
  window.addEventListener('resize', onWindowResize, { passive: true });
  void loadReport();
  nextTick(fitActivePage);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => fitActivePage());
});

onBeforeUnmount(() => {
  ++reportRequest;
  window.removeEventListener('keydown', onWindowKeydown, true);
  document.removeEventListener('visibilitychange', onVisibilityChange);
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
