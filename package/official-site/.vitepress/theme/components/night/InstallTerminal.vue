<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

type Tab = { key: string; label: string; hint: string; cmd: string[]; out: string[]; link: { href: string; text: string } }
const tabs: Tab[] = [
  { key: 'nas', label: 'NAS · Linux', hint: '支持 Docker Compose 的 NAS、家庭服务器或 Linux / macOS', cmd: ['curl -fsSL https://trailsnap.cn/install.sh | bash'],
    out: ['› 检查 Docker 环境 ……… ok', '› 照片目录  /volume1/photos', '› 访问端口  3180 · 模式 CPU', '› 拉取镜像并启动服务 ……… done', '✓ 健康检查通过', '➜ 打开 http://<服务器 IP>:3180'], link: { href: '/docs/guide/docker/', text: 'NAS 部署指南' } },
  { key: 'win', label: 'Windows', hint: '在 Windows 上用 Docker 部署，或直接下载桌面版', cmd: ['irm https://trailsnap.cn/install.ps1 -OutFile install.ps1', 'powershell -ExecutionPolicy Bypass -File .\\install.ps1'],
    out: ['› 检查 Docker Desktop ……… ok', '› 照片目录  D:\\Photos', '› 生成 .env 与 docker-compose.yml', '✓ 健康检查通过', '➜ 打开 http://localhost:3180'], link: { href: '/docs/guide/docker/windows', text: 'Windows 部署说明' } },
  { key: 'fnos', label: '飞牛 fnOS', hint: '飞牛 x86 NAS 可直接使用 .fpk 安装包', cmd: ['应用中心 → 手动安装 → 选择 trailsnap.fpk'],
    out: ['› 填写访问端口', '› 选择照片目录与数据目录', '✓ 安装完成，在桌面打开行影集'], link: { href: '/docs/guide/fnos', text: '飞牛安装教程' } },
  { key: 'desk', label: '桌面版', hint: 'Windows · macOS · Linux，下载安装即可使用', cmd: ['下载安装包 → 双击安装 → 添加照片文件夹'],
    out: ['› 自动识别当前系统', '› 安装包 / 便携版 / AppImage / deb', '✓ 打开即用，无需配置服务器'], link: { href: '/download', text: '前往下载页' } },
]
const current = ref(0)
const typed = ref(0)
const shownOut = ref(0)
const copied = ref(false)
const root = ref<HTMLElement>()
let timers: ReturnType<typeof setTimeout>[] = []
let started = false
let io: IntersectionObserver | undefined

const tab = computed(() => tabs[current.value])
const fullCmd = computed(() => tab.value.cmd.join('\n'))
const typedCmd = computed(() => fullCmd.value.slice(0, typed.value))

