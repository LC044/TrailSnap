<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

type Query = { q: string; tags: string[]; ids: number[]; keys: string[] }
const queries: Query[] = [
  { q: '海边的日落', tags: ['场景 · 海边', '时间 · 傍晚', '元素 · 太阳', '色调 · 暖橙'], ids: [6, 48, 52, 12, 30], keys: ['海', '日落', '夕阳', '日出', '沙滩', '太阳'] },
  { q: '灯笼和烟火', tags: ['元素 · 灯笼', '元素 · 烟花', '时间 · 夜晚', '氛围 · 节日'], ids: [37, 36, 38, 42, 45], keys: ['灯笼', '烟火', '烟花', '节', '孔明灯'] },
  { q: '积雪的山峰', tags: ['场景 · 山峰', '元素 · 积雪', '天气 · 晴朗'], ids: [35, 20, 34, 5, 31], keys: ['雪', '山', '峰'] },
  { q: '夜晚的城市', tags: ['场景 · 城市', '时间 · 夜晚', '元素 · 灯光'], ids: [16, 24, 33, 29, 47], keys: ['城市', '夜景', '夜', '灯光', '霓虹'] },
  { q: '湖面上的倒影', tags: ['场景 · 湖泊', '元素 · 倒影', '色调 · 青绿'], ids: [18, 7, 28, 21, 4], keys: ['湖', '倒影', '水', '河'] },
  { q: '江南古镇', tags: ['场景 · 古镇', '建筑 · 白墙黛瓦', '元素 · 水巷'], ids: [46, 26, 43, 45, 13], keys: ['古镇', '小巷', '园林', '江南', '苏州'] },
]

const root = ref<HTMLElement>()
const app = ref<HTMLElement>()
const input = ref('')
const current = ref(0)
const phase = ref<'idle' | 'typing' | 'searching' | 'done'>('idle')
const miss = ref(false)
const scores = ref<number[]>([])
let auto = true
let timers: ReturnType<typeof setTimeout>[] = []
let cycleTimer: ReturnType<typeof setTimeout> | undefined
let io: IntersectionObserver | undefined
let inView = false

const results = computed(() => queries[current.value].ids.map((id, i) => ({ id, src: `/home/p/${String(id).padStart(2, '0')}.webp`, score: scores.value[i] || 0 })))

function clearSteps() { timers.forEach(clearTimeout); timers = [] }
function clearCycle() { if (cycleTimer !== undefined) { clearTimeout(cycleTimer); cycleTimer = undefined } }
function clearAll() { clearSteps(); clearCycle() }
function later(fn: () => void, ms: number) { timers.push(setTimeout(fn, ms)) }

function preload(index: number) {
  if (typeof Image === 'undefined') return
  queries[index].ids.forEach((id) => {
    const img = new Image()
    img.src = `/home/p/${String(id).padStart(2, '0')}.webp`
  })
}

function fillScores(index: number) {
  const base = 0.9 + Math.random() * 0.06
  scores.value = queries[index].ids.map((_, i) => Math.max(0.6, base - i * (0.03 + Math.random() * 0.02)))
}

function scheduleNext(ms: number) {
  clearCycle()
  if (!auto || !inView) return
  cycleTimer = setTimeout(() => {
    cycleTimer = undefined
    next()
  }, ms)
}

function runSearch(index: number, keepScores = false) {
  clearAll()
  current.value = index
  miss.value = false
  phase.value = 'searching'
  preload(index)
  if (!keepScores) fillScores(index)
  later(() => { phase.value = 'done'; scheduleNext(5200) }, 650)
}
function typeInto(index: number) {
  clearAll()
  const text = queries[index].q
  current.value = index
  miss.value = false
  phase.value = 'typing'
  input.value = ''
  preload(index)
  fillScores(index)
  ;[...text].forEach((_, i) => later(() => { input.value = text.slice(0, i + 1) }, 90 + i * 85))
  later(() => runSearch(index, true), 160 + text.length * 85)
}
function next() { if (auto && inView) typeInto((current.value + 1) % queries.length) }
function pick(index: number) { auto = false; typeInto(index) }
function submit() {
  auto = false; clearAll()
  const text = input.value.trim()
  if (!text) return
  const hit = queries.findIndex((q) => q.keys.some((k) => text.includes(k)))
  if (hit < 0) { miss.value = true; phase.value = 'done'; return }
  runSearch(hit)
}
function onFocus() {
  auto = false
  clearAll()
  if (phase.value === 'typing') {
    input.value = queries[current.value].q
    phase.value = 'done'
  } else if (phase.value === 'searching') {
    phase.value = 'done'
  }
}

onMounted(() => {
  scores.value = queries[0].ids.map((_, i) => 0.94 - i * 0.04)
  if (!('IntersectionObserver' in window)) {
    inView = true
    typeInto(0)
    return
  }
  io = new IntersectionObserver(([e]) => {
    inView = e.isIntersecting
    if (inView) {
      if (auto && phase.value === 'idle') typeInto(0)
      else if (auto && phase.value === 'done') scheduleNext(1600)
    } else {
      clearCycle()
    }
  }, { threshold: 0.15 })
  const target = app.value || root.value
  if (target) io.observe(target)
})
onBeforeUnmount(() => { clearAll(); io?.disconnect() })
</script>

