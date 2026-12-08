<template>
  <div class="footprint-globe" data-testid="footprint-globe" :data-ready="isReady" :data-mode="mode">
    <div ref="container" class="globe-canvas" aria-label="可拖动和缩放的足迹地图" />
    <div class="cosmic-vignette" aria-hidden="true" />
    <Transition name="globe-fade">
      <div v-if="!isReady && !failure" class="globe-loading" role="status">
        <div class="orbital-loader">
          <span class="ring ring-outer" />
          <span class="ring ring-inner" />
          <span class="core-star" />
        </div>
        <p class="loading-title">ORBITAL ATLAS</p>
        <span class="loading-sub">正在点亮你的星轨与山海坐标…</span>
      </div>
    </Transition>
    <div v-if="failure" class="globe-failure" role="alert">
      <i class="mgc_earth_line text-4xl" aria-hidden="true" />
      <p>{{ failure }}</p>
      <span>已自动降级为星图兼容模式，城市列表与照片仍可完整浏览</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type * as Cesium from 'cesium'
import 'cesium/Build/Cesium/Widgets/widgets.css'
import { settingsApi } from '@/api/settings'
import { toServerUrl } from '@/config/server'
import { tileTemplates } from '@/utils/map/providerUrls'
import { injectTheme } from '@/composables/useTheme'
import { thumbnailUrl } from '@/utils/mediaUrl'
import {
  arcCoordinates,
  boundaryLines,
  compactCount,
  shortCityName,
  validPosition,
  type ArcPosition,
  type BoundaryLine,
} from '@/utils/footprintScene'
import type { FootprintCity, FootprintRoute } from '@/types/footprint'

export interface GlobeHoverPayload {
  id: string
  x: number
  y: number
}

const imageryError = ref<string | null>(null)
const props = withDefaults(defineProps<{
  cities: FootprintCity[]
  routes: FootprintRoute[]
  year: number | null
  mode: '2d' | '3d' | 'globe'
  layers: { photos: boolean; routes: boolean; heatmap: boolean; boundaries: boolean; terrain: boolean }
  selectedCityId: string | null
  activeRouteIndex: number
  playing: boolean
  rotating: boolean
  playbackSpeed?: number
  cameraFollow?: boolean
  drawerOpen?: boolean
}>(), {
  cities: () => [],
  routes: () => [],
  playbackSpeed: 1,
  cameraFollow: true,
  drawerOpen: true,
})

const emit = defineEmits<{
  'select-city': [id: string]
  'hover-city': [payload: GlobeHoverPayload | null]
  'user-interact': []
  'imagery-fallback': [active: boolean]
  ready: []
  error: [message: string]
  status: [message: string]
  'view-change': [bbox: string | null]
}>()

const container = ref<HTMLElement>()
const isReady = ref(false)
const failure = ref('')
const { currentTheme } = injectTheme()
let C: typeof import('@/utils/cesiumRuntime')
let viewer: Cesium.Viewer | undefined
let citySource: Cesium.CustomDataSource
let photoSource: Cesium.CustomDataSource
let routeSource: Cesium.CustomDataSource
let heatSource: Cesium.CustomDataSource
let borderSource: Cesium.CustomDataSource
let handler: Cesium.ScreenSpaceEventHandler | undefined
let resizeObserver: ResizeObserver | undefined
let worker: Worker | undefined
let disposed = false
let hidden = document.hidden
let routeGeneration = 0
let photoGeneration = 0
let borderGeneration = 0
let terrainGeneration = 0
let frame = 0
let previousFrame = 0
let animationProgress = 0
let cachedBorders: BoundaryLine[] | undefined
let terrain: Cesium.ArcGISTiledElevationTerrainProvider | undefined
let activeTrail: Cesium.Entity | undefined
let activeDot: Cesium.Entity | undefined
let routePaths: Cesium.Cartesian3[][] = []
let lastFramedYear = props.year
let resizeTimer: ReturnType<typeof setTimeout> | undefined
let refreshTimer: ReturnType<typeof setTimeout> | undefined
let borderController: AbortController | undefined
let globeWheelListener: ((event: WheelEvent) => void) | undefined
let pointerDragging = false
let hoverRaf = 0
let orbitHeading = 0
const imageCache = new Map<string, HTMLCanvasElement>()
const clusterCache = new Map<string, HTMLCanvasElement>()
const pendingJobs = new Map<number, { resolve: (value: any) => void; reject: (error: Error) => void }>()
const cleanup: Array<() => void> = []
let nextJobId = 0
const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')

function requestRender() { if (viewer && !viewer.isDestroyed()) viewer.scene.requestRender() }
function primary(alpha = 1) { return C.Color.fromCssColorString(currentTheme.value.primary).withAlpha(alpha) }
function gold(alpha = 1) { return C.Color.fromCssColorString('#ffd280').withAlpha(alpha) }
function isMobile() { return !!container.value && container.value.clientWidth < 768 }
function geographicPosition(city: FootprintCity, height = 1800) { return C.Cartesian3.fromDegrees(city.lng, city.lat, height) }

function syncRenderQuality() {
  if (!viewer || viewer.isDestroyed()) return
  viewer.resolutionScale = Math.min(window.devicePixelRatio || 1, 2)
  viewer.scene.globe.maximumScreenSpaceError = isMobile() ? 2.4 : 1.8
}

async function processCoordinates(kind: 'routes' | 'boundaries', payload: any): Promise<any> {
  if (!worker) return kind === 'boundaries' ? boundaryLines(payload) : payload.routes.map((r: FootprintRoute) => arcCoordinates(r.from, r.to, payload.raised))
  const id = ++nextJobId
  return new Promise((resolve, reject) => {
    pendingJobs.set(id, { resolve, reject })
    worker!.postMessage({ id, kind, payload: JSON.parse(JSON.stringify(payload)) })
  }).catch(() => kind === 'boundaries' ? boundaryLines(payload) : payload.routes.map((r: FootprintRoute) => arcCoordinates(r.from, r.to, payload.raised)))
}

function beaconCanvas(color: string, selected = false, heat = false): HTMLCanvasElement {
  const size = 112
  const center = size / 2
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = size
  const ctx = canvas.getContext('2d')!

  if (heat) {
    const gradient = ctx.createRadialGradient(center, center, 0, center, center, center)
    gradient.addColorStop(0, 'rgba(255, 232, 163, 0.96)')
    gradient.addColorStop(0.24, color)
    gradient.addColorStop(0.62, `${color}66`)
    gradient.addColorStop(1, `${color}00`)
    ctx.fillStyle = gradient
    ctx.fillRect(0, 0, size, size)
    return canvas
  }

  // Soft outer aura
  const aura = ctx.createRadialGradient(center, center, 2, center, center, selected ? 52 : 40)
  aura.addColorStop(0, selected ? 'rgba(255, 235, 190, 0.95)' : '#ffffff')
  aura.addColorStop(0.18, color)
  aura.addColorStop(0.48, `${color}55`)
  aura.addColorStop(1, `${color}00`)
  ctx.fillStyle = aura
  ctx.beginPath()
  ctx.arc(center, center, selected ? 52 : 40, 0, Math.PI * 2)
  ctx.fill()

  // Crisp orbital ring for selected or prominent marker
  ctx.strokeStyle = selected ? 'rgba(255, 214, 138, 0.92)' : 'rgba(255, 255, 255, 0.45)'
  ctx.lineWidth = selected ? 2.6 : 1.4
  ctx.beginPath()
  ctx.arc(center, center, selected ? 24 : 13, 0, Math.PI * 2)
  ctx.stroke()

  if (selected) {
    ctx.setLineDash([5, 5])
    ctx.strokeStyle = 'rgba(255, 214, 138, 0.48)'
    ctx.lineWidth = 1.5
    ctx.beginPath()
    ctx.arc(center, center, 34, 0, Math.PI * 2)
    ctx.stroke()
    ctx.setLineDash([])
  }

  // Luminous pearl core
  ctx.fillStyle = '#ffffff'
  ctx.beginPath()
  ctx.arc(center, center, selected ? 6.5 : 4.5, 0, Math.PI * 2)
  ctx.fill()
  return canvas
}

