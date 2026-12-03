<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import DemoEmbed from '../DemoEmbed.vue'

type City = { name: string; lng: number; lat: number; prov: string; x: number; y: number; order: number }
const raw: [string, number, number, string][] = [
  ['西安', 108.94, 34.34, '陕西'], ['北京', 116.4, 39.9, '北京'], ['上海', 121.47, 31.23, '上海'], ['苏州', 120.58, 31.3, '江苏'],
  ['黄山', 118.34, 29.71, '安徽'], ['景德镇', 117.18, 29.27, '江西'], ['舟山', 122.21, 29.99, '浙江'], ['杭州', 120.15, 30.27, '浙江'],
  ['成都', 104.07, 30.67, '四川'], ['重庆', 106.55, 29.56, '重庆'], ['拉萨', 91.13, 29.65, '西藏'], ['西宁', 101.78, 36.62, '青海'],
  ['张掖', 100.45, 38.93, '甘肃'], ['敦煌', 94.66, 40.14, '甘肃'], ['乌鲁木齐', 87.62, 43.83, '新疆'], ['喀什', 75.99, 39.47, '新疆'],
  ['哈尔滨', 126.64, 45.76, '黑龙江'], ['呼伦贝尔', 119.77, 49.21, '内蒙古'], ['青岛', 120.38, 36.07, '山东'], ['厦门', 118.09, 24.48, '福建'],
  ['广州', 113.26, 23.13, '广东'], ['桂林', 110.29, 25.27, '广西'], ['昆明', 102.71, 25.04, '云南'], ['大理', 100.27, 25.61, '云南'],
  ['三亚', 109.51, 18.25, '海南'], ['张家界', 110.48, 29.12, '湖南'], ['洛阳', 112.45, 34.62, '河南'], ['大同', 113.3, 40.08, '山西'],
  ['长白山', 128.06, 42.0, '吉林'], ['贵阳', 106.63, 26.65, '贵州'],
]
const journeys = [
  ['上海', '苏州', '黄山', '景德镇', '舟山'], ['西安', '张掖', '敦煌', '乌鲁木齐', '喀什'], ['成都', '拉萨'],
  ['北京', '哈尔滨', '呼伦贝尔'], ['广州', '桂林', '贵阳', '昆明', '大理'], ['西安', '洛阳', '青岛'], ['北京', '大同'],
  ['哈尔滨', '长白山'], ['杭州', '厦门', '三亚'], ['重庆', '张家界'], ['西宁', '张掖'], ['西安', '成都'], ['西安', '北京'],
]
const steps = [
  { t: '每张照片，都带着坐标', d: '读取照片里的 GPS 与拍摄时间，没有定位的照片也能按相册或文件夹补全地点。' },
  { t: '去过的地方，一盏盏亮起', d: '按城市和省份点亮足迹，258 个 5A 景区自动识别，一眼看清自己走过多少地方。' },
  { t: '沿途的轨迹，连成航线', d: '按时间把照片串成旅程，在 3D 地球、城市点亮和足迹拼图之间随意切换。' },
]
const polaroids = [
  { city: '拉萨', src: '/home/p/20.webp', label: '拉萨 · 雪山', at: 0.08, dx: -40, dy: -150, r: -6 },
  { city: '舟山', src: '/home/d/zhoushan-bridge-moon.webp', label: '舟山 · 10.05', at: 0.16, dx: 30, dy: -10, r: 5 },
  { city: '张掖', src: '/home/p/39.webp', label: '张掖 · 七彩丹霞', at: 0.24, dx: -40, dy: -170, r: 4 },
  { city: '呼伦贝尔', src: '/home/p/23.webp', label: '呼伦贝尔 · 草原', at: 0.3, dx: 30, dy: -60, r: -4 },
]

const root = ref<HTMLElement>()
const box = ref<HTMLElement>()
const canvas = ref<HTMLCanvasElement>()
const progress = ref(0)
const ready = ref(false)
const open3d = ref(false)
const dialog = ref<HTMLDialogElement>()
const pins = ref<{ x: number; y: number }[]>([])

