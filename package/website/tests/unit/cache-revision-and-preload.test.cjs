const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const vue = require('vue')
const pinia = require('pinia')
const axios = require('axios')

const compilerOptions = { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }

function loadTsModule(relPath, deps = {}, globals = {}) {
  const fullPath = path.resolve(__dirname, '../../src', relPath)
  const source = fs
    .readFileSync(fullPath, 'utf8')
    .replace('import.meta.env.VITE_API_BASE_URL', "''")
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
      if (name === 'pinia') return pinia
      if (name === 'axios') return axios
      if (name in deps) return deps[name]
      throw new Error(`Unexpected import: ${name}`)
    },
    module,
    module.exports,
  )
  return module.exports
}

test('dataRevisionStore tracks monotonic domain revisions, mutation URL mapping, and scan bursts', () => {
  pinia.setActivePinia(pinia.createPinia())
  const mod = loadTsModule('stores/dataRevisionStore.ts')
  const store = mod.useDataRevisionStore()

  // Read-only POST search must not bump domains
  assert.deepEqual([...mod.inferDomainsFromMutationUrl('/api/search/photos?limit=20')], [])
  // Album and photo mutations map to affected domains
  assert.deepEqual([...mod.inferDomainsFromMutationUrl('/api/albums/123')], ['albums', 'photos', 'tickets'])
  assert.ok(mod.inferDomainsFromMutationUrl('/api/photos/batch').includes('photos'))

  const initialAlbumsRev = store.revisions.albums
  store.applyServerRevisions({ albums: initialAlbumsRev + 50, photos: initialAlbumsRev + 10 })
  assert.equal(store.revisions.albums, initialAlbumsRev + 50)
  // Older server revision never regresses monotonic counter
  store.applyServerRevisions({ albums: initialAlbumsRev + 5 })
  assert.equal(store.revisions.albums, initialAlbumsRev + 50)

  // Enrichment-only tasks (OCR / EXTRACT_METADATA / RECOGNIZE_FACE) must NOT activate scan burst mode
  assert.equal(store.isScanBurstActive, false)
  store.observeTaskEvents([
    { event: 'task.updated', data: { id: 'e1', type: 'OCR', status: 'completed' } },
    { event: 'task.updated', data: { id: 'e2', type: 'EXTRACT_METADATA', status: 'completed' } },
    { event: 'task.updated', data: { id: 'e3', type: 'RECOGNIZE_FACE', status: 'completed' } },
    { event: 'task.updated', data: { id: 'e4', type: 'CLASSIFY_IMAGE', status: 'completed' } },
  ])
  assert.equal(store.isScanBurstActive, false)

  // Active SCAN_FOLDER immediately enables scan burst mode
  store.observeTaskEvents([
    { event: 'task.updated', data: { id: 'scan-1', type: 'SCAN_FOLDER', status: 'processing' } },
  ])
  assert.equal(store.isScanBurstActive, true)
  store.reset()
  assert.equal(store.isScanBurstActive, false)
})