/** Procedural high-DPI circular orbital cluster badge replacing flat default labels. */
function clusterBadgeCanvas(count: number): HTMLCanvasElement {
  const accent = currentTheme.value.primary
  const key = `${count}:${accent}`
  if (clusterCache.has(key)) return clusterCache.get(key)!

  const size = 144
  const c = size / 2
  const radius = count >= 25 ? 48 : count >= 10 ? 44 : 40
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = size
  const ctx = canvas.getContext('2d')!

  // Ambient glow
  const glow = ctx.createRadialGradient(c, c, radius * 0.35, c, c, c)
  glow.addColorStop(0, `${accent}55`)
  glow.addColorStop(0.65, `${accent}22`)
  glow.addColorStop(1, `${accent}00`)
  ctx.fillStyle = glow
  ctx.beginPath()
  ctx.arc(c, c, c, 0, Math.PI * 2)
  ctx.fill()

  // Segmented outer orbital ring
  ctx.save()
  ctx.strokeStyle = 'rgba(255, 214, 138, 0.58)'
  ctx.lineWidth = 2
  ctx.lineCap = 'round'
  for (let i = 0; i < 3; i++) {
    const start = (i * Math.PI * 2) / 3 + 0.22
    ctx.beginPath()
    ctx.arc(c, c, radius + 7, start, start + 1.35)
    ctx.stroke()
  }
  ctx.restore()

  // Frosted obsidian disc
  const discGrad = ctx.createLinearGradient(c, c - radius, c, c + radius)
  discGrad.addColorStop(0, 'rgba(15, 28, 48, 0.95)')
  discGrad.addColorStop(1, 'rgba(5, 11, 22, 0.96)')
  ctx.fillStyle = discGrad
  ctx.shadowColor = 'rgba(0, 0, 0, 0.55)'
  ctx.shadowBlur = 14
  ctx.shadowOffsetY = 5
  ctx.beginPath()
  ctx.arc(c, c, radius, 0, Math.PI * 2)
  ctx.fill()
  ctx.shadowColor = 'transparent'

  // Specular rim
  const rim = ctx.createLinearGradient(c - radius, c - radius, c + radius, c + radius)
  rim.addColorStop(0, 'rgba(255, 220, 155, 0.9)')
  rim.addColorStop(0.5, accent)
  rim.addColorStop(1, 'rgba(255, 255, 255, 0.28)')
  ctx.strokeStyle = rim
  ctx.lineWidth = 2.6
  ctx.beginPath()
  ctx.arc(c, c, radius - 1, 0, Math.PI * 2)
  ctx.stroke()

  // Count typography
  ctx.fillStyle = '#ffffff'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.font = `700 ${count >= 100 ? 27 : 31}px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif`
  ctx.fillText(String(count), c, c - 7)

  ctx.fillStyle = 'rgba(226, 232, 240, 0.78)'
  ctx.font = '500 15px -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif'
  ctx.fillText('座城', c, c + 19)

  if (clusterCache.size >= 48) clusterCache.delete(clusterCache.keys().next().value!)
  clusterCache.set(key, canvas)
  return canvas
}

function renderCities() {
  if (!viewer) return
  citySource.entities.suspendEvents()
  citySource.entities.removeAll()
  const glow = beaconCanvas(currentTheme.value.primary, false)
  const selectedGlow = beaconCanvas('#ffd280', true)
  const visibleCities = props.cities.filter(city => validPosition([city.lng, city.lat]))
  for (const city of visibleCities) {
    const selected = city.id === props.selectedCityId
    const labelText = shortCityName(city.name, city.lat, city.lng)
    citySource.entities.add({
      id: `city:${city.id}`,
      name: city.name,
      position: geographicPosition(city),
      billboard: {
        image: selected ? selectedGlow : glow,
        width: selected ? 54 : 32,
        height: selected ? 54 : 32,
        scaleByDistance: new C.NearFarScalar(300000, 1.12, 18000000, 0.68),
        disableDepthTestDistance: Number.POSITIVE_INFINITY,
      },
      label: {
        text: labelText,
        font: `${selected ? '600' : '500'} ${isMobile() ? 11 : 12.5}px -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif`,
        fillColor: selected ? gold() : C.Color.fromCssColorString('#f1f5f9'),
        outlineColor: C.Color.fromCssColorString('#040b16'),
        outlineWidth: 3.5,
        style: C.LabelStyle.FILL_AND_OUTLINE,
        pixelOffset: new C.Cartesian2(0, selected ? 24 : 18),
        distanceDisplayCondition: new C.DistanceDisplayCondition(0, selected ? 50000000 : 13500000),
        disableDepthTestDistance: Number.POSITIVE_INFINITY,
      },
    })
  }
  citySource.entities.resumeEvents()
  renderHeatmap()
  void renderPhotos()
  requestRender()
}

function renderHeatmap() {
  if (!viewer) return
  heatSource.entities.removeAll()
  heatSource.show = props.layers.heatmap
  if (!props.layers.heatmap) return
  const max = Math.max(1, ...props.cities.map(city => city.photo_count))
  const texture = beaconCanvas('#ff9b45', false, true)
  for (const city of props.cities) {
    if (!validPosition([city.lng, city.lat])) continue
    const weight = Math.log(1 + city.photo_count) / Math.log(1 + max)
    heatSource.entities.add({
      id: `heat:${city.id}`,
      position: geographicPosition(city, 1000),
      ellipse: {
        semiMajorAxis: 24000 + weight * 145000,
        semiMinorAxis: 24000 + weight * 145000,
        height: 1200,
        material: new C.ImageMaterialProperty({ image: texture, transparent: true, color: C.Color.WHITE.withAlpha(0.62) }),
      },
    })
  }
  requestRender()
}

