const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

const srcRoot = path.resolve(__dirname, '../../src')

function loadTsModule(relPath, customRequires = {}) {
  const fullPath = path.join(srcRoot, relPath)
  const code = fs.readFileSync(fullPath, 'utf8')
  const transpiled = ts.transpileModule(code, {
    compilerOptions: {
      target: ts.ScriptTarget.ES2022,
      module: ts.ModuleKind.CommonJS,
    },
  }).outputText
  const module = { exports: {} }
  vm.runInNewContext(transpiled, {
    module,
    exports: module.exports,
    require: (spec) => {
      if (spec in customRequires) return customRequires[spec]
      throw new Error(`Unexpected require in ${relPath}: ${spec}`)
    },
    Date,
    Math,
    Map,
    Set,
    Number,
    String,
    Boolean,
    Array,
    Object,
    RegExp,
    encodeURIComponent,
  })
  return module.exports
}

function loadOdysseyEngine() {
  const chinaGeo = loadTsModule('utils/lifeOdysseyChinaGeo.ts')
  const worldGeo = loadTsModule('utils/lifeOdysseyWorldGeo.ts')
  return loadTsModule('utils/lifeOdysseyEngine.ts', {
    '@/utils/mediaUrl': { thumbnailUrl: (id, size) => `/api/medias/${id}/thumb?size=${size}` },
    '@/utils/lifeOdysseyChinaGeo': chinaGeo,
    '@/utils/lifeOdysseyWorldGeo': worldGeo,
  })
}

test('resolveStopGeography resolves China provinces, HK/MO/TW aliases, and overseas countries', () => {
  const engine = loadOdysseyEngine()

  const xian = engine.resolveStopGeography(34.26, 108.94, '陕西省', '中国')
  assert.equal(xian.isDomestic, true)
  assert.equal(xian.country, '中国')
  assert.equal(xian.province, '陕西省')

  const taiwan = engine.resolveStopGeography(25.03, 121.56, '', '臺灣')
  assert.equal(taiwan.isDomestic, true)
  assert.equal(taiwan.countryCode, 'CN')

  const singapore = engine.resolveStopGeography(1.3521, 103.8198, '', '')
  assert.equal(singapore.isDomestic, false)
  assert.equal(singapore.country, '新加坡')
  assert.equal(singapore.countryCode, 'SG')

  const paris = engine.resolveStopGeography(48.8566, 2.3522, '', 'France')
  assert.equal(paris.isDomestic, false)
  assert.equal(paris.country, '法国')
})

