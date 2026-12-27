const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

const compilerOptions = { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }

/**
 * 加载 src/api/dashboard.ts，只替换 @/utils/request 依赖（其余 import 均为 type-only 导入）。
 */
function loadDashboardModule(requestStub) {
  const fullPath = path.resolve(__dirname, '../../src/api/dashboard.ts')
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

const OVERVIEW_FIXTURE = {
  card: { total_media: 12, today_new: 2, storage_used: '1.2 GB' },
  face: { total_identified: 3, top_faces: [], pending_faces_count: 1, unidentified_photos_count: 4 },
  content: {
    photos: { total: 10, sub_1_label: '照片', sub_1_count: 8, sub_2_label: '截图', sub_2_count: 2 },
    videos: { total: 2, sub_1_label: '视频', sub_1_count: 2, sub_2_label: '片段', sub_2_count: 0 },
    scenery_count: 3,
    food_count: 1,
  },
  time: {
    current_year_percentage: 42.5,
    chart_data: [{ year: 2026, count: 12, percentage: 42.5, color: '#ff0000' }],
    monthly_peak: '2026-03',
  },
}

/**
 * 构造可控的 dashboard 模块：记录所有 GET 调用，返回固定的统计负载。
 */
function createDashboard(options = {}) {
  const getCalls = []
  const requestStub = {
    default: {
      get(url, config) {
        getCalls.push({ url, params: config && config.params })
        if (options.reject) return Promise.reject(options.reject)
        if (url === '/api/stats/dashboard') {
          return Promise.resolve({ data: OVERVIEW_FIXTURE })
        }
        if (url === '/api/stats/heatmap') {
          return Promise.resolve({
            data: { total_photos: 12, total_days: 5, max_consecutive_days: 3, data: [], available_years: [2025, 2026] },
          })
        }
        if (url === '/api/stats/emotion-calendar') {
          return Promise.resolve({
            data: { total_photos: 12, total_days: 5, data: [], available_years: [2026], reanalysis_remaining: 7 },
          })
        }
        throw new Error(`Unexpected url: ${url}`)
      },
    },
  }
  const mod = loadDashboardModule(requestStub)
  return { mod, getCalls }
}

/**
 * 总览：命中统计接口并解包 data。
 */
test('总览：请求 /api/stats/dashboard 且不带查询参数', async () => {
  const { mod, getCalls } = createDashboard()
  const overview = await mod.dashboardApi.getOverview()

  assert.equal(getCalls.length, 1)
  assert.equal(getCalls[0].url, '/api/stats/dashboard')
  assert.equal(getCalls[0].params, undefined)
  assert.equal(overview.card.total_media, 12)
})

test('总览：返回值是业务数据本身而非响应信封', async () => {
  const { mod } = createDashboard()
  const overview = await mod.dashboardApi.getOverview()

  assert.equal(overview.data, undefined)
  assert.equal(overview.face.total_identified, 3)
  assert.equal(overview.content.photos.sub_1_label, '照片')
  assert.equal(overview.time.chart_data[0].year, 2026)
})

/**
 * 热力图：年份参数透传，缺省时不发 null。
 */
test('热力图：指定年份时透传 year 参数', async () => {
  const { mod, getCalls } = createDashboard()
  const heatmap = await mod.dashboardApi.getHeatmap(2026)

  assert.equal(getCalls[0].url, '/api/stats/heatmap')
  assert.equal(getCalls[0].params.year, 2026)
  assert.equal(heatmap.available_years.length, 2)
  assert.equal(heatmap.max_consecutive_days, 3)
})

test('热力图：不指定年份时 year 为 undefined 而不是 null', async () => {
  const { mod, getCalls } = createDashboard()
  await mod.dashboardApi.getHeatmap()

  assert.equal(getCalls[0].url, '/api/stats/heatmap')
  assert.equal(getCalls[0].params.year, undefined)
  assert.notEqual(getCalls[0].params.year, null)
})

/**
 * 情绪日历：与热力图同样透传年份并解包 data。
 */
test('情绪日历：透传 year 并返回 reanalysis_remaining', async () => {
  const { mod, getCalls } = createDashboard()
  const calendar = await mod.dashboardApi.getEmotionCalendar(2025)

  assert.equal(getCalls[0].url, '/api/stats/emotion-calendar')
  assert.equal(getCalls[0].params.year, 2025)
  assert.equal(calendar.reanalysis_remaining, 7)
  assert.equal(calendar.available_years[0], 2026)
})

test('情绪日历：不指定年份时 year 为 undefined 而不是 null', async () => {
  const { mod, getCalls } = createDashboard()
  await mod.dashboardApi.getEmotionCalendar()

  assert.equal(getCalls[0].params.year, undefined)
})

/**
 * 失败处理：接口异常直接抛出，不被 api 层吞掉。
 */
test('失败处理：请求异常向上抛出且不返回半成品数据', async () => {
  const { mod } = createDashboard({ reject: new Error('network down') })

  await assert.rejects(() => mod.dashboardApi.getOverview(), /network down/)
  await assert.rejects(() => mod.dashboardApi.getHeatmap(2026), /network down/)
})