/** Tactile floating Polaroid memory card with count pill & luminous stem. */
async function photoCard(city: FootprintCity, selected: boolean): Promise<HTMLCanvasElement | null> {
  if (!city.cover_id) return null
  const label = shortCityName(city.name, city.lat, city.lng)
  const countText = compactCount(city.photo_count)
  const key = `v2:${city.cover_id}:${label}:${countText}:${selected ? 'sel' : 'std'}:${currentTheme.value.primary}`
  if (imageCache.has(key)) return imageCache.get(key)!

  const image = new Image()
  image.crossOrigin = 'anonymous'
  const loaded = await new Promise<boolean>(resolve => {
    const timeout = window.setTimeout(() => { image.onload = image.onerror = null; image.src = ''; resolve(false) }, 8000)
    image.onload = () => { window.clearTimeout(timeout); resolve(true) }
    image.onerror = () => { window.clearTimeout(timeout); resolve(false) }
    image.src = thumbnailUrl(city.cover_id!)
  })
  if (!loaded || disposed) return null

  const W = 208
  const H = 264
  const cardX = 16
  const cardY = 12
  const cardW = 176
  const cardH = 206
  const radius = 22

  const canvas = document.createElement('canvas')
  canvas.width = W
  canvas.height = H
  const ctx = canvas.getContext('2d')!

  // Luminous stem + anchor pearl connecting floating card to Earth
  const stemColor = selected ? '#ffd280' : currentTheme.value.primary
  const stemGrad = ctx.createLinearGradient(W / 2, cardY + cardH, W / 2, H - 8)
  stemGrad.addColorStop(0, selected ? 'rgba(255, 210, 128, 0.95)' : 'rgba(255, 255, 255, 0.82)')
  stemGrad.addColorStop(1, `${stemColor}33`)
  ctx.strokeStyle = stemGrad
  ctx.lineWidth = selected ? 3.5 : 2.5
  ctx.beginPath()
  ctx.moveTo(W / 2, cardY + cardH - 2)
  ctx.lineTo(W / 2, H - 10)
  ctx.stroke()

  ctx.fillStyle = stemColor
  ctx.beginPath()
  ctx.arc(W / 2, H - 9, selected ? 5.5 : 4, 0, Math.PI * 2)
  ctx.fill()

  // Floating card shadow
  ctx.save()
  ctx.shadowColor = selected ? 'rgba(255, 205, 112, 0.42)' : 'rgba(2, 6, 18, 0.72)'
  ctx.shadowBlur = selected ? 22 : 16
  ctx.shadowOffsetY = 7
  const bodyGrad = ctx.createLinearGradient(cardX, cardY, cardX, cardY + cardH)
  bodyGrad.addColorStop(0, selected ? 'rgba(24, 32, 48, 0.98)' : 'rgba(11, 20, 35, 0.95)')
  bodyGrad.addColorStop(1, 'rgba(6, 12, 24, 0.97)')
  ctx.fillStyle = bodyGrad
  ctx.beginPath()
  ctx.roundRect(cardX, cardY, cardW, cardH, radius)
  ctx.fill()
  ctx.restore()

  // Photo frame crop
  const imgX = cardX + 8
  const imgY = cardY + 8
  const imgW = cardW - 16
  const imgH = 144
  ctx.save()
  ctx.beginPath()
  ctx.roundRect(imgX, imgY, imgW, imgH, 15)
  ctx.clip()
  ctx.fillStyle = '#091526'
  ctx.fillRect(imgX, imgY, imgW, imgH)
  const scale = Math.max(imgW / image.width, imgH / image.height)
  const drawW = image.width * scale
  const drawH = image.height * scale
  ctx.drawImage(image, imgX + (imgW - drawW) / 2, imgY + (imgH - drawH) / 2, drawW, drawH)

  // Subtle bottom film vignette inside image
  const imgVignette = ctx.createLinearGradient(0, imgY + imgH * 0.55, 0, imgY + imgH)
  imgVignette.addColorStop(0, 'rgba(4, 10, 20, 0)')
  imgVignette.addColorStop(1, 'rgba(4, 10, 20, 0.52)')
  ctx.fillStyle = imgVignette
  ctx.fillRect(imgX, imgY, imgW, imgH)
  ctx.restore()

  // Top-right photo count pill badge
  ctx.font = '600 17px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
  const pillTextW = ctx.measureText(countText).width
  const pillW = Math.max(44, pillTextW + 22)
  const pillH = 26
  const pillX = imgX + imgW - pillW - 7
  const pillY = imgY + 7
  ctx.fillStyle = 'rgba(5, 11, 22, 0.78)'
  ctx.beginPath()
  ctx.roundRect(pillX, pillY, pillW, pillH, 13)
  ctx.fill()
  ctx.strokeStyle = selected ? 'rgba(255, 210, 128, 0.7)' : 'rgba(255, 255, 255, 0.22)'
  ctx.lineWidth = 1.2
  ctx.stroke()

  ctx.fillStyle = selected ? '#ffd894' : '#f8fafc'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(countText, pillX + pillW / 2, pillY + pillH / 2 + 0.5)

  // Polaroid bottom caption
  ctx.fillStyle = selected ? '#ffe2a8' : '#f1f5f9'
  ctx.font = '600 22px -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(label, W / 2, cardY + cardH - 26)

  // Card border rim
  const borderGrad = ctx.createLinearGradient(cardX, cardY, cardX + cardW, cardY + cardH)
  if (selected) {
    borderGrad.addColorStop(0, '#ffe4ad')
    borderGrad.addColorStop(0.5, '#f5b95f')
    borderGrad.addColorStop(1, 'rgba(255, 210, 128, 0.55)')
  } else {
    borderGrad.addColorStop(0, 'rgba(255, 255, 255, 0.42)')
    borderGrad.addColorStop(0.5, `${currentTheme.value.primary}aa`)
    borderGrad.addColorStop(1, 'rgba(255, 255, 255, 0.16)')
  }
  ctx.strokeStyle = borderGrad
  ctx.lineWidth = selected ? 3.2 : 2
  ctx.beginPath()
  ctx.roundRect(cardX, cardY, cardW, cardH, radius)
  ctx.stroke()

  if (imageCache.size >= 40) imageCache.delete(imageCache.keys().next().value!)
  imageCache.set(key, canvas)
  return canvas
}

async function renderPhotos() {
  if (!viewer) return
  const generation = ++photoGeneration
  photoSource.entities.removeAll()
  photoSource.show = props.layers.photos
  if (!props.layers.photos) return
  const candidates = props.cities.filter(city => city.cover_id && validPosition([city.lng, city.lat]))
    .sort((a, b) => Number(b.id === props.selectedCityId) - Number(a.id === props.selectedCityId) || b.photo_count - a.photo_count)

  const positions: Cesium.Cartesian2[] = []
  const chosen: FootprintCity[] = []
  const minSpacing = isMobile() ? 88 : 98
  const maxCards = isMobile() ? 5 : 10
  for (const city of candidates) {
    const world = geographicPosition(city)
    if (viewer.scene.mode === C.SceneMode.SCENE3D && !new C.Occluder(new C.BoundingSphere(C.Cartesian3.ZERO, C.Ellipsoid.WGS84.minimumRadius), viewer.camera.positionWC).isPointVisible(world)) continue
    const point = C.SceneTransforms.worldToWindowCoordinates(viewer.scene, world)
    if (!point || point.x < 16 || point.y < 76 || point.x > viewer.canvas.clientWidth - 16 || point.y > viewer.canvas.clientHeight - 24) continue
    if (city.id !== props.selectedCityId && positions.some(other => C.Cartesian2.distance(point, other) < minSpacing)) continue
    positions.push(point)
    chosen.push(city)
    if (chosen.length >= maxCards) break
  }

  for (let i = 0; i < chosen.length; i += 3) {
    await Promise.all(chosen.slice(i, i + 3).map(async city => {
      const selected = city.id === props.selectedCityId
      const image = await photoCard(city, selected)
      if (!image || disposed || !viewer || generation !== photoGeneration) return
      const width = isMobile() ? (selected ? 66 : 56) : (selected ? 84 : 70)
      const height = Math.round(width * (264 / 208))
      photoSource.entities.add({
        id: `photo:${city.id}`,
        position: geographicPosition(city, 2000),
        billboard: {
          image,
          width,
          height,
          verticalOrigin: C.VerticalOrigin.BOTTOM,
          pixelOffset: new C.Cartesian2(0, -6),
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
          scaleByDistance: new C.NearFarScalar(220000, 1.08, 20000000, 0.82),
        },
      })
      requestRender()
    }))
    if (disposed || generation !== photoGeneration) return
  }
}

