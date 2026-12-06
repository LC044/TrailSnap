// REQ-286: MapTiler / OpenStreetMap providers behind a Tianditu-compatible Leaflet API.
const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

const SERVER = 'http://127.0.0.1:53373'
const flush = async () => { for (let i = 0; i < 8; i++) await Promise.resolve() }

function load(file, dependencies, context = {}) {
  const source = fs.readFileSync(path.resolve(__dirname, '../../src/utils', file), 'utf8')
  const code = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText
  const module = { exports: {} }
  vm.runInNewContext(code, {
    module, exports: module.exports, require: name => dependencies[name], console, setTimeout, Date, ...context,
  })
  return module.exports
}

const urls = load('map/providerUrls.ts', { '@/config/server': { toServerUrl: value => `${SERVER}${value}` } })
const regions = load('map/labelRegions.ts', {})

test('tile templates go through the server proxy and never carry a key', () => {
  const osm = urls.tileTemplates({ provider: 'osm', accessToken: 'a/b' })
  assert.equal(osm.streets, `${SERVER}/api/system/map-proxy/a%2Fb/tile.openstreetmap.org/{z}/{x}/{y}.png`)
  assert.equal(osm.satellite, null)
  assert.match(osm.attribution, /OpenStreetMap/)

  const raster = urls.tileTemplates({ provider: 'maptiler', accessToken: 't' })
  assert.equal(raster.streets, `${SERVER}/api/system/map-proxy/t/api.maptiler.com/maps/streets-v4/256/{z}/{x}/{y}.png`)
  assert.equal(raster.satellite, `${SERVER}/api/system/map-proxy/t/api.maptiler.com/maps/satellite/256/{z}/{x}/{y}.jpg`)
  assert.equal(raster.style, `${SERVER}/api/system/map-proxy/t/api.maptiler.com/maps/streets-v4/style.json`)

  const custom = urls.tileTemplates({ provider: 'maptiler', accessToken: 't', mapId: 'my-zh-map' })
  assert.match(custom.style, /maps\/my-zh-map\/style\.json$/)
  const unsafe = urls.tileTemplates({ provider: 'maptiler', accessToken: 't', mapId: '../accounts' })
  assert.match(unsafe.style, /maps\/streets-v4\/style\.json$/)
  for (const value of [osm, raster, custom]) assert.ok(!JSON.stringify(value).includes('key='))
})

test('search and reverse geocoding URLs per provider', () => {
  const mt = { provider: 'maptiler', accessToken: 't' }
  const search = urls.searchUrl(mt, '北京/天安门', { limit: 50, proximity: [116.4, 39.9], autocomplete: true })
  assert.ok(search.startsWith(`${SERVER}/api/system/map-proxy/t/api.maptiler.com/geocoding/`))
  assert.ok(!decodeURIComponent(search.split('/geocoding/')[1].split('.json')[0]).includes('/'))
  assert.match(search, /limit=10/)
  assert.match(search, /autocomplete=true/)
  assert.match(search, /proximity=116\.4%2C39\.9/)
  assert.equal(urls.reverseUrl(mt, 116.4, 39.9),
    `${SERVER}/api/system/map-proxy/t/api.maptiler.com/geocoding/116.4,39.9.json?language=zh&limit=1`)

  const osm = { provider: 'osm', accessToken: 't' }
  assert.match(urls.searchUrl(osm, '颐和园'), /nominatim\.openstreetmap\.org\/search\?q=%E9%A2%90%E5%92%8C%E5%9B%AD&format=jsonv2/)
  assert.match(urls.reverseUrl(osm, 116.4, 39.9), /nominatim\.openstreetmap\.org\/reverse\?lat=39\.9&lon=116\.4&format=jsonv2/)
})

test('MapTiler results map to the shapes the map pages expect', () => {
  const items = urls.parseSearchResults('maptiler', {
    features: [{ text: '颐和园', place_name: '颐和园, 海淀区, 北京市, 中国', center: [116.27, 39.99] }, { text: 'no center' }],
  })
  assert.deepEqual(JSON.parse(JSON.stringify(items)), [{ name: '颐和园', address: '颐和园, 海淀区, 北京市, 中国', lonlat: '116.27,39.99' }])

  const comp = urls.parseReverseResult('maptiler', {
    features: [{
      id: 'address.1', text: '中关村大街', place_name: '中关村大街, 海淀区, 北京市, 中国',
      context: [
        { id: 'municipal_district.1', text: '海淀区' }, { id: 'municipality.1', text: '北京市' },
        { id: 'region.1', text: '北京市' }, { id: 'country.1', text: '中国' },
      ],
    }],
  })
  assert.equal(comp.city, '北京市')
  assert.equal(comp.district, '海淀区')
  assert.equal(comp.nation, '中国')
  assert.equal(urls.parseReverseResult('maptiler', { features: [] }), null)
})

