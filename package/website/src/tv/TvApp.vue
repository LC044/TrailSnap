<!-- src/tv/TvApp.vue —— 电视端外壳
     布局/焦点/遥控器逻辑都在 tvEngine.ts，这里只负责挂载容器与登录、退出这两个原生动作。 -->
<template>
  <div class="tv-app" ref="root">
    <div class="tv-frame">
      <div class="stage">
        <!-- 顶部悬浮条：默认收起，遥控器在最上面继续按 ▲ 才拉下来（只有搜索 + 退出登录） -->
        <div class="dock" id="tv-dock"></div>

        <div class="screens" id="tv-screens">
          <section class="screen active" data-screen="login"><div id="tv-s-login" style="height:100%"></div></section>
          <section class="screen" data-screen="home"><div class="pscroll" id="tv-s-home"></div></section>
          <section class="screen" data-screen="photos"><div class="pscroll" id="tv-s-photos"></div></section>
          <section class="screen" data-screen="albums"><div class="pscroll" id="tv-s-albums"></div></section>
          <section class="screen" data-screen="persons"><div class="pscroll" id="tv-s-persons"></div></section>
          <section class="screen" data-screen="cats"><div class="pscroll" id="tv-s-cats"></div></section>
          <section class="screen" data-screen="memories"><div class="pscroll" id="tv-s-memories"></div></section>
          <section class="screen" data-screen="footprint"><div class="pscroll" id="tv-s-footprint"></div></section>
          <section class="screen" data-screen="albumdetail"><div class="pscroll" id="tv-s-albumdetail"></div></section>
          <section class="screen" data-screen="search"><div class="pscroll" id="tv-s-search"></div></section>
          <section class="screen" data-screen="viewer" id="tv-s-viewer"></section>
        </div>
      </div>

      <div class="modal" id="tv-modal"><div class="mbox" id="tv-mbox"></div></div>
      <div class="toast" id="tv-toast"></div>
      <div class="exitveil" id="tv-exitveil">
        <img class="em" src="/logo.svg" alt="行影集" width="46" height="46">
        <b>已退出应用</b>
        <span>按任意键返回</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { Capacitor } from '@capacitor/core'
import { App } from '@capacitor/app'
import { useUserStore } from '@/stores/user'
import { getServerUrl, saveServerUrl, testServerConnection } from '@/config/server'
import { createTvEngine, type TvEngine } from '@/tv/tvEngine'
import '@/tv/tv.css'

const root = ref<HTMLElement | null>(null)
const userStore = useUserStore()

let engine: TvEngine | null = null
let backListener: { remove: () => void } | null = null

const native = Capacitor.isNativePlatform()

async function login(server: string, user: string, pass: string) {
  // 顺序很重要：先探测地址通不通，通过了才写进本地配置。
  // 反过来的话，用户输错一个地址就会把坏地址持久化，
  // 下次启动直接连不上、连登录页都回不去（作者 review 指出的 P2 问题）。
  const normalized = await testServerConnection(server)
  await saveServerUrl(normalized)
  const ok = await userStore.login({ username: user, password: pass })
  if (!ok || !userStore.token) throw new Error('账号或密码不正确')
}

function logout() {
  // 只清 token，不调 resetState —— 那个会 router.replace('/login')，
  // 电视端会被守卫再拽回 /tv，整页重建，刚记住的帐密也白记了。
  userStore.clearSession()
}

function exitApp() {
  if (native) void App.exitApp()
  // 网页端没有「退出应用」，引擎会把黑屏停留 1.4 秒再回来，便于电脑上调试
}

// 返回键去抖：一次物理按键可能同时触发 dispatchKeyEvent 与 backButton，
// 若两次都进 back()，「连按两次退出」会被一次按键满足，表现为一按就退出。
let lastBackAt = 0
function pressBackOnce() {
  const now = Date.now()
  if (now - lastBackAt < 260) return
  lastBackAt = now
  engine?.pressBack()
}

type BootWindow = Window & { __tsStage?: (text: string) => void }

/** 电视端出错时给个能看见的画面：以前引擎初始化抛错，整屏只剩启动页，
    遥控器毫无反应，用户只能拍照问「打不开」。 */
function showBootError(err: unknown) {
  const host = document.getElementById('tv-s-login')
  if (!host) return
  const detail = err instanceof Error ? `${err.message}\n${err.stack || ''}` : String(err)
  host.innerHTML =
    '<div style="padding:48px 56px;color:#fff;font-size:20px;line-height:1.7;height:100%;overflow:auto">' +
    '<div style="font-size:26px;font-weight:700;margin-bottom:12px">界面初始化失败</div>' +
    '<div style="opacity:.8;margin-bottom:16px">把这一屏拍下来发给我，就能定位原因。</div>' +
    '<pre style="white-space:pre-wrap;font-size:15px;opacity:.72">' +
    detail.replace(/&/g, '&amp;').replace(/</g, '&lt;') +
    '</pre></div>'
}

onMounted(() => {
  if (!root.value) return
  const boot = (window as BootWindow).__tsStage
  boot?.('正在初始化电视界面…')
  /* 同步建引擎（和之前能正常启动的版本一致，不依赖 requestAnimationFrame ——
     部分电视 WebView 会把它节流，反而更晚出画面）。
     引擎若抛错，这里接住并把报错画到登录区，屏幕上能看见原因，不会只剩启动图。 */
  try {
    engine = createTvEngine(root.value, {
      login,
      logout,
      exitApp,
      serverLabel: () => getServerUrl(),
      hasSession: () => !!userStore.token,
    })
  } catch (err) {
    console.error('TV engine init failed', err)
    boot?.('界面初始化失败')
    showBootError(err)
    return
  }
  boot?.('界面已就绪')
  afterEngineReady()
})

/** 引擎建好之后才挂返回键与遥控器桥接（依赖 engine 已经存在）。 */
function afterEngineReady() {
  if (native) {
    // 遥控器「返回」交给网页处理：先关弹层 / 回上一级，最外层再连按两次退出。
    // 注意：真正的返回键已经由 MainActivity.dispatchKeyEvent 拦下并调 __tvBack，
    // 这条监听只是兜底（某些 ROM 会走 onBackPressed）。
    void App.addListener('backButton', () => pressBackOnce()).then(l => {
      backListener = l
    })
  }

  // 原生层把遥控器方向键/确认键转成 JS 事件（见 MainActivity.dispatchKeyEvent）。
  // Android WebView 对 DPAD 默认做的是「原生焦点跳转」，不一定派发 JS keydown，
  // 实测在电视上会导致方向键完全没反应，所以由 Activity 统一注入。
  const w = window as unknown as Record<string, unknown>
  w.__TV_MODE__ = true
  w.__tvKey = (key: string) => {
    if (!key) return
    document.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
  }
  // 返回键：Activity 调这个，返回 1 表示「网页已处理」，null/未定义才会被 Activity 当成"该退出"
  w.__tvBack = () => {
    pressBackOnce()
    return 1
  }
}

onBeforeUnmount(() => {
  engine?.destroy()
  engine = null
  backListener?.remove()
  backListener = null
  const w = window as unknown as Record<string, unknown>
  delete w.__TV_MODE__
  delete w.__tvKey
  delete w.__tvBack
})
</script>
