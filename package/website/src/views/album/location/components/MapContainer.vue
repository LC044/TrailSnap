<template>
  <div
    ref="interactionRoot"
    class="immersive-map w-full h-full relative select-none touch-none"
    @pointerdown="onStagePointerDown"
    @pointermove="onStagePointerMove"
    @pointerup="onStagePointerUp"
    @pointercancel="onStagePointerUp"
    @wheel.prevent="onStageWheel"
  >
    <!-- GPU-Composited Stage Layer: translates & scales at 120fps with 0ms Canvas redraw during active pan/zoom -->
    <div
      ref="stageTransformLayer"
      class="stage-gpu-layer w-full h-full relative origin-top-left"
    >
      <div
        ref="mapContainer"
        class="map-canvas-host w-full h-full"
        :class="{ 'pointer-events-none': isActivelyRoaming }"
      ></div>

      <!-- Real Photo Callout Pins -->
      <div
        v-if="showPhotoPins && photoPins.length > 0"
        class="map-photo-pins pointer-events-none absolute inset-0 z-[6] overflow-hidden"
        aria-label="热门足迹代表照片"
      >
        <button
          v-for="pin in photoPins"
          :key="pin.name"
          type="button"
          class="map-photo-pin pointer-events-auto group focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:outline-none"
          :class="{
            'is-selected': selectedRegion === pin.name,
            'is-hovered': hoveredRegion === pin.name,
          }"
          :style="{ transform: `translate3d(${pin.x}px, ${pin.y}px, 0) scale(var(--pin-inv-scale, 1))` }"
          :title="`${pin.name} · ${pin.count.toLocaleString()} 张照片（双击下钻）`"
          @pointerdown.stop
          @click.stop="handleRegionInteract(pin.name, pin.count)"
          @mouseenter="highlightMapRegion(pin.name, true)"
          @mouseleave="highlightMapRegion(pin.name, false)"
        >
          <div class="map-photo-pin__frame">
            <img
              :src="pin.coverUrl"
              :alt="pin.name"
              loading="lazy"
              decoding="async"
              class="map-photo-pin__img"
              @error="onPinImageError(pin.name)"
            />
            <span class="map-photo-pin__badge">{{ formatCompactCount(pin.count) }}</span>
          </div>
          <span class="map-photo-pin__caption">{{ pin.shortName }}</span>
          <span class="map-photo-pin__stem" aria-hidden="true"></span>
        </button>
      </div>
    </div>

    <!-- Right Vertical Optical Map Controls -->
    <div class="map-controls absolute bottom-5 right-5 flex flex-col gap-1.5 z-10" @pointerdown.stop>
      <button
        type="button"
        @click="handleZoom('in')"
        class="map-control focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:outline-none"
        title="放大地图"
        aria-label="放大地图"
      >
        <ZoomIn class="w-4 h-4" />
      </button>
      <button
        type="button"
        @click="handleZoom('out')"
        class="map-control focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:outline-none"
        title="缩小地图"
        aria-label="缩小地图"
      >
        <ZoomOut class="w-4 h-4" />
      </button>
      <button
        type="button"
        @click="resetMap"
        class="map-control focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:outline-none"
        title="重置视角"
        aria-label="重置视角"
      >
        <RotateCcw class="w-4 h-4" />
      </button>
      <div class="mx-1.5 my-0.5 h-px bg-gray-300/50 dark:bg-gray-600/50"></div>
      <button
        type="button"
        @click="exportMapImage"
        class="map-control focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:outline-none"
        title="保存足迹地图图片"
        aria-label="保存足迹地图图片"
      >
        <Download class="w-4 h-4" />
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { echarts } from '@/utils/echarts'
import { locationService } from '@/api/location'
import { footprintApi } from '@/api/footprint'
import type { FootprintRoute } from '@/types/footprint'
import { injectTheme } from '@/composables/useTheme'
import { formatCompactCount } from '@/utils/locationPresentation'
import { thumbnailUrl } from '@/utils/mediaUrl'
import { CHINA_NATIONAL_SHAPE, WORLD_COUNTRY_SHAPES } from '@/utils/lifeOdysseyWorldGeo'
import { resolveStopGeography } from '@/utils/lifeOdysseyEngine'
import { ZoomIn, ZoomOut, RotateCcw, Download } from 'lucide-vue-next'
import request from '@/utils/request'

const ADMIN_SUFFIX_REGEX = /(省|市|自治区|特别行政区|回族自治区|壮族自治区|维吾尔自治区|自治州|地区|盟|县|区)$/

const SPECIAL_SHORT_NAMES: Record<string, string> = {
  '新疆维吾尔自治区': '新疆',
  '西藏自治区': '西藏',
  '内蒙古自治区': '内蒙古',
  '广西壮族自治区': '广西',
  '宁夏回族自治区': '宁夏',
  '香港特别行政区': '香港',
  '澳门特别行政区': '澳门',
  '博尔塔拉蒙古自治州': '博州',
  '巴音郭楞蒙古自治州': '巴州',
  '克孜勒苏柯尔克孜自治州': '克州',
  '西双版纳傣族自治州': '西双版纳',
}

const ETHNIC_GROUPS_REGEX = /(蒙古|藏|羌|回|维吾尔|壮|苗|侗|布依|彝|白|哈尼|傣|傈僳|佤|拉祜|纳西|景颇|柯尔克孜|土家|土|撒拉|东乡|保安|裕固|哈萨克|朝鲜|黎|瑶|畲|水|仡佬|独龙|怒|普米|阿昌|德昂|基诺)族?/g

const stripAdminSuffix = (name: string) => name.replace(ADMIN_SUFFIX_REGEX, '') || name

/** Clean 2–4 char cartographic display label (e.g. 海西蒙古族藏族自治州 -> 海西州) */
const shortRegionLabel = (name: string): string => {
  if (!name) return ''
  if (SPECIAL_SHORT_NAMES[name]) return SPECIAL_SHORT_NAMES[name]
  if (name.endsWith('自治州')) {
    const stem = name.slice(0, -3).replace(ETHNIC_GROUPS_REGEX, '')
    if (stem) return stem.length <= 2 ? `${stem}州` : stem
  }
  if (name.endsWith('自治县')) {
    const stem = name.slice(0, -3).replace(ETHNIC_GROUPS_REGEX, '')
    if (stem) return stem.length <= 2 ? `${stem}县` : stem
  }
  return stripAdminSuffix(name)
}

const buildNameMap = (geoJson: any): Record<string, string> => {
  const nameMap: Record<string, string> = {}
  if (geoJson?.features) {
    geoJson.features.forEach((f: any) => {
      const fullName = f.properties?.name
      if (fullName) {
        nameMap[fullName] = fullName
        const shortName = stripAdminSuffix(fullName)
        if (shortName && shortName !== fullName) {
          nameMap[shortName] = fullName
        }
        if (f.properties?.nameEn) nameMap[f.properties.nameEn] = fullName
        if (f.properties?.code) nameMap[f.properties.code] = fullName
      }
    })
  }
  return nameMap
}

const WORLD_COUNTRY_CENTERS_OVERRIDE: Record<string, [number, number]> = {
  中国: [104.5, 35.6],
  美国: [-98.5, 39.8],
  加拿大: [-106.3, 56.1],
  俄罗斯: [95.0, 61.5],
  法国: [2.35, 46.6],
  英国: [-1.8, 52.8],
  澳大利亚: [134.5, -25.5],
  日本: [138.2, 36.5],
}

const WORLD_NAME_ALIASES: Record<string, string> = (() => {
  const m: Record<string, string> = {
    cn: '中国', chn: '中国', china: '中国', 中国: '中国', 中华人民共和国: '中国',
    hk: '中国', 'hong kong': '中国', 香港: '中国', 中国香港: '中国', 香港特別行政區: '中国', 香港特别行政区: '中国',
    mo: '中国', macau: '中国', macao: '中国', 澳门: '中国', 澳門: '中国', 中国澳门: '中国', 澳門特別行政區: '中国',
    tw: '中国', taiwan: '中国', 台湾: '中国', 臺灣: '中国', 台灣: '中国', 中国台湾: '中国', 中國臺灣: '中国',
    usa: '美国', us: '美国', 'united states': '美国', 'united states of america': '美国',
    uk: '英国', gb: '英国', gbr: '英国', 'united kingdom': '英国',
  }
  for (const c of WORLD_COUNTRY_SHAPES) {
    m[c.name.toLowerCase()] = c.name
    m[c.nameEn.toLowerCase()] = c.name
    m[c.code.toLowerCase()] = c.name
  }
  return m
})()

