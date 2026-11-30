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

function memoryItem(index) {
  return { id: `memory-${index}`, title: `记忆 ${index}`, status: 'confirmed' }
}

function rangeApi(total, overrides = {}) {
  const calls = []
  return {
    calls,
    api: {
      list: async (status, skip, limit) => {
        calls.push({ status, skip, limit })
        if (overrides.list) {
          const failure = overrides.list(skip)
          if (failure) throw failure
        }
        const start = overrides.offset && skip > 0 ? skip + overrides.offset : skip
        const items = []
        for (let index = start; index < Math.min(start + limit, total); index += 1) {
          items.push(memoryItem(index + 1))
        }
        return { total, items, skip, limit }
      },
      counts: async () => ({ candidate: 0, confirmed: total, ignored: 0 }),
    },
  }
}

test('fetching a later page keeps the batches that were already on screen', async () => {
  const { api, calls } = rangeApi(40)
  const store = createStore(api)
  await store.fetchList('confirmed', 2)
  assert.deepEqual(calls.map(call => call.skip), [0, 20])
  assert.equal(store.items.value.length, 40)
  assert.equal(store.page.value, 2)
  assert.equal(store.hasMore.value, false)
})

test('loadMore appends the next batch and drops the ids that are already shown', async () => {
  const { api, calls } = rangeApi(40, { offset: -1 })
  const store = createStore(api)
  await store.fetchList('confirmed', 1)
  assert.equal(store.items.value.length, 20)
  assert.equal(store.hasMore.value, true)
  await store.loadMore()
  assert.deepEqual(calls.map(call => call.skip), [0, 20])
  const ids = store.items.value.map(item => item.id)
  assert.equal(ids.length, 39)
  assert.equal(new Set(ids).size, ids.length)
  assert.equal(store.page.value, 2)
  assert.equal(store.loadingMore.value, false)
  assert.equal(store.hasMore.value, false)
})

test('loadMore stops without another request once the last page is reached', async () => {
  const { api, calls } = rangeApi(20)
  const store = createStore(api)
  await store.fetchList('confirmed', 1)
  assert.equal(store.hasMore.value, false)
  await store.loadMore()
  assert.deepEqual(calls.map(call => call.skip), [0])
  assert.equal(store.items.value.length, 20)
  assert.equal(store.page.value, 1)
})

test('a failing loadMore keeps the current list and reports the error', async () => {
  const { api } = rangeApi(40, { list: skip => (skip === 20 ? new Error('load more unavailable') : null) })
  const store = createStore(api)
  await store.fetchList('confirmed', 1)
  await store.loadMore()
  assert.equal(store.loadMoreError.value, true)
  assert.equal(store.loadingMore.value, false)
  assert.equal(store.items.value.length, 20)
  assert.equal(store.page.value, 1)
  assert.equal(store.listError.value, false)
})



function deferredListApi(total) {
  const calls = []
  let release = () => {}
  const api = {
    list: (status, skip, limit) => {
      calls.push({ status, skip, limit })
      return new Promise((resolve) => {
        release = () => resolve({ total, items: [memoryItem(1)], skip, limit })
      })
    },
    counts: async () => ({ candidate: 0, confirmed: total, ignored: 0 }),
  }
  return { api, calls, release: () => release() }
}

test('loadMore stays idle while the initial list request is still running', async () => {
  const { api, calls, release } = deferredListApi(40)
  const store = createStore(api)
  const inflight = store.fetchList('confirmed', 1)
  await store.loadMore()
  assert.equal(calls.length, 1)
  assert.equal(store.loadingMore.value, false)
  release()
  await inflight
  assert.equal(store.loading.value, false)
})

test('a failed list request reports the error and keeps loadMore disabled', async () => {
  const calls = []
  const api = {
    list: async (status, skip, limit) => {
      calls.push({ status, skip, limit })
      throw new Error('list unavailable')
    },
    counts: async () => ({ candidate: 0, confirmed: 0, ignored: 0 }),
  }
  const store = createStore(api)
  await assert.rejects(() => store.fetchList('confirmed', 1))
  assert.equal(store.listError.value, true)
  assert.equal(store.loading.value, false)
  await store.loadMore()
  assert.equal(calls.length, 1)
  assert.equal(store.loadingMore.value, false)
})

test('a background refresh keeps the visible list and blocks loadMore until it settles', async () => {
  const calls = []
  let hold = null
  const api = {
    list: (status, skip, limit) => {
      calls.push({ status, skip, limit })
      if (!hold) {
        const items = []
        for (let index = skip; index < skip + limit; index += 1) items.push(memoryItem(index + 1))
        return Promise.resolve({ total: 40, items, skip, limit })
      }
      return new Promise((resolve) => {
        hold.resolve = () => resolve({ total: 40, items: [], skip, limit })
      })
    },
    counts: async () => ({ candidate: 0, confirmed: 40, ignored: 0 }),
  }
  const store = createStore(api)
  await store.fetchList('confirmed', 1)
  assert.equal(store.items.value.length, 20)
  hold = {}
  const refreshing = store.fetchList('confirmed', 1, true)
  await Promise.resolve()
  assert.equal(store.refreshing.value, true)
  assert.equal(store.loading.value, false)
  assert.equal(store.items.value.length, 20)
  await store.loadMore()
  assert.equal(calls.length, 2)
  hold.resolve()
  await refreshing
  assert.equal(store.refreshing.value, false)
  assert.equal(store.loading.value, false)
})
