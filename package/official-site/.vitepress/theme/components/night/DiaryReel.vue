<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

const days = [
  { date: '10.01', place: '苏州', spot: '平江路', main: 'suzhou-pingjianglu', subs: ['suzhou-lantern', 'suzhou-garden-mist'], quote: '倒影里的建筑，比岸边更稳当些。', desc: '园林里的雾气把石桥藏得若隐若现，白墙黛瓦倒映在墨色水面，安静得可以听见树叶落下的声音。' },
  { date: '10.02', place: '黄山', spot: '呈坎古镇', main: 'huangshan-lanterns', subs: ['huangshan-firework', 'huangshan-fish-lamp'], quote: '夜色被烟火烫出了人间的颜色。', desc: '国庆的烟花在呈坎夜空绽放，龙形灯笼和满河灯火把整个古镇点得透亮。拍到内存卡警告也舍不得停手。' },
  { date: '10.03', place: '景德镇', spot: '瓷都夜市', main: 'jingdezhen-night-street', subs: ['jingdezhen-ceramics', 'jingdezhen-cups'], quote: '这些红唇小杯子，把日常摆成了戏台。', desc: '夜市热闹得像不要钱，那些夸张表情的陶瓷杯真是让人走不动路——最后买了三个回家。', portrait: true },
  { date: '10.05', place: '舟山', spot: '跨海大桥', main: 'zhoushan-sunrise', subs: ['zhoushan-seaside', 'zhoushan-bridge-moon'], quote: '大桥沉默地托举着太阳升起。', desc: '在海边坐到月亮爬上来，大桥的灯把海面切成一块一块的。两个人并排坐着，什么都不用说。' },
]
const marks = ['序', ...days.map((d) => d.date), '10.07']

const root = ref<HTMLElement>()
const track = ref<HTMLElement>()
const pinned = ref(false)
const progress = ref(0)
const seen = ref<Set<number>>(new Set())
let distance = 0
let mq: MediaQueryList | undefined

function measure() {
  const el = root.value, tr = track.value
  if (!el || !tr) return
  pinned.value = !!mq?.matches
  if (!pinned.value) { el.style.height = ''; tr.style.transform = ''; return }
  distance = tr.scrollWidth - window.innerWidth
  el.style.height = `${distance + window.innerHeight}px`
  onScroll()
}
function checkSeen() {
  const vw = window.innerWidth
  track.value?.querySelectorAll<HTMLElement>('[data-i]').forEach((el) => {
    const r = el.getBoundingClientRect()
    const visible = Math.min(r.right, vw) - Math.max(r.left, 0)
    const i = Number(el.dataset.i)
    if (visible > Math.min(r.width, vw) * 0.55 && r.top < window.innerHeight && r.bottom > 0 && !seen.value.has(i)) seen.value = new Set(seen.value).add(i)
  })
}
function onScroll() {
  if (!pinned.value || !root.value || !track.value) { checkSeen(); return }
  const rect = root.value.getBoundingClientRect()
  const p = Math.max(0, Math.min(1, -rect.top / Math.max(1, distance)))
  progress.value = p
  track.value.style.transform = `translate3d(${-p * distance}px,0,0)`
  checkSeen()
}
function onTrackScroll() {
  if (pinned.value || !track.value) return
  const t = track.value
  progress.value = t.scrollLeft / Math.max(1, t.scrollWidth - t.clientWidth)
  checkSeen()
}

onMounted(() => {
  mq = window.matchMedia('(min-width: 900px) and (prefers-reduced-motion: no-preference)')
  mq.addEventListener('change', measure)
  measure()
  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('resize', measure)
  // images load late; re-measure once they settle
  setTimeout(measure, 800)
})
onBeforeUnmount(() => {
  window.removeEventListener('scroll', onScroll); window.removeEventListener('resize', measure)
  mq?.removeEventListener('change', measure)
})
</script>

