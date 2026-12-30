<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

const ratios = [0.75, 0.67, 1.78, 1.78, 1.89, 1.51, 1.3, 1.5, 1.6, 1.41, 1.6, 1.5, 1.4, 1.33, 1.51, 1.51, 1.43, 1.33, 1.6, 0.75, 1.33, 1.5, 1.63, 1.6, 1.51, 1.49, 1.34, 1.33, 1.5, 1.49, 1.8, 1.78, 0.75, 1.33, 1.78, 1.5, 1.33, 0.75, 0.75, 1.33, 0.67, 1.33, 0.75, 1.33, 0.75, 0.75, 1.33, 1.34, 1.34, 1.5, 1.5, 1.5, 1.51]
const places = [
  { name: '苏州 · 平江路', coord: 'N 31°18′ · E 120°35′' },
  { name: '舟山 · 跨海大桥', coord: 'N 29°59′ · E 122°12′' },
  { name: '拉萨 · 布达拉宫', coord: 'N 29°39′ · E 91°07′' },
  { name: '敦煌 · 鸣沙山', coord: 'N 40°08′ · E 94°39′' },
  { name: '黄山 · 呈坎古镇', coord: 'N 29°42′ · E 118°20′' },
  { name: '桂林 · 漓江', coord: 'N 25°16′ · E 110°17′' },
  { name: '呼伦贝尔 · 草原', coord: 'N 49°12′ · E 119°46′' },
]

const props = defineProps<{ version?: string }>()
const root = ref<HTMLElement>()
const world = ref<HTMLElement>()
const content = ref<HTMLElement>()
const placeIndex = ref(0)
const cards = ref<{ src: string; w: number; h: number }[]>([])

type Card = { el: HTMLElement; x: number; y: number; z: number; w: number }
let items: Card[] = []
let raf = 0
let visible = true
let last = 0
let pointerX = 0, pointerY = 0, camX = 0, camY = 0
let lastScroll = 0, boost = 0
let placeTimer: ReturnType<typeof setInterval> | undefined
let io: IntersectionObserver | undefined
const FAR = -2600, NEAR = 520

function placeCard(card: Card, z: number, vw: number, vh: number) {
  const angle = Math.random() * Math.PI * 2
  const mobile = vw < 760
  const r = (mobile ? 0.5 : 0.46) + Math.random() * 0.9
  card.x = Math.cos(angle) * r * vw * (mobile ? 0.62 : 0.56)
  card.y = Math.sin(angle) * r * vh * 0.56
  card.z = z
}

function frame(t: number) {
  raf = 0
  if (!visible) return
  const dt = Math.min(64, t - (last || t)) / 1000
  last = t
  const vw = window.innerWidth, vh = window.innerHeight
  const sy = window.scrollY
  const delta = Math.abs(sy - lastScroll)
  lastScroll = sy
  boost += (Math.min(delta * 26, 2400) - boost) * 0.08
  const speed = 70 + boost
  camX += (pointerX - camX) * 0.045
  camY += (pointerY - camY) * 0.045
  const progress = Math.min(1, sy / Math.max(1, vh))
  if (world.value) world.value.style.transform = `translateZ(${progress * 420}px) rotateX(${camY * -5}deg) rotateY(${camX * 7}deg)`
  if (content.value) {
    content.value.style.opacity = String(Math.max(0, 1 - progress * 1.7))
    content.value.style.transform = `translateY(${progress * -60}px) scale(${1 - progress * 0.06})`
  }
  for (const c of items) {
    c.z += speed * dt
    if (c.z > NEAR) placeCard(c, FAR + Math.random() * 300, vw, vh)
    const fadeIn = Math.min(1, (c.z - FAR) / 900)
    const fadeOut = Math.min(1, (NEAR - c.z) / 260)
    // keep the headline area clear: cards projected near the centre fade away
    const k = 900 / (900 - c.z)
    const ex = (c.x * k) / (vw * (vw < 760 ? 0.46 : 0.3)), ey = (c.y * k) / (vh * 0.3)
    const d = Math.sqrt(ex * ex + ey * ey)
    const clear = Math.max(0, Math.min(1, (d - 0.8) / 0.45)) * Math.max(0, Math.min(1, (c.y * k + vh / 2 - 70) / 110))
    const o = Math.max(0, Math.min(fadeIn, fadeOut)) * clear
    c.el.style.transform = `translate3d(${c.x}px, ${c.y}px, ${c.z}px)`
    c.el.style.opacity = o.toFixed(3)
  }
  raf = requestAnimationFrame(frame)
}

