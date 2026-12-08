const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

const apiNames = ['Map', 'TileLayer', 'Marker', 'Label', 'Polyline', 'LngLat', 'Point', 'Geocoder', 'LocalSearch']
const completeSdk = () => Object.fromEntries(apiNames.map(name => [name, function () {}]))
const flush = async () => { for (let i = 0; i < 8; i++) await Promise.resolve() }

function fixture(getMapRuntime = async () => ({ provider: 'tianditu', access_token: 'new-token' }), extra = {}) {
  const entries = new Map([
    ['TDT_version', 'trailsnap2'], ['TDT_components0', 'old-port script'], ['TDT_components1', 'old-token script'],
    ['TDT_style0', 'old-port CSS'], ['trailsnap:theme', 'dark'],
  ])
  const scripts = []
  const timers = new Map()
  let timerId = 0
  const window = {
    localStorage: { get length() { return entries.size }, key: index => [...entries.keys()][index], removeItem: key => entries.delete(key) },
    setTimeout: (callback, delay) => { timers.set(++timerId, { callback, delay }); return timerId },
    clearTimeout: id => timers.delete(id),
  }
  const document = {
    createElement: () => ({ remove() { this.removed = true } }),
    head: { appendChild: script => scripts.push(script) },
  }
  const source = fs.readFileSync(path.resolve(__dirname, '../../src/utils/mapLoader.ts'), 'utf8')
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText
  const module = { exports: {} }
  const dependencies = {
    '@/api/settings': { settingsApi: { getMapRuntime } },
    '@/config/server': { toServerUrl: value => `http://127.0.0.1:53373${value}` },
    ...extra,
  }
  vm.runInNewContext(code, { window, document, module, exports: module.exports, require: name => dependencies[name] })
  function fire(delay) {
    const entry = [...timers].find(([, timer]) => timer.delay === delay)
    assert.ok(entry, `No ${delay}ms timer`)
    timers.delete(entry[0]); entry[1].callback()
  }
  return { loader: module.exports, window, scripts, entries, timers, fire }
}

test('map loader discards stale SDK caches and waits for overlays and service modules', async () => {
  const f = fixture()
  let resolved = false
  const pending = f.loader.loadMapScript().then(token => { resolved = true; return token })
  await flush()
  assert.equal(f.scripts.length, 1)
  assert.deepEqual([...f.entries], [['trailsnap:theme', 'dark']])
  assert.match(f.scripts[0].src, /53373\/api\/system\/map-proxy\/new-token\//)
  f.window.T = { Map: function () {} }
  f.scripts[0].onload()
  await flush()
  assert.equal(resolved, false)
  f.window.T = completeSdk()
  f.fire(100)
  assert.equal(await pending, 'new-token')
  assert.equal(f.timers.size, 0)
})

test('partial SDK initialization times out and a retry loads external resources again', async () => {
  const f = fixture()
  const failed = assert.rejects(f.loader.loadMapScript(), error => error.code === 'SCRIPT_LOAD_TIMEOUT')
  await flush()
  f.window.T = { Map: function () {} }
  f.scripts[0].onload()
  f.fire(20000)
  await failed
  assert.equal(f.scripts[0].removed, true)
  assert.equal(f.timers.size, 0)
  const retry = f.loader.loadMapScript()
  await flush()
  assert.equal(f.scripts.length, 2)
  f.window.T = completeSdk()
  f.scripts[1].onload()
  assert.equal(await retry, 'new-token')
})

test('an already complete SDK is reused without touching its live resources', async () => {
  const f = fixture()
  f.window.T = completeSdk()
  assert.equal(await f.loader.loadMapScript(), 'new-token')
  assert.equal(f.scripts.length, 0)
  assert.equal(f.entries.get('trailsnap:theme'), 'dark')
})


test('missing key is distinguished from a connection failure and can recover after configuration', async () => {
  let configured = false
  const f = fixture(async () => {
    if (!configured) throw { response: { data: { detail: 'Map API Key is missing' } } }
    return { provider: 'tianditu', access_token: 'configured-token' }
  })
  await assert.rejects(f.loader.loadMapScript(), error => error.code === 'MAP_KEY_MISSING')
  assert.equal(f.scripts.length, 0)
  configured = true
  f.window.T = completeSdk()
  assert.equal(await f.loader.loadMapScript(), 'configured-token')
  const disconnected = fixture(async () => { throw Error('offline') })
  await assert.rejects(disconnected.loader.loadMapScript(), error => error.code === 'SETTINGS_ERROR')
})

// REQ-286: MapTiler / OpenStreetMap install a Tianditu-compatible Leaflet API instead of the SDK.
// Objects built inside the vm sandbox have another realm's prototypes; compare plain copies.
const plain = value => JSON.parse(JSON.stringify(value))

function compatFixture(runtime) {
  const installs = []
  const compat = {
    installLeafletCompat: async options => { installs.push(options); f.window.T = { ...completeSdk(), __compat: 'leaflet' } },
  }
  const f = fixture(runtime, { '@/utils/map/leafletCompat': compat })
  return { ...f, installs }
}

test('OpenStreetMap installs the Leaflet compatibility layer without loading the Tianditu SDK', async () => {
  const f = compatFixture(async () => ({ provider: 'osm', access_token: 'osm-token' }))
  assert.equal(await f.loader.loadMapScript(), 'osm-token')
  assert.equal(f.scripts.length, 0)
  assert.deepEqual(plain(f.installs), [{ provider: 'osm', accessToken: 'osm-token', mode: 'raster' }])
  assert.deepEqual(plain(f.loader.getMapRuntimeInfo()), { provider: 'osm', accessToken: 'osm-token', mode: 'raster' })
})

test('MapTiler passes the display mode and map ID, never a key', async () => {
  const f = compatFixture(async () => ({ provider: 'maptiler', access_token: 'mt-token', mode: 'vector', map_id: 'my-map' }))
  await f.loader.loadMapScript()
  assert.deepEqual(plain(f.installs), [{ provider: 'maptiler', accessToken: 'mt-token', mode: 'vector', mapId: 'my-map' }])
  assert.ok(!JSON.stringify(f.installs).includes('key'))
})

test('a compatibility layer is not mistaken for the Tianditu SDK after switching back', async () => {
  let provider = 'osm'
  const f = compatFixture(async () => ({ provider, access_token: `${provider}-token` }))
  await f.loader.loadMapScript()
  assert.equal(f.window.T.__compat, 'leaflet')
  provider = 'tianditu'
  f.loader.resetMapLoader()
  const pending = f.loader.loadMapScript()
  await flush()
  assert.equal(f.scripts.length, 1)
  f.window.T = completeSdk()
  f.scripts[0].onload()
  assert.equal(await pending, 'tianditu-token')
})

test('a failing compatibility layer reports a script load error', async () => {
  const f = fixture(async () => ({ provider: 'osm', access_token: 'osm-token' }), {
    '@/utils/map/leafletCompat': { installLeafletCompat: async () => { throw Error('chunk failed') } },
  })
  await assert.rejects(f.loader.loadMapScript(), error => error.code === 'SCRIPT_LOAD_ERROR')
})