test('Nominatim results map to the shapes the map pages expect', () => {
  const items = urls.parseSearchResults('osm', [{ name: 'Turku', display_name: 'Turku, Finland', lon: '22.26', lat: '60.45' }])
  assert.deepEqual(JSON.parse(JSON.stringify(items)), [{ name: 'Turku', address: 'Turku, Finland', lonlat: '22.26,60.45' }])
  const comp = urls.parseReverseResult('osm', {
    display_name: 'Aurakatu, Turku, Southwest Finland, Finland',
    address: { road: 'Aurakatu', city: 'Turku', state: 'Southwest Finland', country: 'Suomi / Finland' },
  })
  assert.equal(comp.province, 'Southwest Finland')
  assert.equal(comp.city, 'Turku')
  assert.equal(comp.nation, 'Suomi / Finland')
  assert.equal(urls.parseReverseResult('osm', { error: 'Unable to geocode' }), null)
})

// ---------------------------------------------------------------------------
// The Tianditu-compatible API itself, on a minimal fake Leaflet
// ---------------------------------------------------------------------------

function fakeLeaflet() {
  function LatLng(lat, lng) { this.lat = lat; this.lng = lng }
  const layer = kind => (url, options) => ({ kind, url, options, setUrl(next) { this.url = next }, addTo() { return this } })
  return {
    LatLng,
    latLng: (lat, lng) => new LatLng(lat, lng),
    tileLayer: layer('tile'),
    layerGroup: () => ({ kind: 'group', addTo() { return this } }),
    divIcon: options => options,
    marker: () => ({ on() {}, off() {} }),
    Control: { extend: proto => function (base) { this.base = base; this.addTo = () => this; Object.assign(this, proto) } },
  }
}

function compat(runtime, fetchImpl, extra = {}) {
  const module = load('map/leafletCompat.ts', { './providerUrls': urls, './labelRegions': regions }, {
    window: { localStorage: { getItem: () => null, setItem() {} }, fetch: fetchImpl },
    document: { createElement: () => ({ getContext: () => null }) },
  })
  return module.createTiandituCompat(fakeLeaflet(), runtime, { fetch: fetchImpl, ...extra })
}

test('Tianditu tile templates turn into the provider layers', () => {
  const T = compat({ provider: 'maptiler', accessToken: 't', mode: 'raster' }, async () => ({}))
  const streets = new T.TileLayer(`${SERVER}/api/system/map-proxy/t/t0.tianditu.gov.cn/DataServer?T=vec_w&x={x}&y={y}&l={z}`)
  assert.match(streets._l.url, /api\.maptiler\.com\/maps\/streets-v4\/256/)
  const labels = new T.TileLayer(`${SERVER}/api/system/map-proxy/t/t0.tianditu.gov.cn/DataServer?T=cva_w&x={x}&y={y}&l={z}`)
  assert.equal(labels._l.kind, 'group')
  const satellite = new T.TileLayer('/x/DataServer?T=img_w&x={x}&y={y}&l={z}')
  assert.match(satellite._l.url, /maps\/satellite\/256/)
  assert.equal(T.__compat, 'leaflet-maptiler')
})

// Point-in-polygon for the 'within' test (label points only).
function inside([x, y], ring) {
  let hit = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i]
    const [xj, yj] = ring[j]
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit
  }
  return hit
}
const within = (at, geometry) => geometry.type === 'Polygon'
  ? inside(at, geometry.coordinates[0])
  : geometry.coordinates.some(rings => inside(at, rings[0]))

