const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const { watch } = require('vue')

function harness() {
  const photo = id => ({ id, width: 100, height: 100, filename: id, photo_time: '2026-10-01T12:00:00' })
  const stats = { total_photos: 1, timeline: [{ year: 2026, month: 10, day: 1, count: 1 }] }
  const api = { getTimelineStats: async () => stats, getAllPhotos: async () => [photo('old')] }
  const deps = { '@/api/album': { albumService: api }, '@/api/search': {}, '@/config/server': { toServerUrl: url => url }, '@/utils/mediaUrl': { thumbnailUrl: id => `/thumb/${id}` } }
  const compilerOptions = { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }
  for (const helper of ['mediaTypeFilters', 'videoDuration']) {
    const helperExports = {}
    const helperSource = fs.readFileSync(path.resolve(__dirname, `../../src/utils/${helper}.ts`), 'utf8')
    const helperCode = ts.transpileModule(helperSource, { compilerOptions }).outputText
    vm.runInThisContext(`(function(exports){${helperCode}\n})`)(helperExports)
    deps[`@/utils/${helper}`] = helperExports
  }
  const source = fs.readFileSync(path.resolve(__dirname, '../../src/stores/photoStore.ts'), 'utf8')
  const code = ts.transpileModule(source, { compilerOptions }).outputText
  const module = { exports: {} }
  vm.runInThisContext(`(function(require,module,exports){${code}\n})`)(name => deps[name] || require(name), module, module.exports)
  const store = module.exports.photoStoreSetup()
  store.timelineStats.value = stats
  return { store, api, photo, exports: module.exports }
}

test('photo mapping formats video seconds with minute and hour boundaries', () => {
  const { exports, photo } = harness()
  for (const [duration, display] of [[5.9, '00:05'], [65.8, '01:05'], [3665.9, '1:01:05'], [null, '00:00']]) {
    assert.equal(exports.mapPhotoToImage({ ...photo('video'), file_type: 'video', duration }).duration, display)
  }
})

test('condition search applies the same filters to statistics, months and sort changes', async () => {
  const { store, api, photo } = harness()
  store.browseEnabled.value = true
  store.searchFilters.value = { search_type: 'location', search_text: '西安市' }
  store.selectedFilters.years = [2026]
  const seen = []
  api.getTimelineStats = async (_album, filters) => {
    seen.push(filters)
    return { total_photos: 1, timeline: [{ year: 2026, month: 10, day: 1, count: 1 }] }
  }
  api.getAllPhotos = async (_skip, _count, filters) => { seen.push(filters); return [photo('match')] }
  await store.loadPhotos(true)
  await store.loadPhotosByMonth(2026, 10)
  await store.changeTimeField('upload_time')
  assert.ok(seen.length >= 4)
  for (const filters of seen) {
    assert.equal(filters.search_type, 'location')
    assert.equal(filters.search_text, '西安市')
    assert.deepEqual([...filters.years], [2026])
  }
})

test('search store starts independently of persisted gallery filters and does not overwrite them', async () => {
  const { exports } = harness()
  const { createPinia, setActivePinia } = require('pinia')
  setActivePinia(createPinia())
  const previous = global.localStorage
  const data = new Map([['trailsnap:selectedFilters', JSON.stringify({ timestamp: Date.now(), data: { years: [2020], cities: ['杭州'], file_types: [] } })]])
  global.localStorage = { getItem: key => data.get(key) ?? null, setItem: (key, value) => data.set(key, value) }
  try {
    const before = data.get('trailsnap:selectedFilters')
    const search = exports.useSearchPhotosStore()
    assert.deepEqual([...search.selectedFilters.years], [])
    assert.deepEqual([...search.selectedFilters.cities], [])
    search.selectedFilters.years.push(2026)
    await require('vue').nextTick()
    assert.equal(data.get('trailsnap:selectedFilters'), before)
  } finally { global.localStorage = previous }
})

test('background refresh keeps old photos until new data is ready, with no empty frame', async () => {
  const { store, api, photo } = harness()
  await store.loadPhotosByMonth(2026, 10)
  let release
  api.getAllPhotos = () => new Promise(resolve => { release = resolve })
  const lengths = []
  const stop = watch(store.images, photos => lengths.push(photos.length), { flush: 'sync' })
  const refresh = store.refreshCurrentContext()
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(store.images.value[0].id, 'old')
  assert.equal(store.loading.value, false)
  release([photo('new')]); await refresh
  assert.equal(store.images.value[0].id, 'new')
  assert.deepEqual(lengths, [1]); stop()
})