async function renderRoutes() {
  if (!viewer) return
  const generation = ++routeGeneration
  const routes = props.routes.slice(0, 800)
  routeSource.entities.removeAll()
  routeSource.show = props.layers.routes
  activeTrail = activeDot = undefined
  routePaths = []
  requestRender()

  const raised = props.mode !== '2d'
  const coordinates: ArcPosition[][] = routes.length <= 200
    ? routes.map(route => arcCoordinates(route.from, route.to, raised))
    : await processCoordinates('routes', { routes, raised }).catch(() => [])
  if (disposed || !viewer || generation !== routeGeneration) return

  routeSource.entities.suspendEvents()
  routePaths = coordinates.map(arc => arc.map(point => C.Cartesian3.fromDegrees(...point)))
  routes.forEach((route, index) => {
    if (!routePaths[index]?.length) return
    routeSource.entities.add({
      id: `route:${index}`,
      name: `${route.from_name} → ${route.to_name}`,
      polyline: {
        positions: routePaths[index],
        width: 2.2,
        arcType: C.ArcType.NONE,
        material: new C.PolylineGlowMaterialProperty({ glowPower: 0.18, taperPower: 0.45, color: gold(0.72) }),
        depthFailMaterial: props.mode === '2d' ? undefined : new C.PolylineGlowMaterialProperty({ glowPower: 0.1, color: gold(0.2) }),
      },
    })
  })
  activeDot = routeSource.entities.add({
    id: 'route-progress',
    show: false,
    point: {
      pixelSize: 9,
      color: C.Color.WHITE,
      outlineColor: gold(0.95),
      outlineWidth: 5,
      disableDepthTestDistance: Number.POSITIVE_INFINITY,
    },
  })
  activeTrail = routeSource.entities.add({
    id: 'route-trail',
    show: false,
    polyline: {
      positions: [],
      width: 5,
      arcType: C.ArcType.NONE,
      material: new C.PolylineGlowMaterialProperty({ color: C.Color.fromCssColorString('#ffe39f'), glowPower: 0.32, taperPower: 0.65 }),
    },
  })
  routeSource.entities.resumeEvents()
  updateRouteSelection()
  requestRender()
}

function frameRouteAt(index: number, duration = 1.05) {
  if (!viewer) return
  const path = routePaths[index]
  if (!path?.length) return
  const sphere = C.BoundingSphere.fromPoints(path)
  viewer.camera.flyToBoundingSphere(sphere, {
    duration: prefersReducedMotion.matches ? 0 : duration,
    offset: new C.HeadingPitchRange(
      0,
      props.mode === '2d' ? -Math.PI / 2 : C.Math.toRadians(-50),
      Math.max(420000, sphere.radius * 3.8),
    ),
  })
  requestRender()
}

function updateRouteSelection() {
  if (!viewer) return
  animationProgress = 0
  routeSource.entities.values.forEach(entity => {
    if (!entity.id.startsWith('route:')) return
    const index = Number(entity.id.slice(6))
    const allVisible = props.activeRouteIndex < 0
    const isCurrent = index === props.activeRouteIndex
    const isPast = !allVisible && index < props.activeRouteIndex
    if (entity.polyline) {
      entity.polyline.width = new C.ConstantProperty(isCurrent ? 3.4 : allVisible ? 2.1 : isPast ? 1.7 : 1.0)
      entity.polyline.material = new C.PolylineGlowMaterialProperty({
        glowPower: isCurrent ? 0.28 : allVisible ? 0.18 : 0.1,
        color: isCurrent ? C.Color.fromCssColorString('#ffe29a').withAlpha(0.96) : gold(allVisible ? 0.72 : isPast ? 0.42 : 0.14),
      })
    }
  })
  const path = routePaths[props.activeRouteIndex]
  if (activeDot) {
    activeDot.show = !!path?.length && (props.playing || props.activeRouteIndex >= 0)
    if (path?.length) activeDot.position = new C.ConstantPositionProperty(path[props.playing ? 0 : path.length - 1])
  }
  if (activeTrail) activeTrail.show = false
  if (path?.length && props.cameraFollow && (props.playing || props.activeRouteIndex >= 0)) {
    const flightDuration = props.playing ? Math.min(1.15, 2.2 / Math.max(1, props.playbackSpeed || 1)) : 0.95
    frameRouteAt(props.activeRouteIndex, flightDuration)
  }
  syncAnimation()
  requestRender()
}

async function loadBoundaries() {
  if (!viewer) return
  const generation = ++borderGeneration
  borderSource.show = props.layers.boundaries
  if (!props.layers.boundaries) return
  try {
    if (!cachedBorders) {
      borderController?.abort()
      borderController = new AbortController()
      const response = await fetch(toServerUrl('/api/medias/geojson?level=province'), { signal: borderController.signal, cache: 'force-cache' })
      if (!response.ok) throw new Error('省界数据暂不可用')
      cachedBorders = await processCoordinates('boundaries', await response.json())
    }
    if (disposed || !viewer || generation !== borderGeneration) return
    borderSource.entities.suspendEvents()
    borderSource.entities.removeAll()
    for (const border of cachedBorders || []) {
      borderSource.entities.add({
        name: border.name,
        polyline: {
          positions: C.Cartesian3.fromDegreesArrayHeights(border.positions.flatMap(([lng, lat]) => [lng, lat, 1400])),
          width: 1.4,
          material: new C.PolylineGlowMaterialProperty({ color: primary(0.68), glowPower: 0.16 }),
          depthFailMaterial: new C.PolylineGlowMaterialProperty({ color: primary(0.16), glowPower: 0.08 }),
        },
      })
    }
    borderSource.entities.resumeEvents()
    requestRender()
  } catch (error) {
    if (!disposed && (error as Error).name !== 'AbortError') emit('status', '省界数据暂不可用，城市和照片仍可浏览')
  }
}

async function setTerrain() {
  if (!viewer) return
  const generation = ++terrainGeneration
  if (!props.layers.terrain || props.mode === '2d') {
    viewer.terrainProvider = new C.EllipsoidTerrainProvider()
    requestRender()
    return
  }
  try {
    if (!terrain) {
      emit('status', '正在加载全球三维山川高程…')
      terrain = await C.ArcGISTiledElevationTerrainProvider.fromUrl('https://elevation3d.arcgis.com/arcgis/rest/services/WorldElevation3D/Terrain3D/ImageServer')
    }
    if (disposed || !viewer || generation !== terrainGeneration) return
    viewer.terrainProvider = terrain
    viewer.scene.verticalExaggeration = 1.6
    emit('status', '三维山川地形已开启')
    requestRender()
  } catch {
    if (!disposed && viewer && generation === terrainGeneration) {
      viewer.terrainProvider = new C.EllipsoidTerrainProvider()
      emit('status', '地形服务暂不可用，已保持球面星图')
    }
  }
}