// Minimal evaluator for the MapLibre expression operators the label rule uses.
function evaluate(expr, feature, vars = {}) {
  if (!Array.isArray(expr)) return expr
  const [op, ...args] = expr
  const ev = value => evaluate(value, feature, vars)
  switch (op) {
    case 'get': return feature.props[args[0]] ?? null
    case 'var': return vars[args[0]]
    case 'within': return within(feature.at, args[0])
    case 'coalesce': for (const arg of args) { const value = ev(arg); if (value != null) return value } return null
    case 'concat': return args.map(ev).join('')
    case '==': return ev(args[0]) === ev(args[1])
    case '!': return !ev(args[0])
    case 'any': return args.some(arg => ev(arg))
    case 'all': return args.every(arg => ev(arg))
    case 'match': {
      const input = ev(args[0])
      for (let i = 1; i < args.length - 1; i += 2) {
        if ([].concat(args[i]).includes(input)) return ev(args[i + 1])
      }
      return ev(args[args.length - 1])
    }
    case 'case': for (let i = 0; i < args.length - 1; i += 2) if (ev(args[i])) return ev(args[i + 1]); return ev(args[args.length - 1])
    case 'let': {
      const scope = { ...vars }
      for (let i = 0; i < args.length - 1; i += 2) scope[args[i]] = evaluate(args[i + 1], feature, scope)
      return evaluate(args[args.length - 1], feature, scope)
    }
    default: throw new Error(`unsupported operator ${op}`)
  }
}

const loadCompat = () => load('map/leafletCompat.ts', { './providerUrls': urls, './labelRegions': regions }, {
  window: {}, document: { createElement: () => ({ getContext: () => null }) },
})

test('drawn-locally map: only place-name labels are rewritten', () => {
  const { localizeStyleLabels, placeLabel, LINE_LABEL } = loadCompat()
  const style = localizeStyleLabels({
    layers: [
      { id: 'water', type: 'fill' },
      { id: 'country', type: 'symbol', 'source-layer': 'country_label', layout: { 'text-field': ['coalesce', ['get', 'name:en'], ['get', 'name']] } },
      { id: 'city', type: 'symbol', 'source-layer': 'city_label', layout: { 'text-field': '{name:latin}\n{name:nonlatin}' } },
      { id: 'town', type: 'symbol', 'source-layer': 'town_label', layout: { 'text-field': ['get', 'name_int'] } },
      { id: 'old-place', type: 'symbol', 'source-layer': 'place', layout: { 'text-field': '{name:en}' } },
      { id: 'road-name', type: 'symbol', 'source-layer': 'road_label', layout: { 'symbol-placement': 'line', 'text-field': ['get', 'name:en'] } },
      { id: 'road-shield', type: 'symbol', layout: { 'text-field': '{ref}' } },
      { id: 'housenumber', type: 'symbol', layout: { 'text-field': ['get', 'housenumber'] } },
      { id: 'icon-only', type: 'symbol', layout: { 'icon-image': 'dot' } },
    ],
  })
  const plain = value => JSON.parse(JSON.stringify(value ?? null))
  const field = id => plain(style.layers.find(layer => layer.id === id).layout?.['text-field'])
  assert.deepEqual(field('country'), plain(placeLabel(true)))
  assert.deepEqual(field('town'), plain(placeLabel(false)))
  assert.deepEqual(field('road-name'), plain(LINE_LABEL))

  // cities: Chinese only for national and state capitals (v4 data: capital 20/30)
  const at = (id, where, props) => evaluate(field(id), { at: where, props })
  assert.equal(at('city', [11.58, 48.14], { capital: 30, name: 'München', 'name:en': 'Munich', 'name:zh-Hans': '慕尼黑' }), '慕尼黑\nMunich')
  assert.equal(at('city', [13.4, 52.52], { capital: 20, name: 'Berlin', 'name:en': 'Berlin', 'name:zh-Hans': '柏林' }), '柏林\nBerlin')
  assert.equal(at('city', [-2.24, 53.48], { name: 'Manchester', 'name:en': 'Manchester', 'name:zh-Hans': '曼彻斯特' }), 'Manchester')
  assert.equal(at('city', [4.48, 51.92], { rank: 4, name: 'Rotterdam', 'name:zh-Hans': '鹿特丹' }), 'Rotterdam')
  // some countries mark their region/province capitals 40 (France, Netherlands); 50+ are local seats
  assert.equal(at('city', [3.06, 50.63], { capital: 40, name: 'Lille', 'name:en': 'Lille', 'name:zh-Hans': '里尔' }), '里尔\nLille')
  assert.equal(at('city', [5.9, 51.98], { capital: 40, name: 'Arnhem', 'name:zh-Hans': '阿纳姆' }), '阿纳姆\nArnhem')
  assert.equal(at('city', [2.3, 49.89], { capital: 50, name: 'Amiens', 'name:zh-Hans': '亚眠' }), 'Amiens')
  // older (OpenMapTiles) styles: countries, and capitals 2/4, in the shared `place` layer
  assert.equal(at('old-place', [2.35, 48.86], { class: 'city', capital: 2, name: 'Paris', 'name:en': 'Paris', 'name:zh-Hans': '巴黎' }), '巴黎\nParis')
  assert.equal(at('old-place', [2.17, 41.39], { class: 'city', capital: 4, name: 'Barcelona', 'name:zh-Hans': '巴塞罗那' }), '巴塞罗那\nBarcelona')
  assert.equal(at('old-place', [10.45, 51.17], { class: 'country', name: 'Deutschland', 'name:zh-Hans': '德国' }), '德国\nDeutschland')
  assert.equal(at('old-place', [5.48, 51.44], { class: 'city', name: 'Eindhoven', 'name:zh-Hans': '埃因霍温' }), 'Eindhoven')
  assert.equal(at('old-place', [2.25, 48.84], { class: 'suburb', name: 'Auteuil', 'name:zh-Hans': '欧特伊' }), 'Auteuil')
  assert.equal(field('road-shield'), '{ref}')
  assert.deepEqual(field('housenumber'), ['get', 'housenumber'])
  assert.equal(field('icon-only'), null)
})

