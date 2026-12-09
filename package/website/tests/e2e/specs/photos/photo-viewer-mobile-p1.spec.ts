import { expect, test, type Locator, type Page } from '@playwright/test'

import { ensureAuthSession } from '../../helpers/auth'
import { requirePhotos } from '../../helpers/data-probe'

test.describe('P1 - 移动端照片查看器、网格密度与更多导航', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true })

  test.beforeEach(async ({ page, request }, testInfo) => {
    if (!(await ensureAuthSession(request, page, testInfo))) return
  })

  async function openFirstPhoto(page: Page) {
    await page.goto('/photos')
    // Click the image itself. A generic `.group.cursor-pointer` also matches the
    // date-level selection header and would enter bulk selection mode instead.
    const photo = page.locator('.day-block img[alt]').first()
    await expect(photo).toBeVisible({ timeout: 20_000 })
    await photo.click()
    const media = page.getByTestId('photo-lightbox-media')
    await expect(media).toBeVisible({ timeout: 10_000 })
    return media
  }

  async function swipe(media: Locator, fromX: number, toX: number) {
    const box = await media.boundingBox()
    expect(box).not.toBeNull()
    const y = box!.y + box!.height / 2
    await media.dispatchEvent('touchstart', {
      touches: [{ identifier: 1, clientX: fromX, clientY: y }],
      changedTouches: [{ identifier: 1, clientX: fromX, clientY: y }],
    })
    await media.dispatchEvent('touchmove', {
      touches: [{ identifier: 1, clientX: toX, clientY: y }],
      changedTouches: [{ identifier: 1, clientX: toX, clientY: y }],
    })
    await media.dispatchEvent('touchend', {
      touches: [],
      changedTouches: [{ identifier: 1, clientX: toX, clientY: y }],
    })
  }

  async function swipeVertical(target: Locator, fromY: number, toY: number) {
    const box = await target.boundingBox()
    expect(box).not.toBeNull()
    const x = box!.x + box!.width / 2
    await target.dispatchEvent('touchstart', {
      touches: [{ identifier: 1, clientX: x, clientY: fromY }],
      changedTouches: [{ identifier: 1, clientX: x, clientY: fromY }],
    })
    await target.dispatchEvent('touchmove', {
      touches: [{ identifier: 1, clientX: x, clientY: toY }],
      changedTouches: [{ identifier: 1, clientX: x, clientY: toY }],
    })
    await target.dispatchEvent('touchend', {
      touches: [],
      changedTouches: [{ identifier: 1, clientX: x, clientY: toY }],
    })
  }

  test('长按照片进入多选，日期选择框仅在选择模式显示', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 2, 20)
    if (!probe.ok) return
    await page.addInitScript(() => localStorage.setItem('trailsnap_mobile_grid_columns', '3'))
    await page.goto('/photos')

    const card = page.locator('[data-photo-id]').first()
    await expect(card).toBeVisible({ timeout: 20_000 })
    await expect(page.getByTestId('photo-date-checkbox')).toHaveCount(0)

    const box = await card.boundingBox()
    expect(box).not.toBeNull()
    const point = { clientX: box!.x + box!.width / 2, clientY: box!.y + box!.height / 2 }
    await card.dispatchEvent('touchstart', {
      touches: [{ identifier: 1, ...point }],
      changedTouches: [{ identifier: 1, ...point }],
    })
    await page.waitForTimeout(500)
    await card.dispatchEvent('touchend', {
      touches: [],
      changedTouches: [{ identifier: 1, ...point }],
    })

    await expect(page.getByTestId('photo-selection-bar')).toBeVisible()
    await expect(page.getByTestId('photo-date-checkbox').first()).toBeVisible()
    await expect(page.getByTestId('photo-lightbox-media')).toHaveCount(0)
  })

  test('左右滑动切换照片，点击照片切换工具栏显隐', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 2, 20)
    if (!probe.ok) return
    const media = await openFirstPhoto(page)
    // 移动端顶栏是专用布局（桌面工具栏在 md 以下不渲染）
    const toolbar = page.getByTestId('photo-lightbox-mobile-toolbar')
    const thumbnails = page.getByTestId('photo-lightbox-thumbnails')
    await expect(toolbar).toBeVisible()
    await expect(thumbnails).toBeVisible()
    expect(await thumbnails.getByRole('button').count()).toBeGreaterThan(1)

    const image = page.getByTestId('photo-lightbox-current-image')
    await expect(image).toBeInViewport()
    const mediaBox = await media.boundingBox()
    const imageBox = await image.boundingBox()
    expect(mediaBox).not.toBeNull()
    expect(imageBox).not.toBeNull()
    expect(Math.abs((imageBox!.x + imageBox!.width / 2) - (mediaBox!.x + mediaBox!.width / 2))).toBeLessThan(2)
    const firstSrc = await image.getAttribute('src')
    const track = page.getByTestId('photo-lightbox-track')
    const initialTransform = await track.evaluate(element => getComputedStyle(element).transform)
    await swipe(media, 320, 70)
    await expect.poll(() => track.evaluate(element => getComputedStyle(element).transform)).not.toBe(initialTransform)
    await expect.poll(() => image.getAttribute('src')).not.toBe(firstSrc)

    await swipe(media, 70, 320)
    await expect.poll(() => image.getAttribute('src')).toBe(firstSrc)

    // Let the synthetic click generated after touchend be suppressed; the next
    // deliberate tap should toggle controls.
    await page.waitForTimeout(400)
    await media.click({ position: { x: 195, y: 420 } })
    await expect(toolbar).toBeHidden()
    await expect(thumbnails).toBeHidden()
    await media.click({ position: { x: 195, y: 420 } })
    await expect(toolbar).toBeVisible()
    await expect(thumbnails).toBeVisible()
  })

  test('滑动切换后相邻照片已完成解码，不出现空白', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 3, 20)
    if (!probe.ok) return
    const media = await openFirstPhoto(page)
    const track = page.getByTestId('photo-lightbox-track')
    const image = page.getByTestId('photo-lightbox-current-image')
    const firstSrc = await image.getAttribute('src')

    await swipe(media, 320, 70)
    await expect.poll(() => image.getAttribute('src')).not.toBe(firstSrc)

    // 切到中间位置后上一张/当前/下一张都应在轨道内，且全部已解码
    const primaryImages = track.locator('img:not([data-testid="photo-lightbox-preview"])')
    await expect.poll(() => primaryImages.count()).toBe(3)
    await expect.poll(
      () => primaryImages.evaluateAll(images =>
        images.every(img => (img as HTMLImageElement).complete && (img as HTMLImageElement).naturalWidth > 0),
      ),
      { timeout: 15_000 },
    ).toBe(true)
  })

  test('浏览器返回键优先关闭照片查看器并停留在当前页面', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 1, 20)
    if (!probe.ok) return

    const media = await openFirstPhoto(page)
    const photosUrl = page.url()

    await page.goBack()

    await expect(media).toBeHidden()
    await expect(page).toHaveURL(photosUrl)
  })

  test('左上角显示拍摄日期时间，底部提供常用操作按钮', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 1, 20)
    if (!probe.ok) return

    await openFirstPhoto(page)

    // 左上角：日期 + 时间（地点依赖 EXIF GPS，不做强断言）
    const toolbar = page.getByTestId('photo-lightbox-mobile-toolbar')
    await expect(toolbar).toContainText(/\d{4}年\d{1,2}月\d{1,2}日/)
    await expect(toolbar).toContainText(/\d{2}:\d{2}/)

    // 底部常用操作栏，且不与缩略图条重叠
    const dock = page.getByTestId('photo-lightbox-mobile-actions')
    await expect(dock).toBeVisible()
    await expect(dock.getByRole('button', { name: '下载' })).toBeVisible()
    await expect(dock.getByRole('button', { name: '更多功能' })).toBeVisible()
    await expect(dock.getByRole('button', { name: 'AI 分析' })).toHaveCount(0)

    // 入场动画有 translateY 位移，boundingBox 需等其收敛，故用 poll 重试
    const thumbnail = page.getByTestId('photo-lightbox-thumbnails').locator('button').first()
    await expect.poll(async () => {
      const thumbnailBox = await thumbnail.boundingBox()
      const dockBox = await dock.boundingBox()
      if (!thumbnailBox || !dockBox) return false
      return thumbnailBox.y + thumbnailBox.height <= dockBox.y + 1
    }).toBe(true)
  })

  test('上滑照片跟手展开详情，下拉详情恢复照片模式', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 1, 20)
    if (!probe.ok) return

    const media = await openFirstPhoto(page)
    const initialTransform = await media.evaluate(element => getComputedStyle(element).transform)

    await swipeVertical(media, 700, 280)

    const details = page.getByTestId('photo-metadata-panel')
    await expect(details).toBeVisible()
    await expect(page.getByTestId('photo-lightbox-mobile-actions')).toBeHidden()
    await expect.poll(() => media.evaluate(element => getComputedStyle(element).transform))
      .not.toBe(initialTransform)

    await swipeVertical(details, 380, 720)

    await expect(details).toBeHidden()
    await expect(page.getByTestId('photo-lightbox-mobile-actions')).toBeVisible()
    await expect.poll(() => media.evaluate(element => getComputedStyle(element).transform))
      .toBe(initialTransform)
  })

  test('底部更多按钮弹出功能面板并可展开单项处理任务', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 1, 20)
    if (!probe.ok) return

    await openFirstPhoto(page)
    await page.getByTestId('photo-lightbox-mobile-more').click()

    const sheet = page.getByTestId('photo-lightbox-mobile-sheet')
    await expect(sheet).toBeVisible()
    await expect(sheet.getByRole('button', { name: /查看原图|切回预览图/ })).toBeVisible()
    await sheet.getByRole('button', { name: '重新识别' }).click()

    const operations = page.getByTestId('photo-lightbox-mobile-processing')
    await expect(operations).toBeVisible()
    await expect(operations.getByRole('button', { name: 'AI 智能分析' })).toBeVisible()
    await expect(operations.getByRole('button', { name: '人脸识别' })).toBeVisible()
    await expect(operations.getByRole('button', { name: '文字识别 OCR' })).toBeVisible()
    await expect(operations.getByRole('button', { name: '场景分类' })).toBeVisible()
    await expect(operations.getByRole('button', { name: '生成搜索特征' })).toBeVisible()
  })

  test('点击遮罩收起功能面板且不关闭查看器', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 1, 20)
    if (!probe.ok) return

    const media = await openFirstPhoto(page)
    await page.getByTestId('photo-lightbox-mobile-more').click()
    const sheet = page.getByTestId('photo-lightbox-mobile-sheet')
    await expect(sheet).toBeVisible()

    // 点面板外的遮罩区域（靠顶部，避开面板本体）
    await sheet.click({ position: { x: 195, y: 60 } })
    await expect(sheet).toBeHidden()
    await expect(media).toBeVisible()
  })

  test('更多导航可显式关闭且长内容限制在视口内滚动', async ({ page }) => {
    await page.goto('/')
    // exact: 首页 header 另有 aria-label="更多首页操作" 按钮，子串匹配会命中两个。
    await page.getByRole('button', { name: '更多', exact: true }).click()

    const drawer = page.locator('.more-sheet')
    await expect(drawer).toBeVisible()
    const drawerBox = await drawer.boundingBox()
    expect(drawerBox).not.toBeNull()
    expect(drawerBox!.height).toBeLessThanOrEqual(844 * 0.85 + 2)
    await expect(drawer.locator('.el-drawer__body')).toHaveCSS('overflow-y', 'auto')

    await page.getByRole('button', { name: '关闭更多导航' }).click()
    await expect(drawer).toBeHidden()

    await page.getByRole('button', { name: '更多', exact: true }).click()
    await expect(drawer).toBeVisible()
    const pathname = new URL(page.url()).pathname
    await page.goBack()
    await expect(drawer).toBeHidden()
    await expect(page).toHaveURL(url => url.pathname === pathname)
  })

  test('照片墙双指捏合可切换每行照片数量并记住密度', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 12, 50)
    if (!probe.ok) return
    // addInitScript runs again after page.reload(). Only clear the persisted
    // density once, otherwise the reload assertion erases the value it tests.
    await page.addInitScript(() => {
      const initializationKey = 'trailsnap_grid_density_test_initialized'
      if (sessionStorage.getItem(initializationKey)) return
      localStorage.removeItem('trailsnap_mobile_grid_columns')
      sessionStorage.setItem(initializationKey, '1')
    })
    await page.goto('/photos')

    const grid = page.getByTestId('photo-grid').first()
    await expect(grid).toBeVisible({ timeout: 20_000 })
    const columnCount = () => grid.evaluate((element) =>
      getComputedStyle(element).gridTemplateColumns.split(' ').filter(Boolean).length,
    )
    expect(await columnCount()).toBe(3)

    // Pinch inward: distance 240px -> 80px, revealing more photos per row.
    await grid.dispatchEvent('touchstart', {
      touches: [
        { identifier: 1, clientX: 75, clientY: 400 },
        { identifier: 2, clientX: 315, clientY: 400 },
      ],
      changedTouches: [],
    })
    await grid.dispatchEvent('touchmove', {
      touches: [
        { identifier: 1, clientX: 155, clientY: 400 },
        { identifier: 2, clientX: 235, clientY: 400 },
      ],
      changedTouches: [],
    })
    await page.waitForTimeout(50)
    await grid.dispatchEvent('touchend', { touches: [], changedTouches: [] })

    await expect.poll(columnCount).toBeGreaterThanOrEqual(6)
    expect(await page.evaluate(() => localStorage.getItem('trailsnap_mobile_grid_columns'))).toBeTruthy()

    // The saved density is restored on the next visit.
    const savedColumns = await columnCount()
    await page.reload({ waitUntil: 'domcontentloaded' })
    await expect(page.getByTestId('photo-grid').first()).toBeVisible({ timeout: 20_000 })
    await expect.poll(() => page.getByTestId('photo-grid').first().evaluate((element) =>
      getComputedStyle(element).gridTemplateColumns.split(' ').filter(Boolean).length,
    )).toBe(savedColumns)
  })

  test('高密度照片墙使用方形缩略图并按月/年折叠日期', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 12, 50)
    if (!probe.ok) return
    await page.addInitScript(() => {
      const initializationKey = 'trailsnap_date_density_test_initialized'
      if (sessionStorage.getItem(initializationKey)) return
      localStorage.setItem('trailsnap_mobile_grid_columns', '12')
      sessionStorage.setItem(initializationKey, '1')
    })
    await page.goto('/photos')

    const photo = page.locator('[data-photo-id]').first()
    await expect(photo).toBeVisible({ timeout: 20_000 })
    await expect(photo).toHaveCSS('border-radius', '0px')
    await expect(page.getByTestId('photo-date-header').first()).toHaveAttribute('data-date-mode', 'month')

    await page.evaluate(() => localStorage.setItem('trailsnap_mobile_grid_columns', '24'))
    await page.reload({ waitUntil: 'domcontentloaded' })
    await expect(page.getByTestId('photo-date-header').first()).toHaveAttribute('data-date-mode', 'year')
  })

  test('从满屏照片放大时双指中心照片保持在视口内', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 24, 50)
    if (!probe.ok) return
    await page.addInitScript(() => localStorage.setItem('trailsnap_mobile_grid_columns', '24'))
    await page.goto('/photos')

    const photos = page.locator('[data-photo-id]')
    await expect(photos.first()).toBeVisible({ timeout: 20_000 })
    const anchor = photos.nth(Math.min(12, await photos.count() - 1))
    const id = await anchor.getAttribute('data-photo-id')
    const before = await anchor.boundingBox()
    expect(id).toBeTruthy()
    expect(before).not.toBeNull()
    const centerX = before!.x + before!.width / 2
    const centerY = before!.y + before!.height / 2

    await anchor.dispatchEvent('touchstart', {
      touches: [
        { identifier: 1, clientX: centerX - 40, clientY: centerY },
        { identifier: 2, clientX: centerX + 40, clientY: centerY },
      ],
      changedTouches: [],
    })
    await anchor.dispatchEvent('touchmove', {
      touches: [
        { identifier: 1, clientX: centerX - 120, clientY: centerY },
        { identifier: 2, clientX: centerX + 120, clientY: centerY },
      ],
      changedTouches: [],
    })
    await page.waitForTimeout(80)
    await anchor.dispatchEvent('touchend', { touches: [], changedTouches: [] })

    const anchoredPhoto = page.locator(`[data-photo-id="${id}"]`)
    await expect(anchoredPhoto).toBeVisible()
    const after = await anchoredPhoto.boundingBox()
    expect(after).not.toBeNull()
    expect(after!.y + after!.height / 2).toBeGreaterThan(0)
    expect(after!.y + after!.height / 2).toBeLessThan(844)
  })

  test('移动端时间轴默认隐藏，滚动显示并支持拖动日期', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 12, 50)
    if (!probe.ok) return
    await page.goto('/photos')

    const timeline = page.getByTestId('album-timeline')
    await expect(timeline).toHaveClass(/opacity-0/)
    await page.mouse.wheel(0, 500)
    await expect(timeline).toHaveClass(/opacity-100/)

    const box = await timeline.boundingBox()
    expect(box).not.toBeNull()
    expect(box!.y).toBeLessThanOrEqual(1)
    expect(box!.height).toBeGreaterThanOrEqual(843)
    await timeline.dispatchEvent('touchstart', {
      touches: [{ identifier: 1, clientX: box!.x + box!.width / 2, clientY: box!.y + 30 }],
      changedTouches: [],
    })
    await timeline.dispatchEvent('touchmove', {
      touches: [{ identifier: 1, clientX: box!.x + box!.width / 2, clientY: box!.y + box!.height - 30 }],
      changedTouches: [],
    })
    const thumb = page.getByTestId('mobile-timeline-thumb')
    await expect(thumb).toBeVisible()
    await expect(thumb).toHaveAttribute('aria-label', '拖动浏览照片日期')
    await expect(thumb.locator('svg')).toHaveCount(2)
    await timeline.dispatchEvent('touchend', { touches: [], changedTouches: [] })
  })

  test('移动端时间轴只占右侧窄条，显示期间靠近右边缘的触摸仍可正常滚动', async ({ page, request }, testInfo) => {
    const probe = await requirePhotos(request, testInfo, 12, 50)
    if (!probe.ok) return
    await page.goto('/photos')

    const timeline = page.getByTestId('album-timeline')
    await expect(page.locator('[data-photo-id]').first()).toBeVisible({ timeout: 15_000 })
    // 照片墙挂载后滚动监听才就绪；时间轴显示 1.2 秒后自动隐藏，故滚动直到它出现
    await expect.poll(async () => {
      await page.mouse.move(195, 422)
      await page.mouse.wheel(0, 400)
      return timeline.getAttribute('class')
    }, { timeout: 15_000 }).toContain('opacity-100')

    // 时间轴 1.2 秒后会自动隐藏（隐藏时不接收触摸），故在一次 evaluate 内同步完成全部测量
    const r = await page.evaluate(() => {
      const hits = (x: number, y: number) => Boolean(document.elementFromPoint(x, y)?.closest('[data-testid="album-timeline"]'))
      const rail = document.querySelector('[data-testid="album-timeline"]')!.getBoundingClientRect()
      const thumb = document.querySelector('[data-testid="mobile-timeline-thumb"]')!.getBoundingClientRect()
      const y = thumb.top > innerHeight / 2 ? 200 : innerHeight - 200
      return {
        railWidth: rail.width,
        railRight: rail.right,
        thumbWidth: thumb.width,
        thumbHeight: thumb.height,
        thumbLeft: thumb.left,
        thumbGap: innerWidth - thumb.right,
        nearEdge: hits(innerWidth - 40, y),
        edge: hits(innerWidth - 6, y),
        // 滑块在顶部时可能与页头重叠（与原版相同），故检查该点下方的元素栈中有滑块
        thumb: document.elementsFromPoint(thumb.left + 8, thumb.top + thumb.height / 2)
          .some((el) => el.matches('[data-testid="mobile-timeline-thumb"]')),
      }
    })
    // 时间轨窄于 24px 且贴住右边缘；滑块保持可触控的完整尺寸
    expect(r.railWidth).toBeLessThanOrEqual(24)
    expect(r.railRight).toBeGreaterThanOrEqual(389)
    expect(r.thumbWidth).toBeGreaterThanOrEqual(40)
    expect(r.thumbHeight).toBeGreaterThanOrEqual(44)
    // 滑块贴住屏幕右边缘（right: -2px，无右边框一侧伸出屏幕外 2px），其余部分完整可见
    expect(r.thumbLeft).toBeGreaterThanOrEqual(0)
    expect(r.thumbGap).toBeGreaterThanOrEqual(-3)
    expect(r.thumbGap).toBeLessThanOrEqual(0)
    // 距右边缘 40px、避开滑块的触摸落到照片墙；最右侧窄条和滑块仍命中时间轴
    expect(r.nearEdge, 'a touch 40px from the edge must reach the photo wall').toBe(false)
    expect(r.edge).toBe(true)
    expect(r.thumb).toBe(true)
  })
})