<template>
  <section id="search" ref="root" class="nh-section search">
    <div class="nh-wrap">
      <div class="nh-head center">
        <p class="nh-kicker" data-r><b>02</b> / Recall by words</p>
        <h2 class="nh-h2" data-r style="--d:80ms">记得画面，<em>以文搜图</em></h2>
        <p class="nh-lead" data-r style="--d:160ms">用一句话描述你记得的样子，搜索你想要的照片</p>
      </div>

      <div ref="app" class="app" data-r style="--d:200ms">
        <form class="bar" role="search" @submit.prevent="submit">
          <svg class="spark" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.5l1.9 5.6 5.6 1.9-5.6 1.9L12 17.5l-1.9-5.6L4.5 10l5.6-1.9z" /><path d="M19 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z" opacity=".6" /></svg>
          <label class="sr" for="nh-search">描述你想找的照片</label>
          <input id="nh-search" v-model="input" type="text" autocomplete="off" placeholder="描述你记得的画面…" @focus="onFocus">
          <i v-if="phase === 'typing'" class="caret" aria-hidden="true"></i>
          <button type="submit" class="go" aria-label="搜索">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="m16 16 4.5 4.5" /></svg>
          </button>
        </form>
        <div class="chips" role="group" aria-label="试试这些描述">
          <button v-for="(q, i) in queries" :key="q.q" type="button" :class="{ on: current === i && !miss }" @click="pick(i)">{{ q.q }}</button>
        </div>

        <div class="body">
          <aside class="ai">
            <p class="label">AI 理解为</p>
            <ul :key="current + phase" class="tags">
              <li v-for="(t, i) in queries[current].tags" :key="t" :style="{ '--i': i }" :class="{ show: phase === 'done' && !miss }">{{ t }}</li>
            </ul>
            <div class="stat">
              <p><b>{{ phase === 'done' && !miss ? '5' : '—' }}</b> 张相关照片</p>
            </div>
          </aside>
          <div class="results" aria-live="polite">
            <p v-if="miss" class="miss">演示库只收录了少量照片——试试上面的描述，或者在 <a href="https://demo.trailsnap.cn/search" target="_blank" rel="noopener">在线演示</a> 里搜索更多。</p>
            <template v-else>
              <div v-if="phase === 'searching' || phase === 'typing'" class="grid">
                <span v-for="n in 5" :key="'s' + n" class="cell skel" :class="`c${n - 1}`"></span>
              </div>
              <div v-else :key="current" class="grid">
                <figure v-for="(r, i) in results" :key="r.id" class="cell" :class="`c${i}`" :style="{ '--i': i }">
                  <img :src="r.src" alt="" :loading="phase === 'idle' ? 'lazy' : 'eager'" decoding="async">
                  <figcaption>
                    <span class="score">{{ i === 0 ? '最佳匹配 · ' : '' }}{{ Math.round(r.score * 100) }}%</span>
                    <i :style="{ '--s': r.score }"></i>
                  </figcaption>
                </figure>
              </div>
            </template>
          </div>
        </div>
      </div>
      <p class="foot-note" data-r>支持中文语义搜索、人物、地点、文字（OCR）与组合条件 · <a class="nh-link" href="https://demo.trailsnap.cn/search?q=海边日落" target="_blank" rel="noopener">在演示站亲自试试 <span>→</span></a></p>
    </div>
  </section>
</template>