/** Globe imagery of the selected map provider, always through the Server proxy. */
function globeImagery(runtime: any): { template: string, credit: string, status: string } | null {
  const accessToken = runtime?.access_token
  if (!accessToken) return null
  if (runtime.provider === 'tianditu') {
    return {
      template: toServerUrl(`/api/system/map-proxy/${encodeURIComponent(accessToken)}/t0.tianditu.gov.cn/DataServer?T=img_w&x={x}&y={y}&l={z}`),
      credit: '影像 © 天地图',
      status: '天地图高清卫星影像 · WGS84 星轨坐标',
    }
  }
  if (runtime.provider === 'maptiler') {
    return {
      template: tileTemplates({ provider: 'maptiler', accessToken }).satellite!,
      credit: '影像 © MapTiler © OpenStreetMap contributors',
      status: 'MapTiler 卫星影像 · WGS84 星轨坐标',
    }
  }
  if (runtime.provider === 'osm') {
    return {
      template: tileTemplates({ provider: 'osm', accessToken }).streets,
      credit: '© OpenStreetMap contributors',
      status: 'OpenStreetMap 地图 · WGS84 星轨坐标',
    }
  }
  return null
}

async function loadImagery() {
  if (!viewer) return
  const fallback = new C.UrlTemplateImageryProvider({
    url: '/cesium/Assets/Textures/NaturalEarthII/{z}/{x}/{reverseY}.jpg',
    tilingScheme: new C.GeographicTilingScheme(),
    maximumLevel: 2,
    credit: new C.Credit('Natural Earth', true),
  })
  const localLayer = viewer.imageryLayers.addImageryProvider(fallback)
  localLayer.brightness = 0.78
  localLayer.contrast = 1.08
  localLayer.saturation = 0.76
  requestRender()
  try {
    const runtime = await settingsApi.getMapRuntime()
    if (disposed || !viewer) return
    const imagery = globeImagery(runtime)
    if (!imagery) throw Object.assign(new Error('没有卫星影像配置'), { code: 'MAP_KEY_MISSING' })
    const template = imagery.template
    // Probe once before Cesium fans out tile requests. A configured key can
    // still be temporarily unreachable; in that case Natural Earth remains
    // visible without flooding the console and proxy with failed requests.
    const probeUrl = template.replace('{x}', '3').replace('{y}', '1').replace('{z}', '2')
    const probe = await fetch(probeUrl, { signal: AbortSignal.timeout(5000) })
    if (!probe.ok) throw new Error('卫星影像服务不可用')
    const satellite = new C.UrlTemplateImageryProvider({
      url: template,
      tilingScheme: new C.WebMercatorTilingScheme(),
      minimumLevel: 1,
      maximumLevel: 18,
      credit: new C.Credit(imagery.credit, true),
    })
    const layer = viewer.imageryLayers.addImageryProvider(satellite)
    layer.brightness = 0.72
    layer.contrast = 1.16
    layer.saturation = 0.72
    layer.gamma = 0.92
    let failures = 0
    cleanup.push(satellite.errorEvent.addEventListener(() => {
      if (++failures === 8 && !disposed && viewer) {
        layer.show = false
        imageryError.value = 'SCRIPT_LOAD_ERROR'
        emit('imagery-fallback', true)
        emit('status', '卫星影像暂不可用，已切换为内置地球底图')
        requestRender()
      }
    }))
    emit('imagery-fallback', false)
    emit('status', imagery.status)
  } catch (error: any) {
    if (!disposed) {
      imageryError.value = error?.code || (error?.response?.data?.detail === 'Map API Key is missing' ? 'MAP_KEY_MISSING' : 'SETTINGS_ERROR')
      emit('imagery-fallback', true)
      emit('status', '内置自然地球底图 · 可前往设置开启高清卫星影像')
    }
  }
  requestRender()
}

function resetView(duration = 1.25) {
  if (!viewer) return
  const camera = viewer.camera
  // Shift camera focus slightly east when desktop right drawer is open so the Earth sits optically centered in the open canvas
  const desktopLngShift = !isMobile() && props.drawerOpen ? 7 : 0
  if (props.mode === '2d') {
    camera.flyTo({ destination: C.Rectangle.fromDegrees(72 + desktopLngShift, 16, 138 + desktopLngShift, 55), duration: prefersReducedMotion.matches ? 0 : duration })
  } else if (props.mode === 'globe') {
    centerGlobe(isMobile() ? 27500000 : 23500000, duration, C.Cartesian3.fromDegrees(106 + desktopLngShift, 28))
  } else {
    const target = C.Cartesian3.fromDegrees(105.5 + desktopLngShift * 0.7, 32.5)
    const offset = new C.HeadingPitchRange(0, C.Math.toRadians(-52), isMobile() ? 11200000 : 7900000)
    camera.flyToBoundingSphere(new C.BoundingSphere(target, 0), {
      offset,
      duration: prefersReducedMotion.matches ? 0 : duration,
      })
  }
  requestRender()
}

function frameYearRoutes(): boolean {
  if (!viewer || props.mode !== '2d' || !props.routes.length) return false
  const positions = props.routes.flatMap(route => [route.from, route.to]).filter(validPosition)
  if (!positions.length) return false
  const lngs = positions.map(position => position[0])
  const lats = positions.map(position => position[1])
  const west = Math.min(...lngs), east = Math.max(...lngs)
  const south = Math.min(...lats), north = Math.max(...lats)
  if (east - west > 180) { resetView(0); return true }
  const width = Math.max(36, east - west + 12)
  const height = Math.max(24, north - south + 12)
  const centerLng = (west + east) / 2 + (isMobile() ? 0 : 4)
  const centerLat = (south + north) / 2 - (isMobile() ? 0 : 2)
  viewer.camera.cancelFlight()
  viewer.camera.setView({
    destination: C.Rectangle.fromDegrees(
      Math.max(-180, centerLng - width / 2), Math.max(-90, centerLat - height / 2),
      Math.min(180, centerLng + width / 2), Math.min(90, centerLat + height / 2),
    ),
  })
  requestRender()
  return true
}

function globeOrientation(position: Cesium.Cartesian3) {
  const direction = C.Cartesian3.normalize(C.Cartesian3.negate(position, new C.Cartesian3()), new C.Cartesian3())
  let up = C.Cartesian3.subtract(
    C.Cartesian3.UNIT_Z,
    C.Cartesian3.multiplyByScalar(direction, C.Cartesian3.dot(C.Cartesian3.UNIT_Z, direction), new C.Cartesian3()),
    new C.Cartesian3(),
  )
  if (C.Cartesian3.magnitudeSquared(up) < 0.0001) up = C.Cartesian3.clone(C.Cartesian3.UNIT_Y)
  C.Cartesian3.normalize(up, up)
  return { direction, up }
}