test('failed refresh preserves content and pending revision; changed filters discard late responses', async () => {
  const { store, api, photo } = harness()
  await store.loadPhotosByMonth(2026, 10)
  store.markDataStale('PROCESS_BASIC')
  api.getAllPhotos = async () => { throw new Error('offline') }
  await assert.rejects(store.refreshCurrentContext(), /offline/)
  assert.equal(store.images.value[0].id, 'old')
  assert.equal(store.dataStale.value, true)
  let release
  api.getAllPhotos = () => new Promise(resolve => { release = resolve })
  const refresh = store.refreshCurrentContext()
  await new Promise(resolve => setImmediate(resolve))
  store.selectedFilters.years = [2025]
  release([photo('late')]); await refresh
  assert.equal(store.images.value[0].id, 'old')
})

test('months loaded while a refresh is running keep their virtual offsets', async () => {
  const { store, api, photo } = harness()
  const stats = { total_photos: 2, timeline: [
    { year: 2026, month: 10, day: 1, count: 1 },
    { year: 2026, month: 9, day: 1, count: 1 },
  ] }
  store.timelineStats.value = stats
  api.getTimelineStats = async () => stats
  await store.loadPhotosByMonth(2026, 10)
  let release
  api.getAllPhotos = async (_offset, _count, filters) => filters.start_time.startsWith('2026-09')
    ? [{ ...photo('september'), photo_time: '2026-09-01T12:00:00' }]
    : await new Promise(resolve => { release = resolve })
  const refresh = store.refreshCurrentContext()
  await new Promise(resolve => setImmediate(resolve))
  await store.loadPhotosByMonth(2026, 9)
  release([photo('new')]); await refresh
  assert.deepEqual([...store.photoOffsetMap.values()].map(image => image.id), ['new', 'september'])
})

test('time sorting publishes complete data atomically and keeps the same photo across years', async () => {
  const { store, api, photo } = harness()
  store.browseEnabled.value = true
  const a = { id: 'a', width: 100, height: 100, time: '2020-05-01T12:00:00', has_photo_time: true }
  store.images.value = [store.mapTimelinePhoto(a)]
  api.getTimelineStats = async (_album, filters) => {
    assert.equal(filters.time_field, 'upload_time')
    return { total_photos: 1, timeline: [{ year: 2026, month: 10, day: 1, count: 1 }] }
  }
  let release
  api.getAllPhotos = async (_skip, _count, filters) => {
    if (filters.ids) return [{ ...a, time: '2026-10-01T12:00:00' }]
    assert.equal(filters.browse_year, 2026)
    assert.equal(filters.browse_month, 10)
    return new Promise(resolve => { release = resolve })
  }
  const switching = store.changeTimeField('upload_time', store.images.value[0])
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(store.timeField.value, 'photo_time')
  assert.equal(new Date(store.images.value[0].timestamp).getFullYear(), 2020)
  release([{ ...a, time: '2026-10-01T12:00:00' }]); assert.equal(await switching, true)
  assert.equal(store.timeField.value, 'upload_time')
  assert.equal(store.images.value[0].id, 'a')
  assert.equal(new Date(store.images.value[0].timestamp).getFullYear(), 2026)
})

test('timeline mapping supports cached legacy dates without crossing a present null time', () => {
  const { store, photo } = harness()
  store.browseEnabled.value = true
  const legacy = { ...photo('legacy'), photo_time: '2020-05-01T12:00:00', upload_time: '2026-10-01T12:00:00' }
  const capture = store.mapTimelinePhoto(legacy)
  assert.equal(new Date(capture.timestamp).getFullYear(), 2020)
  store.timeField.value = 'upload_time'
  const added = store.mapTimelinePhoto(legacy)
  assert.equal(new Date(added.timestamp).getFullYear(), 2026)
  const unknown = store.mapTimelinePhoto({ ...legacy, time: null })
  assert.ok(Number.isNaN(unknown.timestamp))
})

test('superseded time queries and failures cannot replace the visible dataset', async () => {
  const { store, api, photo } = harness()
  store.browseEnabled.value = true
  store.images.value = [store.mapTimelinePhoto(photo('old'))]
  let release
  api.getAllPhotos = () => new Promise(resolve => { release = resolve })
  const pending = store.changeTimeField('upload_time', null, () => false)
  await new Promise(resolve => setImmediate(resolve))
  release([photo('stale')]); assert.equal(await pending, false)
  assert.equal(store.images.value[0].id, 'old')
  api.getAllPhotos = async () => { throw new Error('offline') }
  await assert.rejects(store.changeTimeField('upload_time'), /offline/)
  assert.equal(store.timeField.value, 'photo_time')
  assert.equal(store.images.value[0].id, 'old')
})

