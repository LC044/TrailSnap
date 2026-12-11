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

function loadEngine() {
  const chinaGeo = loadTsModule('utils/lifeOdysseyChinaGeo.ts')
  const worldGeo = loadTsModule('utils/lifeOdysseyWorldGeo.ts')
  return loadTsModule('utils/lifeOdysseyEngine.ts', {
    '@/utils/mediaUrl': { thumbnailUrl: (id, size) => `/api/medias/${id}/thumb?size=${size}` },
    '@/utils/lifeOdysseyChinaGeo': chinaGeo,
    '@/utils/lifeOdysseyWorldGeo': worldGeo,
  })
}

test('cleanPlaceName strips admin suffixes, maps special regions, and falls back for empty names', () => {
  const engine = loadEngine()

  assert.equal(engine.cleanPlaceName(''), '未知地点')
  assert.equal(engine.cleanPlaceName('北京市'), '北京')
  assert.equal(engine.cleanPlaceName('广东省'), '广东')
  assert.equal(engine.cleanPlaceName('新疆维吾尔自治区'), '新疆')
  assert.equal(engine.cleanPlaceName('西双版纳傣族自治州'), '西双版纳')
  assert.equal(engine.cleanPlaceName('巴音郭楞蒙古自治州'), '巴州')
  // 自治州/自治县去行政后缀并剥离民族名
  assert.equal(engine.cleanPlaceName('延边朝鲜族自治州'), '延边')
  assert.equal(engine.cleanPlaceName('大通回族土族自治县'), '大通')
  // 非行政后缀保持原样
  assert.equal(engine.cleanPlaceName('杭州'), '杭州')
})

test('normalizeProvinceCanonical maps shorthand provinces and keeps fully qualified names intact', () => {
  const engine = loadEngine()

  assert.equal(engine.normalizeProvinceCanonical('北京'), '北京市')
  assert.equal(engine.normalizeProvinceCanonical('上海'), '上海市')
  assert.equal(engine.normalizeProvinceCanonical('新疆'), '新疆维吾尔自治区')
  assert.equal(engine.normalizeProvinceCanonical('西藏'), '西藏自治区')
  assert.equal(engine.normalizeProvinceCanonical('内蒙古'), '内蒙古自治区')
  assert.equal(engine.normalizeProvinceCanonical('香港特别行政区'), '香港特别行政区')
  // 已经是完整省名的保持不变
  assert.equal(engine.normalizeProvinceCanonical('广东省'), '广东省')
  assert.equal(engine.normalizeProvinceCanonical('陕西省'), '陕西省')
  assert.equal(engine.normalizeProvinceCanonical('北京市'), '北京市')
})

test('haversineKm measures great-circle distance, is symmetric, and returns 0 for identical points', () => {
  const engine = loadEngine()

  assert.equal(engine.haversineKm(39.9042, 116.4074, 39.9042, 116.4074), 0)

  const beijingShanghai = engine.haversineKm(39.9042, 116.4074, 31.2304, 121.4737)
  assert.ok(beijingShanghai > 1000 && beijingShanghai < 1100, `unexpected distance: ${beijingShanghai}`)

  const shanghaiBeijing = engine.haversineKm(31.2304, 121.4737, 39.9042, 116.4074)
  assert.equal(shanghaiBeijing, beijingShanghai)

  // 同一纬度带内经度差 1 度约 111 km
  const oneDegree = engine.haversineKm(0, 0, 0, 1)
  assert.ok(oneDegree > 110 && oneDegree < 112, `unexpected longitude distance: ${oneDegree}`)
})

test('generatePostcardDataUri returns a deterministic offline SVG data URI per city/year/mood', () => {
  const engine = loadEngine()

  const alpine = engine.generatePostcardDataUri('杭州', 2024, 'alpine')
  assert.ok(alpine.startsWith('data:image/svg+xml;utf8,'))
  assert.ok(alpine.includes('%230f2942'), 'alpine palette color missing')
  assert.ok(decodeURIComponent(alpine.slice('data:image/svg+xml;utf8,'.length)).includes('<svg'))

  // 同一入参命中缓存，返回完全一致的字符串
  assert.equal(engine.generatePostcardDataUri('杭州', 2024, 'alpine'), alpine)

  // 不同情绪使用不同调色板
  const coast = engine.generatePostcardDataUri('杭州', 2024, 'coast')
  assert.notEqual(coast, alpine)
  assert.ok(coast.includes('%230d3b56'), 'coast palette color missing')

  // 不同城市得到不同的山脊几何（哈希取自城市名）
  const other = engine.generatePostcardDataUri('成都', 2024, 'alpine')
  assert.notEqual(other, alpine)

  // 城市名中的 HTML 危险字符被剥离，不会原样进入 SVG
  const unsafe = engine.generatePostcardDataUri('<script>"x"&</script>', 2024, 'alpine')
  const decoded = decodeURIComponent(unsafe.slice('data:image/svg+xml;utf8,'.length))
  assert.ok(!decoded.includes('<script'), 'unsafe city name leaked into SVG')
  assert.ok(!decoded.includes('"x"'), 'unsafe quotes leaked into SVG')
})
