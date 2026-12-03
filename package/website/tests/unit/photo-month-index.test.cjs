const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

const compilerOptions = { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }

function loadStoreModule(albumService) {
  const deps = {
    '@/api/album': { albumService },
    '@/api/search': { default: { searchPhotos: async () => [] } },
    '@/config/server': { toServerUrl: url => url },
    '@/utils/mediaUrl': { thumbnailUrl: id => `/thumb/${id}` },
  }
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
  return module.exports
}

// 生成指定日期的片（本地时间，避免时区把日期挪到前一天）
function makePhoto(id, year, month, day) {
  const mm = String(month).padStart(2, '0')
  const dd = String(day).padStart(2, '0')
  return {
    id,
    filename: `${id}.jpg`,
    photo_time: `${year}-${mm}-${dd}T10:00:00`,
    width: 100,
    height: 100,
  }
}

// 构造 store，并把 timeline 交给它
function buildStore(timeline, makePhotos) {
  const previousStorage = global.localStorage
  global.localStorage = { getItem: () => null, setItem: () => {}, removeItem: () => {} }
  try {
    const albumService = {
      getAllPhotos: async (_skip, count, filters) => {
        const [year, month] = String(filters.start_time).slice(0, 7).split('-').map(Number)
        const list = []
        for (let i = 0; i < count; i++) {
          list.push(makePhotos(year, month, i))
        }
        return list
      },
      getTimelineStats: async () => ({ total_photos: 0, timeline: [] }),
      getPhotos: async () => [],
    }
    const exports = loadStoreModule(albumService)
    const store = exports.photoStoreSetup()
    store.timelineStats.value = {
      total_photos: timeline.reduce((sum, item) => sum + item.count, 0),
      timeline,
    }
    return { store, exports }
  } finally {
    global.localStorage = previousStorage
  }
}

test('按月加载把跨天同月的照片放进同一个月偏移区间', async () => {
  const timeline = [
    { year: 2026, month: 10, day: 2, count: 2 },
    { year: 2026, month: 10, day: 1, count: 3 },
    { year: 2026, month: 9, day: 8, count: 4 },
  ]
  const { store } = buildStore(timeline, (year, month, i) =>
    makePhoto(`${year}-${month}-${i}`, year, month, 8 + Math.floor(i / 2)))

  await store.loadPhotosByMonth(2026, 9)

  // 10 月两张日合计 5 张，排在前面；9 月的 4 张从偏移 5 开始
  const offsets = [...store.photoOffsetMap.keys()].sort((a, b) => a - b)
  assert.deepEqual(offsets, [5, 6, 7, 8])
  assert.equal(store.monthPhotosMap.get('2026-09').length, 4)
  assert.equal(store.isMonthLoaded(2026, 9), true)
  assert.equal(store.isMonthLoaded(2026, 10), false)
})

test('按月加载后按天建立索引，并标记已加载照片', async () => {
  const timeline = [
    { year: 2026, month: 9, day: 9, count: 2 },
    { year: 2026, month: 9, day: 8, count: 2 },
  ]
  const { store } = buildStore(timeline, (year, month, i) =>
    makePhoto(`${year}-${month}-${i}`, year, month, i < 2 ? 8 : 9))

  await store.loadPhotosByMonth(2026, 9)

  assert.equal(store.dayPhotosMap.get('2026-9-8').length, 2)
  assert.equal(store.dayPhotosMap.get('2026-9-9').length, 2)
  assert.equal(store.hasLoadedPhoto('2026-9-0'), true)
  assert.equal(store.hasLoadedPhoto('2026-9-9'), false)
  assert.equal(store.hasLoadedPhoto('not-loaded'), false)
})

test('缓存超过上限时驱逐最早缓存的月份，但保留指定月份与至少 6 个月', async () => {
  const months = []
  for (let month = 1; month <= 8; month++) months.push({ year: 2026, month, day: 15, count: 700 })
  const { store } = buildStore(months, (year, month, i) =>
    makePhoto(`${year}-${month}-${i}`, year, month, (i % 28) + 1))

  for (const item of months) {
    await store.loadPhotosByMonth(item.year, item.month)
  }
  assert.equal(store.monthPhotosMap.size, 8)

  store.pruneLoadedMonths(new Set(['2026-01']))

  // 保留 2026-01，驱逐最早的其他月份 2026-02
  assert.equal(store.monthPhotosMap.size, 7)
  assert.equal(store.isMonthLoaded(2026, 1), true)
  assert.equal(store.isMonthLoaded(2026, 2), false)
  assert.equal(store.hasLoadedPhoto('2026-2-0'), false)
  assert.equal(store.dayPhotosMap.get('2026-2-1'), undefined)
})