const step = computed(() => (progress.value < 0.34 ? 0 : progress.value < 0.64 ? 1 : 2))

const cities: City[] = raw.map(([name, lng, lat, prov]) => ({ name, lng, lat, prov, x: 0, y: 0, order: 99 }))
const byName = new Map(cities.map((c) => [c.name, c]))
let ord = 0
for (const j of journeys) for (const n of j) { const c = byName.get(n)!; if (c.order === 99) c.order = ord++ }
const segments = journeys.flatMap((j) => j.slice(1).map((n, i) => [byName.get(j[i])!, byName.get(n)!] as [City, City]))
function km(a: City, b: City) {
  const R = 6371, rad = Math.PI / 180
  const dLat = (b.lat - a.lat) * rad, dLng = (b.lng - a.lng) * rad
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLng / 2) ** 2
  return 2 * R * Math.asin(Math.sqrt(h))
}
const segKm = segments.map(([a, b]) => km(a, b))

const litCities = computed(() => Math.min(cities.length, Math.floor(clamp(progress.value / 0.3) * cities.length)))
const litProvinces = computed(() => new Set(cities.filter((c) => c.order < litCities.value).map((c) => c.prov)).size)
const routeP = computed(() => clamp((progress.value - 0.62) / 0.34))
const distance = computed(() => {
  const n = routeP.value * segments.length
  let s = 0
  segKm.forEach((k, i) => { s += k * clamp(n - i) })
  return Math.round(s)
})

function clamp(v: number, a = 0, b = 1) { return Math.max(a, Math.min(b, v)) }

let dots: Float32Array = new Float32Array(0)
let islands: Float32Array = new Float32Array(0)
let dashes: number[][] = []
let px: Float32Array = new Float32Array(0)
let near: Int16Array = new Int16Array(0)
let nearD: Float32Array = new Float32Array(0)
let islandPx: Float32Array = new Float32Array(0)
let dashPx: number[][] = []
let inset = { x: 0, y: 0, w: 0, h: 0 }
let W = 0, H = 0, dpr = 1, cell = 4
let raf = 0, inView = false, loaded = false
let io: IntersectionObserver | undefined
let ro: ResizeObserver | undefined

const K = Math.cos(35 * Math.PI / 180)
function layout() {
  if (!box.value || !canvas.value) return
  const rect = box.value.getBoundingClientRect()
  W = rect.width; H = rect.height; dpr = Math.min(2, window.devicePixelRatio || 1)
  canvas.value.width = W * dpr; canvas.value.height = H * dpr
  const lng0 = 73.5, lng1 = 135.1, lat0 = 17.8, lat1 = 53.6
  const mw = (lng1 - lng0) * K, mh = lat1 - lat0
  const pad = W < 600 ? 8 : 24
  const s = Math.min((W - pad * 2) / mw, (H - pad * 2) / mh)
  const ox = (W - mw * s) / 2, oy = (H - mh * s) / 2
  const proj = (lng: number, lat: number) => [ox + (lng - lng0) * K * s, oy + (lat1 - lat) * s]
  cell = 0.62 * K * s
  px = new Float32Array(dots.length)
  for (let i = 0; i < dots.length; i += 2) { const [x, y] = proj(dots[i], dots[i + 1]); px[i] = x; px[i + 1] = y }
  for (const c of cities) { const [x, y] = proj(c.lng, c.lat); c.x = x; c.y = y }
  near = new Int16Array(dots.length / 2); nearD = new Float32Array(dots.length / 2)
  for (let i = 0; i < near.length; i++) {
    let best = -1, bd = 1e9
    for (let k = 0; k < cities.length; k++) { const dx = px[i * 2] - cities[k].x, dy = px[i * 2 + 1] - cities[k].y, d = dx * dx + dy * dy; if (d < bd) { bd = d; best = k } }
    near[i] = best; nearD[i] = Math.sqrt(bd) / s
  }
  // South China Sea inset, bottom-right
  const iw = mw * s * 0.13, ih = iw * 1.35
  inset = { x: ox + mw * s - iw, y: oy + mh * s - ih, w: iw, h: ih }
  const ip = (lng: number, lat: number) => [inset.x + (lng - 106) / 18 * iw, inset.y + (24 - lat) / 21 * ih]
  islandPx = new Float32Array(islands.length)
  for (let i = 0; i < islands.length; i += 2) {
    if (islands[i + 1] > 17.5) { islandPx[i] = -1; continue }
    const [x, y] = ip(islands[i], islands[i + 1]); islandPx[i] = x; islandPx[i + 1] = y
  }
  dashPx = dashes.map((line) => { const out: number[] = []; for (let i = 0; i < line.length; i += 2) out.push(...ip(line[i], line[i + 1])); return out })
  const polaroidCities = polaroids.map((p) => byName.get(p.city)!)
  pins.value = polaroidCities.map((c) => ({ x: c.x, y: c.y }))
}

