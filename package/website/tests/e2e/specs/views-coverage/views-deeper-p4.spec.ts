import { type Page, type Route } from "@playwright/test"
import { test, expect } from "../../fixtures/auth-page"

/**
 * /annual-report 年度相册报告（Vue 页面）E2E：全部 mock API，不依赖真实相册数据。
 * 覆盖：无可用照片空态、完整故事渲染（动态照片墙 -> 章节内容 -> 交互）、接口失败错误态。
 */
test.describe.configure({ mode: "serial" })

const ok = (data: unknown) => ({ status: 200, body: JSON.stringify({ code: 0, msg: "success", data }) })

// 1x1 transparent PNG：避免真实缩略图依赖
const IMG =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2K5sAAAAASUVORK5CYII="

const months = Array.from({ length: 12 }, (_, i) => ({
  m: i + 1,
  count: i === 4 ? 30 : i === 6 ? 12 : i < 4 ? 4 : 2,
  note: i === 4 ? "全年最多，拍了 30 张，占 30%" : i === 6 ? "拍了 12 张，占全年 12%" : "拍了 5 张，占全年 5%",
}))

const yearStats = {
  photos: 100,
  videos: 2,
  cities: 2,
  distanceKm: 1234,
  tickets: 1,
  unlocated: 10,
  located: 90,
  totalPhotosAll: 120,
}