test('unknown times stay unknown, sort last, and load through an explicit unknown bucket', async () => {
  const { store, api, photo } = harness()
  store.browseEnabled.value = true
  const unknown = { id: 'unknown', width: 100, height: 100, time: null, has_photo_time: false }
  store.timelineStats.value = { total_photos: 2, timeline: [
    { year: 2026, month: 10, day: 1, count: 1 }, { year: 0, month: 0, day: 0, count: 1 },
  ] }
  api.getAllPhotos = async (_skip, _count, filters) => {
    assert.equal(filters.browse_year, 0)
    assert.equal(filters.browse_month, undefined)
    return [unknown]
  }
  await store.loadPhotosByMonth(0, 0)
  assert.ok(Number.isNaN(store.images.value[0].timestamp))
  assert.equal(store.images.value[0].hasPhotoTime, false)
  assert.equal(store.photoOffsetMap.get(1).id, 'unknown')
})

test('a drill-down waits for the same in-flight month rather than treating it as loaded', async () => {
  const { store, api, photo } = harness()
  let release, calls = 0
  api.getAllPhotos = () => { calls++; return new Promise(resolve => { release = resolve }) }
  const background = store.loadPhotosByMonth(2026, 10)
  let finished = false
  const navigation = store.loadPhotosByMonth(2026, 10).then(() => { finished = true })
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(finished, false)
  assert.equal(calls, 1)
  release([photo('a')]); await Promise.all([background, navigation])
  assert.equal(finished, true)
  assert.equal(store.images.value[0].id, 'a')
})

test('overview sorting only resolves its anchor and defers the full month until drill-down', async () => {
  const { store, api, photo } = harness()
  store.browseEnabled.value = true
  const a = { id: 'a', width: 100, height: 100, time: '2026-10-01T12:00:00', has_photo_time: true }
  let fullMonthLoads = 0
  api.getAllPhotos = async (_offset, count, filters) => {
    if (filters.ids) { assert.equal(count, 1); assert.deepEqual(filters.ids, ['a']) }
    else fullMonthLoads++
    return [{ ...a, time: '2026-10-01T12:00:00' }]
  }
  await store.loadPhotosByMonth(2026, 10)
  await store.changeTimeField('upload_time', store.images.value[0], () => true, false)
  assert.equal(fullMonthLoads, 1)
  await store.loadPhotosByMonth(2026, 10)
  assert.equal(fullMonthLoads, 2)
})


test('gallery chunks load the requested offset once and leave the month available for a full load', async () => {
  const { store, api, photo } = harness()
  const requests = []
  api.getAllPhotos = async (skip, count, filters) => {
    requests.push({ skip, count, filters })
    return [photo('slice')]
  }
  const pending = store.loadPhotoChunk(2026, 10, 96, 48)
  assert.equal(store.loadPhotoChunk(2026, 10, 96, 48), pending)
  assert.equal(await pending, true)
  assert.deepEqual(requests.map(({ skip, count }) => [skip, count]), [[96, 48]])
  assert.equal(requests[0].filters.browse_month, 10)
  assert.equal(store.photoChunks.get('2026-10:96')[0].id, 'slice')
  assert.equal(store.isPartialPhotoMonth(2026, 10), true)
  await store.loadPhotosByMonth(2026, 10)
  assert.equal(store.isPartialPhotoMonth(2026, 10), false)
})

test('refresh drops partial chunks and removes their stale photos from the shared list', async () => {
  const { store, api, photo } = harness()
  store.browseEnabled.value = true
  api.getAllPhotos = async () => [photo('deleted')]
  assert.equal(await store.loadPhotoChunk(2026, 10, 0, 48), true)
  assert.deepEqual(store.images.value.map(item => item.id), ['deleted'])

  api.getAllPhotos = async () => [photo('remaining')]
  await store.refreshCurrentContext()
  assert.equal(store.photoChunks.size, 0)
  assert.equal(store.images.value.length, 0)
  assert.equal(store.photoOffsetMap.size, 0)
  assert.equal(await store.loadPhotoChunk(2026, 10, 0, 48), true)
  assert.deepEqual(store.images.value.map(item => item.id), ['remaining'])
})

test('a reset invalidates an in-flight gallery chunk even with unchanged filters', async () => {
  const { store, api, photo } = harness()
  let release
  api.getAllPhotos = () => new Promise(resolve => { release = resolve })
  const stale = store.loadPhotoChunk(2026, 10, 0, 48)
  await Promise.resolve()
  store.resetAll()
  release([photo('stale')])
  assert.equal(await stale, false)
  assert.equal(store.photoChunks.size, 0)
  assert.equal(store.images.value.length, 0)
})

