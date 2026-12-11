import request from '@/utils/request'

export type NavEntityType = 'album' | 'person' | 'location' | 'classification'

export interface NavItemRef {
  entity_type: NavEntityType
  entity_id: string
}

export interface ResolvedNavItem {
  entity_type: string
  entity_id: string
  name: string
  cover_photo_id: string | null
  cover_photo_face_rect: number[] | null
  route_path: string
  photo_count: number
}

export interface NavItemsResponse {
  items: ResolvedNavItem[]
}

const NAV_CACHE_TTL_MS = 60_000
let navCache: { expiresAt: number; value: NavItemsResponse } | null = null
let navInFlight: Promise<NavItemsResponse> | null = null

export const navApi = {
  async getItems(force = false): Promise<NavItemsResponse> {
    if (!force && navCache && navCache.expiresAt > Date.now()) {
      return navCache.value
    }
    if (!force && navInFlight) {
      return navInFlight
    }
    const req = request.get('/api/nav/items').then((data) => {
      const result = data.data as NavItemsResponse
      navCache = { expiresAt: Date.now() + NAV_CACHE_TTL_MS, value: result }
      return result
    }).finally(() => {
      if (navInFlight === req) navInFlight = null
    })
    navInFlight = req
    return req
  },

  async updateItems(items: NavItemRef[]): Promise<NavItemsResponse> {
    const data = await request.put('/api/nav/items', { items })
    const result = data.data as NavItemsResponse
    navCache = { expiresAt: Date.now() + NAV_CACHE_TTL_MS, value: result }
    return result
  },

  async deleteItem(entityType: string, entityId: string): Promise<NavItemsResponse> {
    const data = await request.delete(`/api/nav/items/${entityType}/${encodeURIComponent(entityId)}`)
    const result = data.data as NavItemsResponse
    navCache = { expiresAt: Date.now() + NAV_CACHE_TTL_MS, value: result }
    return result
  },

  clearCache() {
    navCache = null
  }
}