const fakeStory = {
  meta: { year: 2026, generatedAt: "2026-12-31T00:00:00+08:00", totalPhotosAll: 120 },
  totals: yearStats,
  wall: {
    items: [
      { src: IMG, width: 1200, height: 900, alt: "照片 1", dateShort: "05.20", date: "2026-05-20", dateDot: "2026.05.20", no: "01", sub: "上海", label: "外滩日落", ratio: "wide" },
      { src: IMG, width: 900, height: 1200, alt: "照片 2", dateShort: "07.18", date: "2026-07-18", dateDot: "2026.07.18", no: "02", sub: "北京", label: "胡同夏天", ratio: "tall" },
    ],
    count: 2,
    sub: "从这一年的照片里，挑出了 2 张最想给你看的",
    total: 100,
    kicker: "TRAILSNAP ANNUAL WALL / 2026",
  },
  hero: {
    cover: { src: IMG, width: 1200, height: 900, alt: "封面照片", caption: "外滩日落", date: "2026.05.20", dateDot: "20" },
    coverSub: { src: IMG, width: 900, height: 1200, alt: "副封面照片", caption: "胡同夏天", date: "2026.07.18", dateDot: "18" },
    lede: "又到年底了，把你 2026 年拍的照片重新翻了一遍",
    volume: "VOL. 04",
    sideNote: "TRAILSNAP LOCAL ARCHIVE · 100 FRAMES · 2026",
    stageNote: "2 FRAMES / 2 CITIES / 1,234 KM",
  },
  overview: {
    kicker: "来看看你 2026 年拍了多少",
    subline: "90 天里拍了 100 张，平均每天 1 张，拍得最多的是风景、人物",
    stamp: "ROLL 100 / X100 / 2026",
    collage: [
      { src: IMG, width: 1200, height: 900, alt: "拼贴 1", caption: "05.20 / 外滩日落" },
      { src: IMG, width: 900, height: 1200, alt: "拼贴 2", caption: "07.18 / 胡同夏天" },
      { src: IMG, width: 1200, height: 900, alt: "拼贴 3", caption: "10.01 / 国庆清晨" },
    ],
    stats: [
      { idx: "A", label: "PHOTOS / 照片", value: 100, display: "100", unit: "张", desc: "相册里共 120 张照片，差不多每 1 张就有 1 张来自 2026。" },
      { idx: "B", label: "CITIES / 城市", value: 2, display: "2", unit: "座", desc: "从上海到北京，2 座城市留下了带坐标的照片。" },
      { idx: "C", label: "ON THE ROAD / 在路上", value: 1234, display: "1,234", unit: "公里", desc: "1 张车票，替你记下了出发的日期。" },
      { idx: "D", label: "TICKETS / 车票", value: 1, display: "1", unit: "张", desc: "每一张车票，都是一次出发的证据。" },
    ],
    ticker: [
      { value: "120", label: "张照片 全部" },
      { value: "100", label: "张 走进 2026" },
      { value: "1,234", label: "公里 在路上" },
    ],
  },
  months,
  calendar: {
    activeDays: 3,
    days: ["2026-05-20", "2026-07-18", "2026-10-01"],
    bestDay: "05.20",
    bestDayCount: 18,
  },
  rhythm: {
    peakIdx: 4,
    peakMonthName: "五月",
    peakCount: 30,
    peakShare: 30,
    aside: "五月拍了 30 张，占全年的 30%",
    peakLabel: "MAY / 30 张",
    peakNote: "全年最多，拍了 30 张，占 30%",
    max: 30,
    insights: [
      { top: "TOP HOUR", b: "13:00", val: "26", unit: "%", title: "的照片是在 13:00 拍的", desc: "这一小时一共拍了 26 张，中午拍照最多" },
      { top: "BUSIEST DAY", b: "05.20", val: "18", unit: "张", title: "拍得最多的一天", desc: "这天一共拍了 18 张" },
      { top: "WEEKEND", b: "周末", val: "56", unit: "%", title: "的照片是在周末拍的", desc: "周六周日一共拍了 56 张" },
    ],
  },
  palette: {
    headlineHtml: "今年拍的照片<br><em>偏冷</em>",
    aside: "从 100 张照片的颜色来看，最常出现的是午夜黑、雾霭蓝、松针绿",
    metaRight: "READ FROM 100 PHOTOS",
    tempChip: { label: "COOL TONE", value: "37%", note: "冷色更多一些" },
    colors: [
      { key: "midnight", name: "午夜黑", hex: "#1D2328", fg: "#FAF6EE", pct: 40, en: "MIDNIGHT", text: "夜色、桥影和关灯后的窗，是你照片里最多的暗色，有 40 张照片以它为主色", where: "5月 · 上海 · 风景" },
      { key: "mist", name: "雾霭蓝", hex: "#8FAFC7", fg: "#161411", pct: 25, en: "MIST BLUE", text: "湖面、海雾和傍晚的天空，拍出来总是这种蓝，有 25 张照片以它为主色", where: "7月 · 北京 · 旅行" },
    ],
  },
  cities: {
    metaRight: "2 CITIES / 1,234 KM",
    headlineHtml: '<span class="num-serif">2</span> 座城市，<br>1,234 公里',
    intro: "从上海到北京，你在 2 座城市拍了带位置的照片，还有 10 张没有记录地点",
    list: [
      { id: "shanghai", name: "上海", en: "SHANGHAI", x: 620, y: 360, pos: "top", lx: 0, ly: 0, major: true, photos: 60, days: 10, share: 60, coord: "31.23°N / 121.47°E", tags: ["风景", "旅行", "夜景"], note: "在上海拍了 60 张照片，有 10 天都在拍；拍得最多的是风景、旅行、夜景" },
      { id: "beijing", name: "北京", en: "BEIJING", x: 540, y: 220, pos: "right", lx: 0, ly: 0, major: false, photos: 40, days: 6, share: 40, coord: "39.90°N / 116.40°E", tags: ["人物", "美食"], note: "在北京拍了 40 张照片，有 6 天都在拍；拍得最多的是人物、美食" },
    ],
    route: ["shanghai", "beijing"],
    defaultId: "shanghai",
    extremes: [
      { label: "最北 / NORTH", city: "北京", val: "39.9°N" },
      { label: "最南 / SOUTH", city: "上海", val: "31.2°N" },
      { label: "最西 / WEST", city: "北京", val: "116.4°E" },
      { label: "最东 / EAST", city: "上海", val: "121.5°E" },
    ],
    far: { label: "拍得最多的一座城", value: "60 张", sub: "上海 · 占全年的 60%" },
    mapLabel: "2026 · 2 CITIES · 1,234 KM",
    mapCoord: "31.23°N / 121.47°E",
    legendText: "1 张车票 · 1,234 公里",
    tickets: [],
  },
  photos: {
    feature: {
      id: "feature-1",
      src: IMG,
      width: 1200,
      height: 800,
      alt: "年度照片：外滩的日落",
      dateDot: "20",
      dateFull: "2026.05.20",
      code: "FRAME 8F2A",
      title: "外滩的日落",
      titleHtml: "外滩的<em>日落</em>",
      desc: "傍晚的光落在江面上，你把这一刻留了下来。",
      captionLeft: "上海 · 2026.05.20",
      captionRight: "外滩 · 2026.05.20",
      dateLine: "2026.05.20 / 18:30 / 上海",
      exif: ["1200×800", "3:2"],
      foot: ["拍下于 <b>2026.05.20</b>", "入选 <b>年度精选</b>", "来自 <b>100</b> 张照片"],
      note: "被保存下来的傍晚",
    },
    gallery: [
      { src: IMG, width: 900, height: 1200, alt: "胡同夏天", title: "胡同夏天", desc: "树影落在砖墙上。", tag: "城市", date: "2026.07.18", dateDot: "18" },
    ],
    lightbox: [
      { src: IMG, alt: "外滩的日落", title: "外滩的日落", desc: "傍晚的光落在江面上，你把这一刻留了下来。", meta: "2026.05.20 · 上海 · #风景" },
      { src: IMG, alt: "胡同夏天", title: "胡同夏天", desc: "树影落在砖墙上。", meta: "2026.07.18 · 北京 · #城市" },
    ],
    selectedCount: 2,
    metaRight: "2 SELECTED FROM 100",
    candidates: [
      {
        id: "feature-1",
        src: IMG,
        width: 1200,
        height: 800,
        alt: "年度照片：外滩的日落",
        dateDot: "20",
        dateFull: "2026.05.20",
        code: "FRAME 8F2A",
        title: "外滩的日落",
        titleHtml: "外滩的<em>日落</em>",
        desc: "傍晚的光落在江面上，你把这一刻留了下来。",
        captionLeft: "上海 · 2026.05.20",
        captionRight: "外滩 · 2026.05.20",
        dateLine: "2026.05.20 / 18:30 / 上海",
        exif: ["1200×800", "3:2"],
        foot: ["拍下于 <b>2026.05.20</b>"],
        note: "被保存下来的傍晚",
      },
      {
        id: "feature-2",
        src: IMG,
        width: 900,
        height: 1200,
        alt: "年度照片候选：胡同夏天",
        dateDot: "18",
        dateFull: "2026.07.18",
        code: "FRAME 1C7B",
        title: "胡同夏天",
        titleHtml: "胡同<em>夏天</em>",
        desc: "树影落在砖墙上。",
        captionLeft: "北京 · 2026.07.18",
        captionRight: "胡同 · 2026.07.18",
        dateLine: "2026.07.18 / 14:00 / 北京",
        exif: ["900×1200", "3:4"],
        foot: ["拍下于 <b>2026.07.18</b>"],
        note: "树影落在砖墙上",
      },
    ],
  },
  persona: {
    nameHtml: "生活的<br>广角镜",
    flatName: "生活的广角镜",
    en: "The Wide-Angle Wanderer",
    desc: "你既会拍远方的山和海，也会认真拍身边的猫、狗和一顿饭，风景和日常都没落下",
    tags: ["#爱拍风景", "#爱拍日常", "#周末出门"],
    serial: "NO. TS-2026-0100",
    radar: [
      { label: "光影感知", value: 78 },
      { label: "色彩敏锐", value: 83 },
      { label: "冒险指数", value: 79 },
      { label: "日常偏爱", value: 72 },
      { label: "情绪浓度", value: 74 },
    ],
    facts: [
      { value: "5月", label: "峰值月" },
      { value: "13:00", label: "峰值时刻" },
      { value: "2", label: "座城市" },
    ],
    keywords: ["风景", "日常"],
    quote: "远方和日常，你都拍得挺多",
    disclaimer: "只是根据这一年的照片算出来的，图个乐就好",
  },
  outro: {
    footNote: "© 2026 TrailSnap · 基于你的本地相册数据生成 · 共 100 张照片",
    strip: [
      { zh: "继续出发", en: "GO SOMEWHERE" },
      { zh: "多抬头", en: "LOOK UP MORE" },
      { zh: "常见面", en: "SEE YOU SOON" },
      { zh: "慢一点", en: "TAKE IT SLOW" },
      { zh: "保持好奇", en: "STAY CURIOUS" },
      { zh: "2027 见", en: "NEXT ROLL" },
    ],
    shareText: "我的 TrailSnap 2026 年度报告\n拍了 100 张照片，走过 2 座城市，走了 1,234 公里",
  },
}