test('viewport-scoped month loads abort cleanly when scrolled out of range unless promoted by drill-down', async () => {
  const { store, api, photo } = harness()
  store.timelineStats.value = {
    total_photos: 3,
    timeline: [
      { year: 2026, month: 10, day: 1, count: 1 },
      { year: 2026, month: 9, day: 1, count: 1 },
      { year: 2026, month: 8, day: 1, count: 1 },
    ],
  }
  const signals = new Map()
  const resolvers = new Map()
  api.getAllPhotos = (_skip, _count, filters, options) => {
    const key = filters.start_time.slice(0, 7)
    signals.set(key, options?.signal)
    return new Promise((resolve, reject) => {
      options?.signal?.addEventListener('abort', () => {
        const err = new Error('Request canceled')
        err.name = 'CanceledError'
        err.code = 'ERR_CANCELED'
        reject(err)
      })
      resolvers.set(key, resolve)
    })
  }

  const oct = store.loadPhotosByMonth(2026, 10, undefined, false, { viewportScoped: true })
  const sep = store.loadPhotosByMonth(2026, 9, undefined, false, { viewportScoped: true })
  // Drill-down joins 2026-09 without viewportScoped -> must promote it so scroll cannot abort it
  const sepDrillDown = store.loadPhotosByMonth(2026, 9)
  const aug = store.loadPhotosByMonth(2026, 8, undefined, false, { viewportScoped: true })
  await Promise.resolve()

  // Viewport moved to 2026-08 only
  store.cancelViewportLoadsOutside(new Set(['2026-08']))
  assert.equal(signals.get('2026-10')?.aborted, true)
  assert.equal(signals.get('2026-09')?.aborted, false)
  assert.equal(signals.get('2026-08')?.aborted, false)

  await oct
  assert.equal(store.error.value, null)
  assert.equal(store.isMonthLoaded(2026, 10), false)

  resolvers.get('2026-09')([{ ...photo('sep-photo'), photo_time: '2026-09-01T12:00:00' }])
  resolvers.get('2026-08')([{ ...photo('aug-photo'), photo_time: '2026-08-01T12:00:00' }])
  await Promise.all([sep, sepDrillDown, aug])

  assert.equal(store.isMonthLoaded(2026, 9), true)
  assert.equal(store.isMonthLoaded(2026, 8), true)
  assert.deepEqual(store.dayPhotosMap.get('2026-9-1').map(p => p.id), ['sep-photo'])
  assert.deepEqual(store.dayPhotosMap.get('2026-8-1').map(p => p.id), ['aug-photo'])
  assert.deepEqual(store.images.value.map(p => p.id), ['sep-photo', 'aug-photo'])
})

test('LRU month pruning evicts oldest non-visible months when cached photo budget is exceeded', async () => {
  const { store, api, photo } = harness()
  const months = Array.from({ length: 8 }, (_, idx) => ({
    year: 2026,
    month: 10 - idx,
    day: 1,
    count: 1000,
  }))
  store.timelineStats.value = { total_photos: 8000, timeline: months }
  api.getAllPhotos = async (_skip, count, filters) => {
    const ym = filters.start_time.slice(0, 7)
    return Array.from({ length: count }, (_, i) => ({
      ...photo(`${ym}-${i}`),
      photo_time: `${ym}-01T12:00:00`,
    }))
  }

  for (const m of months) {
    await store.loadPhotosByMonth(m.year, m.month)
  }
  assert.equal(store.images.value.length, 8000)

  // Prune keeping current visible month 2026-03
  store.pruneLoadedMonths(new Set(['2026-03']))
  assert.equal(store.isMonthLoaded(2026, 10), false)
  assert.equal(store.dayPhotosMap.has('2026-10-1'), false)
  assert.equal(store.isMonthLoaded(2026, 3), true)
  assert.ok(store.images.value.length <= 6000)
})

test('PhotoGallery only uses store dayPhotosMap and month loading when props.photos matches store.images', () => {
  const gallerySource = fs.readFileSync(
    path.resolve(__dirname, '../../src/components/PhotoGallery.vue'),
    'utf8',
  )
  assert.match(
    gallerySource,
    /const usesStoreDataset = computed\(\(\) =>\s*Boolean\(store\.value && toRaw\(store\.value\.images\) === toRaw\(props\.photos\)\)/,
  )
  assert.match(gallerySource, /if \(!props\.active \|\| !usesStoreDataset\.value \|\| !galleryStore\) return/)
  assert.match(gallerySource, /if \(usesStoreDataset\.value && props\.timelineStats\?\.timeline && store\.value\?\.dayPhotosMap\)/)
})
