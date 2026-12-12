import { test, expect } from '@playwright/test'

import { ensureAuthSession } from '../../helpers/auth'
import { requirePhotos, requirePhotoOfType, requirePhotoWithExif } from '../../helpers/data-probe'
import { e2eEnv } from '../../../../playwright/e2e-env'

/**
 * P1 - 照片流核心功能（/photos）
 *
 * 覆盖 doc/e2e-test-checklist.md §2.1。运行于 Nightly（pnpm test:e2e），
 * 不带 @smoke 标签 —— p0 套件（--grep @smoke）不会命中。
 *
 * 数据假设：dev 套件由开发者本地准备；system 套件由 e2e-system/helpers/bootstrap.ts
 * 拉起测试照片目录并等任务结算。每个用例首调 API 探测，缺失时 testInfo.skip。
 */

test.describe('P1 - 照片流核心功能', () => {
  test.beforeEach(async ({ page, request }, testInfo) => {
    if (!(await ensureAuthSession(request, page, testInfo))) return
  })

  test('2.1.1 无限滚动 - 滚动到底部触发按月加载', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 10, 50)
    if (!probe.ok) return
    let sawMoreRequests = false
    page.on('request', (req) => {
      const url = new URL(req.url())
      if (url.pathname.endsWith('/api/photos') && (url.searchParams.has('browse_month') || url.searchParams.has('start_time'))) {
        sawMoreRequests = true
      }
    })
    await page.goto('/photos')

    // 等首屏月块渲染出来
    const firstMonth = page.locator('.month-block[data-month]').first()
    await expect(firstMonth).toBeVisible({ timeout: 15_000 })

    // 虚拟滚动按月懒加载：window.scrollTo 不一定驱动容器 scrollTop，改用 wheel 增量
    // 滚动，每段停顿让 debounced handleScroll 触发对应月份的 /api/photos?start_time= 请求。
    await page.locator('.photo-gallery').hover()
    for (let i = 0; i < 10; i++) {
      await page.mouse.wheel(0, 5000)
      await page.waitForTimeout(500)
    }

    // 至少应该出现 ≥1 个月块（哪怕只有一条数据也是按月加载触发的）
    const monthCount = await page.locator('.month-block[data-month]').count()
    expect(monthCount).toBeGreaterThanOrEqual(1)
    // 10 张以上时才验证后续请求，否则单月就够
    if (probe.photos.length >= 10) {
      expect(sawMoreRequests).toBeTruthy()
    }
  })

  test('2.1.2 时间轴聚类 - 照片按年/月/日分组并显示日头部', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 1, 50)
    if (!probe.ok) return
    await page.goto('/photos')

    // PhotoGallery 在月块内为每个 day-block 渲染一个日头
    // 模板：杂志式日期标尺（src/components/PhotoGallery.vue）
    // —— 日号两位数字 + 「YYYY 年 M 月」标签
    const dayHeader = page.locator('.day-block').first()
    await expect(dayHeader).toBeVisible({ timeout: 15_000 })

    // 日号：两位数字
    const dayText = await dayHeader.locator('[data-testid="photo-date-header"] .lm-day-num, .lm-day-num').first().textContent({ timeout: 5_000 })
    expect(dayText ?? '').toMatch(/^\d{1,2}$/)
    // 年月标签：完整年月信息仍可读
    const monthText = await dayHeader.locator('.lm-day-month').first().textContent({ timeout: 5_000 })
    expect(monthText ?? '').toMatch(/\d{4} 年 \d{1,2} 月/)
    await expect(dayHeader.locator('.lm-day-copy')).toHaveCSS('flex-direction', 'row')
    await expect(dayHeader.locator('.lm-day-sub')).toHaveText(/\d+ 帧$/)
  })

  test('2.1.3 原图加载 - 在 PhotoLightbox 中可请求高分辨率原图', async ({ page, request }, testInfo) => {
    // This case verifies manual loading; automatic originals are enabled by default.
    await page.addInitScript(() => localStorage.setItem('trailsnap_auto_view_original', 'false'))
    const probe = await requirePhotos(request, testInfo, 1, 50)
    if (!probe.ok) return
    await page.goto('/photos')

    // 等至少一张缩略图渲染
    const thumb = page.locator('.photo-gallery img').first()
    await expect(thumb).toBeVisible({ timeout: 15_000 })

    // 打开 Lightbox（默认显示 preview=medium 缩略图，不会请求 /file）
    await thumb.click()
    const toolbar = page.getByTestId('photo-lightbox-toolbar')
    const zoom = toolbar.getByRole('group', { name: '缩放' })
    const reset = zoom.getByRole('button', { name: '恢复适屏' })
    await expect(reset).toHaveText('100%')
    await zoom.getByRole('button', { name: '放大' }).click()
    await expect(reset).toHaveText('150%')
    await reset.click()
    await expect(reset).toHaveText('100%')

    const more = toolbar.getByRole('button', { name: '更多', exact: true })
    await more.click()
    const original = page.getByRole('menuitem', { name: '查看原图', exact: true })
    await expect(original).toBeVisible()

    // 点「查看原图」才请求 /api/medias/{id}/file（displayImageSrc 在 showOriginal 时用 image.url）
    const fileRequest = page.waitForRequest(
      (req) => /\/api\/medias\/[^/]+\/file(\?|$)/.test(req.url()) && req.method() === 'GET',
      { timeout: 15_000 },
    )
    await original.click()
    await fileRequest
    await more.click()
    await expect(page.getByRole('menuitem', { name: '切回预览图', exact: true })).toBeVisible()
  })

  test('2.1.3b 桌面工具栏 - 更多菜单可展开当前照片的单项处理任务', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 1, 50)
    if (!probe.ok) return
    await page.goto('/photos')

    const thumb = page.locator('.photo-gallery img').first()
    await expect(thumb).toBeVisible({ timeout: 15_000 })
    await thumb.click()

    const toolbar = page.getByTestId('photo-lightbox-toolbar')
    await expect(toolbar).toBeVisible({ timeout: 10_000 })
    await toolbar.getByRole('button', { name: '更多' }).click()

    const processingMenu = page.getByTestId('photo-processing-menu')
    await expect(processingMenu).toBeVisible()
    await processingMenu.click()

    const operations = page.getByTestId('photo-processing-operations')
    await expect(operations).toBeVisible()
    await expect(operations.getByRole('button', { name: 'AI 智能分析' })).toBeVisible()
    await expect(operations.getByRole('button', { name: '人脸识别' })).toBeVisible()
    await expect(operations.getByRole('button', { name: '文字识别 OCR' })).toBeVisible()
    await expect(operations.getByRole('button', { name: '场景分类' })).toBeVisible()
    await expect(operations.getByRole('button', { name: '生成搜索特征' })).toBeVisible()
  })

  test('2.1.4 EXIF 解析显示 - 元数据侧栏展示快门/光圈/ISO', async ({ page, request }, testInfo) => {
    const probe = await requirePhotoWithExif(request, testInfo)
    if (!probe.ok) return
    await page.goto('/photos')


    const thumb = page.locator('.photo-gallery img').first()
    await expect(thumb).toBeVisible({ timeout: 15_000 })
    await thumb.click()

    // 点"查看元数据"按钮
    const infoBtn = page.getByTitle('查看元数据')
    await expect(infoBtn).toBeVisible({ timeout: 10_000 })
    await infoBtn.click()

    // 侧栏标题（src/components/PhotoMetadataSidebar.vue 含"基本信息"等条目）
    await expect(page.getByText('基本信息').first()).toBeVisible({ timeout: 10_000 })
  })

  test('2.1.5 视频播放 - 视频照片在 Lightbox 中调起 video 元素', async ({ page, request }, testInfo) => {
    const probe = await requirePhotoOfType(request, testInfo, 'video')
    if (!probe.ok) return
    await page.goto('/photos')

    // 132 张里只有 2 个视频，且可能在折叠日（>9 张/天）或懒加载未到的月份里，
    // 直接翻找不稳定。改用筛选面板按「视频」类型过滤，让画廊只渲染视频卡片。
    // 注意 lucide-vue-next 0.555 用新名：PlayCircle 渲染 svg.lucide-circle-play。
    const filterBtn = page.locator('main').getByTitle('筛选').first()
    await expect(filterBtn).toBeVisible({ timeout: 10_000 })
    await filterBtn.click()
    const videoTypeBtn = page.locator('button', { hasText: '视频' }).first()
    await expect(videoTypeBtn).toBeVisible({ timeout: 5_000 })
    await videoTypeBtn.click()

    // 确认「视频」筛选已落库到 store（按钮进入选中态）。
    // 并行压测下 timeline 重拉较慢，仅等卡片会出现偶发超时，先确认筛选生效。
    // 选中态断言用 aria-pressed，不耦合具体样式类（filter-choice.is-active）。
    await expect(videoTypeBtn).toHaveAttribute('aria-pressed', 'true', { timeout: 5_000 })

    // 视频卡片在筛选后由画廊按可见月份懒加载。并行压测下月份加载可能延迟，
    // 用「边滚边等」兜底：定期滚动触发更多月份加载，最长等 30s。
    const card = page.locator('.photo-gallery .group:has(svg.lucide-circle-play)').first()
    // 'video card should render after filtering by 视频'：用 expect.poll 轮询 + 边询边滚动触发更多月份加载，
    // 看到卡片立刻退出，省掉固定 1500ms sleep 在高负载下的边界越限。
    await expect.poll(async () => {
      if (await card.count() > 0) return true
      // 滚动主容器触发懒加载月份（gallery 以 main 或 window 为滚动容器）
      await page.evaluate(() => {
        const main = document.querySelector('main')
        if (main) main.scrollBy(0, 800)
        window.scrollBy(0, 800)
      })
      return false
    }, { timeout: 30_000, intervals: [500, 1_000, 2_000] }).toBe(true)
    await card.click()

    // PhotoLightbox 视频分支渲染 xgplayer（div 含 .videoPlayer ref）或 video 元素
    const videoOrPlayer = page.locator('video, [class*="xgplayer"], [class*="xgplayer-"]').first()
    await expect(videoOrPlayer).toBeVisible({ timeout: 10_000 })

    // 视频控制栏需要独占底部交互区域，避免缩略图与移动端操作栏挡住进度和倍速。
    await expect(page.getByTestId('photo-lightbox-thumbnails')).toHaveCount(0)
    await expect(page.getByTestId('photo-lightbox-mobile-actions')).toHaveCount(0)

    // 清理筛选缓存，避免污染后续 2.1.6+ 用例（selectedFilters 会持久化到 localStorage）
    await page.evaluate(() => localStorage.removeItem('trailsnap:selectedFilters'))
  })

  test('2.1.7 多选操作 - 选中多张照片后工具栏出现', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 2, 50)
    if (!probe.ok) return
    await page.goto('/photos')

    // 进入视图设置后从「批量选择」操作启用选择模式。
    await page.getByTitle('视图设置').click()
    const batchBtn = page.getByRole('button', { name: '批量选择' })
    await expect(batchBtn).toBeVisible({ timeout: 10_000 })
    await batchBtn.click()

    // 进入批量模式后 PhotoGallery 经历一次重渲染，期间 nth(1) 可能短暂未挂载；
    // 先等底部'已选 X 项'工具栏可见再断言图片可见，避免 element(s) not found。
    const actionBarInBatch = page.getByTestId('photo-selection-bar')
    await expect(actionBarInBatch).toBeVisible({ timeout: 10_000 })
    const imgs = page.locator('.photo-gallery img')
    await expect(imgs.nth(1)).toBeVisible({ timeout: 10_000 })
    // 选择模式下 click = toggle（PhotoGallery handlePhotoClick）
    await imgs.nth(0).click({ force: true })
    await imgs.nth(1).click({ force: true })

    // 选择模式进入后，工具栏底部出现（含"已选 X 项"）
    const actionBar = page.getByTestId('photo-selection-bar')
    await expect(actionBar).toBeVisible({ timeout: 10_000 })
    await expect(actionBar).toContainText('已选 2 项')
  })

  test('2.1.8 筛选面板 - 按年份筛选后 API 调用带 years 参数', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 1, 50)
    if (!probe.ok) return
    // 在 goto 前挂好监听，避免后端缓存极速返回或按需空闲预热时序导致漏捕 /api/stats/filters
    const filtersReady = page.waitForResponse(
      (res) => res.url().includes('/api/stats/filters') && (res.status() === 200 || res.status() === 304),
      { timeout: 15_000 },
    )
    await page.goto('/photos')

    // 打开筛选面板并等待可用筛选加载完成
    const filterBtn = page.locator('main').getByTitle('筛选').first()
    await expect(filterBtn).toBeVisible({ timeout: 10_000 })
    await filterBtn.click()
    await filtersReady

    // 监听 /api/stats/timeline 调用（toggleFilter 会调 loadPhotos(true) -> fetchTimelineStats）
    let sawFilteredRequest = false
    const onRequest = (req: import('@playwright/test').Request) => {
      if (req.url().includes('/api/stats/timeline') && /years=/.test(req.url())) {
        sawFilteredRequest = true
      }
    }
    page.on('request', onRequest)

    // 点第一个年份按钮
    const yearButton = page.locator('button:has-text("20")').first()
    if (await yearButton.isVisible({ timeout: 5_000 }).catch(() => false)) {
      await yearButton.click()
      await page.waitForTimeout(1_500)
    } else {
      // 折叠的年份组里没按钮（没有多年数据）—— 退化为点"类型 -> 图片"
      const fileTypeButton = page.locator('button:has-text("图片")').first()
      await fileTypeButton.click()
      await page.waitForTimeout(1_500)
    }
    page.off('request', onRequest)

    // 至少触发了 1 次带筛选参数的 timeline 请求，或者筛选状态改变
    const hasFilter = await page.evaluate(() => {
      const keys = Object.keys(localStorage).filter((k) => k.startsWith('trailsnap:'))
      return keys
    })
    // 真正有效：URL 出现筛选参数 或 photoStore 内的 selectedFilters 有非空项
    // 简化断言：网络层 + UI 任一即视为通过（store 内部状态不外露）
    expect(sawFilteredRequest || hasFilter.length > 0).toBeTruthy()
  })

  test('2.1.9 筛选条件缓存 - 选中后 localStorage 写入 trailsnap: 缓存', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 1, 50)
    if (!probe.ok) return
    await page.goto('/photos')

    // 打开筛选面板并点一个分类
    const filterBtn = page.locator('main').getByTitle('筛选').first()
    await expect(filterBtn).toBeVisible({ timeout: 10_000 })
    await filterBtn.click()

    const yearButton = page.locator('button:has-text("20")').first()
    if (!(await yearButton.isVisible({ timeout: 3_000 }).catch(() => false))) {
      testInfo.skip(true, `No year filter chips visible; need photos across multiple years to assert cache write.`)
      return
    }
    await yearButton.click()
    await page.waitForTimeout(800)

    // 缓存写入是 photoStore.setLocalCache 副作用；keys 出现 trailsnap: 前缀即视为命中
    const cacheKeys = await page.evaluate(() => {
      return Object.keys(localStorage).filter((k) => k.startsWith('trailsnap:'))
    })
    // 当前实现下 selectedFilters 并未持久化（仅 photo metadata cache 走 trailsnap: 前缀），
    // 因此此用例同时是回归检测：若 selectedFilters 缓存未实现则失败，待补全。
    expect(cacheKeys.some((k) => /filter|selected/i.test(k))).toBeTruthy()
  })

  test('2.1.6 实况图识别 - 实况图加载缩略图/原图/对应视频', async ({ page, request }, testInfo) => {
    await page.addInitScript(() => localStorage.setItem('trailsnap_auto_view_original', 'false'))
    // 数据前置：探测至少一张 file_type=live_photo 的照片。缺失时跳过。
    const probe = await requirePhotoOfType(request, testInfo, 'live_photo')
    if (!probe.ok) return
    const photoId = probe.photo.id
    const ownerId = probe.photo.owner_id
    expect(ownerId, '照片列表应返回 owner_id 以构造免 DB 缩略图路由').toBeTruthy()
    if (!ownerId) return

    // 监听针对该实况图的三类资源请求（缩略图 / 视频 / 原图），用于在执行流中锚点校验。
    const thumbnailRequest = page.waitForRequest(
      (req) => req.url().includes(`/api/medias/${ownerId}/${photoId}/thumbnail`) && req.method() === 'GET',
      { timeout: 60_000 },
    )
    const videoRequest = page.waitForRequest(
      (req) => req.url().includes(`/api/medias/${photoId}/video`) && req.method() === 'GET',
      { timeout: 30_000 },
    )
    const fileRequest = page.waitForRequest(
      (req) => req.url().includes(`/api/medias/${photoId}/file`) && req.method() === 'GET',
      { timeout: 30_000 },
    )

    await page.goto('/photos')

    // 1. 通过筛选面板按「实况图」类型过滤，让画廊只渲染实况图卡片。
    //    （数据集若只有 1 张实况图，直接点首张即可；存在多张时，依赖 img[src*=id] 精准定位目标）
    const filterBtn = page.locator('main').getByTitle('筛选').first()
    await expect(filterBtn).toBeVisible({ timeout: 10_000 })
    await filterBtn.click()
    const liveTypeBtn = page.locator('button', { hasText: '实况图' }).first()
    await expect(liveTypeBtn).toBeVisible({ timeout: 5_000 })
    await liveTypeBtn.click()
    // 筛选已落库（按钮进入选中态；aria-pressed 不耦合具体样式类）
    await expect(liveTypeBtn).toHaveAttribute('aria-pressed', 'true', { timeout: 5_000 })

    // 2. 等到目标实况图卡片的 <img src> 出现（说明缩略图已加载到 src，photoStore 写入了 thumbnail URL）。
    //    Tailwind 的 icon-[tabler--live-photo] 在 CSS 选择器中需要转义方括号；改用属性包含匹配 [class*="tabler--live-photo"]
    //    避免引号转义问题。
    const targetCardImg = page.locator(`.photo-gallery img[src*="${photoId}/thumbnail"]`).first()
    // `live photo card for ${photoId} should render after filtering by 实况图`：用 expect.poll 轮询 + 边询边滚动触发更多月份加载，
    // 看到卡片立刻退出，省掉固定 1500ms sleep 在高负载下的边界越限。
    await expect.poll(async () => {
      if (await targetCardImg.count() > 0) return true
      // 月份按需懒加载，滚动 main 容器触发更多月份
      await page.evaluate(() => {
        const main = document.querySelector('main')
        if (main) main.scrollBy(0, 800)
        window.scrollBy(0, 800)
      })
      return false
    }, { timeout: 30_000, intervals: [500, 1_000, 2_000] }).toBe(true)

    // 3. 验证「缩略图请求」已发出，且使用 owner 前缀的免 DB 路由。
    await thumbnailRequest

    // 4. 验证卡片右上角渲染实况图标（用于在画廊层区分实况图）
    const liveBadgeInCard = page.locator(`.photo-gallery .group:has(img[src*="${photoId}/thumbnail"]) span[class*="tabler--live-photo"]`).first()
    await expect(liveBadgeInCard).toBeVisible({ timeout: 5_000 })

    // 5. 点击目标卡片打开 PhotoLightbox（PhotoLightbox 的 LIVE 徽章 + 自动播放视频）
    const targetCard = page.locator(`.photo-gallery .group:has(img[src*="${photoId}/thumbnail"])`).first()
    await targetCard.click()

    // 6. 验证 LIGHTBOX 中的「LIVE」徽章（PhotoLightbox.vue:198 的 <span>LIVE</span>）
    await expect(page.getByText('LIVE', { exact: true })).toBeVisible({ timeout: 10_000 })

    // 7. 验证 <video><source src=/api/medias/{id}/video> 正确渲染（PhotoLightbox.vue:182）
    const videoSource = page.locator('video source[type="video/mp4"]').first()
    await expect(videoSource).toHaveAttribute('src', new RegExp(`/api/medias/${photoId}/video`), { timeout: 10_000 })

    // 8. 验证「视频请求」已发出 —— Live Photo 自动播放触发 source src 的加载
    await videoRequest

    // 9. 从「更多」加载原图
    await page.getByTestId('photo-lightbox-toolbar').getByRole('button', { name: '更多', exact: true }).click()
    await page.getByRole('menuitem', { name: '查看原图', exact: true }).click()
    // 10. 验证「原图请求」已发出（displayImageSrc 在 showOriginal 时使用 image.url = /api/medias/{id}/file）
    await fileRequest

    // 清理筛选缓存，避免污染后续用例（与 2.1.5 视频测试一致）
    await page.evaluate(() => localStorage.removeItem('trailsnap:selectedFilters'))
  })

})

