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
})

test('map keeps nearby cities at their projected locations and gives the selected label priority', () => {
  const { cityMap } = load('views/annual-report/cityMap.ts', { './china-dots.json': { default: { dots: [] } } })
  const cities = [{ id: 'a', name: '甲', lat: 31, lng: 121 }, { id: 'b', name: '乙', lat: 31, lng: 121.01 }]
  const { nodes } = cityMap(cities, 360, 210, 'b')
  assert.ok(nodes[0].x < nodes[1].x && nodes[1].x - nodes[0].x < 1)
  assert.equal(nodes[0].y, nodes[1].y)
  assert.ok(nodes[1].label)
  assert.notEqual(nodes[1].label, nodes[0].label)
})