function centerGlobe(distanceFromCenter?: number, duration = 0, viewFrom?: Cesium.Cartesian3) {
  if (!viewer) return
  const camera = viewer.camera
  const current = viewFrom ?? camera.positionWC
  const fallback = C.Cartesian3.fromDegrees(106, 28, 19000000)
  const radial = C.Cartesian3.magnitudeSquared(current) > 1
    ? C.Cartesian3.normalize(current, new C.Cartesian3())
    : C.Cartesian3.normalize(fallback, new C.Cartesian3())
  const distance = C.Math.clamp(distanceFromCenter ?? C.Cartesian3.magnitude(current), 13000000, 32500000)
  const destination = C.Cartesian3.multiplyByScalar(radial, distance, new C.Cartesian3())
  const orientation = globeOrientation(destination)
  if (duration > 0 && !prefersReducedMotion.matches) {
    camera.flyTo({ destination, orientation, duration })
  } else {
    camera.setView({ destination, orientation })
  }
  requestRender()
}

function zoomGlobe(scale: number) {
  if (!viewer) return
  centerGlobe(C.Cartesian3.magnitude(viewer.camera.positionWC) * scale)
}

function flyToCity(city: FootprintCity) {
  if (!viewer || !validPosition([city.lng, city.lat])) return
  orbitHeading = 0
  // On mobile, offset target slightly south so the city pin lands comfortably in the upper visible half above the bottom sheet
  const targetLat = isMobile() ? Math.max(-85, city.lat - 0.85) : city.lat
  const targetLng = !isMobile() && props.drawerOpen ? city.lng + 0.35 : city.lng
  if (props.mode === '2d') {
    viewer.camera.flyTo({
      destination: C.Cartesian3.fromDegrees(targetLng, targetLat, 320000),
      duration: prefersReducedMotion.matches ? 0 : 1.35,
      })
  } else {
    viewer.camera.flyToBoundingSphere(new C.BoundingSphere(C.Cartesian3.fromDegrees(targetLng, targetLat, 0), 0), {
      offset: new C.HeadingPitchRange(0, C.Math.toRadians(-46), isMobile() ? 360000 : 290000),
      duration: prefersReducedMotion.matches ? 0 : 1.35,
      })
  }
  requestRender()
}

/** Cinematic 45-degree step orbital perspective around the selected city. */
function orbitCity(city: FootprintCity) {
  if (!viewer || !validPosition([city.lng, city.lat])) return
  if (props.mode === '2d') { flyToCity(city); return }
  orbitHeading = (orbitHeading + Math.PI / 3) % (Math.PI * 2)
  viewer.camera.flyToBoundingSphere(new C.BoundingSphere(geographicPosition(city, 0), 0), {
    offset: new C.HeadingPitchRange(orbitHeading, C.Math.toRadians(-38), isMobile() ? 220000 : 175000),
    duration: prefersReducedMotion.matches ? 0 : 1.2,
  })
  requestRender()
}

function flyToRoute(index: number) {
  frameRouteAt(index, 1.15)
}

function changeMode() {
  if (!viewer) return
  viewer.camera.cancelFlight()
  if (props.mode === '2d') viewer.scene.morphTo2D(0)
  else if (viewer.scene.mode !== C.SceneMode.SCENE3D) viewer.scene.morphTo3D(0)
  resetView(0.95)
  void renderRoutes()
  void setTerrain()
  syncAnimation()
}

function animate(time: number) {
  frame = 0
  if (!viewer || disposed || hidden) return
  const elapsed = Math.min(0.05, (time - (previousFrame || time)) / 1000)
  previousFrame = time
  if (props.rotating && props.mode === 'globe' && !prefersReducedMotion.matches) {
    viewer.camera.rotate(C.Cartesian3.UNIT_Z, -elapsed * 0.022)
  }
  if (props.playing && props.layers.routes) {
    const path = routePaths[Math.max(0, props.activeRouteIndex)]
    if (path?.length && activeDot && activeTrail) {
      animationProgress = Math.min(1, animationProgress + elapsed * Math.max(0.25, props.playbackSpeed || 1) / 3.4)
      const position = animationProgress * (path.length - 1)
      const index = Math.floor(position)
      const head = C.Cartesian3.lerp(path[index], path[Math.min(path.length - 1, index + 1)], position - index, new C.Cartesian3())
      activeDot.show = true
      activeDot.position = new C.ConstantPositionProperty(head)
      activeTrail.show = true
      activeTrail.polyline!.positions = new C.ConstantProperty([...path.slice(Math.max(0, index - 14), index + 1), head])
      if (animationProgress >= 1) {
        activeTrail.show = false
      }
    }
  }
  requestRender()
  frame = requestAnimationFrame(animate)
}

function syncAnimation() {
  if (frame) cancelAnimationFrame(frame)
  frame = 0
  previousFrame = 0
  if (!viewer || hidden || disposed) return
  if ((props.rotating && props.mode === 'globe' && !prefersReducedMotion.matches) || (props.playing && props.layers.routes)) {
    frame = requestAnimationFrame(animate)
  }
  if (!props.playing) {
    if (activeTrail) activeTrail.show = false
    if (activeDot && props.activeRouteIndex < 0) activeDot.show = false
  }
  requestRender()
}

function resize() {
  if (!viewer) return
  syncRenderQuality()
  viewer.resize()
  requestRender()
  clearTimeout(resizeTimer)
  resizeTimer = setTimeout(() => { void renderPhotos() }, 180)
}
function zoomIn() {
  if (!viewer) return
  if (props.mode === 'globe') zoomGlobe(0.78)
  else { viewer.camera.zoomIn(viewer.camera.positionCartographic.height * 0.35); requestRender() }
}
function zoomOut() {
  if (!viewer) return
  if (props.mode === 'globe') zoomGlobe(1.28)
  else { viewer.camera.zoomOut(viewer.camera.positionCartographic.height * 0.45); requestRender() }
}

function visibilityChanged() {
  hidden = document.hidden
  if (viewer) viewer.useDefaultRenderLoop = !hidden
  syncAnimation()
}

function emitViewChange() {
  if (!viewer) return
  const rectangle = viewer.camera.computeViewRectangle()
  if (!rectangle || viewer.camera.positionCartographic.height > 8000000) { emit('view-change', null); return }
  const west = C.Math.toDegrees(rectangle.west)
  const east = C.Math.toDegrees(rectangle.east)
  if (east <= west) { emit('view-change', null); return }
  emit('view-change', [west, C.Math.toDegrees(rectangle.south), east, C.Math.toDegrees(rectangle.north)].map(value => value.toFixed(4)).join(','))
}