function draw(t: number) {
  raf = 0
  const ctx = canvas.value?.getContext('2d')
  if (!ctx || !loaded) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, W, H)
  const p = progress.value
  const lit = clamp(p / 0.3) * cities.length
  const glow = clamp((p - 0.28) / 0.3)
  const r = Math.max(0.8, cell * 0.28)
  for (let i = 0; i < near.length; i++) {
    const c = cities[near[i]]
    const on = clamp(lit - c.order) * glow
    const d = nearD[i]
    const intensity = on * clamp(1 - d / 2.6)
    if (intensity > 0.02) {
      const a = 0.18 + intensity * 0.8
      ctx.fillStyle = `rgba(255,${Math.round(190 - intensity * 40)},${Math.round(120 - intensity * 50)},${a})`
      const rr = r * (1 + intensity * 0.6)
      ctx.fillRect(px[i * 2] - rr, px[i * 2 + 1] - rr, rr * 2, rr * 2)
    } else {
      ctx.fillStyle = 'rgba(244,239,232,0.16)'
      ctx.fillRect(px[i * 2] - r, px[i * 2 + 1] - r, r * 2, r * 2)
    }
  }
  // inset
  ctx.strokeStyle = 'rgba(255,255,255,0.12)'; ctx.lineWidth = 1
  ctx.strokeRect(inset.x + 0.5, inset.y + 0.5, inset.w, inset.h)
  ctx.fillStyle = 'rgba(244,239,232,0.35)'
  for (let i = 0; i < islandPx.length; i += 2) if (islandPx[i] > 0) ctx.fillRect(islandPx[i] - r, islandPx[i + 1] - r, r * 2, r * 2)
  ctx.strokeStyle = 'rgba(244,239,232,0.3)'; ctx.lineWidth = 1
  for (const line of dashPx) { ctx.beginPath(); ctx.moveTo(line[0], line[1]); for (let i = 2; i < line.length; i += 2) ctx.lineTo(line[i], line[i + 1]); ctx.stroke() }
  ctx.font = `${Math.max(9, inset.w * 0.11)}px ${getComputedStyle(canvas.value!).fontFamily}`
  ctx.fillStyle = 'rgba(244,239,232,0.4)'; ctx.textAlign = 'center'
  ctx.fillText('南海诸岛', inset.x + inset.w / 2, inset.y + inset.h - 6)

  // routes
  const n = routeP.value * segments.length
  ctx.lineCap = 'round'
  segments.forEach(([a, b], i) => {
    const sp = clamp(n - i)
    if (sp <= 0) return
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2
    const dx = b.x - a.x, dy = b.y - a.y, len = Math.hypot(dx, dy)
    const cx = mx + (dy / len) * len * 0.22 * (dx > 0 ? -1 : 1), cy = my - Math.abs(dx / len) * len * 0.22 - len * 0.05
    const grad = ctx.createLinearGradient(a.x, a.y, b.x, b.y)
    grad.addColorStop(0, 'rgba(127,233,220,0.9)'); grad.addColorStop(1, 'rgba(255,176,97,0.95)')
    ctx.strokeStyle = grad; ctx.lineWidth = 1.4
    ctx.beginPath(); ctx.moveTo(a.x, a.y)
    const steps = 36
    let ex = a.x, ey = a.y
    for (let k = 1; k <= steps * sp; k++) {
      const tt = k / steps
      ex = (1 - tt) ** 2 * a.x + 2 * (1 - tt) * tt * cx + tt * tt * b.x
      ey = (1 - tt) ** 2 * a.y + 2 * (1 - tt) * tt * cy + tt * tt * b.y
      ctx.lineTo(ex, ey)
    }
    ctx.stroke()
    // comet
    const ct = sp < 1 ? sp : ((t / 2400 + i * 0.37) % 1)
    const qx = (1 - ct) ** 2 * a.x + 2 * (1 - ct) * ct * cx + ct * ct * b.x
    const qy = (1 - ct) ** 2 * a.y + 2 * (1 - ct) * ct * cy + ct * ct * b.y
    const g = ctx.createRadialGradient(qx, qy, 0, qx, qy, 7)
    g.addColorStop(0, 'rgba(255,240,220,1)'); g.addColorStop(1, 'rgba(255,176,97,0)')
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(qx, qy, 7, 0, Math.PI * 2); ctx.fill()
  })

  // cities
  for (const c of cities) {
    const on = clamp(lit - c.order)
    if (on <= 0) continue
    const pulse = (t / 1800 + c.order * 0.13) % 1
    ctx.strokeStyle = `rgba(255,176,97,${(1 - pulse) * 0.6 * on})`; ctx.lineWidth = 1
    ctx.beginPath(); ctx.arc(c.x, c.y, 3 + pulse * 14, 0, Math.PI * 2); ctx.stroke()
    ctx.fillStyle = `rgba(255,248,236,${on})`
    ctx.beginPath(); ctx.arc(c.x, c.y, 2.6 * on, 0, Math.PI * 2); ctx.fill()
    if (W > 600 && glow > 0.5) {
      ctx.font = `12px ${getComputedStyle(canvas.value!).fontFamily}`
      ctx.fillStyle = `rgba(244,239,232,${(glow - 0.5) * 1.2})`; ctx.textAlign = 'left'
      ctx.fillText(c.name, c.x + 7, c.y + 4)
    }
  }
  if (inView) raf = requestAnimationFrame(draw)
}