test('drawn-locally map labels: Chinese in mainland China and Taiwan, three languages in Japan, Chinese and English in Hong Kong, Macao and Singapore, English elsewhere', () => {
  const { placeLabel, LINE_LABEL } = loadCompat()
  const major = (at, props) => evaluate(placeLabel(true), { at, props })
  const other = (at, props) => evaluate(placeLabel(false), { at, props })

  // mainland China and Taiwan: Chinese only, for every place
  assert.equal(major([116.4, 39.9], { name: '北京市', 'name:en': 'Beijing', 'name:zh-Hans': '北京市' }), '北京市')
  assert.equal(other([87.6, 43.8], { name: 'ئۈرۈمچی', 'name:en': 'Urumqi', 'name:zh-Hans': '乌鲁木齐' }), '乌鲁木齐')
  assert.equal(other([126.6, 45.8], { name: '南岗区', 'name:en': 'Nangang' }), '南岗区')
  assert.equal(major([121.0, 23.7], { name: '臺灣', 'name:en': 'Taiwan', 'name:zh-Hans': '台湾' }), '台湾')
  assert.equal(other([121.5, 25.0], { name: '臺北市', 'name:en': 'Taipei', 'name:zh': '臺北市' }), '臺北市')
  // Japan: Chinese, Japanese, English for every place, skipping repeats
  assert.equal(major([139.7, 35.7], { name: '東京', 'name:en': 'Tokyo', 'name:zh-Hans': '东京' }), '东京\n東京\nTokyo')
  assert.equal(major([138.25, 36.2], { name: '日本', 'name:en': 'Japan', 'name:zh-Hans': '日本' }), '日本\nJapan')
  assert.equal(other([141.35, 43.06], { name: '札幌市', 'name:en': 'Sapporo' }), '札幌市\nSapporo')
  assert.equal(other([127.68, 26.21], { name: '那覇市', 'name:en': 'Naha', 'name:zh-Hans': '那霸市' }), '那霸市\n那覇市\nNaha')
  // elsewhere, countries and capitals: Chinese, then English
  assert.equal(major([127.0, 37.55], { name: '서울', 'name:en': 'Seoul', 'name:zh-Hans': '首尔' }), '首尔\nSeoul')
  assert.equal(major([11.58, 48.14], { name: 'München', 'name:en': 'Munich', 'name:zh-Hans': '慕尼黑' }), '慕尼黑\nMunich')
  assert.equal(major([-0.13, 51.51], { name: 'London', 'name:en': 'London', 'name:zh-Hans': '伦敦' }), '伦敦\nLondon')
  assert.equal(major([114.17, 22.3], { name: '香港 Hong Kong', 'name:en': 'Hong Kong', 'name:zh-Hans': '香港' }), '香港\nHong Kong')
  assert.equal(major([113.55, 22.19], { name: '澳門 Macau', 'name:en': 'Macau', 'name:zh-Hans': '澳门' }), '澳门\nMacau')
  // ... and every place in Hong Kong, Macao and Singapore
  assert.equal(other([114.17, 22.32], { name: '旺角 Mong Kok', 'name:en': 'Mong Kok', 'name:zh-Hans': '旺角' }), '旺角\nMong Kok')
  assert.equal(other([113.56, 22.15], { name: '氹仔 Taipa', 'name:en': 'Taipa', 'name:zh': '氹仔' }), '氹仔\nTaipa')
  assert.equal(major([103.82, 1.35], { name: 'Singapore', 'name:en': 'Singapore', 'name:zh-Hans': '新加坡' }), '新加坡\nSingapore')
  assert.equal(other([103.83, 1.3], { name: 'Orchard', 'name:en': 'Orchard', 'name:zh-Hans': '乌节' }), '乌节\nOrchard')
  assert.equal(other([103.79, 1.44], { name: 'Woodlands' }), 'Woodlands')
  // ... with no Chinese name: English only (or the local name if there is no English one)
  assert.equal(major([-62.2, 16.7], { name: 'Plymouth', 'name:en': 'Plymouth' }), 'Plymouth')
  assert.equal(major([44.8, 41.7], { name: 'თბილისი' }), 'თბილისი')
  // elsewhere, everything else: English only
  assert.equal(other([-0.14, 51.54], { name: 'Camden Town', 'name:en': 'Camden Town', 'name:zh-Hans': '卡姆登镇' }), 'Camden Town')
  assert.equal(other([127.05, 37.5], { name: '강남구', 'name:en': 'Gangnam-gu', 'name:zh-Hans': '江南区' }), 'Gangnam-gu')
  assert.equal(other([103.76, 1.47], { name: 'Johor Bahru', 'name:en': 'Johor Bahru', 'name:zh-Hans': '新山' }), 'Johor Bahru')
  assert.equal(other([2.35, 48.86], { name: 'Montmartre' }), 'Montmartre')
  assert.equal(major([0, 0], {}), '')
  // along roads and rivers: one line
  const line = (at, props) => evaluate(LINE_LABEL, { at, props })
  assert.equal(line([121.47, 31.23], { name: '南京东路', 'name:en': 'East Nanjing Road' }), '南京东路')
  assert.equal(line([139.7, 35.7], { name: '靖国通り', 'name:en': 'Yasukuni-dori', 'name:zh-Hans': '靖国大街' }), '靖国通り')
  assert.equal(line([127.0, 37.55], { name: '세종대로', 'name:en': 'Sejong-daero', 'name:zh-Hans': '世宗大路' }), 'Sejong-daero')
  assert.equal(line([-0.087, 51.511], { name: 'King William Street', 'name:zh-Hans': '威廉国王街' }), 'King William Street')
  assert.equal(line([114.17, 22.31], { name: '彌敦道 Nathan Road', 'name:en': 'Nathan Road', 'name:zh-Hans': '弥敦道' }), '弥敦道 Nathan Road')
  assert.equal(line([103.83, 1.3], { name: 'Orchard Road', 'name:en': 'Orchard Road', 'name:zh-Hans': '乌节路' }), '乌节路 Orchard Road')
  assert.equal(line([103.85, 1.29], { name: 'Raffles Avenue' }), 'Raffles Avenue')
})

