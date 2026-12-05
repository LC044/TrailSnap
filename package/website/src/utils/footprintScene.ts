/** Geographic math shared by the globe and its worker. All coordinates are WGS84. */
export type GeoPosition = [number, number]
export type ArcPosition = [number, number, number]

const EARTH_RADIUS_KM = 6371

export function validPosition(position: number[]): boolean {
  return Number.isFinite(position[0]) && Number.isFinite(position[1]) && Math.abs(position[0]) <= 180 && Math.abs(position[1]) <= 90
}

/** Great-circle Haversine distance in kilometers between two [lng, lat] points. */
export function haversineDistanceKm(from: GeoPosition, to: GeoPosition): number {
  if (!validPosition(from) || !validPosition(to)) return 0
  const rad = Math.PI / 180
  const dLat = (to[1] - from[1]) * rad
  const dLng = (to[0] - from[0]) * rad
  const lat1 = from[1] * rad
  const lat2 = to[1] * rad
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLng / 2) ** 2
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(a)))
}

export function formatDistanceKm(km: number): string {
  if (!Number.isFinite(km) || km <= 0) return '0 km'
  if (km < 1) return '< 1 km'
  if (km < 10000) return `${Math.round(km).toLocaleString('zh-CN')} km`
  return `${(km / 10000).toFixed(2)} 万 km`
}

export function formatCoordLabel(lat?: number | null, lng?: number | null, precision = 2): string {
  if (typeof lat !== 'number' || typeof lng !== 'number' || !Number.isFinite(lat) || !Number.isFinite(lng)) return ''
  const ns = lat >= 0 ? 'N' : 'S'
  const ew = lng >= 0 ? 'E' : 'W'
  return `${Math.abs(lat).toFixed(precision)}°${ns} · ${Math.abs(lng).toFixed(precision)}°${ew}`
}

const RAW_GPS_PATTERN = /^(?:GPS\s*位置|GPS|坐标|Location)\s*([+-]?\d+(?:\.\d+)?)\s*[,，:：/\s]\s*([+-]?\d+(?:\.\d+)?)$/i

export function isRawCoordinateName(name?: string | null): boolean {
  if (!name) return false
  return RAW_GPS_PATTERN.test(name.trim())
}

/** Clean, human-friendly display name that replaces raw 'GPS 位置 35.7,139.7' strings. */
export function displayCityName(name: string, lat?: number | null, lng?: number | null): string {
  const trimmed = (name || '').trim()
  const match = trimmed.match(RAW_GPS_PATTERN)
  if (match) {
    const parsedLat = Number(match[1])
    const parsedLng = Number(match[2])
    const coord = formatCoordLabel(
      typeof lat === 'number' && Number.isFinite(lat) ? lat : parsedLat,
      typeof lng === 'number' && Number.isFinite(lng) ? lng : parsedLng,
      1,
    )
    return coord ? `秘境坐标 · ${coord}` : '远方秘境'
  }
  return trimmed || '未命名地点'
}

/** Compact label for 3D map pins & badges so long autonomous-prefecture names never squish. */
export function shortCityName(name: string, lat?: number | null, lng?: number | null): string {
  const trimmed = (name || '').trim()
  const match = trimmed.match(RAW_GPS_PATTERN)
  if (match) {
    const parsedLat = Number(match[1])
    const parsedLng = Number(match[2])
    return formatCoordLabel(
      typeof lat === 'number' && Number.isFinite(lat) ? lat : parsedLat,
      typeof lng === 'number' && Number.isFinite(lng) ? lng : parsedLng,
      1,
    ) || '秘境坐标'
  }
  let compact = trimmed
    .replace(/特别行政区$/, '')
    .replace(/(?:维吾尔|壮族|回族|藏族)?自治区$/, '')
    .replace(/(?:蒙古族藏族|藏族羌族|土家族苗族|哈尼族彝族|傣族景颇族|白族|傣族|彝族|壮族苗族|苗族侗族|布依族苗族|回族|蒙古|藏族|朝鲜族|傈僳族|柯尔克孜|哈萨克)?自治州$/, '州')
    .replace(/自治县$/, '县')
  if (compact.length > 7) compact = `${compact.slice(0, 6)}…`
  return compact || '秘境'
}