function onScroll() {
  const el = root.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  const total = el.offsetHeight - window.innerHeight
  progress.value = clamp(-rect.top / total)
}

async function load() {
  if (loaded) return
  try {
    const data = await (await fetch('/home/china-dots.json')).json()
    dots = new Float32Array(data.dots); islands = new Float32Array(data.islands); dashes = data.dashes
    loaded = true; layout(); ready.value = true
    if (inView && !raf) raf = requestAnimationFrame(draw)
  } catch { /* the copy still works without the map */ }
}

function show3d() { open3d.value = true; requestAnimationFrame(() => dialog.value?.showModal()) }
function close3d() { dialog.value?.close(); open3d.value = false }

onMounted(() => {
  window.addEventListener('scroll', onScroll, { passive: true })
  onScroll()
  io = new IntersectionObserver(([e]) => {
    inView = e.isIntersecting
    if (inView) { load(); if (loaded && !raf) raf = requestAnimationFrame(draw) }
  }, { rootMargin: '300px 0px' })
  if (root.value) io.observe(root.value)
  ro = new ResizeObserver(() => { if (loaded) layout() })
  if (box.value) ro.observe(box.value)
})
onBeforeUnmount(() => { window.removeEventListener('scroll', onScroll); io?.disconnect(); ro?.disconnect(); cancelAnimationFrame(raf); inView = false })
</script>