test('request interceptor attaches If-None-Match, resolves 304 from ETag cache, and bumps domains on write', async () => {
  pinia.setActivePinia(pinia.createPinia())
  const revMod = loadTsModule('stores/dataRevisionStore.ts')
  const revStore = revMod.useDataRevisionStore()

  const wireCalls = []
  const reqMod = loadTsModule(
    'utils/request.ts',
    {
      'element-plus': { ElMessage: { error() {} } },
      '@/router': {},
      '@/stores/user': { useUserStore: () => ({ token: 'tok-1', resetState() {} }) },
      '@/utils/locationMetadataCache': {
        invalidateLocationMetadata() {},
        observeLocationTasks() {},
      },
      '@/config/server': {
        getServerUrl: () => '',
        hasConfiguredServer: () => false,
        isNativeApp: () => false,
        isTauriApp: () => false,
      },
    },
    { window: { location: { pathname: '/album' } } },
  )
  const service = reqMod.default
  let currentEtag = 'W/"rev1"'
  service.defaults.adapter = async config => {
    wireCalls.push({
      method: config.method,
      url: config.url,
      ifNoneMatch: config.headers?.['If-None-Match'],
    })
    const settleLikeXhr = response => {
      if (config.validateStatus && !config.validateStatus(response.status)) {
        throw new axios.AxiosError(
          `Request failed with status code ${response.status}`,
          'ERR_BAD_REQUEST',
          config,
          {},
          response,
        )
      }
      return response
    }
    if ((config.method || 'get').toLowerCase() === 'post') {
      currentEtag = 'W/"rev2"'
      return settleLikeXhr({ config, status: 200, data: { code: 0, data: { id: 'new-album' } }, headers: {} })
    }
    if (config.headers?.['If-None-Match'] === currentEtag) {
      return settleLikeXhr({ config, status: 304, statusText: 'Not Modified', data: '', headers: { etag: currentEtag } })
    }
    return settleLikeXhr({
      config,
      status: 200,
      data: { code: 0, data: [{ id: currentEtag }] },
      headers: { etag: currentEtag },
    })
  }

  // 1st GET -> 200, populates ETag cache
  const first = await service.get('/api/albums')
  assert.equal(first.data[0].id, 'W/"rev1"')
  assert.equal(wireCalls[0].ifNoneMatch, undefined)

  // 2nd GET -> sends If-None-Match, receives 304 empty body, seamlessly returns cached payload
  const second = await service.get('/api/albums')
  assert.equal(wireCalls[1].ifNoneMatch, 'W/"rev1"')
  assert.equal(second.data[0].id, 'W/"rev1"')

  // POST mutation -> clears ETag cache and synchronously bumps albums domain revision
  const beforeAlbumRev = revStore.revisions.albums
  await service.post('/api/albums', { name: 'Trip' })
  assert.ok(revStore.revisions.albums > beforeAlbumRev)

  const afterWrite = await service.get('/api/albums')
  assert.equal(wireCalls[3].ifNoneMatch, undefined)
  assert.equal(afterWrite.data[0].id, 'W/"rev2"')
})

test('304 fallback without a local ETag cache entry retries once and never loops', async () => {
  pinia.setActivePinia(pinia.createPinia())
  const reqMod = loadTsModule(
    'utils/request.ts',
    {
      'element-plus': { ElMessage: { error() {} } },
      '@/router': {},
      '@/stores/user': { useUserStore: () => ({ token: 'tok-1', resetState() {} }) },
      '@/utils/locationMetadataCache': {
        invalidateLocationMetadata() {},
        observeLocationTasks() {},
      },
      '@/config/server': {
        getServerUrl: () => '',
        hasConfiguredServer: () => false,
        isNativeApp: () => false,
        isTauriApp: () => false,
      },
    },
    { window: { location: { pathname: '/album' } } },
  )
  const service = reqMod.default
  let calls = 0
  service.defaults.adapter = async config => {
    calls += 1
    const settle = response => (config.validateStatus && !config.validateStatus(response.status))
      ? Promise.reject(new axios.AxiosError(`Request failed with status code ${response.status}`, 'ERR_BAD_REQUEST', config, {}, response))
      : response
    const method = (config.method || 'get').toLowerCase()
    if (method === 'post') {
      return settle({ config, status: 200, data: { code: 0, data: {} }, headers: {} })
    }
    if (calls === 1) {
      return settle({ config, status: 200, data: { code: 0, data: ['cached'] }, headers: { etag: 'W/"cached"' } })
    }
    if (calls === 2) {
      // Evict local ETag cache while the conditional GET is in flight.
      await service.post('/api/other', {})
      return settle({ config, status: 304, statusText: 'Not Modified', data: '', headers: {} })
    }
    return settle({ config, status: 200, data: { code: 0, data: ['fresh'] }, headers: { etag: 'W/"fresh"' } })
  }

  await service.get('/api/chapters/year-links', { silentError: true })
  const res = await service.get('/api/chapters/year-links', { silentError: true })
  assert.equal(res.data[0], 'fresh')
  assert.equal(calls, 4)
})

