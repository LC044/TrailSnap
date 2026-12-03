<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

/* ---------- 月迹 ---------- */
const moonCanvas = ref<HTMLCanvasElement>()
const moonDay = ref(7)
let moonImg: HTMLImageElement | undefined
let moonAuto = true
let moonTimer: ReturnType<typeof setInterval> | undefined
const lunar = ['初一', '初二', '初三', '初四', '初五', '初六', '初七', '初八', '初九', '初十', '十一', '十二', '十三', '十四', '十五', '十六', '十七', '十八', '十九', '二十', '廿一', '廿二', '廿三', '廿四', '廿五', '廿六', '廿七', '廿八', '廿九', '三十']
const phaseName = computed(() => {
  const d = moonDay.value
  if (d === 0 || d === 29) return '新月'
  if (d < 7) return '蛾眉月'
  if (d === 7) return '上弦月'
  if (d < 14) return '盈凸月'
  if (d <= 15) return '满月'
  if (d < 22) return '亏凸月'
  if (d === 22) return '下弦月'
  return '残月'
})
function drawMoon() {
  const c = moonCanvas.value
  const ctx = c?.getContext('2d')
  if (!c || !ctx) return
  const dpr = Math.min(2, window.devicePixelRatio || 1)
  const size = c.clientWidth
  if (!size) return
  if (c.width !== size * dpr) { c.width = size * dpr; c.height = size * dpr }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, size, size)
  const r = size / 2 - 2, cx = size / 2, cy = size / 2
  ctx.save()
  ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.clip()
  if (moonImg?.complete) ctx.drawImage(moonImg, cx - r * 1.04, cy - r * 1.04, r * 2.08, r * 2.08)
  else { ctx.fillStyle = '#bbb'; ctx.fill() }
  const f = moonDay.value / 29.5
  const waxing = f < 0.5
  const k = Math.cos(2 * Math.PI * (waxing ? f : 1 - f))
  ctx.translate(cx, cy)
  if (!waxing) ctx.scale(-1, 1)
  ctx.beginPath()
  ctx.arc(0, 0, r + 1, -Math.PI / 2, Math.PI / 2, true)
  ctx.ellipse(0, 0, Math.abs(r * k) + 0.01, r + 1, 0, Math.PI / 2, -Math.PI / 2, k > 0)
  ctx.fillStyle = 'rgba(6,6,9,0.9)'
  ctx.filter = 'blur(1.5px)'
  ctx.fill()
  ctx.restore()
}
function onMoonInput() { moonAuto = false; drawMoon() }

/* ---------- 票夹 ---------- */
const ticket = ref<HTMLElement>()
function tilt(e: PointerEvent) {
  const el = ticket.value
  if (!el || e.pointerType !== 'mouse') return
  const r = el.getBoundingClientRect()
  const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5
  el.style.setProperty('--rx', `${-y * 14}deg`); el.style.setProperty('--ry', `${x * 18}deg`)
  el.style.setProperty('--gx', `${(x + 0.5) * 100}%`); el.style.setProperty('--gy', `${(y + 0.5) * 100}%`)
}
function untilt() { const el = ticket.value; if (!el) return; el.style.setProperty('--rx', '0deg'); el.style.setProperty('--ry', '0deg') }
const qr = Array.from({ length: 121 }, (_, i) => {
  const x = i % 11, y = Math.floor(i / 11)
  const finder = (x < 3 && y < 3) || (x > 7 && y < 3) || (x < 3 && y > 7)
  return finder || (x * 7 + y * 13 + x * y) % 3 === 0
})

