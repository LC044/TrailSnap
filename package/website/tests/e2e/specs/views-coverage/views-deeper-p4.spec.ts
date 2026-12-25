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
  note: i === 4 ? "全年最多。五月，你拍下全年 30% 的照片。" : "这一月，你按下几次快门。",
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
    removedSimilar: 3,
    criteria: ["质量分均 91", "记忆均分 86", "2 类题材", "2 座城市", "已过滤 3 张相似"],
    sub: "从 120 张照片里，按质量分、记忆分与题材多样性挑出 2 张，并过滤掉 3 张构图或题材相似的重复照片，挂上这面墙。",
    total: 100,
    kicker: "TRAILSNAP ANNUAL WALL / 2026",
  },
  hero: {
    cover: { src: IMG, width: 1200, height: 900, alt: "封面照片", caption: "外滩日落", date: "2026.05.20", dateDot: "20" },
    coverSub: { src: IMG, width: 900, height: 1200, alt: "副封面照片", caption: "胡同夏天", date: "2026.07.18", dateDot: "18" },
    lede: "有些瞬间，拍照时并不知道它会成为年度记忆。现在，我们把 2026 重新冲洗一遍。",
    volume: "VOL. 04",
    sideNote: "TRAILSNAP LOCAL ARCHIVE · 100 FRAMES · 2026",
    stageNote: "2 FRAMES / 2 CITIES / 1,234 KM",
  },
  overview: {
    kicker: "如果把 2026 摊开，它大概有这么厚——",
    subline: "平均每 3 天，就有 1 次按下快门。大多数时候，你拍的是「风景」与「人物」。",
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
  rhythm: {
    peakIdx: 4,
    peakMonthName: "五月",
    peakCount: 30,
    peakShare: 30,
    aside: "五月，你拍下 30 张照片，占全年的 30%。春天一到，你按快门的频率明显变高了。",
    peakLabel: "MAY / 30 张",
    peakNote: "全年最多",
    max: 30,
    insights: [
      { top: "TOP HOUR", b: "13:00", val: "26", unit: "%", title: "午后是你的黄金时刻", desc: "26% 的照片拍在 13 点这一个小时。" },
      { top: "BUSIEST DAY", b: "05.20", val: "18", unit: "次", title: "最忙的一天", desc: "全年最密集记录落在 05.20。" },
      { top: "WEEKEND", b: "周末", val: "56", unit: "%", title: "周末更爱出门", desc: "照片拍在周六和周日。" },
    ],
  },
  palette: {
    headlineHtml: "今年，你的相册<br><em>偏冷。</em>",
    aside: "我们读完了 100 张照片的颜色。2026 的关键词，是「午夜黑」与「雾霭蓝」。",
    metaRight: "READ FROM 100 PHOTOS",
    tempChip: { label: "COOL TONE", value: "37%", note: "蓝与绿占全年的 37%" },
    colors: [
      { key: "midnight", name: "午夜黑", hex: "#1D2328", fg: "#FAF6EE", pct: 40, en: "MIDNIGHT", text: "夜色、桥影和暗下来的窗，是你相册里最大的一块。有 40 张照片以它为底色。", where: "5月 · 上海 · 风景" },
      { key: "mist", name: "雾霭蓝", hex: "#8FAFC7", fg: "#161411", pct: 25, en: "MIST BLUE", text: "薄雾、海面和清晨的天光，收藏了 25 张照片。", where: "7月 · 北京 · 旅行" },
    ],
  },
  cities: {
    metaRight: "2 CITIES / 1,234 KM",
    headlineHtml: '<span class="num-serif">2</span> 座城市，<br>1,234 公里。',
    intro: "从上海到北京，2 座城市留下了带坐标的照片；还有 10 张照片，没有记录地点。",
    list: [
      { id: "shanghai", name: "上海", en: "SHANGHAI", x: 620, y: 360, pos: "top", lx: 0, ly: 0, major: true, photos: 60, days: 10, share: 60, coord: "31.23°N / 121.47°E", tags: ["风景", "旅行", "夜景"], note: "在上海，你拍下 60 张照片，记录了 10 天。镜头里最多的是「风景」、「旅行」、「夜景」。" },
      { id: "beijing", name: "北京", en: "BEIJING", x: 540, y: 220, pos: "right", lx: 0, ly: 0, major: false, photos: 40, days: 6, share: 40, coord: "39.90°N / 116.40°E", tags: ["人物", "美食"], note: "在北京，你拍下 40 张照片，记录了 6 天。" },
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
    legendText: "1 张车票 · 1,234 km",
  },
  photos: {
    feature: {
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
      foot: ["那一天，你在 <b>外滩</b> 按下 <b>3</b> 次快门。"],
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
  },
  persona: {
    nameHtml: "生活的<br>广角镜",
    flatName: "生活的广角镜",
    en: "The Wide-Angle Wanderer",
    desc: "你既会把镜头举向远方的山海与大桥，也愿意认真收好身边的猫、狗、一顿饭和一次出发。",
    tags: ["#山海收集者", "#落日捕手", "#周末出发"],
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
    keywords: ["山海收集者", "落日捕手"],
    quote: "你是一个，把远方和日常都收进相册的人。",
    disclaimer: "人格由本地相册数据自动生成，仅用于年度回顾。",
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
    shareText: "我的 2026 年度相册报告：100 张照片，2 座城市，1,234 公里。",
  },
}

type MockOpts = { emptyYears?: boolean; failAll?: boolean; storyYear2025?: boolean }

async function mockAnnualStoryApis(page: Page, opts: MockOpts = {}) {
  const fail = { status: 500, contentType: "application/json", body: JSON.stringify({ code: 500, msg: "e2e forced failure" }) }
  await page.route("**/api/annual-report/story**", (route: Route) => {
    if (opts.failAll) return route.fulfill(fail)
    const url = new URL(route.request().url())
    if (url.pathname.endsWith("/story/years")) {
      if (opts.emptyYears) return route.fulfill(ok({ years: [], latestYear: null }))
      return route.fulfill(ok({ years: [2026, 2025], latestYear: 2026 }))
    }
    const reqYear = Number(url.searchParams.get("year") || 2026)
    if (reqYear === 2025) {
      return route.fulfill(ok({
        ...fakeStory,
        meta: { ...fakeStory.meta, year: 2025 },
        hero: { ...fakeStory.hero, lede: "这是 2025 年的备用故事。" },
      }))
    }
    return route.fulfill(ok(fakeStory))
  })
}

test.describe("AnnualReport 年度相册报告 @views-coverage", () => {
  test("没有可用年份 -> 渲染空态与去上传照片按钮", async ({ authedPage: page }) => {
    await mockAnnualStoryApis(page, { emptyYears: true })
    await page.goto("/annual-report")
    await expect(page.getByText("这一卷胶片，还在等你按下快门。")).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole("button", { name: "去上传照片" })).toBeVisible()
  })

  test("完整年度故事 -> 全屏照片墙入场，跳过后展示 7 章与交互", async ({ authedPage: page }) => {
    await mockAnnualStoryApis(page)
    await page.goto("/annual-report")
    const wall = page.locator(".wall-intro")
    await expect(wall).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText("总有一些瞬间，", { exact: false })).toBeVisible()
    await expect(page.getByText("113 FRAMES", { exact: false })).toHaveCount(0)
    await page.locator(".wall-skip").click()
    await expect(wall).toBeHidden({ timeout: 5_000 })

    // Hero + 年份切换
    await expect(page.getByRole("button", { name: "2026 年度" })).toHaveAttribute("aria-pressed", "true")
    await expect(page.getByRole("button", { name: "2025 年度" })).toBeVisible()
    await expect(page.getByText("把日子，", { exact: false }).first()).toBeVisible()
    // 2025 原版年度报告保留为历史入口
    await expect(page.getByRole("link", { name: /2025 历史报告/ }).first()).toHaveAttribute("href", "/annual-report/2025")

    // 01 总览
    await expect(page.locator("#overview")).toContainText("你按下了")
    await expect(page.locator("#overview")).toContainText("100")
    // 02 时间节律：柱状图 12 个月，点击 7 月更新读数
    await expect(page.locator("#rhythm")).toContainText("在五月最亮")
    await page.locator("#rhythm .bar-col").nth(6).click({ force: true })
    await expect(page.locator("#rhythm .chart-readout")).toContainText("12 张")

    // 03 年度色彩：切换色块更新颜色故事
    await expect(page.locator("#palette")).toContainText("午夜黑")
    await page.locator("#palette .swatch").nth(1).click({ force: true })
    await expect(page.locator("#palette .color-story h3")).toHaveText("雾霭蓝")

    // 04 城市漫游：点击城市切换详情
    await expect(page.locator("#cities")).toContainText("1,234 公里")
    await page.locator("#cities .city-chip", { hasText: "北京" }).click({ force: true })
    await expect(page.locator("#cities .city-detail h3")).toHaveText("北京")

    // 05 年度照片：点击打开 Lightbox，ESC 关闭
    await expect(page.locator("#photo")).toContainText("外滩的日落")
    await page.locator("#photo .feature-open").click({ force: true })
    await expect(page.locator(".lightbox.is-open")).toBeVisible()
    await expect(page.locator(".lightbox .lb-caption h3")).toHaveText("外滩的日落")
    await page.keyboard.press("Escape")
    await expect(page.locator(".lightbox.is-open")).toHaveCount(0)

    // 06 影像人格 + 07 写在最后
    await expect(page.locator("#persona")).toContainText("生活的")
    await expect(page.locator("#outro")).toContainText("2026 已经冲洗完成")

    // 4 款年度海报
    await page.locator(".bar-poster").click({ force: true })
    await expect(page.locator(".poster-modal.is-open")).toBeVisible()
    await expect(page.locator(".poster-style")).toHaveCount(4)
    await page.locator('.poster-style .poster-thumb[data-thumb="midnight"]').click({ force: true })
    await expect(page.locator(".poster-style .poster-thumb[data-thumb='midnight']").locator("..")).toHaveClass(/is-active/)
    await page.locator(".poster-close").click()
    await expect(page.locator(".poster-modal.is-open")).toHaveCount(0)
  })

  test("切换年份 -> 重新请求对应年份故事", async ({ authedPage: page }) => {
    await mockAnnualStoryApis(page)
    await page.goto("/annual-report")
    await expect(page.locator(".wall-intro")).toBeVisible({ timeout: 15_000 })
    await page.locator(".wall-skip").click()
    await page.getByRole("button", { name: "2025 年度" }).click()
    await expect(page.getByRole("button", { name: "2025 年度" })).toHaveAttribute("aria-pressed", "true", { timeout: 15_000 })
    await expect(page.locator(".wall-intro")).toBeVisible()
    await page.locator(".wall-skip").click()
    await expect(page.locator(".hero-lede")).toContainText("这是 2025 年的备用故事", { timeout: 10_000 })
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
    await expect(page.getByText("年度报告暂时没能加载出来。")).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole("button", { name: "重新加载" })).toBeVisible()
    await expect(page.getByRole("button", { name: "返回首页" })).toBeVisible()
  })
})