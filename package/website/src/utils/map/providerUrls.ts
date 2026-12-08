/**
 * URL and geocoding helpers for the MapTiler / OpenStreetMap providers (REQ-286).
 *
 * Every request goes through the TrailSnap Server map proxy
 * (`/api/system/map-proxy/<scoped token>/<host>/<path>`), which adds the
 * provider key on the server. The browser and the mobile App never see a key
 * and never talk to third-party hosts directly.
 */
import { toServerUrl } from '@/config/server'

export type CompatProvider = 'maptiler' | 'osm'
export type MapTilerMode = 'raster' | 'vector'

export interface CompatRuntime {
  provider: CompatProvider
  accessToken: string
  mode?: MapTilerMode
  mapId?: string
}

export interface SearchItem {
  name: string
  address: string
  lonlat: string
}

export interface AddressComponent {
  province: string
  city: string
  district: string
  county: string
  nation: string
  address: string
}

export const MAPTILER_HOST = 'api.maptiler.com'
export const OSM_TILE_HOST = 'tile.openstreetmap.org'
export const NOMINATIM_HOST = 'nominatim.openstreetmap.org'

const MAP_ID_PATTERN = /^[A-Za-z0-9-]{1,64}$/

export const mapProxyBase = (accessToken: string): string =>
  toServerUrl(`/api/system/map-proxy/${encodeURIComponent(accessToken)}`)

export const safeMapId = (mapId?: string): string =>
  mapId && MAP_ID_PATTERN.test(mapId) ? mapId : 'streets-v4'

export function tileTemplates(runtime: CompatRuntime) {
  const base = mapProxyBase(runtime.accessToken)
  if (runtime.provider === 'osm') {
    return {
      streets: `${base}/${OSM_TILE_HOST}/{z}/{x}/{y}.png`,
      satellite: null as string | null,
      style: null as string | null,
      maxNativeZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
    }
  }
  return {
    streets: `${base}/${MAPTILER_HOST}/maps/streets-v4/256/{z}/{x}/{y}.png`,
    satellite: `${base}/${MAPTILER_HOST}/maps/satellite/256/{z}/{x}/{y}.jpg` as string | null,
    style: `${base}/${MAPTILER_HOST}/maps/${safeMapId(runtime.mapId)}/style.json` as string | null,
    maxNativeZoom: 20,
    attribution: '&copy; <a href="https://www.maptiler.com/copyright/" target="_blank" rel="noopener">MapTiler</a> '
      + '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
  }
}

const query = (params: Record<string, string | number | undefined>) => Object.entries(params)
  .filter(([, value]) => value !== undefined && value !== '')
  .map(([name, value]) => `${encodeURIComponent(name)}=${encodeURIComponent(String(value))}`)
  .join('&')

/** Forward search URL (place names). */
export function searchUrl(
  runtime: CompatRuntime,
  keyword: string,
  options: { limit?: number, proximity?: [number, number], autocomplete?: boolean } = {},
): string {
  const base = mapProxyBase(runtime.accessToken)
  const limit = Math.min(Math.max(options.limit || 10, 1), 10)
  if (runtime.provider === 'osm') {
    return `${base}/${NOMINATIM_HOST}/search?${query({
      q: keyword, format: 'jsonv2', addressdetails: 1, limit, 'accept-language': 'zh-CN,zh,en',
    })}`
  }
  // "/" would split the proxy path; MapTiler ignores it in place names anyway.
  const text = encodeURIComponent(keyword.replace(/\//g, ' ').trim())
  return `${base}/${MAPTILER_HOST}/geocoding/${text}.json?${query({
    language: 'zh',
    limit,
    autocomplete: options.autocomplete ? 'true' : 'false',
    proximity: options.proximity ? `${options.proximity[0]},${options.proximity[1]}` : undefined,
  })}`
}

/** Reverse geocoding URL (coordinates to address). */
export function reverseUrl(runtime: CompatRuntime, lng: number, lat: number): string {
  const base = mapProxyBase(runtime.accessToken)
  if (runtime.provider === 'osm') {
    return `${base}/${NOMINATIM_HOST}/reverse?${query({
      lat, lon: lng, format: 'jsonv2', addressdetails: 1, zoom: 14, 'accept-language': 'zh-CN,zh,en',
    })}`
  }
  return `${base}/${MAPTILER_HOST}/geocoding/${lng},${lat}.json?${query({ language: 'zh', limit: 1 })}`
}

// ---------------------------------------------------------------------------
// Result mapping to the shapes the Tianditu-based pages expect
// ---------------------------------------------------------------------------

export function parseSearchResults(provider: CompatProvider, data: any): SearchItem[] {
  if (provider === 'osm') {
    return (Array.isArray(data) ? data : [])
      .filter(item => item && item.lon != null && item.lat != null)
      .map(item => ({
        name: item.name || String(item.display_name || '').split(',')[0].trim(),
        address: item.display_name || item.name || '',
        lonlat: `${item.lon},${item.lat}`,
      }))
  }
  return ((data && data.features) || [])
    .filter((feature: any) => Array.isArray(feature?.center))
    .map((feature: any) => ({
      name: feature.text || feature.place_name || '',
      address: feature.place_name || feature.text || '',
      lonlat: `${feature.center[0]},${feature.center[1]}`,
    }))
}

const CITY_SUFFIX = /(?:市|州|盟|地区)$/

export function parseReverseResult(provider: CompatProvider, data: any): AddressComponent | null {
  if (provider === 'osm') {
    const a = data?.address
    if (!a) return null
    const province = a.state || a.province || a.region || ''
    const city = a.city || a.town || a.municipality || a.county || a.village || province
    const district = [a.city_district, a.district, a.county, a.suburb]
      .find((value: string | undefined) => value && value !== city) || ''
    return {
      province, city, district, county: district, nation: a.country || '', address: data.display_name || '',
    }
  }
  const feature = data?.features?.[0]
  if (!feature) return null
  const context: Record<string, string> = {}
  for (const item of [...(feature.context || []), feature]) {
    const type = String(item?.id || '').split('.')[0]
    if (type && !context[type]) context[type] = item.text
  }
  const province = context.region || context.state || ''
  const candidates = [context.subregion, context.county, context.municipality, context.place, context.locality]
    .filter(Boolean)
  const city = candidates.find(value => CITY_SUFFIX.test(value)) || candidates[0] || province
  const district = [context.county, context.municipality, context.municipal_district, context.locality]
    .find(value => value && value !== city) || ''
  return {
    province, city, district, county: district, nation: context.country || '', address: feature.place_name || '',
  }
}