// The outlines are coarse; check sample places on either side of the borders.
test('label regions put places on the right side of the borders', () => {
  const china = regions.polygon(regions.CHINA_OUTLINE)
  const hkMacao = regions.polygon(regions.HONG_KONG_OUTLINE, regions.MACAO_OUTLINE)
  const japan = regions.polygon(regions.JAPAN_OUTLINE)
  const inChina = at => within(at, china) && !within(at, hkMacao)
  const mainlandAndTaiwan = {
    Beijing: [116.4, 39.9], Shanghai: [121.47, 31.23], Guangzhou: [113.26, 23.13], Shenzhen: [114.06, 22.54],
    Zhuhai: [113.57, 22.27], Haikou: [110.33, 20.03], Sanya: [109.5, 18.25], Kunming: [102.7, 25.04], Lhasa: [91.1, 29.65],
    Kashgar: [75.99, 39.47], Hohhot: [111.75, 40.84], Hailar: [119.77, 49.21], Mohe: [122.5, 52.97], Dandong: [124.35, 40.0],
    Yanji: [129.5, 42.9], Taipei: [121.5, 25.0], Kaohsiung: [120.3, 22.62], Xiamen: [118.09, 24.48], Dalian: [121.6, 38.9],
    Qingdao: [120.38, 36.07], Ruili: [97.85, 24.01], Jinghong: [100.8, 22.0], Dongxing: [107.97, 21.55],
  }
  const notChina = {
    HongKong: [114.17, 22.3], Lantau: [113.95, 22.27], ShaTin: [114.19, 22.38], Macao: [113.55, 22.19], Pyongyang: [125.75, 39.03],
    Seoul: [127.0, 37.55], Ulaanbaatar: [106.9, 47.9], Hanoi: [105.85, 21.03], Vientiane: [102.6, 17.97], Yangon: [96.16, 16.8],
    Kathmandu: [85.32, 27.7], Thimphu: [89.64, 27.47], Almaty: [76.9, 43.24], Bishkek: [74.6, 42.87], Vladivostok: [131.9, 43.1],
    Khabarovsk: [135.07, 48.48], Blagoveshchensk: [127.53, 50.26], Manila: [120.98, 14.6], Jeju: [126.53, 33.5],
    Islamabad: [73.05, 33.7], Leh: [77.58, 34.15], Lashio: [97.75, 22.93], Sapa: [103.84, 22.34], Naha: [127.68, 26.21],
  }
  const inJapan = {
    Tokyo: [139.7, 35.7], Osaka: [135.5, 34.69], Fukuoka: [130.4, 33.59], Tsushima: [129.3, 34.4], Sapporo: [141.35, 43.06],
    Wakkanai: [141.67, 45.41], Nemuro: [145.58, 43.33], Hakodate: [140.73, 41.77], Niigata: [139.03, 37.92], Sado: [138.4, 38.0],
    Naha: [127.68, 26.21], Ishigaki: [124.16, 24.34], Yonaguni: [123.0, 24.45], Amami: [129.5, 28.38], Chichijima: [142.19, 27.09],
  }
  const notJapan = {
    Busan: [129.05, 35.1], Ulsan: [129.31, 35.54], Jeju: [126.53, 33.5], Ulleungdo: [130.9, 37.5], Seoul: [127.0, 37.55],
    Vladivostok: [131.9, 43.1], Korsakov: [142.78, 46.63], Kunashir: [145.85, 44.0], Taipei: [121.5, 25.0], Hualien: [121.6, 23.98],
    Shanghai: [121.47, 31.23], Diaoyu: [123.47, 25.74], Manila: [120.98, 14.6], Guam: [144.79, 13.44],
  }
  for (const [name, at] of Object.entries(mainlandAndTaiwan)) assert.ok(inChina(at), `${name} should be Chinese-only`)
  for (const [name, at] of Object.entries(notChina)) assert.ok(!inChina(at), `${name} should not be Chinese-only`)
  for (const [name, at] of Object.entries(inJapan)) assert.ok(within(at, japan), `${name} should be in Japan`)
  for (const [name, at] of Object.entries(notJapan)) assert.ok(!within(at, japan), `${name} should be outside Japan`)
  const bilingual = regions.polygon(regions.HONG_KONG_OUTLINE, regions.MACAO_OUTLINE, regions.SINGAPORE_OUTLINE)
  const inBilingual = {
    HongKong: [114.17, 22.3], Lantau: [113.95, 22.27], ShaTin: [114.19, 22.38], TaiPo: [114.17, 22.45], Macao: [113.55, 22.19],
    Coloane: [113.56, 22.12], Singapore: [103.85, 1.29], Woodlands: [103.79, 1.44], Jurong: [103.71, 1.33], Changi: [103.99, 1.36],
    Tekong: [104.05, 1.41], Sentosa: [103.83, 1.25], WoodlandsCheckpoint: [103.769, 1.445], Kranji: [103.73, 1.447],
  }
  const notBilingual = {
    Shenzhen: [114.06, 22.54], Zhuhai: [113.57, 22.27], JohorBahru: [103.76, 1.47], JohorBahruCouncil: [103.761, 1.4555], Stulang: [103.78, 1.47], PasirGudang: [103.9, 1.47],
    Pengerang: [104.12, 1.38], Batam: [104.03, 1.08], Guangzhou: [113.26, 23.13],
  }
  for (const [name, at] of Object.entries(inBilingual)) assert.ok(within(at, bilingual), `${name} should show Chinese and English`)
  for (const [name, at] of Object.entries(notBilingual)) assert.ok(!within(at, bilingual), `${name} should not show every place bilingually`)
})