/* ---------- 断舍离 ---------- */
const swipePhotos = [10, 3, 25, 49, 13, 27].map((i) => `/home/p/${String(i).padStart(2, '0')}.webp`)
const swipeIndex = ref(0)
const kept = ref(0)
const dropped = ref(0)
const dragX = ref(0)
const dragging = ref(false)
const flying = ref<'' | 'left' | 'right'>('')
let startX = 0
function down(e: PointerEvent) {
  if (flying.value) return
  dragging.value = true; startX = e.clientX
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
}
function move(e: PointerEvent) { if (dragging.value) dragX.value = e.clientX - startX }
function up() {
  if (!dragging.value) return
  dragging.value = false
  if (Math.abs(dragX.value) > 80) decide(dragX.value > 0 ? 'right' : 'left')
  else dragX.value = 0
}
function decide(dir: 'left' | 'right') {
  if (swipeIndex.value >= swipePhotos.length || flying.value) return
  flying.value = dir
  dragX.value = dir === 'right' ? 520 : -520
  setTimeout(() => {
    if (dir === 'right') kept.value++; else dropped.value++
    swipeIndex.value++; dragX.value = 0; flying.value = ''
  }, 380)
}
function resetSwipe() { swipeIndex.value = 0; kept.value = 0; dropped.value = 0 }
const topStyle = computed(() => ({ transform: `translateX(${dragX.value}px) rotate(${dragX.value * 0.05}deg)`, transition: dragging.value ? 'none' : 'transform .45s cubic-bezier(.22,1,.36,1)' }))
const deckCards = computed(() => swipePhotos.slice(swipeIndex.value, swipeIndex.value + 3).map((src, depth) => ({ src, depth })).reverse())

/* ---------- 人生章节 ---------- */
const bookOpen = ref(false)

/* ---------- 那年今日 ---------- */
const memoryPhotos = [22, 31, 0, 50].map((i) => `/home/p/${String(i).padStart(2, '0')}.webp`)
const memIndex = ref(0)
const today = ref<Date | null>(null)
const memLabel = computed(() => {
  const years = (memIndex.value % 3) + 1
  if (!today.value) return { years, date: '' }
  const d = new Date(today.value); d.setFullYear(today.value.getFullYear() - years)
  return { years, date: `${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, '0')}.${String(d.getDate()).padStart(2, '0')}` }
})
let memTimer: ReturnType<typeof setInterval> | undefined

/* ---------- Agent ---------- */
const agentLines = [
  { k: 'user', t: '把今年在西安和上海拍的照片，整理成一个相册' },
  { k: 'tool', t: 'trailsnap photos list --city 西安市,上海市' },
  { k: 'ok', t: '找到 214 张照片 · 2 座城市 · 37 天' },
  { k: 'tool', t: 'mcp · 创建相册整理方案「2025 · 西安与上海」' },
  { k: 'ok', t: '方案已提交，等待你在行影集中确认' },
]
const agentShown = ref(0)
const agentEl = ref<HTMLElement>()
let agentTimer: ReturnType<typeof setInterval> | undefined

const platforms = [
  { n: 'Windows', d: '桌面版' }, { n: 'macOS', d: '桌面版' }, { n: 'Linux', d: 'AppImage / deb' },
  { n: 'Docker', d: 'NAS / 服务器' }, { n: '飞牛 fnOS', d: '.fpk 安装包' }, { n: 'Android', d: 'App' },
]

let io: IntersectionObserver | undefined
const root = ref<HTMLElement>()
onMounted(() => {
  today.value = new Date()
  moonImg = new Image()
  moonImg.onload = drawMoon
  moonImg.src = '/home/moon-classic.jpg'
  drawMoon()
  window.addEventListener('resize', drawMoon)
  io = new IntersectionObserver((entries) => {
    for (const e of entries) {
      const id = (e.target as HTMLElement).dataset.w
      if (id === 'moon') {
        clearInterval(moonTimer)
        if (e.isIntersecting) moonTimer = setInterval(() => { if (moonAuto) { moonDay.value = (moonDay.value + 1) % 30; drawMoon() } }, 420)
      }
      if (id === 'mem') {
        clearInterval(memTimer)
        if (e.isIntersecting) memTimer = setInterval(() => { memIndex.value = (memIndex.value + 1) % memoryPhotos.length }, 3200)
      }
      if (id === 'agent' && e.isIntersecting && !agentTimer) {
        agentTimer = setInterval(() => {
          agentShown.value++
          if (agentShown.value > agentLines.length + 4) agentShown.value = 0
        }, 900)
      }
    }
  }, { threshold: 0.3 })
  root.value?.querySelectorAll('[data-w]').forEach((el) => io!.observe(el))
})
onBeforeUnmount(() => {
  io?.disconnect(); clearInterval(moonTimer); clearInterval(memTimer); clearInterval(agentTimer)
  window.removeEventListener('resize', drawMoon)
})
</script>

