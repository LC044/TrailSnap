/**
 * Tianditu-compatible map API on Leaflet for the MapTiler / OpenStreetMap
 * providers (REQ-286).
 *
 * The map pages (LocationMap, LocationTrajectoryView, AddSceneDialog and
 * useLocationMap) are written against the subset of the Tianditu JS API
 * (`window.T`) listed below. When another provider is selected, mapLoader
 * installs this implementation instead of loading the Tianditu SDK, so the
 * pages keep working unchanged.
 *
 * Tile layers: pages still pass the Tianditu templates from
 * `getTiandituTileTemplate()`. Here `T=vec_w` becomes the provider's street
 * map, `T=img_w` its satellite map and the `cva_w`/`cia_w` label overlays are
 * dropped (MapTiler and OSM street maps carry their own labels).
 *
 * MapTiler offers two display modes:
 *  - raster: standard 256px tiles, light and works everywhere;
 *  - vector: the map is drawn locally by MapLibre GL from vector tiles, using
 *    a MapTiler map ID (standard or a user's custom map). Falls back to raster
 *    tiles when WebGL is unavailable. Place names: Chinese in mainland China and
 *    Taiwan, Chinese/Japanese/English in Japan, English elsewhere with Chinese for
 *    countries and national/state capitals (see localizeStyleLabels).
 */
import {
  parseReverseResult,
  parseSearchResults,
  reverseUrl,
  searchUrl,
  tileTemplates,
  type CompatRuntime,
  type SearchItem,
} from './providerUrls'
import { CHINA_OUTLINE, HONG_KONG_OUTLINE, JAPAN_OUTLINE, MACAO_OUTLINE, SINGAPORE_OUTLINE, polygon } from './labelRegions'
// MapLibre and its Leaflet plugin are served as their prebuilt files and loaded
// with <script> on demand. Bundling them pushed `vite build` past the default
// Node heap on the 7 GB macOS runner.
import maplibreScriptUrl from 'maplibre-gl/dist/maplibre-gl.js?url'
import maplibreStyleUrl from 'maplibre-gl/dist/maplibre-gl.css?url'
import maplibreLeafletUrl from '@maplibre/maplibre-gl-leaflet/leaflet-maplibre-gl.js?url'

type AnyLeaflet = any

const TYPE_STORAGE_KEY = 'trailsnap_map_type'
const OSM_SEARCH_INTERVAL_MS = 1100 // Nominatim usage policy: at most 1 request per second

const readMapType = (): string => {
  try { return window.localStorage.getItem(TYPE_STORAGE_KEY) || 'streets' } catch { return 'streets' }
}
const writeMapType = (value: string) => {
  try { window.localStorage.setItem(TYPE_STORAGE_KEY, value) } catch { /* storage unavailable */ }
}

/** Chinese name when the map data has one, otherwise the local name. */
export const CHINESE_LABEL = ['coalesce', ['get', 'name:zh-Hans'], ['get', 'name:zh'], ['get', 'name'], '']

const IN_JAPAN = ['within', polygon(JAPAN_OUTLINE)]
const IN_CHINA = ['all', ['within', polygon(CHINA_OUTLINE)], ['!', ['within', polygon(HONG_KONG_OUTLINE, MACAO_OUTLINE)]]]
const IN_BILINGUAL = ['within', polygon(HONG_KONG_OUTLINE, MACAO_OUTLINE, SINGAPORE_OUTLINE)]

const differs = (line: string, ...earlier: string[]) =>
  ['any', ['==', ['var', line], ''], ...earlier.map(name => ['==', ['var', line], ['var', name]])]
const lineIf = (hide: unknown[], name: string) => ['case', hide, '', ['concat', '\n', ['var', name]]]

/**
 * Names a label can use: zh = Chinese or else local, cn = Chinese only (may be
 * empty), local = local name, en = English or else local.
 */
const names = (body: unknown) => ['let',
  'zh', CHINESE_LABEL,
  'cn', ['coalesce', ['get', 'name:zh-Hans'], ['get', 'name:zh'], ''],
  'local', ['coalesce', ['get', 'name'], ''],
  'en', ['coalesce', ['get', 'name:en'], ['get', 'name'], ''],
  body]

/** Japan: Chinese, Japanese, English, one per line, skipping repeats (东京 / 東京 / Tokyo). */
const JAPAN = ['concat', ['var', 'zh'], lineIf(differs('local', 'zh'), 'local'), lineIf(differs('en', 'zh', 'local'), 'en')]
/** Chinese, then English (首尔 / Seoul, 伦敦 / London): countries and capitals elsewhere, every place in Hong Kong, Macao and Singapore. */
const WORLD_MAJOR = ['case', ['==', ['var', 'cn'], ''], ['var', 'en'], ['concat', ['var', 'cn'], lineIf(differs('en', 'cn'), 'en')]]
/** Elsewhere, everything else: English (Manchester, Camden Town, Gangnam-gu). */
const WORLD_OTHER = ['var', 'en']