test('OpenStreetMap does not search as you type (Nominatim policy)', async () => {
  const calls = []
  const T = compat({ provider: 'osm', accessToken: 't' }, async url => { calls.push(url); return { ok: true, json: async () => [] } })
  const results = []
  const search = new T.LocalSearch(null, { onSearchComplete: result => results.push(result) })
  search.search('颐和园', 4)
  assert.equal(calls.length, 0)
  assert.equal(results[0].getResultType(), '4')
  assert.equal(results[0].getSuggests()[0].name, '颐和园')
})

test('picking a MapTiler suggestion lands on that place without a second search', async () => {
  const calls = []
  const T = compat({ provider: 'maptiler', accessToken: 't', mode: 'raster' }, async url => {
    calls.push(url)
    return { ok: true, json: async () => ({ features: [{ text: '颐和园', place_name: '颐和园, 北京', center: [116.27, 39.99] }] }) }
  })
  const results = []
  const search = new T.LocalSearch({ getCenter: () => ({ lng: 116, lat: 40 }) }, { onSearchComplete: result => results.push(result) })
  search.search('颐和', 4)
  await flush()
  assert.equal(results[0].getSuggests()[0].lonlat, '116.27,39.99')
  search.search('颐和园', 7)
  assert.equal(calls.length, 1)
  assert.equal(results[1].getResultType(), '1')
  assert.equal(results[1].getPois()[0].lonlat, '116.27,39.99')
})