export function compactCount(value?: number | null): string {
  const n = value || 0
  if (n >= 10000) return `${(n / 10000).toFixed(1).replace(/\.0$/, '')}w`
  if (n >= 1000) return `${(n / 1000).toFixed(1).replace(/\.0$/, '')}k`
  return String(n)
}

/** Great-circle interpolation follows the short path across the date line. */
export function arcCoordinates(from: GeoPosition, to: GeoPosition, raised = true): ArcPosition[] {
  if (!validPosition(from) || !validPosition(to)) return []
  if (!raised) {
    // Cesium's 2D projection needs points on the map plane. A raised
    // great-circle path can project far away during scene/year changes.
    const deltaLng = ((to[0] - from[0] + 540) % 360) - 180
    const deltaLat = to[1] - from[1]
    const segments = Math.max(20, Math.min(96, Math.ceil(Math.hypot(deltaLng, deltaLat) * 2)))
    return Array.from({ length: segments + 1 }, (_, i) => {
      const t = i / segments
      return [from[0] + deltaLng * t, from[1] + deltaLat * t, 0]
    }) as ArcPosition[]
  }
  const rad = Math.PI / 180
  const vector = ([lng, lat]: GeoPosition) => [Math.cos(lat * rad) * Math.cos(lng * rad), Math.cos(lat * rad) * Math.sin(lng * rad), Math.sin(lat * rad)]
  const a = vector(from)
  const b = vector(to)
  const angle = Math.acos(Math.max(-1, Math.min(1, a.reduce((sum, value, i) => sum + value * b[i], 0))))
  if (angle < 0.000001) return [[...from, 2000], [...to, 2000]]
  // Select a stable tangent even for antipodal cities, where ordinary slerp divides by zero.
  let tangent = b.map((value, i) => value - a[i] * Math.cos(angle))
  let length = Math.hypot(...tangent)
  if (length < 0.000001) {
    const axis = Math.abs(a[2]) < 0.9 ? [0, 0, 1] : [0, 1, 0]
    tangent = [a[1] * axis[2] - a[2] * axis[1], a[2] * axis[0] - a[0] * axis[2], a[0] * axis[1] - a[1] * axis[0]]
    length = Math.hypot(...tangent)
  }
  tangent = tangent.map(value => value / length)
  const segments = Math.max(20, Math.min(96, Math.ceil(angle * 60)))
  const altitude = raised ? Math.min(1500000, Math.max(20000, angle * 6371000 * 0.16)) : 0
  return Array.from({ length: segments + 1 }, (_, i) => {
    if (i === 0) return [...from, raised ? 2500 : 0]
    if (i === segments) return [...to, raised ? 2500 : 0]
    const t = i / segments
    const p = a.map((value, k) => value * Math.cos(angle * t) + tangent[k] * Math.sin(angle * t))
    return [Math.atan2(p[1], p[0]) / rad, Math.atan2(p[2], Math.hypot(p[0], p[1])) / rad, 2500 + Math.sin(t * Math.PI) * altitude]
  }) as ArcPosition[]
}

/** Radial simplification preserves ring endpoints and caps expensive GPU geometry. */
export function simplifyRing(points: number[][], tolerance = 0.035): GeoPosition[] {
  const valid = points.filter(validPosition)
  if (valid.length < 3) return []
  const result: GeoPosition[] = [[valid[0][0], valid[0][1]]]
  let previous = valid[0]
  for (let i = 1; i < valid.length - 1; i++) {
    const point = valid[i]
    if (Math.hypot(point[0] - previous[0], point[1] - previous[1]) >= tolerance) {
      result.push([point[0], point[1]])
      previous = point
    }
  }
  result.push([valid[valid.length - 1][0], valid[valid.length - 1][1]])
  return result.length >= 3 ? result : []
}

export interface BoundaryLine { name: string; positions: GeoPosition[] }

export function boundaryLines(geojson: any): BoundaryLine[] {
  const lines: BoundaryLine[] = []
  for (const feature of geojson?.features || []) {
    const geometry = feature.geometry
    const polygons = geometry?.type === 'Polygon' ? [geometry.coordinates] : geometry?.type === 'MultiPolygon' ? geometry.coordinates : []
    for (const polygon of polygons) {
      for (const ring of polygon) {
        const positions = simplifyRing(ring)
        if (positions.length) lines.push({ name: feature.properties?.name || '', positions })
      }
    }
  }
  return lines
}