<style scoped>
.search::before { content: ''; position: absolute; left: 50%; top: 30%; width: 80vw; height: 50vw; transform: translateX(-50%); background: radial-gradient(ellipse, rgba(var(--cyan-rgb), 0.06), transparent 60%); pointer-events: none; }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
.app { position: relative; max-width: 1080px; margin: 0 auto; padding: clamp(14px, 2vw, 22px); border-radius: 30px; background: linear-gradient(180deg, rgba(255, 255, 255, 0.05), rgba(255, 255, 255, 0.015)); border: 1px solid var(--line); box-shadow: 0 60px 120px -50px rgba(0, 0, 0, 0.9), inset 0 1px 0 rgba(255, 255, 255, 0.06); }
.bar { position: relative; display: flex; align-items: center; gap: 14px; height: 72px; padding: 0 10px 0 24px; border-radius: 20px; background: #0d0d12; border: 1px solid var(--line-2); transition: border-color .3s, box-shadow .3s; }
.bar:focus-within { border-color: rgba(var(--amber-rgb), 0.55); box-shadow: 0 0 0 6px rgba(var(--amber-rgb), 0.08); }
.spark { width: 24px; height: 24px; fill: var(--amber); flex: none; filter: drop-shadow(0 0 8px rgba(var(--amber-rgb), 0.6)); }
.bar input { flex: 1; min-width: 0; height: 100%; background: none; border: 0; outline: none; color: var(--text); font: 500 clamp(17px, 2vw, 22px) var(--sans); letter-spacing: 0.02em; }
.bar input::placeholder { color: var(--mute); }
.caret { position: absolute; display: none; }
.go { display: grid; place-items: center; width: 52px; height: 52px; border-radius: 15px; background: var(--grad); flex: none; transition: transform .4s var(--ease); }
.go:hover { transform: scale(1.05); }
.go svg { width: 22px; height: 22px; fill: none; stroke: #1a0d03; stroke-width: 2.2; stroke-linecap: round; }
.chips { display: flex; gap: 8px; overflow-x: auto; padding: 14px 2px 4px; scrollbar-width: none; }
.chips::-webkit-scrollbar { display: none; }
.chips button { flex: none; height: 34px; padding: 0 14px; border-radius: 999px; font-size: 13px; color: var(--dim); border: 1px solid var(--line); background: rgba(255, 255, 255, 0.02); transition: all .3s; }
.chips button:hover { color: var(--text); border-color: var(--line-2); }
.chips button.on { color: #1a0d03; background: var(--amber); border-color: var(--amber); }

.body { display: grid; grid-template-columns: 220px 1fr; gap: 18px; margin-top: 14px; }
.ai { display: flex; flex-direction: column; padding: 20px; border-radius: 18px; background: rgba(255, 255, 255, 0.025); border: 1px solid var(--line); }
.label { font: 500 11px var(--mono); letter-spacing: 0.2em; color: var(--mute); }
.tags { display: flex; flex-direction: column; gap: 8px; margin-top: 16px; }
.tags li { align-self: flex-start; padding: 6px 12px; border-radius: 10px; font-size: 13px; color: var(--cyan); background: rgba(var(--cyan-rgb), 0.08); border: 1px solid rgba(var(--cyan-rgb), 0.18); opacity: 0; transform: translateX(-10px); transition: opacity .5s var(--ease), transform .5s var(--ease); transition-delay: calc(var(--i) * 90ms); }
.tags li.show { opacity: 1; transform: none; }
.stat { margin-top: auto; padding-top: 24px; font-size: 13px; color: var(--dim); }
.stat b { font: 600 34px var(--display); color: var(--text); margin-right: 4px; }
.stat .dim { margin-top: 6px; color: var(--mute); font-size: 12px; line-height: 1.7; }

.results { position: relative; min-height: 360px; }
.grid { display: grid; grid-template-columns: repeat(4, 1fr); grid-template-rows: repeat(2, 180px); gap: 10px; }
.cell { position: relative; overflow: hidden; border-radius: 14px; background: #15151b; animation: pop .8s var(--ease) both; animation-delay: calc(var(--i, 0) * 80ms); }
.cell.c0 { grid-column: span 2; grid-row: span 2; }
.cell img { width: 100%; height: 100%; object-fit: cover; transition: transform 1.2s var(--ease); }
.cell:hover img { transform: scale(1.06); }
.cell figcaption { position: absolute; left: 0; right: 0; bottom: 0; padding: 30px 12px 10px; background: linear-gradient(transparent, rgba(0, 0, 0, 0.7)); }
.score { font: 500 11.5px var(--mono); color: #fff; letter-spacing: 0.04em; }
.cell.c0 .score { color: var(--amber); }
.cell figcaption i { display: block; height: 2px; margin-top: 6px; border-radius: 2px; background: rgba(255, 255, 255, 0.15); position: relative; overflow: hidden; }
.cell figcaption i::after { content: ''; position: absolute; inset: 0; background: var(--grad); transform-origin: left; transform: scaleX(var(--s)); animation: bar 1.2s var(--ease) both; animation-delay: calc(var(--i, 0) * 80ms + 200ms); }
.skel { animation: none; background: linear-gradient(100deg, #131319 30%, #1d1d25 50%, #131319 70%) 0 0 / 300% 100%; animation: shimmer 1.1s linear infinite; }
@keyframes shimmer { from { background-position: 100% 0; } to { background-position: -200% 0; } }
@keyframes pop { from { opacity: 0; transform: scale(0.9) translateY(14px); filter: blur(10px); } to { opacity: 1; transform: none; filter: none; } }
@keyframes bar { from { transform: scaleX(0); } }
.miss { display: grid; place-items: center; height: 100%; min-height: 360px; padding: 30px; text-align: center; color: var(--dim); border: 1px dashed var(--line-2); border-radius: 16px; }
.miss a { color: var(--amber); }
.foot-note { margin-top: 28px; text-align: center; color: var(--mute); font-size: 13.5px; }

@media (max-width: 860px) {
  .body { grid-template-columns: 1fr; }
  .ai { padding: 14px; }
  .tags { flex-direction: row; flex-wrap: wrap; margin-top: 10px; }
  .stat { display: none; }
  .bar { height: 60px; padding-left: 16px; gap: 10px; }
  .go { width: 44px; height: 44px; border-radius: 12px; }
  .grid { grid-template-columns: 1fr 1fr; grid-template-rows: 200px 120px 120px; gap: 8px; }
  .cell.c0 { grid-column: span 2; grid-row: span 1; }
  .results { min-height: 456px; }
  .app { border-radius: 24px; }
}
</style>