test('compileLifeOdyssey sorts same-day stops by exact startTime, drops Null-Island (0,0), and segments away trips at Home Base', () => {
  const engine = loadOdysseyEngine()

  // Simulate descending timeline nodes returned by backend (/api/locations/timeline)
  const timelineNodes = [
    {
      type: 'stay',
      startDate: '2025-02-19',
      endDate: '2025-02-19',
      startTime: '2025-02-19 12:00:08',
      endTime: '2025-02-19 12:02:45',
      locationName: '九寨沟景区',
      level: 'scene',
      lat: 33.1941,
      lng: 103.8936,
      photoCount: 4,
    },
    {
      type: 'stay',
      startDate: '2025-02-14',
      endDate: '2025-02-17',
      startTime: '2025-02-14 18:01:05',
      endTime: '2025-02-17 22:09:39',
      locationName: '西安市',
      level: 'city',
      lat: 34.0389,
      lng: 108.768,
      photoCount: 30,
    },
    {
      type: 'stay',
      startDate: '2025-02-13',
      endDate: '2025-02-13',
      startTime: '2025-02-13 10:53:26',
      endTime: '2025-02-13 16:16:05',
      locationName: '九寨沟景区',
      level: 'scene',
      lat: 33.1318,
      lng: 103.9047,
      photoCount: 190,
    },
    // Same-day 2025-02-09 in backend DESCENDING order: afternoon Siguniangshan before morning Aba
    {
      type: 'stay',
      startDate: '2025-02-09',
      endDate: '2025-02-09',
      startTime: '2025-02-09 13:12:13',
      endTime: '2025-02-09 16:38:11',
      locationName: '四姑娘山景区',
      level: 'scene',
      lat: 31.1847,
      lng: 102.77,
      photoCount: 94,
    },
    {
      type: 'stay',
      startDate: '2025-02-09',
      endDate: '2025-02-09',
      startTime: '2025-02-09 09:11:08',
      endTime: '2025-02-09 11:48:11',
      locationName: '阿坝藏族羌族自治州',
      level: 'city',
      lat: 30.922,
      lng: 103.0468,
      photoCount: 37,
    },
    {
      type: 'stay',
      startDate: '2025-02-06',
      endDate: '2025-02-08',
      startTime: '2025-02-06 20:56:21',
      endTime: '2025-02-08 15:37:58',
      locationName: '成都市',
      level: 'city',
      lat: 30.7287,
      lng: 104.1268,
      photoCount: 237,
    },
    // Bogus (0, 0) Null-Island GPS point must be excluded
    {
      type: 'stay',
      startDate: '2025-02-05',
      endDate: '2025-02-05',
      startTime: '2025-02-05 00:00:00',
      endTime: '2025-02-05 00:00:00',
      locationName: 'Sedco 710',
      level: 'city',
      lat: 0,
      lng: 0,
      photoCount: 1,
    },
    {
      type: 'stay',
      startDate: '2025-02-01',
      endDate: '2025-02-02',
      startTime: '2025-02-01 21:03:27',
      endTime: '2025-02-02 18:25:27',
      locationName: '西安市',
      level: 'city',
      lat: 34.3083,
      lng: 108.9025,
      photoCount: 120,
    },
    {
      type: 'stay',
      startDate: '2025-01-10',
      endDate: '2025-01-20',
      startTime: '2025-01-10 09:00:00',
      endTime: '2025-01-20 18:00:00',
      locationName: '西安市',
      level: 'city',
      lat: 34.26,
      lng: 108.94,
      photoCount: 300,
    },
  ]

  const footprintCities = [
    { name: '西安市', province: '陕西省', country: '中国', lat: 34.26, lng: 108.94, photo_count: 450, cover_id: null },
    { name: '成都市', province: '四川省', country: '中国', lat: 30.72, lng: 104.12, photo_count: 237, cover_id: null },
    { name: '阿坝藏族羌族自治州', province: '四川省', country: '中国', lat: 30.92, lng: 103.04, photo_count: 180, cover_id: null },
  ]

  const rawStops = engine.buildStopsFromUserLibrary(timelineNodes, footprintCities)
  const compiled = engine.compileLifeOdyssey(rawStops, {
    id: 'test-real',
    title: '测试行迹',
    subtitle: '',
    isDemo: false,
  })

  // 1. (0,0) Sedco 710 filtered out; consecutive initial 西安 merged; exact chronological order preserved!
  const names = Array.from(compiled.stops, s => s.shortCity)
  assert.deepEqual(names, ['西安', '成都', '阿坝', '四姑娘山景区', '九寨沟景区', '西安', '九寨沟景区'])
  assert.equal(compiled.superlatives.homeBaseCity, '西安')

  // 2. Sichuan trip is cleanly isolated between the two 西安 Home Base stays (no 西安 ⇄ 九寨沟 pollution!)
  const sichuanTrip = Array.from(compiled.journeys).find(j => Array.from(j.locations).includes('成都'))
  assert.ok(sichuanTrip, 'Expected Sichuan away trip to be segmented cleanly')
  assert.equal(sichuanTrip.isHomeStay, false)
  assert.deepEqual(Array.from(sichuanTrip.locations), ['成都', '阿坝', '四姑娘山景区', '九寨沟景区'])
  assert.equal(sichuanTrip.startDate, '2025-02-06')
  assert.equal(sichuanTrip.endDate, '2025-02-13')

  // 3. Even inside a narrow date slice where 西安 has fewer photos, homeCityHint keeps 西安 as Home Base
  const sliceCompiled = engine.compileLifeOdyssey(rawStops.slice(0, 6), {
    id: 'test-slice',
    title: '区间行迹',
    subtitle: '',
    isDemo: false,
    homeCityHint: '西安',
  })
  assert.equal(sliceCompiled.superlatives.homeBaseCity, '西安')
})

test('LifeOdysseyView keeps mobile HUD compact, avoids duplicate time triggers, streamlines bottom player, and prevents highlighted label overlap', () => {
  const { parse, compileTemplate } = require('vue/compiler-sfc')
  const source = fs.readFileSync(path.join(srcRoot, 'views/album/location/LifeOdysseyView.vue'), 'utf8')
  const { descriptor, errors } = parse(source)
  assert.deepEqual(errors, [])
  const tpl = compileTemplate({ source: descriptor.template.content, filename: 'LifeOdysseyView.vue', id: 'odyssey-test' })
  assert.deepEqual(tpl.errors, [])
  const transpiled = ts.transpileModule(descriptor.scriptSetup.content, {
    compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext },
    reportDiagnostics: true,
  })
  assert.deepEqual(transpiled.diagnostics, [])

  // 1. Mobile defaults HUD to compact 2-line capsule while keeping scale switcher & 街道图 directly accessible
  assert.match(source, /const isMobileViewport = useMediaQuery\('\(max-width: 767px\)'\)/)
  assert.match(source, /const hudCollapsed = ref\(typeof window !== 'undefined' \? window\.innerWidth < 768 : false\)/)
  assert.match(source, /v-if="standalone \|\| !isMobileViewport" ref="timeMenuRef"/)

  // 2. Mobile bottom player decouples waveform & right zoom tower from desktop localStorage defaults
  assert.match(source, /const mobileShowWaveform = ref\(false\)/)
  assert.match(source, /const mobileShowZoom = ref\(false\)/)
  assert.match(source, /<template v-if="isMobileViewport">/)
  assert.match(source, /aria-label="轨迹视图设置"/)

  // 3. Canvas city labels check collision even for highlighted stops (flipping above dot or skipping on overlap)
  assert.match(source, /if \(overlapsPlaced\(box\)\)/)
  assert.doesNotMatch(source, /if \(!isHighlight && placedBoxes\.some/)
})
