import { Capacitor } from '@capacitor/core'
import { Preferences } from '@capacitor/preferences'
import { withTemporaryServerAccess } from './nativeNetworkPolicy'

const SERVER_URL_KEY = 'trailsnap_server_url'
const LEGACY_STORAGE_KEY = 'trailsnap:server-url'
const SERVER_HISTORY_KEY = 'trailsnap_server_history'
const MAX_SERVER_HISTORY = 10

let configuredServerUrl = ''
let desktopSessionSecret = ''
let initialized = false

export const isTauriApp = () => '__TAURI_INTERNALS__' in window
export const isMobileApp = () => Capacitor.isNativePlatform()
export const isNativeApp = () => Capacitor.isNativePlatform() || isTauriApp()

/**
 * iOS 上的浏览器（Safari、Chrome、微信等）之外的环境。
 *
 * iOS 之外的系统没有真正的"安全区"概念：状态栏是浮在网页之上的系统层，
 * 部分安卓浏览器（vivo 自带浏览器、部分 OEM WebView）仍会让
 * env(safe-area-inset-top) 返回非 0 值，若据此避让就会多出一条空白带。
 * 只有 iOS 的刘海/home 指示条会真正遮挡网页内容，需要避让。
 */
export const isIosBrowser = () =>
  !isNativeApp() && /iPad|iPhone|iPod/.test(navigator.userAgent)

export function normalizeServerUrl(value: string): string {
  let candidate = value.trim()
  if (!candidate) return ''
  if (!/^https?:\/\//i.test(candidate)) candidate = `http://${candidate}`

  const url = new URL(candidate)
  if (!['http:', 'https:'].includes(url.protocol)) {
    throw new Error('服务器地址仅支持 HTTP 或 HTTPS')
  }
  url.hash = ''
  url.search = ''
  // Users configure the public TrailSnap entry point. Accept a trailing /api
  // from older documentation, but store only the public origin.
  url.pathname = url.pathname.replace(/\/api\/?$/i, '')
  if (url.pathname && url.pathname !== '/') {
    throw new Error('TrailSnap 地址不应包含路径')
  }
  url.pathname = ''
  return url.toString().replace(/\/+$/, '')
}

export interface DesktopMigrationProgressSnapshot {
  stage: string
  completed: number
  total: number
  bytesDone: number
  bytesTotal: number
}

export interface DesktopRuntimeStatusSnapshot {
  apiUrl: string
  sessionSecret: string
  ready: boolean
  phase: string
  message?: string
  migrationProgress?: DesktopMigrationProgressSnapshot
  cancellable?: boolean
}

function formatMigrationBytes(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(2)} GB`
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(1)} MB`
  if (bytes >= 1024) return `${Math.ceil(bytes / 1024)} KB`
  return `${bytes} B`
}

export function syncBootMigrationUi(
  status: DesktopRuntimeStatusSnapshot,
  onCancel: () => Promise<void>,
  root: Pick<Document, 'querySelector'> = document,
): void {
  if (status.message) {
    const startupMessage = root.querySelector<HTMLElement>('[data-startup-message]')
    if (startupMessage) startupMessage.textContent = status.message
  }
  const panel = root.querySelector<HTMLElement>('[data-migration-panel]')
  if (!panel) return
  if (status.phase !== 'migrating') {
    panel.hidden = true
    return
  }
  panel.hidden = false
  const bar = root.querySelector<HTMLProgressElement>('[data-migration-bar]')
  const detail = root.querySelector<HTMLElement>('[data-migration-detail]')
  const progress = status.migrationProgress
  if (bar) {
    if (progress && progress.bytesTotal > 0) {
      const percent = Math.min(100, Math.max(0, Math.round((progress.bytesDone / progress.bytesTotal) * 100)))
      bar.max = 100
      bar.value = percent
    } else if (progress && progress.total > 0) {
      const percent = Math.min(100, Math.max(0, Math.round((progress.completed / progress.total) * 100)))
      bar.max = 100
      bar.value = percent
    } else {
      bar.removeAttribute('value')
    }
  }
  if (detail) {
    if (progress && progress.total > 0) {
      const parts = [`${progress.completed} / ${progress.total} 个文件`]
      if (progress.bytesTotal > 0) {
        const pct = Math.min(100, Math.round((progress.bytesDone / progress.bytesTotal) * 100))
        parts.unshift(`${pct}%（已处理 ${formatMigrationBytes(Math.floor(progress.bytesDone / 2))} / ${formatMigrationBytes(Math.floor(progress.bytesTotal / 2))}）`)
      }
      detail.textContent = parts.join(' · ')
    } else {
      detail.textContent = '原数据目录保留，完成后再切换'
    }
  }
  const cancelBtn = root.querySelector<HTMLButtonElement>('[data-migration-cancel]')
  if (cancelBtn) {
    cancelBtn.hidden = !status.cancellable
    if (status.cancellable) {
      cancelBtn.disabled = false
      if (!cancelBtn.dataset.boundCancel) {
        cancelBtn.dataset.boundCancel = '1'
        cancelBtn.onclick = () => {
          cancelBtn.disabled = true
          void onCancel().catch(() => { cancelBtn.disabled = false })
        }
      }
    }
  }
}

