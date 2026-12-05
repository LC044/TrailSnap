import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'path';
import fs from 'node:fs'
import { createRequire } from 'node:module'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'
import { visualizer } from 'rollup-plugin-visualizer'
import { collectShellAssets } from './scripts/pwa-precache.mjs'

// Ship the globe's workers, textures and widget resources with TrailSnap. The
// map must not depend on a third-party script CDN or a Cesium ion account.
function cesiumAssetsPlugin() {
  const require = createRequire(import.meta.url)
  const sourceRoot = path.join(path.dirname(require.resolve('cesium/package.json')), 'Build/Cesium')
  const folders = ['Assets', 'Workers', 'ThirdParty', 'Widgets']
  let outputRoot = ''
  return {
    name: 'trailsnap-cesium-assets',
    configResolved(config) { outputRoot = path.resolve(config.root, config.build.outDir, 'cesium') },
    configureServer(server) {
      server.middlewares.use('/cesium', (req, res, next) => {
        let pathname
        try { pathname = decodeURIComponent((req.url || '').split('?')[0]) } catch { return next() }
        const file = path.resolve(sourceRoot, `.${pathname}`)
        if (!file.startsWith(`${sourceRoot}${path.sep}`) || !fs.existsSync(file) || !fs.statSync(file).isFile()) return next()
        const contentTypes = { '.js': 'application/javascript', '.css': 'text/css', '.json': 'application/json', '.xml': 'application/xml', '.wasm': 'application/wasm', '.jpg': 'image/jpeg', '.png': 'image/png', '.svg': 'image/svg+xml' }
        res.setHeader('Content-Type', contentTypes[path.extname(file)] || 'application/octet-stream')
        res.setHeader('Cache-Control', 'public, max-age=3600')
        fs.createReadStream(file).pipe(res)
      })
    },
    writeBundle() {
      for (const folder of folders) fs.cpSync(path.join(sourceRoot, folder), path.join(outputRoot, folder), { recursive: true })
    },
  }
}

function pwaPlugin() {
  return {
    name: 'trailsnap-pwa',
    apply: 'build',
    generateBundle(_, bundle) {
      const precache = collectShellAssets(bundle)

      const source = `
const CACHE_NAME = 'trailsnap-app-shell-v3';
const PRECACHE_URLS = ${JSON.stringify(['/', '/index.html', '/offline.html', '/manifest.webmanifest', '/logo.svg', '/favicon.ico', '/apple-touch-icon.png', '/icon-192.png', '/icon-512.png', '/icon-maskable-512.png', ...precache])};
self.addEventListener('install', (event) => event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(PRECACHE_URLS))));
self.addEventListener('activate', (event) => event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key)))).then(() => self.clients.claim())));
self.addEventListener('message', (event) => { if (event.data?.type === 'SKIP_WAITING') self.skipWaiting(); });
self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith('/api/')) return;
  // Cache only bundled public globe resources, never private map/photo URLs.
  if (url.pathname.startsWith('/cesium/')) {
    event.respondWith(caches.match(request).then((cached) => cached || fetch(request).then((response) => {
      if (response.ok) caches.open(CACHE_NAME).then((cache) => cache.put(request, response.clone()));
      return response;
    })));
    return;
  }
  if (request.mode === 'navigate') {
    event.respondWith(fetch(request).then((response) => {
      caches.open(CACHE_NAME).then((cache) => cache.put('/index.html', response.clone()));
      return response;
    }).catch(() => caches.match('/index.html').then((response) => response || caches.match('/offline.html'))));
    return;
  }
  if (request.destination === 'image' || request.destination === 'video') return;
  event.respondWith(caches.match(request).then((cached) => cached || fetch(request).then((response) => {
    if (response.ok && ['script', 'style', 'font'].includes(request.destination)) caches.open(CACHE_NAME).then((cache) => cache.put(request, response.clone()));
    return response;
  })));
});
`

      this.emitFile({ type: 'asset', fileName: 'sw.js', source })
    },
  }
}