onMounted(async () => {
  try {
    C = await import('trailsnap-cesium')
    if (disposed || !container.value) return
    viewer = new C.Viewer(container.value, {
      baseLayer: false, baseLayerPicker: false, geocoder: false, homeButton: false,
      sceneModePicker: false, navigationHelpButton: false, animation: false, timeline: false,
      fullscreenButton: false, selectionIndicator: false, infoBox: false,
      showRenderLoopErrors: false, requestRenderMode: true, maximumRenderTimeChange: Infinity,
      sceneMode: props.mode === '2d' ? C.SceneMode.SCENE2D : C.SceneMode.SCENE3D,
      scene3DOnly: false, shouldAnimate: false,
      contextOptions: { webgl: { alpha: false, antialias: true, powerPreference: 'high-performance' } },
    })
    syncRenderQuality()
    viewer.scene.backgroundColor = C.Color.fromCssColorString('#020611')
    viewer.scene.globe.baseColor = C.Color.fromCssColorString('#07182c')
    viewer.scene.globe.enableLighting = false
    viewer.scene.globe.showGroundAtmosphere = true
    viewer.scene.globe.tileCacheSize = isMobile() ? 128 : 256
    viewer.scene.fog.density = 0.00008
    viewer.scene.postProcessStages.fxaa.enabled = true
    if (viewer.scene.skyAtmosphere) {
      viewer.scene.skyAtmosphere.show = true
      viewer.scene.skyAtmosphere.hueShift = -0.025
      viewer.scene.skyAtmosphere.saturationShift = 0.2
      viewer.scene.skyAtmosphere.brightnessShift = 0.16
    }
    viewer.scene.screenSpaceCameraController.minimumZoomDistance = 800
    viewer.scene.screenSpaceCameraController.maximumZoomDistance = 42000000
    viewer.cesiumWidget.screenSpaceEventHandler.removeInputAction(C.ScreenSpaceEventType.LEFT_DOUBLE_CLICK)

    globeWheelListener = event => {
      if (!viewer || props.mode !== 'globe') return
      event.preventDefault()
      event.stopImmediatePropagation()
      emit('user-interact')
      zoomGlobe(Math.exp(C.Math.clamp(event.deltaY, -240, 240) * 0.0015))
    }
    viewer.canvas.addEventListener('wheel', globeWheelListener, { capture: true, passive: false })

    citySource = new C.CustomDataSource('footprint-cities')
    photoSource = new C.CustomDataSource('footprint-photos')
    routeSource = new C.CustomDataSource('footprint-routes')
    heatSource = new C.CustomDataSource('footprint-heat')
    borderSource = new C.CustomDataSource('footprint-boundaries')
    for (const source of [borderSource, heatSource, routeSource, citySource, photoSource]) await viewer.dataSources.add(source)

    citySource.clustering.enabled = true
    citySource.clustering.pixelRange = isMobile() ? 38 : 46
    citySource.clustering.minimumClusterSize = 4
    citySource.clustering.clusterEvent.addEventListener((entities: Cesium.Entity[], cluster: any) => {
      const badge = clusterBadgeCanvas(entities.length)
      const displaySize = entities.length >= 25 ? 56 : entities.length >= 10 ? 50 : 46
      cluster.label.show = false
      cluster.point.show = false
      cluster.billboard.show = true
      cluster.billboard.image = badge
      cluster.billboard.width = isMobile() ? displaySize - 4 : displaySize
      cluster.billboard.height = isMobile() ? displaySize - 4 : displaySize
      cluster.billboard.verticalOrigin = C.VerticalOrigin.CENTER
      cluster.billboard.disableDepthTestDistance = Number.POSITIVE_INFINITY
      cluster.billboard.id = entities
    })

    try {
      worker = new Worker(new URL('../../workers/footprintScene.worker.ts', import.meta.url), { type: 'module' })
      worker.onmessage = event => {
        const job = pendingJobs.get(event.data.id)
        if (!job) return
        pendingJobs.delete(event.data.id)
        if (event.data.error) job.reject(new Error(event.data.error))
        else job.resolve(event.data.result)
      }
      worker.onerror = () => {
        pendingJobs.forEach(job => job.reject(new Error('地图计算已切换到兼容模式')))
        pendingJobs.clear(); worker?.terminate(); worker = undefined
      }
    } catch { worker = undefined }

    handler = new C.ScreenSpaceEventHandler(viewer.canvas)
    handler.setInputAction(() => {
      pointerDragging = true
      emit('hover-city', null)
      emit('user-interact')
    }, C.ScreenSpaceEventType.LEFT_DOWN)
    handler.setInputAction(() => {
      pointerDragging = false
    }, C.ScreenSpaceEventType.LEFT_UP)

    handler.setInputAction((movement: { position: Cesium.Cartesian2 }) => {
      if (!viewer) return
      const picked = viewer.scene.pick(movement.position)
      const entity = picked?.id
      if (Array.isArray(entity) && entity.length) {
        const positions = entity.map(item => item.position?.getValue(C.JulianDate.now())).filter(Boolean)
        if (positions.length) {
          viewer.camera.flyToBoundingSphere(C.BoundingSphere.fromPoints(positions), {
            duration: prefersReducedMotion.matches ? 0 : 0.85,
                    offset: new C.HeadingPitchRange(0, -Math.PI / 3, 0),
          })
        }
      } else if (entity?.id?.startsWith('city:') || entity?.id?.startsWith('photo:')) {
        emit('hover-city', null)
        emit('select-city', entity.id.slice(entity.id.indexOf(':') + 1))
      }
    }, C.ScreenSpaceEventType.LEFT_CLICK)

    handler.setInputAction((movement: { endPosition: Cesium.Cartesian2 }) => {
      if (!viewer || pointerDragging || isMobile()) return
      if (hoverRaf) cancelAnimationFrame(hoverRaf)
      hoverRaf = requestAnimationFrame(() => {
        hoverRaf = 0
        if (!viewer || disposed || pointerDragging) return
        const picked = viewer.scene.pick(movement.endPosition)
        const entity = picked?.id
        viewer.canvas.style.cursor = entity ? 'pointer' : 'grab'
        if (!Array.isArray(entity) && (entity?.id?.startsWith('city:') || entity?.id?.startsWith('photo:'))) {
          const cityId = entity.id.slice(entity.id.indexOf(':') + 1)
          emit('hover-city', { id: cityId, x: movement.endPosition.x, y: movement.endPosition.y })
        } else {
          emit('hover-city', null)
        }
      })
    }, C.ScreenSpaceEventType.MOUSE_MOVE)

    const onMouseLeave = () => emit('hover-city', null)
    viewer.canvas.addEventListener('mouseleave', onMouseLeave)
    cleanup.push(() => viewer?.canvas.removeEventListener('mouseleave', onMouseLeave))

    cleanup.push(viewer.camera.moveEnd.addEventListener(() => {
      clearTimeout(refreshTimer)
      refreshTimer = setTimeout(() => { void renderPhotos(); emitViewChange() }, 200)
    }))
    cleanup.push(viewer.scene.renderError.addEventListener(() => {
      failure.value = '当前设备的图形渲染出现问题，请刷新页面后重试'
      emit('error', failure.value)
      if (frame) cancelAnimationFrame(frame)
    }))
    const onContextLost = (event: Event) => {
      event.preventDefault()
      failure.value = '图形资源暂不可用，请刷新页面恢复三维地图'
      emit('error', failure.value)
    }
    viewer.canvas.addEventListener('webglcontextlost', onContextLost)
    cleanup.push(() => viewer?.canvas.removeEventListener('webglcontextlost', onContextLost))

    resizeObserver = new ResizeObserver(resize)
    resizeObserver.observe(container.value)
    document.addEventListener('visibilitychange', visibilityChanged)
    prefersReducedMotion.addEventListener('change', syncAnimation)

    // Cinematic entrance from higher orbit into initial perspective
    if (!prefersReducedMotion.matches && props.mode !== '2d') {
      viewer.camera.setView({
        destination: C.Cartesian3.fromDegrees(106, 26, isMobile() ? 33000000 : 28500000),
      })
      resetView(1.5)
    } else {
      resetView(0)
    }

    renderCities()
    void renderRoutes()
    void loadBoundaries()
    void loadImagery()
    void setTerrain()
    isReady.value = true
    emit('ready')
    visibilityChanged()
  } catch (error) {
    if (disposed) return
    console.error('Footprint globe initialization failed', error)
    failure.value = '当前浏览器无法开启三维地图，请使用支持 WebGL 的浏览器并开启硬件加速'
    emit('error', failure.value)
  }
})