test('photoStore.fetchTimelineStats emits a fresh reference when ETag cache repeats the same payload', async () => {
  pinia.setActivePinia(pinia.createPinia())
  const helperDeps = {}
  for (const helper of ['mediaTypeFilters', 'videoDuration']) {
    const helperExports = {}
    const helperSource = fs.readFileSync(path.resolve(__dirname, `../../src/utils/${helper}.ts`), 'utf8')
    const helperCode = ts.transpileModule(helperSource, { compilerOptions }).outputText
    vm.runInThisContext(`(function(exports){${helperCode}\n})`)(helperExports)
    helperDeps[`@/utils/${helper}`] = helperExports
  }
  const cachedStats = {
    total_photos: 1,
    timeline: [{ year: 2026, month: 11, day: 24, count: 1 }],
    months: [],
  }
  const photoStoreMod = loadTsModule('stores/photoStore.ts', {
    '@/api/album': {
      albumService: {
        getTimelineStats: async () => cachedStats,
        getAllPhotos: async () => [],
      },
    },
    '@/api/search': { default: {} },
    '@/config/server': { toServerUrl: u => u },
    '@/utils/mediaUrl': { thumbnailUrl: id => `/thumb/${id}` },
    ...helperDeps,
  })
  const store = photoStoreMod.photoStoreSetup()
  assert.equal(await store.fetchTimelineStats(), true)
  const first = store.timelineStats.value
  assert.equal(await store.fetchTimelineStats(), true)
  const second = store.timelineStats.value
  assert.notEqual(second, first, 'Vue watchers must fire even when the 304 ETag cache reuses the payload')
  assert.equal(second.timeline, first.timeline, 'nested timeline array stays shared to avoid layout recomputation')
})

