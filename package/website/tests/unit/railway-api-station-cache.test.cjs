const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

const compilerOptions = { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }

/**
 * 加载 src/api/railway.ts，只替换 @/utils/request 依赖（其余 import 均为类型导入）。
 */
function loadRailwayModule(requestStub) {
  const fullPath = path.resolve(__dirname, '../../src/api/railway.ts')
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
 * 构造可控的 railway 模块：requests 记录所有调用，stations 结果可按需失败。
 */
function createRailway(opts = {}) {
  const getCalls = []
  const postCalls = []
  const requestStub = {
    default: {
      get(url, config) {
        getCalls.push({ url, params: config && config.params })
        if (opts.failGet) return Promise.reject(new Error('stations failed'))
        return Promise.resolve({
          data: {
            total: 1,
            list: [{ station_name: opts.stationName || '北京南', city: '北京', province: '北京' }],
          },
        })
      },
      post(url, data) {
        postCalls.push({ url, data })
        return Promise.resolve({ data: [{ id: '1', distance_km: 1200, duration_minutes: 300 }] })
      },
    },
  }
  const mod = loadRailwayModule(requestStub)
  return { mod, getCalls, postCalls }
}

/**
 * REQ-308 只读缓存：站点分页缓存的命中、失效与关键词旁路语义。
 */
test('站点列表：无关键词同分页参数命中缓存，只发一次请求', async () => {
  const { mod, getCalls } = createRailway()
  const first = await mod.railwayService.getStations({ page: 2, page_size: 20 })
  const second = await mod.railwayService.getStations({ page: 2, page_size: 20 })

  assert.equal(getCalls.length, 1, '相同分页参数应命中缓存')
  assert.equal(getCalls[0].url, '/api/railway/stations')
  assert.equal(getCalls[0].params.page, 2)
  assert.equal(getCalls[0].params.page_size, 20)
  assert.equal(first.total, 1)
  assert.equal(first.list[0].station_name, '北京南')
  assert.equal(JSON.stringify(first), JSON.stringify(second), '命中缓存应返回同一份数据')
})

test('站点列表：缺省分页参数走 1:50 缓存键，不同分页各自请求', async () => {
  const { mod, getCalls } = createRailway()
  await mod.railwayService.getStations()
  await mod.railwayService.getStations()
  assert.equal(getCalls.length, 1, '缺省参数应复用同一缓存键')

  await mod.railwayService.getStations({ page: 2 })
  assert.equal(getCalls.length, 2, '不同页码应重新请求')

  await mod.railwayService.getStations({ page: 2, page_size: 10 })
  assert.equal(getCalls.length, 3, '不同每页条数应重新请求')
})

test('站点列表：带关键词时旁路缓存，每次都真实请求', async () => {
  const { mod, getCalls } = createRailway()
  await mod.railwayService.getStations({ keyword: '北京' })
  await mod.railwayService.getStations({ keyword: '北京' })

  assert.equal(getCalls.length, 2, '关键词检索不应写入分页缓存')
  assert.equal(getCalls[0].params.keyword, '北京')
})

test('站点列表：请求失败不污染缓存，重试后应重新发起请求', async () => {
  const { mod, getCalls } = createRailway({ failGet: true })
  await assert.rejects(() => mod.railwayService.getStations({ page: 3 }), /stations failed/)
  assert.equal(getCalls.length, 1)
})

test('车票统计：批量接口透传 items 并解包 data', async () => {
  const { mod, postCalls } = createRailway()
  const items = [{ train_code: 'G1', departure_station: '北京南', arrival_station: '上海虹桥' }]
  const stats = await mod.railwayService.getBatchStats(items)

  assert.equal(postCalls.length, 1)
  assert.equal(postCalls[0].url, '/api/railway/stats/batch')
  assert.equal(JSON.stringify(postCalls[0].data), JSON.stringify({ items }))
  assert.equal(stats[0].distance_km, 1200)
  assert.equal(stats[0].duration_minutes, 300)
})
