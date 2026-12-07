const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

function fixture(testMapKey) {
  const calls = []
  const source = fs.readFileSync(path.resolve(__dirname, '../../src/utils/mapKeyTester.ts'), 'utf8')
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText
  const module = { exports: {} }
  const dependencies = {
    '@/api/settings': {
      settingsApi: {
        testMapKey: (...args) => { calls.push(args); return testMapKey(...args) },
      },
    },
  }
  vm.runInNewContext(code, { module, exports: module.exports, require: name => dependencies[name] })
  return { tester: module.exports, calls }
}

test('empty or blank API key is rejected without calling the server', async () => {
  const f = fixture(async () => ({ valid: true }))
  const blank = await f.tester.testServerMapKey('   ')
  assert.equal(blank.valid, false)
  assert.equal(blank.reason, '请先输入 API Key')
  const empty = await f.tester.testTiandituServerKey('')
  assert.equal(empty.valid, false)
  assert.equal(empty.reason, '请先输入 API Key')
  assert.equal(f.calls.length, 0)
})

test('server map key test forwards the trimmed key and provider', async () => {
  const f = fixture(async () => ({ valid: true }))
  const result = await f.tester.testServerMapKey('  key-123  ', 'maptiler')
  assert.equal(result.valid, true)
  assert.equal(f.calls.length, 1)
  assert.equal(f.calls[0][0], 'key-123')
  assert.equal(f.calls[0][1], 'maptiler')
})

test('server error detail is surfaced to the user', async () => {
  const f = fixture(async () => { throw { response: { data: { detail: 'Key 无效' } } } })
  const result = await f.tester.testServerMapKey('key-123')
  assert.equal(result.valid, false)
  assert.equal(result.reason, 'Key 无效')
})

test('network failure falls back to a provider specific message', async () => {
  const f = fixture(async () => { throw new Error('boom') })
  const tianditu = await f.tester.testTiandituServerKey('key-123')
  assert.equal(tianditu.valid, false)
  assert.equal(tianditu.reason, '服务端无法访问天地图，请检查网络和 Key')
  const maptiler = await f.tester.testServerMapKey('key-123', 'maptiler')
  assert.equal(maptiler.valid, false)
  assert.equal(maptiler.reason, '服务端无法访问MapTiler，请检查网络和 Key')
})
