const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const vue = require('vue')
const axios = require('axios')

const compilerOptions = { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }

function loadTsModule(relPath, deps = {}, globals = {}) {
  const fullPath = path.resolve(__dirname, '../../src', relPath)
  const source = fs.readFileSync(fullPath, 'utf8')
  const code = ts.transpileModule(source, { compilerOptions }).outputText
  const module = { exports: {} }
  const sandbox = {
    globalThis,
    Date,
    Map,
    Set,
    URLSearchParams,
    Blob,
    AbortController,
    setTimeout,
    clearTimeout,
    console,
    ...globals,
  }
  vm.runInNewContext(`(function(require,module,exports){${code}\n})`, sandbox)(
    name => {
      if (name === 'vue') return vue
      if (name === 'axios') return axios
      if (name in deps) return deps[name]
      throw new Error(`Unexpected import: ${name}`)
    },
    module,
    module.exports,
  )
  return module.exports
}

/**
 * REQ-321 导航预取：显式点击意图（pointerdown）必须绕过悬停意图的
 * 弱网 / Save-Data / 扫描突发守卫，但离线状态下依然不得发起任何预取。
 */
function buildPrefetchModule(options = {}) {
  const navState = options.navState ?? { onLine: true, connection: undefined }
  const revisions = options.revisions ?? { faces: 5, photos: 3, albums: 2, tickets: 1, locations: 4 }
  const counters = { people: 0, peopleChunk: 0, location: 0, locationChunk: 0 }
  let burst = options.burst ?? false

  const stubDeps = {
    '@/router/commonPages': {
      HomePage: async () => {},
      PhotosPage: async () => {},
      AlbumList: async () => {},
      TicketPage: async () => {},
      PeopleList: async () => {
        counters.peopleChunk += 1
      },
      LocationList: async () => {
        counters.locationChunk += 1
      },
      MemoryList: async () => {},
      ChapterList: async () => {},
      RelationsPage: async () => {},
    },
    '@/stores/albumStore': { useAlbumStore: () => ({}) },
    '@/stores/photoStore': { usePhotosPageStore: () => ({}) },
    '@/stores/ticketWalletStore': { useTicketWalletStore: () => ({}) },
    '@/stores/user': { useUserStore: () => ({ token: 'tok' }) },
    '@/stores/dataRevisionStore': {
      useDataRevisionStore: () => ({
        get isScanBurstActive() {
          return burst
        },
        revisions,
      }),
    },
    '@/api/face': {
      faceApi: {
        prefetchPeopleDefaultView: async () => {
          counters.people += 1
        },
      },
    },
    '@/api/location': {
      locationService: {
        getYears: async () => {
          counters.location += 1
        },
        getStatistics: async () => {},
      },
    },
  }

  const mod = loadTsModule('composables/useNavPrefetch.ts', stubDeps, {
    navigator: navState,
    globalThis: { __tsIsScanBurstActive: () => burst },
  })

  return {
    mod,
    counters,
    revisions,
    navState,
    setBurst(value) {
      burst = value
    },
  }
}

test('click intent prefetches people while the hover intent guard blocks Save-Data and scan bursts', () => {
  const { mod, counters, revisions } = buildPrefetchModule({
    navState: { onLine: true, connection: { saveData: true } },
  })

  // Save-Data -> hover intent is not allowed at all.
  assert.equal(mod.canPrefetchOnIntent(), false)
  mod.prefetchRouteTarget('/album/people')
  assert.equal(counters.people, 0)
  assert.equal(counters.peopleChunk, 0)

  // Explicit click intent bypasses the weak-network guard.
  mod.prefetchRouteTarget('/album/people', true)
  assert.equal(counters.people, 1)
  assert.equal(counters.peopleChunk, 1)

  // Same revision -> deduplicated, no repeated people prefetch.
  mod.prefetchRouteTarget('/album/people', true)
  assert.equal(counters.people, 1)

  // A newer faces revision re-arms the people prefetch.
  revisions.faces = 6
  mod.prefetchRouteTarget('/album/people', true)
  assert.equal(counters.people, 2)
})

test('click intent still prefetches people during an active scan burst', () => {
  const { mod, counters, setBurst } = buildPrefetchModule()
  setBurst(true)

  // Hover intent is blocked by the scan burst.
  assert.equal(mod.canPrefetchOnIntent(), false)
  mod.prefetchRouteTarget('/album/people')
  assert.equal(counters.people, 0)

  // An explicit click still preloads the people view.
  mod.prefetchRouteTarget('/album/people', true)
  assert.equal(counters.people, 1)
})

test('offline navigation never triggers chunk loading or data prefetch, even on click intent', () => {
  const { mod, counters } = buildPrefetchModule({
    navState: { onLine: false, connection: { saveData: false, effectiveType: '4g' } },
  })

  mod.prefetchRouteTarget('/album/people', true)
  mod.prefetchRouteTarget('/album/location', true)

  assert.equal(counters.people, 0)
  assert.equal(counters.peopleChunk, 0)
  assert.equal(counters.location, 0)
  assert.equal(counters.locationChunk, 0)
})
