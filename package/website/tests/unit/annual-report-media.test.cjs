const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const vue = require('vue')
const compiler = require('vue/compiler-sfc')
const { renderToString } = require('vue/server-renderer')

function load(file, dependencies, inlineTemplate = false) {
  let source = fs.readFileSync(path.resolve(__dirname, '../../src', file), 'utf8')
  if (file.endsWith('.vue')) {
    source = compiler.compileScript(compiler.parse(source).descriptor, { id: file, inlineTemplate }).content
  }
  source = source.replaceAll('import.meta.env.VITE_API_BASE_URL', "''")
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText
  const module = { exports: {} }
  vm.runInNewContext(`(function(require,module,exports){${code}\n})`, {
    URL,
    window: { location: { href: 'http://tauri.localhost' } },
    localStorage: { getItem: () => null },
  })(name => name === 'vue' ? vue : dependencies[name], module, module.exports)
  return module.exports
}

function server(base) {
  return load('config/server.ts', {
    '@capacitor/core': { Capacitor: { isNativePlatform: () => false } },
    '@capacitor/preferences': { Preferences: { get: async () => ({ value: base }) } },
    './nativeNetworkPolicy': {},
  })
}

function section(name, config, inlineTemplate = true) {
  return load(`components/annual-report/${name}.vue`, {
    '@/config/server': config,
    './ReportPage.vue': { default: { setup: (_, { slots }) => () => vue.h('div', slots.default()) } },
    'lucide-vue-next': {},
    '@vueuse/core': { useIntersectionObserver() {} },
  }, inlineTemplate).default
}

test('annual report photos use the configured server and preserve browser URLs', async () => {
  for (const base of ['', 'http://127.0.0.1:49152']) {
    const config = server(base)
    await config.initializeServerConfig()
    const photo = '/api/medias/owner/photo/thumbnail'
    const Season = section('SectionSeason', config)
    const html = await renderToString(vue.createSSRApp(Season, { data: { seasonList: [
      { seasonName: '春', representativePhoto: photo },
      { seasonName: '夏', representativePhoto: 'https://example.com/summer.jpg' },
    ] } }))
    assert.ok(html.includes(`src="${base}${photo}"`))
    assert.ok(html.includes('src="https://example.com/summer.jpg"'))
    const Best = section('SectionEasterEgg', config)
    const bestHtml = await renderToString(vue.createSSRApp(Best, { data: { bestPhotoUrl: photo, tags: { main: '', sub: [] } } }))
    assert.ok(bestHtml.includes(`src="${base}${photo}"`))
  }
})

test('default avatar stays bundled and failed custom avatars fall back without looping', async () => {
  const config = server('http://127.0.0.1:49152')
  await config.initializeServerConfig()
  const Cover = section('SectionCover', config, false)
  for (const avatar of ['', '/avatar.png', '/api/users/avatar']) {
    const props = vue.reactive({ user: { avatarUrl: avatar }, year: 2025 })
    const state = Cover.setup(props, { expose() {} })
    assert.equal(state.avatarUrl.value, avatar === '/api/users/avatar' ? `http://127.0.0.1:49152${avatar}` : '/avatar.png')
    state.useDefaultAvatar()
    state.useDefaultAvatar()
    assert.equal(state.avatarUrl.value, '/avatar.png')
    props.user.avatarUrl = '/api/users/new-avatar'
    await vue.nextTick()
    assert.equal(state.avatarUrl.value, 'http://127.0.0.1:49152/api/users/new-avatar')
  }
})

test('annual photo streak crosses leap day, ignores duplicates and keeps the earliest tie', () => {
  const { longestPhotoStreak } = load('utils/annualMemories.ts', {})
  const span = longestPhotoStreak(['2024-03-01', '2024-02-28', '2024-02-29', '2024-02-29',
    '2024-04-21', '2024-04-22', '2024-04-23'])
  assert.deepEqual({ ...span }, { days: 3, start: '02.28', end: '03.01' })
  assert.equal(longestPhotoStreak([]).days, 0)
  assert.equal(longestPhotoStreak(['2026-03-01', '2026-03-03']).days, 1)
})

test('annual captions avoid duplicated titles and missing description placeholders', () => {
  const { photoCaption, personaLine } = load('utils/annualMemories.ts', {})
  assert.equal(photoCaption('窗外的雪', '窗外的雪，落在松树上'), '落在松树上')
  assert.equal(photoCaption('雪', '没有文字描述'), '')
  assert.equal(photoCaption('雪', '松树变白了'), '松树变白了')
  const report = { calendar: { activeDays: 31 }, rhythm: { insights: [{ b: '23:00' }] } }
  assert.match(personaLine(report), /晚上 11 点/)
  const persona = { subject: '', desc: '从 03.01 到 05.12，有 31 天留下了照片。' }
  assert.equal(personaLine({ ...report, persona }), persona.desc)
  report.rhythm.insights = []
  assert.equal(personaLine(report), '这一年，有 31 天留下了照片。')
})

