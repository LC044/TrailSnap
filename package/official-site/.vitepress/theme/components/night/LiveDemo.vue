<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import DemoEmbed from '../DemoEmbed.vue'

const views = [
  { key: 'home', label: '时间轴', path: '/', note: '按日期浏览全部照片，人物、地点、场景自动归类' },
  { key: 'search', label: '搜索', path: '/search?q=海边日落', note: '用一句话描述画面，语义搜索照片' },
  { key: 'map', label: '足迹', path: '/footprint', note: '3D 地球、城市点亮与足迹拼图' },
  { key: 'swipe', label: '断舍离', path: '/swipe-filter', note: '左右滑动筛选照片，演示站操作不会删除任何文件' },
]
const current = ref(0)
const live = ref(false)
const root = ref<HTMLElement>()
const stage = ref<HTMLElement>()
const p = ref(0)
let io: IntersectionObserver | undefined
let raf = 0

function onScroll() {
  if (raf) return
  raf = requestAnimationFrame(() => {
    raf = 0
    const el = root.value
    if (!el) return
    const r = el.getBoundingClientRect()
    const vh = window.innerHeight
    // 0 when the section top reaches the bottom of the viewport, 1 when the window is centred
    p.value = Math.max(0, Math.min(1, (vh - r.top) / (vh * 0.95)))
  })
}
function pick(i: number) { current.value = i }
function onKey(e: KeyboardEvent, i: number) {
  if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return
  e.preventDefault()
  const n = (i + (e.key === 'ArrowRight' ? 1 : views.length - 1)) % views.length
  pick(n)
  root.value?.querySelector<HTMLButtonElement>(`#demo-tab-${n}`)?.focus()
}

onMounted(() => {
  window.addEventListener('scroll', onScroll, { passive: true })
  onScroll()
  // leaving the section hands scrolling back to the page
  io = new IntersectionObserver(([e]) => { if (!e.isIntersecting) live.value = false }, { threshold: 0 })
  if (stage.value) io.observe(stage.value)
})
onBeforeUnmount(() => { window.removeEventListener('scroll', onScroll); io?.disconnect(); cancelAnimationFrame(raf) })
</script>

<template>
  <section id="demo" ref="root" class="demo" :style="{ '--p': p }">
    <div class="nh-wrap">
      <div class="nh-head center head">
        <p class="nh-kicker" data-r><b>01</b> / Live demo</p>
      </div>

      <div ref="stage" class="window">
        <div class="chrome">
          <span class="dots" aria-hidden="true"><i></i><i></i><i></i></span>
          <div class="tabs" role="tablist" aria-label="切换演示页面">
            <button v-for="(v, i) in views" :id="`demo-tab-${i}`" :key="v.key" type="button" role="tab" :aria-selected="current === i" :tabindex="current === i ? 0 : -1" @click="pick(i)" @keydown="onKey($event, i)">{{ v.label }}</button>
          </div>
          <a class="open" :href="`https://demo.trailsnap.cn${views[current].path}`" target="_blank" rel="noopener">新窗口打开 ↗</a>
        </div>
        <div class="view" role="tabpanel" :aria-labelledby="`demo-tab-${current}`">
          <DemoEmbed :id="`nh-demo-${views[current].key}`" :key="views[current].key" :path="views[current].path" :title="`行影集在线演示 · ${views[current].label}`" />
          <button v-if="!live" type="button" class="cover" @click="live = true">
            <span class="play"><i aria-hidden="true">▶</i>点击开始体验</span>
          </button>
        </div>
        <div class="foot">
          <span class="url"><i aria-hidden="true"></i>demo.trailsnap.cn{{ views[current].path === '/' ? '' : views[current].path }}</span>
          <span class="note">{{ views[current].note }}</span>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.demo { position: relative; padding: clamp(90px, 12vw, 150px) 0 clamp(80px, 10vw, 130px); }
