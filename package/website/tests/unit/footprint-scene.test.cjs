const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

// Values produced inside the vm sandbox carry that realm's prototypes, so
// deepStrictEqual would fail on identity; compare the serialized shape instead.
function assertJson(actual, expected, message) {
  assert.equal(JSON.stringify(actual), JSON.stringify(expected), message)
}

function loadScene() {
  const source = fs.readFileSync(path.join(__dirname, '../../src/utils/footprintScene.ts'), 'utf8')
  const code = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const module = { exports: {} }
  vm.runInNewContext(code, { module, exports: module.exports, Intl, Number, Math, String })
  return module.exports
}

test('haversine distance measures the great-circle gap between two cities', () => {
  const { haversineDistanceKm } = loadScene()
  const shanghai = [121.47, 31.23]
  const beijing = [116.4, 39.9]
  const km = haversineDistanceKm(shanghai, beijing)
  assert.ok(km > 1000 && km < 1120, `unexpected distance: ${km}`)
  assert.ok(Math.abs(haversineDistanceKm(shanghai, shanghai)) < 1e-9)
  // Invalid coordinates degrade to 0 instead of NaN so the UI never renders "NaN km".
  assert.equal(haversineDistanceKm([999, 0], beijing), 0)
  assert.equal(haversineDistanceKm(shanghai, [0, 999]), 0)
})

test('distance labels switch between metres-scale, kilometre and 万 km units', () => {
  const { formatDistanceKm } = loadScene()
  assert.equal(formatDistanceKm(0), '0 km')
  assert.equal(formatDistanceKm(-3), '0 km')
  assert.equal(formatDistanceKm(Number.NaN), '0 km')
  assert.equal(formatDistanceKm(0.42), '< 1 km')
  assert.equal(formatDistanceKm(12.6), '13 km')
  assert.equal(formatDistanceKm(1234.4), '1,234 km')
  assert.equal(formatDistanceKm(10000), '1.00 万 km')
  assert.equal(formatDistanceKm(123456), '12.35 万 km')
})

test('coordinate labels keep hemispheres and honour the requested precision', () => {
  const { formatCoordLabel } = loadScene()
  assert.equal(formatCoordLabel(31.23, 121.47), '31.23°N · 121.47°E')
  assert.equal(formatCoordLabel(-33.86, 151.2), '33.86°S · 151.20°E')
  assert.equal(formatCoordLabel(35.7, 139.7, 1), '35.7°N · 139.7°E')
  assert.equal(formatCoordLabel(null, 121.47), '')
  assert.equal(formatCoordLabel(31.23, undefined), '')
  assert.equal(formatCoordLabel(Number.NaN, 121.47), '')
})

test('raw GPS placeholders are detected and rewritten into a readable label', () => {
  const { isRawCoordinateName, displayCityName } = loadScene()
  assert.equal(isRawCoordinateName('GPS 位置 35.7,139.7'), true)
  assert.equal(isRawCoordinateName('GPS 35.7,139.7'), true)
  assert.equal(isRawCoordinateName('坐标 35.7,139.7'), true)
  assert.equal(isRawCoordinateName('Location 35.7,139.7'), true)
  assert.equal(isRawCoordinateName('坐标:35.7 139.7'), false)
  assert.equal(isRawCoordinateName('北京'), false)
  assert.equal(isRawCoordinateName(''), false)
  assert.equal(isRawCoordinateName(null), false)

  assert.equal(displayCityName('GPS 位置 35.7,139.7'), '秘境坐标 · 35.7°N · 139.7°E')
  // Explicit coordinates win over the numbers parsed out of the raw name.
  assert.equal(displayCityName('GPS 位置 35.7,139.7', 22.54, 114.05), '秘境坐标 · 22.5°N · 114.0°E')
  assert.equal(displayCityName('  北京  '), '北京')
  assert.equal(displayCityName(''), '未命名地点')
})

test('short city names collapse autonomous-region suffixes and truncate long labels', () => {
  const { shortCityName } = loadScene()
  assert.equal(shortCityName('内蒙古自治区'), '内蒙古')
  assert.equal(shortCityName('新疆维吾尔自治区'), '新疆')
  assert.equal(shortCityName('西藏自治区'), '西藏')
  assert.equal(shortCityName('香港特别行政区'), '香港')
  assert.equal(shortCityName('西双版纳傣族自治州'), '西双版纳州')
  assert.equal(shortCityName('巴音郭楞蒙古自治州'), '巴音郭楞州')
  assert.equal(shortCityName('长治市'), '长治市')
  assert.equal(shortCityName('巴彦淖尔市磴口县'), '巴彦淖尔市磴…')
  assert.equal(shortCityName(''), '秘境')
  assert.equal(shortCityName('GPS 位置 35.7,139.7'), '35.7°N · 139.7°E')
})

