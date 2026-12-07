import { settingsApi } from '@/api/settings'
import { toServerUrl } from '@/config/server'
import type { CompatRuntime, MapTilerMode } from '@/utils/map/providerUrls'

export type MapProvider = 'tianditu' | 'maptiler' | 'osm'

export interface MapRuntimeInfo {
  provider: MapProvider
  accessToken: string
  mode?: MapTilerMode
  mapId?: string
}

export class MapLoadError extends Error {
  code: string
  constructor(message: string, code: string) {
    super(message)
    this.code = code
  }
}

let loadingPromise: Promise<string> | null = null
let runtimeInfo: MapRuntimeInfo | null = null

/** Provider details of the last successful load (no keys: those stay on the Server). */
export const getMapRuntimeInfo = (): MapRuntimeInfo | null => runtimeInfo

/** Forget the loaded provider, e.g. after the map settings were changed. */
export const resetMapLoader = () => {
  loadingPromise = null
  runtimeInfo = null
}

const requiredMapApis = ['Map', 'TileLayer', 'Marker', 'Label', 'Polyline', 'LngLat', 'Point', 'Geocoder', 'LocalSearch']
const isTiandituReady = () => !(window as any).T?.__compat
  && requiredMapApis.every(name => typeof (window as any).T?.[name] === 'function')

function clearTiandituModuleCache() {
  // SDK localStorage entries contain absolute proxy URLs (including a desktop
  // runtime's random port and scoped token). Cached scripts/styles are also
  // injected inline, which packaged WebViews can reject. Load external resources
  // on every fresh SDK initialization; normal HTTP caching remains available.
  try {
    const storage = window.localStorage
    const keys = Array.from({ length: storage.length }, (_, index) => storage.key(index))
    for (const key of keys) {
      if (key && /^TDT_(?:version|components\d+|style\d+)$/.test(key)) storage.removeItem(key)
    }
  } catch {
    // Storage may be unavailable in private/restricted WebViews.
  }
}

/**
 * Return a tile URL on the selected TrailSnap Server. The scoped token identifies
 * the user's server-side map configuration without exposing the provider key.
 */
export const getTiandituTileTemplate = (layer: 'vec_w' | 'cva_w', accessToken: string): string => {
  const serverPath = `/api/system/map-proxy/${encodeURIComponent(accessToken)}/t0.tianditu.gov.cn/DataServer?T=${layer}&x={x}&y={y}&l={z}`
  return toServerUrl(serverPath)
}

/**
 * Release a map when its page or dialog goes away. Maps from the MapTiler /
 * OpenStreetMap layer hold a WebGL context, a worker and window listeners
 * until removed; the Tianditu map has no remove(), so it is left alone.
 */
export const releaseMap = (map: any): void => {
  if (!map || typeof map.remove !== 'function') return
  try { map.remove() } catch { /* already removed */ }
}

export const loadMapScript = async (): Promise<string> => {
  if (loadingPromise) return loadingPromise

  loadingPromise = (async () => {
    // 1. Ask the Server for a scoped map token; the real provider key never
    // leaves the Server.
    let runtime
    try {
        runtime = await settingsApi.getMapRuntime()
    } catch (e) {
        const detail = (e as any)?.response?.data?.detail
        if (detail === 'Map API Key is missing') {
          throw new MapLoadError('Map API Key is missing', 'MAP_KEY_MISSING')
        }
        throw new MapLoadError('Failed to fetch map runtime', 'SETTINGS_ERROR')
    }

    const accessToken = runtime?.access_token || ''
    if (!accessToken) {
      throw new MapLoadError('Map API Key is missing', 'MAP_KEY_MISSING')
    }

    const { provider } = runtime

    // 2. Load Provider Script
    if (provider === 'tianditu') {
      await loadTianditu(accessToken)
      runtimeInfo = { provider, accessToken }
      return accessToken
    }
    if (provider === 'maptiler' || provider === 'osm') {
      // MapTiler / OpenStreetMap: a Tianditu-compatible API on Leaflet, so the
      // map pages work unchanged. Tiles and geocoding go through the Server proxy.
      const compat: CompatRuntime = {
        provider,
        accessToken,
        mode: runtime.mode === 'vector' ? 'vector' : 'raster',
        mapId: runtime.map_id,
      }
      try {
        const { installLeafletCompat } = await import('@/utils/map/leafletCompat')
        await installLeafletCompat(compat)
      } catch {
        throw new MapLoadError('Failed to load map script', 'SCRIPT_LOAD_ERROR')
      }
      runtimeInfo = { ...compat }
      return accessToken
    }
    throw new MapLoadError(`Provider ${provider} is not supported yet`, 'UNSUPPORTED_PROVIDER')
  })()

  return loadingPromise.catch(e => {
      loadingPromise = null // Reset on error so we can retry
      throw e
  })
}

const loadTianditu = (accessToken: string) => {
  return new Promise<void>((resolve, reject) => {
    if (isTiandituReady()) {
      resolve()
      return
    }

    clearTiandituModuleCache()
    const script = document.createElement('script')
    let readinessTimer: ReturnType<typeof setTimeout> | undefined
    const timeout = window.setTimeout(() => {
      fail(new MapLoadError('天地图组件加载超时，请重试', 'SCRIPT_LOAD_TIMEOUT'))
    }, 20000)
    const fail = (error: MapLoadError) => {
      window.clearTimeout(timeout)
      if (readinessTimer) window.clearTimeout(readinessTimer)
      script.remove()
      reject(error)
    }
    const waitUntilReady = () => {
      if (isTiandituReady()) {
        window.clearTimeout(timeout)
        resolve()
      } else {
        readinessTimer = window.setTimeout(waitUntilReady, 100)
      }
    }
    // Every runtime loads the SDK through TrailSnap Server. The response is
    // rewritten so SDK subrequests keep using the same scoped map token.
    script.src = toServerUrl(`/api/system/map-proxy/${encodeURIComponent(accessToken)}/api.tianditu.gov.cn/api?v=4.0`)
    script.type = 'text/javascript'
    script.onload = waitUntilReady
    script.onerror = () => fail(new MapLoadError('Failed to load map script', 'SCRIPT_LOAD_ERROR'))
    document.head.appendChild(script)
  })
}