.demo::before { content: ''; position: absolute; left: 50%; top: 40%; width: 90vw; height: 60vw; transform: translateX(-50%); background: radial-gradient(ellipse, rgba(255, 140, 70, 0.09), transparent 62%); pointer-events: none; }
.head { margin-bottom: clamp(36px, 5vw, 64px); }
.window { --s: calc(0.86 + var(--p) * 0.14); position: relative; border-radius: 20px; overflow: hidden; background: #0b0b0f; border: 1px solid var(--line-2);
  transform: perspective(1600px) rotateX(calc((1 - var(--p)) * 16deg)) scale(var(--s)); transform-origin: 50% 0;
  box-shadow: 0 80px 160px -60px rgba(0, 0, 0, 0.95), 0 0 0 1px rgba(255, 255, 255, 0.03) inset, 0 -20px 120px -40px rgba(255, 140, 70, calc(var(--p) * 0.35)); will-change: transform; }
.chrome { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; height: 52px; padding: 0 14px; border-bottom: 1px solid var(--line); background: #101015; }
.dots { display: flex; gap: 7px; }
.dots i { width: 11px; height: 11px; border-radius: 50%; background: #2a2a32; }
.dots i:nth-child(1) { background: #ff6159; } .dots i:nth-child(2) { background: #ffbd2e; } .dots i:nth-child(3) { background: #28c941; }
.tabs { display: flex; gap: 2px; padding: 3px; border-radius: 12px; background: rgba(255, 255, 255, 0.04); border: 1px solid var(--line); }
.tabs button { height: 32px; padding: 0 16px; border-radius: 9px; font-size: 13px; color: var(--mute); transition: color .3s, background .3s; }
.tabs button:hover { color: var(--text); }
.tabs button[aria-selected='true'] { color: #1a0d03; background: var(--amber); font-weight: 600; }
.open { justify-self: end; font-size: 12.5px; color: var(--dim); }
.open:hover { color: var(--amber); }
.view { position: relative; height: min(76vh, 760px); background: #f4f5f8; }
.view :deep(iframe) { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; }
.cover { position: absolute; inset: 0; display: grid; place-content: center; justify-items: center; gap: 12px; background: linear-gradient(180deg, rgba(7, 7, 10, 0) 40%, rgba(7, 7, 10, 0.55)); cursor: pointer; transition: background .4s; }
.cover:hover { background: linear-gradient(180deg, rgba(7, 7, 10, 0.1) 30%, rgba(7, 7, 10, 0.65)); }
.play { display: inline-flex; align-items: center; gap: 12px; height: 56px; padding: 0 26px 0 10px; border-radius: 999px; font-weight: 600; color: #1a0d03; background: var(--grad); box-shadow: 0 20px 50px -12px rgba(255, 110, 60, 0.7); transition: transform .5s var(--ease); }
.play i { display: grid; place-items: center; width: 38px; height: 38px; border-radius: 50%; background: rgba(26, 13, 3, 0.14); font-style: normal; font-size: 12px; }
.cover:hover .play { transform: scale(1.05); }
.cover small { font-size: 12px; color: rgba(255, 255, 255, 0.85); text-shadow: 0 1px 8px rgba(0, 0, 0, 0.6); }
.foot { display: flex; justify-content: space-between; gap: 20px; align-items: center; height: 46px; padding: 0 18px; border-top: 1px solid var(--line); font-size: 12.5px; color: var(--mute); background: #101015; }
.url { font-family: var(--mono); display: inline-flex; align-items: center; gap: 8px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.url i { width: 7px; height: 7px; border-radius: 50%; background: var(--cyan); box-shadow: 0 0 8px var(--cyan); flex: none; }

@media (max-width: 860px) {
  .window { --s: 1; transform: none; border-radius: 18px; }
  .chrome { grid-template-columns: 1fr; height: auto; padding: 10px; gap: 8px; }
  .dots, .open { display: none; }
  .tabs { overflow-x: auto; scrollbar-width: none; }
  .tabs button { flex: 1; padding: 0 10px; }
  .view { height: 72svh; }
  .note { display: none; }
}
</style>