<template>
  <section id="diary" ref="root" class="diary" :class="{ pinned }">
    <div class="stick">
      <div ref="track" class="track" @scroll.passive="onTrackScroll">
        <article class="card intro">
          <p class="nh-kicker"><b>04</b> / Travel diary</p>
          <h2 class="nh-h2">AI 把一段旅程，<br><em>写成游记。</em></h2>
          <p class="nh-lead">选中一段日期，行影集读取照片的时间、地点和画面内容，自动配文排版，生成一篇可以分享、导出、反复重读的图文游记。</p>
          <div class="trip">
            <p class="t-title">国庆七日</p>
            <p class="t-meta">2025.10.01 — 10.07 · 五城漫游记</p>
            <p class="t-route">苏州 <i>→</i> 黄山 <i>→</i> 景德镇 <i>→</i> 舟山 <i>→</i> 上海</p>
          </div>
          <p class="hint" aria-hidden="true"><span>继续滚动，翻阅这一程</span><i>⟶</i></p>
        </article>

        <article v-for="(d, i) in days" :key="d.date" class="card day" :class="{ seen: seen.has(i), portrait: d.portrait }" :data-i="i">
          <figure class="main"><img :src="`/home/d/${d.main}.webp`" :alt="`${d.place} ${d.spot}`" loading="lazy"><span class="tag">{{ d.place }} · {{ d.spot }}</span></figure>
          <div class="text">
            <div class="head">
              <span class="date">{{ d.date }}</span>
              <span class="day-n">DAY {{ String(i + 1).padStart(2, '0') }}</span>
            </div>
            <h3>{{ d.place }}<small>{{ d.spot }}</small></h3>
            <blockquote>
              <span class="ai">✦ AI 配文</span>
              <p><span v-for="(c, k) in [...d.quote]" :key="k" :style="{ '--k': k }">{{ c }}</span></p>
            </blockquote>
            <p class="desc">{{ d.desc }}</p>
            <div class="subs">
              <img v-for="s in d.subs" :key="s" :src="`/home/d/${s}.webp`" alt="" loading="lazy">
            </div>
          </div>
        </article>

        <article class="card outro" :data-i="9">
          <div class="bg" aria-hidden="true"></div>
          <div class="o-in">
            <span class="date">10.07 · 上海 · 返程</span>
            <p class="o-quote">「假期太短，<br>下次还想去。」</p>
            <p class="o-sub">七天、五座城市，散落在相册里的照片，被整理成一篇可以反复重读的游记。</p>
            <a class="nh-btn primary" href="/examples/travel-diary-2025-golden-week.html" target="_blank" rel="noopener">打开完整游记 <span class="arr">↗</span></a>
          </div>
        </article>
      </div>

      <div class="timeline nh-wrap" aria-hidden="true">
        <span v-for="(m, i) in marks" :key="m" :class="{ on: progress >= i / (marks.length - 1) - 0.02 }">{{ m }}</span>
        <i class="line"><b :style="{ transform: `scaleX(${progress})` }"></b></i>
      </div>
    </div>
  </section>
</template>

<style scoped>
.diary { position: relative; padding: clamp(60px, 8vw, 100px) 0; }
.diary.pinned { padding: 0; }
.stick { position: relative; }
.pinned .stick { position: sticky; top: 0; height: 100vh; overflow: hidden; display: flex; flex-direction: column; justify-content: center; }
.track { display: flex; gap: clamp(16px, 2.4vw, 36px); padding: 0 max(20px, calc((100vw - 1240px) / 2)); overflow-x: auto; scroll-snap-type: x mandatory; scrollbar-width: none; -webkit-overflow-scrolling: touch; }
.track::-webkit-scrollbar { display: none; }
.pinned .track { overflow: visible; will-change: transform; width: max-content; }
.card { flex: none; scroll-snap-align: center; position: relative; height: min(72vh, 680px); border-radius: var(--radius); }

.intro { width: min(600px, 86vw); display: flex; flex-direction: column; justify-content: center; gap: 24px; padding-right: 40px; }
.intro .nh-h2 { font-size: clamp(34px, 4vw, 60px); }
.trip { margin-top: 10px; padding: 20px 22px; border-radius: 18px; border: 1px solid var(--line); background: rgba(255, 255, 255, 0.025); }
.t-title { font: 700 24px var(--display); }
.t-meta { font: 500 12px var(--mono); color: var(--mute); letter-spacing: 0.08em; margin-top: 4px; }
.t-route { margin-top: 12px; font-size: 14px; color: var(--dim); }
.t-route i { font-style: normal; color: var(--amber); margin: 0 4px; }
.hint { display: flex; align-items: center; gap: 12px; font: 500 12px var(--mono); letter-spacing: 0.14em; color: var(--mute); }
.hint i { font-style: normal; color: var(--amber); animation: nudge 1.6s var(--ease-io) infinite; }
@keyframes nudge { 50% { transform: translateX(8px); } }

