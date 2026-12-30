<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import NightChrome from './NightChrome.vue'
import HeroTunnel from './HeroTunnel.vue'
import AnnualPreview from './AnnualPreview.vue'
import LiveDemo from './LiveDemo.vue'
import SearchDemo from './SearchDemo.vue'
import FootprintAtlas from './FootprintAtlas.vue'
import DiaryReel from './DiaryReel.vue'
import Collections from './Collections.vue'
import PrivacyOrbit from './PrivacyOrbit.vue'
import InstallTerminal from './InstallTerminal.vue'
import ContactFooter from '../ContactFooter.vue'
import './night.css'

const root = ref<HTMLElement>()
const showDock = ref(false)
const version = ref('')

let ticking = false
let io: IntersectionObserver | undefined

function onScroll() {
  if (ticking) return
  ticking = true
  requestAnimationFrame(() => {
    ticking = false
    const y = window.scrollY, vh = window.innerHeight
    showDock.value = y > vh * 0.75 && y < document.documentElement.scrollHeight - vh * 1.6
  })
}

onMounted(() => {
  window.addEventListener('scroll', onScroll, { passive: true })
  onScroll()
  io = new IntersectionObserver((entries) => {
    for (const e of entries) if (e.isIntersecting) { e.target.classList.add('in'); io?.unobserve(e.target) }
  }, { rootMargin: '0px 0px -12% 0px' })
  root.value?.querySelectorAll('[data-r]').forEach((el) => io!.observe(el))
  fetch('/version.json').then((r) => r.json()).then((list) => { version.value = list?.[list.length - 1]?.version || '' }).catch(() => {})
})
onBeforeUnmount(() => {
  window.removeEventListener('scroll', onScroll)
  io?.disconnect()
})
</script>

<template>
  <div ref="root" class="nh">
    <div class="nh-grain" aria-hidden="true"></div>
    <NightChrome current="home" />

    <main>
      <HeroTunnel :version="version" />
      <AnnualPreview />
      <LiveDemo />
      <SearchDemo />
      <FootprintAtlas />
      <DiaryReel />
      <Collections />

      <section id="privacy" class="nh-section">
        <div class="nh-wrap nh-privacy-grid">
          <div>
            <div class="nh-head" style="margin-bottom:0">
              <p class="nh-kicker" data-r><b>07</b> / Your home, your rules</p>
              <h2 class="nh-h2 sm" data-r style="--d:80ms">照片不必上云，<br><em>就住在你家。</em></h2>
              <p class="nh-lead" data-r style="--d:160ms">行影集运行在你自己的电脑或 NAS 上。原图留在原来的文件夹，索引、人脸、地图，全都在本地完成。</p>
            </div>
            <ol class="nh-points">
              <li data-r><span>01</span><h3>原片不搬家</h3><p>直接挂载已有照片目录，不复制、不改写原始文件，备份策略照旧。</p></li>
              <li data-r style="--d:80ms"><span>02</span><h3>AI 由你决定</h3><p>可以完全使用本地模型；接入外部大模型服务时，相关照片或文本会发送给你所选的服务商。</p></li>
              <li data-r style="--d:160ms"><span>03</span><h3>开源，可审计</h3><p>AGPL-3.0 开源协议，每一行代码都公开在 GitHub，你随时能看到它在做什么。</p></li>
            </ol>
          </div>
          <PrivacyOrbit />
        </div>
      </section>

      <InstallTerminal />

      <section id="start" class="nh-finale">
        <span class="halo" aria-hidden="true"></span>
        <div class="nh-wrap">
          <p class="nh-kicker" data-r style="justify-content:center"><b>09</b> / The next chapter</p>
          <h2 class="big" data-r style="--d:80ms">行影集</h2>
          <p class="line" data-r style="--d:160ms">下一段旅程，从整理上一段开始。</p>
          <p class="sub" data-r style="--d:220ms">免费、开源，支持 Windows、macOS、Linux、飞牛 fnOS、Docker 与 Android。</p>
          <div class="acts" data-r style="--d:280ms">
            <a class="nh-btn primary" href="/download">免费下载 <span class="arr">↓</span></a>
            <a class="nh-btn ghost" href="https://demo.trailsnap.cn" target="_blank" rel="noopener">先在线体验 <span class="arr">↗</span></a>
            <a class="nh-btn ghost" href="https://github.com/LC044/TrailSnap" target="_blank" rel="noopener">GitHub Star <span class="arr">★</span></a>
          </div>
          <div class="meta" data-r style="--d:340ms"><span>OPEN SOURCE</span><span>SELF-HOSTED</span><span>AGPL-3.0</span><span>YOURS, ALWAYS</span></div>
        </div>
      </section>
    </main>

    <ContactFooter />

    <div class="nh-dock" :class="{ show: showDock }">
      <a href="https://demo.trailsnap.cn" target="_blank" rel="noopener">在线体验 ↗</a>
      <a class="p" href="/download">免费下载 ↓</a>
    </div>
  </div>
</template>
