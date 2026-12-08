<template>
  <div ref="root" class="footprint-fallback" data-testid="footprint-fallback">
    <canvas ref="canvas" aria-label="足迹星图兼容视图" @click="pick" />
    <div class="fallback-badge">星图兼容视图 · WebGL 未启用</div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { shortCityName } from '@/utils/footprintScene'
import type { FootprintCity, FootprintRoute } from '@/types/footprint'

const props = defineProps<{
  cities: FootprintCity[]
  routes: FootprintRoute[]
  mode: '2d' | '3d' | 'globe'
  layers: any
  selectedCityId: string | null
  activeRouteIndex: number
  playing: boolean
  rotating: boolean
}>()
const emit = defineEmits<{ 'select-city': [id: string] }>()
const root = ref<HTMLElement>()
const canvas = ref<HTMLCanvasElement>()
let raf = 0
let observer: ResizeObserver | undefined

function draw() {
  const el = canvas.value
  if (!el) return
  const w = el.clientWidth
  const h = el.clientHeight
  if (!w || !h) return
  const d = devicePixelRatio || 1
  el.width = w * d
  el.height = h * d
  const c = el.getContext('2d')
  if (!c) return
  c.setTransform(d, 0, 0, d, 0, 0)
  c.clearRect(0, 0, w, h)

  const cx = w * 0.46
  const cy = h * 0.51
  const r = Math.min(w * 0.36, h * 0.44)

  // Starlight dots
  for (let i = 0; i < 60; i++) {
    const sx = ((i * 173) % 997) / 997 * w
    const sy = ((i * 311) % 991) / 991 * h
    c.fillStyle = `rgba(226, 238, 255, ${0.12 + (i % 5) * 0.08})`
    c.beginPath()
    c.arc(sx, sy, (i % 2) + 0.6, 0, Math.PI * 2)
    c.fill()
  }

  // Atmospheric globe or 2D canvas
  if (props.mode === '2d') {
    const bg = c.createLinearGradient(0, 0, 0, h)
    bg.addColorStop(0, '#071a30')
    bg.addColorStop(1, '#020814')
    c.fillStyle = bg
    c.fillRect(0, 0, w, h)
  } else {
    const halo = c.createRadialGradient(cx, cy, r * 0.85, cx, cy, r * 1.18)
    halo.addColorStop(0, 'rgba(56, 189, 248, 0.22)')
    halo.addColorStop(1, 'rgba(2, 8, 20, 0)')
    c.fillStyle = halo
    c.beginPath()
    c.arc(cx, cy, r * 1.18, 0, Math.PI * 2)
    c.fill()

    const g = c.createRadialGradient(cx - r * 0.3, cy - r * 0.3, 12, cx, cy, r)
    g.addColorStop(0, '#164268')
    g.addColorStop(0.65, '#091f36')
    g.addColorStop(1, '#030b17')
    c.fillStyle = g
    c.beginPath()
    c.arc(cx, cy, r, 0, Math.PI * 2)
    c.fill()

    c.strokeStyle = 'rgba(125, 211, 252, 0.28)'
    c.lineWidth = 1.5
    c.stroke()
  }

  // Clip routes & markers inside globe sphere in 3D/globe fallback mode
  c.save()
  if (props.mode !== '2d') {
    c.beginPath()
    c.arc(cx, cy, r, 0, Math.PI * 2)
    c.clip()
  }

  const project = (lng: number, lat: number): [number, number] => [
    cx + ((((lng - 105 + 540) % 360) - 180) / 75) * r,
    cy - ((lat - 32) / 52) * r,
  ]

  if (props.layers.routes) {
    props.routes.forEach((route, i) => {
      if (props.mode !== '2d' && (Math.abs(((route.from[0] - 105 + 540) % 360) - 180) > 95 || Math.abs(((route.to[0] - 105 + 540) % 360) - 180) > 95)) return
      const a = project(route.from[0], route.from[1])
      const b = project(route.to[0], route.to[1])
      const active = i === props.activeRouteIndex
      c.strokeStyle = active ? '#ffe094' : 'rgba(255, 198, 112, 0.42)'
      c.lineWidth = active ? 2.8 : 1.3
      c.beginPath()
      c.moveTo(...a)
      c.quadraticCurveTo((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - 28, ...b)
      c.stroke()
    })
  }

  props.cities.forEach(city => {
    if (props.mode !== '2d' && Math.abs(((city.lng - 105 + 540) % 360) - 180) > 95) return
    const [a, b] = project(city.lng, city.lat)
    const selected = city.id === props.selectedCityId
    const radius = selected ? 7 : 4.5
    c.fillStyle = selected ? '#ffd280' : '#38bdf8'
    c.shadowColor = selected ? '#ffd280' : '#38bdf8'
    c.shadowBlur = selected ? 20 : 12
    c.beginPath()
    c.arc(a, b, radius, 0, Math.PI * 2)
    c.fill()
    c.shadowBlur = 0
    c.fillStyle = selected ? '#ffe4ad' : '#e2e8f0'
    c.font = `${selected ? '600' : '500'} 11.5px -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif`
    c.fillText(shortCityName(city.name, city.lat, city.lng), a + 9, b - 6)
  })
  c.restore()

  if (props.playing) raf = requestAnimationFrame(draw)
}

function pick(e: MouseEvent) {
  const el = canvas.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  const scale = Math.min(el.clientWidth * 0.36, el.clientHeight * 0.44)
  let hit: FootprintCity | undefined
  let best = 28
  for (const city of props.cities) {
    const a = rect.width * 0.46 + ((city.lng - 105) / 55) * scale
    const b = rect.height * 0.51 - ((city.lat - 32) / 38) * scale
    const dist = Math.hypot(e.clientX - rect.left - a, e.clientY - rect.top - b)
    if (dist < best) { best = dist; hit = city }
  }
  if (hit) emit('select-city', hit.id)
}

onMounted(() => {
  if (root.value) {
    observer = new ResizeObserver(draw)
    observer.observe(root.value)
  }
  draw()
})
watch(() => [props.cities, props.routes, props.mode, props.layers, props.selectedCityId, props.activeRouteIndex, props.playing], draw, { deep: true })
onBeforeUnmount(() => {
  observer?.disconnect()
  cancelAnimationFrame(raf)
})
</script>

<style scoped>
.footprint-fallback,
.footprint-fallback canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  background: #020611;
}
.fallback-badge {
  position: absolute;
  left: 20px;
  bottom: 18px;
  color: #94a3b8;
  background: rgba(8, 16, 30, 0.82);
  border: 1px solid rgba(255, 255, 255, 0.12);
  backdrop-filter: blur(12px);
  border-radius: 999px;
  padding: 6px 12px;
  font-size: 11px;
  pointer-events: none;
}
</style>
