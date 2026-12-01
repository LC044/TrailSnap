const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const vue = require('vue')

const STORE_PATH = path.resolve(__dirname, '../../src/stores/memoryStore.ts')

function createStore(api) {
  const source = fs.readFileSync(STORE_PATH, 'utf8')
  const code = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const deps = {
    vue,
    pinia: { defineStore: (_id, setup) => () => setup() },
    '@/api/memory': { memoryApi: api },
  }
  const module = { exports: {} }
  new Function('require', 'module', 'exports', code)(name => deps[name], module, module.exports)
  return module.exports.useMemoryStore()
}

function memoryItem(index, status = 'confirmed') {
  return { id: `memory-${index}`, title: `记忆 ${index}`, status }
}

function createApi(overrides = {}) {
  const calls = { list: [], counts: 0, discover: 0, confirm: [], ignore: [], restore: [] }
  const api = {
    list: async (status, skip, limit) => {
      calls.list.push({ status, skip, limit })
      const items = [memoryItem(1, status), memoryItem(2, status)]
      return { total: 2, items, skip, limit }
    },
    counts: async () => {
      calls.counts += 1
      return { candidate: 1, confirmed: 2, ignored: 3 }
    },
    discover: async () => {
      calls.discover += 1
      return { created: 3, items: [] }
    },
    confirm: async id => {
      calls.confirm.push(id)
      return memoryItem(1)
    },
    ignore: async id => {
      calls.ignore.push(id)
      return memoryItem(1)
    },
    restore: async id => {
      calls.restore.push(id)
      return memoryItem(1)
    },
  }
  return { api: { ...api, ...overrides }, calls }
}

test('discover reports the created count and refreshes the counters', async () => {
  const { api, calls } = createApi()
  const store = createStore(api)
  await store.fetchList('confirmed', 1)
  assert.equal(calls.counts, 0)

  const created = await store.discover()
  assert.equal(created, 3)
  assert.equal(calls.discover, 1)
  assert.equal(calls.counts, 1)
  assert.equal(store.discovering.value, false)
  assert.equal(store.counts.value.confirmed, 2)
})

test('discover only reloads the candidate list while the candidate tab is active', async () => {
  const candidate = createApi()
  const candidateStore = createStore(candidate.api)
  candidateStore.activeStatus.value = 'candidate'
  await candidateStore.discover()
  assert.ok(candidate.calls.list.some(call => call.status === 'candidate'))

  const confirmed = createApi()
  const confirmedStore = createStore(confirmed.api)
  confirmedStore.activeStatus.value = 'confirmed'
  await confirmedStore.discover()
  assert.ok(!confirmed.calls.list.some(call => call.status === 'candidate'))
})

test('confirm sends the id and refreshes the visible list and the counters', async () => {
  const { api, calls } = createApi()
  const store = createStore(api)
  await store.fetchList('confirmed', 1)
  assert.equal(calls.list.length, 1)

  await store.confirm('memory-7')
  assert.deepEqual(calls.confirm, ['memory-7'])
  assert.equal(calls.list.length, 2)
  assert.deepEqual(calls.list[1], { status: 'confirmed', skip: 0, limit: 20 })
  assert.equal(calls.counts, 1)
  assert.equal(store.items.value.length, 2)
  assert.equal(store.loading.value, false)
  assert.equal(store.refreshing.value, false)
})

test('ignore and restore forward the id and reload the current page', async () => {
  const { api, calls } = createApi()
  const store = createStore(api)
  await store.fetchList('confirmed', 1)

  await store.ignore('memory-8')
  await store.restore('memory-9')
  assert.deepEqual(calls.ignore, ['memory-8'])
  assert.deepEqual(calls.restore, ['memory-9'])
  assert.equal(calls.list.length, 3)
  assert.ok(calls.list.every(call => call.status === 'confirmed' && call.skip === 0))
})

test('a failing discover clears the discovering flag and reports the error', async () => {
  const { api, calls } = createApi({
    discover: async () => {
      throw new Error('discover unavailable')
    },
  })
  const store = createStore(api)
  await assert.rejects(() => store.discover(), /discover unavailable/)
  assert.equal(store.discovering.value, false)
  assert.equal(calls.counts, 0)
})

test('a rejected action does not reload the list', async () => {
  const { api, calls } = createApi({
    confirm: async () => {
      throw new Error('confirm unavailable')
    },
  })
  const store = createStore(api)
  await store.fetchList('confirmed', 1)
  await assert.rejects(() => store.confirm('memory-10'), /confirm unavailable/)
  assert.equal(calls.list.length, 1)
  assert.equal(calls.counts, 0)
})