.day { width: min(1000px, 78vw); display: grid; grid-template-columns: 1.3fr 1fr; gap: 0; overflow: hidden; background: #0f0f14; border: 1px solid var(--line); }
.day.portrait { grid-template-columns: 0.9fr 1fr; }
.main { position: relative; overflow: hidden; }
.main img { width: 100%; height: 100%; object-fit: cover; transform: scale(1.12); transition: transform 1.8s var(--ease); }
.seen .main img { transform: scale(1); }
.main .tag { position: absolute; left: 16px; top: 16px; padding: 6px 12px; border-radius: 999px; font-size: 12px; background: rgba(0, 0, 0, 0.45); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); border: 1px solid rgba(255, 255, 255, 0.15); }
.text { display: flex; flex-direction: column; padding: clamp(22px, 2.6vw, 40px); min-width: 0; }
.head { display: flex; justify-content: space-between; align-items: baseline; }
.date { font: 300 clamp(40px, 4.6vw, 68px)/1 var(--mono); letter-spacing: -0.04em; color: var(--text); }
.day-n { font: 500 11px var(--mono); letter-spacing: 0.2em; color: var(--amber); }
.text h3 { margin-top: 16px; font: 700 clamp(26px, 2.4vw, 34px)/1.2 var(--display); }
.text h3 small { margin-left: 10px; font: 500 15px var(--sans); color: var(--mute); }
blockquote { margin-top: 18px; padding: 16px 18px; border-radius: 14px; background: rgba(var(--amber-rgb), 0.06); border: 1px solid rgba(var(--amber-rgb), 0.16); }
.ai { font: 500 11px var(--mono); letter-spacing: 0.12em; color: var(--amber); }
blockquote p { margin-top: 6px; font: 600 clamp(17px, 1.5vw, 21px)/1.6 var(--display); }
blockquote p span { opacity: 0.08; transition: opacity .3s; transition-delay: calc(var(--k) * 45ms + 300ms); }
.seen blockquote p span { opacity: 1; }
.desc { margin-top: 16px; color: var(--dim); font-size: 14px; line-height: 1.85; }
.subs { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: auto; padding-top: 18px; }
.subs img { width: 100%; aspect-ratio: 4 / 3; object-fit: cover; border-radius: 10px; opacity: 0; transform: translateY(20px); transition: opacity 1s var(--ease), transform 1s var(--ease); }
.subs img:nth-child(2) { transition-delay: .12s; }
.seen .subs img { opacity: 1; transform: none; }

.outro { width: min(640px, 86vw); overflow: hidden; display: grid; place-items: center; text-align: center; border: 1px solid var(--line); }
.outro .bg { position: absolute; inset: 0; background: url('/home/d/hero-huizhou.webp') center / cover; filter: brightness(0.38) saturate(1.1); transform: scale(1.1); transition: transform 2.4s var(--ease); }
.outro.seen .bg, .seen .bg { transform: scale(1); }
.o-in { position: relative; display: flex; flex-direction: column; align-items: center; gap: 18px; padding: 30px; }
.o-in .date { font-size: 13px; letter-spacing: 0.1em; color: rgba(255, 255, 255, 0.75); font-family: var(--mono); }
.o-quote { font: 800 clamp(36px, 4vw, 58px)/1.25 var(--display); }
.o-sub { color: rgba(255, 255, 255, 0.75); max-width: 24em; font-size: 14.5px; }

.timeline { position: relative; display: flex; justify-content: space-between; margin-top: clamp(22px, 4vh, 40px); padding-top: 16px; font: 500 11px var(--mono); letter-spacing: 0.1em; color: var(--mute); }
.timeline span { position: relative; transition: color .4s; }
.timeline span::before { content: ''; position: absolute; left: 50%; top: -20px; width: 7px; height: 7px; margin-left: -3.5px; border-radius: 50%; background: #2a2a33; transition: background .4s, box-shadow .4s; }
.timeline span.on { color: var(--text); }
.timeline span.on::before { background: var(--amber); box-shadow: 0 0 12px var(--amber); }
.timeline .line { position: absolute; left: 0; right: 0; top: 0; height: 1px; background: var(--line-2); }
.timeline .line b { display: block; height: 100%; background: var(--amber); transform-origin: left; }

@media (max-width: 899px) {
  .card { height: auto; }
  .intro { width: 84vw; padding: 0 4px; gap: 18px; }
  .day, .day.portrait { width: 84vw; grid-template-columns: 1fr; grid-template-rows: 44vh auto; }
  .text { padding: 20px; }
  .date { font-size: 40px; }
  .outro { width: 84vw; min-height: 70vh; }
  .timeline { width: calc(100vw - 40px); }
  .timeline span { font-size: 10px; }
}
</style>
