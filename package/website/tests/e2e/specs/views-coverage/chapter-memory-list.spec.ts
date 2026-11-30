import { expect, test, type Page, type Route } from '@playwright/test'
import type { MemoryItem, MemoryListResponse } from '../../../../src/types/memory'

const response = (data: unknown) => ({ code: 0, message: 'success', data })

async function useFakeSession(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('user_token', 'fake-e2e-token')
    localStorage.setItem('username', 'e2e-mock')
    localStorage.setItem(
      'user_info',
      JSON.stringify({ id: 'u-e2e', username: 'e2e-mock', is_active: true, is_superuser: true }),
    )
  })
  await page.route('**/api/auth/me**', async (route: Route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ id: 'u-e2e', username: 'e2e-mock', is_active: true, is_superuser: true }),
    })
  })
}

test.describe('Nightly view coverage — chapter & memory @views-coverage', () => {
  test.use({ storageState: { cookies: [], origins: [] } })

  test('ChapterList renders empty state with action to create first chapter', async ({ page }) => {
    await useFakeSession(page)
    await page.route('**/api/chapters**', async (route: Route) => {
      const url = route.request().url()
      if (url.includes('counts_only')) {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(response({ total: 0, items: [] })),
        })
        return
      }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(response({ total: 0, items: [] })),
      })
    })
    await page.goto('/chapters')
    await expect(page.getByRole('heading', { name: '人生章节', level: 1 })).toBeVisible({ timeout: 10_000 })
    await expect(page.getByRole('link', { name: '创建第一本日记' })).toBeVisible()
    await expect(page.getByRole('button', { name: '从照片发现章节' })).toBeVisible()
  })

  test('ChapterList switches to candidate tab and renders suggestion empty state', async ({ page }) => {
    await useFakeSession(page)
    let listUrl = ''
    await page.route('**/api/chapters**', async (route: Route) => {
      listUrl = route.request().url()
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(response({ total: 0, items: [] })),
      })
    })
    await page.goto('/chapters')
    await expect(page.getByRole('heading', { name: '人生章节', level: 1 })).toBeVisible()
    // "章节建议" 同时是 tabs 文本 + "发现章节建议" CTA 子串，需要精确匹配 tab
    await page.getByRole('button', { name: '章节建议', exact: true }).click()
    await expect(page.getByRole('heading', { name: '这里暂时没有章节' })).toBeVisible({ timeout: 5_000 })
    expect(listUrl).toContain('status=candidate')
  })

  test('MemoryList renders empty state with primary actions', async ({ page }) => {
    await useFakeSession(page)
    await page.route('**/api/memories/counts**', async (route: Route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(response({ candidate: 0, confirmed: 0, ignored: 0 })),
      })
    })
    await page.route('**/api/memories**', async (route: Route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(response({ total: 0, items: [] })),
      })
    })
    await page.goto('/memories')
    await expect(page.getByRole('heading', { name: '记忆', level: 1 })).toBeVisible({ timeout: 10_000 })
    await expect(page.getByRole('link', { name: /新建记忆/ }).first()).toBeVisible()
  })

  test('MemoryList appends the next batch and restores the visible card after returning', async ({ page }) => {
    await useFakeSession(page)
    const items = Array.from({ length: 40 }, (_, index): MemoryItem => ({
      id: `memory-${index + 1}`, title: `测试记忆 ${index + 1}`, status: 'confirmed',
      origin: 'manual', title_source: 'user', story: null, story_source: 'user',
      story_generation_status: 'idle', story_generation_started_at: null, story_generation_error: null,
      cover_photo_id: null, start_time: null, end_time: null, time_source: 'confirmed',
      confidence_level: 'strong', photo_count: 0, places: [], people: [], evidence: [],
      created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
      confirmed_at: '2026-01-01T00:00:00Z', ignored_at: null, version: 1,
    }))
    await page.route('**/api/memories/counts**', route => route.fulfill({
      json: response({ candidate: 0, confirmed: items.length, ignored: 0 }),
    }))
    await page.route('**/api/chapters**', route => route.fulfill({
      json: response({ total: 0, items: [] }),
    }))
    await page.route(/\/api\/memories\?/, route => {
      const query = new URL(route.request().url()).searchParams
      const skip = Number(query.get('skip'))
      const limit = Number(query.get('limit'))
      const data: MemoryListResponse = { total: items.length, items: items.slice(skip, skip + limit), skip, limit }
      return route.fulfill({ json: response(data) })
    })
    await page.route('**/api/memories/memory-24', route => route.fulfill({ status: 404, json: {} }))
    await page.goto('/memories')
    const scroller = page.locator('.ts-main-scroll')
    const cards = page.locator('[data-memory-id]')
    await expect(cards).toHaveCount(20)
    await scroller.evaluate(element => { element.scrollTop = element.scrollHeight })
    await expect(cards).toHaveCount(40)
    const card = page.getByRole('link', { name: '测试记忆 24', exact: true })
    await card.scrollIntoViewIfNeeded()
    const top = await scroller.evaluate(element => element.scrollTop)
    expect(top).toBeGreaterThan(0)
    await card.click()
    await expect(page).toHaveURL(/\/memories\/memory-24$/)
    await page.getByRole('button', { name: '返回', exact: true }).click()
    await expect(cards).toHaveCount(40)
    await expect.poll(() => scroller.evaluate((element, savedTop) => Math.abs(element.scrollTop - savedTop), top)).toBeLessThan(5)
  })
})