/**
 * Label rule by region: mainland China and Taiwan show Chinese only; Japan shows
 * Chinese, Japanese and English; Hong Kong, Macao and Singapore show Chinese and
 * English for every place; everywhere else shows English, with the Chinese name
 * above it for countries and capitals.
 * `major` is true/false for the whole layer, or an expression per feature.
 */
export const placeLabel = (major: boolean | unknown[]) => names(['case',
  IN_CHINA, ['var', 'zh'],
  IN_JAPAN, JAPAN,
  IN_BILINGUAL, WORLD_MAJOR,
  major === true ? WORLD_MAJOR : major === false ? WORLD_OTHER : ['case', major, WORLD_MAJOR, WORLD_OTHER]])

/**
 * Names along roads and rivers stay on one line: Chinese in China, Japanese in
 * Japan, Chinese and English side by side in Hong Kong, Macao and Singapore
 * (弥敦道 Nathan Road), English elsewhere.
 */
const SIDE_BY_SIDE = ['case', differs('cn', 'en'), ['var', 'en'], ['concat', ['var', 'cn'], ' ', ['var', 'en']]]
export const LINE_LABEL = names(['case', IN_CHINA, ['var', 'zh'], IN_JAPAN, ['var', 'local'], IN_BILINGUAL, SIDE_BY_SIDE, ['var', 'en']])

/**
 * Countries, national capitals and state/province capitals get a Chinese name
 * outside China and Japan. `capital` is 20 (national) and 30/40 (state, region or
 * province, depending on the country) in MapTiler v4 data, and 2/4 in older
 * (OpenMapTiles) data; other cities have none or 50+.
 */
const IS_CAPITAL = ['match', ['get', 'capital'], [2, 4, 20, 30, 40], true, false]
const COUNTRY_LAYERS = new Set(['country_label', 'country_disputed_label'])
const majorFor = (layer: any): boolean | unknown[] => {
  const source = layer['source-layer']
  if (COUNTRY_LAYERS.has(source)) return true
  if (source === 'city_label') return IS_CAPITAL
  if (source === 'place') return ['any', ['==', ['get', 'class'], 'country'], IS_CAPITAL]
  return false
}

/**
 * MapTiler styles label places in English/Latin by default. Switch every label
 * that shows a place name to the regional rule (placeLabel; LINE_LABEL along
 * roads and rivers). Labels that show something else (road numbers, house
 * numbers, elevations) are left as they are.
 */
export function localizeStyleLabels<T extends { layers?: any[] }>(style: T): T {
  for (const layer of style?.layers || []) {
    const field = layer?.type === 'symbol' ? layer.layout?.['text-field'] : undefined
    if (field !== undefined && /\bname/.test(JSON.stringify(field))) {
      const alongLine = String(layer.layout['symbol-placement'] || '').startsWith('line')
      layer.layout['text-field'] = alongLine ? LINE_LABEL : placeLabel(majorFor(layer))
    }
  }
  return style
}

export function hasWebGL(): boolean {
  try {
    const canvas = document.createElement('canvas')
    return !!(canvas.getContext('webgl2') || canvas.getContext('webgl'))
  } catch {
    return false
  }
}