export async function initializeServerConfig(): Promise<void> {
  if (initialized) return
  if (isTauriApp()) {
    const { invoke } = await import('@tauri-apps/api/core')
    let unlisten: (() => void) | undefined
    let wakeWaiter: (() => void) | undefined
    let pushedStatus: DesktopRuntimeStatusSnapshot | null = null
    try {
      const { listen } = await import('@tauri-apps/api/event')
      unlisten = await listen<DesktopRuntimeStatusSnapshot>('desktop-runtime-status', event => {
        pushedStatus = event.payload
        wakeWaiter?.()
      })
    } catch {
      // Fallback to invoke polling if event bridge is unavailable in test mocks.
    }
    try {
      let deadline = Date.now() + 60_000
      while (Date.now() < deadline) {
        const status = pushedStatus ?? (await invoke<DesktopRuntimeStatusSnapshot>('desktop_runtime_status'))
        pushedStatus = null
        // Moving a large library can take longer than the normal service timeout.
        if (status.phase === 'migrating' || status.phase === 'starting') deadline = Date.now() + 60_000
        syncBootMigrationUi(status, () => invoke<void>('desktop_cancel_migration'))
        if (status.apiUrl && status.ready) {
          configuredServerUrl = normalizeServerUrl(status.apiUrl)
          desktopSessionSecret = status.sessionSecret
          initialized = true
          return
        }
        if (status.phase === 'failed') {
          throw new Error(status.message || 'TrailSnap 本地服务启动失败')
        }
        await new Promise<void>(resolve => {
          let settled = false
          const finish = () => {
            if (settled) return
            settled = true
            wakeWaiter = undefined
            window.clearTimeout(timer)
            resolve()
          }
          const timer = window.setTimeout(finish, 50)
          wakeWaiter = finish
        })
      }
      throw new Error('Tauri 本地服务未能分配运行端口')
    } finally {
      unlisten?.()
    }
  }
  let saved = ''
  try {
    saved = (await Preferences.get({ key: SERVER_URL_KEY })).value || ''
  } catch {
    // Preferences uses localStorage on web; retain a fallback for upgrades.
  }
  saved ||= localStorage.getItem(LEGACY_STORAGE_KEY) || ''
  if (saved) {
    try {
      configuredServerUrl = normalizeServerUrl(saved)
    } catch {
      configuredServerUrl = ''
    }
  }
  initialized = true
}

export function getServerUrl(): string {
  if (configuredServerUrl) return configuredServerUrl
  return (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '')
}

export function getDesktopSessionSecret(): string {
  return desktopSessionSecret
}

export function hasConfiguredServer(): boolean {
  return !!configuredServerUrl
}

function parseServerHistory(value: string | null): string[] {
  if (!value) return []
  try {
    const parsed = JSON.parse(value)
    if (!Array.isArray(parsed)) return []
    return parsed
      .filter((item): item is string => typeof item === 'string')
      .map((item) => {
        try {
          return normalizeServerUrl(item)
        } catch {
          return ''
        }
      })
      .filter(Boolean)
  } catch {
    return []
  }
}

export async function getServerHistory(): Promise<string[]> {
  let stored: string | null = null
  try {
    stored = (await Preferences.get({ key: SERVER_HISTORY_KEY })).value
  } catch {
    // Retain the localStorage fallback for web and app upgrades.
  }
  stored ||= localStorage.getItem(SERVER_HISTORY_KEY)

  const current = getServerUrl()
  return [...new Set([current, ...parseServerHistory(stored)].filter(Boolean))]
    .slice(0, MAX_SERVER_HISTORY)
}

async function rememberServerUrl(value: string): Promise<void> {
  const history = [value, ...(await getServerHistory()).filter(item => item !== value)]
    .slice(0, MAX_SERVER_HISTORY)
  const serialized = JSON.stringify(history)
  await Preferences.set({ key: SERVER_HISTORY_KEY, value: serialized })
  localStorage.setItem(SERVER_HISTORY_KEY, serialized)
}

export async function saveServerUrl(value: string): Promise<string> {
  const normalized = normalizeServerUrl(value)
  if (!normalized) throw new Error('请输入服务器地址')
  await Preferences.set({ key: SERVER_URL_KEY, value: normalized })
  localStorage.setItem(LEGACY_STORAGE_KEY, normalized)
  configuredServerUrl = normalized
  initialized = true
  await rememberServerUrl(normalized)
  return normalized
}

/** Convert relative API/media paths into URLs on the configured public origin. */
export function toServerUrl(path: string): string {
  if (/^(?:blob:|data:)/i.test(path)) return path
  const base = getServerUrl()
  if (/^https?:/i.test(path)) {
    if (!isMobileApp()) return path
    try {
      const target = new URL(path)
      const appOrigin = new URL(window.location.href).origin
      if (target.origin === appOrigin || (base && target.origin === new URL(base).origin)) return path
    } catch {
      // Invalid absolute URLs are rejected below for the packaged App.
    }
    console.warn('[TrailSnap] blocked external native resource URL')
    return ''
  }
  if (!base) return path
  return `${base}${path.startsWith('/') ? path : `/${path}`}`
}

export async function testServerConnection(value: string, timeoutMs = 8000): Promise<string> {
  const normalized = normalizeServerUrl(value)
  if (!normalized) throw new Error('请输入服务器地址')
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), timeoutMs)
  try {
    const response = await withTemporaryServerAccess(normalized, () =>
      fetch(`${normalized}/api/health-check`, {
        method: 'GET',
        signal: controller.signal,
        headers: { Accept: 'application/json' },
      }),
    )
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    return normalized
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new Error('连接超时，请检查地址和网络')
    }
    throw new Error(`无法连接 TrailSnap 服务：${error instanceof Error ? error.message : '未知错误'}`)
  } finally {
    window.clearTimeout(timeout)
  }
}
