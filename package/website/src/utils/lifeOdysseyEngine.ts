import type { FootprintCity } from '@/types/footprint'
import type { TimelineNode } from '@/types/location'
import { thumbnailUrl } from '@/utils/mediaUrl'
import { CHINA_PROVINCE_SHAPES } from '@/utils/lifeOdysseyChinaGeo'
import { WORLD_COUNTRY_SHAPES } from '@/utils/lifeOdysseyWorldGeo'

export type PostcardMood =
  | 'alpine'
  | 'coast'
  | 'jiangnan'
  | 'metropolis'
  | 'ancient'
  | 'desert'
  | 'forest'

export interface RawOdysseyStop {
  id?: string
  city: string
  province: string
  country?: string
  level?: string
  lat: number
  lng: number
  startDate: string // YYYY-MM-DD
  endDate?: string
  startTime?: string // ISO or YYYY-MM-DD HH:mm:ss
  endTime?: string
  photoCount: number
  coverId?: string | null
  note?: string
  eraTitle?: string
  mood?: PostcardMood
}

export interface CompiledOdysseyStop {
  index: number
  id: string
  cityKey: string
  city: string
  shortCity: string
  province: string
  shortProvince: string
  country: string
  countryCode: string
  isDomestic: boolean
  lat: number
  lng: number
  startDate: string
  endDate: string
  startTime: string
  endTime: string
  year: number
  monthLabel: string
  dateLabel: string
  spanDateLabel: string
  photoCount: number
  coverUrl: string
  note: string
  eraIndex: number
  eraTitle: string
  journeyIndex: number
  isHomeBase: boolean
  isBaseMigration: boolean
  isFirstDiscovery: boolean
  isNewProvince: boolean
  isNewCountry: boolean
  visitNumber: number
  daysSinceLastVisit: number | null
  legDistanceKm: number
  distanceFromHomeKm: number
  cumulativeDistanceKm: number
  cumulativeCities: number
  cumulativeProvinces: number
  cumulativeCountries: number
  cumulativePhotos: number
}

export interface OdysseyEra {
  index: number
  title: string
  subtitle: string
  homeCity: string
  startYear: number
  endYear: number
  startIndex: number
  endIndex: number
  colorAccent: string
}

export interface OdysseySuperlatives {
  homeBaseCity: string
  homeBaseVisits: number
  homeBasePhotos: number
  farthestStop: CompiledOdysseyStop | null
  mostRevisitedAwayCity: { city: string; province: string; visits: number; photos: number; firstYear: number; lastYear: number } | null
  longestSingleLeg: { fromCity: string; toCity: string; distanceKm: number; date: string; stopIndex: number } | null
}

export interface OdysseyJourney {
  index: number
  key: string
  title: string
  isHomeStay: boolean
  dateRangeLabel: string
  startDate: string
  endDate: string
  startIso: string
  endIso: string
  startStopIndex: number
  endStopIndex: number
  stopCount: number
  locations: string[]
  photoCount: number
  distanceKm: number
  coverUrl: string
}

export interface CompiledLifeOdyssey {
  id: string
  title: string
  subtitle: string
  isDemo: boolean
  stops: CompiledOdysseyStop[]
  eras: OdysseyEra[]
  journeys: OdysseyJourney[]
  years: number[]
  totalDistanceKm: number
  totalCities: number
  totalProvinces: number
  totalCountries: number
  hasOverseas: boolean
  totalPhotos: number
  spanYears: number
  superlatives: OdysseySuperlatives
}

export interface DemoPersona {
  id: string
  name: string
  badge: string
  title: string
  subtitle: string
  stops: RawOdysseyStop[]
}

const ADMIN_SUFFIX_RE = /(省|市|自治区|特别行政区|回族自治区|壮族自治区|维吾尔自治区|自治州|自治县|地区|盟)$/
const ETHNIC_GROUPS_RE = /(蒙古|藏|羌|回|维吾尔|壮|苗|侗|布依|彝|白|哈尼|傣|傈僳|佤|拉祜|纳西|景颇|柯尔克孜|土家|土|撒拉|东乡|保安|裕固|哈萨克|朝鲜|黎|瑶|畲|水|仡佬|独龙|怒|普米|阿昌|德昂|基诺)族?/g

const SPECIAL_PLACE_SHORT: Record<string, string> = {
  新疆维吾尔自治区: '新疆',
  西藏自治区: '西藏',
  内蒙古自治区: '内蒙古',
  广西壮族自治区: '广西',
  宁夏回族自治区: '宁夏',
  香港特别行政区: '香港',
  澳门特别行政区: '澳门',
  西双版纳傣族自治州: '西双版纳',
  博尔塔拉蒙古自治州: '博州',
  巴音郭楞蒙古自治州: '巴州',
  克孜勒苏柯尔克孜自治州: '克州',
  海西蒙古族藏族自治州: '海西州',
}

export function cleanPlaceName(name: string): string {
  if (!name) return '未知地点'
  if (SPECIAL_PLACE_SHORT[name]) return SPECIAL_PLACE_SHORT[name]
  if (name.endsWith('自治州') || name.endsWith('自治县')) {
    const stem = name.slice(0, -3).replace(ETHNIC_GROUPS_RE, '')
    if (stem) return stem
  }
  return name.replace(ADMIN_SUFFIX_RE, '') || name
}

export function normalizeProvinceCanonical(raw: string): string {
  const s = cleanPlaceName(raw.trim())
  const map: Record<string, string> = {
    北京: '北京市',
    天津: '天津市',
    上海: '上海市',
    重庆: '重庆市',
    新疆: '新疆维吾尔自治区',
    西藏: '西藏自治区',
    内蒙古: '内蒙古自治区',
    广西: '广西壮族自治区',
    宁夏: '宁夏回族自治区',
    香港: '香港特别行政区',
    澳门: '澳门特别行政区',
  }
  if (map[s]) return map[s]
  if (!s) return ''
  if (raw.endsWith('省') || raw.endsWith('市') || raw.includes('自治区') || raw.includes('特别行政区')) {
    return raw
  }
  return `${s}省`
}

export function haversineKm(lat1: number, lng1: number, lat2: number, lng2: number): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180
  const dLat = toRad(lat2 - lat1)
  const dLng = toRad(lng2 - lng1)
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) ** 2
  return Math.round(6371.0088 * 2 * Math.asin(Math.min(1, Math.sqrt(a))))
}

/* ==================== FAST GEOMETRIC COUNTRY / PROVINCE RESOLVER ==================== */
function pointInRing(lng: number, lat: number, ring: [number, number][]): boolean {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i]![0]
    const yi = ring[i]![1]
    const xj = ring[j]![0]
    const yj = ring[j]![1]
    const intersect = yi > lat !== yj > lat && lng < ((xj - xi) * (lat - yi)) / (yj - yi || 1e-12) + xi
    if (intersect) inside = !inside
  }
  return inside
}

interface ChinaProvBBox {
  name: string
  minLng: number
  minLat: number
  maxLng: number
  maxLat: number
  rings: [number, number][][]
}

const CHINA_PROV_INDEX: ChinaProvBBox[] = CHINA_PROVINCE_SHAPES.map(p => {
  let minLng = Infinity
  let minLat = Infinity
  let maxLng = -Infinity
  let maxLat = -Infinity
  for (const r of p.rings) {
    for (const [x, y] of r) {
      if (x < minLng) minLng = x
      if (x > maxLng) maxLng = x
      if (y < minLat) minLat = y
      if (y > maxLat) maxLat = y
    }
  }
  return { name: p.name, minLng, minLat, maxLng, maxLat, rings: p.rings }
})

const COUNTRY_LOOKUP_BY_NAME = new Map<string, { code: string; name: string }>()
for (const c of WORLD_COUNTRY_SHAPES) {
  COUNTRY_LOOKUP_BY_NAME.set(c.code.toUpperCase(), { code: c.code, name: c.name })
  COUNTRY_LOOKUP_BY_NAME.set(c.name.toLowerCase(), { code: c.code, name: c.name })
  COUNTRY_LOOKUP_BY_NAME.set(c.nameEn.toLowerCase(), { code: c.code, name: c.name })
}

const CHINA_COUNTRY_ALIASES = new Set([
  'cn', 'chn', 'china', '中国', '中华人民共和国',
  'hk', 'hkg', 'hong kong', '中国香港', '香港', '香港特別行政區', '香港特别行政区',
  'mo', 'mac', 'macau', 'macao', '中国澳门', '澳门', '澳門', '澳門特別行政區', '澳门特别行政区',
  'tw', 'twn', 'taiwan', '中国台湾', '台湾', '臺灣', '台灣', '中國臺灣',
])