export function createTiandituCompat(
  L: AnyLeaflet,
  runtime: CompatRuntime,
  deps: { fetch?: typeof fetch, useVector?: boolean } = {},
) {
  const doFetch: typeof fetch = deps.fetch || ((...args) => window.fetch(...args))
  const tiles = tileTemplates(runtime)
  const useVector = runtime.provider === 'maptiler' && runtime.mode === 'vector'
    && (deps.useVector ?? (!!L.maplibreGL && hasWebGL()))
  const mapTypes: Array<[string, string]> = runtime.provider !== 'maptiler'
    ? []
    : useVector
      ? [['streets', '街道'], ['satellite', '卫星'], ['hybrid', '混合']]
      : [['streets', '街道'], ['satellite', '卫星']]
  /** Saved street/satellite choice, limited to what this map offers (hybrid only when drawn locally). */
  const currentMapType = (): string => {
    const saved = readMapType()
    return mapTypes.some(([type]) => type === saved) ? saved : 'streets'
  }
  /** Marks the container so dark mode only darkens the street map, never satellite imagery. */
  const markMapType = (el: HTMLElement | null | undefined, type: string) => {
    if (el?.setAttribute) el.setAttribute('data-map-type', type)
  }

  // ---------- basic types ----------
  function toLL(p: any) {
    if (!p) return null
    if (p instanceof L.LatLng) return p
    const lat = typeof p.getLat === 'function' ? p.getLat() : p.lat
    const lng = typeof p.getLng === 'function' ? p.getLng() : p.lng
    return L.latLng(lat, lng)
  }
  function fromLL(ll: any) { return new (LngLat as any)(ll.lng, ll.lat) }

  function LngLat(this: any, lng: any, lat: any) { this.lng = Number(lng); this.lat = Number(lat) }
  LngLat.prototype.getLng = function () { return this.lng }
  LngLat.prototype.getLat = function () { return this.lat }
  LngLat.prototype.equals = function (o: any) { return !!o && o.lng === this.lng && o.lat === this.lat }
  LngLat.prototype.distanceTo = function (o: any) { return L.latLng(this.lat, this.lng).distanceTo(toLL(o)) }

  function Point(this: any, x: any, y: any) { this.x = Number(x) || 0; this.y = Number(y) || 0 }

  function Bounds(this: any, b: any) { this._b = b }
  Bounds.prototype.getSouthWest = function () { return fromLL(this._b.getSouthWest()) }
  Bounds.prototype.getNorthEast = function () { return fromLL(this._b.getNorthEast()) }
  Bounds.prototype.getCenter = function () { return fromLL(this._b.getCenter()) }
  Bounds.prototype.contains = function (p: any) { return this._b.contains(toLL(p)) }

  // Tianditu handlers expect e.lnglat
  function wrapEvent(e: any, target: any) {
    const out: any = { type: e.type, target, originalEvent: e.originalEvent }
    if (e.latlng) out.lnglat = fromLL(e.latlng)
    if (e.containerPoint) out.containerPoint = new (Point as any)(e.containerPoint.x, e.containerPoint.y)
    return out
  }
  function addEvents(proto: any) {
    proto.addEventListener = function (type: string, fn: (e: any) => void) {
      this._handlers = this._handlers || []
      const wrapped = (e: any) => fn.call(this, wrapEvent(e, this))
      this._handlers.push([type, fn, wrapped])
      this._eventTarget().on(type, wrapped)
    }
    proto.removeEventListener = function (type: string, fn?: (e: any) => void) {
      const keep: any[] = []
      for (const handler of this._handlers || []) {
        if (handler[0] === type && (!fn || handler[1] === fn)) this._eventTarget().off(type, handler[2])
        else keep.push(handler)
      }
      this._handlers = keep
    }
  }

  // ---------- base layers ----------
  function rasterLayer(url: string, opt: any = {}) {
    return L.tileLayer(url, {
      minZoom: opt.minZoom || 1,
      maxZoom: opt.maxZoom || 18,
      maxNativeZoom: tiles.maxNativeZoom,
      opacity: opt.opacity == null ? 1 : opt.opacity,
      zIndex: opt.zIndex,
      attribution: tiles.attribution,
    })
  }

  let cachedStyle: Promise<any> | null = null
  const streetStyle = () => {
    cachedStyle ||= doFetch(tiles.style!, { credentials: 'omit' }).then(response => {
      if (!response.ok) throw new Error(`style ${response.status}`)
      return response.json()
    }).then(localizeStyleLabels).catch(error => {
      cachedStyle = null
      throw error
    })
    return cachedStyle
  }
  const satelliteSource = () => ({ type: 'raster', tileSize: 256, maxzoom: 20, tiles: [tiles.satellite] })
  function styleFor(type: string): Promise<any> {
    if (type === 'satellite') {
      return Promise.resolve({
        version: 8, sources: { sat: satelliteSource() }, layers: [{ id: 'sat', type: 'raster', source: 'sat' }],
      })
    }
    if (type === 'hybrid') {
      return streetStyle().then(base => {
        const style = JSON.parse(JSON.stringify(base))
        style.sources.sat = satelliteSource()
        const keep = style.layers.filter((layer: any) =>
          layer.type === 'symbol' || (layer.type === 'line' && /boundary|admin/i.test(layer.id)))
        for (const layer of keep) {
          if (layer.type === 'symbol' && layer.paint && layer.paint['text-color'] !== undefined) {
            layer.paint['text-color'] = '#ffffff'
            layer.paint['text-halo-color'] = 'rgba(0,0,0,0.75)'
            layer.paint['text-halo-width'] = 1.2
          }
        }
        style.layers = [{ id: 'sat', type: 'raster', source: 'sat' }, ...keep]
        return style
      })
    }
    return streetStyle()
  }

  function vectorLayer(opt: any = {}) {
    const layer = L.maplibreGL({
      // Empty until the (label-localized) style is applied when the layer is added.
      style: { version: 8, sources: {}, layers: [] },
      attributionControl: false,
      attribution: tiles.attribution,
      minZoom: opt.minZoom || 1,
      maxZoom: opt.maxZoom || 18,
    })
    layer.on('add', () => applyVectorType(layer, currentMapType()))
    return layer
  }
  function applyVectorType(layer: any, type: string) {
    const glMap = layer.getMaplibreMap && layer.getMaplibreMap()
    if (!glMap) return
    styleFor(type).then(style => glMap.setStyle(style)).catch(error => console.warn('[map] style', error))
  }

  /** Base layer that follows the street/satellite(/hybrid) choice. */
  function BaseLayer(this: any, opt: any = {}) {
    this._opt = opt
    this._isVector = useVector
    this._l = useVector ? vectorLayer(opt) : rasterLayer(
      currentMapType() === 'satellite' && tiles.satellite ? tiles.satellite : tiles.streets, opt)
  }
  BaseLayer.prototype.setType = function (type: string) {
    markMapType(this._l._map?.getContainer?.(), type)
    if (this._isVector) { applyVectorType(this._l, type); return }
    this._l.setUrl(type === 'satellite' && tiles.satellite ? tiles.satellite : tiles.streets)
  }

  function TileLayer(this: any, url: string, opt: any = {}) {
    const value = String(url || '')
    if (/[?&]T=vec_w(?:&|$)/.test(value)) {
      const base = new (BaseLayer as any)(opt)
      this._l = base._l
      this._base = base
    } else if (/[?&]T=c[iv]a_w(?:&|$)/.test(value)) {
      this._l = L.layerGroup() // label overlays are part of the street map here
    } else if (/[?&]T=img_w(?:&|$)/.test(value)) {
      this._l = rasterLayer(tiles.satellite || tiles.streets, opt)
    } else {
      this._l = L.tileLayer(value, { minZoom: opt.minZoom || 1, maxZoom: opt.maxZoom || 18 })
    }
  }
  TileLayer.prototype.setOpacity = function (v: number) { this._l.setOpacity?.(v) }
  TileLayer.prototype.setZIndex = function (v: number) { this._l.setZIndex?.(v) }

  const TypeControl = mapTypes.length && L.Control ? L.Control.extend({
    options: { position: 'bottomright' },
    initialize(this: any, base: any) { this._base = base },
    onAdd(this: any) {
      const box = L.DomUtil.create('div', 'ts-map-type')
      for (const [type, label] of mapTypes) {
        const button = L.DomUtil.create('button', '', box)
        button.type = 'button'
        button.textContent = label
        button.setAttribute('data-type', type)
        L.DomEvent.on(button, 'click', (event: Event) => {
          L.DomEvent.stop(event)
          writeMapType(type)
          this._mark()
          this._base.setType(type)
        })
      }
      L.DomEvent.disableClickPropagation(box)
      L.DomEvent.disableScrollPropagation(box)
      this._box = box
      this._mark()
      return box
    },
    _mark(this: any) {
      const current = currentMapType()
      for (const button of Array.from(this._box.children) as HTMLElement[]) {
        button.className = button.getAttribute('data-type') === current ? 'on' : ''
      }
    },
  }) : null

  // ---------- Map ----------
  function TMap(this: any, container: any, opt: any = {}) {
    const el = typeof container === 'string' ? document.getElementById(container) : container
    // Pages re-create maps in the same element: release the previous one first,
    // so its WebGL context, worker and listeners do not pile up.
    if (el) {
      try { el.__tsCompatMap?.remove() } catch { /* already gone */ }
      el.__tsCompatMap = this
      if (el._leaflet_id) el._leaflet_id = undefined
    }
    this._m = L.map(el, {
      zoomControl: false, attributionControl: true, minZoom: 1, maxZoom: 18,
      worldCopyJump: true, doubleClickZoom: true, scrollWheelZoom: false, zoomSnap: 1,
    })
    this._m.attributionControl?.setPrefix(false)
    this._overlays = []
    const layers = opt.layers && opt.layers.length ? opt.layers : [new (TileLayer as any)('?T=vec_w')]
    for (const layer of layers) (layer._l || layer).addTo(this._m)
    const base = layers.find((layer: any) => layer._base)?._base
    markMapType(el, base ? currentMapType() : 'streets')
    // Only on maps big enough for the switch (not on small previews)
    if (TypeControl && base && el && el.clientWidth >= 300 && el.clientHeight >= 220) {
      new TypeControl(base).addTo(this._m)
    }
    if (opt.center) this._m.setView(toLL(opt.center), opt.zoom || 4)
    // Pages often create the map while the container is still being laid out.
    setTimeout(() => { try { this._m.invalidateSize() } catch { /* removed */ } }, 200)
    if (typeof ResizeObserver !== 'undefined' && el) {
      try {
        this._resize = new ResizeObserver(() => { try { this._m.invalidateSize() } catch { /* removed */ } })
        this._resize.observe(el)
      } catch { /* unsupported */ }
    }
  }
  addEvents(TMap.prototype)
  const M = TMap.prototype
  M._eventTarget = function () { return this._m }
  M.centerAndZoom = function (p: any, z?: number) { this._m.setView(toLL(p), z == null ? this._m.getZoom() || 4 : z) }
  M.setCenter = function (p: any) { this._m.setView(toLL(p), this._m.getZoom()) }
  M.panTo = function (p: any, z?: number) { if (z != null) this._m.setView(toLL(p), z); else this._m.panTo(toLL(p)) }
  M.panBy = function (pt: any) { this._m.panBy([pt.x, pt.y]) }
  M.setZoom = function (z: number) { this._m.setZoom(z) }
  M.getZoom = function () { return this._m.getZoom() }
  M.zoomIn = function () { this._m.zoomIn() }
  M.zoomOut = function () { this._m.zoomOut() }
  M.setMinZoom = function (z: number) { this._m.setMinZoom(z) }
  M.setMaxZoom = function (z: number) { this._m.setMaxZoom(z) }
  M.getCenter = function () { return fromLL(this._m.getCenter()) }
  M.getBounds = function () { return new (Bounds as any)(this._m.getBounds()) }
  M.getContainer = function () { return this._m.getContainer() }
  M.getSize = function () { const s = this._m.getSize(); return new (Point as any)(s.x, s.y) }
  M.checkResize = function () { this._m.invalidateSize() }
  M.setViewport = function (points: any[]) {
    const list = (points || []).map(toLL).filter(Boolean)
    if (!list.length) return
    if (list.length === 1) { this._m.setView(list[0], Math.max(this._m.getZoom() || 0, 12)); return }
    this._m.fitBounds(L.latLngBounds(list), { padding: [40, 40], maxZoom: 16 })
  }
  M.enableScrollWheelZoom = function () { this._m.scrollWheelZoom.enable() }
  M.disableScrollWheelZoom = function () { this._m.scrollWheelZoom.disable() }
  M.enableDoubleClickZoom = function () { this._m.doubleClickZoom.enable() }
  M.disableDoubleClickZoom = function () { this._m.doubleClickZoom.disable() }
  M.enableDrag = function () { this._m.dragging.enable() }
  M.disableDrag = function () { this._m.dragging.disable() }
  M.enableInertia = M.disableInertia = M.enableKeyboard = M.disableKeyboard = M.enableContinuousZoom = () => undefined
  M.addControl = M.removeControl = M.setMapType = () => undefined
  M.addLayer = function (t: any) { (t._l || t).addTo(this._m) }
  M.removeLayer = function (t: any) { this._m.removeLayer(t._l || t) }
  M.addOverLay = function (o: any) {
    if (!o || !o._layer) return
    o._map = this
    o._layer().addTo(this._m)
    o._afterAdd?.()
    if (!this._overlays.includes(o)) this._overlays.push(o)
  }
  M.removeOverLay = function (o: any) {
    if (!o || !o._layer) return
    try { this._m.removeLayer(o._layer()) } catch { /* not on map */ }
    const index = this._overlays.indexOf(o)
    if (index >= 0) this._overlays.splice(index, 1)
  }
  M.clearOverLays = M.clearOverLay = function () {
    for (const o of this._overlays) { try { this._m.removeLayer(o._layer()) } catch { /* not on map */ } }
    this._overlays = []
    this._m.closePopup()
  }
  M.getOverlays = function () { return this._overlays.slice() }
  M.openInfoWindow = function (infoWindow: any, p?: any) {
    const offset = infoWindow._opt.offset || new (Point as any)(0, 0)
    L.popup({ offset: [offset.x, offset.y + 7], maxWidth: 320 })
      .setLatLng(toLL(p || infoWindow._pos)).setContent(infoWindow._content).openOn(this._m)
  }
  M.closeInfoWindow = function () { this._m.closePopup() }
  M.lngLatToContainerPoint = function (p: any) {
    const q = this._m.latLngToContainerPoint(toLL(p)); return new (Point as any)(q.x, q.y)
  }
  M.containerPointToLngLat = function (pt: any) { return fromLL(this._m.containerPointToLatLng([pt.x, pt.y])) }
  M.remove = M.destroy = function () {
    if (this._removed) return
    this._removed = true
    try { this._resize?.disconnect() } catch { /* ignore */ }
    try {
      const el = this._m.getContainer()
      if (el.__tsCompatMap === this) el.__tsCompatMap = undefined
    } catch { /* no container */ }
    try { this._m.remove() } catch { /* already removed */ }
  }

  // ---------- Marker (default pin) ----------
  const PIN = L.divIcon({
    className: 'ts-map-pin', iconSize: [26, 36], iconAnchor: [13, 36], popupAnchor: [0, -30],
    html: '<svg width="26" height="36" viewBox="0 0 26 36"><path d="M13 0C5.8 0 0 5.8 0 13c0 9.6 13 23 13 23s13-13.4 13-23C26 5.8 20.2 0 13 0z" fill="#2563eb" stroke="#fff" stroke-width="2"/><circle cx="13" cy="13" r="4.5" fill="#fff"/></svg>',
  })
  function Marker(this: any, p: any, opt: any = {}) {
    this._mk = L.marker(toLL(p), { icon: PIN, title: opt.title || '', draggable: false })
    this._drag = false
  }
  addEvents(Marker.prototype)
  const K = Marker.prototype
  K._eventTarget = function () { return this._mk }
  K._layer = function () { return this._mk }
  K._afterAdd = function () { if (this._mk.dragging) this._drag ? this._mk.dragging.enable() : this._mk.dragging.disable() }
  K.getLngLat = function () { return fromLL(this._mk.getLatLng()) }
  K.setLngLat = function (p: any) { this._mk.setLatLng(toLL(p)) }
  K.enableDragging = function () { this._drag = true; this._mk.dragging?.enable() }
  K.disableDragging = function () { this._drag = false; this._mk.dragging?.disable() }
  K.setTitle = function (title: string) { this._mk.options.title = title; const e = this._mk.getElement(); if (e) e.title = title }
  K.setIcon = () => undefined
  K.setZIndexOffset = function (z: number) { this._mk.setZIndexOffset(z) }
  K.openInfoWindow = function (infoWindow: any) { this._map?.openInfoWindow(infoWindow, this.getLngLat()) }

  // ---------- Label (HTML at a position + offset) ----------
  function Label(this: any, opt: any = {}) {
    this._text = opt.text == null ? '' : String(opt.text)
    this._off = opt.offset || new (Point as any)(0, 0)
    this._bg = '#fff'; this._border = 1; this._color = ''; this._size = ''; this._title = opt.title || ''
    this._mk = L.marker(toLL(opt.position), { icon: this._icon(), interactive: true, keyboard: false })
  }
  addEvents(Label.prototype)
  const B = Label.prototype
  B._eventTarget = function () { return this._mk }
  B._layer = function () { return this._mk }
  B._icon = function () {
    const style = `background:${this._bg};`
      + (this._border ? `border:${this._border}px solid #888;padding:1px 4px;` : 'border:0;')
      + (this._color ? `color:${this._color};` : '')
      + (this._size ? `font-size:${this._size}px;` : '')
    const title = this._title ? ` title="${String(this._title).replace(/"/g, '&quot;')}"` : ''
    return L.divIcon({
      className: 'tdt-label', iconSize: null, iconAnchor: [-this._off.x, -this._off.y],
      html: `<div style="${style}"${title}>${this._text}</div>`,
    })
  }
  B._refresh = function () { this._mk.setIcon(this._icon()) }
  B.setBackgroundColor = function (c: string) { this._bg = c; this._refresh() }
  B.setBorderLine = function (w: number) { this._border = Number(w) || 0; this._refresh() }
  B.setBorderColor = () => undefined
  B.setFontColor = function (c: string) { this._color = c; this._refresh() }
  B.setFontSize = function (s: string) { this._size = s; this._refresh() }
  B.setTitle = function (t: string) { this._title = t; this._refresh() }
  B.setLabel = function (t: string) { this._text = String(t); this._refresh() }
  B.getLabel = function () { return this._text }
  B.setLngLat = function (p: any) { this._mk.setLatLng(toLL(p)) }
  B.getLngLat = function () { return fromLL(this._mk.getLatLng()) }
  B.setOffset = function (o: any) { this._off = o; this._refresh() }
  B.setZindex = B.setZIndex = function (z: number) { this._mk.setZIndexOffset(z) }

  // ---------- Polyline / Polygon ----------
  function pathOptions(opt: any = {}) {
    return {
      color: opt.color || '#0000ff',
      weight: opt.weight == null ? 3 : opt.weight,
      opacity: opt.opacity == null ? 0.5 : opt.opacity,
      fillColor: opt.fillColor || opt.color || '#0000ff',
      fillOpacity: opt.fillOpacity == null ? 0.2 : opt.fillOpacity,
      dashArray: opt.lineStyle === 'dashed' ? '8 6' : null,
    }
  }
  function Polyline(this: any, points: any[], opt?: any) { this._p = L.polyline((points || []).map(toLL), pathOptions(opt)) }
  function Polygon(this: any, points: any[], opt?: any) { this._p = L.polygon((points || []).map(toLL), pathOptions(opt)) }
  for (const Ctor of [Polyline, Polygon]) {
    const P = Ctor.prototype
    addEvents(P)
    P._eventTarget = function () { return this._p }
    P._layer = function () { return this._p }
    P.setLngLats = function (points: any[]) { this._p.setLatLngs(points.map(toLL)) }
    P.getLngLats = function () {
      let list = this._p.getLatLngs()
      list = Array.isArray(list[0]) ? list[0] : list
      return list.map(fromLL)
    }
    P.setColor = function (c: string) { this._p.setStyle({ color: c }) }
    P.setWeight = function (w: number) { this._p.setStyle({ weight: w }) }
    P.setOpacity = function (o: number) { this._p.setStyle({ opacity: o }) }
    P.setFillColor = function (c: string) { this._p.setStyle({ fillColor: c }) }
    P.setFillOpacity = function (o: number) { this._p.setStyle({ fillOpacity: o }) }
    P.setLineStyle = function (s: string) { this._p.setStyle({ dashArray: s === 'dashed' ? '8 6' : null }) }
    P.getBounds = function () { return new (Bounds as any)(this._p.getBounds()) }
  }

  // ---------- InfoWindow ----------
  function InfoWindow(this: any, content: any, opt: any = {}) { this._content = content; this._opt = opt }
  InfoWindow.prototype.setContent = function (c: any) { this._content = c }
  InfoWindow.prototype.getContent = function () { return this._content }
  InfoWindow.prototype.setLngLat = function (p: any) { this._pos = p }

  // ---------- search & reverse geocoding (through the server proxy) ----------
  let nextOsmSlot = 0
  const throttle = async () => {
    if (runtime.provider !== 'osm') return
    // Reserve the slot before waiting, so requests made at the same moment
    // are spaced out instead of all waking up together.
    const now = Date.now()
    const slot = Math.max(now, nextOsmSlot)
    nextOsmSlot = slot + OSM_SEARCH_INTERVAL_MS
    if (slot > now) await new Promise(resolve => setTimeout(resolve, slot - now))
  }
  const getJson = async (url: string) => {
    await throttle()
    const response = await doFetch(url, { credentials: 'omit' })
    if (!response.ok) throw new Error(`geocoding ${response.status}`)
    return response.json()
  }
  // Remember the coordinates of the current suggestions, so picking one lands
  // exactly on it instead of on the first result of a new search for its name.
  const suggestions = new Map<string, SearchItem>()

  function SearchResult(this: any, type: number, data: any) { this._t = type; this._d = data }
  SearchResult.prototype.getResultType = function () { return String(this._t) }
  SearchResult.prototype.getSuggests = function () { return this._d.suggests || [] }
  SearchResult.prototype.getPois = function () { return this._d.pois || [] }
  SearchResult.prototype.getArea = function () { return null }
  SearchResult.prototype.getCount = function () { return (this._d.pois || this._d.suggests || []).length }

  function LocalSearch(this: any, map: any, opt: any = {}) { this._map = map; this._opt = opt }
  LocalSearch.prototype.search = function (keyword: string, type?: number) {
    const done = this._opt.onSearchComplete || (() => undefined)
    const text = String(keyword || '').trim()
    if (type !== 4 && suggestions.has(text)) {
      done(new (SearchResult as any)(1, { pois: [suggestions.get(text)] }))
      return
    }
    if (type === 4 && runtime.provider === 'osm') {
      // Nominatim does not allow search-as-you-type; offer the typed text as
      // the only suggestion and search once it is picked.
      done(new (SearchResult as any)(4, { suggests: text ? [{ name: text, address: '搜索此地点', lonlat: '' }] : [] }))
      return
    }
    // MapTiler takes the text in the URL path, where "/" is dropped.
    if (!(runtime.provider === 'maptiler' ? text.replace(/\//g, ' ').trim() : text)) {
      done(new (SearchResult as any)(type === 4 ? 4 : 1, { suggests: [], pois: [] }))
      return
    }
    let proximity: [number, number] | undefined
    try { const c = this._map.getCenter(); proximity = [c.lng, c.lat] } catch { /* no map */ }
    getJson(searchUrl(runtime, text, { limit: this._opt.pageCapacity || 10, proximity, autocomplete: type === 4 }))
      .then(data => {
        const items = parseSearchResults(runtime.provider, data)
        if (type === 4) {
          // Only the latest list counts: the same name in another city must not
          // send a later pick back to an old result.
          suggestions.clear()
          for (const item of items) if (item.name && !suggestions.has(item.name)) suggestions.set(item.name, item)
          done(new (SearchResult as any)(4, { suggests: items }))
        } else {
          done(new (SearchResult as any)(1, { pois: items }))
        }
      })
      .catch(error => {
        console.warn('[map] search failed', error)
        done(new (SearchResult as any)(type === 4 ? 4 : 1, { suggests: [], pois: [] }))
      })
  }
  LocalSearch.prototype.setPageCapacity = function (n: number) { this._opt.pageCapacity = n }
  LocalSearch.prototype.clearResults = () => undefined

  function GeoResult(this: any, status: number, data: any = {}) { this._s = status; this._d = data }
  GeoResult.prototype.getStatus = function () { return this._s }
  GeoResult.prototype.getMsg = function () { return this._s === 0 ? 'ok' : 'failed' }
  GeoResult.prototype.getAddress = function () { return this._d.address || '' }
  GeoResult.prototype.getAddressComponent = function () { return this._d.comp || {} }
  GeoResult.prototype.getLocationPoint = function () { return this._d.point || null }

  function Geocoder() { /* stateless */ }
  Geocoder.prototype.getLocation = function (p: any, callback: (result: any) => void) {
    if (!p || typeof p === 'string') { callback(new (GeoResult as any)(1)); return }
    const lng = typeof p.getLng === 'function' ? p.getLng() : p.lng
    const lat = typeof p.getLat === 'function' ? p.getLat() : p.lat
    getJson(reverseUrl(runtime, lng, lat))
      .then(data => {
        const comp = parseReverseResult(runtime.provider, data)
        callback(comp
          ? new (GeoResult as any)(0, { address: comp.address, comp, point: new (LngLat as any)(lng, lat) })
          : new (GeoResult as any)(1))
      })
      .catch(error => {
        console.warn('[map] reverse geocoding failed', error)
        callback(new (GeoResult as any)(1))
      })
  }

  return {
    Map: TMap, TileLayer, LngLat, Point, Marker, Label, Polyline, Polygon, InfoWindow,
    LocalSearch, Geocoder, Bounds, __compat: `leaflet-${runtime.provider}${useVector ? '-vector' : ''}`,
  }
}

const COMPAT_CSS = `
.tdt-label{background:transparent;border:0}
.tdt-label>div{white-space:nowrap}
.ts-map-pin{background:transparent;border:0}
.ts-map-type{display:flex;background:rgba(255,255,255,.92);border-radius:8px;box-shadow:0 1px 4px rgba(0,0,0,.25);overflow:hidden;margin-bottom:6px!important}
.ts-map-type button{border:0;background:transparent;padding:5px 10px;font:12px/1.2 inherit;color:#333;cursor:pointer}
.ts-map-type button.on{background:var(--theme-primary,#2563eb);color:#fff}
html.dark .ts-map-type{background:rgba(31,41,55,.92);box-shadow:0 1px 4px rgba(0,0,0,.5)}
html.dark .ts-map-type button{color:#e5e7eb}
html.dark .ts-map-type button.on{color:#fff}
.leaflet-container{font:inherit;background:#e9eef3}
.leaflet-control-attribution{font-size:9px!important;line-height:12px!important;padding:0 4px!important;background:rgba(255,255,255,.6)!important}
html.dark .leaflet-container{background:#1f2937}
html.dark .leaflet-control-attribution{background:rgba(17,24,39,.7)!important;color:#d1d5db}
html.dark .leaflet-control-attribution a{color:#93c5fd}
`

let maplibreLoading: Promise<void> | null = null

function addScript(src: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = src
    script.onload = () => resolve()
    script.onerror = () => reject(new Error(`failed to load ${src}`))
    document.head.appendChild(script)
  })
}