test('compact counters keep small numbers verbatim and abbreviate thousands', () => {
  const { compactCount } = loadScene()
  assert.equal(compactCount(null), '0')
  assert.equal(compactCount(0), '0')
  assert.equal(compactCount(999), '999')
  assert.equal(compactCount(1000), '1k')
  assert.equal(compactCount(1500), '1.5k')
  assert.equal(compactCount(10000), '1w')
  assert.equal(compactCount(18320), '1.8w')
})




test('great-circle arcs cross the date line on the short path and stay on the map plane', () => {
  const { arcCoordinates } = loadScene()
  // Invalid coordinates must not produce NaN geometry for the globe to render.
  assertJson(arcCoordinates([999, 0], [0, 0]), [])
  assertJson(arcCoordinates([0, 0], [0, 999]), [])

  const flat = arcCoordinates([170, 0], [-170, 0], false)
  assert.equal(flat.length, 41)
  assertJson(flat[0], [170, 0, 0])
  // The eastward short path ends at 190 degrees east, i.e. the same meridian as -170.
  assertJson(flat[flat.length - 1], [190, 0, 0])
  assert.ok(flat.some(([lng]) => lng > 180), 'arc should cross the date line')
  assert.ok(flat.every((point) => point[2] === 0), '2D projection must stay flat')
  // No step may jump across the whole world, otherwise the line renders as a spike.
  for (let i = 1; i < flat.length; i += 1) {
    assert.ok(Math.abs(flat[i][0] - flat[i - 1][0]) <= 1)
  }
})

test('raised arcs bow above the endpoints and collapse for identical points', () => {
  const { arcCoordinates } = loadScene()

  const raised = arcCoordinates([0, 0], [90, 0], true)
  assert.equal(raised.length, 96)
  assertJson(raised[0], [0, 0, 2500])
  assertJson(raised[raised.length - 1], [90, 0, 2500])
  // The apex of the arc sits halfway between the two cities.
  const middle = raised[Math.floor(raised.length / 2)]
  assert.ok(Math.abs(middle[0] - 45) < 1, `unexpected apex longitude: ${middle[0]}`)
  assert.ok(Math.max(...raised.map((point) => point[2])) > 1000000)
  assert.ok(raised.every((point) => Number.isFinite(point[0]) && Number.isFinite(point[1])))

  // Coincident cities fall back to a short raised stub instead of dividing by zero.
  const degenerate = arcCoordinates([12, 34], [12, 34], true)
  assert.equal(degenerate.length, 2)
  assertJson(degenerate[0], [12, 34, 2000])
  assertJson(degenerate[1], [12, 34, 2000])
})

test('ring simplification drops invalid points and refuses degenerate rings', () => {
  const { simplifyRing } = loadScene()

  assertJson(simplifyRing([[0, 0], [1, 1]]), [])
  assertJson(simplifyRing([]), [])

  const square = simplifyRing([[0, 0], [0, 1], [1, 1], [1, 0]])
  assertJson(square, [[0, 0], [0, 1], [1, 1], [1, 0]])

  // The out-of-range vertex is filtered out before the ring is decimated.
  const filtered = simplifyRing([[0, 0], [999, 0], [1, 1], [0, 1]])
  assertJson(filtered, [[0, 0], [1, 1], [0, 1]])
})

test('boundary lines are extracted from Polygon and MultiPolygon features', () => {
  const { boundaryLines } = loadScene()

  assertJson(boundaryLines(undefined), [])
  assertJson(boundaryLines({ features: [] }), [])
  // Features without a recognised geometry contribute no lines.
  assertJson(boundaryLines({ features: [{ geometry: { type: 'Point' } }] }), [])

  const polygon = boundaryLines({
    features: [{
      properties: { name: '测试区' },
      geometry: { type: 'Polygon', coordinates: [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]] },
    }],
  })
  assert.equal(polygon.length, 1)
  assert.equal(polygon[0].name, '测试区')
  assert.equal(polygon[0].positions.length, 5)

  const multi = boundaryLines({
    features: [
      {
        properties: { name: 'A' },
        geometry: {
          type: 'MultiPolygon',
          coordinates: [
            [[[0, 0], [0, 1], [1, 1], [0, 0]]],
            [[[5, 5], [5, 6], [6, 6], [5, 5]]],
          ],
        },
      },
    ],
  })
  assert.equal(multi.length, 2)
  assertJson(multi.map((line) => line.name), ['A', 'A'])
})