test('time machine poster keeps exact dates opt-in and uses both selected frames', async () => {
  const { renderAnnualStoryPoster } = load('utils/annualStoryPoster.ts', { './annualMemories': {} })
  const labels = []
  const draws = []
  const ctx = new Proxy({
    measureText: () => ({ width: 80 }),
    fillText: text => labels.push(text),
    drawImage: img => draws.push(img.src),
  }, { get: (target, name) => target[name] || (() => {}) })
  const data = { meta: { year: 2026 }, overview: {}, photos: {} }
  const pair = ['2025', '2026'].map(year => ({ src: year, dateShort: '02.13', dateDot: year + '.02.13' }))
  const loader = async src => ({ src, naturalWidth: 720, naturalHeight: 960 })
  const paint = showDetails => renderAnnualStoryPoster({ getContext: () => ctx }, 'duet', data, loader, 1, { pair, showDetails })
  await paint(false)
  assert.deepEqual(draws, ['2025', '2026'])
  assert.ok(!labels.includes('02.13'))
  await paint(true)
  assert.equal(labels.filter(text => text === '02.13').length, 2)
  labels.length = 0
  const timeline = { revisit: { frames: pair, days: 365, city: '示例城市' } }
  await renderAnnualStoryPoster({ getContext: () => ctx }, 'duet', data, loader, 1, { pair, timeline })
  assert.ok(labels.includes('相隔 365 天'))
  assert.doesNotMatch(labels.join(''), /示例城市|02\.13/)
})

test('map keeps nearby cities at their projected locations and gives the selected label priority', () => {
  const { cityMap } = loadCityMap()
  const cities = [{ id: 'a', name: '甲', lat: 31, lng: 121 }, { id: 'b', name: '乙', lat: 31, lng: 121.01 }]
  const { nodes } = cityMap(cities, 360, 210, 'b')
  assert.ok(nodes[0].x < nodes[1].x && nodes[1].x - nodes[0].x < 1)
  assert.equal(nodes[0].y, nodes[1].y)
  assert.ok(nodes[1].label)
  assert.notEqual(nodes[1].label, nodes[0].label)
})


test('annual photo swaps keep unique frames in the same order in the viewer', () => {
  const { selectAnnualPhotos } = load('utils/annualMemories.ts', {})
  const make = src => ({ src, title: src, dateDot: '2026.02.01', dateLine: '02.01' })
  const original = { feature: make('a'), gallery: [make('b'), make('c')] }
  const swapped = selectAnnualPhotos(original, make('b'), new Set())
  assert.deepEqual(Array.from(swapped.lightbox, p => p.src), ['b', 'a', 'c'])
  const reduced = selectAnnualPhotos(original, make('b'), new Set(['a']))
  assert.equal(reduced.selectedCount, 2)
  assert.equal(reduced.gallery[0].src, 'c')
  assert.equal(original.gallery[0].src, 'b')
})

test('annual photo posters fail closed on missing photos and omit private captions by default', async () => {
  const { renderAnnualStoryPoster } = load('utils/annualStoryPoster.ts', {})
  const labels = []
  const ctx = new Proxy({
    measureText: () => ({ width: 80 }), fillText: text => labels.push(text),
  }, { get: (target, key) => target[key] || (() => {}) })
  const data = { meta: { year: 2026 }, overview: {}, totals: { photos: 1, cities: 1 },
    photos: { feature: { src: 'a', title: '杭州的春天', desc: '在杭州', dateLine: '05.01 / 杭州' } },
    persona: { flatName: '记录者' }, palette: { colors: [] } }
  const paint = (loader, showDetails = false) => renderAnnualStoryPoster({ getContext: () => ctx }, 'frame', data, loader, 1, { showDetails })
  await assert.rejects(paint(async () => null), /未加载/)
  const loader = async () => ({ naturalWidth: 640, naturalHeight: 480 })
  await paint(loader)
  assert.ok(!labels.join('').includes('杭州'))
  await paint(loader, true)
  assert.ok(labels.join('').includes('杭州'))
})


