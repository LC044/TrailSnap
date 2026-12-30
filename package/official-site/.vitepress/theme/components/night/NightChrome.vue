<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useData } from 'vitepress'
import './night.css'

const props = withDefaults(defineProps<{ current?: 'home' | 'download' | 'cli' }>(), { current: 'home' })
const { lang } = useData()
const en = computed(() => lang.value.startsWith('en'))
const menuOpen = ref(false)
const scrolled = ref(false)
const active = ref('')

const homeNav = [
  { id: 'demo', label: '在线演示' },
  { id: 'search', label: '以文搜图' },
  { id: 'atlas', label: '足迹地图' },
  { id: 'diary', label: '旅行游记' },
  { id: 'more', label: '更多玩法' },
  { id: 'install', label: '安装' },
]
const links = computed(() => {
  if (props.current === 'home') return [
    { href: '/annual-report', label: '年度报告', on: false },
    ...homeNav.map((n) => ({ href: `#${n.id}`, label: n.label, on: active.value === n.id })),
    { href: '/docs/guide/overview', label: '文档', on: false },
  ]
  const p = en.value ? '/en' : ''
  return [
    { href: `${p}/`, label: en.value ? 'Home' : '首页', on: false },
    { href: `${p}/download`, label: en.value ? 'Download' : '下载', on: props.current === 'download' },
    { href: '/cli', label: 'CLI', on: props.current === 'cli' },
    { href: `${p}/docs/guide/${en.value ? 'install' : 'overview'}`, label: en.value ? 'Docs' : '文档', on: false },
    { href: `${p}/docs/guide/changelog`, label: en.value ? 'Changelog' : '更新日志', on: false },
  ]
})
const ctaHref = computed(() => (props.current === 'download' ? 'https://demo.trailsnap.cn' : en.value ? '/en/download' : '/download'))
const ctaLabel = computed(() => (props.current === 'download' ? (en.value ? 'Live demo' : '在线体验') : en.value ? 'Download' : '下载'))
const ctaArrow = computed(() => (props.current === 'download' ? '↗' : '↓'))

let sectionIo: IntersectionObserver | undefined
function onScroll() { scrolled.value = window.scrollY > 30 }
function closeMenu() { menuOpen.value = false }
function onKey(e: KeyboardEvent) { if (e.key === 'Escape') closeMenu() }
watch(menuOpen, (open) => { document.body.style.overflow = open ? 'hidden' : '' })

onMounted(() => {
  onScroll()
  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('keydown', onKey)
  if (props.current === 'home') {
    sectionIo = new IntersectionObserver((entries) => {
      for (const e of entries) if (e.isIntersecting) active.value = e.target.id
    }, { rootMargin: '-45% 0px -50% 0px' })
    homeNav.forEach((n) => { const el = document.getElementById(n.id); if (el) sectionIo!.observe(el) })
  }
})
onBeforeUnmount(() => {
  window.removeEventListener('scroll', onScroll)
  window.removeEventListener('keydown', onKey)
  sectionIo?.disconnect()
  document.body.style.overflow = ''
})
</script>

<template>
  <div class="nh nh-chrome" :class="{ 'menu-open': menuOpen }">
    <header class="nh-header" :class="{ scrolled: scrolled || menuOpen }">
      <a class="nh-brand" :href="en ? '/en/' : '/'" aria-label="行影集首页">
        <img src="/logo.svg" alt="" width="32" height="32">
        <span><strong>行影集</strong><small>TRAILSNAP</small></span>
      </a>
      <nav class="nh-nav" aria-label="主导航">
        <a v-for="l in links" :key="l.href" :href="l.href" :class="{ on: l.on }" :aria-current="l.on ? 'page' : undefined">{{ l.label }}</a>
      </nav>
      <div class="nh-actions">
        <a class="nh-gh-star" href="https://github.com/LC044/TrailSnap" target="_blank" rel="noopener" aria-label="GitHub">
          <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2C6.48 2 2 6.48 2 12c0 4.42 2.87 8.17 6.84 9.49.5.09.68-.22.68-.48l-.01-1.7c-2.78.6-3.37-1.34-3.37-1.34-.45-1.15-1.11-1.46-1.11-1.46-.91-.62.07-.61.07-.61 1 .07 1.53 1.03 1.53 1.03.89 1.53 2.34 1.09 2.91.83.09-.65.35-1.09.64-1.34-2.22-.25-4.56-1.11-4.56-4.94 0-1.09.39-1.98 1.03-2.68-.1-.25-.45-1.27.1-2.65 0 0 .84-.27 2.75 1.03A9.56 9.56 0 0 1 12 6.8c.85 0 1.71.12 2.5.34 1.91-1.3 2.75-1.03 2.75-1.03.55 1.38.2 2.4.1 2.65.64.7 1.03 1.59 1.03 2.68 0 3.84-2.34 4.69-4.57 4.93.36.31.68.92.68 1.85l-.01 2.74c0 .27.18.58.69.48A10 10 0 0 0 22 12c0-5.52-4.48-10-10-10Z" /></svg>
          GitHub
        </a>
        <a class="nh-btn primary sm cta" :href="ctaHref" :target="ctaArrow === '↗' ? '_blank' : undefined" rel="noopener">{{ ctaLabel }} <span class="arr" aria-hidden="true">{{ ctaArrow }}</span></a>
        <button class="nh-menu-btn" type="button" :aria-expanded="menuOpen" aria-controls="nh-sheet" :aria-label="menuOpen ? '关闭菜单' : '打开菜单'" @click="menuOpen = !menuOpen"><i></i><i></i></button>
      </div>
    </header>

    <div id="nh-sheet" class="nh-sheet" :class="{ open: menuOpen }" :aria-hidden="!menuOpen" :inert="!menuOpen">
      <nav aria-label="移动端导航">
        <a v-for="(l, i) in links" :key="l.href" :href="l.href" :style="{ '--i': i }" @click="closeMenu"><small>0{{ i + 1 }}</small>{{ l.label }}</a>
      </nav>
      <div class="nh-sheet-foot">
        <a class="nh-btn primary" :href="en ? '/en/download' : '/download'" @click="closeMenu">{{ en ? 'Download' : '免费下载' }} <span class="arr">↓</span></a>
        <a class="nh-btn ghost" href="https://demo.trailsnap.cn" target="_blank" rel="noopener">{{ en ? 'Live demo' : '在线体验' }} <span class="arr">↗</span></a>
        <div class="row">
          <a href="https://github.com/LC044/TrailSnap" target="_blank" rel="noopener">GitHub ↗</a>
          <a href="https://feedback.trailsnap.cn/" target="_blank" rel="noopener">{{ en ? 'Feedback' : '需求反馈' }} ↗</a>
          <a href="/cli">CLI</a>
        </div>
      </div>
    </div>
  </div>
</template>