<template>
  <section id="atlas" ref="root" class="atlas">
    <div class="stick">
      <div class="nh-wrap layout">
        <div class="copy">
          <p class="nh-kicker"><b>03</b> / Footprints</p>
          <h2 class="nh-h2">照片落回地图，<br><em>城市一盏盏亮起。</em></h2>
          <ol class="steps">
            <li v-for="(s, i) in steps" :key="s.t" :class="{ on: step === i, past: step > i }">
              <span class="n">0{{ i + 1 }}</span>
              <div><h3>{{ s.t }}</h3><p>{{ s.d }}</p></div>
            </li>
          </ol>
          <dl class="stats">
            <div><dt>点亮城市</dt><dd>{{ litCities }}</dd></div>
            <div><dt>省级地区</dt><dd>{{ litProvinces }}</dd></div>
            <div><dt>旅程里程</dt><dd>{{ distance.toLocaleString() }}<small>km</small></dd></div>
          </dl>
          <div class="acts">
            <button class="nh-btn ghost sm" type="button" @click="show3d">打开实时 3D 足迹 <span class="arr">⤢</span></button>
          </div>
        </div>
        <div ref="box" class="map" :class="{ ready }">
          <canvas ref="canvas" role="img" aria-label="中国足迹地图：照片所在城市被点亮并连成旅行路线"></canvas>
          <figure v-for="(p, i) in polaroids" :key="p.city" class="polaroid" :class="{ show: progress > p.at && progress < 0.97 }"
            :style="{ left: (pins[i]?.x || 0) + 'px', top: (pins[i]?.y || 0) + 'px', '--dx': p.dx + 'px', '--dy': p.dy + 'px', '--r': p.r + 'deg' }" aria-hidden="true">
            <img :src="p.src" alt="" loading="lazy"><figcaption>{{ p.label }}</figcaption>
          </figure>
        </div>
      </div>
      <div class="bar" aria-hidden="true"><i :style="{ transform: `scaleX(${progress})` }"></i></div>
    </div>

    <dialog v-if="open3d" ref="dialog" class="d3" aria-label="实时 3D 足迹地图" @close="open3d = false" @click="($event.target === dialog) && close3d()">
      <div class="d3-in">
        <div class="d3-bar"><span><i></i>demo.trailsnap.cn/footprint · 实时演示</span><button type="button" aria-label="关闭" @click="close3d">✕</button></div>
        <div class="d3-view"><DemoEmbed id="nh-3d" path="/footprint" title="行影集 3D 足迹地图" eager /></div>
      </div>
    </dialog>
  </section>
</template>

<style scoped>
.atlas { position: relative; height: 360vh; }
.stick { position: sticky; top: 0; height: 100svh; overflow: hidden; display: flex; align-items: center; }
.stick::before { content: ''; position: absolute; right: -10vw; top: 10%; width: 70vw; height: 80%; background: radial-gradient(ellipse, rgba(255, 140, 70, 0.07), transparent 65%); pointer-events: none; }
.layout { display: grid; grid-template-columns: minmax(340px, 0.82fr) 1.5fr; gap: clamp(20px, 3vw, 48px); align-items: center; height: 100%; padding: 90px 0 40px; }
.copy { display: flex; flex-direction: column; gap: 26px; }
.copy .nh-h2 { font-size: clamp(30px, 3.1vw, 48px); }
.steps { display: grid; gap: 4px; }
.steps li { display: grid; grid-template-columns: 38px 1fr; padding: 14px 0; border-top: 1px solid var(--line); opacity: 0.35; transition: opacity .6s var(--ease); }
.steps li.on { opacity: 1; }
.steps li.past { opacity: 0.55; }
.steps .n { font: 500 12px var(--mono); color: var(--amber); padding-top: 4px; }
.steps h3 { font-size: 17px; font-weight: 650; }
.steps p { max-height: 0; overflow: hidden; color: var(--dim); font-size: 14px; line-height: 1.75; transition: max-height .7s var(--ease), margin .7s var(--ease); }
.steps li.on p { max-height: 120px; margin-top: 6px; }
.stats { display: grid; grid-template-columns: repeat(3, auto); justify-content: start; gap: 34px; margin: 0; }
.stats dt { font: 500 11px var(--mono); letter-spacing: 0.14em; color: var(--mute); }
.stats dd { margin: 4px 0 0; font: 600 clamp(28px, 2.8vw, 40px)/1 var(--display); font-variant-numeric: tabular-nums; }
.stats small { font: 500 12px var(--mono); color: var(--mute); margin-left: 4px; }
.map { position: relative; height: min(76vh, 760px); opacity: 0; transition: opacity 1.2s var(--ease); }
.map.ready { opacity: 1; }
.map canvas { position: absolute; inset: 0; width: 100%; height: 100%; font-family: var(--sans); }
.polaroid { position: absolute; width: 132px; padding: 7px 7px 0; background: #f6f1e9; border-radius: 4px; box-shadow: 0 30px 60px -18px rgba(0, 0, 0, 0.85);
  opacity: 0; transform: translate(calc(-50% + var(--dx)), calc(var(--dy) + 30px)) rotate(var(--r)) scale(0.85); transition: opacity .8s var(--ease), transform .9s var(--ease); pointer-events: none; }