type MockOpts = { emptyYears?: boolean; failAll?: boolean; storyYear2025?: boolean }

const yearBrief = (year: number) => ({
  year,
  photos: 100,
  screenshots: 0,
  videos: 2,
  activeDays: 90,
  cities: 2,
  located: 90,
  peakMonth: 5,
  distanceKm: 1234,
  keywords: ["风景", "日常"],
})

async function mockAnnualStoryApis(page: Page, opts: MockOpts = {}) {
  const fail = { status: 500, contentType: "application/json", body: JSON.stringify({ code: 500, msg: "e2e forced failure" }) }
  const storyFor = (year: number) =>
    year === 2025
      ? {
          ...fakeStory,
          meta: { ...fakeStory.meta, year: 2025 },
          hero: { ...fakeStory.hero, lede: "这是 2025 年的备用故事。" },
        }
      : fakeStory
  await page.route("**/api/annual-report/story**", (route: Route) => {
    if (opts.failAll) return route.fulfill(fail)
    const url = new URL(route.request().url())
    const path = url.pathname
    if (path.endsWith("/story/years")) {
      if (opts.emptyYears) return route.fulfill(ok({ years: [], latestYear: null }))
      return route.fulfill(ok({ years: [2026, 2025], latestYear: 2026 }))
    }
    const reqYear = Number(url.searchParams.get("year") || 2026)
    if (path.endsWith("/story/wall")) {
      // 轻量照片墙载荷：首屏先出图，完整故事随后到达。
      return route.fulfill(ok({ year: reqYear, wall: storyFor(reqYear).wall }))
    }
    if (path.endsWith("/story/timeline")) return route.fulfill(ok(null))
    if (path.endsWith("/story/compare")) {
      return route.fulfill(ok({ year: reqYear, previousYear: null, current: yearBrief(reqYear), previous: null, newCities: [], goneCities: [] }))
    }
    return route.fulfill(ok(storyFor(reqYear)))
  })
}