function clear() { timers.forEach(clearTimeout); timers = [] }
function play() {
  clear(); typed.value = 0; shownOut.value = 0
  const text = fullCmd.value
  for (let i = 1; i <= text.length; i++) timers.push(setTimeout(() => { typed.value = i }, i * 22))
  const base = text.length * 22 + 300
  tab.value.out.forEach((_, i) => timers.push(setTimeout(() => { shownOut.value = i + 1 }, base + i * 380)))
}
function select(i: number) { current.value = i; play() }
async function copy() {
  try { await navigator.clipboard.writeText(fullCmd.value); copied.value = true; setTimeout(() => { copied.value = false }, 1600) } catch { /* ignore */ }
}
function onKey(e: KeyboardEvent, i: number) {
  if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return
  e.preventDefault()
  const n = (i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length
  select(n)
  root.value?.querySelector<HTMLButtonElement>(`#it-${n}`)?.focus()
}
onMounted(() => {
  io = new IntersectionObserver(([e]) => { if (e.isIntersecting && !started) { started = true; play() } }, { threshold: 0.4 })
  if (root.value) io.observe(root.value)
})
onBeforeUnmount(() => { clear(); io?.disconnect() })
</script>

<template>
  <section id="install" ref="root" class="nh-section install">
    <div class="nh-wrap grid">
      <div class="left">
        <div class="nh-head" style="margin-bottom:0">
          <p class="nh-kicker" data-r><b>08</b> / Get started</p>
          <h2 class="nh-h2 sm" data-r style="--d:80ms">一行命令，<br><em>把相册搬回家。</em></h2>
          <p class="nh-lead" data-r style="--d:160ms">脚本会询问照片目录、访问端口和 CPU/GPU 模式，自动生成配置、拉取镜像并完成健康检查。</p>
        </div>
        <ol class="flow" data-r style="--d:220ms">
          <li><span>1</span><div><b>安装</b><small>NAS、电脑或飞牛，任选一种</small></div></li>
          <li><span>2</span><div><b>接入照片目录</b><small>挂载已有文件夹，等待扫描索引</small></div></li>
          <li><span>3</span><div><b>开始回忆</b><small>按需开启 AI，搜索、地图与游记</small></div></li>
        </ol>
      </div>

      <div class="term" data-r style="--d:120ms">
        <div class="tabs" role="tablist" aria-label="选择安装方式">
          <button v-for="(t, i) in tabs" :id="`it-${i}`" :key="t.key" type="button" role="tab" :aria-selected="current === i" :tabindex="current === i ? 0 : -1" @click="select(i)" @keydown="onKey($event, i)">{{ t.label }}</button>
        </div>
        <div class="screen" role="tabpanel" :aria-labelledby="`it-${current}`">
          <p class="hint">{{ tab.hint }}</p>
          <pre class="cmd"><span class="ps">$</span><code>{{ typedCmd }}<i class="caret"></i></code></pre>
          <span class="sr">{{ fullCmd }}</span>
          <ul class="out">
            <li v-for="(l, i) in tab.out" :key="tab.key + i" :class="{ show: shownOut > i, ok: l.startsWith('✓'), go: l.startsWith('➜') }">{{ l }}</li>
          </ul>
        </div>
        <div class="foot">
          <a class="nh-link" :href="tab.link.href">{{ tab.link.text }} <span>→</span></a>
          <button v-if="tab.key === 'nas' || tab.key === 'win'" type="button" class="copy" @click="copy">{{ copied ? '已复制 ✓' : '复制命令' }}</button>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.grid { display: grid; grid-template-columns: 0.9fr 1.1fr; gap: clamp(40px, 6vw, 90px); align-items: center; }
.sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
.flow { display: grid; gap: 0; margin-top: 40px; }
.flow li { position: relative; display: grid; grid-template-columns: 40px 1fr; gap: 14px; padding-bottom: 22px; }
.flow li:not(:last-child)::after { content: ''; position: absolute; left: 15px; top: 34px; bottom: 4px; width: 1px; background: linear-gradient(var(--amber), transparent); opacity: 0.4; }
.flow span { display: grid; place-items: center; width: 31px; height: 31px; border-radius: 50%; border: 1px solid rgba(var(--amber-rgb), 0.5); color: var(--amber); font: 500 13px var(--mono); }
.flow b { display: block; font-size: 16px; font-weight: 650; }
.flow small { color: var(--mute); font-size: 13.5px; }

.term { border-radius: 22px; background: #0a0a0e; border: 1px solid var(--line-2); overflow: hidden; box-shadow: 0 60px 120px -50px rgba(0, 0, 0, 0.95), 0 0 0 1px rgba(255, 255, 255, 0.02) inset; }
.tabs { display: flex; gap: 2px; padding: 8px; border-bottom: 1px solid var(--line); overflow-x: auto; scrollbar-width: none; }
.tabs::-webkit-scrollbar { display: none; }
.tabs button { flex: none; height: 36px; padding: 0 16px; border-radius: 10px; font-size: 13.5px; color: var(--mute); transition: color .3s, background .3s; }
.tabs button:hover { color: var(--text); }
.tabs button[aria-selected='true'] { color: var(--text); background: rgba(255, 255, 255, 0.07); }
.screen { min-height: 300px; padding: 22px 24px; font: 13.5px/1.9 var(--mono); }
.hint { color: var(--mute); font: 13px var(--sans); margin-bottom: 14px; }
.cmd { display: flex; gap: 12px; margin: 0; padding: 0; white-space: pre-wrap; word-break: break-all; color: var(--text); background: none; font: inherit; }
.ps { color: var(--amber); user-select: none; }
.caret { display: inline-block; width: 8px; height: 16px; margin-left: 2px; vertical-align: -3px; background: var(--amber); animation: blink 1s steps(2) infinite; }
@keyframes blink { 50% { opacity: 0; } }
.out { margin-top: 14px; }
.out li { color: var(--dim); opacity: 0; transform: translateX(-6px); transition: opacity .35s, transform .35s var(--ease); }
.out li.show { opacity: 1; transform: none; }
.out li.ok { color: #7ef0a6; }
.out li.go { color: var(--cyan); }
.foot { display: flex; justify-content: space-between; align-items: center; padding: 14px 20px; border-top: 1px solid var(--line); }
.copy { height: 34px; padding: 0 14px; border-radius: 10px; font-size: 13px; color: var(--text); border: 1px solid var(--line-2); transition: background .3s; }
.copy:hover { background: rgba(255, 255, 255, 0.06); }
@media (max-width: 900px) {
  .grid { grid-template-columns: 1fr; }
  .screen { padding: 18px; font-size: 12.5px; min-height: 280px; }
}
</style>