const normalizeWorldCountryName = (raw: string): string => {
  const key = (raw || '').trim().toLowerCase()
  return WORLD_NAME_ALIASES[key] || raw
}

const buildOfflineWorldGeoBundle = (): CachedGeoBundle => {
  const allShapes = [CHINA_NATIONAL_SHAPE, ...WORLD_COUNTRY_SHAPES]
  const features = allShapes.map(c => ({
    type: 'Feature',
    properties: {
      name: c.name,
      nameEn: c.nameEn,
      code: c.code,
      ...(WORLD_COUNTRY_CENTERS_OVERRIDE[c.name] ? { cp: WORLD_COUNTRY_CENTERS_OVERRIDE[c.name] } : {}),
    },
    geometry: {
      type: 'MultiPolygon',
      coordinates: c.rings.map(r => [r]),
    },
  }))
  const geoJson = { type: 'FeatureCollection', features }
  const spatialIndex = buildGeoSpatialIndex(geoJson)
  const centers = buildFeatureCenters(geoJson)
  return { geoJson, spatialIndex, centers }
}

const fetchWorldDistributionAndCovers = async (
  startDate?: string,
  endDate?: string,
): Promise<{ items: { name: string; count: number }[]; covers: Record<string, string> }> => {
  const totals = new Map<string, number>()
  const covers: Record<string, string> = {}
  const coverScores = new Map<string, number>()

  // Parse single-year filter if applicable
  let singleYear: number | null = null
  if (startDate && endDate && startDate.slice(0, 4) === endDate.slice(0, 4) && startDate.endsWith('-01-01') && endDate.endsWith('-12-31')) {
    singleYear = Number(startDate.slice(0, 4)) || null
  }

  const [backendDist, fp] = await Promise.all([
    locationService.getDistribution('country', startDate, endDate).catch(() => null),
    footprintApi.overview(singleYear).catch(() => null),
  ])

  if (fp?.cities?.length) {
    for (const city of fp.cities) {
      // If custom non-full-year date range is active and backendDist succeeded, use fp only for covers & ungeocoded fallback
      const geo = resolveStopGeography(city.lat, city.lng, city.province || '', city.country || '')
      const countryName = geo.isDomestic ? '中国' : normalizeWorldCountryName(geo.country)
      if (!backendDist || singleYear !== null || (!startDate && !endDate)) {
        totals.set(countryName, (totals.get(countryName) || 0) + (city.photo_count || 0))
      }
      if (city.cover_id && (city.photo_count || 0) > (coverScores.get(countryName) || 0)) {
        coverScores.set(countryName, city.photo_count || 0)
        covers[countryName] = thumbnailUrl(city.cover_id)
      }
    }
  }

  if (backendDist?.length && totals.size === 0) {
    for (const row of backendDist) {
      const cname = normalizeWorldCountryName(row.name)
      totals.set(cname, (totals.get(cname) || 0) + (row.count || 0))
    }
  }

  return {
    items: [...totals.entries()].map(([name, count]) => ({ name, count })),
    covers,
  }
}

/* ----------------------- High-Speed Topological Arc Simplifier & Geo Cache ----------------------- */
interface CachedGeoBundle {
  geoJson: any
  spatialIndex: GeoSpatialIndex
  centers: Map<string, [number, number]>
}

const geoBundleCache = new Map<string, CachedGeoBundle>()

const douglasPeucker = (pts: [number, number][], sqTol: number): [number, number][] => {
  const len = pts.length
  if (len <= 2) return pts
  const keep = new Uint8Array(len)
  keep[0] = 1
  keep[len - 1] = 1
  const stack: number[] = [0, len - 1]

  while (stack.length > 0) {
    const last = stack.pop()!
    const first = stack.pop()!
    let maxSq = 0
    let index = -1
    const x1 = pts[first][0]
    const y1 = pts[first][1]
    const dx = pts[last][0] - x1
    const dy = pts[last][1] - y1
    const lenSq = dx * dx + dy * dy

    for (let i = first + 1; i < last; i++) {
      let px = pts[i][0] - x1
      let py = pts[i][1] - y1
      if (lenSq > 0) {
        const t = Math.max(0, Math.min(1, (px * dx + py * dy) / lenSq))
        px -= t * dx
        py -= t * dy
      }
      const dSq = px * px + py * py
      if (dSq > maxSq) {
        maxSq = dSq
        index = i
      }
    }

    if (maxSq > sqTol && index !== -1) {
      keep[index] = 1
      stack.push(first, index, index, last)
    }
  }

  const out: [number, number][] = []
  for (let i = 0; i < len; i++) {
    if (keep[i]) out.push(pts[i])
  }
  return out
}

/**
 * Topology-preserving Douglas-Peucker simplification:
 * Detects shared junction nodes across adjacent polygons and simplifies every shared border arc
 * canonically so adjacent provinces/cities/counties never crack or stair-step, while cutting
 * 74k–424k raw survey vertices by ~87% for locked 60fps Canvas panning and zooming!
 */