export function resolveStopGeography(
  lat: number,
  lng: number,
  rawProvince?: string,
  rawCountry?: string,
): { isDomestic: boolean; country: string; countryCode: string; province: string } {
  const trimmedCountry = (rawCountry || '').trim()
  const lowerCountry = trimmedCountry.toLowerCase()

  // 1. Microstate exact coordinate box (Singapore, Maldives, Monaco, etc. omitted in 110m polygons)
  if (lat >= 1.16 && lat <= 1.475 && lng >= 103.6 && lng <= 104.09) {
    return { isDomestic: false, country: '新加坡', countryCode: 'SG', province: '' }
  }
  if (lat >= -0.75 && lat <= 7.15 && lng >= 72.5 && lng <= 73.8) {
    return { isDomestic: false, country: '马尔代夫', countryCode: 'MV', province: '' }
  }

  // 2. Explicit non-China country metadata match
  if (trimmedCountry && !CHINA_COUNTRY_ALIASES.has(lowerCountry)) {
    const known = COUNTRY_LOOKUP_BY_NAME.get(trimmedCountry.toUpperCase()) || COUNTRY_LOOKUP_BY_NAME.get(lowerCountry)
    return {
      isDomestic: false,
      country: known?.name || trimmedCountry,
      countryCode: known?.code || trimmedCountry.toUpperCase(),
      province: '',
    }
  }

  // 2. Geometric hit-test against China's 34 high-res provinces
  if (lng >= 73 && lng <= 135.5 && lat >= 17.5 && lat <= 54) {
    for (const prov of CHINA_PROV_INDEX) {
      if (lng < prov.minLng || lng > prov.maxLng || lat < prov.minLat || lat > prov.maxLat) continue
      for (const ring of prov.rings) {
        if (pointInRing(lng, lat, ring)) {
          return {
            isDomestic: true,
            country: '中国',
            countryCode: 'CN',
            province: rawProvince ? normalizeProvinceCanonical(rawProvince) : prov.name,
          }
        }
      }
    }
  }

  // 3. Geometric hit-test against 174 overseas countries (with 0.45° coastal buffer fallback for island/port cities like Singapore, Tokyo Bay, Venice)
  for (const c of WORLD_COUNTRY_SHAPES) {
    const [minX, minY, maxX, maxY] = c.bbox
    if (lng < minX || lng > maxX || lat < minY || lat > maxY) continue
    for (const ring of c.rings) {
      if (pointInRing(lng, lat, ring)) {
        return { isDomestic: false, country: c.name, countryCode: c.code, province: '' }
      }
    }
  }

  // Coastal proximity fallback (within ~0.55 deg of a world country polygon vertex)
  let nearestCountry: { code: string; name: string; dSq: number } | null = null
  // Also check China coastal islands (e.g. Zhoushan, Gulangyu, Weizhou, HK islands)
  let nearestChinaProv: { name: string; dSq: number } | null = null
  if (lng >= 73 && lng <= 136 && lat >= 17 && lat <= 54.5) {
    for (const prov of CHINA_PROV_INDEX) {
      if (lng < prov.minLng - 0.7 || lng > prov.maxLng + 0.7 || lat < prov.minLat - 0.7 || lat > prov.maxLat + 0.7) continue
      for (const ring of prov.rings) {
        for (const [rx, ry] of ring) {
          const dSq = (lng - rx) ** 2 + (lat - ry) ** 2
          if (dSq < 0.45 && (!nearestChinaProv || dSq < nearestChinaProv.dSq)) {
            nearestChinaProv = { name: prov.name, dSq }
          }
        }
      }
    }
  }
  for (const c of WORLD_COUNTRY_SHAPES) {
    const [minX, minY, maxX, maxY] = c.bbox
    if (lng < minX - 0.8 || lng > maxX + 0.8 || lat < minY - 0.8 || lat > maxY + 0.8) continue
    for (const ring of c.rings) {
      for (const [rx, ry] of ring) {
        const dSq = (lng - rx) ** 2 + (lat - ry) ** 2
        if (dSq < 0.65 && (!nearestCountry || dSq < nearestCountry.dSq)) {
          nearestCountry = { code: c.code, name: c.name, dSq }
        }
      }
    }
  }

  if (nearestChinaProv && (!nearestCountry || nearestChinaProv.dSq <= nearestCountry.dSq)) {
    return {
      isDomestic: true,
      country: '中国',
      countryCode: 'CN',
      province: rawProvince ? normalizeProvinceCanonical(rawProvince) : nearestChinaProv.name,
    }
  }
  if (nearestCountry) {
    return { isDomestic: false, country: nearestCountry.name, countryCode: nearestCountry.code, province: '' }
  }

  // Fallback to explicit China alias or overseas unknown
  if (CHINA_COUNTRY_ALIASES.has(lowerCountry) || rawProvince) {
    return {
      isDomestic: true,
      country: '中国',
      countryCode: 'CN',
      province: rawProvince ? normalizeProvinceCanonical(rawProvince) : '',
    }
  }
  return {
    isDomestic: false,
    country: trimmedCountry || '海外远方',
    countryCode: trimmedCountry.slice(0, 3).toUpperCase() || 'OVR',
    province: '',
  }
}

function daysBetween(earlierIso: string, laterIso: string): number {
  const t1 = Date.parse(earlierIso.slice(0, 10))
  const t2 = Date.parse(laterIso.slice(0, 10))
  if (!Number.isFinite(t1) || !Number.isFinite(t2)) return 0
  return Math.max(0, Math.round((t2 - t1) / 86400000))
}

function inferMood(city: string, province: string): PostcardMood {
  const text = `${city}${province}`
  if (/(拉萨|林芝|稻城|甘孜|阿坝|迪庆|香格里拉|丽江|伊犁|阿勒泰|喀什|乌鲁木齐|西宁|海西|长白山|哈尔滨)/.test(text)) {
    return 'alpine'
  }
  if (/(厦门|三亚|海口|青岛|大连|威海|烟台|珠海|北海|舟山|泉州|福州|深圳|香港|澳门)/.test(text)) {
    return 'coast'
  }
  if (/(敦煌|酒泉|张掖|嘉峪关|银川|中卫|吐鲁番|呼伦贝尔|鄂尔多斯)/.test(text)) {
    return 'desert'
  }
  if (/(杭州|苏州|无锡|南京|扬州|绍兴|嘉兴|黄山|桂林|大理)/.test(text)) {
    return 'jiangnan'
  }
  if (/(北京|西安|洛阳|开封|大同|平遥|晋中|成都)/.test(text)) {
    return 'ancient'
  }
  if (/(上海|重庆|广州|武汉|长沙|天津)/.test(text)) {
    return 'metropolis'
  }
  return 'forest'
}

const MOOD_PALETTES: Record<PostcardMood, [string, string, string, string]> = {
  alpine: ['#0f2942', '#2c5e8a', '#e2eef8', '#f6c177'],
  coast: ['#0d3b56', '#1b7a9c', '#f4a261', '#ffe8c2'],
  jiangnan: ['#1c313a', '#456966', '#9dbbae', '#e9f1ec'],
  metropolis: ['#151931', '#312c63', '#e05a7b', '#ffd199'],
  ancient: ['#2b1b19', '#6f322a', '#c97b4b', '#f5deb3'],
  desert: ['#2c1d11', '#8c4a27', '#d98a3c', '#fce1a6'],
  forest: ['#132a23', '#2d5a47', '#689f7c', '#dfeee2'],
}

const postcardCache = new Map<string, string>()

/**
 * Generates an atmospheric, zero-network SVG landscape postcard data URI
 * when running in Demo mode or when a stop lacks a photo thumbnail.
 */