<template>
  <section id="more" ref="root" class="nh-section more">
    <div class="nh-wrap">
      <div class="nh-head">
        <p class="nh-kicker" data-r><b>05</b> / More ways to keep</p>
        <h2 class="nh-h2" data-r style="--d:80ms">不止是相册，<br><em>是收藏日子的方式。</em></h2>
      </div>

      <div class="bento">
        <!-- 票夹 -->
        <article class="cell w7 tickets" data-r @pointermove="tilt" @pointerleave="untilt">
          <div class="copy">
            <span class="chip">票夹 · TICKETS</span>
            <h3>一张张票据，<br>替旅程留下凭证</h3>
            <p>火车票、机票、电影票与演唱会门票，识别票面信息，自动连成你的出行记录。还能导出蓝票、红票样式。</p>
          </div>
          <div class="ticket-stage">
            <div class="back b1"><span>BOARDING PASS</span><strong>XIY → SHA</strong><small>MU2157 · 14:35 · 32A</small></div>
            <div class="back b2"><span>CINEMA</span><strong>5 号厅 · 7 排 12 座</strong><small>2025.12.24 20:10</small></div>
            <div ref="ticket" class="ticket">
              <div class="t-top"><span class="serial">Z95E012345</span><span>检票:B12</span></div>
              <div class="t-route">
                <div><b>郑州东<i>站</i></b><small>Zhengzhoudong</small></div>
                <div class="train"><b>G1710</b><span>→</span></div>
                <div><b>天津西<i>站</i></b><small>Tianjinxi</small></div>
              </div>
              <div class="t-row"><span>2026年12月12日 08:15开</span><span>05车09F号</span></div>
              <div class="t-row"><span>¥335.0元</span><span>二等座</span></div>
              <div class="t-note">限乘当日当次车</div>
              <div class="t-foot"><span>4101**********1234 张*</span><div class="qr"><i v-for="(b, i) in qr" :key="i" :class="{ b }"></i></div></div>
              <div class="t-code">12345310150712A012345 郑州东售</div>
              <span class="shine" aria-hidden="true"></span>
            </div>
          </div>
        </article>

        <!-- 月迹 -->
        <article class="cell w5 moon" data-r data-w="moon" style="--d:80ms">
          <div class="copy">
            <span class="chip">月迹 · 阴晴圆缺</span>
            <h3>随手拍下的月亮，<br>也有自己的时间线</h3>
          </div>
          <div class="moon-wrap"><canvas ref="moonCanvas" class="moon-canvas" role="img" :aria-label="`月相：${phaseName}`"></canvas></div>
          <div class="moon-ctl">
            <div class="moon-label"><b>{{ phaseName }}</b><span>农历{{ lunar[moonDay] }}</span></div>
            <input v-model.number="moonDay" type="range" min="0" max="29" step="1" aria-label="拖动查看月相变化" @input="onMoonInput">
          </div>
        </article>

        <!-- 断舍离 -->
        <article class="cell w4 swipe" data-r>
          <div class="copy">
            <span class="chip">断舍离 · SWIPE</span>
            <h3>向右保留，向左放下</h3>
          </div>
          <div class="deck">
            <template v-if="swipeIndex < swipePhotos.length">
              <figure v-for="card in deckCards" :key="card.src" class="pcard" :class="{ top: card.depth === 0 }"
                :style="card.depth === 0 ? topStyle : { transform: `translateY(${card.depth * 12}px) scale(${1 - card.depth * 0.05})` }"
                @pointerdown="card.depth === 0 && down($event)" @pointermove="move" @pointerup="up" @pointercancel="up">
                <img :src="card.src" alt="" draggable="false" loading="lazy">
                <template v-if="card.depth === 0">
                  <span class="stamp keep" :style="{ opacity: Math.max(0, dragX / 90) }">保留</span>
                  <span class="stamp drop" :style="{ opacity: Math.max(0, -dragX / 90) }">放下</span>
                </template>
              </figure>
            </template>
            <div v-else class="done">
              <p><b>整理完成</b>保留 {{ kept }} 张 · 放下 {{ dropped }} 张</p>
              <button type="button" class="nh-btn ghost sm" @click="resetSwipe">再来一次 <span class="arr">↺</span></button>
            </div>
          </div>
          <div class="swipe-ctl">
            <button type="button" aria-label="放下这张" @click="decide('left')">✕</button>
            <span>{{ Math.min(swipeIndex + 1, swipePhotos.length) }} / {{ swipePhotos.length }}</span>
            <button type="button" class="k" aria-label="保留这张" @click="decide('right')">♥</button>
          </div>
        </article>

        <!-- 人生章节 -->
        <article class="cell w4 book" data-r style="--d:80ms">
          <div class="copy">
            <span class="chip">人生章节 · CHAPTERS</span>
            <h3>把日子装订成书</h3>
          </div>
          <button type="button" class="tome" :class="{ open: bookOpen }" :aria-pressed="bookOpen" aria-label="翻开人生章节" @click="bookOpen = !bookOpen">
            <span class="page">
              <img src="/home/p/31.webp" alt="" loading="lazy">
              <span class="pg-t">第三章 · 一个人的远行</span>
              <span class="pg-d">2023.05 — 2023.10</span>
              <span class="pg-l">“那年夏天，第一次一个人背包去了很远的地方。”</span>
            </span>
            <span class="cover">
              <span class="c-t">人生章节</span>
              <span class="c-s">2019 — 2025</span>
              <span class="c-m">TRAILSNAP</span>
            </span>
          </button>
          <p class="tap">{{ bookOpen ? '再点一下合上' : '点一下翻开' }}</p>
        </article>

        <!-- 那年今日 -->
        <article class="cell w4 mem" data-r data-w="mem" style="--d:160ms">
          <div class="copy">
            <span class="chip">那年今日 · ON THIS DAY</span>
            <h3>{{ memLabel.years }} 年前的今天</h3>
          </div>
          <div class="mem-stack">
            <img v-for="(src, i) in memoryPhotos" :key="src" :src="src" alt="" loading="lazy" :class="['m', `p${(i - memIndex + memoryPhotos.length) % memoryPhotos.length}`]">
          </div>
          <p class="mem-date">{{ memLabel.date ? memLabel.date + ' · ' : '' }}每天打开，都有一份旧时光</p>
        </article>

        <!-- Agent -->
        <article class="cell w7 agent" data-r data-w="agent">
          <div class="copy">
            <span class="chip">AI Agent · MCP · CLI</span>
            <h3>让 AI 助手，帮你翻相册</h3>
            <p>内置 MCP 服务与命令行工具，Claude Code、OpenClaw 等 AI 客户端可以查询照片、相册与人物；整理方案始终需要你确认。</p>
          </div>
          <div class="term" ref="agentEl" aria-hidden="true">
            <div class="term-bar"><i></i><i></i><i></i><span>agent · trailsnap-mcp</span></div>
            <div class="term-body">
              <p v-for="(l, i) in agentLines" :key="i" :class="[l.k, { show: agentShown > i }]">
                <b v-if="l.k === 'user'">›</b><b v-else-if="l.k === 'tool'">●</b><b v-else>✓</b>{{ l.t }}
              </p>
              <p class="cur" :class="{ show: true }"><i></i></p>
            </div>
          </div>
        </article>

        <!-- 多端 -->
        <article class="cell w5 plat" data-r style="--d:80ms">
          <div class="copy">
            <span class="chip">多端 · EVERYWHERE</span>
            <h3>一处部署，<br>处处可以翻看</h3>
            <p>部署在电脑或 NAS 上，手机、平板和电脑的浏览器都能访问。</p>
          </div>
          <ul class="plats">
            <li v-for="p in platforms" :key="p.n"><b>{{ p.n }}</b><small>{{ p.d }}</small></li>
          </ul>
        </article>
      </div>
    </div>
  </section>