const simplifyGeoJsonForCanvas = (rawGeoJson: any, isDrilledDown: boolean, level: string): any => {
  if (!rawGeoJson?.features || !Array.isArray(rawGeoJson.features)) return rawGeoJson

  const tol = isDrilledDown ? 0.004 : level === 'district' ? 0.025 : 0.03
  const sqTol = tol * tol
  const minSubPolySpan = isDrilledDown ? 0.002 : level === 'district' ? 0.024 : 0.036

  // Integer hash key for 0.0001° (~10m) vertex identity
  const vKey = (p: number[]) => Math.round((p[0] + 180) * 10000) * 2000000 + Math.round((p[1] + 90) * 10000)

  // Pass 1: Build planar vertex degree table (any vertex with degree !== 2 is a topological junction!)
  const neighbor1 = new Map<number, number>()
  const neighbor2 = new Map<number, number>()
  const isJunction = new Set<number>()

  const recordEdge = (a: number, b: number) => {
    if (a === b || isJunction.has(a)) return
    const n1 = neighbor1.get(a)
    if (n1 === undefined) {
      neighbor1.set(a, b)
      return
    }
    if (n1 === b) return
    const n2 = neighbor2.get(a)
    if (n2 === undefined) {
      neighbor2.set(a, b)
      return
    }
    if (n2 !== b) {
      isJunction.add(a)
    }
  }

  for (const feat of rawGeoJson.features) {
    const geom = feat?.geometry
    if (!geom || !Array.isArray(geom.coordinates)) continue
    const polys = geom.type === 'Polygon' ? [geom.coordinates] : geom.type === 'MultiPolygon' ? geom.coordinates : []
    for (const poly of polys) {
      const r = poly?.[0]
      if (!Array.isArray(r) || r.length < 4 || typeof r[0]?.[0] !== 'number') continue
      for (let i = 0; i < r.length - 1; i++) {
        if (!Array.isArray(r[i]) || !Array.isArray(r[i + 1])) continue
        const ka = vKey(r[i])
        const kb = vKey(r[i + 1])
        recordEdge(ka, kb)
        recordEdge(kb, ka)
      }
    }
  }

  // Degree-1 endpoints are also junctions
  for (const [k] of neighbor1) {
    if (!neighbor2.has(k)) isJunction.add(k)
  }

  const arcCache = new Map<string, [number, number][]>()
  const simplifyCanonicalArc = (pts: [number, number][]): [number, number][] => {
    if (pts.length <= 2) return pts
    const k1 = vKey(pts[0])
    const k2 = vKey(pts[pts.length - 1])
    if (k1 === k2) {
      // Closed isolated island ring without junctions
      const mid = Math.floor(pts.length / 2)
      const firstHalf = douglasPeucker(pts.slice(0, mid + 1), sqTol)
      const secondHalf = douglasPeucker(pts.slice(mid), sqTol)
      const merged = [...firstHalf.slice(0, -1), ...secondHalf]
      return merged.length >= 4 ? merged : pts
    }
    const forward = k1 < k2
    const cacheKey = `${forward ? k1 : k2}_${forward ? k2 : k1}_${pts.length}`
    let cached = arcCache.get(cacheKey)
    if (!cached) {
      cached = douglasPeucker(forward ? pts : [...pts].reverse(), sqTol)
      arcCache.set(cacheKey, cached)
    }
    return forward ? cached : [...cached].reverse()
  }

  const simplifyRing = (rawRing: any[]): { pts: [number, number][]; span: number } | null => {
    if (!Array.isArray(rawRing) || rawRing.length < 4) return null
    const clean: [number, number][] = []
    let minX = Infinity
    let maxX = -Infinity
    let minY = Infinity
    let maxY = -Infinity
    let prevK = -1

    for (let i = 0; i < rawRing.length; i++) {
      const p = rawRing[i]
      if (!Array.isArray(p) || typeof p[0] !== 'number' || typeof p[1] !== 'number') continue
      const k = vKey(p)
      if (k === prevK) continue
      prevK = k
      clean.push([p[0], p[1]])
      if (p[0] < minX) minX = p[0]
      if (p[0] > maxX) maxX = p[0]
      if (p[1] < minY) minY = p[1]
      if (p[1] > maxY) maxY = p[1]
    }

    const span = Math.max(maxX - minX, maxY - minY)
    if (clean.length < 4) return null
    if (vKey(clean[0]) !== vKey(clean[clean.length - 1])) {
      clean.push([clean[0][0], clean[0][1]])
    }

    const open = clean.slice(0, -1)
    let startIdx = -1
    for (let i = 0; i < open.length; i++) {
      if (isJunction.has(vKey(open[i]))) {
        startIdx = i
        break
      }
    }

    if (startIdx === -1) {
      const closedIsland = simplifyCanonicalArc(clean)
      return { pts: closedIsland, span }
    }

    const rotated = startIdx === 0 ? open : [...open.slice(startIdx), ...open.slice(0, startIdx)]
    rotated.push(rotated[0])

    const out: [number, number][] = []
    let segStart = 0
    for (let i = 1; i < rotated.length - 1; i++) {
      if (isJunction.has(vKey(rotated[i]))) {
        const simp = simplifyCanonicalArc(rotated.slice(segStart, i + 1))
        for (let m = 0; m < simp.length - 1; m++) out.push(simp[m])
        segStart = i
      }
    }
    const tailSimp = simplifyCanonicalArc(rotated.slice(segStart))
    for (let m = 0; m < tailSimp.length; m++) out.push(tailSimp[m])

    return { pts: out.length >= 4 ? out : clean, span }
  }

  const features = rawGeoJson.features.map((feature: any) => {
    const geom = feature?.geometry
    if (!geom || !Array.isArray(geom.coordinates)) return feature

    if (geom.type === 'Polygon') {
      const outer = simplifyRing(geom.coordinates[0])
      if (!outer) return feature
      const holes: [number, number][][] = []
      for (let i = 1; i < geom.coordinates.length; i++) {
        const h = simplifyRing(geom.coordinates[i])
        if (h && h.span >= minSubPolySpan) holes.push(h.pts)
      }
      return {
        ...feature,
        geometry: { type: 'Polygon', coordinates: [outer.pts, ...holes] },
      }
    }

    if (geom.type === 'MultiPolygon') {
      const candidates: { coords: [number, number][][]; span: number }[] = []
      let largestIdx = 0
      let largestSpan = -1

      for (let i = 0; i < geom.coordinates.length; i++) {
        const poly = geom.coordinates[i]
        if (!Array.isArray(poly) || !poly[0]) continue
        const outer = simplifyRing(poly[0])
        if (!outer) continue
        const holes: [number, number][][] = []
        for (let k = 1; k < poly.length; k++) {
          const h = simplifyRing(poly[k])
          if (h && h.span >= minSubPolySpan) holes.push(h.pts)
        }
        const idx = candidates.push({ coords: [outer.pts, ...holes], span: outer.span }) - 1
        if (outer.span > largestSpan) {
          largestSpan = outer.span
          largestIdx = idx
        }
      }

      if (!candidates.length) return feature
      const kept = candidates.filter((c, idx) => idx === largestIdx || c.span >= minSubPolySpan).map(c => c.coords)
      return {
        ...feature,
        geometry: { type: 'MultiPolygon', coordinates: kept },
      }
    }

    return feature
  })

  return { ...rawGeoJson, features }
}

/* ----------------------- Fast GeoJSON Spatial Boundary Index ----------------------- */
interface GeoRingEntry {
  minLng: number
  maxLng: number
  minLat: number
  maxLat: number
  ring: [number, number][]
}

interface GeoSpatialIndex {
  minLng: number
  maxLng: number
  minLat: number
  maxLat: number
  rings: GeoRingEntry[]
}

const buildGeoSpatialIndex = (geoJson: any): GeoSpatialIndex => {
  const rings: GeoRingEntry[] = []
  let gMinLng = Infinity
  let gMaxLng = -Infinity
  let gMinLat = Infinity
  let gMaxLat = -Infinity

  const addRing = (rawRing: any[]) => {
    if (!Array.isArray(rawRing) || rawRing.length < 3) return
    let minLng = Infinity
    let maxLng = -Infinity
    let minLat = Infinity
    let maxLat = -Infinity
    // Downsample very dense rings (> 240 vertices) slightly for sub-millisecond ray-casting
    const step = rawRing.length > 240 ? Math.ceil(rawRing.length / 240) : 1
    const ring: [number, number][] = []
    for (let i = 0; i < rawRing.length; i += step) {
      const pt = rawRing[i]
      if (!Array.isArray(pt) || typeof pt[0] !== 'number' || typeof pt[1] !== 'number') continue
      const lng = pt[0]
      const lat = pt[1]
      ring.push([lng, lat])
      if (lng < minLng) minLng = lng
      if (lng > maxLng) maxLng = lng
      if (lat < minLat) minLat = lat
      if (lat > maxLat) maxLat = lat
    }
    if (ring.length < 3 || !Number.isFinite(minLng)) return
    if (minLng < gMinLng) gMinLng = minLng
    if (maxLng > gMaxLng) gMaxLng = maxLng
    if (minLat < gMinLat) gMinLat = minLat
    if (maxLat > gMaxLat) gMaxLat = maxLat
    rings.push({ minLng, maxLng, minLat, maxLat, ring })
  }

  geoJson?.features?.forEach((feature: any) => {
    const geom = feature?.geometry
    if (!geom || !Array.isArray(geom.coordinates)) return
    if (geom.type === 'Polygon') {
      addRing(geom.coordinates[0])
    } else if (geom.type === 'MultiPolygon') {
      for (const poly of geom.coordinates) {
        if (Array.isArray(poly) && poly[0]) addRing(poly[0])
      }
    }
  })

  return {
    minLng: gMinLng,
    maxLng: gMaxLng,
    minLat: gMinLat,
    maxLat: gMaxLat,
    rings,
  }
}

const pointInRing = (lng: number, lat: number, ring: [number, number][]): boolean => {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i][0]
    const yi = ring[i][1]
    const xj = ring[j][0]
    const yj = ring[j][1]
    const intersect = ((yi > lat) !== (yj > lat)) && (lng < ((xj - xi) * (lat - yi)) / (yj - yi + 1e-12) + xi)
    if (intersect) inside = !inside
  }
  return inside
}

/**
 * Verify that a GPS coordinate lies inside the currently displayed GeoJSON map
 * (with a 0.14° ~15km coastal harbor tolerance so Hong Kong / Sanya / Xiamen ferries stay valid,
 * while overseas points in Europe, SE Asia, Japan, Korea, etc. are 100% excluded).
 */
const isCoordInsideGeoIndex = (coord: [number, number], index: GeoSpatialIndex): boolean => {
  const [lng, lat] = coord
  if (!Number.isFinite(lng) || !Number.isFinite(lat)) return false
  const pad = 0.14
  if (
    lng < index.minLng - pad
    || lng > index.maxLng + pad
    || lat < index.minLat - pad
    || lat > index.maxLat + pad
  ) {
    return false
  }

  // Pass 1: exact polygon containment
  for (let i = 0; i < index.rings.length; i++) {
    const r = index.rings[i]
    if (lng < r.minLng || lng > r.maxLng || lat < r.minLat || lat > r.maxLat) continue
    if (pointInRing(lng, lat, r.ring)) return true
  }

  // Pass 2: coastal tolerance (~15km) for offshore piers/islands
  const maxDistSq = pad * pad
  for (let i = 0; i < index.rings.length; i++) {
    const r = index.rings[i]
    if (lng < r.minLng - pad || lng > r.maxLng + pad || lat < r.minLat - pad || lat > r.maxLat + pad) continue
    for (let k = 0; k < r.ring.length; k++) {
      const dx = lng - r.ring[k][0]
      const dy = lat - r.ring[k][1]
      if (dx * dx + dy * dy <= maxDistSq) return true
    }
  }

  return false
}