test('photoStore skips unchanged months on refresh, preserves AlbumImage identity, and chunks >1000 months', async () => {
  const helperDeps = {}
  for (const helper of ['mediaTypeFilters', 'videoDuration']) {
    const helperExports = {}
    const helperSource = fs.readFileSync(path.resolve(__dirname, `../../src/utils/${helper}.ts`), 'utf8')
    const helperCode = ts.transpileModule(helperSource, { compilerOptions }).outputText
    vm.runInThisContext(`(function(exports){${helperCode}\n})`)(helperExports)
    helperDeps[`@/utils/${helper}`] = helperExports
  }

  let timelineCalls = 0
  const monthPhotoCalls = []
  let statsState = {
    total_photos: 3,
    timeline: [
      { year: 2026, month: 10, day: 2, count: 1 },
      { year: 2026, month: 9, day: 5, count: 2 },
    ],
    months: [
      { year: 2026, month: 10, count: 1, cover: { id: 'oct-1' } },
      { year: 2026, month: 9, count: 2, cover: { id: 'sep-2' } },
    ],
  }
  const monthPayloads = {
    '2026-10': [{ id: 'oct-1', width: 800, height: 600, filename: 'oct1.jpg', time: '2026-10-02T10:00:00', has_photo_time: true }],
    '2026-9': [
      { id: 'sep-2', width: 800, height: 600, filename: 'sep2.jpg', time: '2026-09-05T12:00:00', has_photo_time: true },
      { id: 'sep-1', width: 800, height: 600, filename: 'sep1.jpg', time: '2026-09-05T09:00:00', has_photo_time: true },
    ],
  }

  const api = {
    getTimelineStats: async () => {
      timelineCalls += 1
      return statsState
    },
    getAllPhotos: async (skip, count, filters) => {
      const ym = `${filters.browse_year}-${filters.browse_month}`
      monthPhotoCalls.push({ ym, skip, count })
      return (monthPayloads[ym] || []).slice(skip, skip + count)
    },
  }

  const photoStoreMod = loadTsModule('stores/photoStore.ts', {
    '@/api/album': { albumService: api },
    '@/api/search': { default: {} },
    '@/config/server': { toServerUrl: u => u },
    '@/utils/mediaUrl': { thumbnailUrl: id => `/thumb/${id}` },
    ...helperDeps,
  })

  const store = photoStoreMod.photoStoreSetup()
  store.browseEnabled.value = true
  store.timelineStats.value = statsState

  await store.loadPhotosByMonth(2026, 10)
  await store.loadPhotosByMonth(2026, 9)
  const sepRefBefore = store.monthPhotosMap.get('2026-09')[0]
  const octRefBefore = store.monthPhotosMap.get('2026-10')[0]
  monthPhotoCalls.length = 0
  timelineCalls = 0

  // 1. Enrichment task with no timeline/cover change -> 0 photo reloads and 1 stats check
  store.markDataStale('EXTRACT_METADATA')
  assert.equal(await store.hasCurrentContextPhotoCountChanged(), false)
  assert.equal(timelineCalls, 1)
  assert.equal(store.dataStale.value, false)

  // 2. New photo arrives ONLY in 2026-10 -> 2026-09 is skipped (0 requests), oct-1 keeps Object.is reference!
  statsState = {
    total_photos: 4,
    timeline: [
      { year: 2026, month: 10, day: 3, count: 1 },
      { year: 2026, month: 10, day: 2, count: 1 },
      { year: 2026, month: 9, day: 5, count: 2 },
    ],
    months: [
      { year: 2026, month: 10, count: 2, cover: { id: 'oct-2' } },
      { year: 2026, month: 9, count: 2, cover: { id: 'sep-2' } },
    ],
  }
  monthPayloads['2026-10'] = [
    { id: 'oct-2', width: 800, height: 600, filename: 'oct2.jpg', time: '2026-10-03T10:00:00', has_photo_time: true },
    { id: 'oct-1', width: 800, height: 600, filename: 'oct1.jpg', time: '2026-10-02T10:00:00', has_photo_time: true },
  ]
  store.markDataStale('PROCESS_BASIC')
  timelineCalls = 0
  assert.equal(await store.hasCurrentContextPhotoCountChanged(), true)
  await store.refreshCurrentContext()
  // Deduplicated: pendingVerifiedStats consumed without a 2nd getTimelineStats call!
  assert.equal(timelineCalls, 1)
  // Only 2026-10 was fetched; 2026-9 was untouched!
  assert.deepEqual(monthPhotoCalls, [{ ym: '2026-10', skip: 0, count: 2 }])
  // Structural sharing: unchanged oct-1 and sep-2 keep exact object identity
  assert.equal(store.monthPhotosMap.get('2026-09')[0], sepRefBefore)
  assert.equal(store.monthPhotosMap.get('2026-10')[1], octRefBefore)

  // 3. Ultra-large import month (44,903 photos) caps initial fetch to 1,000 and pages on demand
  statsState = {
    total_photos: 44903,
    timeline: [{ year: 2026, month: 11, day: 18, count: 44903 }],
    months: [{ year: 2026, month: 11, count: 44903, cover: { id: 'imp-0' } }],
  }
  monthPayloads['2026-11'] = Array.from({ length: 2500 }, (_, i) => ({
    id: `imp-${i}`,
    width: 400,
    height: 400,
    filename: `imp-${i}.jpg`,
    time: `2026-11-18T12:${String(Math.floor(i / 60) % 60).padStart(2, '0')}:${String(i % 60).padStart(2, '0')}`,
    has_photo_time: false,
  }))
  monthPhotoCalls.length = 0
  await store.changeTimeField('upload_time')
  assert.deepEqual(monthPhotoCalls, [{ ym: '2026-11', skip: 0, count: 1000 }])
  assert.equal(store.isMonthPartiallyPaged(2026, 11), true)
  assert.equal(store.getMonthLoadedCount(2026, 11), 1000)

  await store.ensureMonthLoadedUpTo(2026, 11, 1400)
  assert.deepEqual(monthPhotoCalls[1], { ym: '2026-11', skip: 1000, count: 1000 })
  assert.equal(store.getMonthLoadedCount(2026, 11), 2000)
})