.polaroid.show { opacity: 1; transform: translate(calc(-50% + var(--dx)), var(--dy)) rotate(var(--r)); }
.polaroid img { width: 100%; aspect-ratio: 4 / 3; object-fit: cover; border-radius: 2px; }
.polaroid figcaption { padding: 6px 2px 8px; font-size: 11px; color: #3a332c; text-align: center; letter-spacing: 0.04em; }
.bar { position: absolute; left: 0; right: 0; bottom: 0; height: 2px; background: var(--line); }
.bar i { display: block; height: 100%; background: var(--grad); transform-origin: left; }

.d3 { width: min(1280px, calc(100vw - 32px)); height: min(820px, calc(100svh - 48px)); max-width: none; max-height: none; padding: 0; border: 1px solid var(--line-2); border-radius: 22px; background: #0b0b0f; color: var(--text); overflow: hidden; }
.d3::backdrop { background: rgba(0, 0, 0, 0.75); backdrop-filter: blur(8px); }
.d3[open] { animation: d3in .6s var(--ease); }
@keyframes d3in { from { opacity: 0; transform: scale(0.94) translateY(20px); } }
.d3-in { display: flex; flex-direction: column; height: 100%; }
.d3-bar { display: flex; justify-content: space-between; align-items: center; height: 50px; padding: 0 10px 0 18px; border-bottom: 1px solid var(--line); font: 500 12px var(--mono); color: var(--dim); }
.d3-bar i { display: inline-block; width: 7px; height: 7px; margin-right: 10px; border-radius: 50%; background: var(--cyan); box-shadow: 0 0 10px var(--cyan); }
.d3-bar button { width: 36px; height: 36px; border-radius: 10px; color: var(--dim); }
.d3-bar button:hover { background: rgba(255, 255, 255, 0.08); color: var(--text); }
.d3-view { position: relative; flex: 1; }
.d3-view :deep(iframe) { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; }

@media (max-width: 960px) {
  .atlas { height: 320vh; }
  .layout { grid-template-columns: 1fr; grid-template-rows: auto minmax(0, 1fr) auto auto auto; gap: 0; padding: 76px 0 92px; align-content: stretch; }
  .copy { display: contents; }
  .copy .nh-kicker { display: none; }
  .copy .nh-h2 { order: 0; font-size: clamp(28px, 7.6vw, 40px); }
  .map { order: 1; height: auto; min-height: 0; align-self: stretch; margin: 8px 0; }
  .steps { order: 2; position: relative; min-height: 118px; }
  .steps li { position: absolute; inset: 0 0 auto; opacity: 0; transform: translateY(14px); transition: opacity .5s, transform .6s var(--ease); border: 0; }
  .steps li.past { opacity: 0; }
  .steps li.on { opacity: 1; transform: none; }
  .steps li p { max-height: none; margin-top: 6px; }
  .stats { order: 3; gap: 22px; }
  .acts { order: 4; margin-top: 14px; }
  .polaroid { width: 84px; padding: 4px 4px 0; }
  .polaroid figcaption { font-size: 9px; padding: 3px 0 5px; }
}
</style>