const extractFeatureCenter = (feature: any): [number, number] | null => {
  const propCenter = feature?.properties?.centroid || feature?.properties?.center || feature?.properties?.cp
  if (Array.isArray(propCenter) && propCenter.length >= 2 && Number.isFinite(Number(propCenter[0]))) {
    return [Number(propCenter[0]), Number(propCenter[1])]
  }
  const coords = feature?.geometry?.coordinates
  if (!Array.isArray(coords) || !coords.length) return null
  let minLng = Infinity
  let maxLng = -Infinity
  let minLat = Infinity
  let maxLat = -Infinity
  const walk = (node: any) => {
    if (!Array.isArray(node)) return
    if (typeof node[0] === 'number' && typeof node[1] === 'number') {
      if (node[0] < minLng) minLng = node[0]
      if (node[0] > maxLng) maxLng = node[0]
      if (node[1] < minLat) minLat = node[1]
      if (node[1] > maxLat) maxLat = node[1]
      return
    }
    for (let i = 0; i < node.length; i++) walk(node[i])
  }
  walk(coords)
  if (!Number.isFinite(minLng) || !Number.isFinite(minLat)) return null
  return [(minLng + maxLng) / 2, (minLat + maxLat) / 2]
}

interface PhotoPinItem {
  name: string
  shortName: string
  count: number
  coverUrl: string
  coord: [number, number]
  x: number
  y: number
}

const props = withDefaults(defineProps<{
  level: string
  viewMode: string
  startDate?: string
  endDate?: string
  parentRegion?: string
  selectedRegion: string | null
  hoveredRegion?: string | null
  showRoutePoints: boolean
  showPhotoPins?: boolean
  regionCovers?: Record<string, string>
}>(), {
  hoveredRegion: null,
  showPhotoPins: true,
  regionCovers: () => ({}),
})

const emit = defineEmits<{
  (e: 'change-level', level: string, viewState: { zoom: number; center: number[]; parentRegion?: string }): void
  (e: 'select-region', name: string, count: number): void
  (e: 'update-top-regions', regions: { name: string; count: number }[]): void
  (e: 'update-world-covers', covers: Record<string, string>): void
}>()

const worldCoversLocal = ref<Record<string, string>>({})

const interactionRoot = ref<HTMLElement | null>(null)
const stageTransformLayer = ref<HTMLElement | null>(null)
const mapContainer = ref<HTMLElement | null>(null)
let myMap: echarts.ECharts | null = null
const photoPins = ref<PhotoPinItem[]>([])
const failedPinNames = reactive(new Set<string>())
const regionValueMap = new Map<string, number>()
const isActivelyRoaming = ref(false)

let wheelSettleTimer: ReturnType<typeof setTimeout> | null = null
let resizeTimer: ReturnType<typeof setTimeout> | null = null
let distributionRequestId = 0
let justDraggedUntil = 0

/* ----------------------- GPU Compositor Gesture State (0ms Canvas Redraw During Pan/Zoom) ----------------------- */
let gTx = 0
let gTy = 0
let gScale = 1
const activePointers = new Map<number, { x: number; y: number }>()
let dragLastX = 0
let dragLastY = 0
let dragStartDist = 0
let pinchLastDist = 0
let pinchLastMidX = 0
let pinchLastMidY = 0

const applyGpuStageTransform = () => {
  const el = stageTransformLayer.value
  if (!el) return
  if (gTx === 0 && gTy === 0 && gScale === 1) {
    el.style.transform = ''
    el.style.setProperty('--pin-inv-scale', '1')
  } else {
    el.style.transform = `translate3d(${gTx.toFixed(2)}px, ${gTy.toFixed(2)}px, 0) scale(${gScale.toFixed(4)})`
    el.style.setProperty('--pin-inv-scale', (1 / gScale).toFixed(4))
  }
}

const commitGpuTransformToMap = () => {
  if (!myMap || !mapContainer.value) {
    gTx = 0
    gTy = 0
    gScale = 1
    applyGpuStageTransform()
    isActivelyRoaming.value = false
    return
  }

  if (Math.abs(gTx) < 0.5 && Math.abs(gTy) < 0.5 && Math.abs(gScale - 1) < 0.002) {
    gTx = 0
    gTy = 0
    gScale = 1
    applyGpuStageTransform()
    isActivelyRoaming.value = false
    return
  }

  const w = mapContainer.value.clientWidth
  const h = mapContainer.value.clientHeight
  const geo = getGeoOption()
  const baseZoom = Number(geo?.zoom) || (props.parentRegion ? 0.92 : 1.28)
  const newZoom = Math.max(MAP_SCALE_LIMIT.min, Math.min(MAP_SCALE_LIMIT.max, baseZoom * gScale))

  // Inverse screen-center projection: exact 0.0px handoff to ECharts vector coordinates!
  const targetCanvasX = (w * 0.5 - gTx) / gScale
  const targetCanvasY = (h * 0.5 - gTy) / gScale
  let newCenter: number[] | null = null
  try {
    const coord = myMap.convertFromPixel({ geoIndex: 0 }, [targetCanvasX, targetCanvasY]) as number[]
    if (Array.isArray(coord) && Number.isFinite(coord[0]) && Number.isFinite(coord[1])) {
      newCenter = [coord[0], coord[1]]
    }
  } catch {
    newCenter = null
  }

  gTx = 0
  gTy = 0
  gScale = 1
  applyGpuStageTransform()
  isActivelyRoaming.value = false

  myMap.setOption({
    geo: {
      id: ROUTE_GEO_ID,
      zoom: newZoom,
      ...(newCenter ? { center: newCenter } : {}),
    },
  })
  syncRouteBand(newZoom)
  computePhotoPins()
}

const onStagePointerDown = (e: PointerEvent) => {
  if (e.button !== 0 && e.pointerType === 'mouse') return
  if (!interactionRoot.value) return
  const rect = interactionRoot.value.getBoundingClientRect()
  const x = e.clientX - rect.left
  const y = e.clientY - rect.top
  activePointers.set(e.pointerId, { x, y })
  try {
    interactionRoot.value.setPointerCapture(e.pointerId)
  } catch { /* synthetic events may not have active pointerId */ }

  if (activePointers.size === 1) {
    dragLastX = x
    dragLastY = y
    dragStartDist = 0
  } else if (activePointers.size === 2) {
    const pts = [...activePointers.values()]
    pinchLastDist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y) || 1
    pinchLastMidX = (pts[0].x + pts[1].x) * 0.5
    pinchLastMidY = (pts[0].y + pts[1].y) * 0.5
    isActivelyRoaming.value = true
  }
}

const onStagePointerMove = (e: PointerEvent) => {
  if (!activePointers.has(e.pointerId) || !interactionRoot.value) return
  const rect = interactionRoot.value.getBoundingClientRect()
  const x = e.clientX - rect.left
  const y = e.clientY - rect.top
  activePointers.set(e.pointerId, { x, y })

  if (activePointers.size === 1) {
    const dx = x - dragLastX
    const dy = y - dragLastY
    dragLastX = x
    dragLastY = y
    dragStartDist += Math.hypot(dx, dy)

    if (dragStartDist >= 4) {
      if (!isActivelyRoaming.value) {
        isActivelyRoaming.value = true
        myMap?.dispatchAction({ type: 'hideTip' })
      }
      gTx += dx
      gTy += dy
      applyGpuStageTransform()
    }
  } else if (activePointers.size >= 2) {
    const pts = [...activePointers.values()]
    const dist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y) || 1
    const midX = (pts[0].x + pts[1].x) * 0.5
    const midY = (pts[0].y + pts[1].y) * 0.5

    const baseZoom = Number(getGeoOption()?.zoom) || 1.28
    const rawFactor = 1 + (dist / pinchLastDist - 1) * 0.85
    const nextZoom = Math.max(MAP_SCALE_LIMIT.min, Math.min(MAP_SCALE_LIMIT.max, baseZoom * gScale * rawFactor))
    const factor = nextZoom / (baseZoom * gScale)

    gTx = midX - (pinchLastMidX - gTx) * factor
    gTy = midY - (pinchLastMidY - gTy) * factor
    gScale *= factor

    pinchLastDist = dist
    pinchLastMidX = midX
    pinchLastMidY = midY
    dragStartDist = 999
    applyGpuStageTransform()
  }
}

const onStagePointerUp = (e: PointerEvent) => {
  if (!activePointers.has(e.pointerId)) return
  activePointers.delete(e.pointerId)
  try {
    interactionRoot.value?.releasePointerCapture(e.pointerId)
  } catch { /* ignore */ }

  if (activePointers.size === 1) {
    const remaining = [...activePointers.values()][0]
    dragLastX = remaining.x
    dragLastY = remaining.y
    return
  }

  if (activePointers.size === 0 && isActivelyRoaming.value) {
    if (dragStartDist >= 4) {
      justDraggedUntil = performance.now() + 90
    }
    if (wheelSettleTimer) {
      clearTimeout(wheelSettleTimer)
      wheelSettleTimer = null
    }
    commitGpuTransformToMap()
  }
}