// /api 代理目标。优先读环境变量 TS_API_BASE_URL（测试脚本 run-tests.ps1 会注入，
// 例如本地测试后端在 9000）；未设置时回退到默认 dev 后端 8000。
// 这样测试期前端 (9080) 与 e2e 直连后端 (TS_API_BASE_URL) 指向同一个后端，
// 浏览器里也能看到测试后端的真实数据。去掉末尾斜杠以免拼出 //。
const apiTarget = (process.env.TS_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '')

// https://vite.dev/config/
export default defineConfig({
  define: { CESIUM_BASE_URL: JSON.stringify('/cesium/') },
  plugins: [
    vue(),
    cesiumAssetsPlugin(),
    // Element Plus 按需：仅用 resolver 注册第三方组件，不扫描本地 components 目录
    // （本地组件仍走各文件显式 import，避免行为变化）。
    Components({
      dirs: [],
      // The declaration file is checked in. Rewriting it concurrently while
      // Rollup transforms lazy views intermittently fails on Windows builds.
      dts: false,
      resolvers: [ElementPlusResolver({ importStyle: 'css' })],
    }),
    pwaPlugin(),
    // 产物体积可视化：构建后在 dist/stats.html 查看，便于持续量化首屏构成
    visualizer({
      filename: 'dist/stats.html',
      template: 'treemap',
      open: false,
      gzipSize: true,
      brotliSize: true,
    }),
  ],
  resolve: {
    alias: {
      // A bare alias lets Vite prebundle only the globe's public export surface,
      // rather than retaining every export of the cesium package in development.
      'trailsnap-cesium': path.resolve(__dirname, 'src/utils/cesiumRuntime.ts'),
      '@': path.resolve(__dirname, 'src'), // 这里定义 @ 代表 src 目录
    },
  },
  optimizeDeps: {
    include: ['trailsnap-cesium'],
    // Vendor dependencies do not need development formatting. Keep source maps
    // for debugging while avoiding multi-megabyte unminified globe downloads.
    esbuildOptions: { minify: true },
  },
  server: {
    host: '0.0.0.0', // 允许外部访问，设置为 'localhost' 只允许本地访问
    port: 5176,      // 设置你想要的端口
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
        // 保留原始 Host（X-Forwarded-Host）：后端 map-proxy 用它把天地图 SDK 内部
        // URL 改写成绝对路径。手机 App 页面跑在 http://localhost，相对路径会 404。
        xfwd: true,
        rewrite: (path) => path.replace(/^\/api/, '')
      }
    }
  },
  build: {
    // 电视端 WebView 常年停在 Chrome 80~90，Vite 默认 target 是 Chrome 87+，
    // 会在产物里保留 ?. / ?? 之外的新语法和较新的 CSS 处理假设。
    // 只有电视构建（CI 注入 VITE_FORCE_TV=1）才降到 chrome80，
    // 手机 / 桌面 / PWA 构建保持默认 target，避免无谓的降级与体积膨胀。
    target: process.env.VITE_FORCE_TV ? 'chrome80' : undefined,
    rollupOptions: {
      output: {
        // 将稳定的框架运行时拆成独立 chunk，便于长期缓存：
        // - vue: vue / vue-router / pinia，几乎每次发布都不变，单独成块后业务代码变动不会让它失效。
        //
        // 注意：不要把 element-plus / echarts 也塞进 manualChunks —— 它们已是按需引入，
        // 强制合并会让懒加载路由专用组件（如 Settings 的 el-table/el-tree）被并入一个
        // 共享块，而 entry 只要引用其中任何一个组件，整块就会被 modulepreload 进首屏。
        // 放开让 Rollup 默认分包：entry 只带自己用到的那小部分，其余随各懒加载路由加载。
        manualChunks: {
          vue: ['vue', 'vue-router', 'pinia'],
        },
      },
    },
  },
})
