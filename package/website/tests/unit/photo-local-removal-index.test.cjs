const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

function harness() {
  const photo = (id, photoTime) => ({ id, width: 100, height: 100, filename: id, photo_time: photoTime })
  const photos = [
    photo('a', '2026-10-01T12:00:00'),
    photo('b', '2026-10-01T18:00:00'),
    photo('c', '2026-10-02T09:00:00'),
  ]
  const stats = {
    total_photos: 3,
    timeline: [
      { year: 2026, month: 10, day: 1, count: 2 },
      { year: 2026, month: 10, day: 2, count: 1 },
    ],
  }
  const api = { getTimelineStats: async () => stats, getAllPhotos: async () => photos }
  const deps = {
    '@/api/album': { albumService: api },
    '@/api/search': {},
    '@/config/server': { toServerUrl: url => url },
    '@/utils/mediaUrl': { thumbnailUrl: id => `/thumb/${id}` },
  }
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
  return { store, api, photo, photos }
}

test('removing a photo updates the month/day index, the offset map and the timeline counters', async () => {
  const { store } = harness()
  await store.loadPhotosByMonth(2026, 10)

  assert.equal(store.monthPhotosMap.get('2026-10').length, 3)
  assert.deepEqual(store.dayPhotosMap.get('2026-10-1').map(p => p.id), ['b', 'a'])
  assert.deepEqual(store.dayPhotosMap.get('2026-10-2').map(p => p.id), ['c'])

  store.removeLocalPhotos(['b'])

  assert.deepEqual(store.images.value.map(p => p.id), ['c', 'a'])
  assert.deepEqual(store.monthPhotosMap.get('2026-10').map(p => p.id), ['c', 'a'])
  assert.deepEqual(store.dayPhotosMap.get('2026-10-1').map(p => p.id), ['a'])
  assert.deepEqual(store.dayPhotosMap.get('2026-10-2').map(p => p.id), ['c'])
  assert.equal(store.hasLoadedPhoto('b'), false)
  assert.equal(store.hasLoadedPhoto('a'), true)
  assert.equal(store.hasLoadedPhoto('c'), true)

  assert.equal([...store.photoOffsetMap.values()].some(p => p.id === 'b'), false)
  assert.equal(store.photoOffsetMap.size, 2)

  assert.equal(store.timelineStats.value.total_photos, 2)
  assert.deepEqual(
    store.timelineStats.value.timeline.map(item => [item.day, item.count]),
    [[1, 1], [2, 1]],
  )
})

test('removing every photo of a day drops that day from the timeline', async () => {
  const { store } = harness()
  await store.loadPhotosByMonth(2026, 10)

  store.removeLocalPhotos(['a', 'b'])

  assert.deepEqual(store.images.value.map(p => p.id), ['c'])
  assert.equal(store.monthPhotosMap.get('2026-10').length, 1)
  assert.equal(store.dayPhotosMap.has('2026-10-1'), false)
  assert.equal(store.timelineStats.value.total_photos, 1)
  assert.deepEqual(
    store.timelineStats.value.timeline.map(item => [item.day, item.count]),
    [[2, 1]],
  )
})

test('removing an unknown photo id leaves the gallery and the timeline untouched', async () => {
  const { store } = harness()
  await store.loadPhotosByMonth(2026, 10)

  store.removeLocalPhotos(['missing'])

  assert.deepEqual(store.images.value.map(p => p.id), ['c', 'b', 'a'])
  assert.equal(store.monthPhotosMap.get('2026-10').length, 3)
  assert.equal(store.timelineStats.value.total_photos, 3)
  assert.equal(store.timelineStats.value.timeline.length, 2)
})