const onStageWheel = (e: WheelEvent) => {
  if (!myMap || !interactionRoot.value) return
  const rect = interactionRoot.value.getBoundingClientRect()
  const mx = e.clientX - rect.left
  const my = e.clientY - rect.top

  const delta = e.deltaMode === 1 ? e.deltaY * 24 : e.deltaY
  const rawFactor = Math.exp(-delta * 0.0016)
  const baseZoom = Number(getGeoOption()?.zoom) || 1.28
  const nextZoom = Math.max(MAP_SCALE_LIMIT.min, Math.min(MAP_SCALE_LIMIT.max, baseZoom * gScale * rawFactor))
  const factor = nextZoom / (baseZoom * gScale)
  if (Math.abs(factor - 1) < 0.0005) return

  if (!isActivelyRoaming.value) {
    isActivelyRoaming.value = true
    myMap.dispatchAction({ type: 'hideTip' })
  }

  gTx = mx - (mx - gTx) * factor
  gTy = my - (my - gTy) * factor
  gScale *= factor
  applyGpuStageTransform()

  if (wheelSettleTimer) clearTimeout(wheelSettleTimer)
  wheelSettleTimer = setTimeout(() => {
    wheelSettleTimer = null
    if (activePointers.size === 0) {
      commitGpuTransformToMap()
    }
  }, 140)
}

const { isDarkMode, currentSkin, currentTheme } = injectTheme()
const isDark = isDarkMode

type MapRouteLine = { coords: [[number, number], [number, number]]; fromName: string; toName: string }

let cachedMapData: {
  data: { name: string; value: number }[]
  max: number
  geoJson: any
  mapName: string
  routeData: MapRouteLine[]
  centers: Map<string, [number, number]>
  spatialIndex: GeoSpatialIndex
  viewState?: { zoom: number; center: number[] }
} | null = null

const MAP_SERIES_ID = 'location-regions'
const ROUTE_SERIES_ID = 'location-route-points'
const ROUTE_GEO_ID = 'location-route-geo'
const MAP_SCALE_LIMIT = { min: 0.72, max: 9 }

/**
 * Build domestic/in-bounds route arcs ONLY when both endpoints lie inside the active GeoJSON.
 * Eliminates cross-continent rays shooting outside China or outside a drilled-down province!
 */
const buildInBoundsRoutes = (routes: FootprintRoute[] | unknown, spatialIndex: GeoSpatialIndex): MapRouteLine[] => {
  if (!Array.isArray(routes)) return []
  const result: MapRouteLine[] = []
  for (const route of routes) {
    if (!Array.isArray(route?.from) || route.from.length < 2 || !Array.isArray(route?.to) || route.to.length < 2) {
      continue
    }
    const fromPt: [number, number] = [Number(route.from[0]), Number(route.from[1])]
    const toPt: [number, number] = [Number(route.to[0]), Number(route.to[1])]
    if (!isCoordInsideGeoIndex(fromPt, spatialIndex) || !isCoordInsideGeoIndex(toPt, spatialIndex)) {
      continue
    }
    result.push({
      coords: [fromPt, toPt],
      fromName: route.from_name || '',
      toName: route.to_name || '',
    })
  }
  return result
}

const routeBand = (zoom: number) => (zoom < 1.7 ? 0 : zoom < 3 ? 1 : 2)
let lastRouteBand = -1

const routeDistanceKm = ({ coords: [[lng1, lat1], [lng2, lat2]] }: MapRouteLine) => {
  const rad = Math.PI / 180
  const a = Math.sin((lat2 - lat1) * rad / 2) ** 2
    + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin((lng2 - lng1) * rad / 2) ** 2
  return 6371 * 2 * Math.asin(Math.min(1, Math.sqrt(a)))
}

const sampleLines = (lines: MapRouteLine[], limit: number) => {
  if (lines.length <= limit) return lines
  return Array.from({ length: limit }, (_, i) => lines[Math.round((i * (lines.length - 1)) / (limit - 1))])
}

const visibleRoutes = (lines: MapRouteLine[], zoom: number) => {
  if (!props.showRoutePoints) return []
  const minimumKm = [35, 8, 1][routeBand(zoom)]
  const filtered = lines.filter(line => routeDistanceKm(line) >= minimumKm)
  return sampleLines(filtered, window.innerWidth < 768 ? 18 : 36)
}

const buildFeatureCenters = (geoJson: any) => {
  const centers = new Map<string, [number, number]>()
  geoJson?.features?.forEach((feature: any) => {
    const name = feature?.properties?.name
    if (!name) return
    const center = extractFeatureCenter(feature)
    if (center) centers.set(name, center)
  })
  return centers
}

const resolveCoverUrl = (regionName: string): string => {
  if (props.level === 'country' && worldCoversLocal.value[regionName]) {
    return worldCoversLocal.value[regionName]
  }
  const covers = props.regionCovers || {}
  if (covers[regionName]) return covers[regionName]
  const short = stripAdminSuffix(regionName)
  if (covers[short]) return covers[short]
  for (const [key, url] of Object.entries(covers)) {
    if (key === regionName || stripAdminSuffix(key) === short) {
      return url
    }
  }
  return ''
}

const computePhotoPins = () => {
  if (!myMap || !mapContainer.value || !cachedMapData || !props.showPhotoPins) {
    photoPins.value = []
    return
  }

  const width = mapContainer.value.clientWidth
  const height = mapContainer.value.clientHeight
  if (width <= 0 || height <= 0) return

  const mobile = window.innerWidth < 768
  const maxPins = mobile ? 3 : 5
  const minDistance = mobile ? 66 : 78
  const marginX = mobile ? 34 : 50
  const marginTop = mobile ? 84 : 72
  const marginBottom = mobile ? 94 : 88

  const candidates = [...cachedMapData.data]
    .filter(item => Number(item.value) > 0 && !failedPinNames.has(item.name) && cachedMapData?.centers.has(item.name))
    .sort((a, b) => Number(b.value) - Number(a.value))

  const nextPins: PhotoPinItem[] = []
  for (const item of candidates) {
    if (nextPins.length >= maxPins) break
    const coverUrl = resolveCoverUrl(item.name)
    if (!coverUrl) continue
    const coord = cachedMapData.centers.get(item.name)
    if (!coord) continue

    let px: number[] | null = null
    try {
      px = myMap.convertToPixel({ geoIndex: 0 }, coord) as number[]
    } catch {
      px = null
    }
    if (!Array.isArray(px) || !Number.isFinite(px[0]) || !Number.isFinite(px[1])) continue

    const [x, y] = px
    if (x < marginX || x > width - marginX || y < marginTop || y > height - marginBottom) continue

    const overlaps = nextPins.some(placed => Math.hypot(x - placed.x, y - placed.y) < minDistance)
    if (overlaps) continue

    nextPins.push({
      name: item.name,
      shortName: shortRegionLabel(item.name),
      count: Number(item.value),
      coverUrl,
      coord,
      x: Math.round(x),
      y: Math.round(y),
    })
  }

  photoPins.value = nextPins
}

const onPinImageError = (name: string) => {
  failedPinNames.add(name)
  computePhotoPins()
}

const highlightMapRegion = (name: string | null, active: boolean) => {
  if (!myMap || !name) return
  myMap.dispatchAction({
    type: active ? 'highlight' : 'downplay',
    geoIndex: 0,
    name,
  })
}

/** Build selective geo.regions array (<= 24 items) so ECharts doesn't allocate 2,850 ZRText objects! */
const buildLabeledGeoRegions = (rawItems: { name: string; value: number }[], isDarkMode: boolean, isMobile: boolean) => {
  regionValueMap.clear()
  rawItems.forEach(item => regionValueMap.set(item.name, item.value))

  const maxLabeled = props.level === 'province' ? 34 : props.level === 'city' ? 24 : 16
  const sorted = [...rawItems]
    .filter(d => d.value > 0)
    .sort((a, b) => b.value - a.value)

  const pinnedSkip = new Set<string>()
  if (props.showPhotoPins) {
    for (const item of sorted) {
      if (pinnedSkip.size >= (isMobile ? 3 : 5)) break
      if (resolveCoverUrl(item.name) && !failedPinNames.has(item.name)) {
        pinnedSkip.add(item.name)
      }
    }
  }

  const regions: any[] = []
  for (const item of sorted) {
    if (regions.length >= maxLabeled) break
    if (pinnedSkip.has(item.name)) continue
    regions.push({
      name: item.name,
      label: {
        show: true,
        formatter: () => shortRegionLabel(item.name),
        color: isDarkMode ? '#f8fafc' : '#1e293b',
        fontSize: props.level === 'province' ? (isMobile ? 10 : 11) : (isMobile ? 9 : 10),
        fontWeight: 600,
      },
    })
  }
  return regions
}