test('reverse geocoding reports success and failure like Tianditu', async () => {
  const T = compat({ provider: 'maptiler', accessToken: 't' }, async () => ({
    ok: true,
    json: async () => ({ features: [{ id: 'place.1', text: '海淀区', place_name: '海淀区, 北京市, 中国', context: [{ id: 'country.1', text: '中国' }] }] }),
  }))
  const result = await new Promise(resolve => new T.Geocoder().getLocation(new T.LngLat(116.3, 39.95), resolve))
  assert.equal(result.getStatus(), 0)
  assert.equal(result.getAddressComponent().nation, '中国')

  const failing = compat({ provider: 'maptiler', accessToken: 't' }, async () => ({ ok: false, status: 502 }))
  const failed = await new Promise(resolve => new failing.Geocoder().getLocation(new failing.LngLat(1, 2), resolve))
  assert.equal(failed.getStatus(), 1)
})

// ---------------------------------------------------------------------------
// Review fixes: map lifetime, map type, style retry, search edge cases
// ---------------------------------------------------------------------------

const okJson = body => ({ ok: true, json: async () => body })

function compatWith({ runtime, fetchImpl = async () => okJson({}), savedType = null, useVector }) {
  const L = fakeLeaflet()
  const maps = []
  L.map = el => {
    const m = {
      el, removed: 0, getContainer: () => el, setView() { return m }, invalidateSize() {}, remove() { m.removed++ },
      attributionControl: { setPrefix() {} }, on() {}, off() {},
    }
    maps.push(m)
    return m
  }
  const vectorLayers = []
  L.maplibreGL = () => {
    const handlers = {}
    const gl = { styles: [], setStyle(style) { gl.styles.push(style) } }
    const layer = { gl, on(type, fn) { handlers[type] = fn }, fire(type) { handlers[type]() }, getMaplibreMap: () => gl, addTo() { return this } }
    vectorLayers.push(layer)
    return layer
  }
  const module = load('map/leafletCompat.ts', { './providerUrls': urls, './labelRegions': regions }, {
    window: { localStorage: { getItem: () => savedType, setItem() {} }, fetch: fetchImpl },
    document: { createElement: () => ({ getContext: () => null }) },
  })
  return { T: module.createTiandituCompat(L, runtime, { fetch: fetchImpl, useVector }), maps, vectorLayers }
}
const element = () => {
  const attrs = {}
  return { attrs, clientWidth: 0, clientHeight: 0, setAttribute(name, value) { attrs[name] = value } }
}

test('a new map in the same element releases the previous one, and remove() runs once', () => {
  const { T, maps } = compatWith({ runtime: { provider: 'maptiler', accessToken: 't', mode: 'vector' }, useVector: true })
  const el = element()
  new T.Map(el)
  const second = new T.Map(el)
  assert.equal(maps[0].removed, 1)
  assert.equal(maps[1].removed, 0)
  second.remove()
  second.remove()
  assert.equal(maps[1].removed, 1)
  assert.equal(el.__tsCompatMap, undefined)
})

