import { expect, test, type Page, type Route } from '@playwright/test'

import { ensureAuthSession } from '../../helpers/auth'
import { desktopLevelButton } from '../../helpers/location-ui'

/**
 * P0 - 地图服务可选：天地图 / MapTiler / OpenStreetMap（REQ-286）
 *
 * - 选择 OpenStreetMap 后，景区地图（LocationMap, #tianditu-map）由 Leaflet
 *   兼容层渲染，瓦片经 TrailSnap Server 的 map-proxy 加载，不加载天地图 SDK。
 * - 设置页：OpenStreetMap 无需 Key 即可保存；MapTiler 可选择「本地绘制地图」
 *   并填写地图 ID，Key 由服务端验证。
 *
 * 所有地图接口与瓦片都在浏览器侧 mock，测试不访问任何第三方地图服务。
 */

const ok = <T>(data: T) => ({ code: 0, message: 'success', data })
// 1x1 透明 PNG
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=',
  'base64',
)

async function stubOsmMap(page: Page, tileUrls: string[], sdkRequests: string[]) {
  await page.route('**/api/settings/map/runtime', (route: Route) =>
    route.fulfill({ json: ok({ provider: 'osm', access_token: 'e2e-map-token' }) }),
  )
  await page.route('**/api/system/map-proxy/**', (route: Route) => {
    const url = route.request().url()
    if (url.includes('/tile.openstreetmap.org/')) {
      tileUrls.push(url)
      return route.fulfill({ status: 200, contentType: 'image/png', body: PNG })
    }
    if (url.includes('tianditu')) sdkRequests.push(url)
    return route.fulfill({ status: 404, body: '' })
  })
  await page.route('**/api/locations/scenes/list**', (route: Route) => route.fulfill({ json: ok([]) }))
  await page.route('**/api/locations/map/markers**', (route: Route) => route.fulfill({ json: ok([]) }))
}

// el-select 的输入框被选中项文字覆盖，点击外层选择框打开下拉
const providerSelect = (page: Page) =>
  page.locator('.el-select', { has: page.getByRole('combobox', { name: '地图提供商' }) })

test.describe('地图服务可选 (REQ-286)', () => {
  test.beforeEach(async ({ page, request }, testInfo) => {
    if (!(await ensureAuthSession(request, page, testInfo))) return
    await page.addInitScript(() => {
      try {
        localStorage.removeItem('trailsnap-location-view-mode')
        localStorage.removeItem('trailsnap-location-level')
        localStorage.removeItem('trailsnap-location-filter-status')
        localStorage.removeItem('trailsnap_map_state')
      } catch {
        /* ignore */
      }
    })
  })

  test('OpenStreetMap 地图经服务端代理加载瓦片，不加载天地图 SDK @p0', async ({ page }, testInfo) => {
    const tileUrls: string[] = []
    const sdkRequests: string[] = []
    await stubOsmMap(page, tileUrls, sdkRequests)

    await page.goto('/album/location')
    await page.waitForTimeout(500)
    if (!/\/album\/location(?:\?|$|\/)/.test(page.url())) {
      testInfo.skip(true, `Page did not stay on /album/location; landed on ${page.url()}`)
      return
    }

    await desktopLevelButton(page, '景区').click()
    const mapButton = page.locator('.location-list button[title="地图视图"]').first()
    await expect(mapButton).toBeVisible({ timeout: 10_000 })
    await mapButton.click()

    await expect(page.locator('#tianditu-map.leaflet-container')).toBeVisible({ timeout: 15_000 })
    await expect.poll(() => tileUrls.length, { timeout: 15_000 }).toBeGreaterThan(0)
    expect(tileUrls[0]).toMatch(/\/api\/system\/map-proxy\/e2e-map-token\/tile\.openstreetmap\.org\/\d+\/\d+\/\d+\.png$/)
    expect(sdkRequests).toEqual([])
    await expect(page.locator('#tianditu-map .leaflet-control-attribution')).toContainText('OpenStreetMap')
    expect(await page.evaluate(() => (window as any).T?.__compat)).toBe('leaflet-osm')
  })

  test('设置页：OpenStreetMap 无需 Key 即可保存 @p0', async ({ page }) => {
    let saved: any = null
    let keyTests = 0
    await page.route('**/api/settings/map/test-key', (route: Route) => {
      keyTests += 1
      return route.fulfill({ json: { valid: true } })
    })
    await page.route('**/api/settings/', async (route: Route) => {
      if (route.request().method() === 'GET') {
        return route.fulfill({ json: ok({ map: { provider: 'tianditu', api_keys: ['stale-server-key'] } }) })
      }
      saved = JSON.parse(route.request().postData() || '{}')
      return route.fulfill({ json: { status: 'success' } })
    })

    await page.goto('/settings#map')
    const keyInput = page.getByLabel('地图 API Key 1')
    await expect(keyInput).toHaveValue('stale-server-key', { timeout: 15_000 })

    await providerSelect(page).click()
    await page.getByRole('option', { name: 'OpenStreetMap' }).click()
    await expect(page.getByLabel('地图 API Key 1')).toHaveCount(0)
    await page.getByRole('button', { name: '保存', exact: true }).click()

    await expect.poll(() => saved).not.toBeNull()
    expect(saved).toMatchObject({ map: { provider: 'osm', api_keys: ['stale-server-key'] } })
    expect(keyTests).toBe(0)
    await expect(page.locator('.el-message', { hasText: '地图配置已保存' })).toBeVisible()
  })

  test('设置页：MapTiler 本地绘制地图保存显示方式与地图 ID @p0', async ({ page }) => {
    let saved: any = null
    let testedProvider = ''
    await page.route('**/api/settings/map/test-key', (route: Route) => {
      testedProvider = JSON.parse(route.request().postData() || '{}').provider
      return route.fulfill({ json: { valid: true } })
    })
    await page.route('**/api/settings/', async (route: Route) => {
      if (route.request().method() === 'GET') {
        return route.fulfill({ json: ok({ map: { provider: 'tianditu', api_keys: ['stale-server-key'] } }) })
      }
      saved = JSON.parse(route.request().postData() || '{}')
      return route.fulfill({ json: { status: 'success' } })
    })

    await page.goto('/settings#map')
    await expect(page.getByLabel('地图 API Key 1')).toHaveValue('stale-server-key', { timeout: 15_000 })

    await providerSelect(page).click()
    await page.getByRole('option', { name: 'MapTiler' }).click()
    // MapTiler 使用独立的 Key 列表，不会沿用天地图 Key
    await expect(page.getByLabel('地图 API Key 1')).toHaveValue('')
    await page.getByLabel('地图 API Key 1').fill('e2e-maptiler-key')
    await page.getByText('本地绘制地图', { exact: true }).click()
    await page.getByLabel('MapTiler 地图 ID').fill('e2e-custom-map')
    await page.getByRole('button', { name: '验证并保存' }).click()

    await expect.poll(() => saved).not.toBeNull()
    expect(testedProvider).toBe('maptiler')
    expect(saved).toMatchObject({
      map: {
        provider: 'maptiler',
        api_keys: ['stale-server-key'],
        maptiler_api_keys: ['e2e-maptiler-key'],
        maptiler_mode: 'vector',
        maptiler_map_id: 'e2e-custom-map',
      },
    })
  })
})