const getGeoOption = () => (myMap?.getOption() as any)?.geo?.[0]

const applyGeoView = (zoom: number, center: number[] | null) => {
  if (!myMap) return
  myMap.setOption({
    geo: { id: ROUTE_GEO_ID, zoom, center },
  })
  syncRouteBand(zoom)
  requestAnimationFrame(() => computePhotoPins())
}

const syncRouteBand = (zoom: number) => {
  if (!myMap || !cachedMapData) return
  const band = routeBand(zoom)
  if (band === lastRouteBand) return
  lastRouteBand = band
  const points = visibleRoutes(cachedMapData.routeData, zoom)
  myMap.setOption({
    series: [{ id: ROUTE_SERIES_ID, data: points }],
  })
}

let lastClickName = ''
let lastClickTime = 0
const DBL_CLICK_THRESHOLD = 360

const handleRegionInteract = (name: string, value: number) => {
  if (!name) return
  const now = Date.now()
  const nextLevel =
    props.level === 'country' && name === '中国'
      ? 'province'
      : props.level === 'province'
        ? 'city'
        : props.level === 'city'
          ? 'district'
          : null

  if (nextLevel && lastClickName === name && now - lastClickTime < DBL_CLICK_THRESHOLD) {
    lastClickName = ''
    lastClickTime = 0
    if (props.level === 'country') {
      emit('change-level', 'province', { zoom: 1.28, center: [104.5, 35.6] })
      return
    }
    if (props.selectedRegion !== name) {
      emit('select-region', name, value)
    }
    emit('change-level', nextLevel, { zoom: 0.92, center: [], parentRegion: name })
    return
  }

  lastClickName = name
  lastClickTime = now
  if (props.selectedRegion === name) {
    clearSelection()
    emit('select-region', '', 0)
  } else {
    myMap?.dispatchAction({ type: 'select', geoIndex: 0, name })
    emit('select-region', name, value)
  }
}

const handleZoom = (type: 'in' | 'out') => {
  if (!myMap) return
  const geo = getGeoOption()
  const currentZoom = Number(geo?.zoom) || 1.25
  const newZoom = Math.max(
    MAP_SCALE_LIMIT.min,
    Math.min(MAP_SCALE_LIMIT.max, type === 'in' ? currentZoom * 1.25 : currentZoom / 1.25),
  )
  applyGeoView(newZoom, geo?.center || null)
}

const resetMap = () => {
  if (!myMap) return
  const viewState = cachedMapData?.viewState
  const isWorld = props.level === 'country'
  const defaultCenter = isWorld ? [18, 22] : props.parentRegion ? null : [104.5, 35.6]
  const defaultZoom = isWorld ? 1.15 : props.parentRegion ? 0.92 : 1.28
  applyGeoView(viewState?.zoom || defaultZoom, viewState?.center?.length ? viewState.center : defaultCenter)
}

const exportMapImage = () => {
  if (!myMap) return
  const url = myMap.getDataURL({
    type: 'png',
    pixelRatio: 3,
    backgroundColor: isDark.value ? '#090c12' : currentSkin.value === 'warm' ? '#f1eee8' : '#f5f6f8',
  })
  const link = document.createElement('a')
  link.href = url
  link.download = `行影集-足迹地图-${props.parentRegion || '全国'}.png`
  link.click()
}

const clearSelection = () => {
  if (myMap && props.selectedRegion) {
    myMap.dispatchAction({ type: 'downplay', geoIndex: 0, name: props.selectedRegion })
    myMap.dispatchAction({ type: 'unselect', geoIndex: 0, name: props.selectedRegion })
  }
}

const resizeMap = () => {
  myMap?.resize()
  computePhotoPins()
}

defineExpose({ clearSelection, resizeMap, exportMapImage })

const initMap = async (viewState?: { zoom: number; center: number[] }) => {
  if (!mapContainer.value) return
  if (myMap) {
    myMap.dispose()
  }

  lastClickName = ''
  lastClickTime = 0
  photoPins.value = []

  myMap = echarts.init(mapContainer.value, undefined, {
    renderer: 'canvas',
    devicePixelRatio: Math.min(window.devicePixelRatio || 1, 2),
  })
  myMap.showLoading({
    text: '',
    color: currentTheme.value.primary,
    maskColor: isDark.value ? 'rgba(9, 12, 18, 0.72)' : 'rgba(241, 238, 232, 0.72)',
    spinnerRadius: 14,
    lineWidth: 2.5,
  })

  try {
    if (props.level === 'photo-map') {
      myMap.hideLoading()
      return
    }

    const isWorld = props.level === 'country'
    const mapName = isWorld ? 'world_trailsnap' : props.parentRegion ? `map_${props.parentRegion}` : 'china'
    const cacheKey = isWorld ? 'world_country_v1' : props.parentRegion ? `map_${props.parentRegion}_${props.level}` : `china_${props.level}`
    let bundle = geoBundleCache.get(cacheKey)

    if (!bundle) {
      if (isWorld) {
        bundle = buildOfflineWorldGeoBundle()
      } else {
        const geoParams: Record<string, string> = { level: props.level, v: '2' }
        if (props.parentRegion) geoParams.parent = props.parentRegion
        const geoRes = await request.get('/api/medias/geojson', { params: geoParams })
        const rawGeoJson = geoRes.data ?? geoRes
        const geoJson = simplifyGeoJsonForCanvas(rawGeoJson, Boolean(props.parentRegion), props.level)
        const spatialIndex = buildGeoSpatialIndex(geoJson)
        const centers = buildFeatureCenters(rawGeoJson)
        bundle = { geoJson, spatialIndex, centers }
      }
      geoBundleCache.set(cacheKey, bundle)
    }

    const { geoJson, spatialIndex, centers } = bundle
    echarts.registerMap(mapName, geoJson)

    let distribution: { name: string; count: number }[] = []
    let rawRoutes: FootprintRoute[] = []

    if (isWorld) {
      const [worldRes, routesRes] = await Promise.all([
        fetchWorldDistributionAndCovers(props.startDate, props.endDate),
        locationService.getMapRoutes(props.startDate, props.endDate),
      ])
      distribution = worldRes.items
      worldCoversLocal.value = worldRes.covers
      emit('update-world-covers', worldRes.covers)
      rawRoutes = routesRes
    } else {
      const [rawDistribution, routesRes] = await Promise.all([
        locationService.getDistribution(
          props.level as 'city' | 'province' | 'district' | 'scene' | undefined,
          props.startDate,
          props.endDate,
        ),
        locationService.getMapRoutes(props.startDate, props.endDate),
      ])
      distribution = rawDistribution
      rawRoutes = routesRes
    }

    const routeData = isWorld
      ? (Array.isArray(rawRoutes)
          ? rawRoutes
              .filter(r => Array.isArray(r?.from) && r.from.length >= 2 && Array.isArray(r?.to) && r.to.length >= 2)
              .map(r => ({
                coords: [[Number(r.from[0]), Number(r.from[1])], [Number(r.to[0]), Number(r.to[1])]] as [[number, number], [number, number]],
                fromName: r.from_name || '',
                toName: r.to_name || '',
              }))
          : [])
      : buildInBoundsRoutes(rawRoutes, spatialIndex)

    const nameMap = buildNameMap(geoJson)
    if (props.parentRegion && geoJson.features) {
      const validNames = new Set(Object.keys(nameMap))
      distribution = distribution.filter(item => validNames.has(item.name) || [...validNames].some(v => v.includes(item.name)))
    }

    const data = distribution.map(item => ({
      name: nameMap[item.name] || item.name,
      value: item.count,
    }))

    const topRegions = [...data]
      .filter(d => d.value > 0)
      .sort((a, b) => b.value - a.value)
      .slice(0, 5)
      .map(item => ({ name: item.name, count: item.value }))
    emit('update-top-regions', topRegions)

    const values = data.map(d => d.value).sort((a, b) => a - b)
    const p90 = values[Math.floor(values.length * 0.9)] || 10
    const maxVal = Math.max(...values, 10)
    const visualMax = maxVal > p90 * 2 ? p90 * 1.5 : maxVal

    cachedMapData = { data, max: visualMax, geoJson, mapName, routeData, centers, spatialIndex, viewState }
    renderMap(data, visualMax, geoJson, mapName, viewState, routeData)
    myMap.hideLoading()
    nextTick(() => computePhotoPins())

    myMap.on('click', (params: any) => {
      if (performance.now() < justDraggedUntil) return
      if (!params?.name) return
      const name = params.name
      const value = regionValueMap.get(name) ?? (Number(params.value) || 0)
      handleRegionInteract(name, value)
    })
  } catch (e) {
    console.error('Map init failed', e)
    myMap?.hideLoading()
  }
}