function start() { if (!raf && visible) { last = 0; raf = requestAnimationFrame(frame) } }
function onPointer(e: PointerEvent) {
  if (e.pointerType !== 'mouse') return
  pointerX = e.clientX / window.innerWidth * 2 - 1
  pointerY = e.clientY / window.innerHeight * 2 - 1
  root.value?.style.setProperty('--mx', `${e.clientX}px`)
  root.value?.style.setProperty('--my', `${e.clientY}px`)
}
function onVisibility() { visible = !document.hidden; if (visible) start() }

onMounted(() => {
  const vw = window.innerWidth, vh = window.innerHeight
  const mobile = vw < 760
  const count = mobile ? 16 : 30
  const base = mobile ? 118 : 210
  const order = ratios.map((_, i) => i).sort(() => Math.random() - 0.5).slice(0, count)
  cards.value = order.map((i) => {
    const r = ratios[i]
    const w = r >= 1 ? base * (r > 1.6 ? 1.25 : 1.1) : base * 0.78
    return { src: `/home/p/${String(i).padStart(2, '0')}.webp`, w: Math.round(w), h: Math.round(w / r) }
  })
  requestAnimationFrame(() => {
    const els = Array.from(world.value?.children || []) as HTMLElement[]
    items = els.map((el, i) => {
      const c: Card = { el, x: 0, y: 0, z: 0, w: cards.value[i].w }
      placeCard(c, FAR + (i / els.length) * (NEAR - FAR - 200), vw, vh)
      return c
    })
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    if (reduced) {
      for (const c of items) { c.el.style.transform = `translate3d(${c.x}px, ${c.y}px, ${c.z}px)`; c.el.style.opacity = '0.8' }
      return
    }
    io = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting && !document.hidden; if (visible) start() })
    if (root.value) io.observe(root.value)
    start()
  })
  window.addEventListener('pointermove', onPointer, { passive: true })
  document.addEventListener('visibilitychange', onVisibility)
  placeTimer = setInterval(() => { placeIndex.value = (placeIndex.value + 1) % places.length }, 2600)
})
onBeforeUnmount(() => {
  cancelAnimationFrame(raf); raf = 0; visible = false
  io?.disconnect()
  clearInterval(placeTimer)
  window.removeEventListener('pointermove', onPointer)
  document.removeEventListener('visibilitychange', onVisibility)
})
</script>

<template>
  <section id="top" ref="root" class="hero">
    <div class="tunnel" aria-hidden="true">
      <div ref="world" class="world">
        <figure v-for="(card, i) in cards" :key="card.src + i" class="card" :style="{ width: card.w + 'px', height: card.h + 'px', marginLeft: -card.w / 2 + 'px', marginTop: -card.h / 2 + 'px' }">
          <img :src="card.src" alt="" decoding="async" :loading="i < 14 ? 'eager' : 'lazy'">
        </figure>
      </div>
    </div>
    <div class="veil" aria-hidden="true"></div>
    <div class="spot" aria-hidden="true"></div>

    <div ref="content" class="content">
      <a class="badge" href="/docs/guide/changelog">
        <i aria-hidden="true"></i>
        <span>{{ props.version ? `v${props.version} 已发布` : '持续更新中' }}</span>
        <em>查看更新 →</em>
      </a>
      <h1 class="mark" aria-label="行影集">
        <span class="ch" style="--i:0" aria-hidden="true"><b>行</b><small>走过的路</small></span>
        <span class="ch photo" style="--i:1" aria-hidden="true"><b>影</b><small>按下的光</small></span>
        <span class="ch" style="--i:2" aria-hidden="true"><b>集</b><small>收好的记忆</small></span>
      </h1>
      <p class="tag">开源、自托管的 AI 相册</p>
      <p class="lead">装在你的 NAS 或电脑上，接入已有的照片目录。<br class="br">按人物、场景和地点找回每一张照片，在地图上重走每一段旅程。</p>
      <div class="cta">
        <a class="nh-btn primary" href="https://demo.trailsnap.cn" target="_blank" rel="noopener">在线体验 <span class="arr" aria-hidden="true">↗</span></a>
        <a class="nh-btn ghost" href="/download">免费下载 <span class="arr" aria-hidden="true">↓</span></a>
      </div>
    </div>

    <div class="foot">
      <span class="f-l">TRAILSNAP<br><small>PRIVATE PHOTO ARCHIVE</small></span>
      <a class="f-c" href="#annual" aria-label="向下滚动到年度报告"><i aria-hidden="true"></i>向下滑动</a>
      <span class="f-r" aria-live="off">
        <Transition name="place" mode="out-in">
          <span :key="placeIndex">{{ places[placeIndex].name }}<br><small>{{ places[placeIndex].coord }}</small></span>
        </Transition>
      </span>
    </div>
  </section>
