const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

const compilerOptions = { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 }

/**
 * 加载 src/api/search.ts，只替换 @/utils/request 依赖（其余 import 均为类型导入）。
 */
function loadSearchModule(requestStub) {
  const fullPath = path.resolve(__dirname, '../../src/api/search.ts')
  const source = fs.readFileSync(fullPath, 'utf8')
  const code = ts.transpileModule(source, { compilerOptions }).outputText
  const module = { exports: {} }
  // 预热失败分支会 console.warn，这里静音以免污染测试输出
  const quietConsole = { log() {}, info() {}, error() {}, warn() {} }
  const sandbox = { globalThis, Date, console: quietConsole, setTimeout, clearTimeout }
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
 * 构造一个可控的 search 模块实例。
 * opts.manual: 请求挂起，等待 settle() 手动兑现（用于并发去重断言）。
 * opts.fail:   请求直接失败（用于失败后重试断言）。
 */
function createSearch(opts = {}) {
  const calls = []
  let pending = null
  const requestStub = {
    default: {
      post(url, data) {
        calls.push({ url, data })
        if (opts.manual) {
          return new Promise((resolve, reject) => {
            pending = { resolve, reject }
          })
        }
        if (opts.fail) return Promise.reject(new Error('warmup failed'))
        return Promise.resolve({ data: [] })
      },
      get() {
        return Promise.resolve({ data: [] })
      },
    },
  }
  const mod = loadSearchModule(requestStub)
  return {
    mod,
    calls,
    settle(err) {
      if (!pending) throw new Error('没有待兑现的请求')
      const current = pending
      pending = null
      if (err) current.reject(err)
      else current.resolve({ data: [] })
    },
  }
}

/**
 * REQ-323 搜索预热：warmupSearch 的冷却窗口、并发去重与失败重试语义。
 */
test('搜索预热：冷却窗口内不重复发请求，超过窗口才重新预热', async () => {
  let now = 1_000
  const { mod, calls } = createSearch()
  mod.resetSearchWarmupState(() => now)

  // 冷启动：立即预热一次
  await mod.default.warmupSearch()
  assert.equal(calls.length, 1, '冷启动应发出一次预热请求')
  assert.equal(calls[0].url, '/api/search/text')
  assert.equal(calls[0].data.text, 'warmup')
  assert.equal(calls[0].data.limit, 1)

  // 成功预热后窗口内不再重复请求
  await mod.default.warmupSearch()
  assert.equal(calls.length, 1, '冷却窗口内不应重复预热')

  // 窗口内边界：冷却判定是严格小于，差 1ms 仍不应重复预热
  now += mod.SEARCH_WARMUP_COOLDOWN_MS - 1
  await mod.default.warmupSearch()
  assert.equal(calls.length, 1, '冷却窗口边界内不应重复预热')

  // 恰好达到冷却窗口后重新预热
  now += 1
  await mod.default.warmupSearch()
  assert.equal(calls.length, 2, '达到冷却窗口后应重新预热')
  assert.equal(mod.SEARCH_WARMUP_COOLDOWN_MS, 240_000)
})

test('搜索预热：并发调用只发一次请求（in-flight 去重）', async () => {
  const { mod, calls, settle } = createSearch({ manual: true })
  mod.resetSearchWarmupState(() => 5_000)

  const first = mod.default.warmupSearch()
  const second = mod.default.warmupSearch()
  assert.equal(calls.length, 1, '并发预热应只发出一次请求')
  assert.equal(first, second, '并发预热应复用同一个 in-flight Promise')

  settle()
  await Promise.all([first, second])
  assert.equal(calls.length, 1, '预热完成后仍不应有额外请求')

  // 预热成功后进入冷却窗口
  await mod.default.warmupSearch()
  assert.equal(calls.length, 1, '成功的预热应进入冷却窗口')
})

test('搜索预热：请求失败后不残留冷却状态，可立即重试', async () => {
  const { mod, calls } = createSearch({ fail: true })
  mod.resetSearchWarmupState(() => 9_000)

  await mod.default.warmupSearch()
  assert.equal(calls.length, 1, '失败的预热应已发出请求且被吞掉错误')
  assert.equal(calls[0].url, '/api/search/text')

  // 失败后 lastSearchWarmAt 应被清零（不能进入冷却窗口）
  await mod.default.warmupSearch()
  assert.equal(calls.length, 2, '失败后应允许立即重试预热')
})

test('搜索预热：普通文本搜索会标记预热，带 type 的检索不会', async () => {
  const { mod, calls } = createSearch()
  mod.resetSearchWarmupState(() => 20_000)

  // 带 type 的请求不应把后端标记为「已预热」
  await mod.default.searchByText({ text: '猫', type: 'album' })
  assert.equal(calls.length, 1)
  await mod.default.warmupSearch()
  assert.equal(calls.length, 2, '带 type 的检索不应触发冷却窗口')

  // 不带 type 的文本搜索会标记预热
  await mod.default.searchByText({ text: '猫' })
  assert.equal(calls.length, 3)
  await mod.default.warmupSearch()
  assert.equal(calls.length, 3, '普通文本搜索后应处于冷却窗口')
})