const renderMap = (
  data: { name: string; value: number }[],
  max: number,
  geoJson: any,
  mapName: string,
  viewState?: { zoom: number; center: number[] },
  routeData: MapRouteLine[] = [],
) => {
  if (!myMap) return

  const isDarkMode = isDark.value
  const isMobile = window.innerWidth < 768
  const nameMap = buildNameMap(geoJson)
  const labeledRegions = buildLabeledGeoRegions(data, isDarkMode, isMobile)

  const rgbStr = currentTheme.value.rgb
  const bgRgb = isDarkMode ? [18, 25, 38] : [233, 227, 215]

  const mixColor = (ratio: number) => {
    const [r1, g1, b1] = rgbStr.split(',').map(Number)
    const [r2, g2, b2] = bgRgb
    const r = Math.round(r1 * ratio + r2 * (1 - ratio))
    const g = Math.round(g1 * ratio + g2 * (1 - ratio))
    const b = Math.round(b1 * ratio + b2 * (1 - ratio))
    return `rgb(${r}, ${g}, ${b})`
  }

  const inRangeColors = [
    mixColor(0.22),
    mixColor(0.46),
    mixColor(0.72),
    mixColor(0.95),
  ]

  const isWorld = props.level === 'country'
  const initialZoom = viewState?.zoom || (isWorld ? 1.15 : props.parentRegion ? 0.92 : 1.28)
  const initialCenter = viewState?.center?.length ? viewState.center : (isWorld ? [18, 22] : props.parentRegion ? null : [104.5, 35.6])
  const routePoints = visibleRoutes(routeData, initialZoom)
  lastRouteBand = routeBand(initialZoom)

  const option = {
    animation: false,
    backgroundColor: 'transparent',
    // Single unified Geo coordinate system shared by both Choropleth & Route Arcs (halves polygon count, zero shadowBlur lag!)
    geo: {
      id: ROUTE_GEO_ID,
      map: mapName,
      roam: false,
      scaleLimit: MAP_SCALE_LIMIT,
      selectedMode: 'single',
      zoom: initialZoom,
      center: initialCenter,
      nameMap,
      regions: labeledRegions,
      label: {
        show: false,
      },
      labelLayout: { hideOverlap: true },
      itemStyle: {
        areaColor: isDarkMode ? '#151d2b' : currentSkin.value === 'warm' ? '#e7e2d7' : '#e2e8f0',
        borderColor: isDarkMode ? 'rgba(148, 163, 184, 0.22)' : currentSkin.value === 'warm' ? '#cbc3b4' : '#cbd5e1',
        borderWidth: props.level === 'district' ? 0.45 : 0.8,
      },
      emphasis: {
        itemStyle: {
          areaColor: currentTheme.value.primary,
          borderColor: '#ffffff',
          borderWidth: 1.4,
        },
        label: {
          show: true,
          formatter: (params: any) => shortRegionLabel(params.name),
          color: '#ffffff',
          fontWeight: 700,
        },
      },
      select: {
        itemStyle: {
          areaColor: mixColor(0.9),
          borderColor: '#ffffff',
          borderWidth: 1.8,
        },
        label: {
          show: true,
          formatter: (params: any) => shortRegionLabel(params.name),
          color: '#ffffff',
          fontWeight: 700,
        },
      },
    },
    tooltip: {
      trigger: 'item',
      confine: true,
      transitionDuration: 0,
      padding: [8, 12],
      borderRadius: 12,
      formatter: (params: any) => {
        if (params.seriesId === ROUTE_SERIES_ID) return ''
        const count = regionValueMap.get(params.name) ?? Number(params.value || 0)
        if (!count) {
          return `<div style="font-weight:600;font-size:12.5px">${params.name}</div><div style="font-size:11px;opacity:0.68;margin-top:2px">暂未点亮 · 待探索</div>`
        }
        return `<div style="font-weight:700;font-size:13px">${params.name}</div><div style="font-size:11.5px;margin-top:2px">收录影像 <b>${count.toLocaleString()}</b> 张</div>`
      },
      backgroundColor: isDarkMode ? 'rgba(15, 23, 42, 0.94)' : currentSkin.value === 'warm' ? 'rgba(255, 254, 251, 0.96)' : 'rgba(255, 255, 255, 0.96)',
      borderColor: isDarkMode ? 'rgba(148, 163, 184, 0.24)' : currentSkin.value === 'warm' ? 'rgba(28, 25, 23, 0.1)' : 'rgba(15, 23, 42, 0.1)',
      textStyle: {
        color: isDarkMode ? '#f1f5f9' : currentSkin.value === 'warm' ? '#1c1917' : '#111827',
      },
    },
    visualMap: {
      show: false,
      seriesIndex: 0,
      min: 1,
      max,
      inRange: { color: inRangeColors, opacity: 1 },
    },
    series: [
      {
        id: MAP_SERIES_ID,
        name: '照片数量',
        type: 'map',
        geoIndex: 0,
        data,
      },
      {
        id: ROUTE_SERIES_ID,
        name: '旅行航迹',
        type: 'lines',
        coordinateSystem: 'geo',
        geoIndex: 0,
        polyline: false,
        zlevel: 2,
        silent: true,
        lineStyle: {
          width: 1.35,
          curveness: 0.18,
          opacity: routePoints.length > 0 ? (isDarkMode ? 0.46 : 0.38) : 0,
          color: isDarkMode ? '#fbbf24' : '#d97706',
          type: 'dashed',
        },
        data: routePoints,
      },
    ],
  }

  myMap.setOption(option, true)
}

const refreshDistribution = async () => {
  if (!myMap || !cachedMapData) {
    await initMap()
    return
  }

  const requestId = ++distributionRequestId
  const { geoJson, mapName, centers, spatialIndex } = cachedMapData

  const isWorld = props.level === 'country'
  try {
    let distribution: { name: string; count: number }[] = []
    let rawRoutes: FootprintRoute[] = []
    if (isWorld) {
      const [worldRes, routesRes] = await Promise.all([
        fetchWorldDistributionAndCovers(props.startDate, props.endDate),
        locationService.getMapRoutes(props.startDate, props.endDate),
      ])
      distribution = worldRes.items
      worldCoversLocal.value = worldRes.covers
      emit('update-world-covers', worldRes.covers)
      rawRoutes = routesRes
    } else {
      const [rawDistribution, routesRes] = await Promise.all([
        locationService.getDistribution(
          props.level as 'city' | 'province' | 'district' | 'scene' | undefined,
          props.startDate,
          props.endDate,
        ),
        locationService.getMapRoutes(props.startDate, props.endDate),
      ])
      distribution = rawDistribution
      rawRoutes = routesRes
    }
    if (requestId !== distributionRequestId || !myMap) return

    const routeData = isWorld
      ? (Array.isArray(rawRoutes)
          ? rawRoutes
              .filter(r => Array.isArray(r?.from) && r.from.length >= 2 && Array.isArray(r?.to) && r.to.length >= 2)
              .map(r => ({
                coords: [[Number(r.from[0]), Number(r.from[1])], [Number(r.to[0]), Number(r.to[1])]] as [[number, number], [number, number]],
                fromName: r.from_name || '',
                toName: r.to_name || '',
              }))
          : [])
      : buildInBoundsRoutes(rawRoutes, spatialIndex)

    const nameMap = buildNameMap(geoJson)
    if (props.parentRegion && geoJson.features) {
      const validNames = new Set(Object.keys(nameMap))
      distribution = distribution.filter(item =>
        validNames.has(item.name) || [...validNames].some(name => name.includes(item.name)),
      )
    }

    const data = distribution.map(item => ({
      name: nameMap[item.name] || item.name,
      value: item.count,
    }))
    const topRegions = [...data]
      .filter(d => d.value > 0)
      .sort((a, b) => b.value - a.value)
      .slice(0, 5)
      .map(item => ({ name: item.name, count: item.value }))
    emit('update-top-regions', topRegions)

    const values = data.map(item => item.value).sort((a, b) => a - b)
    const p90 = values[Math.floor(values.length * 0.9)] || 10
    const maxVal = Math.max(...values, 10)
    const visualMax = maxVal > p90 * 2 ? p90 * 1.5 : maxVal
    cachedMapData = { ...cachedMapData, data, max: visualMax, geoJson, mapName, routeData, centers, spatialIndex }

    const currentZoom = Number(getGeoOption()?.zoom) || (props.parentRegion ? 0.92 : 1.28)
    const routePoints = visibleRoutes(routeData, currentZoom)
    lastRouteBand = routeBand(currentZoom)

    const labeledRegions = buildLabeledGeoRegions(data, isDark.value, window.innerWidth < 768)
    myMap.setOption({
      geo: { id: ROUTE_GEO_ID, regions: labeledRegions },
      visualMap: { max: visualMax },
      series: [
        { id: MAP_SERIES_ID, data },
        {
          id: ROUTE_SERIES_ID,
          data: routePoints,
          lineStyle: { opacity: routePoints.length > 0 ? (isDark.value ? 0.46 : 0.38) : 0 },
        },
      ],
    })
    computePhotoPins()
  } catch (error) {
    console.error('Map distribution refresh failed', error)
  }
}