test('travel and group keepsakes only print identifying labels on request', async () => {
  const { renderAnnualStoryPoster } = load('utils/annualStoryPoster.ts', {})
  const labels = []
  const ctx = new Proxy({
    measureText: () => ({ width: 80 }), fillText: text => labels.push(text),
  }, { get: (target, key) => target[key] || (() => {}) })
  ctx.createLinearGradient = () => ({ addColorStop() {} })
  const data = { meta: { year: 2026 }, overview: {}, photos: {}, totals: { tickets: 2, distanceKm: 321 } }
  const asset = { src: 'a', dateShort: '04.15' }
  const options = {
    portraits: [asset], shared: asset, companion: { name: '小林', photoCount: 7 },
    ticket: { from: '杭州', to: '上海', date: '04.15', code: 'G123', km: 200 },
    prints: [{ cover: asset, name: '杭州' }],
  }
  for (const [style, text] of [['rail', 'G123'], ['prints', '杭州'], ['person', '04.15'], ['together', '小林']]) {
    for (const show of [false, true]) {
      labels.length = 0
      await renderAnnualStoryPoster({ getContext: () => ctx }, style, data,
        async () => ({ naturalWidth: 640, naturalHeight: 480 }), 1, { ...options, showDetails: show, showName: show })
      assert.equal(labels.join('').includes(text), show, style)
      if (style === 'prints') assert.equal(labels.includes('04.15'), show)
    }
  }
})

test('postcards keep route order and fit the phone, desktop and exported wall', () => {
  const { postcardLayout } = load('utils/annualStoryPoster.ts', {})
  const cards = Array.from({ length: 30 }, (_, i) => i)
  for (const [w, h] of [[390, 612], [375, 440], [1366, 468], [1080, 1760]]) {
    for (let n = 1; n <= cards.length; n++) {
      const wall = postcardLayout(cards.slice(0, n), w, h)
      assert.equal(wall.length, n)
      wall.forEach(({ city, width, x, y }, i) => {
        assert.equal(city, i)
        assert.ok(x >= width / 2 && x <= w - width / 2)
        assert.ok(y >= width * .75 && y <= h - width * .75)
      })
    }
  }
  const wall = postcardLayout(cards, 390, 612)
  assert.ok(wall[0].y > wall[2].y && wall[2].y < wall[4].y)
  assert.equal(wall[0].x, wall[5].x)
})


test('annual report skips comparisons with no variation and sparse habit summaries', () => {
  const { reportSections } = load('utils/annualMemories.ts', {})
  const sections = (activeDays, counts) => ({ ...reportSections({
    calendar: { activeDays }, months: counts.map(count => ({ count }))
  }) })
  assert.deepEqual(sections(1, [500, 0]), { rhythm: false, calendar: false, persona: false })
  assert.deepEqual(sections(2, [1, 1]), { rhythm: true, calendar: true, persona: false })
  assert.deepEqual(sections(4, [1, 1]), { rhythm: true, calendar: true, persona: false })
  assert.deepEqual(sections(5, [1, 1]), { rhythm: true, calendar: true, persona: true })
  assert.deepEqual(sections(8, [0, 12]), { rhythm: false, calendar: true, persona: true })
  assert.deepEqual(sections(36, [8, 30]), { rhythm: true, calendar: true, persona: true })
})


function loadCityMap() {
  return load('views/annual-report/cityMap.ts', {
    '../../utils/lifeOdysseyWorldGeo': load('utils/lifeOdysseyWorldGeo.ts', {})
  })
}

test('annual map supports overseas locations, the date line and empty data', () => {
  const { cityMap, landPath } = loadCityMap()
  assert.ok(landPath.length > 1000)
  const cities = [170, 179, -175].map((lng, i) => ({ id: String(i), name: 'Port ' + i, lat: -16, lng }))
  const { nodes, transform } = cityMap(cities, 390, 240, '0')
  assert.ok(nodes[0].x < nodes[1].x && nodes[1].x < nodes[2].x)
  assert.ok(nodes.every(p => p.x > 0 && p.x < 390 && p.y === 120))
  assert.doesNotMatch(transform, /NaN|Infinity/)
  assert.equal(cityMap([], 390, 240, '').geo, false)
})

test('annual posters fill unused ticket fields with existing album metrics', () => {
  const { annualExtraStat } = load('utils/annualStoryPoster.ts', {})
  const stat = totals => annualExtraStat({ totals, calendar: { activeDays: 9 }, months: [{ count: 2 }, { count: 0 }, { count: 10 }] })
  assert.deepEqual([...stat({})], ['2', '个月有照片 · MONTHS'])
  assert.equal(stat({ cities: 3 })[0], '9')
  assert.equal(stat({ videos: 8 })[0], '8')
  assert.equal(stat({ tickets: 12, videos: 8 })[0], '12')
})
