const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const { ref, computed } = require('vue')

const VIEW_PATH = path.resolve(__dirname, '../../src/views/memory/MemoryList.vue')

function card(id, top, bottom = top + 120) {
  return {
    dataset: { memoryId: id },
    getBoundingClientRect: () => ({ top, bottom }),
  }
}

function harness(options = {}) {
  const source = fs.readFileSync(VIEW_PATH, 'utf8')
  const script = source.split('<script setup lang="ts">')[1].split('</script>')[0].replace(/^import .*$/gm, '')
  const watchers = []
  const calls = { fetchList: [], fetchCounts: 0, replaceState: [], push: [], go: [] }
  const history = {
    state: options.historyState ?? { current: '/memories', position: 3 },
    replaceState(state) { calls.replaceState.push(state) },
  }
  const route = { name: 'MemoryList', fullPath: options.fullPath ?? '/memories', query: options.query ?? {} }
  const router = {
    push: path => calls.push.push(path),
    go: delta => calls.go.push(delta),
  }
  const store = {
    activeStatus: 'confirmed',
    items: [],
    page: options.page ?? 1,
    loading: false,
    listError: options.listError ?? false,
    loadingMore: false,
    refreshing: false,
    loadMoreError: false,
    hasMore: false,
    fetchList: async (status, page) => { calls.fetchList.push([status, page]) },
    fetchCounts: async () => { calls.fetchCounts += 1 },
    loadMore: async () => {},
    discover: async () => 0,
    confirm: async () => {},
    ignore: async () => {},
    restore: async () => {},
  }
  const container = {
    scrollTop: options.scrollTop ?? 240,
    scrolled: [],
    getBoundingClientRect: () => ({ top: 100, bottom: 700 }),
    scrollTo(payload) { this.scrolled.push(payload) },
  }
  const cards = options.cards ?? []
  const results = {
    closest: selector => (selector === '.ts-main-scroll' ? container : null),
    querySelectorAll: () => cards,
    querySelector: selector => {
      const match = /data-memory-id="([^"]+)"/.exec(selector)
      return match ? cards.find(item => item.dataset.memoryId === match[1]) ?? null : null
    },
  }
  const context = {
    ref, computed,
    watch: (source, callback, opts) => { watchers.push({ source, callback, opts }) },
    nextTick: async () => {},
    onMounted() {},
    onBeforeRouteLeave() {},
    onBeforeRouteUpdate() {},
    useRoute: () => route,
    useRouter: () => router,
    useMemoryStore: () => store,
    useUiStore: () => ({ openAgentWithPrompt() {} }),
    memoryApi: { merge: async () => ({ id: 'memory-merged' }) },
    ElMessage: { success() {}, error() {} },
    window: { history },
    CSS: { escape: value => value },
    setTimeout: () => 1,
    clearTimeout() {},
  }
  vm.createContext(context)
  vm.runInContext(ts.transpileModule(script + `
\nglobalThis.page = { savePosition, requestPage, memoryResults, store };
`, { compilerOptions: { target: ts.ScriptTarget.ES2022 } }).outputText, context)
  context.page.memoryResults.value = results
  return { page: context.page, calls, watchers, container, cards }
}

test('savePosition records the first visible card as the restore anchor', () => {
  const h = harness({ cards: [card('memory-1', 40), card('memory-2', 200), card('memory-3', 900)], page: 2 })
  h.page.savePosition('/memories')
  assert.equal(h.calls.replaceState.length, 1)
  const saved = h.calls.replaceState[0].memoryListPosition
  assert.equal(saved.path, '/memories')
  assert.equal(saved.page, 2)
  assert.equal(saved.anchorId, 'memory-1')
  assert.equal(saved.anchorOffset, -60)
  assert.equal(saved.top, 240)
})

test('savePosition ignores a history entry that belongs to another route', () => {
  const h = harness({ historyState: { current: '/memories/42', position: 9 } })
  h.page.savePosition('/memories')
  assert.equal(h.calls.replaceState.length, 0)
})

test('restoring the list scrolls to the recorded anchor offset', async () => {
  const h = harness({
    historyState: {
      current: '/memories',
      position: 3,
      memoryListPosition: { path: '/memories', page: 2, top: 120, anchorId: 'memory-2', anchorOffset: -40 },
    },
    cards: [card('memory-2', 160)],
  })
  await h.watchers[0].callback('confirmed', undefined)
  assert.deepEqual(h.calls.fetchList, [['confirmed', 2]])
  assert.equal(h.container.scrolled.length, 1)
  assert.equal(h.container.scrolled[0].top, 340)
  assert.equal(h.container.scrolled[0].behavior, 'instant')
})

test('restoring the list falls back to the stored scroll offset when the anchor is gone', async () => {
  const h = harness({
    historyState: {
      current: '/memories',
      position: 3,
      memoryListPosition: { path: '/memories', page: 2, top: 120, anchorId: 'memory-missing', anchorOffset: -40 },
    },
    cards: [card('memory-2', 160)],
  })
  await h.watchers[0].callback('confirmed', undefined)
  assert.equal(h.container.scrolled.length, 1)
  assert.equal(h.container.scrolled[0].top, 120)
  assert.equal(h.container.scrolled[0].behavior, 'instant')
})

test('a saved position from another path is not restored', async () => {
  const h = harness({
    historyState: {
      current: '/memories',
      position: 3,
      memoryListPosition: { path: '/memories?status=candidate', page: 2, top: 120 },
    },
  })
  await h.watchers[0].callback('confirmed', undefined)
  assert.deepEqual(h.calls.fetchList, [['confirmed', 1]])
  assert.equal(h.container.scrolled.length, 0)
})

test('the restore is skipped when the list request failed', async () => {
  const h = harness({
    historyState: {
      current: '/memories',
      position: 3,
      memoryListPosition: { path: '/memories', page: 2, top: 120, anchorId: 'memory-2', anchorOffset: -40 },
    },
    cards: [card('memory-2', 160)],
    listError: true,
  })
  await h.watchers[0].callback('confirmed', undefined)
  assert.deepEqual(h.calls.fetchList, [['confirmed', 2]])
  assert.equal(h.container.scrolled.length, 0)
})