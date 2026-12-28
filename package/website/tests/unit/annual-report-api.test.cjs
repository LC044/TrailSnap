const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

/** 跨 realm 对象（vm 沙箱）用 JSON 文本比对，避免原型不同导致的 not reference-equal。 */
const sameJson = (actual, expected, message) =>
  assert.equal(JSON.stringify(actual), JSON.stringify(expected), message)

const compilerOptions = { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }

/**
 * 加载 src/api/annualReport.ts，仅替换 @/utils/request 依赖（其余均为类型导入）。
 */
function loadAnnualReportModule(requestStub) {
  const fullPath = path.resolve(__dirname, '../../src/api/annualReport.ts')
  const source = fs.readFileSync(fullPath, 'utf8')
  const code = ts.transpileModule(source, { compilerOptions }).outputText
  const module = { exports: {} }
  const sandbox = { globalThis, Date, console: { log() {}, info() {}, error() {}, warn() {} }, setTimeout, clearTimeout }
  vm.runInNewContext(`(function(require,module,exports){${code}\n})`, sandbox)(
    name => {
      if (name === '@/utils/request') return requestStub
      throw new Error(`Unexpected import: ${name}`)
    },
    module,
    module.exports,
  )
  return module.exports
}

/**
 * 构造受控的 annual-report API 模块：记录全部 GET 调用，按 URL 返回信封。
 */
function createAnnualReport(overrides = {}) {
  const getCalls = []
  const requestStub = {
    default: {
      get(url, config) {
        getCalls.push({ url, config: config || {} })
        if (overrides[url]) return Promise.resolve(overrides[url])
        return Promise.resolve({ code: 0, msg: 'ok', data: null })
      },
    },
  }
  const mod = loadAnnualReportModule(requestStub)
  return { mod, getCalls }
}

test('年度故事：years 端点解包信封，缺数据时回落空年份', async () => {
  const { mod, getCalls } = createAnnualReport({
    '/api/annual-report/story/years': { code: 0, msg: 'ok', data: { years: [2026, 2025], latestYear: 2026 } },
  })
  const years = await mod.getAnnualStoryYears()
  assert.equal(getCalls[0].url, '/api/annual-report/story/years')
  sameJson(years, { years: [2026, 2025], latestYear: 2026 })

  const empty = createAnnualReport()
  const fallback = await empty.mod.getAnnualStoryYears()
  sameJson(fallback, { years: [], latestYear: null })
})

test('年度故事：缺省年份不发 params，指定年份透传 year', async () => {
  const { mod, getCalls } = createAnnualReport()
  await mod.getAnnualStory()
  assert.equal(getCalls[0].url, '/api/annual-report/story')
  assert.equal(getCalls[0].config.params, undefined)

  await mod.getAnnualStory(2025)
  sameJson(getCalls[1].config.params, { year: 2025 })
  assert.equal(getCalls[1].config.timeout, 120000)
  assert.equal(getCalls[1].config.retry, false)
})

test('年度故事：数据为空时返回 null 而不是空对象', async () => {
  const { mod } = createAnnualReport()
  assert.equal(await mod.getAnnualStory(2026), null)
  assert.equal(await mod.getAnnualStoryWall(2026), null)
  assert.equal(await mod.getAnnualStoryCompare(2026), null)
  assert.equal(await mod.getAnnualStoryTimeline(), null)
})

test('年度故事：照片墙 / 同比 / 时间轴使用各自端点与参数', async () => {
  const { mod, getCalls } = createAnnualReport()
  await mod.getAnnualStoryWall(2024)
  await mod.getAnnualStoryCompare(2024)
  await mod.getAnnualStoryTimeline()

  assert.equal(getCalls[0].url, '/api/annual-report/story/wall')
  sameJson(getCalls[0].config.params, { year: 2024 })
  assert.equal(getCalls[0].config.retry, false)

  assert.equal(getCalls[1].url, '/api/annual-report/story/compare')
  sameJson(getCalls[1].config.params, { year: 2024 })
  assert.equal(getCalls[1].config.timeout, 20000)

  assert.equal(getCalls[2].url, '/api/annual-report/story/timeline')
  assert.equal(getCalls[2].config.params, undefined)
  assert.equal(getCalls[2].config.timeout, 20000)
})

test('年度海报：base64 缩略图拼成 data URL，兼容 data.base64 形态', async () => {
  const { mod, getCalls } = createAnnualReport({
    '/api/medias/owner-1/photo-1/thumbnail': { base64: 'AAA' },
  })
  const url = await mod.getAnnualStoryPhotoBase64('owner-1', 'photo-1', 'small')
  assert.equal(url, 'data:image/webp;base64,AAA')
  assert.equal(getCalls[0].url, '/api/medias/owner-1/photo-1/thumbnail')
  sameJson(getCalls[0].config.params, { v: 'privacy', size: 'small', format: 'base64' })

  const nested = createAnnualReport({
    '/api/medias/owner-1/photo-1/thumbnail': { data: { base64: 'BBB' } },
  })
  assert.equal(await nested.mod.getAnnualStoryPhotoBase64('owner-1', 'photo-1'), 'data:image/webp;base64,BBB')
})

test('年度海报：缩略图缺失或请求失败都返回 null 而不是抛错', async () => {
  const { mod } = createAnnualReport({
    '/api/medias/owner-1/photo-1/thumbnail': { base64: '' },
  })
  assert.equal(await mod.getAnnualStoryPhotoBase64('owner-1', 'photo-1'), null)

  const broken = loadAnnualReportModule({
    default: { get() { return Promise.reject(new Error('boom')) } },
  })
  assert.equal(await broken.getAnnualStoryPhotoBase64('owner-1', 'photo-1'), null)
})

test('旧版年度报告：明细接口带 start_time/end_time 并解包 data', async () => {
  const { mod, getCalls } = createAnnualReport({
    '/api/annual-report/expenses': { data: { total: 12 } },
  })
  const expenses = await mod.getReportExpenses('2025-01-01', '2025-12-31')
  assert.equal(getCalls[0].url, '/api/annual-report/expenses')
  sameJson(getCalls[0].config.params, { start_time: '2025-01-01', end_time: '2025-12-31' })
  assert.equal(expenses.total, 12)
})