/** 年度剪影开始后出现「走进 YYYY」，点击后幕布落下、报告播放器接管。 */
async function enterReportFromWall(page: Page) {
  const wall = page.locator(".wall-intro")
  await expect(wall).toBeVisible({ timeout: 15_000 })
  const enter = page.locator("#wallEnter")
  await expect(enter).toBeVisible({ timeout: 10_000 })
  await enter.click()
  await expect(wall).toHaveCount(0, { timeout: 5_000 })
}

test.describe("AnnualReport 年度相册报告 @views-coverage", () => {
  test("没有可用年份 -> 渲染空态与去上传照片按钮", async ({ authedPage: page }) => {
    await mockAnnualStoryApis(page, { emptyYears: true })
    await page.goto("/annual-report")
    await expect(page.getByText("相册里还没有照片")).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole("button", { name: "去上传照片" })).toBeVisible()
  })

  test("完整年度故事 -> 照片墙入场后逐页翻动播放至结尾与各章交互", async ({ authedPage: page }) => {
    await mockAnnualStoryApis(page)
    await page.goto("/annual-report")

    // 入场照片墙：无标题栏与进度条，4:3 精选墙连续回放，播完停在完整照片墙，支持重播。
    const wall = page.locator(".wall-intro")
    await expect(wall).toBeVisible({ timeout: 15_000 })
    await expect(page.locator(".wall-head")).toHaveCount(0)
    await expect(page.locator(".reel-progress")).toHaveCount(0)
    await expect(page.locator(".wall-card")).toHaveCount(2)
    await expect(page.locator(".reel.mosaic")).toBeVisible({ timeout: 10_000 })
    const mosaicCard = await page.locator(".reel.mosaic .wall-card").first().boundingBox()
    expect(mosaicCard).not.toBeNull()
    expect(mosaicCard!.width / mosaicCard!.height).toBeCloseTo(4 / 3, 1)
    await page.getByRole("button", { name: "重播年度剪影" }).click()
    await expect(page.locator(".reel:not(.mosaic) .wall-card")).toHaveCount(2)
    await expect(page.getByText("113 FRAMES", { exact: false })).toHaveCount(0)
    await enterReportFromWall(page)

    // 封面页：报告顶栏与年份切换入口已下线，底部是翻页控制坞。
    const dock = page.locator(".player-dock")
    await expect(dock).toBeVisible()
    await expect(page.locator("#top")).toHaveClass(/is-active/)
    await expect(page.locator(".hero-title")).toContainText("这一年，")
    await expect(page.locator(".hero-year-switch")).toHaveCount(0)
    await expect(page.locator(".site-bar")).toHaveCount(0)
    await expect(page.locator(".dock-count")).toContainText("01")
    // 报告内不再提供 2025 历史报告入口（由首页入口卡承担）。
    await expect(page.getByRole("link", { name: /2025 历史报告/ })).toHaveCount(0)

    // 手动翻页即暂停自动播放，后续按页顺序推进。
    await page.getByRole("button", { name: "暂停自动播放" }).click()
    const next = page.getByRole("button", { name: "下一页" })

    // 01 总览
    await next.click()
    await expect(page.locator("#overview")).toHaveClass(/is-active/)
    await expect(page.locator("#overview")).toContainText("你留下了")
    await expect(page.locator("#overview")).toContainText("100")

    // 02 时间节律：柱状图 12 个月，点击 7 月更新读数
    await next.click()
    await expect(page.locator("#rhythm")).toHaveClass(/is-active/)
    await expect(page.locator("#rhythm")).toContainText("相册最厚的一章")
    await page.locator("#rhythm .bar-col").nth(6).click({ force: true })
    await expect(page.locator("#rhythm .chart-readout")).toContainText("12 张")

    // 03 时光日历：点亮 3 天，最亮的一天 05.20
    await next.click()
    await expect(page.locator("#calendar")).toHaveClass(/is-active/)
    await expect(page.locator("#calendar")).toContainText("你点亮了时光日历上的")
    await expect(page.locator("#calendar .cal-cells .is-lit")).toHaveCount(3)
    await expect(page.locator("#calendar .cal-cells .is-best")).toHaveCount(1)
    await expect(page.locator("#calendar .cal-foot")).toContainText("05.20")
    await expect(page.locator("#calendar .cal-foot")).toContainText("18")

    // 04 年度色彩：切换色块更新颜色故事
    await next.click()
    await expect(page.locator("#palette")).toHaveClass(/is-active/)
    await expect(page.locator("#palette")).toContainText("午夜黑")
    await page.locator("#palette .swatch").nth(1).click({ force: true })
    await expect(page.locator("#palette .color-story h3")).toHaveText("雾霭蓝")

    // 05 城市漫游：点击城市切换详情
    await next.click()
    await expect(page.locator("#cities")).toHaveClass(/is-active/)
    await expect(page.locator("#cities")).toContainText("1,234 公里")
    await page.locator("#cities .city-chip", { hasText: "北京" }).click({ force: true })
    await expect(page.locator("#cities .city-detail h3")).toHaveText("北京")

    // 06 年度照片：点击打开 Lightbox，ESC 关闭
    await next.click()
    await expect(page.locator("#photo")).toHaveClass(/is-active/)
    await expect(page.locator("#photo")).toContainText("外滩的日落")
    await page.locator("#photo .feature-open").click({ force: true })
    await expect(page.locator(".lightbox.is-open")).toBeVisible()
    await expect(page.locator(".lightbox .lb-caption h3")).toHaveText("外滩的日落")
    await page.keyboard.press("Escape")
    await expect(page.locator(".lightbox.is-open")).toHaveCount(0)

    // 07 影像人格
    await next.click()
    await expect(page.locator("#persona")).toHaveClass(/is-active/)
    await expect(page.locator("#persona")).toContainText("生活的")

    // 08 写在最后（无跨年对比数据时停在末页，不再自动翻页）
    await next.click()
    await expect(page.locator("#outro")).toHaveClass(/is-active/)
    await expect(page.locator("#outro")).toContainText("2026 翻完了")
    await expect(page.locator(".dock-count")).toContainText("09 / 09")
    await expect(page.getByRole("button", { name: "下一页" })).toBeDisabled()

    // 控制坞入口：全部年度海报风格可选并切换
    await page.locator(".dock-poster").click()
    await expect(page.locator(".poster-modal.is-open")).toBeVisible()
    const styleCount = await page.locator(".poster-style").count()
    expect(styleCount).toBeGreaterThanOrEqual(4)
    await page.locator(".poster-styles").hover()
    await page.mouse.wheel(0, 120)
    await expect(page.locator(".poster-style.is-active")).toContainText("人格票根")
    await page.keyboard.press("ArrowLeft")
    await expect(page.locator(".poster-style.is-active")).toContainText("经典编辑")
    await page.locator('.poster-style .poster-thumb[data-thumb="midnight"]').click({ force: true })
    await expect(page.locator('.poster-style:has(.poster-thumb[data-thumb="midnight"])')).toHaveClass(/is-active/)
    await page.locator(".poster-close").click()
    await expect(page.locator(".poster-modal.is-open")).toHaveCount(0)
  })

  test("按页翻动支持键盘与章节圆点，手动翻页后暂停自动播放", async ({ authedPage: page }) => {
    await mockAnnualStoryApis(page)
    await page.goto("/annual-report")
    await enterReportFromWall(page)

    await expect(page.locator("#top")).toHaveClass(/is-active/)
    await page.keyboard.press("ArrowRight")
    await expect(page.locator("#overview")).toHaveClass(/is-active/)
    await expect(page.locator(".dock-count")).toContainText("02")
    await page.keyboard.press("End")
    await expect(page.locator("#outro")).toHaveClass(/is-active/)
    await page.keyboard.press("Home")
    await expect(page.locator("#top")).toHaveClass(/is-active/)
    // 章节圆点直达时光日历
    await page.getByRole("button", { name: "第 4 页 时光日历" }).click()
    await expect(page.locator("#calendar")).toHaveClass(/is-active/)
  })

  test("首页 2025 历史入口 -> 以 year=2025 打开对应年份故事且无年份切换", async ({ authedPage: page }) => {
    await mockAnnualStoryApis(page)
    await page.goto("/annual-report?year=2025")
    await expect(page.locator(".wall-intro")).toBeVisible({ timeout: 15_000 })
    await expect(page.locator("#wallEnter")).toBeVisible({ timeout: 10_000 })
    await expect(page.locator("#wallEnter")).toContainText("走进 2025")
    await enterReportFromWall(page)
    await expect(page.locator(".hero-lede")).toContainText("这是 2025 年的备用故事", { timeout: 10_000 })
    await expect(page.locator(".hero-year-switch")).toHaveCount(0)
    await expect(page.locator(".hero-kicker")).toContainText("2025")
  })

  test("2025 历史报告入口 -> 保留原版页面且可返回新报告", async ({ authedPage: page }) => {
    await page.route("**/api/annual-report/**", (route) =>
      route.fulfill({ json: { code: 500, msg: "mock legacy failure", data: null } }),
    )
    await page.goto("/annual-report/2025")
    await expect(page.getByRole("link", { name: "返回年度相册报告" })).toHaveAttribute("href", "/annual-report")
    await expect(page.getByText("时光数据加载失败，请刷新重试")).toBeVisible({ timeout: 15_000 })
  })

  test("接口 500 -> 渲染错误态并可返回首页", async ({ authedPage: page }) => {
    await mockAnnualStoryApis(page, { failAll: true })
    await page.goto("/annual-report")
    await expect(page.getByText("年度报告暂时没能加载出来")).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole("button", { name: "重新加载" })).toBeVisible()
    await expect(page.getByRole("button", { name: "返回首页" })).toBeVisible()
  })
})