test('canPrefetchOnIntent allows Safari/Firefox undefined navigator.connection while blocking slow/burst states', () => {
  const navState = { onLine: true, connection: undefined }
  let burst = false
  const stubDeps = {
    '@/router/commonPages': {
      HomePage: async () => ({}),
      PhotosPage: async () => ({}),
      AlbumList: async () => ({}),
      TicketPage: async () => ({}),
      PeopleList: async () => ({}),
      LocationList: async () => ({}),
      MemoryList: async () => ({}),
      ChapterList: async () => ({}),
      RelationsPage: async () => ({}),
    },
    '@/stores/albumStore': { useAlbumStore: () => ({}) },
    '@/stores/photoStore': { usePhotosPageStore: () => ({}) },
    '@/stores/ticketWalletStore': { useTicketWalletStore: () => ({}) },
    '@/stores/user': { useUserStore: () => ({ token: 'tok' }) },
    '@/stores/dataRevisionStore': { useDataRevisionStore: () => ({ isScanBurstActive: burst, revisions: { faces: 11, photos: 9 } }) },
    '@/api/face': {
      faceApi: {
        prefetchPeopleDefaultView: async () => {
          peoplePrefetches += 1
        },
      },
    },
    '@/api/location': { locationService: {} },
  }
  let peoplePrefetches = 0
  const mod = loadTsModule('composables/useNavPrefetch.ts', stubDeps, {
    navigator: navState,
    globalThis: { __tsIsScanBurstActive: () => burst },
  })

  // Safari / Firefox / Tauri (connection === undefined) -> allowed!
  assert.equal(mod.canPrefetchOnIntent(), true)
  // Save-Data -> blocked
  navState.connection = { saveData: true, effectiveType: '4g' }
  assert.equal(mod.canPrefetchOnIntent(), false)
  // 3G -> blocked
  navState.connection = { saveData: false, effectiveType: '3g' }
  assert.equal(mod.canPrefetchOnIntent(), false)
  // 4G -> allowed, and /album/people prefetches people list once per domain revision
  navState.connection = { saveData: false, effectiveType: '4g', downlink: 10, rtt: 40 }
  assert.equal(mod.canPrefetchOnIntent(), true)
  mod.prefetchRouteTarget('/album/people')
  mod.prefetchRouteTarget('/album/people')
  assert.equal(peoplePrefetches, 1)
  // Active scan burst -> hover intent blocked, explicit click pointerdown still prefetches
  burst = true
  assert.equal(mod.canPrefetchOnIntent(), false)
  mod.prefetchRouteTarget('/album/people?view=solo')
  assert.equal(peoplePrefetches, 1)
})

test('analysis updates only include completed photos, once per SSE batch', () => {
  pinia.setActivePinia(pinia.createPinia())
  const store = loadTsModule('stores/dataRevisionStore.ts').useDataRevisionStore()
  const item = (type, id, status = 'completed') => ({
    event: 'task.updated', data: { type, status, payload: { photo_id: id } },
  })
  const rev = store.revisions.photos
  store.observeTaskEvents([item('IMAGE_SCORE', 'one'), item('IMAGE_EMBEDDING', 'one'),
    item('IMAGE_SCORE', 'two', 'processing'), item('OCR', 'three'), item('VISUAL_DESCRIPTION', 'four')])
  assert.deepEqual([...store.analysisUpdates], ['one', 'four'])
  assert.equal(store.revisions.photos, rev)
  store.reset()
  assert.equal(store.analysisUpdates.length, 0)
})