</template>

<style scoped>
.bento { display: grid; grid-template-columns: repeat(12, 1fr); gap: 16px; }
.cell { position: relative; overflow: hidden; display: flex; flex-direction: column; min-height: 420px; padding: clamp(22px, 2.4vw, 34px); border-radius: var(--radius);
  background: linear-gradient(180deg, #121218, #0d0d12); border: 1px solid var(--line); transition: border-color .4s; }
.cell:hover { border-color: var(--line-2); }
.w7 { grid-column: span 7; } .w5 { grid-column: span 5; } .w4 { grid-column: span 4; }
.copy { position: relative; z-index: 2; }
.chip { display: inline-block; font: 500 11px var(--mono); letter-spacing: 0.14em; color: var(--amber); }
.cell h3 { margin-top: 12px; font: 700 clamp(22px, 2vw, 28px)/1.3 var(--display); }
.cell .copy p { margin-top: 10px; color: var(--dim); font-size: 14px; max-width: 30em; }

/* tickets */
.tickets { display: grid; grid-template-columns: 0.9fr 1.1fr; gap: 20px; align-items: center; perspective: 1200px; }
.ticket-stage { position: relative; height: 300px; display: grid; place-items: center; }
.back { position: absolute; width: 270px; height: 150px; padding: 16px 18px; border-radius: 12px; display: flex; flex-direction: column; gap: 4px; transition: transform .7s var(--ease); font-family: var(--mono); }
.back span { font-size: 10px; letter-spacing: 0.2em; opacity: 0.7; }
.back strong { font: 700 22px var(--sans); }
.back small { font-size: 11px; opacity: 0.75; }
.b1 { background: linear-gradient(135deg, #1e3a5f, #2b5c8a); color: #e8f1ff; transform: rotate(-12deg) translate(-40px, -30px); }
.b2 { background: linear-gradient(135deg, #3a1d4f, #6b2f7a); color: #f7e8ff; transform: rotate(9deg) translate(50px, -40px); }
.tickets:hover .b1 { transform: rotate(-18deg) translate(-90px, -60px); }
.tickets:hover .b2 { transform: rotate(15deg) translate(100px, -70px); }
.ticket { --rx: 0deg; --ry: 0deg; position: relative; width: 340px; padding: 14px 18px 10px; border-radius: 10px; color: #1d1d1d; font-family: 'SimSun', 'Songti SC', serif;
  background: repeating-radial-gradient(circle at 30% 120%, rgba(214, 120, 140, 0.18) 0 1px, transparent 1px 7px), linear-gradient(135deg, #fbe3e6, #f6d2d9 60%, #f9e4e2);
  box-shadow: 0 40px 70px -25px rgba(0, 0, 0, 0.85), 0 0 0 1px rgba(255, 255, 255, 0.4) inset; transform: rotateX(var(--rx)) rotateY(var(--ry)) rotate(-2deg); transition: transform .3s ease-out; transform-style: preserve-3d; overflow: hidden; }
.t-top { display: flex; justify-content: space-between; font-size: 12px; }
.serial { color: #c8102e; font-family: var(--mono); font-weight: 700; letter-spacing: 0.04em; }
.t-route { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; margin: 10px 0 6px; text-align: center; }
.t-route b { font-size: 22px; letter-spacing: 0.1em; font-weight: 700; }
.t-route i { font-style: normal; font-size: 14px; margin-left: 2px; }
.t-route small { display: block; font-size: 10px; font-family: var(--sans); color: #444; }
.train b { font: 700 17px var(--sans); letter-spacing: 0.04em; }
.train span { display: block; line-height: 0.8; font-size: 18px; }
.t-row { display: flex; justify-content: space-between; font-size: 14px; margin-top: 3px; }
.t-note { font-size: 11px; margin-top: 4px; color: #333; }
.t-foot { display: flex; justify-content: space-between; align-items: flex-end; margin-top: 6px; font-size: 11px; }
.qr { display: grid; grid-template-columns: repeat(11, 4px); gap: 0; padding: 2px; background: #fff; }
.qr i { width: 4px; height: 4px; }
.qr i.b { background: #111; }
.t-code { margin-top: 6px; padding-top: 4px; border-top: 1px dashed rgba(0, 0, 0, 0.25); font: 10px var(--mono); color: #444; }
.shine { position: absolute; inset: 0; pointer-events: none; mix-blend-mode: soft-light;
  background: radial-gradient(circle at var(--gx, 50%) var(--gy, 50%), rgba(255, 255, 255, 0.9), transparent 45%), linear-gradient(115deg, transparent 30%, rgba(160, 230, 255, 0.35) 45%, rgba(255, 160, 220, 0.35) 55%, transparent 70%); }

/* moon */
.moon { align-items: stretch; }
.moon-wrap { flex: 1; display: grid; place-items: center; padding: 14px 0; }
.moon-canvas { width: min(230px, 60vw); aspect-ratio: 1; filter: drop-shadow(0 0 50px rgba(255, 240, 210, 0.16)); }
.moon-ctl { display: grid; gap: 10px; }
.moon-label { display: flex; justify-content: space-between; align-items: baseline; }
.moon-label b { font: 700 20px var(--display); }
.moon-label span { font: 500 12px var(--mono); color: var(--mute); letter-spacing: 0.1em; }
.moon-ctl input { -webkit-appearance: none; appearance: none; width: 100%; height: 26px; background: transparent; cursor: pointer; }
.moon-ctl input::-webkit-slider-runnable-track { height: 2px; background: linear-gradient(90deg, #222, #eee 50%, #222); border-radius: 2px; }
.moon-ctl input::-moz-range-track { height: 2px; background: linear-gradient(90deg, #222, #eee 50%, #222); }
.moon-ctl input::-webkit-slider-thumb { -webkit-appearance: none; width: 18px; height: 18px; margin-top: -8px; border-radius: 50%; background: #fff3dc; box-shadow: 0 0 14px rgba(255, 230, 190, 0.8); }
.moon-ctl input::-moz-range-thumb { width: 18px; height: 18px; border: 0; border-radius: 50%; background: #fff3dc; }

/* swipe */
.deck { position: relative; flex: 1; min-height: 220px; margin: 18px 0 14px; }
.pcard { position: absolute; inset: 0; border-radius: 16px; overflow: hidden; background: #1a1a20; box-shadow: 0 20px 40px -16px rgba(0, 0, 0, 0.8); transition: transform .45s var(--ease); touch-action: pan-y; user-select: none; }
.pcard.top { cursor: grab; }
.pcard.top:active { cursor: grabbing; }
.pcard img { width: 100%; height: 100%; object-fit: cover; pointer-events: none; }
.stamp { position: absolute; top: 18px; padding: 4px 12px; border: 2.5px solid; border-radius: 8px; font: 800 20px var(--display); letter-spacing: 0.12em; transform: rotate(-12deg); }
.stamp.keep { left: 16px; color: #7ef0a6; border-color: #7ef0a6; }
.stamp.drop { right: 16px; color: #ff7a7a; border-color: #ff7a7a; transform: rotate(12deg); }
.done { position: absolute; inset: 0; display: grid; place-items: center; align-content: center; gap: 14px; text-align: center; border: 1px dashed var(--line-2); border-radius: 16px; color: var(--dim); font-size: 13px; }
.done b { display: block; font: 700 22px var(--display); color: var(--text); margin-bottom: 4px; }
.swipe-ctl { display: flex; align-items: center; justify-content: space-between; }
.swipe-ctl span { font: 500 12px var(--mono); color: var(--mute); }
.swipe-ctl button { width: 46px; height: 46px; border-radius: 50%; border: 1px solid var(--line-2); font-size: 16px; color: #ff8a8a; transition: transform .3s var(--ease), background .3s; }
.swipe-ctl button.k { color: #7ef0a6; }
.swipe-ctl button:hover { transform: scale(1.08); background: rgba(255, 255, 255, 0.05); }

/* book */
.tome { position: relative; flex: 1; min-height: 240px; margin: 20px auto 6px; width: 72%; perspective: 1400px; }
.tome .page, .tome .cover { position: absolute; inset: 0; border-radius: 4px 12px 12px 4px; }
.page { display: flex; flex-direction: column; gap: 6px; padding: 12px; background: #f3ede2; color: #3a3027; text-align: left; box-shadow: 0 30px 50px -20px rgba(0, 0, 0, 0.8); }
.page img { width: 100%; height: 55%; object-fit: cover; border-radius: 3px; }
.pg-t { font: 700 14px var(--display); margin-top: 4px; }
.pg-d { font: 500 10px var(--mono); color: #8a7a68; }
.pg-l { font: 13px/1.6 var(--display); color: #5a4a3a; }
.cover { display: flex; flex-direction: column; justify-content: center; align-items: center; gap: 8px; transform-origin: left center; transition: transform 1.2s var(--ease); backface-visibility: hidden;
  background: radial-gradient(circle at 30% 20%, #5a2a1f, #2a120d 70%); box-shadow: inset 6px 0 10px rgba(0, 0, 0, 0.5), 0 30px 50px -20px rgba(0, 0, 0, 0.8); border-left: 8px solid #1e0c08; }
.cover::after { content: ''; position: absolute; inset: 14px; border: 1px solid rgba(232, 196, 130, 0.45); border-radius: 4px 8px 8px 4px; }
.c-t { font: 800 26px var(--display); letter-spacing: 0.24em; color: #e8c482; padding-left: 0.24em; }
.c-s { font: 500 11px var(--mono); color: rgba(232, 196, 130, 0.75); letter-spacing: 0.16em; }
.c-m { position: absolute; bottom: 26px; font: 500 9px var(--mono); letter-spacing: 0.4em; color: rgba(232, 196, 130, 0.5); }
.book:hover .tome:not(.open) .cover { transform: rotateY(-22deg); }
.tome.open .cover { transform: rotateY(-155deg); }
.tap { text-align: center; font: 500 11px var(--mono); letter-spacing: 0.14em; color: var(--mute); }

/* on this day */
.mem-stack { position: relative; flex: 1; min-height: 220px; margin: 22px 10px 16px; }
.m { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; border-radius: 14px; border: 5px solid #f3ede2; box-shadow: 0 20px 40px -14px rgba(0, 0, 0, 0.8); transition: transform 1s var(--ease), opacity 1s var(--ease); }
.m.p0 { transform: rotate(-3deg); z-index: 3; }
.m.p1 { transform: rotate(5deg) translate(12px, -6px) scale(0.95); z-index: 2; opacity: 0.85; }
.m.p2 { transform: rotate(-8deg) translate(-14px, -10px) scale(0.9); z-index: 1; opacity: 0.6; }
.m.p3 { transform: rotate(0) translateY(40px) scale(0.85); opacity: 0; z-index: 0; }
.mem-date { font: 500 12px var(--mono); color: var(--mute); letter-spacing: 0.06em; }

/* agent */
.agent { display: grid; grid-template-columns: 0.85fr 1.15fr; gap: 24px; align-items: center; }
.term { border-radius: 14px; background: #08080b; border: 1px solid var(--line-2); overflow: hidden; font: 12.5px/1.75 var(--mono); box-shadow: 0 30px 60px -30px rgba(0, 0, 0, 0.9); }
.term-bar { display: flex; align-items: center; gap: 6px; height: 34px; padding: 0 12px; border-bottom: 1px solid var(--line); }
.term-bar i { width: 9px; height: 9px; border-radius: 50%; background: #2c2c34; }
.term-bar span { margin-left: 8px; font-size: 11px; color: var(--mute); }
.term-body { padding: 14px 16px 18px; min-height: 200px; }
.term-body p { display: flex; gap: 10px; opacity: 0; transform: translateY(6px); transition: opacity .4s, transform .4s var(--ease); }
.term-body p.show { opacity: 1; transform: none; }
.term-body b { flex: none; width: 12px; font-weight: 500; }
.user { color: var(--text); margin-bottom: 6px; }
.user b { color: var(--amber); }
.tool { color: var(--cyan); }
.ok { color: var(--dim); padding-left: 22px; }
.ok b { color: #7ef0a6; }
.cur i { display: inline-block; width: 8px; height: 15px; background: var(--amber); animation: blink 1s steps(2) infinite; }
@keyframes blink { 50% { opacity: 0; } }

/* platforms */
.plats { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; margin-top: auto; padding-top: 22px; }
.plats li { padding: 14px 16px; border-radius: 14px; border: 1px solid var(--line); background: rgba(255, 255, 255, 0.02); transition: border-color .3s, transform .4s var(--ease); }
.plats li:hover { border-color: rgba(var(--amber-rgb), 0.5); transform: translateY(-2px); }
.plats b { display: block; font-size: 15px; font-weight: 650; }
.plats small { font-size: 12px; color: var(--mute); }

@media (max-width: 1080px) {
  .w7, .w5 { grid-column: span 12; }
  .w4 { grid-column: span 6; }
  .w4:last-of-type { grid-column: span 12; }
}
@media (max-width: 720px) {
  .bento { gap: 12px; }
  .w4 { grid-column: span 12; }
  .cell { min-height: 0; }
  .tickets, .agent { grid-template-columns: 1fr; }
  .ticket-stage { height: 260px; }
  .ticket { width: 300px; transform: rotate(-2deg) scale(0.92); }
  .back { width: 220px; height: 130px; }
  .deck { min-height: 300px; }
  .mem-stack { min-height: 240px; }
  .tome { min-height: 260px; width: 78%; }
}
</style>