/** Load MapLibre GL (sets `window.maplibregl`) and then its Leaflet plugin (adds `L.maplibreGL`). */
function loadMaplibre(): Promise<void> {
  if (!maplibreLoading) {
    const link = document.createElement('link')
    link.rel = 'stylesheet'
    link.href = maplibreStyleUrl
    document.head.appendChild(link)
    maplibreLoading = addScript(maplibreScriptUrl)
      .then(() => addScript(maplibreLeafletUrl))
      .catch((error) => {
        maplibreLoading = null
        link.remove()
        throw error
      })
  }
  return maplibreLoading
}

/** Load Leaflet (and MapLibre for the vector mode) and install `window.T`. */
export async function installLeafletCompat(runtime: CompatRuntime): Promise<void> {
  const leafletModule: any = await import('leaflet')
  await import('leaflet/dist/leaflet.css')
  const L = leafletModule.default || leafletModule
  if (runtime.provider === 'maptiler' && runtime.mode === 'vector' && hasWebGL()) {
    try {
      ;(window as any).L = L
      await loadMaplibre()
    } catch (error) {
      console.warn('[map] vector map unavailable, using standard tiles', error)
    }
  }
  if (!document.getElementById('ts-map-compat-css')) {
    const style = document.createElement('style')
    style.id = 'ts-map-compat-css'
    style.textContent = COMPAT_CSS
    document.head.appendChild(style)
  }
  ;(window as any).T = createTiandituCompat(L, runtime)
}