watch(() => props.viewMode, (newMode) => {
  if (newMode === 'map') {
    nextTick(() => { initMap() })
  }
})

watch([() => props.level, () => props.parentRegion], ([newLevel]) => {
  if (props.viewMode === 'map' && newLevel !== 'photo-map' && newLevel !== 'scene') {
    nextTick(() => { initMap() })
  }
})

watch([() => props.startDate, () => props.endDate], () => {
  if (props.viewMode === 'map' && props.level !== 'photo-map' && props.level !== 'scene') {
    nextTick(() => { void refreshDistribution() })
  }
})

watch(() => props.showRoutePoints, () => {
  lastRouteBand = -1
  const zoom = Number(getGeoOption()?.zoom) || (props.parentRegion ? 0.92 : 1.28)
  if (myMap && cachedMapData) {
    const points = visibleRoutes(cachedMapData.routeData, zoom)
    myMap.setOption({
      series: [{
        id: ROUTE_SERIES_ID,
        data: points,
        lineStyle: { opacity: points.length > 0 ? (isDark.value ? 0.46 : 0.38) : 0 },
      }],
    })
  }
})

watch([() => props.showPhotoPins, () => props.regionCovers], () => {
  computePhotoPins()
}, { deep: true })

watch(() => props.hoveredRegion, (next, prev) => {
  if (prev) highlightMapRegion(prev, false)
  if (next) highlightMapRegion(next, true)
})

watch([isDark, currentSkin, currentTheme], () => {
  if (props.viewMode === 'map' && myMap) {
    if (cachedMapData) {
      const geo = getGeoOption()
      const viewState = geo ? { zoom: geo.zoom, center: geo.center } : cachedMapData.viewState
      renderMap(
        cachedMapData.data,
        cachedMapData.max,
        cachedMapData.geoJson,
        cachedMapData.mapName,
        viewState,
        cachedMapData.routeData,
      )
      nextTick(() => computePhotoPins())
    } else {
      initMap()
    }
  }
}, { deep: true })

watch(() => props.selectedRegion, (val) => {
  if (!val && myMap) {
    myMap.dispatchAction({ type: 'downplay', geoIndex: 0 })
    myMap.dispatchAction({ type: 'unselect', geoIndex: 0 })
  }
})

const handleResize = () => {
  if (resizeTimer) clearTimeout(resizeTimer)
  resizeTimer = setTimeout(() => {
    myMap?.resize()
    computePhotoPins()
  }, 140)
}

let containerResizeObserver: ResizeObserver | null = null

onMounted(() => {
  if (props.viewMode === 'map' && props.level !== 'photo-map') {
    nextTick(() => { initMap() })
  }
  if (mapContainer.value && typeof ResizeObserver !== 'undefined') {
    containerResizeObserver = new ResizeObserver(() => handleResize())
    containerResizeObserver.observe(mapContainer.value)
  }
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  containerResizeObserver?.disconnect()
  containerResizeObserver = null
  window.removeEventListener('resize', handleResize)
  if (resizeTimer) clearTimeout(resizeTimer)
  if (wheelSettleTimer) clearTimeout(wheelSettleTimer)
  activePointers.clear()
  myMap?.dispose()
  cachedMapData = null
})
</script>

<style scoped>
.immersive-map {
  z-index: 3;
  contain: layout paint;
  cursor: grab;
}

.immersive-map:active {
  cursor: grabbing;
}

.stage-gpu-layer {
  will-change: transform;
}

.map-canvas-host {
  transform: translateZ(0);
}

/* Polaroid Contact-Print Map Photo Callout Pins (Zero backdrop-filter for 60fps GPU roam) */
.map-photo-pin {
  position: absolute;
  top: 0;
  left: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  margin-left: -24px;
  margin-top: -64px;
  background: transparent;
  border: 0;
  padding: 0;
  cursor: pointer;
  will-change: transform;
  transition: opacity 160ms ease;
}

.map-photo-pin__frame {
  position: relative;
  width: 48px;
  height: 48px;
  padding: 2.5px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.97);
  box-shadow:
    0 8px 18px -4px rgba(15, 23, 42, 0.32),
    0 0 0 1px rgba(15, 23, 42, 0.08);
  transition: transform 200ms cubic-bezier(0.22, 1, 0.36, 1), box-shadow 200ms ease;
}

.map-photo-pin:hover .map-photo-pin__frame,
.map-photo-pin.is-hovered .map-photo-pin__frame,
.map-photo-pin.is-selected .map-photo-pin__frame {
  transform: translateY(-4px) scale(1.12);
  box-shadow:
    0 14px 26px -6px rgba(var(--theme-rgb), 0.5),
    0 0 0 2px var(--theme-primary);
}

.map-photo-pin:hover,
.map-photo-pin.is-hovered,
.map-photo-pin.is-selected {
  z-index: 20;
}

.map-photo-pin__img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  border-radius: 9.5px;
  display: block;
}

.map-photo-pin__badge {
  position: absolute;
  top: -6px;
  right: -8px;
  padding: 1px 5.5px;
  border-radius: 999px;
  font-size: 9.5px;
  font-weight: 700;
  line-height: 1.35;
  font-variant-numeric: tabular-nums;
  color: #ffffff;
  background: var(--theme-primary);
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.24), 0 0 0 1.5px #ffffff;
}

.map-photo-pin__caption {
  margin-top: 3px;
  padding: 1px 6.5px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 650;
  line-height: 1.3;
  color: var(--location-text);
  background: var(--location-panel);
  border: 1px solid rgba(var(--theme-rgb), 0.2);
  box-shadow: 0 2px 6px var(--location-shadow);
  white-space: nowrap;
}

.map-photo-pin__stem {
  width: 6px;
  height: 6px;
  margin-top: 2px;
  border-radius: 999px;
  background: var(--theme-primary);
  box-shadow: 0 0 0 2px #ffffff, 0 2px 5px rgba(0, 0, 0, 0.22);
}

/* Right Optical Zoom Stack */
.map-controls {
  padding: 4px;
  border-radius: 999px;
  border: 1px solid rgba(var(--theme-rgb), 0.18);
  background: var(--location-control);
  box-shadow: 0 12px 28px var(--location-shadow), inset 0 1px 0 rgba(255, 255, 255, 0.22);
  -webkit-backdrop-filter: blur(12px);
  backdrop-filter: blur(12px);
}

.map-control {
  display: grid;
  width: 34px;
  height: 34px;
  place-items: center;
  border-radius: 999px;
  color: var(--location-muted);
  background: transparent;
  transition: color 160ms ease, background-color 160ms ease, transform 160ms ease;
}

.map-control:hover {
  color: var(--theme-primary);
  background: rgba(var(--theme-rgb), 0.12);
}

.map-control:active {
  transform: scale(0.94);
}

@media (max-width: 767px) {
  .map-photo-pin {
    margin-left: -20px;
    margin-top: -54px;
  }
  .map-photo-pin__frame {
    width: 40px;
    height: 40px;
    border-radius: 10px;
  }
  .map-photo-pin__img {
    border-radius: 7.5px;
  }
  .map-controls {
    right: 12px;
    bottom: calc(var(--mobile-sheet-height, 230px) + 14px);
    transition: bottom 280ms ease;
  }
  .map-control {
    width: 32px;
    height: 32px;
  }
}
</style>