watch(() => props.cities, renderCities)
watch(() => props.routes, () => {
  void renderRoutes()
  if (props.year !== lastFramedYear && frameYearRoutes()) lastFramedYear = props.year
})
watch(() => props.mode, changeMode)
watch(() => props.selectedCityId, renderCities)
watch(() => props.activeRouteIndex, updateRouteSelection)
watch(() => [props.playing, props.rotating], syncAnimation)
watch(() => props.layers.photos, () => { void renderPhotos() })
watch(() => props.layers.heatmap, renderHeatmap)
watch(() => props.layers.routes, value => { if (routeSource) routeSource.show = value; syncAnimation() })
watch(() => props.layers.boundaries, () => { void loadBoundaries() })
watch(() => props.layers.terrain, () => { void setTerrain() })
watch(() => currentTheme.value.primary, () => {
  clusterCache.clear()
  if (viewer) {
    citySource.clustering.enabled = false
    citySource.clustering.enabled = true
    renderCities()
    void loadBoundaries()
  }
})

onBeforeUnmount(() => {
  disposed = true
  ++photoGeneration; ++routeGeneration; ++borderGeneration; ++terrainGeneration
  if (frame) cancelAnimationFrame(frame)
  if (hoverRaf) cancelAnimationFrame(hoverRaf)
  clearTimeout(resizeTimer); clearTimeout(refreshTimer)
  borderController?.abort()
  worker?.terminate()
  pendingJobs.forEach(job => job.reject(new Error('地图已关闭')))
  pendingJobs.clear()
  resizeObserver?.disconnect()
  document.removeEventListener('visibilitychange', visibilityChanged)
  prefersReducedMotion.removeEventListener('change', syncAnimation)
  if (globeWheelListener) viewer?.canvas.removeEventListener('wheel', globeWheelListener, true)
  cleanup.forEach(remove => remove())
  handler?.destroy()
  if (viewer && !viewer.isDestroyed()) viewer.destroy()
  viewer = undefined
  imageCache.clear()
  clusterCache.clear()
})

defineExpose({ flyToCity, orbitCity, flyToRoute, resetView, zoomIn, zoomOut, resize })
</script>

<style scoped>
.footprint-globe, .globe-canvas {
  position: absolute;
  inset: 0;
  overflow: hidden;
  background: #020611;
}
.cosmic-vignette {
  pointer-events: none;
  position: absolute;
  inset: 0;
  background:
    radial-gradient(120% 90% at 50% 52%, transparent 52%, rgba(2, 6, 17, 0.58) 100%),
    radial-gradient(60% 45% at 22% 16%, rgba(var(--theme-rgb), 0.09), transparent 70%),
    radial-gradient(50% 40% at 82% 84%, rgba(255, 200, 118, 0.06), transparent 72%);
}
.globe-canvas :deep(.cesium-viewer),
.globe-canvas :deep(.cesium-widget),
.globe-canvas :deep(canvas) {
  width: 100%;
  height: 100%;
}
.globe-canvas :deep(.cesium-viewer-bottom) {
  left: 16px;
  bottom: 6px;
  max-width: calc(100% - 32px);
  font-size: 9px;
  opacity: 0.42;
  transition: opacity 0.2s;
}
.globe-canvas :deep(.cesium-viewer-bottom:hover) { opacity: 0.85; }
.globe-canvas :deep(.cesium-credit-logoContainer) { display: inline-flex; align-items: center; }
.globe-canvas :deep(.cesium-credit-logoContainer img) { max-height: 15px; }
.globe-canvas :deep(.cesium-credit-textContainer) { color: #94a3b8; }
.globe-canvas :deep(.cesium-widget-credits a:focus-visible) {
  outline: 2px solid var(--theme-primary);
  outline-offset: 2px;
}

.globe-loading, .globe-failure {
  position: absolute;
  inset: 0;
  z-index: 4;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 14px;
  color: #f1f5f9;
  background:
    radial-gradient(circle at 50% 48%, rgba(16, 42, 74, 0.72), rgba(2, 6, 17, 0.96) 66%);
}
.orbital-loader {
  position: relative;
  width: 84px;
  height: 84px;
  display: grid;
  place-items: center;
  margin-bottom: 6px;
}
.orbital-loader .ring {
  position: absolute;
  border-radius: 50%;
}
.orbital-loader .ring-outer {
  inset: 0;
  border: 1.5px solid rgba(var(--theme-rgb), 0.18);
  border-top-color: var(--theme-primary);
  border-right-color: rgba(255, 210, 128, 0.65);
  animation: fp-orbit-cw 1.8s cubic-bezier(0.45, 0.05, 0.55, 0.95) infinite;
}
.orbital-loader .ring-inner {
  inset: 14px;
  border: 1px dashed rgba(255, 210, 128, 0.42);
  animation: fp-orbit-ccw 3.2s linear infinite;
}
.orbital-loader .core-star {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #ffe3a3;
  box-shadow: 0 0 20px #ffd280, 0 0 40px var(--theme-primary);
}
.loading-title {
  margin: 0;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.36em;
  color: rgba(255, 222, 158, 0.9);
}
.loading-sub {
  font-size: 12px;
  letter-spacing: 0.08em;
  color: #94a3b8;
}
.globe-failure {
  padding: 32px;
  text-align: center;
  font-size: 15px;
}
.globe-failure span { color: #94a3b8; font-size: 12px; }

.imagery-notice {
  position: absolute;
  left: 20px;
  bottom: 42px;
  z-index: 6;
  max-width: 320px;
  border-radius: 16px;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: rgba(7, 14, 26, 0.84);
  backdrop-filter: blur(18px);
}
.imagery-fallback-tip {
  margin: 0;
  padding: 8px 12px;
  font-size: 11px;
  color: #94a3b8;
  text-align: center;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}

.globe-fade-enter-active,
.globe-fade-leave-active {
  transition: opacity 0.55s cubic-bezier(0.22, 1, 0.36, 1);
}
.globe-fade-enter-from,
.globe-fade-leave-to {
  opacity: 0;
}

@keyframes fp-orbit-cw { to { transform: rotate(360deg); } }
@keyframes fp-orbit-ccw { to { transform: rotate(-360deg); } }

@media (max-width: 767px) {
  .globe-canvas :deep(.cesium-viewer-bottom) { display: none; }
  .imagery-notice { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  .orbital-loader .ring-outer,
  .orbital-loader .ring-inner { animation: none; }
}
</style>