test('a saved map type the current mode does not offer falls back to streets', () => {
  const raster = { provider: 'maptiler', accessToken: 't', mode: 'raster' }
  const hybrid = compatWith({ runtime: raster, savedType: 'hybrid' })
  const el = element()
  new hybrid.T.Map(el)
  assert.equal(el.attrs['data-map-type'], 'streets')
  assert.match(new hybrid.T.TileLayer('?T=vec_w')._l.url, /maps\/streets-v4\/256/)

  const satellite = compatWith({ runtime: raster, savedType: 'satellite' })
  const satEl = element()
  new satellite.T.Map(satEl)
  assert.equal(satEl.attrs['data-map-type'], 'satellite')
  assert.match(new satellite.T.TileLayer('?T=vec_w')._l.url, /maps\/satellite\/256/)

  // OpenStreetMap has no switch: always the street map
  const osm = compatWith({ runtime: { provider: 'osm', accessToken: 't' }, savedType: 'satellite' })
  const osmEl = element()
  new osm.T.Map(osmEl)
  assert.equal(osmEl.attrs['data-map-type'], 'streets')
})

test('a failed style request is retried the next time the map is shown', async () => {
  let calls = 0
  const fetchImpl = async () => (++calls === 1 ? { ok: false, status: 502 } : okJson({ version: 8, sources: {}, layers: [] }))
  const { T, vectorLayers } = compatWith({ runtime: { provider: 'maptiler', accessToken: 't', mode: 'vector' }, fetchImpl, useVector: true })
  new T.Map(element())
  const layer = vectorLayers[0]
  layer.fire('add')
  await flush()
  assert.equal(layer.gl.styles.length, 0)
  layer.fire('add')
  await flush()
  assert.equal(calls, 2)
  assert.equal(layer.gl.styles.length, 1)
})

test('OpenStreetMap requests made at the same moment are spaced out (Nominatim policy)', async () => {
  const sent = []
  const { T } = compatWith({ runtime: { provider: 'osm', accessToken: 't' }, fetchImpl: async () => { sent.push(Date.now()); return okJson({}) } })
  const geocoder = new T.Geocoder()
  await Promise.all([
    new Promise(resolve => geocoder.getLocation(new T.LngLat(1, 2), resolve)),
    new Promise(resolve => geocoder.getLocation(new T.LngLat(3, 4), resolve)),
  ])
  assert.equal(sent.length, 2)
  assert.ok(sent[1] - sent[0] >= 1000, `second request after ${sent[1] - sent[0]} ms`)
})

test('picking a suggestion uses the latest list, not the same name from an earlier search', async () => {
  const answers = [
    { features: [{ text: '人民广场', place_name: '人民广场, 上海', center: [121.47, 31.23] }] },
    { features: [{ text: '人民广场', place_name: '人民广场, 郑州', center: [113.66, 34.75] }] },
  ]
  let calls = 0
  const { T } = compatWith({ runtime: { provider: 'maptiler', accessToken: 't', mode: 'raster' }, fetchImpl: async () => okJson(answers[calls++]) })
  const results = []
  const search = new T.LocalSearch({ getCenter: () => ({ lng: 113, lat: 34 }) }, { onSearchComplete: result => results.push(result) })
  search.search('人民广场', 4)
  await flush()
  search.search('人民广场 郑州', 4)
  await flush()
  search.search('人民广场', 7)
  assert.equal(calls, 2)
  assert.equal(results[2].getPois()[0].lonlat, '113.66,34.75')
})

test('a MapTiler search with nothing left after dropping "/" sends no request', () => {
  const calls = []
  const { T } = compatWith({ runtime: { provider: 'maptiler', accessToken: 't', mode: 'raster' }, fetchImpl: async url => { calls.push(url); return okJson({}) } })
  const results = []
  const search = new T.LocalSearch(null, { onSearchComplete: result => results.push(result) })
  search.search(' / ', 1)
  search.search('//', 4)
  assert.equal(calls.length, 0)
  assert.equal(results[0].getResultType(), '1')
  assert.equal(results[0].getCount(), 0)
  assert.equal(results[1].getResultType(), '4')
  assert.equal(results[1].getCount(), 0)
})