</template>

<style scoped>
.hero { position: relative; height: 100svh; min-height: 640px; overflow: hidden; display: grid; place-items: center; isolation: isolate; }
.tunnel { position: absolute; inset: 0; perspective: 900px; perspective-origin: 50% 50%; animation: aperture 2.2s var(--ease) both; }
.world { position: absolute; left: 50%; top: 50%; transform-style: preserve-3d; will-change: transform; }
.card { position: absolute; left: 0; top: 0; border-radius: 6px; overflow: hidden; opacity: 0; will-change: transform, opacity; background: #15151a;
  box-shadow: 0 30px 60px -20px rgba(0, 0, 0, 0.8), 0 0 0 1px rgba(255, 255, 255, 0.06); backface-visibility: hidden; }
.card img { width: 100%; height: 100%; object-fit: cover; filter: saturate(1.05) brightness(0.92); }
@keyframes aperture { from { clip-path: circle(0% at 50% 50%); filter: brightness(2.4); } 60% { filter: brightness(1); } to { clip-path: circle(80% at 50% 50%); } }

.veil { position: absolute; inset: 0; pointer-events: none;
  background:
    radial-gradient(ellipse 46% 42% at 50% 48%, rgba(7, 7, 10, 0.92) 0%, rgba(7, 7, 10, 0.6) 55%, rgba(7, 7, 10, 0) 100%),
    linear-gradient(to bottom, rgba(7, 7, 10, 0.6) 0%, transparent 18%, transparent 70%, #07070a 100%); }
.spot { position: absolute; inset: 0; pointer-events: none; mix-blend-mode: screen; opacity: 0.6;
  background: radial-gradient(500px circle at var(--mx, 50%) var(--my, 40%), rgba(255, 160, 90, 0.10), transparent 60%); }

.content { position: relative; z-index: 2; display: flex; flex-direction: column; align-items: center; text-align: center; padding: 0 20px; will-change: transform, opacity; }
.badge { display: inline-flex; align-items: center; gap: 10px; height: 34px; padding: 0 6px 0 14px; border-radius: 999px; font-size: 13px; color: var(--dim);
  background: rgba(255, 255, 255, 0.05); border: 1px solid var(--line-2); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px);
  animation: rise 1s var(--ease) 0.9s both; transition: border-color .3s; }
.badge:hover { border-color: rgba(var(--amber-rgb), 0.6); }
.badge i { width: 7px; height: 7px; border-radius: 50%; background: var(--cyan); box-shadow: 0 0 0 0 rgba(var(--cyan-rgb), 0.7); animation: ping 2.2s infinite; }
.badge em { font-style: normal; height: 24px; line-height: 24px; padding: 0 10px; border-radius: 999px; background: rgba(255, 255, 255, 0.08); color: var(--text); font-size: 12px; }
@keyframes ping { 0% { box-shadow: 0 0 0 0 rgba(var(--cyan-rgb), 0.6); } 80%, 100% { box-shadow: 0 0 0 10px rgba(var(--cyan-rgb), 0); } }

.mark { display: flex; gap: clamp(8px, 3.4vw, 56px); margin: clamp(22px, 3.4vh, 40px) 0 clamp(14px, 2.6vh, 28px); }
.ch { display: flex; flex-direction: column; align-items: center; gap: 4px; animation: char 1.5s var(--ease) both; animation-delay: calc(0.35s + var(--i) * 0.14s); }
.ch b { display: block; font-family: var(--display); font-weight: 800; font-size: clamp(96px, 15.5vw, 236px); line-height: 1; letter-spacing: 0;
  color: var(--text); text-shadow: 0 10px 80px rgba(0, 0, 0, 0.6); }
.ch.photo b { background: url('/home/d/zhoushan-sunrise.webp') center / 260% auto; -webkit-background-clip: text; background-clip: text; color: transparent;
  animation: drift 18s ease-in-out infinite alternate; filter: drop-shadow(0 0 40px rgba(255, 130, 60, 0.35)); text-shadow: none; }
.ch small { font-size: clamp(11px, 1.05vw, 14px); letter-spacing: 0.5em; padding-left: 0.5em; color: var(--mute); animation: rise 1s var(--ease) both; animation-delay: calc(1.1s + var(--i) * 0.12s); }
@keyframes drift { from { background-position: 20% 40%; } to { background-position: 80% 60%; } }
@keyframes char { from { opacity: 0; transform: translateY(60px) scale(0.92); filter: blur(18px); } to { opacity: 1; transform: none; filter: none; } }
@keyframes rise { from { opacity: 0; transform: translateY(16px); } to { opacity: 1; transform: none; } }

.tag { font-family: var(--display); font-weight: 600; font-size: clamp(20px, 2vw, 28px); letter-spacing: 0.12em; animation: rise 1s var(--ease) 1.3s both; }
.lead { margin-top: 12px; color: var(--dim); font-size: clamp(14px, 1.15vw, 17px); line-height: 1.9; max-width: 40em; animation: rise 1s var(--ease) 1.4s both; }
.cta { display: flex; flex-wrap: wrap; justify-content: center; gap: 12px; margin-top: clamp(24px, 4vh, 40px); animation: rise 1s var(--ease) 1.55s both; }

.foot { position: absolute; left: 0; right: 0; bottom: 0; z-index: 2; display: grid; grid-template-columns: 1fr auto 1fr; align-items: end; width: var(--wrap); margin: 0 auto 28px;
  font: 500 11px/1.6 var(--mono); letter-spacing: 0.18em; color: var(--mute); animation: rise 1s var(--ease) 1.8s both; }
.foot small { font-size: 10px; opacity: 0.7; }
.f-r { justify-self: end; text-align: right; min-height: 36px; }
.f-r > span { display: block; color: var(--dim); }
.f-c { display: flex; flex-direction: column; align-items: center; gap: 10px; color: var(--dim); }
.f-c i { position: relative; width: 1px; height: 46px; background: var(--line-2); overflow: hidden; }
.f-c i::after { content: ''; position: absolute; left: 0; top: -40%; width: 1px; height: 40%; background: var(--amber); animation: drop 2s var(--ease-io) infinite; }
@keyframes drop { to { top: 100%; } }
.place-enter-active, .place-leave-active { transition: opacity 0.5s, transform 0.5s var(--ease); }
.place-enter-from { opacity: 0; transform: translateY(8px); }
.place-leave-to { opacity: 0; transform: translateY(-8px); }

@media (max-width: 760px) {
  .veil { background:
    radial-gradient(ellipse 80% 40% at 50% 50%, rgba(7, 7, 10, 0.9) 0%, rgba(7, 7, 10, 0.55) 60%, rgba(7, 7, 10, 0) 100%),
    linear-gradient(to bottom, rgba(7, 7, 10, 0.5) 0%, transparent 20%, transparent 70%, #07070a 100%); }
  .ch b { font-size: 27vw; }
  .ch small { letter-spacing: 0.3em; padding-left: 0.3em; }
  .br { display: none; }
  .lead { font-size: 14px; max-width: 26em; }
  .foot { grid-template-columns: 1fr 1fr; margin-bottom: 92px; }
  .f-c { display: none; }
  .tag { letter-spacing: 0.06em; }
}
@media (max-height: 700px) and (min-width: 761px) {
  .ch b { font-size: clamp(80px, 22vh, 180px); }
}
</style>