export function generatePostcardDataUri(city: string, year: number, mood: PostcardMood): string {
  const key = `${city}:${year}:${mood}`
  if (postcardCache.has(key)) return postcardCache.get(key)!
  const [c1, c2, c3, c4] = MOOD_PALETTES[mood]
  const safeCity = cleanPlaceName(city).replace(/[<>&"']/g, '')

  // Deterministic pseudo-random ridge offsets from city name
  let hash = 2166136261
  for (let i = 0; i < safeCity.length; i++) {
    hash ^= safeCity.charCodeAt(i)
    hash = Math.imul(hash, 16777619)
  }
  const h1 = 105 + (Math.abs(hash) % 28)
  const h2 = 92 + (Math.abs(hash >> 4) % 32)
  const sunX = 62 + (Math.abs(hash >> 8) % 150)
  const sunY = 46 + (Math.abs(hash >> 12) % 26)

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 280 200" width="280" height="200">
    <defs>
      <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="${c1}"/>
        <stop offset="58%" stop-color="${c2}"/>
        <stop offset="100%" stop-color="${c3}"/>
      </linearGradient>
      <radialGradient id="glow" cx="50%" cy="50%" r="50%">
        <stop offset="0%" stop-color="${c4}" stop-opacity="0.95"/>
        <stop offset="45%" stop-color="${c4}" stop-opacity="0.32"/>
        <stop offset="100%" stop-color="${c4}" stop-opacity="0"/>
      </radialGradient>
    </defs>
    <rect width="280" height="200" fill="url(#sky)"/>
    <circle cx="${sunX}" cy="${sunY}" r="48" fill="url(#glow)"/>
    <circle cx="${sunX}" cy="${sunY}" r="13" fill="${c4}" fill-opacity="0.92"/>
    <path d="M0 156 Q68 ${h2} 142 134 T280 ${h1} L280 200 L0 200 Z" fill="${c1}" fill-opacity="0.46"/>
    <path d="M0 168 Q94 ${h1 + 14} 178 148 T280 138 L280 200 L0 200 Z" fill="${c1}" fill-opacity="0.78"/>
    <path d="M0 182 Q120 164 280 176 L280 200 L0 200 Z" fill="#070b12" fill-opacity="0.86"/>
  </svg>`

  const uri = `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`
  postcardCache.set(key, uri)
  return uri
}

const ERA_ACCENTS = ['#38bdf8', '#f59e0b', '#10b981', '#a78bfa', '#fb7185']

function parseTimestampMs(ts: string | undefined, fallbackDate: string, isEnd = false): number {
  if (ts) {
    const normalized = ts.includes('T') ? ts : ts.trim().replace(' ', 'T')
    const parsed = Date.parse(normalized)
    if (Number.isFinite(parsed)) return parsed
  }
  const d = (fallbackDate || '').slice(0, 10)
  const fallback = Date.parse(`${d}T${isEnd ? '23:59:59' : '00:00:00'}`)
  return Number.isFinite(fallback) ? fallback : 0
}

function formatStopDateLabels(startDate: string, endDate: string): { dateLabel: string; spanDateLabel: string } {
  const s = (startDate || '').slice(0, 10).replaceAll('-', '.')
  const e = (endDate || startDate || '').slice(0, 10).replaceAll('-', '.')
  if (!e || s === e) return { dateLabel: s, spanDateLabel: s }
  const spanDateLabel = s.slice(0, 4) === e.slice(0, 4) ? `${s}–${e.slice(5)}` : `${s}–${e}`
  return { dateLabel: s, spanDateLabel }
}

/**
 * Compiles chronological stops into a rich O(1)-scrubbable Life Odyssey model.
 */
export function compileLifeOdyssey(
  rawInput: RawOdysseyStop[],
  options: { id: string; title: string; subtitle: string; isDemo: boolean; homeCityHint?: string },
): CompiledLifeOdyssey {
  const valid = rawInput
    .filter(s =>
      Number.isFinite(s.lat) &&
      Number.isFinite(s.lng) &&
      s.startDate &&
      // Exclude bogus (0, 0) Null-Island EXIF GPS glitches (reverse-geocoded as "Sedco 710")
      !(Math.abs(s.lat) < 0.05 && Math.abs(s.lng) < 0.05) &&
      !/^sedco\b/i.test((s.city || '').trim()),
    )
    .sort((a, b) => {
      const aStart = parseTimestampMs(a.startTime, a.startDate, false)
      const bStart = parseTimestampMs(b.startTime, b.startDate, false)
      if (aStart !== bStart) return aStart - bStart
      const aEnd = parseTimestampMs(a.endTime, a.endDate || a.startDate, true)
      const bEnd = parseTimestampMs(b.endTime, b.endDate || b.startDate, true)
      return aEnd - bEnd
    })
    .map(s => {
      const rawName = (s.city || '').trim()
      if (!rawName || rawName === '未知位置' || rawName.startsWith('GPS 位置')) {
        const g = resolveStopGeography(s.lat, s.lng, s.province, s.country)
        const fallbackCity = g.isDomestic
          ? (cleanPlaceName(g.province) || `${s.lat.toFixed(1)}°N, ${s.lng.toFixed(1)}°E`)
          : g.country
        return { ...s, city: fallbackCity, province: g.province || s.province, country: g.country }
      }
      return s
    })

  // Merge consecutive identical city stops so the trajectory always represents real movement
  const merged: RawOdysseyStop[] = []
  for (const item of valid) {
    const cityClean = cleanPlaceName(item.city)
    const prev = merged.at(-1)
    if (prev && cleanPlaceName(prev.city) === cityClean) {
      const prevCount = prev.photoCount || 1
      const itemCount = item.photoCount || 1
      const nextTotal = prevCount + itemCount
      prev.lat = (prev.lat * prevCount + item.lat * itemCount) / nextTotal
      prev.lng = (prev.lng * prevCount + item.lng * itemCount) / nextTotal
      const prevEnd = prev.endDate || prev.startDate
      const itemEnd = item.endDate || item.startDate
      if (itemEnd > prevEnd) prev.endDate = itemEnd
      if (
        item.endTime &&
        parseTimestampMs(item.endTime, itemEnd, true) > parseTimestampMs(prev.endTime, prevEnd, true)
      ) {
        prev.endTime = item.endTime
      }
      prev.photoCount = nextTotal
      if (!prev.coverId && item.coverId) prev.coverId = item.coverId
      if (item.note && !prev.note) prev.note = item.note
      continue
    }
    merged.push({ ...item })
  }

  if (!merged.length) {
    return {
      id: options.id,
      title: options.title,
      subtitle: options.subtitle,
      isDemo: options.isDemo,
      stops: [],
      eras: [],
      journeys: [],
      years: [],
      totalDistanceKm: 0,
      totalCities: 0,
      totalProvinces: 0,
      totalCountries: 0,
      hasOverseas: false,
      totalPhotos: 0,
      spanYears: 0,
      superlatives: {
        homeBaseCity: '—',
        homeBaseVisits: 0,
        homeBasePhotos: 0,
        farthestStop: null,
        mostRevisitedAwayCity: null,
        longestSingleLeg: null,
      },
    }
  }

  // Step 1: Identify overall frequency per city to detect Home Bases
  const cityTotals = new Map<string, { city: string; province: string; visits: number; photos: number; lat: number; lng: number; firstYear: number; lastYear: number }>()
  for (const s of merged) {
    const key = cleanPlaceName(s.city)
    const yr = Number(s.startDate.slice(0, 4)) || 2024
    const cur = cityTotals.get(key)
    if (cur) {
      cur.visits += 1
      cur.photos += s.photoCount || 1
      cur.firstYear = Math.min(cur.firstYear, yr)
      cur.lastYear = Math.max(cur.lastYear, yr)
    } else {
      cityTotals.set(key, {
        city: key,
        province: cleanPlaceName(s.province || ''),
        visits: 1,
        photos: s.photoCount || 1,
        lat: s.lat,
        lng: s.lng,
        firstYear: yr,
        lastYear: yr,
      })
    }
  }

  const rankedByPresence = [...cityTotals.values()].sort(
    (a, b) => (b.visits * 3 + Math.log2(1 + b.photos)) - (a.visits * 3 + Math.log2(1 + a.photos)),
  )
  const cleanHint = options.homeCityHint ? cleanPlaceName(options.homeCityHint) : ''
  const hintedHome = cleanHint && cleanHint !== '—' ? cityTotals.get(cleanHint) : undefined
  const primaryHome = hintedHome || rankedByPresence[0]!

  // Step 2: Build Life Eras (either from explicit `eraTitle` or auto-segmented by years & base city)
  const hasExplicitEras = merged.some(s => !!s.eraTitle)
  const eras: OdysseyEra[] = []

  if (hasExplicitEras) {
    let currentTitle = ''
    for (let i = 0; i < merged.length; i++) {
      const stop = merged[i]!
      const title = stop.eraTitle || currentTitle || '山海启程'
      const yr = Number(stop.startDate.slice(0, 4)) || 2024
      if (title !== currentTitle || !eras.length) {
        currentTitle = title
        eras.push({
          index: eras.length,
          title,
          subtitle: '',
          homeCity: cleanPlaceName(stop.city),
          startYear: yr,
          endYear: yr,
          startIndex: i,
          endIndex: i,
          colorAccent: ERA_ACCENTS[eras.length % ERA_ACCENTS.length]!,
        })
      } else {
        const lastEra = eras.at(-1)!
        lastEra.endIndex = i
        lastEra.endYear = Math.max(lastEra.endYear, yr)
      }
    }
  } else {
    // Auto-segment real user library into up to 4 eras by year range
    const yearsList = [...new Set(merged.map(s => Number(s.startDate.slice(0, 4)) || 2024))].sort((a, b) => a - b)
    const minY = yearsList[0]!
    const maxY = yearsList.at(-1)!
    const totalSpan = Math.max(1, maxY - minY + 1)
    const bucketCount = totalSpan <= 2 ? 1 : totalSpan <= 5 ? 2 : totalSpan <= 8 ? 3 : 4
    const stepYears = Math.ceil(totalSpan / bucketCount)

    for (let i = 0; i < merged.length; i++) {
      const s = merged[i]!
      const yr = Number(s.startDate.slice(0, 4)) || minY
      const bIdx = Math.min(bucketCount - 1, Math.floor((yr - minY) / stepYears))
      let era = eras.find(e => e.index === bIdx)
      if (!era) {
        era = {
          index: eras.length,
          title: '',
          subtitle: '',
          homeCity: primaryHome.city,
          startYear: yr,
          endYear: yr,
          startIndex: i,
          endIndex: i,
          colorAccent: ERA_ACCENTS[eras.length % ERA_ACCENTS.length]!,
        }
        eras.push(era)
      } else {
        era.endIndex = i
        era.startYear = Math.min(era.startYear, yr)
        era.endYear = Math.max(era.endYear, yr)
      }
    }
    // Re-index eras sequentially & determine dominant home city in each era
    eras.forEach((era, idx) => {
      era.index = idx
      const freq = new Map<string, number>()
      for (let k = era.startIndex; k <= era.endIndex; k++) {
        const c = cleanPlaceName(merged[k]!.city)
        freq.set(c, (freq.get(c) || 0) + 2 + Math.min(3, Math.log10(1 + (merged[k]!.photoCount || 1))))
      }
      const bestCity = hintedHome && eras.length === 1
        ? hintedHome.city
        : ([...freq.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] || primaryHome.city)
      era.homeCity = bestCity
      const poeticLabels = ['初心启程', '步履生长', '纵横山海', '旷野回响']
      era.title = `${poeticLabels[idx % poeticLabels.length]} · ${bestCity}纪`
    })
  }

  // Refine dominant homeCity for explicit eras too
  for (const era of eras) {
    if (hasExplicitEras || !hintedHome || eras.length > 1) {
      const freq = new Map<string, number>()
      for (let k = era.startIndex; k <= era.endIndex; k++) {
        const c = cleanPlaceName(merged[k]!.city)
        freq.set(c, (freq.get(c) || 0) + 1)
      }
      const top = [...freq.entries()].sort((a, b) => b[1] - a[1])[0]
      if (top && top[1] >= 2) {
        era.homeCity = top[0]
      }
    }
    era.subtitle = era.startYear === era.endYear
      ? `${era.startYear} · 主场 ${era.homeCity}`
      : `${era.startYear}–${era.endYear} · 主场 ${era.homeCity}`
  }

  // Step 3: Compile cumulative state per stop
  const seenCities = new Map<string, { count: number; lastDate: string }>()
  const seenProvinces = new Set<string>()
  const seenCountries = new Set<string>()
  let hasOverseas = false
  let cumDist = 0
  let cumPhotos = 0
  let prevHomeCity = ''
  let longestLeg: OdysseySuperlatives['longestSingleLeg'] = null
  let farthestStop: CompiledOdysseyStop | null = null

  const compiledStops: CompiledOdysseyStop[] = merged.map((raw, index) => {
    const shortCity = cleanPlaceName(raw.city)
    const geoInfo = resolveStopGeography(raw.lat, raw.lng, raw.province, raw.country)
    if (!geoInfo.isDomestic) hasOverseas = true
    const canonicalProv = geoInfo.isDomestic ? geoInfo.province : ''
    const shortProv = geoInfo.isDomestic ? cleanPlaceName(raw.province || canonicalProv || shortCity) : geoInfo.country
    const year = Number(raw.startDate.slice(0, 4)) || 2024
    const month = Number(raw.startDate.slice(5, 7)) || 1

    const era = eras.find(e => index >= e.startIndex && index <= e.endIndex) || eras[0]!
    const eraHomeCoords = cityTotals.get(era.homeCity) || primaryHome

    const prevStop = index > 0 ? merged[index - 1]! : null
    const legDistanceKm = prevStop ? haversineKm(prevStop.lat, prevStop.lng, raw.lat, raw.lng) : 0
    cumDist += legDistanceKm
    cumPhotos += raw.photoCount || 1

    const distanceFromHomeKm = haversineKm(eraHomeCoords.lat, eraHomeCoords.lng, raw.lat, raw.lng)

    const prevCityVisit = seenCities.get(shortCity)
    const isFirstDiscovery = !prevCityVisit
    const visitNumber = (prevCityVisit?.count || 0) + 1
    const daysSinceLastVisit = prevCityVisit ? daysBetween(prevCityVisit.lastDate, raw.startDate) : null
    seenCities.set(shortCity, { count: visitNumber, lastDate: raw.endDate || raw.startDate })

    const countryKey = geoInfo.countryCode || geoInfo.country
    const isNewCountry = !geoInfo.isDomestic && !seenCountries.has(countryKey)
    seenCountries.add(countryKey)

    const provKey = geoInfo.isDomestic ? (canonicalProv || shortProv) : ''
    const isNewProvince = geoInfo.isDomestic && !!provKey && !seenProvinces.has(provKey)
    if (provKey) seenProvinces.add(provKey)

    const isHomeBase = shortCity === era.homeCity
    const isBaseMigration = isHomeBase && prevHomeCity !== '' && prevHomeCity !== era.homeCity
    if (isHomeBase) prevHomeCity = era.homeCity

    const mood = raw.mood || inferMood(shortCity, shortProv)
    const coverUrl = raw.coverId
      ? thumbnailUrl(raw.coverId, 'medium')
      : generatePostcardDataUri(shortCity, year, mood)

    const defaultNote = isBaseMigration
      ? `人生主场迁徙至${shortCity}，新的故事在此展开`
      : isNewCountry
        ? `跨越山海首次踏足${geoInfo.country} · 抵达${shortCity}`
        : isFirstDiscovery
          ? (isNewProvince ? `首次踏足${shortProv} · 点亮第 ${seenCities.size} 座人生城市` : `初次相遇${shortCity}`)
          : isHomeBase
            ? `回到日常主场${shortCity}`
            : `第 ${visitNumber} 次重逢${shortCity}${daysSinceLastVisit && daysSinceLastVisit > 30 ? ` · 时隔 ${daysSinceLastVisit} 天` : ''}`

    const resolvedEndDate = raw.endDate || raw.startDate
    const { dateLabel, spanDateLabel } = formatStopDateLabels(raw.startDate, resolvedEndDate)

    const stopObj: CompiledOdysseyStop = {
      index,
      id: raw.id || `stop-${index}-${raw.startDate}`,
      cityKey: shortCity,
      city: raw.city,
      shortCity,
      province: canonicalProv,
      shortProvince: shortProv,
      country: geoInfo.country,
      countryCode: geoInfo.countryCode,
      isDomestic: geoInfo.isDomestic,
      lat: raw.lat,
      lng: raw.lng,
      startDate: raw.startDate,
      endDate: resolvedEndDate,
      startTime: raw.startTime || `${raw.startDate}T00:00:00`,
      endTime: raw.endTime || `${resolvedEndDate}T23:59:59`,
      year,
      monthLabel: `${year}.${String(month).padStart(2, '0')}`,
      dateLabel,
      spanDateLabel,
      photoCount: raw.photoCount || 1,
      coverUrl,
      note: raw.note || defaultNote,
      eraIndex: era.index,
      eraTitle: era.title,
      journeyIndex: 0,
      isHomeBase,
      isBaseMigration,
      isFirstDiscovery,
      isNewProvince,
      isNewCountry,
      visitNumber,
      daysSinceLastVisit,
      legDistanceKm,
      distanceFromHomeKm,
      cumulativeDistanceKm: cumDist,
      cumulativeCities: seenCities.size,
      cumulativeProvinces: seenProvinces.size,
      cumulativeCountries: seenCountries.size,
      cumulativePhotos: cumPhotos,
    }

    if (legDistanceKm > (longestLeg?.distanceKm || 0) && prevStop) {
      longestLeg = {
        fromCity: cleanPlaceName(prevStop.city),
        toCity: shortCity,
        distanceKm: legDistanceKm,
        date: stopObj.monthLabel,
        stopIndex: index,
      }
    }

    const distFromPrimaryHome = haversineKm(primaryHome.lat, primaryHome.lng, raw.lat, raw.lng)
    if (!farthestStop || distFromPrimaryHome > haversineKm(primaryHome.lat, primaryHome.lng, farthestStop.lat, farthestStop.lng)) {
      if (shortCity !== primaryHome.city) {
        farthestStop = stopObj
      }
    }

    return stopObj
  })

  const homeCitiesSet = new Set(eras.map(e => e.homeCity))
  homeCitiesSet.add(primaryHome.city)
  const awayRevisited = rankedByPresence
    .filter(c => !homeCitiesSet.has(c.city) && c.visits >= 2)
    .sort((a, b) => b.visits - a.visits || b.photos - a.photos)[0] ||
    rankedByPresence.find(c => c.city !== primaryHome.city && c.visits >= 2) ||
    null

  const years = [...new Set(compiledStops.map(s => s.year))].sort((a, b) => a - b)
  const spanYears = years.length ? years.at(-1)! - years[0]! + 1 : 1

  // Step 4: Home-Base-aware trip segmentation (returns to Home Base close away trips cleanly; away trips allow up to 35 days)
  const MAX_AWAY_GAP_DAYS = 7
  const MAX_AWAY_SPAN_DAYS = 35
  const MAX_HOME_GAP_DAYS = 14
  const rawGroups: CompiledOdysseyStop[][] = []
  for (const st of compiledStops) {
    const curGroup = rawGroups.at(-1)
    if (!curGroup) {
      rawGroups.push([st])
      continue
    }
    const prev = curGroup.at(-1)!
    // Returning to Home Base or departing from Home Base always forms a clean trip boundary
    if (prev.isHomeBase !== st.isHomeBase) {
      rawGroups.push([st])
      continue
    }
    const gap = daysBetween(prev.endDate || prev.startDate, st.startDate)
    const span = daysBetween(curGroup[0]!.startDate, st.endDate || st.startDate)
    const maxGap = st.isHomeBase ? MAX_HOME_GAP_DAYS : MAX_AWAY_GAP_DAYS
    const maxSpan = st.isHomeBase ? 60 : MAX_AWAY_SPAN_DAYS
    if (gap > maxGap || span > maxSpan) {
      rawGroups.push([st])
    } else {
      curGroup.push(st)
    }
  }

  const journeys: OdysseyJourney[] = rawGroups.map((group, jIdx) => {
    const first = group[0]!
    const last = group.at(-1)!
    for (const s of group) {
      s.journeyIndex = jIdx
    }
    const isHomeStay = group.every(s => s.isHomeBase)
    const locations = [...new Set(group.map(s => s.shortCity))]
    const title = isHomeStay
      ? `${locations[0]} · 主场驻留`
      : locations.length === 1
        ? locations[0]!
        : `${locations[0]} → ${locations.at(-1)}`
    const sFmt = first.startDate.replaceAll('-', '.')
    const eFmt = (last.endDate || last.startDate).replaceAll('-', '.')
    const dateRangeLabel = sFmt === eFmt ? sFmt : `${sFmt} — ${eFmt.slice(5)}`
    let dist = 0
    for (let k = 1; k < group.length; k++) {
      dist += haversineKm(group[k - 1]!.lat, group[k - 1]!.lng, group[k]!.lat, group[k]!.lng)
    }
    const startMs = parseTimestampMs(first.startTime, first.startDate, false)
    const endMs = parseTimestampMs(last.endTime, last.endDate || last.startDate, true) + 1000
    const startIso = new Date(startMs).toISOString()
    const endIso = new Date(Math.max(startMs + 1000, endMs)).toISOString()
    return {
      index: jIdx,
      key: `journey-${jIdx}-${first.startDate}`,
      title,
      isHomeStay,
      dateRangeLabel: first.startDate.slice(0, 4) === (last.endDate || last.startDate).slice(0, 4)
        ? dateRangeLabel
        : `${sFmt} — ${eFmt}`,
      startDate: first.startDate,
      endDate: last.endDate || last.startDate,
      startIso,
      endIso,
      startStopIndex: first.index,
      endStopIndex: last.index,
      stopCount: group.length,
      locations,
      photoCount: group.reduce((acc, s) => acc + s.photoCount, 0),
      distanceKm: dist,
      coverUrl: last.coverUrl || first.coverUrl,
    }
  })

  return {
    id: options.id,
    title: options.title,
    subtitle: options.subtitle,
    isDemo: options.isDemo,
    stops: compiledStops,
    eras,
    journeys,
    years,
    totalDistanceKm: cumDist,
    totalCities: seenCities.size,
    totalProvinces: seenProvinces.size,
    totalCountries: seenCountries.size,
    hasOverseas,
    totalPhotos: cumPhotos,
    spanYears,
    superlatives: {
      homeBaseCity: primaryHome.city,
      homeBaseVisits: primaryHome.visits,
      homeBasePhotos: primaryHome.photos,
      farthestStop,
      mostRevisitedAwayCity: awayRevisited
        ? {
            city: awayRevisited.city,
            province: awayRevisited.province,
            visits: awayRevisited.visits,
            photos: awayRevisited.photos,
            firstYear: awayRevisited.firstYear,
            lastYear: awayRevisited.lastYear,
          }
        : null,
      longestSingleLeg: longestLeg,
    },
  }
}

/**
 * Converts TrailSnap backend TimelineNodes + FootprintCities into RawOdysseyStops.
 */
export function buildStopsFromUserLibrary(
  timelineNodes: TimelineNode[],
  footprintCities: FootprintCity[],
): RawOdysseyStop[] {
  const cityLookup = new Map<string, FootprintCity>()
  for (const fc of footprintCities) {
    cityLookup.set(fc.name, fc)
    cityLookup.set(cleanPlaceName(fc.name), fc)
  }

  return timelineNodes
    .filter(n => n.lat != null && n.lng != null && n.startDate)
    .map((node, idx) => {
      const rawLoc = (node.locationName || '').trim()
      const exactMatch =
        cityLookup.get(rawLoc) ||
        cityLookup.get(cleanPlaceName(rawLoc))
      const nearestCity = exactMatch || findNearestFootprintCity(node.lat!, node.lng!, footprintCities)
      const isUnknownLoc = !rawLoc || rawLoc === '未知位置' || rawLoc.startsWith('GPS 位置')

      // Keep explicit Scene / City names intact (so 四姑娘山景区 and 九寨沟景区 aren't inconsistently overwritten by 95km proximity)
      const cityName = exactMatch?.name || (isUnknownLoc && nearestCity ? nearestCity.name : rawLoc)
      const provinceName = nearestCity?.province || ''
      return {
        id: `real-${idx}-${node.startDate}`,
        city: cityName,
        province: provinceName,
        country: nearestCity?.country || '',
        level: node.level,
        lat: node.lat!,
        lng: node.lng!,
        startDate: node.startDate,
        endDate: node.endDate || node.startDate,
        startTime: node.startTime,
        endTime: node.endTime,
        photoCount: node.photoCount || 1,
        coverId: node.coverId || exactMatch?.cover_id || null,
      }
    })
}

function findNearestFootprintCity(lat: number, lng: number, cities: FootprintCity[]): FootprintCity | undefined {
  let best: FootprintCity | undefined
  let bestKm = 95
  for (const c of cities) {
    const d = haversineKm(lat, lng, c.lat, c.lng)
    if (d < bestKm) {
      bestKm = d
      best = c
    }
  }
  return best
}

/* ============================================================================
 * 3 Handcrafted Immersive Life Odyssey Demo Personas (Ready Out-of-the-Box!)
 * ========================================================================= */

export const DEMO_PERSONAS: DemoPersona[] = [
  {
    id: 'demo-decade-wanderer',
    name: '十年山海 · 求学与远征',
    badge: '推荐剧本 · 2016–2026',
    title: '从江城少年到旷野行者',
    subtitle: '十年三迁主场（武汉 → 杭州 → 深圳），把青春写成跨越雪山与海岸的累积星轨',
    stops: [
      // Era 1: 2016-2019 江城求学季 (武汉主场)
      { city: '武汉市', province: '湖北省', lat: 30.59, lng: 114.30, startDate: '2016-09-03', photoCount: 68, eraTitle: '江城求学季', note: '18 岁背着行囊抵达东湖畔，人生远行自此启程', mood: 'metropolis' },
      { city: '长沙市', province: '湖南省', lat: 28.23, lng: 112.94, startDate: '2017-04-02', photoCount: 42, eraTitle: '江城求学季', note: '第一次搭绿皮火车南下，橘子洲头的春风与湘江夜色', mood: 'metropolis' },
      { city: '武汉市', province: '湖北省', lat: 30.59, lng: 114.30, startDate: '2017-05-10', photoCount: 31, eraTitle: '江城求学季', mood: 'metropolis' },
      { city: '厦门市', province: '福建省', lat: 24.48, lng: 118.09, startDate: '2017-07-16', photoCount: 95, eraTitle: '江城求学季', note: '盛夏环岛路骑行，人生第一次看见湛蓝太平洋海岸', mood: 'coast' },
      { city: '武汉市', province: '湖北省', lat: 30.59, lng: 114.30, startDate: '2017-09-01', photoCount: 40, eraTitle: '江城求学季', mood: 'metropolis' },
      { city: '西安市', province: '陕西省', lat: 34.34, lng: 108.94, startDate: '2018-01-24', photoCount: 76, eraTitle: '江城求学季', note: '踏雪登上古城墙，钟楼灯火映照千年长安', mood: 'ancient' },
      { city: '重庆市', province: '重庆市', lat: 29.56, lng: 106.55, startDate: '2018-08-09', photoCount: 112, eraTitle: '江城求学季', note: '穿楼轻轨与嘉陵江晚风，山城雾气里的赛博仲夏', mood: 'metropolis' },
      { city: '成都市', province: '四川省', lat: 30.57, lng: 104.06, startDate: '2018-08-14', photoCount: 84, eraTitle: '江城求学季', note: '玉林路小酒馆与锦里细雨，种下对川西雪山的向往', mood: 'ancient' },
      { city: '武汉市', province: '湖北省', lat: 30.59, lng: 114.30, startDate: '2018-09-02', photoCount: 54, eraTitle: '江城求学季', mood: 'metropolis' },
      { city: '青岛市', province: '山东省', lat: 36.07, lng: 120.38, startDate: '2019-07-20', photoCount: 88, eraTitle: '江城求学季', note: '红瓦绿树与小麦岛日落，海风吹散毕业前的迷茫', mood: 'coast' },
      { city: '北京市', province: '北京市', lat: 39.90, lng: 116.40, startDate: '2019-10-03', photoCount: 105, eraTitle: '江城求学季', note: '金秋故宫角楼与景山万春亭俯瞰紫禁城中轴线', mood: 'ancient' },
      { city: '武汉市', province: '湖北省', lat: 30.59, lng: 114.30, startDate: '2020-06-18', photoCount: 120, eraTitle: '江城求学季', note: '凌波门最后一次看日出，挥别四年江城青春', mood: 'metropolis' },

      // Era 2: 2020-2023 江南生长纪 (杭州主场)
      { city: '杭州市', province: '浙江省', lat: 30.27, lng: 120.15, startDate: '2020-07-12', photoCount: 134, eraTitle: '江南生长纪', note: '人生第一份工作落脚西子湖畔，开启江南生活新篇', mood: 'jiangnan' },
      { city: '上海市', province: '上海市', lat: 31.23, lng: 121.47, startDate: '2020-10-17', photoCount: 78, eraTitle: '江南生长纪', note: '外滩钟声与武康路梧桐落叶，周末城际穿梭日常', mood: 'metropolis' },
      { city: '杭州市', province: '浙江省', lat: 30.27, lng: 120.15, startDate: '2020-11-01', photoCount: 62, eraTitle: '江南生长纪', mood: 'jiangnan' },
      { city: '苏州市', province: '江苏省', lat: 31.30, lng: 120.58, startDate: '2021-03-21', photoCount: 69, eraTitle: '江南生长纪', note: '烟雨拙政园与平江路摇橹船，江南春色入画', mood: 'jiangnan' },
      { city: '黄山市', province: '安徽省', lat: 29.71, lng: 118.34, startDate: '2021-05-03', photoCount: 116, eraTitle: '江南生长纪', note: '夜爬光明顶守候破晓云海，宏村白墙黛瓦倒映月沼', mood: 'jiangnan' },
      { city: '杭州市', province: '浙江省', lat: 30.27, lng: 120.15, startDate: '2021-06-01', photoCount: 48, eraTitle: '江南生长纪', mood: 'jiangnan' },
      { city: '大理白族自治州', province: '云南省', lat: 25.60, lng: 100.27, startDate: '2021-10-02', photoCount: 164, eraTitle: '江南生长纪', note: '苍山洱海S弯追风，在喜洲麦田等一场金色晚霞', mood: 'jiangnan' },
      { city: '丽江市', province: '云南省', lat: 26.87, lng: 100.23, startDate: '2021-10-05', photoCount: 98, eraTitle: '江南生长纪', note: '玉龙雪山日照金山，蓝月谷澄澈如宝石', mood: 'alpine' },
      { city: '迪庆藏族自治州', province: '云南省', lat: 27.82, lng: 99.71, startDate: '2021-10-07', photoCount: 110, eraTitle: '江南生长纪', note: '独克宗古城转经筒，纳帕海草原倒映秋日天空', mood: 'alpine' },
      { city: '杭州市', province: '浙江省', lat: 30.27, lng: 120.15, startDate: '2021-10-12', photoCount: 85, eraTitle: '江南生长纪', mood: 'jiangnan' },
      { city: '三亚市', province: '海南省', lat: 18.25, lng: 109.51, startDate: '2022-01-29', photoCount: 128, eraTitle: '江南生长纪', note: '北纬 18° 暖冬椰林与蜈支洲岛玻璃海潜泳', mood: 'coast' },
      { city: '南京市', province: '江苏省', lat: 32.06, lng: 118.80, startDate: '2022-11-12', photoCount: 92, eraTitle: '江南生长纪', note: '陵园路金色梧桐项链与玄武湖落日余晖', mood: 'ancient' },
      { city: '武汉市', province: '湖北省', lat: 30.59, lng: 114.30, startDate: '2023-03-25', photoCount: 108, eraTitle: '江南生长纪', note: '阔别三年重返武大樱花大道，故地重逢热泪盈眶', mood: 'metropolis' },
      { city: '杭州市', province: '浙江省', lat: 30.27, lng: 120.15, startDate: '2023-05-01', photoCount: 74, eraTitle: '江南生长纪', mood: 'jiangnan' },

      // Era 3: 2023-2026 南国与旷野远征 (深圳主场)
      { city: '深圳市', province: '广东省', lat: 22.54, lng: 114.06, startDate: '2023-08-06', photoCount: 142, eraTitle: '旷野远征期', note: '南下深圳湾畔开启新事业，山海连城的崭新起点', mood: 'coast' },
      { city: '香港特别行政区', province: '香港特别行政区', lat: 22.32, lng: 114.17, startDate: '2023-09-16', photoCount: 118, eraTitle: '旷野远征期', note: '天星小轮横渡维多利亚港，太平山顶俯瞰璀璨万家灯火', mood: 'coast' },
      { city: '桂林市', province: '广西壮族自治区', lat: 25.27, lng: 110.29, startDate: '2023-11-18', photoCount: 96, eraTitle: '旷野远征期', note: '漓江竹筏穿行喀斯特千峰，阳朔遇龙河十里画廊', mood: 'jiangnan' },
      { city: '哈尔滨市', province: '黑龙江省', lat: 45.80, lng: 126.53, startDate: '2024-01-14', photoCount: 156, eraTitle: '旷野远征期', note: '跨越三千公里从南国飞抵零下二十五度冰雪童话世界', mood: 'alpine' },
      { city: '深圳市', province: '广东省', lat: 22.54, lng: 114.06, startDate: '2024-02-02', photoCount: 55, eraTitle: '旷野远征期', mood: 'coast' },
      { city: '成都市', province: '四川省', lat: 30.57, lng: 104.06, startDate: '2024-05-01', photoCount: 72, eraTitle: '旷野远征期', note: '时隔六年再聚蓉城，自驾318川藏南线集结出发', mood: 'ancient' },
      { city: '甘孜藏族自治州', province: '四川省', lat: 30.05, lng: 101.96, startDate: '2024-05-04', photoCount: 188, eraTitle: '旷野远征期', note: '鱼子西星空下直面贡嘎雪山金顶，海拔4200米的心跳', mood: 'alpine' },
      { city: '林芝市', province: '西藏自治区', lat: 29.65, lng: 94.36, startDate: '2024-05-08', photoCount: 145, eraTitle: '旷野远征期', note: '南迦巴瓦峰羞女峰全貌显现，雅鲁藏布大峡谷云雾奔涌', mood: 'alpine' },
      { city: '拉萨市', province: '西藏自治区', lat: 29.65, lng: 91.11, startDate: '2024-05-11', photoCount: 210, eraTitle: '旷野远征期', note: '布达拉宫广场仰望日光之城，八廓街信仰与清风交织', mood: 'alpine' },
      { city: '深圳市', province: '广东省', lat: 22.54, lng: 114.06, startDate: '2024-05-18', photoCount: 64, eraTitle: '旷野远征期', mood: 'coast' },
      { city: '乌鲁木齐市', province: '新疆维吾尔自治区', lat: 43.83, lng: 87.62, startDate: '2025-06-14', photoCount: 86, eraTitle: '旷野远征期', note: '飞越河西走廊抵达天山脚下，开启北疆夏日长卷', mood: 'alpine' },
      { city: '伊犁哈萨克自治州', province: '新疆维吾尔自治区', lat: 43.92, lng: 81.32, startDate: '2025-06-17', photoCount: 246, eraTitle: '旷野远征期', note: '赛里木湖大西洋最后一滴眼泪，那拉提立体草原骏马奔腾', mood: 'alpine' },
      { city: '阿勒泰地区', province: '新疆维吾尔自治区', lat: 47.84, lng: 88.14, startDate: '2025-06-22', photoCount: 198, eraTitle: '旷野远征期', note: '喀纳斯晨雾木屋与禾木星空，抵达祖国西北最深处的宁静', mood: 'alpine' },
      { city: '深圳市', province: '广东省', lat: 22.54, lng: 114.06, startDate: '2025-07-02', photoCount: 70, eraTitle: '旷野远征期', mood: 'coast' },
      { city: '西宁市', province: '青海省', lat: 36.62, lng: 101.78, startDate: '2026-07-18', photoCount: 74, eraTitle: '旷野远征期', note: '青甘大环线起点，盛夏油菜花海铺满门源高原', mood: 'alpine' },
      { city: '海西蒙古族藏族自治州', province: '青海省', lat: 37.38, lng: 97.37, startDate: '2026-07-21', photoCount: 162, eraTitle: '旷野远征期', note: '茶卡盐湖天空之镜与翡翠湖碧绿星罗棋布', mood: 'desert' },
      { city: '酒泉市', province: '甘肃省', lat: 39.73, lng: 98.49, startDate: '2026-07-24', photoCount: 176, eraTitle: '旷野远征期', note: '敦煌鸣沙山月牙泉大漠落日，莫高窟一眼千年飞天壁画', mood: 'desert' },
      { city: '张掖市', province: '甘肃省', lat: 38.93, lng: 100.45, startDate: '2026-07-27', photoCount: 112, eraTitle: '旷野远征期', note: '七彩丹霞雨后放晴，大地调色盘在夕阳下炽烈燃烧', mood: 'desert' },
      { city: '大连市', province: '辽宁省', lat: 38.91, lng: 121.61, startDate: '2026-09-20', photoCount: 94, eraTitle: '旷野远征期', note: '老有轨电车叮当驶过海滨坡道，渤海湾秋高气爽', mood: 'coast' },
      { city: '大理白族自治州', province: '云南省', lat: 25.60, lng: 100.27, startDate: '2026-11-15', photoCount: 138, eraTitle: '旷野远征期', note: '五年后重回洱海西岸，走过万水千山，把生活过成喜欢的模样', mood: 'jiangnan' },
    ],
  },
  {
    id: 'demo-coastal-rail',
    name: '海岸与古都 · 铁道漫游记',
    badge: '慢旅行剧本 · 2019–2026',
    title: '沿着海岸线与千年古都慢慢走',
    subtitle: '以北京与上海为双城坐标，串联一万八千公里中国海岸线与历史名城',
    stops: [
      { city: '北京市', province: '北京市', lat: 39.90, lng: 116.40, startDate: '2019-04-06', photoCount: 92, eraTitle: '北方古都纪', note: '胡同鸽哨与玉渊潭春樱，一切故事始于京城', mood: 'ancient' },
      { city: '天津市', province: '天津市', lat: 39.08, lng: 117.20, startDate: '2019-06-08', photoCount: 54, eraTitle: '北方古都纪', note: '海河晚风与五大道洋楼光影', mood: 'metropolis' },
      { city: '大同市', province: '山西省', lat: 40.08, lng: 113.30, startDate: '2019-10-02', photoCount: 108, eraTitle: '北方古都纪', note: '云冈石窟大佛慈悲凝望千年风沙', mood: 'ancient' },
      { city: '洛阳市', province: '河南省', lat: 34.62, lng: 112.45, startDate: '2020-10-04', photoCount: 96, eraTitle: '北方古都纪', note: '龙门石窟夜游灯影映伊水', mood: 'ancient' },
      { city: '北京市', province: '北京市', lat: 39.90, lng: 116.40, startDate: '2021-01-12', photoCount: 80, eraTitle: '北方古都纪', mood: 'ancient' },
      { city: '威海市', province: '山东省', lat: 37.51, lng: 122.12, startDate: '2021-07-18', photoCount: 114, eraTitle: '海岸巡礼季', note: '火炬八街尽头直通蔚蓝大海', mood: 'coast' },
      { city: '青岛市', province: '山东省', lat: 36.07, lng: 120.38, startDate: '2021-07-22', photoCount: 102, eraTitle: '海岸巡礼季', note: '八大关梧桐与栈桥海鸥齐飞', mood: 'coast' },
      { city: '上海市', province: '上海市', lat: 31.23, lng: 121.47, startDate: '2022-03-05', photoCount: 148, eraTitle: '海岸巡礼季', note: '迁居黄浦江畔，双城记翻开新页', mood: 'metropolis' },
      { city: '舟山市', province: '浙江省', lat: 29.99, lng: 122.21, startDate: '2022-08-14', photoCount: 126, eraTitle: '海岸巡礼季', note: '东极岛第一缕海上曙光与荧光海浪', mood: 'coast' },
      { city: '福州市', province: '福建省', lat: 26.07, lng: 119.30, startDate: '2023-04-29', photoCount: 84, eraTitle: '海岸巡礼季', note: '平潭岛蓝眼泪星河拍打海岸礁石', mood: 'coast' },
      { city: '泉州市', province: '福建省', lat: 24.87, lng: 118.68, startDate: '2023-05-02', photoCount: 135, eraTitle: '海岸巡礼季', note: '半城烟火半城仙，红砖古厝与东西塔暮色', mood: 'ancient' },
      { city: '厦门市', province: '福建省', lat: 24.48, lng: 118.09, startDate: '2023-05-04', photoCount: 94, eraTitle: '海岸巡礼季', note: '鼓浪屿琴声与落日海上地铁', mood: 'coast' },
      { city: '上海市', province: '上海市', lat: 31.23, lng: 121.47, startDate: '2023-09-10', photoCount: 66, eraTitle: '海岸巡礼季', mood: 'metropolis' },
      { city: '呼伦贝尔市', province: '内蒙古自治区', lat: 49.21, lng: 119.77, startDate: '2024-07-15', photoCount: 184, eraTitle: '远方风物志', note: '莫日格勒河九曲十八弯穿过无边绿野', mood: 'desert' },
      { city: '北海市', province: '广西壮族自治区', lat: 21.48, lng: 109.12, startDate: '2025-02-04', photoCount: 118, eraTitle: '远方风物志', note: '涠洲岛火山岩海岸与橘子海日落', mood: 'coast' },
      { city: '海口市', province: '海南省', lat: 20.04, lng: 110.20, startDate: '2025-02-08', photoCount: 79, eraTitle: '远方风物志', note: '轮渡横跨琼州海峡，骑楼老街南洋旧梦', mood: 'coast' },
      { city: '三亚市', province: '海南省', lat: 18.25, lng: 109.51, startDate: '2025-02-11', photoCount: 142, eraTitle: '远方风物志', note: '一路向南抵达南海天涯，海岸线拼图圆满', mood: 'coast' },
      { city: '泉州市', province: '福建省', lat: 24.87, lng: 118.68, startDate: '2026-04-05', photoCount: 108, eraTitle: '远方风物志', note: '再访刺桐古城，簪花围与人间烟火依旧', mood: 'ancient' },
    ],
  },
  {
    id: 'demo-west-expedition',
    name: '山河壮游 · 西南西北大环线',
    badge: '风光摄影剧本 · 2018–2026',
    title: '追逐雪山、荒漠与星河的八年',
    subtitle: '以成都为大本营，反复深入川西、藏地、云贵与西域天山的极限风光史诗',
    stops: [
      { city: '成都市', province: '四川省', lat: 30.57, lng: 104.06, startDate: '2018-05-01', photoCount: 90, eraTitle: '蜀地大本营', note: '安家天府之国，窗外晴日可遥望西岭千秋雪', mood: 'ancient' },
      { city: '阿坝藏族羌族自治州', province: '四川省', lat: 31.90, lng: 102.22, startDate: '2018-10-20', photoCount: 165, eraTitle: '蜀地大本营', note: '九寨沟彩林初雪，四姑娘山双桥沟秋色如油画', mood: 'alpine' },
      { city: '成都市', province: '四川省', lat: 30.57, lng: 104.06, startDate: '2019-03-01', photoCount: 55, eraTitle: '蜀地大本营', mood: 'ancient' },
      { city: '贵阳市', province: '贵州省', lat: 26.65, lng: 106.63, startDate: '2019-08-10', photoCount: 74, eraTitle: '蜀地大本营', note: '黔灵山清凉夏风与甲秀楼夜色', mood: 'forest' },
      { city: '黔东南苗族侗族自治州', province: '贵州省', lat: 26.58, lng: 107.98, startDate: '2019-08-13', photoCount: 132, eraTitle: '蜀地大本营', note: '西江千户苗寨万家灯火如星河坠落山谷', mood: 'forest' },
      { city: '昆明市', province: '云南省', lat: 25.04, lng: 102.71, startDate: '2020-12-19', photoCount: 82, eraTitle: '西南横断纪', note: '滇池红嘴鸥翔集，春城暖阳冬日如春', mood: 'jiangnan' },
      { city: '西双版纳傣族自治州', province: '云南省', lat: 22.01, lng: 100.80, startDate: '2020-12-23', photoCount: 148, eraTitle: '西南横断纪', note: '热带雨林星光夜市与澜沧江晚风', mood: 'forest' },
      { city: '甘孜藏族自治州', province: '四川省', lat: 30.05, lng: 101.96, startDate: '2021-10-16', photoCount: 215, eraTitle: '西南横断纪', note: '稻城亚丁三神山秋色，牛奶海湛蓝如梦', mood: 'alpine' },
      { city: '成都市', province: '四川省', lat: 30.57, lng: 104.06, startDate: '2022-02-01', photoCount: 60, eraTitle: '西南横断纪', mood: 'ancient' },
      { city: '银川市', province: '宁夏回族自治区', lat: 38.49, lng: 106.23, startDate: '2023-07-08', photoCount: 95, eraTitle: '西域苍穹纪', note: '贺兰山下塞上江南，腾格里沙漠66号公路', mood: 'desert' },
      { city: '喀什地区', province: '新疆维吾尔自治区', lat: 39.47, lng: 75.99, startDate: '2024-09-26', photoCount: 238, eraTitle: '西域苍穹纪', note: '喀什老城百年茶馆与帕米尔高原慕士塔格峰冰川', mood: 'desert' },
      { city: '拉萨市', province: '西藏自治区', lat: 29.65, lng: 91.11, startDate: '2025-05-15', photoCount: 192, eraTitle: '西域苍穹纪', note: '羊卓雍措绸缎蓝湖水延伸至雪山天际', mood: 'alpine' },
      { city: '日喀则市', province: '西藏自治区', lat: 29.27, lng: 88.88, startDate: '2025-05-19', photoCount: 226, eraTitle: '西域苍穹纪', note: '珠峰大本营加乌拉山口五座8000米雪峰同框日照金山', mood: 'alpine' },
      { city: '成都市', province: '四川省', lat: 30.57, lng: 104.06, startDate: '2026-10-01', photoCount: 88, eraTitle: '西域苍穹纪', note: '每次远征归来，总有一顿沸腾火锅接住满身风尘', mood: 'ancient' },
    ],
  },
  {
    id: 'demo-global-voyager',
    name: '无界星轨 · 亚欧跨洋远征志',
    badge: '全球跨国剧本 · 2018–2026',
    title: '从东海之滨走向世界尽头的极光',
    subtitle: '以上海为原点，串联京都樱花、东南亚海岛、阿尔卑斯雪峰与冰岛极光的全球人生航迹',
    stops: [
      { city: '上海市', province: '上海市', country: '中国', lat: 31.23, lng: 121.47, startDate: '2018-04-01', photoCount: 110, eraTitle: '亚洲初航纪', note: '从浦东启程，开启探索世界的第一张登机牌', mood: 'metropolis' },
      { city: '京都', province: '', country: '日本', lat: 35.01, lng: 135.77, startDate: '2018-04-08', photoCount: 168, eraTitle: '亚洲初航纪', note: '鸭川春樱吹雪与伏见稻荷千本鸟居暮色', mood: 'ancient' },
      { city: '东京', province: '', country: '日本', lat: 35.68, lng: 139.77, startDate: '2018-04-12', photoCount: 142, eraTitle: '亚洲初航纪', note: '镰仓高校前湛蓝海岸与东京塔夜色星河', mood: 'metropolis' },
      { city: '上海市', province: '上海市', country: '中国', lat: 31.23, lng: 121.47, startDate: '2018-10-01', photoCount: 64, eraTitle: '亚洲初航纪', mood: 'metropolis' },
      { city: '清迈', province: '', country: '泰国', lat: 18.79, lng: 98.99, startDate: '2019-11-12', photoCount: 152, eraTitle: '亚洲初航纪', note: '万人天灯节星河升空，泰北古城悠长慢时光', mood: 'ancient' },
      { city: '新加坡', province: '', country: '新加坡', lat: 1.35, lng: 103.82, startDate: '2020-01-22', photoCount: 126, eraTitle: '亚洲初航纪', note: '滨海湾花园擎天树夜光与赤道热带海风', mood: 'coast' },
      { city: '大理白族自治州', province: '云南省', country: '中国', lat: 25.60, lng: 100.27, startDate: '2021-05-03', photoCount: 138, eraTitle: '山海沉淀季', note: '苍山洱海云卷云舒，向内沉淀的国内慢旅时光', mood: 'jiangnan' },
      { city: '伊犁哈萨克自治州', province: '新疆维吾尔自治区', country: '中国', lat: 43.92, lng: 81.32, startDate: '2022-07-16', photoCount: 196, eraTitle: '山海沉淀季', note: '赛里木湖蔚蓝湖岸与天山夏牧场星夜', mood: 'alpine' },
      { city: '上海市', province: '上海市', country: '中国', lat: 31.23, lng: 121.47, startDate: '2023-03-10', photoCount: 72, eraTitle: '欧陆与极光纪', mood: 'metropolis' },
      { city: '巴黎', province: '', country: '法国', lat: 48.86, lng: 2.35, startDate: '2023-09-28', photoCount: 184, eraTitle: '欧陆与极光纪', note: '飞越欧亚大陆，塞纳河金色晚霞与埃菲尔铁塔整点星光', mood: 'ancient' },
      { city: '因特拉肯', province: '', country: '瑞士', lat: 46.69, lng: 7.86, startDate: '2023-10-03', photoCount: 218, eraTitle: '欧陆与极光纪', note: '少女峰齿轮火车穿破云层，格林德瓦梦幻山坡童话木屋', mood: 'alpine' },
      { city: '罗马', province: '', country: '意大利', lat: 41.90, lng: 12.50, startDate: '2023-10-08', photoCount: 162, eraTitle: '欧陆与极光纪', note: '斗兽场千年夕照与永恒之城的石板街巷', mood: 'ancient' },
      { city: '上海市', province: '上海市', country: '中国', lat: 31.23, lng: 121.47, startDate: '2024-02-01', photoCount: 58, eraTitle: '欧陆与极光纪', mood: 'metropolis' },
      { city: '悉尼', province: '', country: '澳大利亚', lat: -33.87, lng: 151.21, startDate: '2024-12-24', photoCount: 174, eraTitle: '欧陆与极光纪', note: '跨越赤道飞抵南半球盛夏，歌剧院白帆映照湛蓝港湾', mood: 'coast' },
      { city: '东京', province: '', country: '日本', lat: 35.68, lng: 139.77, startDate: '2025-11-18', photoCount: 134, eraTitle: '欧陆与极光纪', note: '七年后深秋重返东京，河口湖红叶回廊远眺富士山初雪', mood: 'alpine' },
      { city: '雷克雅未克', province: '', country: '冰岛', lat: 64.15, lng: -21.94, startDate: '2026-10-14', photoCount: 268, eraTitle: '欧陆与极光纪', note: '抵达北大西洋黑沙滩与冰河湖，在漫天绿紫极光下回望八年万里路', mood: 'alpine' },
      { city: '上海市', province: '上海市', country: '中国', lat: 31.23, lng: 121.47, startDate: '2026-10-26', photoCount: 82, eraTitle: '欧陆与极光纪', note: '万水千山走遍，灯火可亲处仍是归途', mood: 'metropolis' },
    ],
  },
]
