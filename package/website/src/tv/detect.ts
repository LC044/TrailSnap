// src/tv/detect.ts
// 电视端环境识别：判断当前运行环境是否为 Android TV / 大屏 / 遥控器设备。
// 返回 true 时，应用会自动进入「电视模式」（大屏 UI + 遥控器导航）。
//
// 重要：不要只靠 UA / 触摸点数判断。实测 Sony BRAVIA 的 WebView UA 里既没有
// "Android TV" 也没有 "BRAVIA"，maxTouchPoints 也可能大于 0、screen 报的是
// CSS 像素（4K 电视短边可能只有 540），几套启发式全部落空 → 装到电视上
// 跑出来的是手机/桌面界面，遥控器完全没法用。
// 所以电视包改成构建期硬开关：CI 里 `VITE_FORCE_TV=1 pnpm build`。

// 构建期开关必须写成 `import.meta.env.XXX` 的静态形式，Vite 才会在打包时替换掉；
// 电视包里 CI 会注入 VITE_FORCE_TV=1。
const ENV = import.meta.env as unknown as Record<string, string | undefined>
const FORCED_BY_BUILD = ENV.VITE_FORCE_TV === '1'

const TV_UA_KEYWORDS = [
  'Android TV',
  'Googletv',
  'CrKey',        // Chromecast / Google TV
  'SmartTV',
  'Smart TV',
  'Tizen',        // Samsung
  'Web0S',
  'WebOS',        // LG
  'AppleTV',
  'shieldtv',
  'BRAVIA',       // Sony
  'MiTV',
  'HISENSE',
  'PHILIPS',
  'VESTEL',
]

function isNativeShell(): boolean {
  try {
    const cap = (window as unknown as { Capacitor?: { isNativePlatform?: () => boolean } }).Capacitor
    return !!cap && typeof cap.isNativePlatform === 'function' && cap.isNativePlatform()
  } catch {
    return false
  }
}

/** 物理像素的屏幕短边（CSS px × devicePixelRatio），避开 4K 电视 DPR 导致数值偏小 */
function physicalMinSide(): number {
  try {
    const dpr = window.devicePixelRatio || 1
    return Math.min(window.screen.width || 0, window.screen.height || 0) * dpr
  } catch {
    return 0
  }
}

export function isTvEnvironment(): boolean {
  if (typeof window === 'undefined' || typeof navigator === 'undefined') return false

  // 1) 构建期开关：电视专用包一定进电视模式（最可靠）
  if (FORCED_BY_BUILD) return true

  // 2) 显式开关：地址后追加 ?tv=1 强制进电视模式（开发调试用）
  try {
    if (new URLSearchParams(window.location.search).has('tv')) return true
  } catch {
    // ignore
  }

  // 3) UA 关键字
  const ua = navigator.userAgent || ''
  if (TV_UA_KEYWORDS.some(keyword => ua.includes(keyword))) return true

  // 4) 原生壳 + 大屏：不再要求 maxTouchPoints === 0（部分电视 WebView 会报 1），
  //    改用物理像素短边，避免 4K 电视 CSS px 过小被误判成手机。
  try {
    if (isNativeShell() && physicalMinSide() >= 1280) return true
  } catch {
    // ignore
  }

  // 5) 浏览器里的大屏（投屏 / 电视自带浏览器打开网页版）
  try {
    const coarse = window.matchMedia?.('(pointer: coarse)').matches
    const noHover = window.matchMedia?.('(hover: none)').matches
    if ((coarse || noHover) && physicalMinSide() >= 1280) return true
  } catch {
    // ignore
  }

  return false
}
